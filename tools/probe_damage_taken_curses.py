"""Trace the rain and ailment damage multipliers through the PC resource paths."""
import argparse
import itertools
import json
import math
import struct
from collections import Counter
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_RBP, UC_X86_REG_RCX, UC_X86_REG_RDI, UC_X86_REG_RIP,
    UC_X86_REG_RSP, UC_X86_REG_XMM1,
)

from native_effect_runtime import BASE, OBJ, STACK, Inputs, sha
from native_self_grant_runtime import SelfGrantActor


parser = argparse.ArgumentParser(description=__doc__)
for name in ('exe', 'extracted', 'output'):
    parser.add_argument(name, type=Path)
args = parser.parse_args()
inputs = Inputs(args.exe, args.extracted)
attach_raw = args.extracted.with_suffix('.AttachEffectParam.param').read_bytes()
assert sha(attach_raw) == 'ae8128ed510a532d0fa7cb56fa9c86e4a44c9d815dd4ee01c05821d5f50a9827'
assert sha(inputs.param) == '07ec636c5565d4551efeb53e6f08bc633b2aa4f2129f13c61b0638d69b1bc176'

rain = {8770000: 2, 8770050: 2.5}
ailments = {8830000: 1.25, 8830050: 1.35}
families = {
    id: dict(root=id, channel=channel, rate=rate)
    for group, channel in ((rain, 'rain'), (ailments, 'ailment'))
    for id, rate in group.items()
}
ailment_fields = ('poisonDamageRate', 'diseaseDamageRate', 'bloodDamageRate',
                  'freezeDamageRate', 'sleepDamageRate', 'madnessDamageRate')
attaches = inputs.x['tables']['AttachEffectParam']
attach_rows = Inputs.table(attach_raw, 0x44)
for id, family in families.items():
    attach, row, raw = attaches[str(id)], inputs.spells[str(id)], inputs.rows[id]
    assert attach['passiveSpEffectId_1'] == struct.unpack_from('<i', attach_rows[id], 0xc)[0] == id
    assert all(attach[key] == -1 for key in ('passiveSpEffectId_2', 'passiveSpEffectId_3', 'permanentSpEffectId', 'exclusivityId'))
    assert (row['spCategory'], row['stateInfo'], row['effectEndurance']) == (10, 0, -1)
    if id in rain:
        assert row['rainDamageCorrection'] == struct.unpack_from('<f', raw, 0x3e0)[0] == family['rate']
        assert all(row[field] == 100 for field in ailment_fields)
    else:
        assert row['rainDamageCorrection'] == struct.unpack_from('<f', raw, 0x3e0)[0] == 1
        assert all(row[field] == round(family['rate'] * 100) for field in ailment_fields)
        assert all(raw[offset] == round(family['rate'] * 100) for offset in (0x147, 0x15e, 0x258, 0x350, 0x3dc, 0x3dd))

onsets = {0: (834, 'poizonAttackPower'), 1: (3128, 'diseaseAttackPower'),
          2: (870, 'bloodAttackPower'), 4: (829, 'freezeAttackPower'),
          5: (1745, 'sleepAttackPower'), 6: (920, 'madnessAttackPower')}
rain_pulses = (99810, 99811, 99812, 99815, 99871, 99872, 99876, 99877, 296400)
damage_rows = [row for row, _ in onsets.values()] + list(rain_pulses)
assert all(inputs.spells[str(id)]['stateInfo'] == 631 for id in rain_pulses)

ACTOR, HP, WORLD, POSITION = OBJ + 0x6000, OBJ + 0x18800, OBJ + 0x19000, OBJ + 0x19800
RAIN_GATE = (0x3e2a12, 0x3e2a2d)


class DamageActor(SelfGrantActor):
    def __init__(self, counts):
        super().__init__(inputs)
        for id, count in zip(families, counts):
            for _ in range(count):
                self.grant(id)
        self.qualify()
        self.update(0)
        active = Counter(node['id'] for node in self.nodes() if not node['flags'] & 0x800c0003)
        assert active == Counter(dict(zip(families, counts))), (counts, active)
        self.q(OBJ + 0xf000, HP)
        self.u.mem_write(HP + 0x15c, struct.pack('<2i', 1000, 1000))

    def pulse(self, id):
        self.insert(id)
        self.invoke(0x5057d0, [OBJ, 0, ACTOR], {UC_X86_REG_XMM1: 1})
        self.update(0)

    def rain_region(self, active, dx, dz, height):
        self.u.mem_write(WORLD + 0x154, bytes([0 if active else 255]))
        self.u.mem_write(WORLD + 0x159, b'\1')
        self.u.mem_write(WORLD + 0x250, struct.pack('<5f', 400., 42., 100., 0., 50.))
        self.u.mem_write(POSITION, struct.pack('<4f', 400. + dx, height, 100. + dz, 1.))
        self.u.mem_write(ACTOR + 0x1f9, b'\xff')
        self.u.reg_write(UC_X86_REG_RCX, WORLD)
        self.u.reg_write(UC_X86_REG_RBP, POSITION + 0x20)
        self.u.reg_write(UC_X86_REG_RDI, ACTOR)
        self.u.reg_write(UC_X86_REG_RSP, STACK + 0x8000)
        self.u.emu_start(BASE + RAIN_GATE[0], BASE + RAIN_GATE[1], count=2000)
        assert self.u.reg_read(UC_X86_REG_RIP) == BASE + RAIN_GATE[1]
        return self.u.mem_read(ACTOR + 0x1f9, 1)[0]


