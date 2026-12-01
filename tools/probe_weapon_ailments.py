"""Trace three legendary weapon bonuses through native ailment and attack code."""
import itertools
import json
import math
import struct

from unicorn.x86_const import UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_R8

from native_animation_runtime import NativeTae
from native_effect_runtime import BASE, OBJ, STOP, sha
from native_self_grant_runtime import AnimationSelfGrantActor, return_from_hook
from probe_friede_frost import ATTACK_RATES, WeaponAssembly, attack_rates, step

FAMILIES = {
    9170100: dict(weapon=17010000, root=8981902, leaf=8981903, marker=501, onset=500,
                  behavior=2100, bullet=1000, attack=301711900, buildup=[105113, 105110],
                  gauge=2, attackRates=[1.3] * 5, duration=20, layers=False),
    9130310: dict(weapon=18510000, root=8981930, leaf=8981931, marker=1121, onset=1120,
                  behavior=2108, bullet=1025, attack=1800000, buildup=[107013, 107010],
                  gauge=1, attackRates=[1.2] * 4 + [1.05], duration=30, layers=False),
    9040900: dict(weapon=19500000, root=8981906, leaf=8981907, marker=501, onset=500,
                  behavior=2100, bullet=1000, attack=1901100, buildup=[105113, 105110],
                  gauge=2, attackRates=[1.15] * 5, duration=30, layers=True),
}
WEAPON = FAMILIES[9040900]['weapon']
ART = 5120
TAE_HASH = '03218eb96bd68b9d6498020b02f4219396d69463aeaa1545f7f6ca3e8cdafc35'
WINDOWS = {40010: (0.5, 17 / 30), 40020: (58 / 30, 2)}
HAND_BRANCHES = {1: (100620, 8981011, 8981013), 2: (100621, 8981012, 8981014)}
PAYLOAD, PULSE = 1632001, 1632002


def active(actor, effect):
    return [node for node in actor.nodes() if node['id'] == effect and not node['flags'] & 0x800c0003]


def verify_rates(actual, counts):
    expected = [math.prod(f['attackRates'][channel] ** count for f, count in zip(FAMILIES.values(), counts))
                for channel in range(5)]
    for kind, channels in enumerate(actual):
        assert all(math.isclose(value, target if kind != 5 else 1, abs_tol=4e-7)
                   for value, target in zip(channels, expected)), (kind, channels, expected)
    return [round(value, 6) for value in actual[1]]


