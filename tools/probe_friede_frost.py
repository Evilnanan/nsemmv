"""Measure Friede's weapon assembly and frost response using the frost hit fixture."""
import itertools
import json
import math
import struct

from unicorn.x86_const import UC_X86_REG_RBP, UC_X86_REG_RDX, UC_X86_REG_RDI, UC_X86_REG_RIP, UC_X86_REG_RSI

from native_effect_runtime import BASE, OBJ, STOP, Chain, sha
from native_self_grant_runtime import return_from_hook

WEAPON = 10180000
ATTACH = 9040602
ROOT, LEAF = 8981910, 8981911
MARKER = 503
ATTACK_RATES = ('physicsAttackRate', 'magicAttackRate', 'fireAttackRate', 'thunderAttackRate', 'darkAttackRate')


class WeaponAssembly(Chain):
    def __init__(self, inputs, tables):
        super().__init__(inputs)
        self.tables = {}
        self.mapped(self.u, 0, BASE + 0x3c28880, 8, 0, None)
        self.q(BASE + 0x3c28880, OBJ + 0x7000)
        for kind, raw in tables.items():
            count, = struct.unpack_from('<H', raw, 10)
            offset = (len(raw) + 15) & ~15
            start = 0x40000000 + kind * 0x1000000
            self.u.mem_map(start, (offset + count * 8 + 0x3000) & ~4095)
            base = start + 0x1000
            self.u.mem_write(base, raw)
            self.u.mem_write(base - 16, struct.pack('<ii', offset, count))
            index = sorted((struct.unpack_from('<i', raw, 0x40 + i * 24)[0], i) for i in range(count))
            self.u.mem_write(base + offset, b''.join(struct.pack('<ii', *row) for row in index))
            self.tables[kind] = start
            self.q(start + 0x80, start + 0x100)
            self.q(start + 0x180, base)

    def hook(self, u, address, size, user):
        if address == BASE + 0xe9e680:
            return_from_hook(u, self.tables[u.reg_read(UC_X86_REG_RDX)])
        elif address == BASE + 0x6a307e:
            u.reg_write(UC_X86_REG_RIP, STOP)
        else:
            super().hook(u, address, size, user)

    def effects(self, weapon):
        frame, result = OBJ + 0xa100, OBJ + 0xb000
        self.u.mem_write(result, bytes(0x200))
        self.u.mem_write(frame - 0x19, bytes(48))
        self.invoke(0xea7fc0, [frame - 0x19, weapon])
        raw_id, = struct.unpack('<i', self.u.mem_read(frame - 1, 4))
        for register, value in ((UC_X86_REG_RBP, frame), (UC_X86_REG_RDI, result), (UC_X86_REG_RSI, 0)):
            self.u.reg_write(register, value)
        self.invoke(0x6a2eea, [0])
        counts = self.u.mem_read(result + 0xf0, 2)
        passive, hit = [list(struct.unpack(f'<{count}i', self.u.mem_read(result + offset, count * 4))) if count else []
                        for offset, count in zip((0x60, 0xa8), counts)]
        return dict(weapon=weapon, reinforceId=raw_id, passive=passive, hit=hit)


def active(actor):
    return [node for node in actor.nodes() if node['id'] == LEAF and not node['flags'] & 0x800c0003]


def step(actor, fps):
    actor.qualify()
    actor.update(1 / fps)


def attack_rates(actor):
    actor.attack = 40000
    rates = []
    for kind in range(13):
        actor.u.mem_write(OBJ + 0x800, bytes(0x400))
        rates.append(Chain.attack(actor, kind))
    return rates


