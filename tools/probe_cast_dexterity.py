"""Verify cast-only Dexterity additions, native spell bounds, and TAE timing."""
import argparse
import itertools
import json
import math
import struct
from collections import Counter
from pathlib import Path

from native_effect_runtime import BASE, OBJ, Chain, Inputs, sha
from native_animation_runtime import NativeTae
from unicorn.x86_const import (
    UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_RIP,
    UC_X86_REG_RSP, UC_X86_REG_XMM0,
)


parser = argparse.ArgumentParser(description=__doc__)
for name in ('exe', 'extracted', 'animations', 'output'):
    parser.add_argument(name, type=Path)
args = parser.parse_args()
inputs = Inputs(args.exe, args.extracted)
tables = inputs.x['tables']
magic_raw = args.extracted.with_suffix('.Magic.param').read_bytes()
attach_raw = args.extracted.with_suffix('.AttachEffectParam.param').read_bytes()
magic_rows = Inputs.table(magic_raw, 0xac)
hashes = {'Magic': sha(magic_raw), 'AttachEffectParam': sha(attach_raw)}
assert hashes == {
    'Magic': '17742eeafe4fade863f3a7ee5f7ff483bd4897f765802fe4a1954dfa8107b63e',
    'AttachEffectParam': 'ae8128ed510a532d0fa7cb56fa9c86e4a44c9d815dd4ee01c05821d5f50a9827',
}
assert sha(inputs.param) == '07ec636c5565d4551efeb53e6f08bc633b2aa4f2129f13c61b0638d69b1bc176'
families = {330700: (0, 60), 8330400: (10, 30), 8330401: (10, 60)}
for effect, (category, bonus) in families.items():
    attach = tables['AttachEffectParam'][str(effect)]
    assert attach['passiveSpEffectId_1'] == effect
    assert all(attach[k] == -1 for k in ('passiveSpEffectId_2', 'passiveSpEffectId_3', 'permanentSpEffectId', 'exclusivityId'))
    row = inputs.spells[str(effect)]
    assert (row['spCategory'], row['stateInfo'], row['effectEndurance']) == (category, 0, -1)
    assert row['dexterityCancelSystemOnlyAddDexterity'] == bonus == inputs.rows[effect][0x1b2]

MAGIC, ACTOR, PROFILE, MODULE = OBJ + 0xa600, OBJ + 0x6000, OBJ + 0xc000, OBJ + 0xe000
MODULES, DISPATCH, JUMP = OBJ + 0xf000, OBJ + 0xd000, OBJ + 0xf400
ANIM_STATE, EARLY_FLAGS = OBJ + 0x1f000, OBJ + 0x1f200
JUMP_MASK = sum(1 << bit for bit in (21, 22, 35, 36))
assert struct.unpack('<Q', inputs.pe.get_data(0x2c307f8 + 0x190, 8))[0] == BASE + 0x66c6e0
assert struct.unpack('<2Q', inputs.pe.get_data(0x2c12f08 + 0x10, 16)) == (BASE + 0x456e60, BASE + 0x456e50)