class BloodflameActor(AnimationSelfGrantActor):
    def __init__(self, inputs, weapons, attacks, animation, hand, weapon=WEAPON):
        super().__init__(inputs)
        self.weapons, self.attacks, self.hand, self.weapon = weapons, attacks, hand, weapon
        self.q(OBJ + 0x6478, STOP + 0x800)
        self.tae = NativeTae(self, animation, TAE_HASH)
        assert self.tae.id == 2913

    def hook(self, u, address, size, user):
        pc = address - BASE
        if address == STOP + 0x800:
            return_from_hook(u, 2 if self.hand == 2 else 0)
        elif pc == 0x3cf020:
            return_from_hook(u, self.weapon)
        elif pc == 0xea7fc0:
            wrapper = u.reg_read(UC_X86_REG_RCX)
            weapon = u.reg_read(UC_X86_REG_RDX) & 0xffffffff
            row = self.weapons.get(weapon)
            ptr = OBJ + 0x1c000 if row else 0
            if row:
                u.mem_write(ptr, row)
            u.mem_write(wrapper, struct.pack('<I4xQI', weapon, ptr, weapon))
            return_from_hook(u, wrapper)
        elif pc == 0xea9a60:
            return_from_hook(u, u.reg_read(UC_X86_REG_RCX))
        elif pc == 0xe6d630:
            attack = u.reg_read(UC_X86_REG_R8) & 0xffffffff
            assert u.reg_read(UC_X86_REG_RDX) == 1
            wrapper = u.reg_read(UC_X86_REG_RCX)
            ptr = OBJ + 0x1b000
            u.mem_write(ptr, self.attacks[attack])
            u.mem_write(wrapper, struct.pack('<iii4xQ', attack, 0, 1, ptr))
            return_from_hook(u, wrapper)
        else:
            super().hook(u, address, size, user)

    def cast(self, clip, seed, fps=60):
        event = self.tae.select(clip, 66, effect_id=seed)
        ptr, = struct.unpack('<Q', self.u.mem_read(event + 0x20, 8))
        start, end = struct.unpack('<f4xf', self.u.mem_read(ptr, 12))
        assert all(math.isclose(got, expected, abs_tol=2e-7) for got, expected in zip((start, end), WINDOWS[clip]))
        self.dispatch_animation(event, start)
        for _ in range(5):
            step(self, fps)

    def attack_packet(self, kind, attack):
        vector, ctx, tag_source = OBJ + 0x8000, OBJ + 0x8400, OBJ + 0xb400
        self.q(vector + 8, OBJ + 0x8200)
        self.q(vector + 0x10, OBJ + 0x8200)
        self.q(vector + 0x18, OBJ + 0x8300)
        self.u.mem_write(ctx, bytes(0x300))
        self.u.mem_write(ctx + 0x122, bytes([kind]))
        self.u.mem_write(ctx + 0x190, struct.pack('<i', self.weapon))
        self.u.mem_write(ctx + 0x40, struct.pack('<iii', attack, 1, 0))
        self.u.mem_write(ctx + 0x280, struct.pack('<i', 10))
        self.u.mem_write(OBJ + 0xb000, self.attacks[attack])
        self.q(tag_source + 0x10, OBJ + 0xb000)
        self.invoke(0xe6d530, [tag_source, ctx + 0x124])
        self.invoke(0x50f230, [OBJ + 0x8800, ctx])
        self.invoke(0x506200, [OBJ, vector, OBJ + 0x8800])
        end, = struct.unpack('<Q', self.u.mem_read(vector + 0x10, 8))
        count = (end - (OBJ + 0x8200)) // 4
        assert 0 <= count < 64
        effects = list(struct.unpack(f'<{count}i', self.u.mem_read(OBJ + 0x8200, count * 4))) if count else []
        self.u.mem_write(ctx, bytes(0x300))
        self.u.mem_write(ctx + 8, struct.pack('<iiB', attack, 1, kind))
        self.invoke(0xe6d530, [tag_source, ctx + 0x14])
        self.u.mem_write(ctx + 0xe8, struct.pack('<i', self.weapon))
        self.invoke(0x502830, [OBJ, ctx, self.weapon, -1])
        fire, = struct.unpack('<f', self.u.mem_read(ctx + 0x60, 4))
        return effects, fire