def probe_friede_frost(inputs, assets_path, reinforce_path, output, hit_class, onset_class):
    tables = (('EquipParamWeapon', assets_path), ('ReinforceParamWeapon', reinforce_path))
    raw = {name: path.with_suffix(f'.{name}.param').read_bytes() for name, path in tables}
    expected = {'EquipParamWeapon': '28adf74850c88ca0b4bb01f355c4f1f8e1b662a56d77894ae74d591b72c1a0ea',
                'ReinforceParamWeapon': '3d21d0bb1803fbe9df43b083414e365bdd62fa9d13e71c5282898136caae48fd'}
    regulation = inputs.x['hashes']['regulation.bin']
    assert {name: sha(value) for name, value in raw.items()} == expected
    assert all(json.loads(path.read_text())['hashes']['regulation.bin'] == regulation for _, path in tables)
    weapon = inputs.table(raw['EquipParamWeapon'], 0x2a8)[WEAPON]
    assert struct.unpack_from('<i', weapon, 0x29c)[0] == ATTACH
    assert struct.unpack_from('<i', weapon, 0x50)[0] == ROOT
    root, leaf = (inputs.spells[str(effect)] for effect in (ROOT, LEAF))
    marker = inputs.spells[str(MARKER)]
    assert root['invocationConditionsStateChange1'] == marker['stateInfo'] == 2280
    assert root['cycleOccurrenceSpEffectId'] == LEAF and leaf['effectEndurance'] == 30
    assert all(math.isclose(leaf[key], 1.3, abs_tol=1e-7) for key in ATTACK_RATES)
    assert inputs.x['tables']['Bullet']['1010']['spEffectId0'] == MARKER
    checks = dict(assembly=[], hit=[], recipients=[], lifecycle=[])
    assembly = WeaponAssembly(inputs, {0: raw['EquipParamWeapon'], 4: raw['ReinforceParamWeapon']})
    for base, level in itertools.product((WEAPON, 1000000, 4600000), range(6)):
        row = assembly.effects(base + level)
        if base == WEAPON:
            assert row['passive'] == [ROOT] and row['hit'] == ([2, 107513] if level == 0 else [107510])
        else:
            assert ROOT not in row['passive'] and all(id not in (107510, 107513) for id in row['hit'])
        checks['assembly'].append(row)
    assembled = checks['assembly'][0]['passive'][0]
    build_values = {107510: 45, 107513: 62}
    for id, (resistance, correction) in itertools.product(build_values, ((1, 1), (500, .5), (500, 1))):
        actor = onset_class(resistance)
        actor.hit(id, 1900000, scale=correction)
        after = actor.remaining()
        for frame in range(10):
            actor.frame = frame
            step(actor, 60)
            actor.invoke(0x50a8d0, [OBJ])
        assert len(actor.shots) == (1 if resistance == 1 else 0)
        assert after == (resistance if resistance == 1 else resistance - int(build_values[id] * correction))
        if resistance == 1:
            assert actor.shots[0]['behavior'] == 2101
        checks['hit'].append(dict(effect=id, resistance=resistance, correction=correction, remaining=after, shots=actor.shots))

    def equip(copies, relation=6, same=False):
        actor = hit_class()
        actor.u.mem_write(OBJ + 0x62074, bytes([relation]))
        actor.u.mem_write(OBJ + 0x6074, b'\1')
        actor.same = same
        for _ in range(copies):
            actor.grant(assembled)
        actor.qualify()
        actor.update(0)
        return actor

    for copies, (relation, same) in itertools.product((0, 1, 3), [(id, False) for id in range(10)] + [(1, True)]):
        actor = equip(copies, relation, same)
        actor.hit()
        notified = any(node['id'] == MARKER for node in actor.nodes())
        for _ in range(8):
            step(actor, 60)
        eligible = same or relation in (6, 7, 8, 9)
        enabled = bool(copies and eligible)
        assert notified == eligible and len(active(actor)) == int(enabled)
        rates = attack_rates(actor)
        for kind, channels in enumerate(rates):
            assert all(math.isclose(value, 1.3 if enabled and kind != 5 else 1, abs_tol=1e-7) for value in channels)
        checks['recipients'].append(dict(copies=copies, relation=relation, same=same, notified=notified,
                                         active=active(actor), rates=[[round(value, 5) for value in row] for row in rates]))
    print('PASS Friede assembly, buildup and receiver', *(len(checks[k]) for k in ('assembly', 'hit', 'recipients')), flush=True)
    for copies, fps, starts in itertools.product((1, 3), (30, 60, 120), ((0,), (0, 5), (0, 30))):
        actor = equip(copies)
        frames = {start * fps for start in starts}
        transitions = []
        enabled = False
        for frame in range((starts[-1] + 31) * fps):
            if frame in frames:
                actor.hit()
            step(actor, fps)
            active_count = len(active(actor))
            assert active_count <= 1
            if bool(active_count) != enabled:
                enabled = bool(active_count)
                transitions.append([frame, enabled])
        assert len(transitions) == 2 and transitions[0][1] and not transitions[-1][1]
        assert abs(transitions[-1][0] - (starts[-1] + 30) * fps) <= 5
        checks['lifecycle'].append(dict(copies=copies, fps=fps, starts=starts, transitions=transitions))
    evidence = dict(schema=1, regulationSha256=regulation, exeSha256=sha(inputs.raw), paramSha256=sha(inputs.param),
                    paramHashes=expected, effect=ATTACH, weapon=WEAPON, root=ROOT, leaf=LEAF, marker=MARKER,
                    rate=1.3, duration=30, checks=checks,
                    native=dict(assembly='EA7FC0 → 6A2EEA–6A307E', hit='43BE60 → 3C80A0 → 42D110',
                                notification='50A8D0 → 3975D0', attack='502830', lifecycle='5057D0 → 50ACD0'),
                    limitations=['Equipment assembly and recipient delivery are isolated. Gear slots, impact arrival and packet scale are explicit.',
                                 'Only the confirmed attack boost and standard weapon frost are traced. Full equipment removal, fight geometry and any separate stackable frost source remain unverified.'],
                    gameplayVerified=False)
    output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + '\n')
    print('PASS Friede', {key: len(rows) for key, rows in checks.items()}, flush=True)