def f32(value):
    return struct.unpack('<f', struct.pack('<f', value))[0]


def resource_loss(maximum, percent, flat, rate=1):
    scaled = f32(f32(maximum * f32(percent * rate)) * f32(.01))
    return math.trunc(f32(-scaled - f32(flat * rate)))


checks = dict(resource=[], region=[], buildup=[])
for counts, damage in itertools.product(itertools.product((0, 1, 3), repeat=4), damage_rows):
    actor = DamageActor(counts)
    actor.u.mem_write(ACTOR + 0x1f9, b'\x08')
    actor.pulse(damage)
    relevant = rain if damage in rain_pulses else ailments
    rate = 1.
    for id, count in reversed(tuple(zip(families, counts))):
        for _ in range(count):
            rate = f32(rate * f32(relevant.get(id, 1)))
    row = inputs.spells[str(damage)]
    for maximum in (101, 1000, 1379):
        hp, fp = actor.hp_packet(maximum)[0], actor.fp(maximum)
        assert hp == resource_loss(maximum, row['changeHpRate'], row['changeHpPoint'], rate)
        assert fp == [resource_loss(maximum, row['changeMpRate'], row['changeMpPoint']), 0]
        checks['resource'].append([list(counts), damage, maximum, rate, hp, fp[0]])
print('PASS', len(checks['resource']), 'resource cases', flush=True)

for (first, second), active, (dx, dz), height in itertools.product(
        itertools.product((0, 1), repeat=2), (False, True),
        ((0, 0), (30, 40), (50, 0), (50.25, 0), (51, 0), (30, 41)), (0., 100.)):
    actor = DamageActor((first, second, 0, 0))
    outside = active and math.hypot(dx, dz) > 50
    flags = actor.rain_region(active, dx, dz, height)
    assert flags == (0xff if outside else 0xf7)
    actor.pulse(rain_pulses[0])
    hp = actor.hp_packet(1000)[0]
    expected = resource_loss(1000, 2, 15, 2 ** first * 2.5 ** second) if outside else 0
    assert hp == expected, (first, second, active, dx, dz, height, hp, expected)
    checks['region'].append(dict(first=first, second=second, active=active, dx=dx, dz=dz, height=height, flags=flags, hp=hp))
print('PASS', len(checks['region']), 'rain region cases', flush=True)

for first, second, kind, current in itertools.product((0, 1, 3), (0, 1, 3), onsets, (200, 500, 800)):
    actor = DamageActor((0, 0, first, second))
    actor.kind = kind
    for offset in (0x9010, 0x902c):
        actor.u.mem_write(OBJ + offset + kind * 4, struct.pack('<i', current))
    id, field = onsets[kind]
    incoming = inputs.spells[str(id)][field]
    removed, remaining = actor.apply(id), actor.remaining()
    assert removed is True and remaining == current - incoming
    checks['buildup'].append(dict(first=first, second=second, kind=kind, current=current, incoming=incoming, remaining=remaining))
print('PASS', len(checks['buildup']), 'buildup cases', flush=True)

record = dict(schema=1, exeSha256=sha(inputs.raw), regulationSha256=inputs.x['hashes']['regulation.bin'],
              paramSha256=sha(inputs.param), attachParamSha256=sha(attach_raw), families=families,
              ailmentFields=ailment_fields, damageRows={id: {field: inputs.spells[str(id)][field] for field in
                  ('stateInfo', 'changeHpRate', 'changeHpPoint', 'changeMpRate', 'changeMpPoint')} for id in damage_rows},
              resourceColumns=('copies', 'damage', 'maximum', 'rate', 'hpDelta', 'fpDelta'),
              checks=checks,
              native=dict(grant='3C7FD0', update='5057D0 / 50ACD0', hp='506EC0 → 50B860',
                          rain='3E2A12 → 68C500 → 50F740 → 50B860 / 5105B0',
                          fp='507460', buildup='42D110'),
              gameplayVerified=False,
              stubs=sorted(actor.stubs | {'Local actor and resource inputs, initial onset or rain pulse and world circle are explicit.',
                                          'Native rain authorization, handle qualification, and resource calculations execute. Full weather lifecycle and final resource writes are outside this probe.'}))
args.output.write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n')
