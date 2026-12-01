"""Trace the three state-gated weapon shockwaves from charged attack to emission."""
import argparse
import itertools
import json
import math
import struct
from collections import Counter
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_XMM0, UC_X86_REG_XMM1

from effect_behavior_graph import BehaviorGraph
from native_animation_runtime import NativeTae
from native_attack_runtime import ProjectileRequest
from native_effect_runtime import BASE, OBJ, STOP, Inputs, sha
from native_self_grant_runtime import return_from_hook
from probe_friede_frost import WeaponAssembly
from probe_frayed_stance import HKS_SHA, HKX_SHA, WEAPON_SHA
from probe_random_attack_defense import PARAMS
from probe_twin_princes import FPS, SLOT, Flight

# State -> attachment, equipped property, weapon, count of animation windows.
FAMILIES = {
    2096: (9031000, 8980200, 3100000, 18),
    2200: (9111500, 8981300, 11150000, 10),
    2300: (9150400, 8981600, 15040000, 8),
}
JUDGES = {
    8891: (2096, 890000905), 8893: (2096, 890000906), 8920: (2200, 892000000),
    8940: (2300, 4195), 8941: (2300, 4196),
}
WAVES = (890000905, 890000906)
HOLY_BURSTS = tuple(range(892000000, 892000008))
EARTH_WAVE, MISSING_WAVE = 4195, 4196
EQUIPMENT = OBJ + 0x2f000
EVENT_CONTEXT = OBJ + 0xd100
ANIMATION_SHA = '806e6b218d747277ab45e14f45ca80b9ecf8c13ada22f89db2d3ef23caa62b2a'
SELECTORS = {
    30500: (22612, (5, 13, 88, 91, 95)),
    30510: (22616, (5, 13, 84, 87, 91)),
    32500: (22709, (6, 14, 94, 97, 102)),
    32510: (22713, (5, 13, 87, 90, 95)),
}
UNARMED_OR_EQUIPPED = ((0, 2, True), (1, 3, True), (1, 2, True), (3, 2, True), (1, 2, False))


def missing_row(u, wrapper):
    u.mem_write(wrapper, struct.pack('<QIB', 0, MISSING_WAVE, 4))
    return_from_hook(u, 0)


