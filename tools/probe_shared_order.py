"""Trace the Golden Order Greatsword's charged Shared Order through pinned PC code."""
import argparse
import itertools
import json
import math
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_R8, UC_X86_REG_R9, UC_X86_REG_R14, UC_X86_REG_R15, UC_X86_REG_RIP, UC_X86_REG_RSP, UC_X86_REG_XMM0

from native_animation_runtime import NativeTae
from native_attack_runtime import ProjectileRequest
from native_effect_runtime import BASE, OBJ, STACK, STOP, Chain, Inputs, sha
from native_hit_runtime import HitReceiver, SOURCE
from native_self_grant_runtime import return_from_hook
from probe_friede_frost import ATTACK_RATES, step
from probe_godfrey_charge import EquippedActor

ATTACH, ROOT, SEED, STATE = 9031700, 8980400, 8980401, 2097
BUFF, LEAF, WEAPON = 1878, 1879, 3170000
BEHAVIORS = range(804000000, 804000007)
BULLETS = range(890000920, 890000927)
ATTACKS = (67300, 63301, 67301)
BANKS = {
    2025: ('a2e6be15272f37bf344334d14c051eac96cdec04fc17fb5507fe1a08dae29c7a', 4),
    2071: ('e219f479ab8567f30821230f6cfe8d8b181a92ff86bcb76d334b8da40c07ada1', 4),
    2080: ('49fddc1ed14945e6fb830123dca455697266483aae5bd3c217138efc1d0b49f2', 1),
    2270: ('9f6789e964e7ee00a1c7b598fc516dad2d169a6b9a2d9c9238304e98ee035059', 4),
    2283: ('deb27323bd760fe9dd32608332ca1368ca76989685208f46f9c105b31e4f949d', 4),
    2989: ('cbb70f387cea48e16c80b9451e812a92401fcefa8e5d237d2bfef31ae1f41a40', 1),
}
ATTACK_PACKET, TARGET = OBJ + 0x800, OBJ + 0x1a000
HIT_BLOCKS = ((0x43a976, 0x43a9ce), (0x43b8f2, 0x43b94a))


class Emitter(EquippedActor):
    def __init__(self, inputs):
        super().__init__(inputs, 2)
        self.frame = 0
        self.requests = []

    def hook(self, u, address, size, user):
        if address != BASE + 0x3975d0:
            super().hook(u, address, size, user)
            return
        stack = u.reg_read(UC_X86_REG_RSP)
        behavior = u.reg_read(UC_X86_REG_RDX) & 0xffffffff
        slot = u.reg_read(UC_X86_REG_R8) & 0xffffffff
        payload = bytes(u.mem_read(u.reg_read(UC_X86_REG_R9), 18))
        args = [struct.unpack('<I', u.mem_read(stack + 0x28 + i * 8, 4))[0] for i in range(5)]
        self.requests.append(dict(frame=self.frame, behavior=behavior, slot=slot, payload=payload.hex(), args=args))
        return_from_hook(u, 1)


