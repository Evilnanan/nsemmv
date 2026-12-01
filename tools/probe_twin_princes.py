"""Trace Twin Princes' successive-hit counter and projectile emission on PC."""
import argparse
import itertools
import json
import struct
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_R8,
    UC_X86_REG_R9, UC_X86_REG_RSP, UC_X86_REG_XMM1, UC_X86_REG_XMM2,
)

from native_attack_runtime import ProjectileRequest
from native_effect_runtime import BASE, OBJ, STOP, Chain, Inputs, sha
from native_hit_runtime import LocalAilmentActor
from native_self_grant_runtime import return_from_hook
from probe_friede_frost import WeaponAssembly
from probe_shared_order import Recipient

ATTACH, MISSING_ATTACH_ROOT = 9040603, 8981505
WEAPON, CONTROL = 3560000, 3750000
ROOT, LEAF, BEHAVIOR = 1092460, 1092461, 890000902
PARENT, CHILD, ATTACK = 300003000, 300003001, 2310736
THRESHOLD, LANE = 25, 7
SEARCH_RADIUS, MAX_TARGETS, SHOTS_PER_TARGET = 10, 3, 3
FPS = (30, 60, 120)
COUNTER = OBJ + 0xa000
SLOT, TARGETS = OBJ + 0x4000, OBJ + 0xa000


class CounterActor(LocalAilmentActor):
    def __init__(self, inputs, copies):
        self.frame = -1
        self.requests, self.reclaimed = [], []
        super().__init__(inputs)
        self.q(OBJ + 0x18, COUNTER)
        self.q(OBJ + 0xf000, OBJ + 0xe000)
        self.q(COUNTER, OBJ)
        self.q(COUNTER + 0x38, 10)
        self.q(COUNTER + 0x188, 10)
        for lane in range(10):
            slot, storage = COUNTER + 0x40 + lane * 0x20, OBJ + 0xb000 + lane * 0x100
            self.q(slot + 8, storage)
            self.q(slot + 0x10, storage)
            self.q(slot + 0x18, storage + 0x100)
        for _ in range(copies):
            self.grant(ROOT)

    def hook(self, u, address, size, user):
        pc = address - BASE
        if address == STOP + 0x108:
            pointer = u.reg_read(UC_X86_REG_RDX)
            assert OBJ + 0x20000 <= pointer < OBJ + 0x40000 and pointer not in self.reclaimed
            self.reclaimed.append(pointer)
            return_from_hook(u)
        elif pc == 0x214e8d0 and self.reclaimed:
            assert u.reg_read(UC_X86_REG_RCX) == 0x88
            return_from_hook(u, self.reclaimed.pop())
        elif pc == 0x3ced90:
            return_from_hook(u, OBJ + 0xd800)
        elif pc == 0x3975d0:
            stack = u.reg_read(UC_X86_REG_RSP)
            behavior = u.reg_read(UC_X86_REG_RDX) & 0xffffffff
            slot = u.reg_read(UC_X86_REG_R8) & 0xffffffff
            payload = bytes(u.mem_read(u.reg_read(UC_X86_REG_R9), 18)).hex()
            args = [struct.unpack('<I', u.mem_read(stack + 0x28 + i * 8, 4))[0] for i in range(5)]
            assert behavior == BEHAVIOR and slot == 0xffffffff
            self.requests.append(dict(frame=self.frame, behavior=behavior, slot=slot, payload=payload, args=args))
            return_from_hook(u, 1)
        else:
            super().hook(u, address, size, user)

    def points(self, lane=LANE):
        return self.invoke(0x50e570, [COUNTER, lane]) & 0xffffffff

    def add(self, amount):
        self.invoke(0x50e240, [COUNTER, LANE, amount])

    def tick(self, fps, frame):
        self.frame = frame
        self.qualify()
        self.update(1 / fps)
        self.invoke(0x50aa20, [OBJ])

    def run(self, fps, frames, marks=(), set_points=None):
        changes = []
        previous = None
        for frame in range(frames):
            if frame in marks:
                self.grant(6909)
            if set_points and frame in set_points:
                self.add(set_points[frame] - self.points())
            self.tick(fps, frame)
            lease = [row for row in self.nodes() if row['id'] == LEAF]
            assert len(lease) <= 1
            state = self.points(), bool(lease)
            if state != previous:
                changes.append(dict(frame=frame, points=state[0], lease=lease[0]['lifetime'] if lease else None))
                previous = state
        return changes