class ChargedActor(ProjectileRequest):
    def __init__(self, inputs, params, state, copies, equipped):
        super().__init__(inputs, params['BehaviorParam_PC'], params['EquipParamWeapon'], params['Bullet'],
                         range(800_000_000, 802_000_000))
        _, root, self.weapon, _ = FAMILIES[state]
        self.state = state
        self.behaviors_seen, self.fired = [], []
        for offset, callback in ((0x378, 0x905), (0x438, 0x906), (0x440, 0x910),
                                 (0x448, 0x907), (0x460, 0x911), (0x468, 0x911)):
            self.q(OBJ + 0x6000 + offset, STOP + callback)
        self.q(OBJ + 0xf000, OBJ + 0xe000)
        self.q(OBJ + 0x9000, OBJ + 0xd800)
        self.u.mem_write(EQUIPMENT + 4, struct.pack('<6i', 0, 1, 2, 0, 1, 2))
        for _ in range(copies):
            self.invoke(0x50d060, [OBJ, root, OBJ + 0xa00, -1, 0, 0x3f800000, 0, 0, equipped])
        self.invoke(0x5057d0, [OBJ, 0, OBJ + 0x6000], {UC_X86_REG_XMM1: 1})
        self.update(0)
        self.ready = bool(self.invoke(0x508e20, [OBJ, state]) & 255)
        assert self.ready == bool(copies and equipped == 2)

    def hook(self, u, address, size, user):
        pc = address - BASE
        if address == STOP + 0x202:
            return_from_hook(u, self.weapon)
        elif address == STOP + 0x910:
            return_from_hook(u, EQUIPMENT)
        elif address in (STOP + 0x905, STOP + 0x906, STOP + 0x907, STOP + 0x911):
            return_from_hook(u, {STOP + 0x905: 1, STOP + 0x906: OBJ + 0xe000,
                                 STOP + 0x907: 0, STOP + 0x911: 2}[address])
        elif pc == 0xea76f0:
            return  # Use the original weapon variation selection.
        elif pc == 0x26909a0:
            return_from_hook(u, u.reg_read(UC_X86_REG_RAX))
        elif pc == 0xe87800 and u.reg_read(UC_X86_REG_RDX) == MISSING_WAVE:
            assert MISSING_WAVE not in self.bullets
            self.lookups.append(MISSING_WAVE)
            missing_row(u, u.reg_read(UC_X86_REG_RCX))
        elif pc == 0x3975d0:
            self.fired.append(u.reg_read(UC_X86_REG_RDX) & 0xffffffff)
        else:
            if pc == 0xe6fcb0:
                self.behaviors_seen.append(u.reg_read(UC_X86_REG_RDX) & 0xffffffff)
            super().hook(u, address, size, user)

    def trigger(self, event, tae, active):
        for animation, pointer in tae.animation_entries:
            if animation != event['clip']:
                continue
            self.u.mem_write(EVENT_CONTEXT, bytes(0x40))
            while self.invoke(0x27d0400, [pointer, EVENT_CONTEXT]):
                tag, payload, _ = struct.unpack('<I4xQQ', self.u.mem_read(EVENT_CONTEXT, 24))
                if tag != 2 or bytes(self.u.mem_read(payload, len(event['payload']))) != event['payload']:
                    continue
                timing, = struct.unpack('<Q', self.u.mem_read(EVENT_CONTEXT + 0x20, 8))
                start, end = struct.unpack('<f4xf', self.u.mem_read(timing, 12))
                if (start, end) != event['times']:
                    continue
                self.behaviors_seen.clear()
                self.fired.clear()
                self.lookups.clear()
                self.queued.clear()
                self.u.mem_write(EVENT_CONTEXT + 0x18, bytes([active]))
                self.q(OBJ + 0xd018, OBJ + 0x6000)
                self.invoke(0x40cd80, [OBJ + 0xd000, EVENT_CONTEXT])
                return
        raise AssertionError(event)


class WaveFlight(Flight):
    def hook(self, u, address, size, user):
        if address == BASE + 0xe87800 and u.reg_read(UC_X86_REG_RDX) == MISSING_WAVE:
            assert MISSING_WAVE not in self.bullets
            missing_row(u, u.reg_read(UC_X86_REG_RCX))
        elif address == BASE + 0x34b930:
            return_from_hook(u)  # No scene hitbox to replace in this fixture.
        else:
            super().hook(u, address, size, user)

    def radius(self, row, elapsed):
        param = OBJ + 0x9000
        if row:
            self.u.mem_write(param, row)
        self.q(SLOT + 8, param if row else 0)
        self.u.mem_write(SLOT + 0x1c, struct.pack('<f', elapsed))
        self.invoke(0x34ca20, [SLOT])
        bits = self.u.reg_read(UC_X86_REG_XMM0) & 0xffffffff
        return struct.unpack('<f', struct.pack('<I', bits))[0]


def check_routes(graph_path, hks):
    assert sha(hks) == HKS_SHA
    graph = BehaviorGraph(graph_path)
    assert graph.metadata['hkxSha256'] == HKX_SHA
    routes = []
    for clip, (selector, slots) in SELECTORS.items():
        children = graph.children(selector)
        animations = [graph.string(graph.reference(children[slot], 'animationName')) for slot in slots]
        assert animations == [f'{prefix}_{clip:06d}' for prefix in ('a025', 'a033', 'a270', 'a274', 'a280')]
        routes.append(dict(clip=clip, selector=graph.name(selector), animations=animations))
    return routes


