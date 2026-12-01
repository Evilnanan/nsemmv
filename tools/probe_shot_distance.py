"""Verify the native bow-distance sum and the projectile distance writer."""
import argparse
import itertools
import json
import math
import struct
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_R14, UC_X86_REG_RCX, UC_X86_REG_RDI, UC_X86_REG_RDX,
    UC_X86_REG_RIP, UC_X86_REG_RSI, UC_X86_REG_RSP, UC_X86_REG_XMM0,
)

from native_effect_runtime import BASE, OBJ, STACK, Chain, Inputs, sha
from native_self_grant_runtime import return_from_hook


parser = argparse.ArgumentParser(description=__doc__)
for name in ('exe', 'extracted', 'assets', 'output'):
    parser.add_argument(name, type=Path)
args = parser.parse_args()
inputs = Inputs(args.exe, args.extracted)
assets = json.loads(args.assets.read_text())
assert assets['hashes']['regulation.bin'] == inputs.x['hashes']['regulation.bin']
weapon_raw = args.assets.with_suffix('.EquipParamWeapon.param').read_bytes()
bullet_raw = args.extracted.with_suffix('.Bullet.param').read_bytes()
attach_raw = args.extracted.with_suffix('.AttachEffectParam.param').read_bytes()
assert sha(weapon_raw) == '28adf74850c88ca0b4bb01f355c4f1f8e1b662a56d77894ae74d591b72c1a0ea'
assert sha(bullet_raw) == 'ddce4888040a061cf982a237e8f6e3ddce5f2162a238865a072f75d27b5e9d44'
assert sha(attach_raw) == 'ae8128ed510a532d0fa7cb56fa9c86e4a44c9d815dd4ee01c05821d5f50a9827'
assert sha(inputs.param) == '07ec636c5565d4551efeb53e6f08bc633b2aa4f2129f13c61b0638d69b1bc176'
weapons = Inputs.table(weapon_raw, 0x2a8)
bullets = Inputs.table(bullet_raw, 0x15c)
attach_rows = Inputs.table(attach_raw, 0x44)
weapon_fields = assets['tables']['EquipParamWeapon']
bullet_fields = inputs.x['tables']['Bullet']
assert all(struct.unpack_from('<h', weapons[int(id)], 0xe2)[0] == row['bowDistRate']
           for id, row in weapon_fields.items())

families = {}
for root, points, category in ((321000, 50, 0), (8340100, 30, 10), (8340101, 40, 10), (8340102, 50, 10)):
    attach = inputs.x['tables']['AttachEffectParam'][str(root)]
    assert attach['passiveSpEffectId_1'] == struct.unpack_from('<i', attach_rows[root], 0xc)[0] == root
    assert all(attach[k] == -1 for k in ('passiveSpEffectId_2', 'passiveSpEffectId_3', 'permanentSpEffectId', 'exclusivityId'))
    spell = inputs.spells[str(root)]
    assert spell['bowDistRate'] == struct.unpack_from('<h', inputs.rows[root], 0x13c)[0] == points
    assert (spell['stateInfo'], spell['effectEndurance'], spell['spCategory']) == (168, -1, category)
    families[root] = dict(root=root, points=points, category=category)

WRAPPER, PARAM, PACKET, OWNER = OBJ + 0x8000, OBJ + 0x9000, OBJ + 0xa000, OBJ + 0x6000
END = 0x3407ef


