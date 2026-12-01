"""Trace the Dragon Communion enchant from a raw cast event to target bonuses."""
import argparse
import itertools
import json
import math
import struct
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_R8, UC_X86_REG_R14, UC_X86_REG_R15, UC_X86_REG_RCX,
    UC_X86_REG_RDX, UC_X86_REG_RIP, UC_X86_REG_RSP, UC_X86_REG_XMM0,
)

from native_animation_runtime import NativeTae
from native_effect_runtime import BASE, OBJ, STACK, STOP, Inputs, sha
from native_self_grant_runtime import AnimationSelfGrantActor, return_from_hook


parser = argparse.ArgumentParser(description=__doc__)
for name in ('exe', 'extracted', 'weapons', 'npcs', 'animations', 'output'):
    parser.add_argument(name, type=Path)
args = parser.parse_args()
inputs = Inputs(args.exe, args.extracted)
ROOT, SEED, LEAF = 8330700, 8330701, 8330702
STATE, DURATION = 2087, 45
BANK, CLIP = 2450, 45110
WEAPONS = (1000500, 7130000)
PACKET, TARGET, CONTEXT = OBJ + 0x8400, OBJ + 0x1a000, OBJ + 0xd100


def raw_table(path, stride, expected_hash):
    raw = path.read_bytes()
    assert sha(raw) == expected_hash
    rows = Inputs.table(raw, stride)
    assert len(rows) == struct.unpack_from('<H', raw, 10)[0]
    return rows


hashes = dict(
    AttachEffectParam='ae8128ed510a532d0fa7cb56fa9c86e4a44c9d815dd4ee01c05821d5f50a9827',
    AtkParam_Pc='1ec1893420053cbfb06e3efb269ade4ba9d6a617d1d3dbb370e837847be05676',
    EquipParamWeapon='28adf74850c88ca0b4bb01f355c4f1f8e1b662a56d77894ae74d591b72c1a0ea',
    NpcParam='4bfda3f7f3588fc1b3fd5508adcff8dc35537f786bb1dcbc044218eb476c20bf',
)
attaches = raw_table(args.extracted.with_suffix('.AttachEffectParam.param'), 0x44, hashes['AttachEffectParam'])
attacks = raw_table(args.extracted.with_suffix('.AtkParam_Pc.param'), 0x1d0, hashes['AtkParam_Pc'])
weapons = raw_table(args.weapons.with_suffix('.EquipParamWeapon.param'), 0x2a8, hashes['EquipParamWeapon'])
targets = raw_table(args.npcs.with_suffix('.NpcParam.param'), 0x350, hashes['NpcParam'])
assert sha(inputs.param) == '07ec636c5565d4551efeb53e6f08bc633b2aa4f2129f13c61b0638d69b1bc176'
for extract in (args.weapons, args.npcs):
    assert json.loads(extract.read_text())['hashes']['regulation.bin'] == inputs.x['hashes']['regulation.bin']
npc_fields = json.loads(args.npcs.read_text())['tables']['NpcParam']
weapon_fields = json.loads(args.weapons.read_text())['tables']['EquipParamWeapon']
assert all(bool(row[0x106] & 0x80) == bool(weapon_fields[str(id)]['isEnhance']) for id, row in weapons.items())
weak_masks = {id: row[0x14c] & 0x60 for id, row in targets.items()}
assert all(weak_masks[id] == (0x20 * fields['isWeakC'] | 0x40 * fields['isWeakD'])
           for id, fields in ((int(key), fields) for key, fields in npc_fields.items()))
assert [sum(value == mask for value in weak_masks.values()) for mask in (0, 0x20, 0x40, 0x60)] == [9419, 49, 119, 0]

attach = inputs.x['tables']['AttachEffectParam'][str(ROOT)]
root, seed, leaf = (inputs.spells[str(id)] for id in (ROOT, SEED, LEAF))
assert attach['passiveSpEffectId_1'] == struct.unpack_from('<i', attaches[ROOT], 0xc)[0] == ROOT
assert all(attach[k] == -1 for k in ('passiveSpEffectId_2', 'passiveSpEffectId_3', 'permanentSpEffectId', 'exclusivityId'))
assert (root['spCategory'], root['stateInfo'], root['effectEndurance']) == (10, STATE, -1)
assert (seed['spCategory'], seed['effectEndurance'], seed['cycleOccurrenceSpEffectId']) == (20, 0, LEAF)
assert (leaf['spCategory'], leaf['wepParamChange'], leaf['effectEndurance'], leaf['isExtendSpEffectLife']) == (162, 1, DURATION, 0)
assert all(row['invocationConditionsStateChange1'] == STATE for row in (seed, leaf))
for field, multiplier in (('physicsAttackRate', 1.1), ('weakDmgRateC', 1.2), ('weakDmgRateD', 1.3)):
    assert math.isclose(leaf[field], multiplier, abs_tol=1e-7)