class Flight(Chain):
    def __init__(self, inputs, bullets, bullet, count):
        super().__init__(inputs)
        self.bullets = bullets
        self.frame, self.shots, self.attacks = 0, [], []
        self.u.mem_write(SLOT + 0x329, b'\1')
        self.u.mem_write(SLOT + 0x334, struct.pack('<I', bullet))
        self.u.mem_write(SLOT + 0x494, b'\1')
        self.q(SLOT + 0x478, TARGETS)
        self.q(SLOT + 0x480, TARGETS + count * 0x50)
        for index in range(count):
            self.u.mem_write(TARGETS + index * 0x50, struct.pack('<B7xQ', 3, 0x100 + index))

    def hook(self, u, address, size, user):
        pc = address - BASE
        if pc == 0xe87800:
            id = u.reg_read(UC_X86_REG_RDX) & 0xffffffff
            row, wrapper = OBJ + 0xe900, u.reg_read(UC_X86_REG_RCX)
            u.mem_write(row, self.bullets[id])
            u.mem_write(wrapper, struct.pack('<QI', row, id))
            return_from_hook(u, wrapper)
        elif pc == 0x3473d0:
            self.shots.append(self.frame)
            pointer = u.reg_read(UC_X86_REG_RDX)
            self.q(pointer, len(self.shots))
            return_from_hook(u, pointer)
        elif pc == 0x34a890:
            id = u.reg_read(UC_X86_REG_RDX) & 0xffffffff
            radius = struct.unpack('<f', (u.reg_read(UC_X86_REG_XMM2) & 0xffffffff).to_bytes(4, 'little'))[0]
            self.attacks.append(dict(id=id, radius=round(radius, 6)))
            return_from_hook(u)
        elif pc == 0x26909a0:
            return_from_hook(u, u.reg_read(UC_X86_REG_RAX))
        elif pc in (0x34ad90, 0x34b130, 0x34dc70):
            return_from_hook(u)
        else:
            super().hook(u, address, size, user)

    def emit(self, fps):
        for self.frame in range(fps):
            self.invoke(0x343280, [SLOT], {UC_X86_REG_XMM1: 1 / fps})
        return self.shots

    def route(self, count):
        destination = OBJ + 0x8300
        chosen = []
        for index in range(count):
            result = self.invoke(0x344150, [SLOT, destination, index])
            assert result == destination
            tag, identity = struct.unpack('<B7xQ', self.u.mem_read(destination, 16))
            assert tag == 3
            chosen.append(identity - 0x100)
        return chosen

    def attack_setup(self, id):
        param = OBJ + 0x9000
        self.u.mem_write(param, self.bullets[id])
        self.q(SLOT + 8, param)
        self.invoke(0x362c10, [SLOT, OBJ + 0x8000])
        return self.attacks