class Recipient(HitReceiver):
    def __init__(self, inputs, attacks, weapons, targets):
        super().__init__(inputs, attacks)
        self.weapons, self.targets = weapons, targets
        self.q(TARGET, TARGET + 0x100)
        self.q(TARGET + 0x2a0, STOP + 0x801)
        self.q(TARGET + 0x300, TARGET + 0x400)
        self.u.mem_write(OBJ + 0x6074, b'\1')

    def hook(self, u, address, size, user):
        pc = address - BASE
        wrapper = u.reg_read(UC_X86_REG_RCX)
        if address == STOP + 0x801:
            return_from_hook(u, TARGET + 0x300)
        elif pc == 0x42c120 and wrapper == TARGET + 0x380:
            return_from_hook(u, TARGET)
        elif pc == 0xea9a60:
            return_from_hook(u, wrapper)
        elif pc == 0xea7fc0:
            id = u.reg_read(UC_X86_REG_RDX) & 0xffffffff
            assert id in (WEAPON, 3750000)
            row = OBJ + 0x1b000
            u.mem_write(row, self.weapons[id])
            u.mem_write(wrapper, struct.pack('<I4xQI', id, row, id))
            return_from_hook(u, wrapper)
        else:
            super().hook(u, address, size, user)

    def can_hit(self, attack, source, same):
        row, wrapper = OBJ + 0x64000, OBJ + 0x64500
        self.u.mem_write(SOURCE + 0x74, bytes([source]))
        self.u.mem_write(row, self.attacks[attack])
        self.q(wrapper + 0x10, row)
        self.same = same
        other = OBJ + 0x6000 if same else SOURCE
        return bool(self.invoke(0x52cb90, [OBJ + 0x6000, other, wrapper]) & 255)

    def active(self, effect):
        return [node for node in self.nodes() if node['id'] == effect and not node['flags'] & 0x800c0003]

    def packet(self, kind):
        self.attack = 40000
        self.u.mem_write(ATTACK_PACKET, bytes(0x400))
        rates = [round(v, 6) for v in Chain.attack(self, kind)]
        weak = struct.unpack('<6f', self.u.mem_read(ATTACK_PACKET + 0xcc, 24))
        return rates, list(weak)

    def number(self):
        return struct.unpack('<f', struct.pack('<I', self.u.reg_read(UC_X86_REG_XMM0) & 0xffffffff))[0]

    def weapon_rates(self, weapon):
        self.u.mem_write(ATTACK_PACKET + 0xe8, struct.pack('<i', weapon))
        rates = []
        for channel in range(6):
            self.invoke(0x440970, [0, channel, ATTACK_PACKET])
            rates.append(self.number())
        return rates

    def target_rates(self, id, weak):
        self.u.mem_write(TARGET + 0x400, self.targets[id])
        hit = TARGET + 0x800
        self.u.mem_write(hit + 0xd8, struct.pack('<6f', *weak))
        rates = []
        for start, end in HIT_BLOCKS:
            for register, value in ((UC_X86_REG_R14, hit), (UC_X86_REG_R15, TARGET + 0x380), (UC_X86_REG_RSP, STACK + 0x8000)):
                self.u.reg_write(register, value)
            self.u.emu_start(BASE + start, BASE + end, count=2000)
            assert self.u.reg_read(UC_X86_REG_RIP) == BASE + end
            rates.append(self.number())
        return rates


