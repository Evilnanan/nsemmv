"""Verify the attack draw and incoming-damage cycle of relic effect 7006503."""
import argparse
import itertools
import json
import math
import struct
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_RAX, UC_X86_REG_RBX, UC_X86_REG_RCX, UC_X86_REG_RDX,
    UC_X86_REG_R8, UC_X86_REG_XMM0,
)

from native_effect_runtime import BASE, OBJ, STOP, Inputs, sha
from native_self_grant_runtime import SelfGrantActor, return_from_hook

EFFECT = 7006503
ROOTS = (7006501, 7006502, 7006503)
PULSE = 7006504
ATTACK_ID = 210741000
RATE_OFFSETS = (0x90, 0xa4, 0xa8, 0xac, 0xb0)
PARAMS = {
    'AttachEffectParam': (0x44, 'ae8128ed510a532d0fa7cb56fa9c86e4a44c9d815dd4ee01c05821d5f50a9827'),
    'AtkParam_Pc': (0x1d0, '1ec1893420053cbfb06e3efb269ade4ba9d6a617d1d3dbb370e837847be05676'),
    'BehaviorParam_PC': (0x20, 'f8fa3fd27cb98d45a3e24c69d71d8751df9202e6e379dc34fd77d4ef2e1240bb'),
    'Bullet': (0x15c, 'ddce4888040a061cf982a237e8f6e3ddce5f2162a238865a072f75d27b5e9d44'),
    'Magic': (0xac, '17742eeafe4fade863f3a7ee5f7ff483bd4897f765802fe4a1954dfa8107b63e'),
}


class AttackRoll(SelfGrantActor):
    def __init__(self, inputs, params, copies, random_words=()):
        super().__init__(inputs)
        self.params = params
        self.random_words = iter(random_words)
        self.reduced = []
        self.last_word = None
        self.q(OBJ + 0xf800, OBJ + 0xf880)
        self.q(OBJ + 0xf888, STOP + 0x500)
        for offset, callback in ((0x18, 0x620), (0x250, 0x621), (0x258, 0x622), (0x450, 0x621), (0x458, 0x622)):
            self.q(OBJ + 0x6200 + offset, STOP + callback)
        for _ in range(copies):
            for root in ROOTS:
                self.grant(root)

    def hook(self, u, address, size, user):
        pc = address - BASE
        rcx, rdx = u.reg_read(UC_X86_REG_RCX), u.reg_read(UC_X86_REG_RDX)
        if pc == 0x6af4e0:
            return_from_hook(u, OBJ + 0xf800)
        elif address == STOP + 0x500:
            self.last_word = next(self.random_words)
            return_from_hook(u, self.last_word)
        elif pc == 0xf563c0:
            assert (rdx, u.reg_read(UC_X86_REG_R8)) == (0, 99)
        elif pc == 0x504415:
            node = u.reg_read(UC_X86_REG_RBX)
            effect = struct.unpack('<i', u.mem_read(node + 8, 4))[0]
            draw = u.reg_read(UC_X86_REG_RAX) & 0xffffffff
            assert draw == self.last_word % 100
            self.reduced.append([effect, draw])
        elif pc == 0x3d4960:
            return_from_hook(u)
        elif address == STOP + 0x620:
            return_from_hook(u, 1)
        elif address == STOP + 0x621:
            return_from_hook(u, -1)
        elif address == STOP + 0x622:
            u.mem_write(rdx, struct.pack('<i', -1))
            return_from_hook(u, rdx)
        elif pc == 0xe6d630:
            attack = u.reg_read(UC_X86_REG_R8) & 0xffffffff
            assert rdx == 1
            u.mem_write(OBJ + 0xa800, self.params['AtkParam_Pc'][attack])
            u.mem_write(rcx, struct.pack('<iii4xQ', attack, 0, 1, OBJ + 0xa800))
            return_from_hook(u, rcx)
        elif pc in (0xe926c0, 0xe6fcb0):
            name = 'Magic' if pc == 0xe926c0 else 'BehaviorParam_PC'
            u.mem_write(OBJ + 0xa000, self.params[name][rdx & 0xffffffff])
            self.q(rcx + 8, OBJ + 0xa000)
            return_from_hook(u, rcx)
        elif pc == 0xe875a0:
            u.reg_write(UC_X86_REG_XMM0, 0)
            return_from_hook(u)
        else:
            super().hook(u, address, size, user)

    def step(self, seconds):
        self.qualify()
        self.update(seconds)

    def disable(self, effect):
        node = struct.unpack('<Q', self.u.mem_read(OBJ + 8, 8))[0]
        while node:
            id = struct.unpack('<i', self.u.mem_read(node + 8, 4))[0]
            if id == effect:
                flags = struct.unpack('<I', self.u.mem_read(node + 0x68, 4))[0]
                self.u.mem_write(node + 0x68, struct.pack('<I', flags | 0x80000000))
                return
            node = struct.unpack('<Q', self.u.mem_read(node + 0x38, 8))[0]
        raise AssertionError(effect)

    def outgoing(self, packet):
        rates = [struct.unpack('<f', self.u.mem_read(packet + offset, 4))[0] for offset in RATE_OFFSETS]
        return dict(rates=rates, randomApplied=bool(self.u.mem_read(packet + 0x111, 1)[0]), draws=self.reduced)

    def melee(self, kind):
        packet = OBJ + 0x8400
        self.u.mem_write(packet, bytes(0x300))
        self.invoke(0x6d17b0, [packet, OBJ + 0x6000, ATTACK_ID, 0, 0, 0, kind, 0])
        return self.outgoing(packet)

    def projectile(self, request, magic):
        spec, context, result = OBJ + 0xc000, OBJ + 0xc300, OBJ + 0xd000
        payload = bytearray.fromhex(request)
        if magic:
            struct.pack_into('<iii', payload, 8, -1, 8012, 0)
            struct.pack_into('<ii', payload, 0x14, 10801203, -1)
        self.u.mem_write(spec, bytes(payload))
        self.q(spec, OBJ + 0x6000)
        self.u.mem_write(result + 0x18, struct.pack('<h', 1))
        self.q(OBJ + 0xb400, OBJ + 0xb500)
        self.u.mem_write(OBJ + 0xb500, self.params['Bullet'][10801203])
        self.invoke(0x340390, [context, spec])
        assert self.u.mem_read(context + 8, 1)[0] == (3 if magic else 0)
        self.invoke(0x340530, [result, spec, OBJ + 0xb400, context, OBJ + 0x6000])
        return self.outgoing(result + 0x28)

    def incoming(self, physical=0):
        packet = OBJ + 0x800
        self.u.mem_write(packet, bytes(0x300))
        self.u.mem_write(packet + 0x25, bytes([physical]))
        self.invoke(0x503800, [OBJ, OBJ + 0x500, OBJ + 0x520, OBJ + 0x540, packet])
        return struct.unpack('<5f', self.u.mem_read(OBJ + 0x500, 20))