class PlayerTargetScan(Flight):
    ACTOR, REGION, PARAM, WRAPPER, MANIPULATOR = (OBJ + i for i in (0x6000, 0x8000, 0xd000, 0xd400, 0xd800))
    WORLD, CANDIDATES, ALLOCATOR, POINTERS = (OBJ + i for i in (0x10000, 0x30000, 0x37000, 0x38000))
    TRANSFORM = OBJ + 0xf000

    def __init__(self, inputs, bullets, candidates):
        super().__init__(inputs, bullets, PARENT, 0)
        self.q(SLOT + 0x488, TARGETS + 0x50 * 16)
        self.q(self.ACTOR + 0x60, self.MANIPULATOR + 0x100)
        self.q(self.MANIPULATOR + 0x4c0, self.MANIPULATOR)
        vtable = 0x2c0a9c0  # PlayerPadManipulator
        assert struct.unpack('<Q', inputs.pe.get_data(vtable + 0xc0, 8))[0] == BASE + 0x3bc5c0
        self.q(self.MANIPULATOR, BASE + vtable)
        self.q(self.MANIPULATOR + 0xa8, self.ACTOR)
        self.u.mem_write(self.ACTOR + 0x74, b'\1')
        self.q(self.REGION, self.REGION + 0x400)
        self.q(self.REGION + 0x400, STOP + 0x901)
        self.q(self.REGION + 0x410, STOP + 0x902)
        self.q(self.ALLOCATOR, self.ALLOCATOR + 0x100)
        for offset, hook in ((0x118, 0x903), (0x150, 0x904), (0x168, 0x905)):
            self.q(self.ALLOCATOR + offset, STOP + hook)
        self.u.mem_write(self.WORLD + 0x16438, struct.pack('<i', 1))
        self.q(self.WORLD + 0x16440, self.REGION)
        self.q(self.WORLD + 0x9910, self.WORLD + 0x400)
        self.u.mem_write(self.WORLD + 0x520, struct.pack('<i', 4))
        self.mapped(self.u, 0, BASE + 0x3c0f0a8, 8, 0, None)
        self.q(BASE + 0x3c0f0a8, self.WORLD)
        self.u.mem_write(self.PARAM, bullets[PARENT])
        self.u.mem_write(self.WRAPPER, struct.pack('<QI', self.PARAM, PARENT))
        self.positions = {self.ACTOR: (0, 0, 0)}
        self.requests = []
        for index, (position, team) in enumerate(candidates):
            actor = self.CANDIDATES + index * 0x400
            self.positions[actor] = position
            self.q(actor + 8, 0x100 + index)
            self.u.mem_write(actor + 0x74, bytes([team]))

    def hook(self, u, address, size, user):
        pc = address - BASE
        rcx, rdx = (u.reg_read(reg) for reg in (UC_X86_REG_RCX, UC_X86_REG_RDX))
        if address == STOP + 0x901:
            return_from_hook(u, len(self.positions) - 1)
        elif address == STOP + 0x902:
            return_from_hook(u, self.CANDIDATES + rdx * 0x400)
        elif address == STOP + 0x903:
            u.mem_write(rdx, struct.pack('<I', 32))
            return_from_hook(u, rdx)
        elif address == STOP + 0x904:
            return_from_hook(u, self.POINTERS + 0x200)
        elif address == STOP + 0x905:
            return_from_hook(u)
        elif pc == 0x214f3e0:
            return_from_hook(u, self.ALLOCATOR)
        elif pc == 0x51b800:
            # Preserve the original visitor and provide space for its accepted actors.
            for offset, value in ((0x50, self.POINTERS), (0x58, self.POINTERS), (0x60, self.POINTERS + 0x100)):
                self.q(rdx + offset, value)
        elif pc == 0x3bc5c0:
            settings = u.reg_read(UC_X86_REG_R9)
            fields = struct.unpack('<5f', u.mem_read(settings, 20))
            self.requests.append([u.reg_read(UC_X86_REG_R8), *fields])
        elif pc in (0x3d45a0, 0x3d3ad0):
            return_from_hook(u)  # supplied actors are eligible for relation and distance checks
        elif pc == 0x3d4180:
            return_from_hook(u, int(rcx == self.ACTOR))
        elif pc == 0x367a30:
            u.mem_write(rdx, struct.pack('<4f', 0, 0, 1, 0))
            return_from_hook(u, rdx)
        elif pc == 0x3d14f0:
            u.mem_write(rdx, struct.pack('<16f', *(int(i % 5 == 0) for i in range(16))))
            return_from_hook(u, rdx)
        elif pc == 0x3d0e60:
            u.mem_write(rdx, struct.pack('<4f', *self.positions[rcx], 1))
            return_from_hook(u, rdx)
        elif pc == 0x349790:
            assert rdx >= 0x100
            u.mem_write(rcx, struct.pack('<B7xQ', 3, rdx) + bytes(0x40))
            return_from_hook(u, rcx)
        elif pc == 0x348ee0:
            id, = struct.unpack('<Q', u.mem_read(rcx + 8, 8))
            position = self.positions[self.CANDIDATES + (id - 0x100) * 0x400]
            u.mem_write(rdx, struct.pack('<4f', *position, 1))
            return_from_hook(u, rdx)
        else:
            super().hook(u, address, size, user)

    def scan(self):
        self.invoke(0x340a10, [SLOT + 0x330, self.WRAPPER, self.ACTOR, self.TRANSFORM, 0, 0])
        begin, end = struct.unpack('<2Q', self.u.mem_read(SLOT + 0x478, 16))
        return [struct.unpack('<B7xQ', self.u.mem_read(item, 16)) for item in range(begin, end, 0x50)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('exe', 'extracted', 'assets', 'reinforce', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    inputs = Inputs(args.exe, args.extracted)
    tables = inputs.x['tables']
    assets = json.loads(args.assets.read_text())
    regulation = inputs.x['hashes']['regulation.bin']
    assert assets['hashes']['regulation.bin'] == json.loads(args.reinforce.read_text())['hashes']['regulation.bin'] == regulation
    specs = (
        ('EquipParamWeapon', args.assets, 0x2a8, '28adf74850c88ca0b4bb01f355c4f1f8e1b662a56d77894ae74d591b72c1a0ea'),
        ('ReinforceParamWeapon', args.reinforce, 0, '3d21d0bb1803fbe9df43b083414e365bdd62fa9d13e71c5282898136caae48fd'),
        ('BehaviorParam_PC', args.extracted, 0x20, 'f8fa3fd27cb98d45a3e24c69d71d8751df9202e6e379dc34fd77d4ef2e1240bb'),
        ('AtkParam_Pc', args.extracted, 0x1d0, '1ec1893420053cbfb06e3efb269ade4ba9d6a617d1d3dbb370e837847be05676'),
        ('Bullet', args.extracted, 0x15c, 'ddce4888040a061cf982a237e8f6e3ddce5f2162a238865a072f75d27b5e9d44'),
    )
    raw, hashes, rows = {}, {}, {}
    for name, path, stride, digest in specs:
        raw[name] = path.with_suffix(f'.{name}.param').read_bytes()
        assert sha(raw[name]) == digest
        hashes[name] = digest
        if stride:
            rows[name] = inputs.table(raw[name], stride)
    weapons, bullets, attacks = (rows[name] for name in ('EquipParamWeapon', 'Bullet', 'AtkParam_Pc'))
    assert struct.unpack_from('<i', weapons[WEAPON], 0x29c)[0] == ATTACH
    assert tables['AttachEffectParam'][str(ATTACH)]['passiveSpEffectId_1'] == MISSING_ATTACH_ROOT
    assert MISSING_ATTACH_ROOT not in inputs.rows
    root, leaf = (inputs.spells[str(id)] for id in (ROOT, LEAF))
    assert (root['stateInfo'], root['accumuOverVal'], root['accumuOverFireId']) == (310, THRESHOLD, LEAF)
    assert (root['accumuVal'], root['motionInterval']) == (-2, 1)
    assert (leaf['stateInfo'], leaf['effectEndurance'], leaf['motionInterval'], leaf['behaviorId']) == (275, 1.5, 5, BEHAVIOR)
    assert assets['texts']['zh_CN']['WeaponName'][str(WEAPON)] == '孪生王子大剑'
    checks = {name: [] for name in ('assembly', 'markers', 'schedules', 'rearm', 'queue', 'shots', 'route', 'relations', 'scans')}
    assembly = WeaponAssembly(inputs, {0: raw['EquipParamWeapon'], 4: raw['ReinforceParamWeapon']})
    for weapon in (WEAPON, WEAPON + 1, WEAPON + 2, CONTROL):
        actual = assembly.effects(weapon)
        assert actual['passive'] == ([] if weapon == CONTROL else [ROOT])
        checks['assembly'].append(actual)
    for copies, marker in itertools.product((0, 1, 3), range(6900, 6910)):
        actor = CounterActor(inputs, copies)
        for frame in range(5):
            actor.tick(60, frame)
        actor.grant(marker)
        for frame in range(5, 8):
            actor.tick(60, frame)
        counters = [actor.points(lane) for lane in range(10)]
        weight = inputs.spells[str(marker)]['accumuVal']
        expected = [0] * 10
        expected[LANE] = weight if copies else 0
        assert weight == 2 * (marker - 6899) and counters == expected and not actor.requests
        checks['markers'].append(dict(copies=copies, marker=marker, points=weight, counters=counters))
    for fps, copies, case in itertools.product(FPS, (0, 1, 3), ('below', 'threshold', 'sustained', 'separated')):
        actor = CounterActor(inputs, copies)
        increments = {fps // 2: THRESHOLD - (case == 'below')} if copies and case in ('below', 'threshold') else None
        marks = {'sustained': range(fps // 4, 6 * fps, fps // 5), 'separated': (fps // 4, 2 * fps)}.get(case, ())
        changes = actor.run(fps, 7 * fps if case == 'sustained' else 5 * fps, marks, increments)
        expected = (0 if case == 'below' else 2 if case == 'sustained' else 1) if copies else 0
        assert len(actor.requests) == expected
        if case == 'threshold' and copies:
            assert [x['points'] for x in changes] == [0, 25, 23, 21, 21, 19, 17]
            assert actor.requests[0]['frame'] == fps // 2 + 1
        if case == 'sustained' and copies:
            first, second = [request['frame'] for request in actor.requests]
            assert abs(second - first - 5 * fps) <= 1
        row = dict(fps=fps, copies=copies, case=case, changes=changes, requests=actor.requests)
        if copies == 3:
            first = next(r for r in checks['schedules'] if r['fps'] == fps and r['copies'] == 1 and r['case'] == case)
            assert row == {**first, 'copies': 3}
        checks['schedules'].append(row)
    for fps, gap in itertools.product(FPS, (1, 2, 2.75, 3, 5)):
        actor = CounterActor(inputs, 1)
        changes = actor.run(fps, 8 * fps, set_points={fps // 2: 25, int((0.5 + gap) * fps): 25})
        frames = [r['frame'] for r in actor.requests]
        assert len(frames) == (1 if gap <= 2 else 2)
        if gap == 2.75:
            assert abs((frames[1] - frames[0]) / fps - gap) <= 1 / fps
        checks['rearm'].append(dict(fps=fps, gap=gap, frames=frames, changes=changes))
    print('PASS weapon assembly and combo counter', flush=True)

    request = next(r['requests'][0] for r in checks['schedules'] if r['requests'])
    network = ProjectileRequest(inputs, rows['BehaviorParam_PC'], weapons, bullets, {BEHAVIOR})
    network.send(request)
    assert network.lookups == [PARENT]
    assert network.queued == [dict(kind=0, behavior=BEHAVIOR, magic=-1, bullet=-1, goods=-1, dummy=90)]
    behavior = tables['BehaviorParam_PC'][str(BEHAVIOR)]
    assert (behavior['refType'], behavior['refId']) == (1, PARENT)
    checks['queue'].append(dict(request=request, bullet=PARENT, queued=network.queued[0]))
    for bullet, fps, targets in itertools.product((PARENT, CHILD), FPS, (0, 1, 2, 3, 10)):
        flight = Flight(inputs, bullets, bullet, targets)
        shots = flight.emit(fps)
        expected = 3 * targets if bullet == PARENT else 1
        assert shots == [0] * expected
        child = flight.invoke(0x362eb0, [OBJ + 0xd000, bullet]) & 0xffffffff
        assert child == (CHILD if bullet == PARENT else 0xffffffff)
        attack_setup = flight.attack_setup(bullet)
        assert attack_setup == [dict(id=ATTACK, radius=0.05 if bullet == PARENT else 0.1)]
        checks['shots'].append(dict(bullet=bullet, fps=fps, targets=targets, shots=len(shots), attack=attack_setup[0], child=child))
    for targets in (1, 2, 3, 10):
        route = Flight(inputs, bullets, PARENT, targets).route(3 * targets)
        assert route == list(range(targets)) * 3
        checks['route'].append(dict(targets=targets, route=route))
    combat = Recipient(inputs, attacks, weapons, {})
    assert attacks[ATTACK][0x81] & 7 == 1
    for relation, same in [*((i, False) for i in range(10)), (1, True)]:
        allowed = combat.can_hit(ATTACK, relation, same)
        assert allowed == (not same and relation in (6, 7, 8, 9))
        checks['relations'].append(dict(relation=relation, same=same, allowed=allowed))
    scan_cases = (
        ([], []),
        ([((1, 0, 0), 6)], [0]),
        ([((d, 0, 0), 6) for d in (9.9, 10, 10.001, 11)], [0, 1]),
        ([((d, 0, 0), 6) for d in (7, 5, 1, 3, 4)], [2, 3, 4]),
        ([((1, 0, 0), 1), ((2, 0, 0), 6), ((3, 0, 0), 2)], [1]),
        ([(p, 6) for p in ((0, 0, -7), (0, 0, 4), (0, 3, 0), (0, -2, 0), (-1, 0, 0))], [4, 3, 2]),
        ([(p, 6) for p in ((6, 8, 0), (6, 8.001, 0), (0, 0, 0), (-10, 0, 0))], [0, 3]),
        ([(p, 6) for p in ((0, 0, -10), (0, 0, -10.001), (0, 0, 9.95))], [2, 0]),
        ([((i, 0, 0), team) for i, team in enumerate((0, 2, 3, 4, 5), 1)], []),
    )
    for fps, (candidates, chosen) in itertools.product(FPS, scan_cases):
        scan = PlayerTargetScan(inputs, bullets, candidates)
        assert scan.scan() == ([(3, 0x100 + i) for i in chosen] or [(0, 0xffffffffffffffff)])
        assert scan.requests == [[MAX_TARGETS, SEARCH_RADIUS, 360, 360, 360, 360]]
        expected = SHOTS_PER_TARGET * max(1, len(chosen))
        assert scan.emit(fps) == [0] * expected
        checks['scans'].append(dict(fps=fps, candidates=candidates, chosen=chosen,
                                    defaultTarget=not chosen, shots=expected, settings=scan.requests[0]))

    attack = tables['AtkParam_Pc'][str(ATTACK)]
    assert [attack[k] for k in ('atkPhys', 'atkMag', 'atkFire', 'atkThun', 'atkDark')] == [0, 0, 0, 0, 55]
    assert attack['atkDarkCorrection'] == 130 and all(attack[f'spEffectId{i}'] == -1 for i in range(5))
    assert [bullets[b][0x92] for b in (PARENT, CHILD)] == [2, 0]
    assert [struct.unpack_from('<H', bullets[b], 0x80)[0] for b in (PARENT, CHILD)] == [3, 1]
    result = dict(schema=1, gameplayVerified=False, regulationSha256=regulation, exeSha256=sha(inputs.raw),
                  paramSha256=sha(inputs.param), paramHashes=hashes, attach=ATTACH, missingAttachRoot=MISSING_ATTACH_ROOT,
                  weapon=WEAPON, root=ROOT, leaf=LEAF, threshold=THRESHOLD, pointsPerSecond=-2,
                  sustainedInterval=5, shotsPerTarget=SHOTS_PER_TARGET, searchRadius=SEARCH_RADIUS,
                  maxTargets=MAX_TARGETS, shotsWithoutTarget=SHOTS_PER_TARGET, behavior=BEHAVIOR, bullets=[PARENT, CHILD],
                  attack=dict(id=ATTACK, darkBase=55, darkCorrection=130), checks=checks,
                  limits=['Combat marker arrival, actor identity, scene population, viability flags and actor transforms are supplied.',
                          'Complete scene scheduling, homing movement, parent-to-child creation, damage and multiplayer are outside the replay.'])
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n')
    print('PASS Twin Princes', {key: len(value) for key, value in checks.items()}, flush=True)


if __name__ == '__main__':
    main()
