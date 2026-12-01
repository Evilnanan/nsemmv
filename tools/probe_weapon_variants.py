"""Verify weapon variant labels, stats and the pools referenced by custom drops."""
import argparse
import collections
import json
import struct
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_RAX, UC_X86_REG_RBP, UC_X86_REG_RCX, UC_X86_REG_RDI, UC_X86_REG_RDX,
    UC_X86_REG_RIP, UC_X86_REG_RSI, UC_X86_REG_RSP,
)

from native_effect_runtime import BASE, OBJ, STACK, Chain, Inputs, sha
from native_self_grant_runtime import return_from_hook


parser = argparse.ArgumentParser(description=__doc__)
for name in ('exe', 'extracted', 'assets', 'variants', 'magic', 'output'):
    parser.add_argument(name, type=Path)
args = parser.parse_args()
inputs = Inputs(args.exe, args.extracted)
assets = json.loads(args.assets.read_text())
variants = json.loads(args.variants.read_text())
magic = json.loads(args.magic.read_text())
regulation = inputs.x['hashes']['regulation.bin']
assert all(data['hashes']['regulation.bin'] == regulation for data in (assets, variants, magic))
expected_hashes = {
    'AttachEffectParam': 'ae8128ed510a532d0fa7cb56fa9c86e4a44c9d815dd4ee01c05821d5f50a9827',
    'EquipParamWeapon': '28adf74850c88ca0b4bb01f355c4f1f8e1b662a56d77894ae74d591b72c1a0ea',
    'EquipParamCustomWeapon': 'a9a32771eafb8727bf90804ff5167ebe619b9386b7e860a9167044e46bec7e7c',
    'AttackElementCorrectParam': '3000f7dfaf2f0df507398a1b7ab16c5b513a8366686f6cec926e3d0e790e4b23',
    'AttachEffectTableParam': '9906981ddef0bbea5c29319e336102e65d70020f780d96ed4cf1b7309cd24c81',
    'SwordArtsTableParam': '31f06435364530e2a252c23dd5c609bead5ec144e43c176a32087e7016d46e10',
    'MagicTableParam': '796cc26756e2a453900eb038cb9101b3cc0ec0f3a0106d8059fccfd9ab59e652',
    'ItemLotParam_enemy': 'fcdfbcd0c0a76ea827cd4b3927410ce0f5f814b9f8fc3cc395b93717e2b8d7e4',
    'ItemTableParam': '2e7337ab6a07f3dee1f901d6321011392a020b16ed7eb9c3f045794d4aa7db03',
}
table_prefixes = {
    name: prefix for prefix, names in (
        (args.extracted, ('AttachEffectParam', 'AttachEffectTableParam', 'ItemLotParam_enemy', 'ItemTableParam')),
        (args.assets, ('EquipParamWeapon',)),
        (args.variants, ('EquipParamCustomWeapon', 'AttackElementCorrectParam', 'SwordArtsTableParam')),
        (args.magic, ('MagicTableParam',)),
    ) for name in names
}
raw_tables = {name: path.with_suffix(f'.{name}.param').read_bytes() for name, path in table_prefixes.items()}
assert {name: sha(raw) for name, raw in raw_tables.items()} == expected_hashes
weapons = Inputs.table(raw_tables['EquipParamWeapon'], 0x2a8)
attaches = Inputs.table(raw_tables['AttachEffectParam'], 0x44)
custom = Inputs.table(raw_tables['EquipParamCustomWeapon'], 0x30)
weapon_fields = assets['tables']['EquipParamWeapon']
attach_fields = inputs.x['tables']['AttachEffectParam']
custom_fields = variants['tables']['EquipParamCustomWeapon']


def entries(table, size):
    raw = raw_tables[table]
    for index in range(struct.unpack_from('<H', raw, 10)[0]):
        id, offset = struct.unpack_from('<i4xQ', raw, 0x40 + index * 24)
        yield id, raw[offset:offset + size]


def pools(table, weight_format):
    groups = collections.defaultdict(list)
    for group, row in entries(table, 0xc):
        key, weight = struct.unpack_from(weight_format, row, 4)
        if weight > 0 and key >= 0:
            groups[group].append([key, weight])
    return groups


