"""Trace Frayed Blade stance markers, stack lifetimes and damage routing."""
import argparse
import itertools
import json
import math
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_XMM0

from effect_behavior_graph import BehaviorGraph
from native_animation_runtime import NativeTae
from native_effect_runtime import BASE, OBJ, STOP, Inputs, sha
from native_self_grant_runtime import AnimationSelfGrantActor, return_from_hook
from probe_random_attack_defense import PARAMS, AttackRoll

ATTACH, SEED, LEAF = 9040604, 8981925, 8981926
WEAPON, ART, CONTROL = 9090000, 126, 1000500
FPS, COUNTS = (30, 60, 120), (0, 1, 3)
DURATION, ATTACK_RATE, DAMAGE_RATE, GUARD_RATE = 25, 1.02, 1.1, 1.1
TAE_SHA = 'e6ed4c6f4d6b31a63cf18560d38becdffdc5de1c3c38f8e7c5c94548c6fa3537'
HKS_SHA = '96339bb15f57559cd42a940d616fcc2a18a10f50845cfc22b46b356ab66c3b29'
HKX_SHA = '8ea4b1c176f25d804890d5c08b90fbaf077581ae67ca73a7a9ef47655f8b6b32'
WEAPON_SHA = '28adf74850c88ca0b4bb01f355c4f1f8e1b662a56d77894ae74d591b72c1a0ea'
ART_SHA = '4347f28d27576219f1b84270dab113258ad5d6a18e9cb3983b2ce9fef826e7ba'
CLIPS = {40051: (49890, 21, 61137, 64), 40052: (97384, 17, 91651, 39)}
ATTACK_FIELDS = ('physics', 'magic', 'fire', 'thunder', 'dark')
DAMAGE_FIELDS = ('neutral', 'slash', 'blow', 'thrust', *ATTACK_FIELDS[1:])


def verify_rates(values, rate):
    assert all(math.isclose(value, rate, abs_tol=2e-6) for value in values), (values, rate)
    return [round(value, 6) for value in values]


class StanceActor(AnimationSelfGrantActor):
    def __init__(self, inputs, raw, clip, weapon=WEAPON):
        super().__init__(inputs)
        self.weapon = weapon
        self.q(OBJ + 0x6450, STOP + 0x800)
        self.context = NativeTae(self, raw, TAE_SHA).select(clip, 67, effect_id=SEED)
        timing, = struct.unpack('<Q', self.u.mem_read(self.context + 0x20, 8))
        self.start, self.end = struct.unpack('<f4xf', self.u.mem_read(timing, 12))
        self.event = bytes(self.u.mem_read(self.context, 0x40))
        expected_frame = CLIPS[clip][3]
        assert math.isclose(self.start, expected_frame / 30, abs_tol=1e-6)
        assert math.isclose(self.end, (expected_frame + 3) / 30, abs_tol=1e-6)

    def hook(self, u, address, size, user):
        if address == STOP + 0x800:
            return_from_hook(u, self.weapon)
        else:
            super().hook(u, address, size, user)

    def trigger(self, time):
        self.u.mem_write(self.context, self.event)
        self.dispatch_animation(self.context, time)

    def step(self, seconds):
        self.qualify()
        self.update(seconds)

    def leases(self):
        return [row['lifetime'] for row in self.nodes() if row['id'] == LEAF and not row['flags'] & 0x800c0003]

    def rates(self, layers):
        return dict(attack=verify_rates(self.attack(), ATTACK_RATE ** layers),
                    incoming=[verify_rates(AttackRoll.incoming(self, physical), DAMAGE_RATE ** layers)
                              for physical in range(4)])