def probe_weapon_ailments(inputs, extracted, assets_path, reinforce_path, tae_path, output, hit_class, onset_class):
    tables = dict(EquipParamWeapon=assets_path, ReinforceParamWeapon=reinforce_path,
                  AtkParam_Pc=extracted, BehaviorParam_PC=extracted, Bullet=extracted)
    raw = {name: path.with_suffix(f'.{name}.param').read_bytes() for name, path in tables.items()}
    hashes = dict(EquipParamWeapon='28adf74850c88ca0b4bb01f355c4f1f8e1b662a56d77894ae74d591b72c1a0ea',
                  ReinforceParamWeapon='3d21d0bb1803fbe9df43b083414e365bdd62fa9d13e71c5282898136caae48fd',
                  AtkParam_Pc='1ec1893420053cbfb06e3efb269ade4ba9d6a617d1d3dbb370e837847be05676',
                  BehaviorParam_PC='f8fa3fd27cb98d45a3e24c69d71d8751df9202e6e379dc34fd77d4ef2e1240bb',
                  Bullet='ddce4888040a061cf982a237e8f6e3ddce5f2162a238865a072f75d27b5e9d44')
    assert {name: sha(value) for name, value in raw.items()} == hashes
    regulation = inputs.x['hashes']['regulation.bin']
    assets = json.loads(assets_path.read_text())
    assert assets['hashes']['regulation.bin'] == json.loads(reinforce_path.read_text())['hashes']['regulation.bin'] == regulation
    weapons = inputs.table(raw['EquipParamWeapon'], 0x2a8)
    attacks = inputs.table(raw['AtkParam_Pc'], 0x1d0)
    animation = tae_path.read_bytes()
    assembly = WeaponAssembly(inputs, {0: raw['EquipParamWeapon'], 4: raw['ReinforceParamWeapon']})
    checks = {key: [] for key in ('assembly', 'onset', 'recipients', 'mixed', 'lifecycle', 'art', 'outgoing', 'lease', 'pulses')}
    for attach, f in FAMILIES.items():
        weapon, root, leaf = (f[k] for k in ('weapon', 'root', 'leaf'))
        assert struct.unpack_from('<i', weapons[weapon], 0x29c)[0] == attach
        assert struct.unpack_from('<i', weapons[weapon], 0x50)[0] == root
        base, buff, marker, onset = (inputs.spells[str(f[k])] for k in ('root', 'leaf', 'marker', 'onset'))
        assert base['cycleOccurrenceSpEffectId'] == leaf and base['invocationConditionsStateChange1'] == marker['stateInfo']
        assert (buff['spCategory'], buff['effectEndurance']) == (10 if f['layers'] else 20, f['duration'])
        assert all(math.isclose(buff[key], rate, abs_tol=1e-7) for key, rate in zip(ATTACK_RATES, f['attackRates']))
        assert onset['behaviorId'] == f['behavior']
        behavior = inputs.x['tables']['BehaviorParam_PC'][str(f['behavior'])]
        assert (behavior['refType'], behavior['refId']) == (1, f['bullet'])
        bullet = inputs.x['tables']['Bullet'][str(f['bullet'])]
        assert (bullet['spEffectId0'], bullet['atkId_Bullet'], bullet['hitRadiusMax'], bullet['life']) == (f['marker'], 2, 7, .5)
        for level in range(6):
            row = assembly.effects(weapon + level)
            assert row['passive'] == [root]
            assert row['hit'] == ([f['buildup'][1]] if level else ([2, f['buildup'][0]] if f['gauge'] == 1 else [f['buildup'][0], 2]))
            checks['assembly'].append(row)
        for effect, resistance in itertools.product(f['buildup'], (1, 500)):
            row = inputs.spells[str(effect)]
            assert row['cycleOccurrenceSpEffectId'] == f['onset']
            actor = onset_class(resistance)
            actor.kind = f['gauge']
            actor.hit(effect, f['attack'], scale=1)
            emission = 0x50aa20 if f['gauge'] == 1 else 0x50a8d0
            for frame in range(10):
                actor.frame = frame
                step(actor, 60)
                actor.invoke(emission, [OBJ])
            buildup = row['diseaseAttackPower' if f['gauge'] == 1 else 'bloodAttackPower']
            assert actor.remaining() == (resistance - buildup if resistance > 1 else resistance)
            assert [shot['behavior'] for shot in actor.shots] == ([f['behavior']] if resistance == 1 else [])
            checks['onset'].append(dict(attach=attach, effect=effect, resistance=resistance,
                                       remaining=actor.remaining(), shots=actor.shots))

    def equip(copies, relation=6, same=False):
        actor = hit_class()
        actor.u.mem_write(OBJ + 0x62074, bytes([relation]))
        actor.u.mem_write(OBJ + 0x6074, b'\1')
        actor.same = same
        for f, count in zip(FAMILIES.values(), copies):
            for _ in range(count):
                actor.grant(f['root'])
        actor.qualify()
        actor.update(0)
        return actor

    for index, (attach, f) in enumerate(FAMILIES.items()):
        for copies, (relation, same) in itertools.product((0, 1, 3), [(i, False) for i in range(10)] + [(1, True)]):
            actor = equip([copies if n == index else 0 for n in range(3)], relation, same)
            actor.hit(f['marker'])
            eligible = same or relation in (6, 7, 8, 9)
            present = any(node['id'] == f['marker'] for node in actor.nodes())
            assert present == eligible, (attach, copies, relation, same, actor.nodes())
            for _ in range(8):
                step(actor, 60)
            expected = [int(bool(copies and eligible and n == index)) for n in range(3)]
            assert [len(active(actor, f['leaf'])) for f in FAMILIES.values()] == expected
            rates = verify_rates(attack_rates(actor), expected)
            checks['recipients'].append(dict(attach=attach, copies=copies, relation=relation, same=same, rates=rates))
    for copies in itertools.product((0, 1, 3), repeat=3):
        actor = equip(copies)
        rates = []
        for wave in (1, 2):
            actor.hit(501)
            actor.hit(1121)
            for _ in range(8):
                step(actor, 60)
            expected = [int(bool(n)) * (wave if f['layers'] else 1) for f, n in zip(FAMILIES.values(), copies)]
            assert [len(active(actor, f['leaf'])) for f in FAMILIES.values()] == expected
            rates.append(verify_rates(attack_rates(actor), expected))
            if wave == 1:
                for _ in range(292):
                    step(actor, 60)
        lifetimes = [[node['lifetime'] for node in active(actor, f['leaf'])] for f in FAMILIES.values()]
        for f, values in zip(FAMILIES.values(), lifetimes):
            assert not values or abs(values[-1] - f['duration']) < .2
            if len(values) == 2:
                assert f['layers'] and abs(values[0] - values[1] + 5) < .02
        checks['mixed'].append(dict(copies=copies, attackRates=rates, lifetimes=lifetimes))
    print('PASS weapon assembly, onset, recipients and mixed rates', *(len(checks[k]) for k in ('assembly','onset','recipients','mixed')), flush=True)
    for index, (attach, f) in enumerate(FAMILIES.items()):
        cases = [(fps, [0, 5]) for fps in (30, 60, 120)]
        if f['layers']:
            cases.append((60, [i / 4 for i in range(48)]))
        for fps, starts in cases:
            actor = equip([1 if i == index else 0 for i in range(3)])
            trigger_frames = {round(t * fps) for t in starts}
            transitions, last = [], 0
            for frame in range(round((starts[-1] + f['duration'] + 1) * fps)):
                if frame in trigger_frames:
                    actor.hit(f['marker'])
                step(actor, fps)
                count = len(active(actor, f['leaf']))
                if count != last:
                    transitions.append([frame, count])
                    last = count
            layers = len(starts) if f['layers'] else 1
            assert max(count for _, count in transitions) == layers and last == 0
            expiration = [row[0] for row in transitions[layers:]]
            expected = [(t + f['duration']) * fps for t in (starts if f['layers'] else starts[-1:])]
            assert len(expiration) == len(expected) and all(abs(a - b) <= 5 for a, b in zip(expiration, expected))
            checks['lifecycle'].append(dict(attach=attach, fps=fps, starts=starts, transitions=transitions))
    print('PASS timed weapon layers', len(checks['lifecycle']), flush=True)

    fields = assets['tables']['EquipParamWeapon'][str(WEAPON)]
    art = inputs.x['tables']['SwordArtsParam'][str(ART)]
    assert fields['swordArtsParamId'] == ART and (art['sparringGroundsWeaponId'], art['swordArtsType']) == (WEAPON, 313)
    rows = inputs.spells
    for hand, (_, seed, leaf) in HAND_BRANCHES.items():
        assert rows[str(seed)]['cycleOccurrenceSpEffectId'] == leaf
        buff = rows[str(leaf)]
        assert (buff['atkOccurrenceSpEffectId'], buff['effectEndurance'], buff['fireAttackPower'], buff['wepParamChange'],
                buff['isExtendSpEffectLife'], buff['bAdjustFaithAblity']) == (PAYLOAD, 60, 18, hand, 1, 1)
    pulse = rows[str(PULSE)]
    assert (rows[str(PAYLOAD)]['cycleOccurrenceSpEffectId'], rows[str(PAYLOAD)]['effectEndurance'], pulse['bloodAttackPower']) == (PULSE, 2, 2)
    assert math.isclose(rows[str(PAYLOAD)]['motionInterval'], .1, abs_tol=1e-8)
    for clip, hand, state in itertools.product(WINDOWS, HAND_BRANCHES, (0, 1, 2)):
        _, seed, leaf = HAND_BRANCHES[hand]
        actor = BloodflameActor(inputs, weapons, attacks, animation, state)
        if state:
            actor.grant(HAND_BRANCHES[state][0])
        actor.qualify()
        actor.update(0)
        actor.cast(clip, seed)
        lease = [node['lifetime'] for node in active(actor, leaf)]
        assert len(lease) == int(hand == state)
        assert not lease or math.isclose(lease[0], 60, abs_tol=.15)
        checks['art'].append(dict(clip=clip, hand=hand, state=state, lease=lease))
    for hand, weapon, enabled in itertools.product(HAND_BRANCHES, (WEAPON, 1000500), (False, True)):
        marker, seed, leaf = HAND_BRANCHES[hand]
        actor = BloodflameActor(inputs, weapons, attacks, animation, hand, weapon)
        actor.grant(marker)
        actor.qualify()
        actor.update(0)
        if enabled:
            actor.cast(40010, seed)
            actor.cast(40020, seed)
        packets = []
        for kind in range(13):
            effects, fire = actor.attack_packet(kind, 1901100 if weapon == WEAPON else 10000)
            eligible = enabled and kind in (hand, 11, 12)
            assert effects == ([PAYLOAD] if eligible else []) and fire == (18 if eligible else 0)
            packets.append([effects, fire])
        checks['outgoing'].append(dict(hand=hand, weapon=weapon, enabled=enabled, packets=packets))
    for hand, extensions in itertools.product(HAND_BRANCHES, ((), (330600,), (8330500,), (330600, 8330500))):
        marker, seed, leaf = HAND_BRANCHES[hand]
        actor = BloodflameActor(inputs, weapons, attacks, animation, hand)
        for effect in (marker, *extensions):
            actor.grant(effect)
        actor.qualify()
        actor.update(0)
        actor.cast(40010, seed)
        for _ in range(30):
            step(actor, 60)
        actor.cast(40020, seed)
        refreshed, = active(actor, leaf)
        assert math.isclose(refreshed['lifetime'], 60, abs_tol=.12)
        multiplier = 1 + sum(rows[str(effect)]['extendLifeRate'] - 1 for effect in extensions)
        for frame in range(round((60 * multiplier + 1) * 10)):
            if not active(actor, leaf):
                break
            step(actor, 10)
        assert not active(actor, leaf) and abs(frame / 10 - 60 * multiplier) < .25
        checks['lease'].append(dict(hand=hand, extensions=extensions, multiplier=round(multiplier, 3), expiredAt=frame / 10))
    for fps, starts in itertools.product((30, 60, 120), ((0,), (0, .5), (0, .5, 1))):
        actor = hit_class(maximum=1000)
        actor.kind = 2
        transitions, before = [], 1000
        frames = {round(t * fps) for t in starts}
        for frame in range(round((starts[-1] + 3) * fps)):
            if frame in frames:
                actor.hit(PAYLOAD, 1901100, scale=1)
            step(actor, fps)
            after = actor.remaining()
            if after != before:
                transitions.append([frame, before - after])
                before = after
        assert before == 1000 - 42 * len(starts)
        assert all(delta % 2 == 0 and 0 < delta <= 2 * len(starts) for _, delta in transitions)
        assert transitions[0] == [0, 2] and abs(transitions[-1][0] - (starts[-1] + 2) * fps) <= 2
        checks['pulses'].append(dict(fps=fps, starts=starts, transitions=transitions))
    evidence = dict(schema=1, exeSha256=sha(inputs.raw), regulationSha256=regulation, paramSha256=sha(inputs.param),
                    paramHashes=hashes,
                    weaponNameSha256=assets['hashes']['msg/zhocn/item_dlc01.msgbnd.dcx'],
                    families={id: {**f, 'name': assets['texts']['zh_CN']['WeaponName'][str(f['weapon'])]} for id, f in FAMILIES.items()},
                    bloodflame=dict(weapon=WEAPON, art=ART, taeSha256=TAE_HASH, branches=HAND_BRANCHES,
                                    fire=18, enchantDuration=60, payload=PAYLOAD, pulse=PULSE, buildup=2,
                                    buildupDuration=2, buildupInterval=.1), checks=checks,
                    native=dict(assembly='EA7FC0 → 6A2EEA–6A307E', hit='43BE60 → 3C80A0 → 42D110',
                                onset='50A8D0 / 50AA20 → 3975D0', attack='502830',
                                animation='27D0F10 → 27D0400 → 410CA0', packet='E6D530 → 50F230 → 506200'),
                    limitations=['Weapon instances, hand style and impact arrivals are explicit. Full action selection, geometry, equip rebuild and multiplayer are not executed.',
                                 'The 18 fire points are read before final Faith scaling. Status recipients use neutral buildup scale and sufficient resistance to avoid a threshold proc in pulse tests.',
                                 'Layer tests cover 48 sequential eligible notices without assigning a global maximum.'], gameplayVerified=False)
    output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + '\n')
    print('PASS weapon ailments', {k: len(v) for k, v in checks.items()}, flush=True)