animations = {
    2450: ('345ad85d7d4f3bff888b7a3a2c08c209beb880d6831ed8fa8033b3bec26e5ab2', (45110, 45111, 45160, 45161)),
    2451: ('a6bea2585d54d8755247f1b6a6ebf077c774d24119f8f8cb494be4e4c2c839cd', (45110, 45160)),
    2452: ('4c936a418b85adc69e06a53f19c4f0c071be0ab7bed40b1ece0f00f176d7f631', (45110, 45120)),
    2454: ('1646b4973e4efbcfef626122a7f0e6c702416d8986197a24549415fa50de0d1e', (45110,)),
    2455: ('2559db2fae4e3393785984dd8922fc4b8a66f508f876f5525729a879ac37a0cb', (45110,)),
    2467: ('bc717e12e12e55fdae883a3f22716a7faeff44a356ae6cd3bbabddbdfdfa61ef', (45110, 45111)),
    2523: ('c9713a3303b40af1b3d5f8d7a9f4b81bb943f56c02cce8d5a6bbdd38e8abea40', (45110, 45120)),
}
tae_raw = {bank: Path(f'{args.animations}.{bank}.tae').read_bytes() for bank in animations}
hit_blocks = ((0x43a976, 0x43a9ce), (0x43b8f2, 0x43b94a))


def close(actual, expected):
    assert len(actual) == len(expected)
    assert all(math.isclose(a, b, abs_tol=2e-7) for a, b in zip(actual, expected)), (actual, expected)