def check_attack(result, copies, raw):
    draw = raw % 100
    rate = 1 if not copies else (.5 if draw < 50 else 2)
    assert result['rates'] == [rate] * 5 and result['randomApplied'] == bool(copies)
    assert result['draws'] == ([[7006501, draw], [7006502, draw]] if copies else [])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('exe', 'extracted', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    inputs = Inputs(args.exe, args.extracted)
    assert sha(inputs.param) == '07ec636c5565d4551efeb53e6f08bc633b2aa4f2129f13c61b0638d69b1bc176'
    tables = {}
    for name, (size, digest) in PARAMS.items():
        raw = args.extracted.with_suffix(f'.{name}.param').read_bytes()
        assert sha(raw) == digest
        tables[name] = Inputs.table(raw, size)
    fields_path = Path(__file__).resolve().parents[1] / 'data/effect-mixed-magic-fields-evidence.json'
    fields = json.loads(fields_path.read_text())
    assert fields['exeSha256'] == sha(inputs.raw) and fields['regulationSha256'] == inputs.x['hashes']['regulation.bin']
    assert fields['paramSha256'] == sha(inputs.param)
    fire_holy = next(row for row in fields['checks']['launch'] if row['tae'] == 2531 and row['copies'] == 1 and row['active'])
    assert fire_holy['bulletLookups'] == [10801203]
    request = fire_holy['queued'][0]['request']
    attacks, projectiles, timing, disabled = [], [], [], []
    attach = inputs.x['tables']['AttachEffectParam'][str(EFFECT)]
    assert tuple(attach[f'passiveSpEffectId_{i}'] for i in (1, 2, 3)) == ROOTS
    assert attach['exclusivityId'] == -1
    assert all(inputs.spells[str(id)]['spCategory'] == 20 for id in (*ROOTS, PULSE))
    assert tuple(inputs.rows[id][0x3c6] for id in ROOTS[:2]) == (50, 100)

    for kind, copies, raw in itertools.product(range(13), (0, 1, 3), (0, 49, 50, 99, 150, 0xffffffff)):
        actor = AttackRoll(inputs, tables, copies, [raw] * 2)
        actor.step(1 / 60)
        result = actor.melee(kind)
        check_attack(result, copies, raw)
        attacks.append(dict(kind=kind, copies=copies, raw=raw, **result))
    print('PASS', len(attacks), 'attack packets', flush=True)
    for effect, raw in itertools.product(ROOTS[:2], (0, 49, 50, 99)):
        actor = AttackRoll(inputs, tables, 1, [raw])
        actor.step(1 / 60)
        actor.disable(effect)
        result = actor.melee(1)
        expected = 2 if effect == 7006501 else (.25 if raw < 50 else 1)
        assert result['rates'] == [expected] * 5
        assert result['draws'] == [[7006502 if effect == 7006501 else 7006501, raw]]
        disabled.append(dict(effect=effect, raw=raw, **result))

    for magic, copies, raw in itertools.product((False, True), (0, 1, 3), (49, 50)):
        actor = AttackRoll(inputs, tables, copies, [raw] * 2)
        actor.step(1 / 60)
        result = actor.projectile(request, magic)
        check_attack(result, copies, raw)
        projectiles.append(dict(magic=magic, copies=copies, raw=raw, **result))
    print('PASS', len(projectiles), 'projectile attack packets', flush=True)

    for fps, copies in itertools.product((30, 60, 120), (0, 1, 3)):
        actor = AttackRoll(inputs, tables, copies)
        transitions = []
        for frame in range(fps * 2):
            actor.step(1 / fps)
            nodes = actor.nodes()
            active = [node['id'] for node in nodes if not node['flags'] & 0x800c0003]
            assert all(active.count(root) == bool(copies) for root in ROOTS)
            rates = actor.incoming(frame % 4)
            expected = 1 if not copies else (.5 if PULSE in active else 2)
            assert rates == (expected,) * 5
            if not transitions or transitions[-1]['rate'] != expected:
                transitions.append(dict(frame=frame, rate=expected))
        if copies:
            low_frames = [row['frame'] for row in transitions if row['rate'] == .5]
            for start, end in zip(low_frames, low_frames[1:]):
                assert abs((end - start) / fps - .2) <= 1.01 / fps
            for low, high in zip(transitions[1::2], transitions[2::2]):
                assert high['rate'] == 2
                assert abs((high['frame'] - low['frame']) / fps - .09) <= 2.01 / fps
            if copies == 3:
                assert transitions == timing[-1]['transitions']
        timing.append(dict(fps=fps, copies=copies, transitions=transitions))
    print('PASS', len(timing), 'incoming timelines', flush=True)

    period = inputs.spells[str(ROOTS[-1])]['motionInterval']
    duration = inputs.spells[str(PULSE)]['effectEndurance']
    assert math.isclose(period, .2, abs_tol=1e-7) and math.isclose(duration, .09, abs_tol=1e-7)
    assert inputs.spells[str(ROOTS[-1])]['cycleOccurrenceSpEffectId'] == PULSE
    result = dict(
        schema=1, effect=EFFECT, roots=ROOTS, pulse=PULSE, period=.2, pulseDuration=.09,
        exeSha256=sha(inputs.raw), regulationSha256=inputs.x['hashes']['regulation.bin'],
        paramSha256=sha(inputs.param), paramHashes={name: digest for name, (_, digest) in PARAMS.items()},
        projectileEvidenceSha256=sha(fields_path.read_bytes()),
        checks=dict(attack=attacks, disabled=disabled, projectile=projectiles, timing=timing),
        native=dict(grant='3C7FD0 → 3C80A0 → 3DB410', effectUpdate='5057D0 → 50ACD0',
                    meleePacket='6D17B0 → 502830 → 504350', bulletPacket='340390 / 340530 → 502830 → 504350',
                    roll='504350 → F563C0', incoming='503800'),
        fixtures=['Local actor, attack and spell parameter lookups, supplied RNG words.',
                  'Projectile request supplied from the pinned field probe; explicit Magic reference is a control.',
                  'No input scheduling, spatial collision, final HP damage, DLC hook or multiplayer execution.'],
        gameplayVerified=False,
    )
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print('PASS', sum(map(len, result['checks'].values())), flush=True)


if __name__ == '__main__':
    main()