passives = pools('AttachEffectTableParam', '<iH')
arts = pools('SwordArtsTableParam', '<ii')
spells = pools('MagicTableParam', '<ii')
assert all(len(group) == len({id for id, _ in group}) for group in passives.values())
source_weapons = (3750000, 18750000, 41750000, 1750000, 23750000, 21750000, 33750000, 9750000, 5750000, 11750000)
variant_weapons = range(7210000, 7310000, 10000)
weapon_ids = set(variant_weapons)
custom_ids = {id for id, row in custom.items() if struct.unpack_from('<i', row, 4)[0] in weapon_ids}
assert len(custom_ids) == 26
drop_sources = collections.defaultdict(list)
for key, row in entries('ItemLotParam_enemy', 0x50):
    ids = struct.unpack_from('<8i', row)
    categories = struct.unpack_from('<8i', row, 0x20)
    weights = struct.unpack_from('<8H', row, 0x40)
    for slot, (id, category, weight) in enumerate(zip(ids, categories, weights), 1):
        if id in custom_ids and category == 6 and weight > 0:
            fields = inputs.x['tables']['ItemLotParam_enemy'][str(key)]
            assert (fields[f'lotItemId{slot:02}'], fields[f'lotItemCategory{slot:02}'], fields[f'lotItemBasePoint{slot:02}']) == (id, category, weight)
            drop_sources[id].append(['enemy', key, slot, weight])
for group, row in entries('ItemTableParam', 0x24):
    category, id, weight = struct.unpack_from('<iiH', row, 4)
    if id in custom_ids and category == 6 and weight > 0:
        drop_sources[id].append(['table', group, 0, weight])
assert set(drop_sources) == custom_ids

FRAME, WEAPON_ROW, ATTACH_ROW, ITEM = OBJ + 0xb000, OBJ + 0xc000, OBJ + 0xd000, OBJ + 0xe000


class WeaponAttach(Chain):
    def hook(self, u, address, size, user):
        pc = address - BASE
        if pc not in (0xea7fc0, 0xe6e430):
            super().hook(u, address, size, user)
            return
        wrapper = u.reg_read(UC_X86_REG_RCX)
        id = u.reg_read(UC_X86_REG_RDX) & 0xffffffff
        table, ptr = (weapons, WEAPON_ROW) if pc == 0xea7fc0 else (attaches, ATTACH_ROW)
        row = table.get(id)
        if row:
            u.mem_write(ptr, row)
        pointer = ptr if row else 0
        data = struct.pack('<I4xQI', id, pointer, id) if pc == 0xea7fc0 else struct.pack('<QI', pointer, id)
        u.mem_write(wrapper, data)
        return_from_hook(u, wrapper)

    def execute(self, start, end):
        self.u.reg_write(UC_X86_REG_RBP, FRAME)
        self.u.reg_write(UC_X86_REG_RSP, STACK + 0x8000)
        self.u.emu_start(BASE + start, BASE + end, count=5000)
        assert self.u.reg_read(UC_X86_REG_RIP) == BASE + end

    def collect(self, weapon):
        self.u.reg_write(UC_X86_REG_RDI, ITEM)
        self.u.reg_write(UC_X86_REG_RSI, 0)
        self.u.reg_write(UC_X86_REG_RDX, weapon & 0xffffffff)
        self.u.mem_write(ITEM, bytes(0x300))
        self.execute(0x6a31a1, 0x6a323a)
        id, = struct.unpack('<i', self.u.mem_read(FRAME - 0x29 + 8, 4))
        counts = self.u.mem_read(ITEM + 0xf0, 2)
        passive, hit = (list(struct.unpack('<' + 'i' * n, self.u.mem_read(ITEM + offset, 4 * n))) if n else []
                        for n, offset in zip(counts, (0x60, 0xa8)))
        return id, passive, hit

    def label(self, weapon):
        wrapper = FRAME + 0x780
        self.u.mem_write(WEAPON_ROW, weapons[weapon])
        self.q(wrapper + 8, WEAPON_ROW)
        self.u.reg_write(UC_X86_REG_RCX, wrapper)
        self.execute(0x8f75f4, 0x8f7627)
        return self.u.reg_read(UC_X86_REG_RAX) & 0xffffffff


def stats(weapon):
    specs = [('attackBasePhysics', '<H', 0xc8), ('attackBaseMagic', '<H', 0xca),
             ('attackBaseDark', '<H', 0x18c), ('correctStrength', '<f', 0x24),
             ('correctAgility', '<f', 0x28), ('correctMagic', '<f', 0x2c),
             ('correctFaith', '<f', 0x30), ('reviveDamage', '<f', 0x2a0)]
    row = weapon_fields[str(weapon)]
    stats = {key: struct.unpack_from(fmt, weapons[weapon], offset)[0] for key, fmt, offset in specs}
    assert all(value == row[key] for key, value in stats.items())
    return stats