class Casting(Chain):
    def __init__(self, effects, dexterity, magic, profile_present=True):
        super().__init__(inputs)
        self.magic = magic
        self.event_threshold = None
        self.q(ACTOR, BASE + 0x2c307f8)
        self.q(ACTOR + 0x190, OBJ)
        self.q(ACTOR + 0x5a0, PROFILE if profile_present else 0)
        self.q(MODULE, BASE + 0x2c12f08)
        self.q(MODULE + 8, ACTOR)
        self.u.mem_write(MODULE + 0x10, struct.pack('<i', magic))
        self.u.mem_write(PROFILE + 0x1c8, struct.pack('<i', dexterity))
        if magic in magic_rows:
            self.u.mem_write(MAGIC, magic_rows[magic])
        for effect in effects:
            self.insert(effect)
        self.qualify()
        self.update(0)

    def hook(self, u, address, size, user):
        pc = address - BASE
        if pc in (0x40c6b0, 0x40c912):
            self.event_threshold = self.scalar()
        if pc != 0xe926c0:
            super().hook(u, address, size, user)
            return
        self.stubs.add('E926C0 returns the pinned raw Magic row for the current spell.')
        assert u.reg_read(UC_X86_REG_RDX) & 0xffffffff == self.magic & 0xffffffff
        wrapper = u.reg_read(UC_X86_REG_RCX)
        self.q(wrapper + 8, MAGIC if self.magic in magic_rows else 0)
        sp = u.reg_read(UC_X86_REG_RSP)
        u.reg_write(UC_X86_REG_RAX, wrapper)
        u.reg_write(UC_X86_REG_RIP, struct.unpack('<Q', u.mem_read(sp, 8))[0])
        u.reg_write(UC_X86_REG_RSP, sp + 8)

    def scalar(self):
        bits = self.u.reg_read(UC_X86_REG_XMM0) & 0xffffffff
        return struct.unpack('<f', bits.to_bytes(4, 'little'))[0]

    def cast_values(self):
        bonus = self.invoke(0x506750, [OBJ])
        self.invoke(0x456e60, [MODULE])
        return bonus, self.scalar()

    def prepare_event(self):
        self.q(ACTOR + 0x1b8, MODULES)
        self.q(MODULES + 0x60, MODULE)
        self.q(MODULES + 0x80, JUMP)
        self.q(ACTOR + 0x60, ANIM_STATE)
        self.q(ANIM_STATE + 0xc8, EARLY_FLAGS)
        self.q(DISPATCH + 0x18, ACTOR)

    def at(self, context, time):
        self.u.mem_write(context + 0x14, struct.pack('<f', time))
        self.u.mem_write(context + 0x18, b'\1')
        self.u.mem_write(EARLY_FLAGS + 0x1c, bytes(4))
        self.q(JUMP + 0xa8, 0)
        self.event_threshold = None
        self.invoke(0x410ca0, [DISPATCH, context])
        early, = struct.unpack('<I', self.u.mem_read(EARLY_FLAGS + 0x1c, 4))
        jump, = struct.unpack('<Q', self.u.mem_read(JUMP + 0xa8, 8))
        return bool(early & 0x2000), jump


def expected_threshold(minimum, maximum, effective):
    if maximum <= minimum:
        return 0.
    fraction = (effective - minimum) / (maximum - minimum)
    return 1 - max(0, min(1, fraction))


scopes = dict(stacking=[], spellRows=[], absent=[], animation=[])
stubs = set()
for counts, base, magic in itertools.product(itertools.product((0, 1, 3), repeat=3),
                                             (0, 10, 30, 40, 70, 99), (4000, 6000, 8000, 90, 999999999)):
    effects = [effect for effect, count in zip(families, counts) for _ in range(count)]
    c = Casting(effects, base, magic)
    total, threshold = c.cast_values()
    expected = sum(bonus * (count if category else min(count, 1))
                   for count, (category, bonus) in zip(counts, families.values()))
    assert total == expected
    minimum, maximum = magic_rows[magic][0x24:0x26]
    assert math.isclose(threshold, expected_threshold(minimum, maximum, base + expected), abs_tol=2e-7)
    scopes['stacking'].append(dict(counts=counts, base=base, magic=magic, bonus=total, threshold=threshold))
    stubs.update(c.stubs)
print('PASS cast-only Dexterity stacking', len(scopes['stacking']), flush=True)

bounds = Counter()
assert len(magic_rows) == len(tables['Magic']) == 226
for magic in sorted(magic_rows):
    row = tables['Magic'][str(magic)]
    minimum, maximum = magic_rows[magic][0x24:0x26]
    assert (minimum, maximum) == (row['analogDexterityMin'], row['analogDexterityMax'])
    bounds[minimum, maximum] += 1
    thresholds = []
    for base in (0, 20, 100):
        c = Casting([8330400], base, magic)
        bonus, threshold = c.cast_values()
        assert bonus == 30 and math.isclose(threshold, expected_threshold(minimum, maximum, base + bonus), abs_tol=2e-7)
        thresholds.append(threshold)
        stubs.update(c.stubs)
    scopes['spellRows'].append(dict(magic=magic, minimum=minimum, maximum=maximum, thresholds=thresholds))
for magic, present in ((-1, True), (4000, False)):
    c = Casting([8330400], 10, magic, present)
    assert c.cast_values() == (30, 0.)
    scopes['absent'].append(dict(magic=magic, profilePresent=present, threshold=0.))