class AttackPackets(AttackRoll):
    def __init__(self, inputs, params, weapon, copies):
        super().__init__(inputs, params, 0)
        self.weapon = weapon
        for _ in range(copies):
            self.grant(LEAF)
        for _ in range(9):
            self.step(1 / 60)

    def hook(self, u, address, size, user):
        pc = address - BASE
        if address == STOP + 0x621:
            return_from_hook(u, self.weapon)
        elif pc in (0xea7fc0, 0xea9a60):
            wrapper = u.reg_read(UC_X86_REG_RCX)
            if pc == 0xea7fc0:
                weapon = u.reg_read(UC_X86_REG_RDX) & 0xffffffff
                assert weapon == self.weapon
                u.mem_write(OBJ + 0xe400, self.params['EquipParamWeapon'][weapon])
                self.q(wrapper + 8, OBJ + 0xe400)
            # Weapon input is unreinforced.
            return_from_hook(u, wrapper)
        elif pc == 0x6d0080:
            # Local fixture's selected weapon is eligible for a guard hit.
            return_from_hook(u, 1)
        elif pc == 0x26909a0:
            return_from_hook(u, u.reg_read(UC_X86_REG_RAX))
        else:
            super().hook(u, address, size, user)

    def spell_packet(self, spell, bullet):
        spec, context, result = OBJ + 0xc000, OBJ + 0xc300, OBJ + 0xd000
        self.q(spec, OBJ + 0x6000)
        self.u.mem_write(spec + 8, struct.pack('<6i', -1, spell, 0, bullet, -1, -1))
        self.u.mem_write(result + 0x18, struct.pack('<h', 1))
        self.q(OBJ + 0xb400, OBJ + 0xb500)
        self.u.mem_write(OBJ + 0xb500, self.params['Bullet'][bullet])
        self.invoke(0x340390, [context, spec])
        self.invoke(0x340530, [result, spec, OBJ + 0xb400, context, OBJ + 0x6000])
        return result + 0x28

    def weapon_packet(self, attack):
        packet = OBJ + 0x8400
        self.invoke(0x6d17b0, [packet, OBJ + 0x6000, attack, 0, self.weapon, -1, 1, 0])
        return packet

    def guard_stamina(self, packet):
        if self.weapon < 0:
            self.invoke(0x6cde20, [packet, OBJ])
        else:
            self.invoke(0x6cdea0, [OBJ + 0x6000, packet, OBJ])
        bits = self.u.reg_read(UC_X86_REG_XMM0) & 0xffffffff
        return struct.unpack('<f', struct.pack('<I', bits))[0]


def check_graph(path, hks):
    graph = BehaviorGraph(path)
    assert graph.metadata['hkxSha256'] == HKX_SHA and sha(hks) == HKS_SHA
    assert all(term in hks for term in (b'GetSwordArtsRequestNew', b'IsStanceArts', b'DrawStanceRightLoop'))
    routes = []
    for clip, (selector, slot, generator, _) in CLIPS.items():
        assert graph.children(selector)[slot] == generator
        assert graph.string(graph.reference(generator, 'animationName')) == f'a626_{clip:06}'
        _, offset, _ = graph.item(generator)
        assert struct.unpack_from('<5f', graph.data, offset + 172) == (0., 0., 0., 1., 0.)
        assert graph.data[offset + 196] == 1
        routes.append(dict(clip=clip, selector=graph.name(selector), slot=slot, loop=True))
    return routes


