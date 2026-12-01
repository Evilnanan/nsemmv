"""Verify cast damage reduction through raw TAE dispatch, upkeep and expiry."""
import argparse
import itertools
import json
import math
import struct
from pathlib import Path

from native_animation_runtime import NativeTae
from native_effect_runtime import OBJ, Inputs, sha
from native_self_grant_runtime import AnimationSelfGrantActor


parser = argparse.ArgumentParser(description=__doc__)
for name in ('exe', 'extracted', 'animations', 'output'):
    parser.add_argument(name, type=Path)
args = parser.parse_args()
inputs = Inputs(args.exe, args.extracted)
attach_raw = args.extracted.with_suffix('.AttachEffectParam.param').read_bytes()
assert sha(attach_raw) == 'ae8128ed510a532d0fa7cb56fa9c86e4a44c9d815dd4ee01c05821d5f50a9827'
assert sha(inputs.param) == '07ec636c5565d4551efeb53e6f08bc633b2aa4f2129f13c61b0638d69b1bc176'
raw_attach = Inputs.table(attach_raw, 0x44)
families = {}
for root, state, multiplier in ((8330900, 2208, .82), (8330910, 2241, .76), (8330920, 2242, .70)):
    attach = inputs.x['tables']['AttachEffectParam'][str(root)]
    assert attach['passiveSpEffectId_1'] == root == struct.unpack_from('<i', raw_attach[root], 0xc)[0]
    assert all(attach[k] == -1 for k in ('passiveSpEffectId_2', 'passiveSpEffectId_3',
                                       'permanentSpEffectId', 'exclusivityId'))
    seed, leaf = root + 1, root + 2
    first, upkeep, reduction = (inputs.spells[str(id)] for id in (root, seed, leaf))
    assert (first['spCategory'], first['stateInfo'], first['effectEndurance']) == (10, state, -1)
    assert (upkeep['spCategory'], upkeep['stateInfo'], upkeep['effectEndurance']) == (20, 0, 0)
    assert upkeep['invocationConditionsStateChange1'] == state and upkeep['cycleOccurrenceSpEffectId'] == leaf
    assert upkeep['isWaitModeDelete'] == 1 and math.isclose(upkeep['motionInterval'], .1, abs_tol=1e-7)
    assert (reduction['spCategory'], reduction['effectEndurance']) == (20, .5)
    assert reduction['invocationConditionsStateChange1'] == 0
    for kind in ('neutral', 'slash', 'thrust', 'blow', 'magic', 'fire', 'thunder', 'dark'):
        assert math.isclose(reduction[kind + 'DamageCutRate'], multiplier, abs_tol=1e-7)
    families[root] = dict(root=root, state=state, seed=seed, leaf=leaf, multiplier=multiplier, linger=.5)

tae_hashes = {
    2400: '9d2f26d7f2e749630d76393ed85e18383959c876a339b06d7fc453365cede7c6',
    2401: '9f731c5c632d063ee9063f0c0436c2aa3eb433b95108baf0d6b929e081efa64e',
}
raw_tae = {bank: Path(f'{args.animations}.{bank}.tae').read_bytes() for bank in tae_hashes}
ANIMATION, CONTEXT = 45000, OBJ + 0xd100


class CastDefense(AnimationSelfGrantActor):
    def __init__(self, bank, copies):
        super().__init__(inputs)
        for root, count in zip(families, copies):
            for _ in range(count):
                self.grant(root)
        self.tick(0)
        tae = NativeTae(self, raw_tae[bank], tae_hashes[bank])
        assert tae.id == bank
        self.events = []
        for family in families.values():
            ctx = tae.select(ANIMATION, 66, effect_id=family['seed'])
            times, = struct.unpack('<Q', self.u.mem_read(ctx + 0x20, 8))
            payload, = struct.unpack('<Q', self.u.mem_read(ctx + 8, 8))
            start, end = struct.unpack('<f4xf', self.u.mem_read(times, 12))
            assert start == 0 and math.isclose(end, (64 if bank == 2400 else 29) / 30, abs_tol=2e-7)
            event_payload = bytes(self.u.mem_read(payload, 16))
            assert struct.unpack_from('<i', event_payload)[0] == family['seed']
            self.events.append((start, end, bytes(self.u.mem_read(ctx, 0x40)), event_payload.hex()))

    def tick(self, dt):
        self.qualify()
        self.update(dt)

    def dispatch(self, time):
        for start, end, context, _ in self.events:
            if start <= time < end:
                self.u.mem_write(CONTEXT, context)
                self.dispatch_animation(CONTEXT, time)

    def defense(self, physical=0):
        context = OBJ + 0x800
        self.u.mem_write(context, bytes(0x200))
        self.u.mem_write(context + 0x25, bytes([physical]))
        self.invoke(0x503800, [OBJ, OBJ + 0x500, OBJ + 0x520, OBJ + 0x540, context])
        return list(struct.unpack('<5f', self.u.mem_read(OBJ + 0x500, 20)))