class Shot(Chain):
    def hook(self, u, address, size, user):
        pc = address - BASE
        if pc == 0xea9a60:
            return_from_hook(u, u.reg_read(UC_X86_REG_RCX))
        elif pc == 0xea7fc0:
            wrapper = u.reg_read(UC_X86_REG_RCX)
            id = u.reg_read(UC_X86_REG_RDX) & 0xffffffff
            pointer = OBJ + 0xb000 if id in weapons else 0
            if pointer:
                u.mem_write(pointer, weapons[id])
            u.mem_write(wrapper, struct.pack('<I4xQI', id, pointer, id))
            return_from_hook(u, wrapper)
        else:
            super().hook(u, address, size, user)

    def prepare(self, counts):
        for root, count in zip(families, counts):
            for _ in range(count):
                self.insert(root)
        self.qualify()
        self.update(0)

    def bonus(self):
        self.invoke(0x5065c0, [OBJ])
        bits = self.u.reg_read(UC_X86_REG_XMM0) & 0xffffffff
        return struct.unpack('<f', struct.pack('<I', bits))[0]

    def distance(self, weapon, bullet, owner=True):
        row = bullets[bullet]
        assert struct.unpack_from('<f', row, 0x14)[0] == bullet_fields[str(bullet)]['dist']
        self.q(WRAPPER, PARAM)
        self.u.mem_write(PARAM, row)
        self.q(OWNER + 0x190, OBJ)
        self.u.mem_write(PACKET + 0x118, struct.pack('<i', weapon))
        self.u.reg_write(UC_X86_REG_RDI, PACKET)
        self.u.reg_write(UC_X86_REG_RSI, OWNER if owner else 0)
        self.u.reg_write(UC_X86_REG_R14, WRAPPER)
        self.u.reg_write(UC_X86_REG_RSP, STACK + 0x8000)
        self.u.emu_start(BASE + (0x3407c8 if owner else 0x3406bb), BASE + END, count=2000)
        assert self.u.reg_read(UC_X86_REG_RIP) == BASE + END
        return struct.unpack('<f', self.u.mem_read(PACKET + 0x184, 4))[0]


shots = ((40000000, 20000000), (41000000, 20010000), (40500000, 20000000),
         (42000000, 20005000), (42000000, 20100000), (43000000, 20007000),
         (99050000, 20008000), (44000000, 20009000), (-1, 20000000))
checks = dict(stacking=[], distance=[], removal=[], noOwner=[])
for counts in itertools.product((0, 1, 3), repeat=4):
    actor = Shot(inputs)
    actor.prepare(counts)
    points = sum(f['points'] * (min(count, 1) if f['category'] == 0 else count)
                 for f, count in zip(families.values(), counts))
    assert math.isclose(actor.bonus(), points / 100, abs_tol=2e-7)
    checks['stacking'].append(dict(counts=counts, bonus=actor.bonus()))
    for weapon, bullet in shots:
        base = bullet_fields[str(bullet)]['dist']
        native_points = weapon_fields[str(weapon)]['bowDistRate'] if weapon > 0 else 0
        expected = base * (1 + (native_points + points) / 100) if weapon > 0 else base
        distance = actor.distance(weapon, bullet)
        assert math.isclose(distance, expected, abs_tol=1e-5), (counts, weapon, bullet, expected, distance)
        checks['distance'].append(dict(counts=counts, weapon=weapon, bullet=bullet, base=base,
                                       weaponPoints=native_points, distance=distance))

for root, count in itertools.product(families, (1, 3)):
    actor = Shot(inputs)
    actor.prepare([count if id == root else 0 for id in families])
    weapon, bullet = shots[0]
    before = actor.distance(weapon, bullet)
    for _ in range(count):
        actor.invoke(0x504e80, [OBJ, root])
    actor.qualify()
    actor.update(0)
    after = actor.distance(weapon, bullet)
    assert before > after == bullet_fields[str(bullet)]['dist']
    checks['removal'].append(dict(root=root, copies=count, before=before, after=after))

actor = Shot(inputs)
actor.prepare((1, 1, 1, 1))
for weapon, bullet in shots:
    actual = actor.distance(weapon, bullet, owner=False)
    assert actual == bullet_fields[str(bullet)]['dist']
    checks['noOwner'].append(dict(weapon=weapon, bullet=bullet, distance=actual))

blocks = ((0x3406bb, 0x3406c4), (0x3407c8, END))
evidence = dict(schema=1, exeSha256=sha(inputs.raw), regulationSha256=inputs.x['hashes']['regulation.bin'],
                paramSha256=sha(inputs.param), attachParamSha256=sha(attach_raw), weaponParamSha256=sha(weapon_raw),
                bulletParamSha256=sha(bullet_raw), families=families, checks=checks, gameplayVerified=False,
                native=dict(sum='5065C0', distance='E875A0', noOwner='E876C0',
                            packetBlocks=[dict(start=f'{start:X}', end=f'{end:X}',
                                               sha256=sha(inputs.pe.get_data(start, end - start)))
                                          for start, end in blocks]),
                stubs=sorted(actor.stubs | {'Explicit weapon, projectile and owner pointers and raw weapon lookup.',
                                          'The weapon-associated path writes the distance into the projectile packet. Full flight and hit processing are outside this probe.'}))
args.output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + '\n')
print('PASS', {key: len(rows) for key, rows in checks.items()}, flush=True)