def animation_events(animations_path):
    bundles = json.loads(animations_path.read_text())['bundles']
    events, banks = [], {}
    for bundle in bundles:
        for track in bundle['taes']:
            for animation in track['animations']:
                for event in animation['events']:
                    if event['Type'] != 2:
                        continue
                    payload = bytes.fromhex(event['hex'])
                    if len(payload) < 16:
                        continue
                    state, = struct.unpack_from('<H', payload, 14)
                    if state not in FAMILIES:
                        continue
                    dummy, _, judge = struct.unpack_from('<3i', payload)
                    assert JUDGES[judge][0] == state and animation['ID'] in SELECTORS
                    assert bundle['sha256'] == ANIMATION_SHA
                    bank = track['ID']
                    banks[bank] = track['sha256']
                    times = struct.unpack('<2f', struct.pack('<2f', event['StartTime'], event['EndTime']))
                    events.append(dict(state=state, bank=bank, clip=animation['ID'], event=event['index'],
                                       dummy=dummy, judge=judge, times=times, payload=payload))
    assert Counter(event['state'] for event in events) == {state: family[3] for state, family in FAMILIES.items()}
    return events, banks


def check_dispatch(inputs, params, path, events, banks):
    checks = []
    groups = sorted({(event['state'], event['bank']) for event in events})
    for state, bank in groups:
        raw = Path(f'{path}.{bank}.tae').read_bytes()
        for copies, equipped, active in UNARMED_OR_EQUIPPED:
            actor = ChargedActor(inputs, params, state, copies, equipped)
            tae = NativeTae(actor, raw, banks[bank], allow_duplicate_ids=True)
            for event in events:
                if (event['state'], event['bank']) != (state, bank):
                    continue
                actor.trigger(event, tae, active)
                enabled = active and actor.ready
                behavior = 800_000_000 + event['judge'] - 8000
                bullet = JUDGES[event['judge']][1]
                if enabled:
                    assert actor.fired == [behavior] and actor.lookups == [bullet]
                    assert actor.queued == [dict(kind=0, behavior=behavior, magic=-1, bullet=-1, goods=-1,
                                                 dummy=event['dummy'])]
                else:
                    assert not (actor.fired or actor.lookups or actor.queued)
                checks.append(dict(state=state, bank=bank, clip=event['clip'], event=event['event'],
                                   copies=copies, equipped=equipped, active=active, ready=actor.ready,
                                   behavior=actor.fired[0] if enabled else None, bullet=bullet if enabled else None))
    return checks


def check_projectiles(inputs, params, raw_bullets):
    bullets = params['Bullet']
    lookup = WeaponAssembly(inputs, {10: raw_bullets})
    checks, mapping = [], {}
    for bullet in (*WAVES, *HOLY_BURSTS, EARTH_WAVE, MISSING_WAVE):
        lookup.invoke(0xe87800, [OBJ + 0xa000, bullet])
        pointer, key = struct.unpack('<Qi', lookup.u.mem_read(OBJ + 0xa000, 12))
        assert key == bullet and bool(pointer) == (bullet != MISSING_WAVE)
        if pointer:
            assert lookup.u.mem_read(pointer, 0x15c) == bullets[bullet]
        for fps in FPS:
            actor = WaveFlight(inputs, bullets, bullet, 0)
            frames = actor.emit(fps)
            count = 5 if bullet == HOLY_BURSTS[0] else int(bool(pointer))
            assert frames == [0] * count
            row = dict(bullet=bullet, fps=fps, rowPresent=bool(pointer), emitted=count)
            if pointer:
                attack, = struct.unpack_from('<i', bullets[bullet])
                assert actor.attack_setup(bullet)[0]['id'] == attack
                child_raw = actor.invoke(0x362eb0, [OBJ + 0xd000, bullet]) & 0xffffffff
                child = struct.unpack('<i', struct.pack('<I', child_raw))[0]
                expected_child = bullet + 1 if bullet in HOLY_BURSTS[:-1] else -1
                assert child == expected_child
                setup = actor.attacks[0]
                row.update(attack=attack, startRadius=setup['radius'], child=child)
                mapping[bullet] = attack
            checks.append(row)
    tables = inputs.x['tables']
    for bullet, attack in mapping.items():
        expected_attack = 880000905 if bullet in WAVES else 880000920 if bullet in HOLY_BURSTS else 880000700
        assert attack == expected_attack
        if bullet != EARTH_WAVE:
            hit = tables['AtkParam_Pc'][str(attack)]
            assert all(hit[key] == 0 for key in ('atkPhys', 'atkMag', 'atkFire', 'atkThun',
                                                 'atkPhysCorrection', 'atkMagCorrection', 'atkFireCorrection', 'atkThunCorrection'))
            assert hit['atkDark'] > 0
    return checks