class DragonEnchant(AnimationSelfGrantActor):
    def __init__(self, weapon, copies, bank=BANK, clip=CLIP):
        super().__init__(inputs)
        self.weapon = weapon
        self.hands = []
        self.q(OBJ + 0x6450, STOP + 0x800)
        for _ in range(copies):
            self.grant(ROOT)
        self.tick(0)
        tae = NativeTae(self, tae_raw[bank], animations[bank][0])
        assert tae.id == bank
        context = tae.select(clip, 67, effect_id=SEED)
        assert context == CONTEXT
        time_ptr, = struct.unpack('<Q', self.u.mem_read(context + 0x20, 8))
        self.event_time, end = struct.unpack('<f4xf', self.u.mem_read(time_ptr, 12))
        close([self.event_time, end], [0, 2 / 30])
        self.event = bytes(self.u.mem_read(context, 0x40))
        self.q(TARGET, TARGET + 0x100)
        self.q(TARGET + 0x2a0, STOP + 0x801)
        self.q(TARGET + 0x300, TARGET + 0x400)

    def hook(self, u, address, size, user):
        pc = address - BASE
        if address == STOP + 0x800:
            self.hands.append(u.reg_read(UC_X86_REG_RDX) & 0xffffffff)
            return_from_hook(u, self.weapon)
        elif address == STOP + 0x801:
            return_from_hook(u, TARGET + 0x300)
        elif pc == 0x42c120:
            assert u.reg_read(UC_X86_REG_RCX) == TARGET + 0x380
            return_from_hook(u, TARGET)
        elif pc == 0xea7fc0:
            wrapper = u.reg_read(UC_X86_REG_RCX)
            id = u.reg_read(UC_X86_REG_RDX) & 0xffffffff
            row_ptr = OBJ + 0x19000 if id in weapons else 0
            if row_ptr:
                u.mem_write(row_ptr, weapons[id])
            u.mem_write(wrapper, struct.pack('<I4xQI', id, row_ptr, id))
            return_from_hook(u, wrapper)
        elif pc == 0xea9a60:
            return_from_hook(u, u.reg_read(UC_X86_REG_RCX))
        elif pc == 0xe6d630:
            wrapper = u.reg_read(UC_X86_REG_RCX)
            assert u.reg_read(UC_X86_REG_RDX) == 1
            id = u.reg_read(UC_X86_REG_R8) & 0xffffffff
            u.mem_write(OBJ + 0xa800, attacks[id])
            u.mem_write(wrapper, struct.pack('<iii4xQ', id, 0, 1, OBJ + 0xa800))
            return_from_hook(u, wrapper)
        else:
            super().hook(u, address, size, user)

    def tick(self, dt):
        self.qualify()
        self.update(dt)

    def cast(self, fps):
        self.u.mem_write(CONTEXT, self.event)
        self.dispatch_animation(CONTEXT, self.event_time)
        for _ in range(fps // 10):
            self.tick(1 / fps)

    def active(self):
        return {n['id']: n['lifetime'] for n in self.nodes()
                if n['id'] in (LEAF, 3160, 3162) and not n['flags'] & 0x800c0003}

    def packet(self, kind):
        self.u.mem_write(PACKET, bytes(0x300))
        self.u.mem_write(PACKET + 8, struct.pack('<iiB', 2, 1, kind))
        self.u.mem_write(OBJ + 0xa800, attacks[2])
        self.q(OBJ + 0xb010, OBJ + 0xa800)
        self.invoke(0xe6d530, [OBJ + 0xb000, PACKET + 0x14])
        self.u.mem_write(PACKET + 0xe8, struct.pack('<i', self.weapon))
        self.invoke(0x502830, [OBJ, PACKET, self.weapon, -1])
        rates = [struct.unpack('<f', self.u.mem_read(PACKET + offset, 4))[0]
                 for offset in (0x90, 0xa4, 0xa8, 0xac, 0xb0)]
        return dict(rates=rates, weak=list(struct.unpack('<6f', self.u.mem_read(PACKET + 0xcc, 24))))

    def source_rates(self):
        rates = []
        for channel in range(6):
            self.invoke(0x440970, [0, channel, PACKET])
            rates.append(self.returned_float())
        return rates

    def target_rates(self, target, weak):
        self.u.mem_write(TARGET + 0x400, targets[target])
        hit_context = TARGET + 0x800
        self.u.mem_write(hit_context + 0xd8, struct.pack('<6f', *weak))
        outcomes = []
        for start, end in hit_blocks:
            self.u.reg_write(UC_X86_REG_R14, hit_context)
            self.u.reg_write(UC_X86_REG_R15, TARGET + 0x380)
            self.u.reg_write(UC_X86_REG_RSP, STACK + 0x8000)
            self.u.emu_start(BASE + start, BASE + end, count=2000)
            assert self.u.reg_read(UC_X86_REG_RIP) == BASE + end
            outcomes.append(self.returned_float())
        return outcomes

    def returned_float(self):
        bits = self.u.reg_read(UC_X86_REG_XMM0) & 0xffffffff
        return struct.unpack('<f', struct.pack('<I', bits))[0]


checks = dict(animations=[], activation=[], targets=[], lifecycle=[], overlap=[], extension=[])
stubs = set()
for copies, weapon, fps in itertools.product((0, 1, 3), WEAPONS, (30, 60, 120)):
    actor = DragonEnchant(weapon, copies)
    actor.cast(fps)
    enabled = bool(copies and weapons[weapon][0x106] & 0x80)
    assert list(actor.active()) == ([LEAF] if enabled else []), (copies, weapon, fps, actor.nodes())
    packets = {}
    for kind in (0, 1, 2, 3, 4):
        actual = actor.packet(kind)
        right = enabled and kind == 1
        close(actual['rates'], [1.1 if right else 1, 1, 1, 1, 1])
        close(actual['weak'], [1, 1, 1.2 if right else 1, 1.3 if right else 1, 1, 1])
        packets[kind] = actual
    checks['activation'].append(dict(copies=copies, weapon=weapon, fps=fps, packets=packets,
                                     active=actor.active(), hands=actor.hands))
    stubs.update(actor.stubs)
print('animation and attack packets', len(checks['activation']), flush=True)

for bank, (_, clips) in animations.items():
    for clip, copies in itertools.product(clips, (0, 1)):
        actor = DragonEnchant(WEAPONS[0], copies, bank, clip)
        actor.cast(60)
        assert list(actor.active()) == ([LEAF] if copies else []), (bank, clip, copies, actor.nodes())
        checks['animations'].append(dict(bank=bank, clip=clip, copies=copies, active=actor.active()))

for copies, kind in itertools.product((0, 1, 3), (0, 1, 2, 3, 4)):
    actor = DragonEnchant(WEAPONS[0], copies)
    before = actor.packet(kind)
    baseline = actor.source_rates()
    actor.cast(60)
    after = actor.packet(kind)
    buffed = actor.source_rates()
    for id in (10000000, 30100100, 45000000, 45020920, 45100000, 45110000, 49000000, 85300010):
        normal, enhanced = (actor.target_rates(id, rates) for rates in (baseline, buffed))
        factor = (1.2 if weak_masks[id] == 0x20 else 1.3 if weak_masks[id] == 0x40 else 1) if copies and kind == 1 else 1
        assert all(rate > 0 for rate in normal)
        close([b / a for a, b in zip(normal, enhanced)], [factor] * len(hit_blocks))
        checks['targets'].append(dict(copies=copies, kind=kind, npc=id, mask=weak_masks[id],
                                      original=normal, buffed=enhanced, sourceBefore=baseline, sourceAfter=buffed,
                                      physicalBefore=before['rates'][0], physicalAfter=after['rates'][0]))
print('target bonuses', len(checks['targets']), flush=True)

for copies, fps in itertools.product((1, 3), (30, 60, 120)):
    actor = DragonEnchant(WEAPONS[0], copies)
    actor.cast(fps)
    before = actor.active()[LEAF]
    for _ in range(5):
        actor.tick(1)
    aged = actor.active()[LEAF]
    actor.cast(fps)
    refreshed = actor.active()[LEAF]
    assert abs(before - DURATION) < .12 and abs(aged - before + 5) < 1e-5
    assert abs(refreshed - before) < 1e-5, (copies, fps, before, aged, refreshed)
    for _ in range(44):
        actor.tick(1)
    assert LEAF in actor.active()
    span = 44
    for frame in range(fps * 2):
        actor.tick(1 / fps)
        if LEAF not in actor.active():
            span += (frame + 1) / fps
            break
    assert abs(span - refreshed) <= 3 / fps, (copies, fps, span, refreshed, actor.nodes())
    close(actor.packet(1)['rates'], [1.] * 5)
    checks['lifecycle'].append(dict(copies=copies, fps=fps, initial=before, aged=aged, refreshed=refreshed,
                                    expirationSinceRefreshSample=span))

for before, after in itertools.product((3160, 3162), repeat=2):
    actor = DragonEnchant(WEAPONS[0], 1)
    actor.grant(before)
    actor.tick(1 / 60)
    actor.cast(60)
    on_cast = sorted(actor.active())
    assert on_cast == ([LEAF] if before == 3160 else [3162, LEAF]), (before, on_cast)
    actor.grant(after)
    actor.tick(1 / 60)
    after_grease = sorted(actor.active())
    expected = ([3160] if before == 3160 else [3160, 3162]) if after == 3160 else [3162, LEAF]
    assert after_grease == expected, (before, after, after_grease)
    close(actor.packet(1)['rates'], [1 if after == 3160 else 1.1, 1, 1, 1, 1])
    checks['overlap'].append(dict(before=before, after=after, afterCast=on_cast, afterGrease=after_grease))

print('timing and oil overlap', len(checks['lifecycle']), len(checks['overlap']), flush=True)

for extension in (0, 330600, 7006400, 8330500, 8851300, 8851350):
    actor = DragonEnchant(WEAPONS[0], 1)
    if extension:
        actor.grant(extension)
        actor.tick(0)
    actor.cast(60)
    remaining = actor.active()[LEAF]
    assert abs(remaining - DURATION) < .12
    checks['extension'].append(dict(root=extension, remaining=remaining))

evidence = dict(schema=1, exeSha256=sha(inputs.raw), regulationSha256=inputs.x['hashes']['regulation.bin'],
                paramSha256=sha(inputs.param), paramHashes=hashes,
                taeHashes={bank: items[0] for bank, items in animations.items()},
                root=ROOT, seed=SEED, leaf=LEAF, state=STATE, duration=DURATION, physicalRate=1.1,
                weakRates=[1, 1, 1.2, 1.3, 1, 1], npcMasks=dict(total=len(targets), c=49, d=119, both=0),
                checks=checks, gameplayVerified=False,
                native=dict(grant='410CA0 → 40FF20', attack='502830', source='440970 → EA7ED0',
                            target='3C9710', hitBlocks=[dict(start=f'{start:X}', end=f'{end:X}',
                                                            sha256=sha(inputs.pe.get_data(start, end - start)))
                                                       for start, end in hit_blocks]),
                stubs=sorted(stubs | {'Explicit equipment, raw PARAM lookup wrappers, animation owner and NPC row lookup.',
                                      'Source rates are passed to the original hit blocks using an explicit hit context. 42C120 returns the target fixture. Collision and final HP write are outside the probe.'}))
print('PASS', {key: len(rows) for key, rows in checks.items()}, flush=True)
args.output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + '\n')