def timed_checks(new_recipient):
    for fps, copies, starts, extension in itertools.product((30, 60, 120), (1, 3), ((0,), (0, 5)), (False, True)):
        actor = new_recipient()
        assert actor.can_hit(67300, 1, True)
        if extension:
            actor.grant(8330500)
        transitions = []
        previous = False
        trigger_frames = {t * fps for t in starts}
        for frame in range((starts[-1] + 21) * fps):
            if frame in trigger_frames:
                for _ in range(copies):
                    actor.hit(BUFF, 67300, scale=1)
            step(actor, fps)
            effects = actor.active(BUFF)
            assert len(effects) <= 1
            if bool(effects) != previous:
                previous = bool(effects)
                transitions.append([frame, previous])
        assert len(transitions) == 2 and not previous and abs(transitions[-1][0] - (starts[-1] + 20) * fps) <= 4
        yield dict(fps=fps, copies=copies, starts=starts, extension=extension, transitions=transitions)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('exe', 'extracted', 'assets', 'npcs', 'animations', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    inputs = Inputs(args.exe, args.extracted)
    tables = inputs.x['tables']
    npc_data = json.loads(args.npcs.read_text())
    assets = json.loads(args.assets.read_text())
    regulation = inputs.x['hashes']['regulation.bin']
    assert npc_data['hashes']['regulation.bin'] == assets['hashes']['regulation.bin'] == regulation
    specs = (
        ('AttachEffectParam', args.extracted, 0x44, 'ae8128ed510a532d0fa7cb56fa9c86e4a44c9d815dd4ee01c05821d5f50a9827'),
        ('EquipParamWeapon', args.assets, 0x2a8, '28adf74850c88ca0b4bb01f355c4f1f8e1b662a56d77894ae74d591b72c1a0ea'),
        ('AtkParam_Pc', args.extracted, 0x1d0, '1ec1893420053cbfb06e3efb269ade4ba9d6a617d1d3dbb370e837847be05676'),
        ('BehaviorParam_PC', args.extracted, 0x20, 'f8fa3fd27cb98d45a3e24c69d71d8751df9202e6e379dc34fd77d4ef2e1240bb'),
        ('Bullet', args.extracted, 0x15c, 'ddce4888040a061cf982a237e8f6e3ddce5f2162a238865a072f75d27b5e9d44'),
        ('NpcParam', args.npcs, 0x350, '4bfda3f7f3588fc1b3fd5508adcff8dc35537f786bb1dcbc044218eb476c20bf'),
    )
    hashes, raw_rows = {}, {}
    for name, extract, stride, digest in specs:
        raw = extract.with_suffix('.' + name + '.param').read_bytes()
        assert sha(raw) == digest
        hashes[name] = digest
        raw_rows[name] = Inputs.table(raw, stride)
    weapons, attacks, behaviors, bullets, targets = (raw_rows[name] for name in ('EquipParamWeapon', 'AtkParam_Pc', 'BehaviorParam_PC', 'Bullet', 'NpcParam'))
    assert struct.unpack_from('<3i', raw_rows['AttachEffectParam'][ATTACH], 0xc) == (ROOT, -1, -1)
    assert all(struct.unpack_from('<i', weapons[id], 0x29c)[0] == ATTACH for id in (WEAPON, 3171000))
    root, seed, buff, leaf = (inputs.spells[str(id)] for id in (ROOT, SEED, BUFF, LEAF))
    assert root['stateInfo'] == seed['invocationConditionsStateChange1'] == STATE
    assert root['triggerAttachedWeapon'] == 1 and seed['cycleOccurrenceSpEffectId'] == 8980402
    assert (buff['spCategory'], buff['effectEndurance'], buff['weakDmgRateB'], buff['cycleOccurrenceSpEffectId']) == (160, 20, 2, LEAF)
    assert all(math.isclose(leaf[key], 1.15, abs_tol=1e-7) for key in ATTACK_RATES)
    assert assets['texts']['zh_CN']['WeaponName'][str(WEAPON)] == '黄金律法大剑'
    weak_targets = {id for id, row in targets.items() if row[0x14c] & 0x10}
    assert len(weak_targets) == 366 and len(targets) == 9587
    assert all(bool(r['isWeakB']) == (int(id) in weak_targets) for id, r in npc_data['tables']['NpcParam'].items())
    checks = {k: [] for k in ('cast', 'queue', 'filter', 'attack', 'overlap')}
    projectiles = {}
    for behavior, bullet in zip(BEHAVIORS, BULLETS):
        row = tables['BehaviorParam_PC'][str(behavior)]
        assert (row['refType'], row['refId']) == (1, bullet)
        fields = tables['Bullet'][str(bullet)]
        attack, payload = (fields[k] for k in ('atkId_Bullet', 'spEffectId0'))
        assert payload == (BUFF if bullet in (890000920, 890000923) else 0)
        mask = attacks[attack][0x81] & 7
        flags = tables['AtkParam_Pc'][str(attack)]
        assert mask == flags['selfTarget'] * 4 + flags['friendlyTarget'] * 2 + flags['opposeTarget']
        projectiles[behavior] = dict(id=bullet, attack=attack, payload=payload, targetMask=mask, radius=fields['hitRadius'])
    assert projectiles[804000000]['targetMask'] == 4 and projectiles[804000003]['targetMask'] == 2
    for bank, (digest, count) in BANKS.items():
        raw = Path(f'{args.animations}.{bank}.tae').read_bytes()
        for bound, copies in ((2, 0), (3, 1), (2, 1), (2, 3)):
            actor = Emitter(inputs)
            tae = NativeTae(actor, raw, digest, allow_duplicate_ids=(bank == 2025))
            assert tae.id == bank
            events = list(actor.charged_events(tae, SEED))
            assert len(events) == count
            for _ in range(copies):
                actor.bind(ROOT, bound)
            assert actor.ready(STATE) == bool(bound == 2 and copies)
            for clip, start, end, context in events:
                actor.requests.clear()
                actor.trigger(context, start)
                for frame in range(24):
                    actor.frame = frame
                    step(actor, 60)
                    actor.invoke(0x50aa20, [OBJ])
                assert sorted(r['behavior'] for r in actor.requests) == (list(BEHAVIORS) if bound == 2 and copies else [])
                checks['cast'].append(dict(bank=bank, clip=clip, start=round(start, 6), end=round(end, 6), copies=copies,
                                           bound=bound, emitted=[[r['frame'], r['behavior']] for r in actor.requests]))
                if bank == 2071 and bound == 2 and copies == 1 and clip == 30500:
                    for request in actor.requests:
                        emitter = ProjectileRequest(inputs, behaviors, weapons, bullets, set(BEHAVIORS))
                        emitter.send(request)
                        assert emitter.lookups == [projectiles[request['behavior']]['id']]
                        assert emitter.queued == [dict(kind=0, behavior=request['behavior'], magic=-1, bullet=-1, goods=-1, dummy=900)]
                        checks['queue'].append(dict(request=request, queued=emitter.queued[0], bullet=emitter.lookups[0]))
    print('PASS charged events and native projectile requests', len(checks['cast']), len(checks['queue']), flush=True)

    def new_recipient():
        return Recipient(inputs, attacks, weapons, targets)

    for attack, (relation, same) in itertools.product((2, *ATTACKS), [(i, False) for i in range(10)] + [(1, True)]):
        actor = new_recipient()
        allowed = actor.can_hit(attack, relation, same)
        bit = 4 if same else 2 if relation in (1, 2, 4) else 1 if relation in (6, 7, 8, 9) else 0
        assert allowed == bool(attacks[attack][0x81] & bit)
        if allowed and attack in ATTACKS[:2]:
            actor.hit(BUFF, attack, scale=1)
        for _ in range(8):
            step(actor, 60)
        received = [n['id'] for n in actor.nodes() if n['id'] in (BUFF, LEAF)]
        assert received == ([BUFF, LEAF] if allowed and attack in ATTACKS[:2] else [])
        checks['filter'].append(dict(attack=attack, relation=relation, same=same, allowed=allowed, received=received))
    for copies, weapon in itertools.product((0, 1, 3), (WEAPON, 3750000)):
        actor = new_recipient()
        assert actor.can_hit(67300, 1, True)
        for _ in range(copies):
            actor.hit(BUFF, 67300, scale=1)
        for _ in range(8):
            step(actor, 60)
        for kind in range(13):
            rates, weak = actor.packet(kind)
            enabled = copies and kind != 5
            assert rates == [1.15 if enabled else 1.0] * 5 and weak == [1, 2 if enabled else 1, 1, 1, 1, 1]
            actual = actor.weapon_rates(weapon)
            expected = (1.2 if weapon == WEAPON else 1) * weak[1]
            assert math.isclose(actual[1], expected, abs_tol=1e-7) and all(actual[i] == 1 for i in (0, 2, 3, 4, 5))
            outcomes = {id: [round(v, 6) for v in actor.target_rates(id, actual)] for id in (35000000, 30600000, 59300000, 30100100, 45100000)}
            assert all(v == [round(expected, 6) if id in weak_targets else 1] * 2 for id, v in outcomes.items())
            checks['attack'].append(dict(copies=copies, kind=kind, weapon=weapon, rates=rates, categoryB=round(actual[1], 6), targets=outcomes))
    for other, reverse in itertools.product((1730, 1768, 1836, 1870, 1875, 503501, 1660000, 1800300), (False, True)):
        actor = new_recipient()
        order = [other, BUFF] if reverse else [BUFF, other]
        for effect in order:
            actor.grant(effect)
            for _ in range(60):
                step(actor, 60)
        rates, weak = actor.packet(1)
        assert len(actor.active(order[1])) == 1 and not actor.active(order[0])
        assert bool(actor.active(LEAF)) == reverse
        if reverse:
            assert rates == [1.15] * 5 and weak[1] == 2
        checks['overlap'].append(dict(order=order, active=[n['id'] for n in actor.nodes()], rates=rates, weak=weak))
    checks['duration'] = list(timed_checks(new_recipient))
    result = dict(schema=1, exeSha256=sha(inputs.raw), regulationSha256=regulation, paramSha256=sha(inputs.param),
                  paramHashes=hashes, attach=ATTACH, weapon=WEAPON, root=ROOT, seed=SEED, buff=BUFF, leaf=LEAF,
                  duration=20, attackRate=1.15, weakRate=2, weakTargets=len(weak_targets),
                  taeHashes={bank: value[0] for bank, value in BANKS.items()}, projectiles=projectiles, checks=checks,
                  native=dict(slot='5057D0 → 50F740 → 381220', dispatch='410CA0 → 50AA20 → 3975D0',
                              queue='384340 → 383ED0 → 384BC0 → 4B77C0', selection='52CB90 → 3D1B30', receive='43BE60 → 3C80A0',
                              attack='502830 → 440970', weakHit=['43A976..43A9CE → 3C9710', '43B8F2..43B94A → 3C9710']),
                  limitations=['Explicit animation, equipment slot and impact arrivals; original relation and attack target masks are applied before an impact is supplied.',
                               'Spatial hit resolution, final damage writes and multiplayer remain untested.'], gameplayVerified=False)
    args.output.write_text(json.dumps(result, indent=2) + '\n')
    print('PASS Shared Order', {k: len(v) for k, v in checks.items()}, flush=True)


if __name__ == '__main__':
    main()