def run_window(bank, copies, fps, mode):
    actor = CastDefense(bank, copies)
    end = max(event[1] for event in actor.events)
    window_frames = round(end * fps)
    changes = []
    for frame in range(window_frames + fps):
        if mode == 'removal' and frame == fps // 2:
            for root, count in zip(families, copies):
                for _ in range(count):
                    actor.invoke(0x504e80, [OBJ, root])
            assert not any(node['id'] in families for node in actor.nodes())
        if frame < window_frames and (mode != 'single' or frame == 0):
            actor.dispatch(frame / fps)
        actor.tick(1 / fps)
        rates = actor.defense()
        if not changes or changes[-1]['rates'] != rates:
            changes.append(dict(frame=frame, rates=rates))
            assert all(actor.defense(physical) == rates for physical in (1, 2, 3))
    if any(copies):
        expected = math.prod(family['multiplier'] for family, count in zip(families.values(), copies) if count)
        assert len(changes) == 3 and changes[0]['rates'] == changes[-1]['rates'] == [1.] * 5
        assert all(math.isclose(v, expected, abs_tol=1e-7) for v in changes[1]['rates'])
        assert 0 < changes[1]['frame'] <= 2
        stop = 1 if mode == 'single' else window_frames
        tolerance = 3 / fps if mode == 'single' else .1
        assert abs((changes[-1]['frame'] - stop) / fps - .5) < tolerance, (bank, copies, fps, mode, changes)
    else:
        assert changes == [dict(frame=0, rates=[1.] * 5)]
    return actor, dict(bank=bank, copies=copies, fps=fps, mode=mode, changes=changes)


windows, reentry, stubs = [], [], set()
copy_cases = ((0, 0, 0), (1, 0, 0), (3, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 1), (3, 3, 3))
for bank, copies, fps, mode in itertools.product(tae_hashes, copy_cases, (30, 60, 120), ('single', 'window', 'removal')):
    actor, result = run_window(bank, copies, fps, mode)
    windows.append(result)
    stubs.update(actor.stubs)
    if mode == 'removal' and any(copies):
        # A fresh window after the prior effect expired requires the equipped root again.
        for frame in range(fps // 4):
            actor.dispatch(frame / fps)
            actor.tick(1 / fps)
            assert actor.defense() == [1.] * 5
        reentry.append(dict(bank=bank, copies=copies, fps=fps, rates=actor.defense()))
print('PASS', len(windows), 'cast windows and', len(reentry), 'fresh windows after root removal', flush=True)

events = {}
for bank in tae_hashes:
    actor = CastDefense(bank, (0, 0, 0))
    events[bank] = [dict(start=start, end=end, payload=payload) for start, end, _, payload in actor.events]
evidence = dict(schema=1, exeSha256=sha(inputs.raw), regulationSha256=inputs.x['hashes']['regulation.bin'],
                paramSha256=sha(inputs.param), attachParamSha256=sha(attach_raw),
                taeHashes=tae_hashes, events=events, families=families,
                checks=dict(windows=windows, reentry=reentry), gameplayVerified=False,
                native=dict(event='410CA0 → 40FF20', update='5057D0 → 50ACD0', incoming='503800'),
                stubs=sorted(stubs | {'Local actor identity, notification sinks and allocator are inherited fixture inputs.',
                                      'The selected raw events are dispatched at given times, and stop when the window closes.',
                                      'Direct root removal stresses a held event; equipment reload, collision and final HP writes are outside this probe.'}))
args.output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + '\n')