assert bounds == {(0, 0): 1, (10, 50): 1, (10, 70): 224}
print('PASS', len(scopes['spellRows']), 'Magic rows at three base values', flush=True)

raw_animation_hashes = {
    2401: '9f731c5c632d063ee9063f0c0436c2aa3eb433b95108baf0d6b929e081efa64e',
    2528: '2d54cff0c82b4cecd7fb0c3d327aaa7027b13deb4271487adaa1ca9e054e137e',
}
animations = json.loads(args.animations.read_text())
raw_assets = {id: Path(f'{args.animations}.{id}.tae').read_bytes() for id in raw_animation_hashes}
for bank, clip, magic, flag in ((2401, 45000, 4000, 93), (2401, 45010, 4000, 29), (2528, 45000, 8000, 93)):
    bank_name = next(tae for bundle in animations['bundles'] for tae in bundle['taes'] if tae['ID'] == bank)
    assert bank_name['sha256'] == raw_animation_hashes[bank]
    asset = next(clip_data for clip_data in bank_name['animations'] if clip_data['ID'] == clip)
    event = next(e for e in asset['events'] if e['Type'] == 300 and
                 struct.unpack_from('<2h', bytes.fromhex(e['hex'])) == (flag, 5))
    payload = bytes.fromhex(event['hex'])
    assert struct.unpack_from('<2f', payload, 4) == (0., 1.)
    for effects in ([], [8330400], [8330400] * 2, [8330401], [330700] * 2):
        c = Casting(effects, 10, magic)
        bonus, threshold = c.cast_values()
        c.prepare_event()
        loader = NativeTae(c, raw_assets[bank], raw_animation_hashes[bank])
        assert loader.id == bank
        context = OBJ + 0xd100
        c.u.mem_write(context, bytes(0x40))
        while c.invoke(0x27d0400, [loader.animations[clip], context]):
            type_id, ptr = struct.unpack('<I4xQ', c.u.mem_read(context, 16))
            if type_id == 300 and c.u.mem_read(ptr, 16) == payload:
                break
        else:
            raise AssertionError((bank, clip, 'verified event missing'))
        time_ptr, = struct.unpack('<Q', c.u.mem_read(context + 0x20, 8))
        start, end = struct.unpack('<f4xf', c.u.mem_read(time_ptr, 12))
        assert math.isclose(start, event['StartTime'], abs_tol=1e-7)
        assert math.isclose(end, event['EndTime'], abs_tol=1e-7)
        outcomes = []
        for position in (0, .01, .25, .49, .51, .75, .99, 1):
            early, jump = c.at(context, start + (end - start) * position)
            assert c.event_threshold == threshold
            assert early == (flag == 93 and position >= threshold)
            assert jump == (JUMP_MASK if flag == 29 and position > threshold else 0)
            outcomes.append(dict(position=position, early=early, jump=jump))
        scopes['animation'].append(dict(bank=bank, clip=clip, magic=magic, flag=flag, effects=effects,
                                        start=start, end=end, bonus=bonus, threshold=threshold, outcomes=outcomes))
        stubs.update(c.stubs)
print('PASS', len(scopes['animation']), 'raw TAE cases at eight points per event', flush=True)

output = dict(schema=1, exeSha256=sha(inputs.raw), paramSha256=sha(inputs.param), paramHashes=hashes,
              regulationSha256=inputs.x['hashes']['regulation.bin'], taeHashes=raw_animation_hashes,
              families={id: dict(root=id, category=values[0], bonus=values[1]) for id, values in families.items()},
              magicBounds=[dict(minimum=a, maximum=b, count=count) for (a, b), count in sorted(bounds.items())],
              checks=scopes, gameplayVerified=False,
              native=dict(bonus='506750', threshold='456E60 → 6CFAE0 / 506750', event='410CA0 → 40C160 → 415DE0 → 456E60'),
              stubs=sorted(stubs | {'Player and animation module memory come from explicit fixtures with native virtual tables.',
                                     'Raw event and time range are relocated natively. Event time is an explicit input.',
                                     'Spell choice and animation choice are explicit. The full scheduler and HKS playback are not executed.'}))
args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2) + '\n')