def check_radii(inputs, bullets):
    checks = []
    for bullet in (WAVES[0], HOLY_BURSTS[1], EARTH_WAVE, MISSING_WAVE):
        actor = WaveFlight(inputs, bullets, bullet, 0)
        for elapsed in (0, .015, .03, .045, .06, .12, .2):
            radius = actor.radius(bullets.get(bullet), elapsed)
            expected = {WAVES[0]: .5, HOLY_BURSTS[1]: 1.5,
                        EARTH_WAVE: .1 + 4.4 * min(elapsed / .06, 1), MISSING_WAVE: 0}[bullet]
            assert math.isclose(radius, expected, abs_tol=1e-6)
            if bullet != MISSING_WAVE:
                actor.attacks.clear()
                actor.invoke(0x3632f0, [SLOT, OBJ + 0x8000])
                assert math.isclose(actor.attacks[0]['radius'], radius, abs_tol=1e-6)
            checks.append(dict(bullet=bullet, elapsed=elapsed, radius=round(radius, 6)))
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('exe', 'extracted', 'assets', 'animations', 'behavior', 'hks', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    inputs = Inputs(args.exe, args.extracted)
    paths = {name: (args.extracted, *PARAMS[name]) for name in ('AttachEffectParam', 'AtkParam_Pc', 'BehaviorParam_PC', 'Bullet')}
    paths['EquipParamWeapon'] = (args.assets, 0x2a8, WEAPON_SHA)
    params, raw, hashes = {}, {}, {}
    for name, (path, stride, digest) in paths.items():
        raw[name] = path.with_suffix(f'.{name}.param').read_bytes()
        assert sha(raw[name]) == digest
        params[name] = inputs.table(raw[name], stride)
        hashes[name] = digest
    for state, (attach, root, weapon, _) in FAMILIES.items():
        assert struct.unpack_from('<i', params['EquipParamWeapon'][weapon], 0x29c)[0] == attach
        assert struct.unpack_from('<3i', params['AttachEffectParam'][attach], 0xc) == (root, -1, -1)
        row = inputs.spells[str(root)]
        assert (row['stateInfo'], row['triggerAttachedWeapon'], row['effectEndurance']) == (state, 1, -1)
    for judge, (_, bullet) in JUDGES.items():
        row = inputs.x['tables']['BehaviorParam_PC'][str(800_000_000 + judge - 8000)]
        assert (row['refType'], row['refId']) == (1, bullet)
    routes = check_routes(args.behavior, args.hks.read_bytes())
    events, banks = animation_events(args.animations)
    checks = dict(projectiles=check_projectiles(inputs, params, raw['Bullet']),
                  radii=check_radii(inputs, params['Bullet']))
    print('PASS projectile and radius checks', flush=True)
    checks['dispatch'] = check_dispatch(inputs, params, args.animations, events, banks)
    result = dict(schema=1, gameplayVerified=False, regulationSha256=inputs.x['hashes']['regulation.bin'],
                  exeSha256=sha(inputs.raw), paramSha256=sha(inputs.param), paramHashes=hashes,
                  hksSha256=HKS_SHA, hkxSha256=HKX_SHA, animationSha256=ANIMATION_SHA, banks=banks,
                  effects={attach: dict(root=root, weapon=weapon, state=state)
                           for state, (attach, root, weapon, _) in FAMILIES.items()},
                  routes=routes, checks=checks)
    args.output.write_text(json.dumps(result, indent=2) + '\n')
    print('PASS charged weapon shockwaves', {key: len(rows) for key, rows in checks.items()}, flush=True)


if __name__ == '__main__':
    main()
