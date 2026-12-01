"""Match the Axe of Godfrey's equipped slot to native charged-attack events."""
import argparse
import itertools
import json
import math
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_XMM1

from native_animation_runtime import NativeTae
from native_effect_runtime import OBJ, STOP, Chain, Inputs, sha
from native_self_grant_runtime import AnimationSelfGrantActor, return_from_hook
from probe_friede_frost import ATTACK_RATES, step

ATTACH, ROOT, SEED, LEAF, STATE = 9230500, 8982200, 8982201, 8982202, 2095
WEAPONS = (23050000, 72305000)
BANKS = {
    2026: ('cce889055658a2303243e5db1a03a97c7123661231460f96728f4c7af0606947', 16),
    2031: ('d6ce25e3942657025e535c11d26588f217ff41be74156fc1fd9f97a02918a096', 20),
    2274: ('21edb324e4afc045c845126f53f57a374736b54a405457a6d2aac9cd0538c0bb', 4),
    2831: ('727d8d32c313621847732fba83335706a8be4dc06e089928410d6a4bdaafd4cb', 4),
}
SELECTORS = (0, 1, 2, 3, 4, 5)
EQUIPMENT, CONTEXT = OBJ + 0x2f000, OBJ + 0xd100


class EquippedActor(AnimationSelfGrantActor):
    def __init__(self, inputs, selected):
        super().__init__(inputs)
        self.selected = selected
        self.q(OBJ + 0x6440, STOP + 0x910)
        self.q(OBJ + 0x6460, STOP + 0x911)
        self.q(OBJ + 0x6468, STOP + 0x911)
        self.q(OBJ + 0xf000, OBJ + 0xe000)
        self.u.mem_write(EQUIPMENT + 4, struct.pack('<6i', 0, 1, 2, 0, 1, 2))

    def hook(self, u, address, size, user):
        if address == STOP + 0x910:
            return_from_hook(u, EQUIPMENT)
        elif address == STOP + 0x911:
            return_from_hook(u, self.selected)
        else:
            super().hook(u, address, size, user)

    def qualify(self):
        self.invoke(0x5057d0, [OBJ, 0, OBJ + 0x6000], {UC_X86_REG_XMM1: 1})

    def bind(self, effect, slot):
        self.invoke(0x50d060, [OBJ, effect, OBJ + 0xa00, -1, 0, 0x3f800000, 0, 0, slot])
        self.qualify()
        self.update(0)

    def ready(self, state=STATE):
        return bool(self.invoke(0x508e20, [OBJ, state]) & 255)

    def charged_events(self, animation, effect_id=SEED):
        for clip, pointer in animation.animation_entries:
            self.u.mem_write(CONTEXT, bytes(0x40))
            while self.invoke(0x27d0400, [pointer, CONTEXT]):
                kind, = struct.unpack('<I', self.u.mem_read(CONTEXT, 4))
                if kind != 66:
                    continue
                payload, = struct.unpack('<Q', self.u.mem_read(CONTEXT + 8, 8))
                if struct.unpack('<i', self.u.mem_read(payload, 4))[0] != effect_id:
                    continue
                timing, = struct.unpack('<Q', self.u.mem_read(CONTEXT + 0x20, 8))
                start, end = struct.unpack('<f4xf', self.u.mem_read(timing, 12))
                yield (clip, start, end, bytes(self.u.mem_read(CONTEXT, 0x40)))

    def trigger(self, event, start):
        self.u.mem_write(CONTEXT, event)
        self.dispatch_animation(CONTEXT, start)

    def boost(self):
        return [node for node in self.nodes() if node['id'] == LEAF and not node['flags'] & 0x800c0003]

    def rates(self):
        result = []
        for kind in range(13):
            self.u.mem_write(OBJ + 0x800, bytes(0x400))
            result.append([round(value, 6) for value in Chain.attack(self, kind)])
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('exe', 'extracted', 'assets', 'animations', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    inputs = Inputs(args.exe, args.extracted)
    assets = json.loads(args.assets.read_text())
    assert assets['hashes']['regulation.bin'] == inputs.x['hashes']['regulation.bin']
    raw_weapon = args.assets.with_suffix('.EquipParamWeapon.param').read_bytes()
    raw_attach = args.extracted.with_suffix('.AttachEffectParam.param').read_bytes()
    hashes = dict(EquipParamWeapon=sha(raw_weapon), AttachEffectParam=sha(raw_attach))
    assert hashes == dict(EquipParamWeapon='28adf74850c88ca0b4bb01f355c4f1f8e1b662a56d77894ae74d591b72c1a0ea',
                          AttachEffectParam='ae8128ed510a532d0fa7cb56fa9c86e4a44c9d815dd4ee01c05821d5f50a9827')
    weapon_rows = inputs.table(raw_weapon, 0x2a8)
    assert all(struct.unpack_from('<i', weapon_rows[weapon], 0x29c)[0] == ATTACH for weapon in WEAPONS)
    attach = inputs.table(raw_attach, 0x44)[ATTACH]
    assert struct.unpack_from('<3i', attach, 0xc) == (ROOT, -1, -1)
    root, seed, leaf = (inputs.spells[str(id)] for id in (ROOT, SEED, LEAF))
    assert (root['stateInfo'], root['triggerAttachedWeapon']) == (STATE, 1)
    assert (seed['invocationConditionsStateChange1'], seed['cycleOccurrenceSpEffectId']) == (STATE, LEAF)
    assert (leaf['spCategory'], leaf['effectEndurance']) == (20, 15)
    assert all(math.isclose(leaf[key], 1.2, abs_tol=1e-7) for key in ATTACK_RATES)
    checks = dict(slots=[], windows=[], duration=[])
    for selected, bound in itertools.product(SELECTORS, (*SELECTORS, -1)):
        actor = EquippedActor(inputs, selected)
        actor.bind(ROOT, bound)
        assert actor.ready() == (selected == bound)
        checks['slots'].append(dict(selected=selected, bound=bound, enabled=actor.ready()))
    for bank, (digest, count) in BANKS.items():
        raw = Path(f'{args.animations}.{bank}.tae').read_bytes()
        for copies, bound in ((0, 2), (1, 3), (1, 2), (3, 2)):
            actor = EquippedActor(inputs, 2)
            animation = NativeTae(actor, raw, digest)
            assert animation.id == bank
            events = list(actor.charged_events(animation))
            assert len(events) == count
            for _ in range(copies):
                actor.bind(ROOT, bound)
            assert actor.ready() == bool(copies and bound == 2)
            for clip, start, end, event in events:
                # Large deltas can defer expiration by a native update.
                for _ in range(18):
                    step(actor, 1)
                assert not actor.boost(), (bank, clip, actor.nodes())
                actor.trigger(event, start)
                for _ in range(5):
                    step(actor, 60)
                boost = actor.boost()
                rates = actor.rates()
                assert len(boost) == int(actor.ready())
                assert all(channels == [1.2 if boost and kind != 5 else 1.0] * 5 for kind, channels in enumerate(rates))
                checks['windows'].append(dict(bank=bank, clip=clip, start=round(start, 6), end=round(end, 6), copies=copies,
                                              bound=bound, attackRates=rates[1], life=boost[0]['lifetime'] if boost else None))
    print('PASS hand slot and charged event checks', len(checks['slots']), len(checks['windows']), flush=True)
    raw = Path(f'{args.animations}.2031.tae').read_bytes()
    for fps, mode, starts in itertools.product((30, 60, 120), ('stay', 'swap', 'disabled'), ((0,), (0, 5))):
        actor = EquippedActor(inputs, 3 if mode == 'disabled' else 2)
        actor.bind(ROOT, 2)
        animation = NativeTae(actor, raw, BANKS[2031][0])
        clip, start, _, event = next(row for row in actor.charged_events(animation) if row[0] == 30500)
        previous = False
        transitions = []
        frames = {t * fps for t in starts}
        for frame in range((starts[-1] + 16) * fps):
            if mode == 'swap' and frame == 2 * fps:
                actor.selected = 3
            if frame in frames:
                actor.trigger(event, start)
            step(actor, fps)
            boost = actor.boost()
            assert len(boost) <= 1
            if bool(boost) != previous:
                previous = bool(boost)
                transitions.append([frame, previous])
        if mode == 'disabled':
            assert not transitions
        else:
            expected = (starts[-1] if mode == 'stay' else 0) + 15
            assert len(transitions) == 2 and not previous and abs(transitions[-1][0] - expected * fps) <= 4
        checks['duration'].append(dict(fps=fps, mode=mode, starts=starts, transitions=transitions))
    output = dict(schema=1, exeSha256=sha(inputs.raw), regulationSha256=inputs.x['hashes']['regulation.bin'], paramSha256=sha(inputs.param),
                  paramHashes=hashes, effect=ATTACH, weapons=WEAPONS, root=ROOT, seed=SEED, leaf=LEAF, rate=1.2, duration=15,
                  taeHashes={bank: digest for bank, (digest, _) in BANKS.items()}, checks=checks, gameplayVerified=False,
                  native=dict(slot='50D060 → 5057D0 → 50F740 → 381220 → 4CD760',
                              event='27D0F10 → 27D0400 → 410CA0', lifecycle='50ACD0', attack='502830'),
                  limitations=['The equipped slot index and event dispatch times are explicit. The original slot matching and qualification routines run.',
                               'Slot changes leave the active boost until its timer expires. Full equipment removal, collision timing and multiplayer remain untested.'])
    args.output.write_text(json.dumps(output, indent=2) + '\n')
    print('PASS Godfrey charged events', {key: len(rows) for key, rows in checks.items()}, flush=True)


if __name__ == '__main__':
    main()