def check_stance(inputs, raw):
    checks = {'events': [], 'clocks': []}
    for clip, fps, mode, weapon in itertools.product(CLIPS, FPS, ('once', 'window', 'three'), (WEAPON, 9000000)):
        actor = StanceActor(inputs, raw, clip, weapon)
        windows = 3 if mode == 'three' else 1
        leases = []
        for _ in range(windows):
            for frame in range(fps // 2):
                time = actor.start + frame / fps
                if (mode == 'once' and frame == 0) or (mode != 'once' and time < actor.end):
                    actor.trigger(time)
                actor.step(1 / fps)
            leases.append(actor.leases())
            actor.step(0.8)
        assert [len(row) for row in leases] == list(range(1, windows + 1))
        checks['events'].append(dict(clip=clip, fps=fps, mode=mode, selectedWeapon=weapon,
                                     times=[round(actor.start, 6), round(actor.end, 6)], leases=leases,
                                     **actor.rates(windows)))

    for clip, fps, extension in itertools.product(CLIPS, FPS, (False, True)):
        actor = StanceActor(inputs, raw, clip)
        if extension:
            actor.grant(8330500)
        transitions, previous = [], None
        for frame in range(31 * fps):
            if frame in (0, 2 * fps, 4 * fps):
                actor.trigger(actor.start)
            actor.step(1 / fps)
            leases = actor.leases()
            if len(leases) != previous:
                previous = len(leases)
                transitions.append(dict(frame=frame, layers=previous, leases=leases, **actor.rates(previous)))
        assert [row['layers'] for row in transitions] == [0, 1, 2, 3, 2, 1, 0]
        for index in range(3):
            lifetime = transitions[4 + index]['frame'] - transitions[1 + index]['frame']
            assert abs(lifetime - DURATION * fps) < 3, (fps, lifetime)
        checks['clocks'].append(dict(clip=clip, fps=fps, extension=extension, transitions=transitions))
    return checks


def check_packets(inputs, params):
    checks = {'kinds': [], 'packets': []}
    for kind, copies in itertools.product(range(13), COUNTS):
        actor = AttackPackets(inputs, params, -1, copies)
        expected = 1 if kind in (3, 4, 5, 10) else ATTACK_RATE ** copies
        checks['kinds'].append(dict(kind=kind, layers=copies, rates=verify_rates(actor.attack(kind), expected)))

    for weapon, spell, branch, attack, kind, base in (
        (-1, 4020, 0, 40200, 3, 40), (-1, 4020, 1, 40201, 3, 45),
        (-1, 6010, 0, 60100, 4, 45), (-1, 6010, 1, 60102, 4, 59),
        (WEAPON, -1, None, 900000, 1, 45), (CONTROL, -1, None, 100000, 1, 30),
    ):
        bullet = inputs.x['tables']['Magic'][str(spell)][f'refId{branch + 1}'] if spell > 0 else None
        for copies in COUNTS:
            actor = AttackPackets(inputs, params, weapon, copies)
            packet = actor.spell_packet(spell, bullet) if spell > 0 else actor.weapon_packet(attack)
            assert struct.unpack('<i4xB', actor.u.mem_read(packet + 8, 9)) == (attack, kind)
            rates = verify_rates(actor.outgoing(packet)['rates'], 1 if spell > 0 else ATTACK_RATE ** copies)
            stamina = actor.guard_stamina(packet)
            assert math.isclose(stamina, base * GUARD_RATE ** copies, rel_tol=2e-6)
            checks['packets'].append(dict(weapon=weapon, spell=spell, bullet=bullet, attack=attack, kind=kind,
                                          layers=copies, rates=rates, guardStamina=round(stamina, 6)))
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('exe', 'extracted', 'assets', 'animations', 'behavior', 'hks', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    inputs = Inputs(args.exe, args.extracted)
    assets = json.loads(args.assets.read_text())
    regulation = inputs.x['hashes']['regulation.bin']
    assert assets['hashes']['regulation.bin'] == regulation
    specs = [(name, args.extracted, *PARAMS[name]) for name in ('AttachEffectParam', 'AtkParam_Pc', 'Bullet', 'Magic')]
    specs.extend((('EquipParamWeapon', args.assets, 0x2a8, WEAPON_SHA), ('SwordArtsParam', args.extracted, 0, ART_SHA)))
    params, hashes = {}, {}
    for name, path, stride, digest in specs:
        data = path.with_suffix(f'.{name}.param').read_bytes()
        assert sha(data) == digest
        hashes[name] = digest
        if stride:
            params[name] = inputs.table(data, stride)
    weapon = assets['tables']['EquipParamWeapon'][str(WEAPON)]
    assert weapon['swordArtsParamId'] == ART
    assert struct.unpack_from('<i', params['EquipParamWeapon'][WEAPON], 0x29c)[0] == ATTACH
    assert inputs.x['tables']['SwordArtsParam'][str(ART)]['swordArtsType'] == 26
    assert all(value == -1 for key, value in inputs.x['tables']['AttachEffectParam'][str(ATTACH)].items()
               if key.startswith(('passiveSpEffectId_', 'preSpEffectId', 'onHitSpEffectId')))
    seed, leaf = (inputs.spells[str(id)] for id in (SEED, LEAF))
    assert (seed['spCategory'], seed['stateInfo'], seed['replaceSpEffectId']) == (20, 0, LEAF)
    assert math.isclose(seed['effectEndurance'], 0.1, abs_tol=1e-6)
    assert (leaf['spCategory'], leaf['effectEndurance']) == (10, DURATION)
    verify_rates([leaf[f'{prefix}AttackRate'] for prefix in ATTACK_FIELDS], ATTACK_RATE)
    verify_rates([leaf[f'{prefix}DamageCutRate'] for prefix in DAMAGE_FIELDS], DAMAGE_RATE)
    verify_rates([leaf['staminaAttackRate']], GUARD_RATE)

    raw = args.animations.with_suffix('.json.2626.tae').read_bytes()
    clips = check_graph(args.behavior, args.hks.read_bytes())
    checks = check_packets(inputs, params)
    print('PASS attack packets', {key: len(rows) for key, rows in checks.items()}, flush=True)
    checks.update(check_stance(inputs, raw))
    result = dict(schema=1, gameplayVerified=False, regulationSha256=regulation, exeSha256=sha(inputs.raw),
                  paramSha256=sha(inputs.param), paramHashes=hashes, hksSha256=HKS_SHA, hkxSha256=HKX_SHA,
                  taeSha256=TAE_SHA, attach=ATTACH, weapon=WEAPON, art=ART, seed=SEED, leaf=LEAF, clips=clips,
                  duration=DURATION, attackRate=ATTACK_RATE, damageRate=DAMAGE_RATE, guardRate=GUARD_RATE,
                  checks=checks)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n')
    print('PASS Frayed Blade', {key: len(rows) for key, rows in checks.items()}, flush=True)


if __name__ == '__main__':
    main()