families, label_checks = {}, []
for base, weapon, id in zip(source_weapons, variant_weapons, range(9510000, 9610000, 10000)):
    fields = weapon_fields[str(weapon)]
    assert fields['attachEffectId'] == struct.unpack_from('<i', weapons[weapon], 0x29c)[0] == id
    assert weapon_fields[str(base)]['attachEffectId'] == -1
    arows = attach_fields[str(id)]
    assert all(arows[k] == -1 for k in ('passiveSpEffectId_1', 'passiveSpEffectId_2', 'passiveSpEffectId_3', 'permanentSpEffectId', 'onHitSpEffect', 'unknown_1', 'unknown_2'))
    assert WeaponAttach(inputs).collect(base) == (-1, [], [])
    actor = WeaponAttach(inputs)
    assert actor.collect(weapon) == (id, [], [])
    label = actor.label(weapon)
    assert label == arows['attachTextId']
    label_checks.append(dict(base=base, weapon=weapon, attach=id, label=label, passive=[], hit=[]))
    base_stats, variant_stats = stats(base), stats(weapon)
    rows = []
    for key in sorted(custom_ids):
        raw, parsed = custom[key], custom_fields[str(key)]
        if parsed['targetWeaponId'] != weapon:
            continue
        target, art, first, second, third, level, curse, _, magic1, magic2, fourth, fifth, sixth = struct.unpack_from('<5ibbh5i', raw, 4)
        effect_groups = [first, second, third, fourth, fifth, sixth]
        assert target == weapon and (art, level, curse) == (parsed['swordArtsTableId'], 2, parsed['isCursed'])
        assert effect_groups == [parsed[f'attachEffectTableId_{idx}'] for idx in range(1, 7)]
        assert [magic1, magic2] == [parsed[f'magicTableId_{idx}'] for idx in range(1, 3)]
        rows.append(dict(id=key, cursed=bool(curse), level=level, passiveGroups=effect_groups, artGroup=art,
                         magicGroups=[magic1, magic2], dropSources=drop_sources[key]))
    assert len(rows) == (8 if id == 9590000 else 2)
    names = assets['texts']['zh_CN']['WeaponName']
    families[id] = dict(weapon=weapon, name=names[str(weapon)], baseWeapon=base, baseName=names[str(base)],
                        statChanges={k: [base_stats[k], v] for k, v in variant_stats.items() if v != base_stats[k]},
                        nativeArtTables=[weapon_fields[str(base)]['swordArtsTableId'], fields['swordArtsTableId']],
                        spawnRows=rows)

# Positive control keeps the actual weapon passive collector observable.
assert WeaponAttach(inputs).collect(2140000) == (9021400, [8980000], [])
assert WeaponAttach(inputs).collect(-1) == (-1, [], [])
staff = variants['tables']['AttackElementCorrectParam']['20010']
assert all(staff[f'isFaithCorrect_by{kind}'] == staff[f'isMagicCorrect_by{kind}'] == 1
           for kind in ('Dark', 'Fire', 'Magic', 'Physics', 'Thunder'))
group_fields = (('effects', passives, 'passiveGroups'), ('spells', spells, 'magicGroups'))
summaries = {}
for field, pools_by_id, key in group_fields:
    wanted = {g for f in families.values() for row in f['spawnRows'] for g in row[key] if g >= 0}
    summaries[field] = {id: pools_by_id[id] for id in sorted(wanted)}
wanted_arts = {row['artGroup'] for f in families.values() for row in f['spawnRows'] if row['artGroup'] >= 0}
summaries['arts'] = {id: arts[id] for id in sorted(wanted_arts)}
assert all(candidates for groups in summaries.values() for candidates in groups.values())

blocks = ((0x6a31a1, 0x6a323a), (0x8f75f4, 0x8f7627))
record = dict(schema=1, exeSha256=sha(inputs.raw), regulationSha256=regulation, paramHashes=expected_hashes,
              weaponNameSha256=assets['hashes']['msg/zhocn/item_dlc01.msgbnd.dcx'], families=families,
              pools=summaries, checks=dict(labels=label_checks, controls=2), gameplayVerified=False,
              native=dict(weaponAttachGetter='EA7710', weaponCollection='6A31A1–6A323A', label='8F75F4–8F7627',
                          blocks=[dict(start=f'{start:X}', end=f'{end:X}', sha256=sha(inputs.pe.get_data(start, end - start)))
                                  for start, end in blocks]),
              stubs=['Native item context and raw weapon/attachment PARAM lookup.',
                     'Drop sources and candidate weights come from raw tables; complete random generation is outside this probe.'])
args.output.write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n')
print('PASS', len(families), 'weapon variants,', len(custom_ids), 'custom drop rows,',
      sum(map(len, drop_sources.values())), 'positive source rows and', len(label_checks) * 2 + 2, 'native contexts', flush=True)
