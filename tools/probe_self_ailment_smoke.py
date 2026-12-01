"""Trace weapon-item smoke effects triggered by the owner's poison, rot, or frostbite."""
import argparse
import itertools
import json
import math
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_R9, UC_X86_REG_XMM0, UC_X86_REG_XMM2

from native_attack_runtime import ProjectileRequest
from native_effect_runtime import BASE, OBJ, Chain, Inputs, sha
from native_hit_runtime import SOURCE
from native_self_grant_runtime import return_from_hook
from probe_charged_weapon_shockwaves import WaveFlight
from probe_frayed_stance import WEAPON_SHA
from probe_random_attack_defense import PARAMS
from probe_shared_order import Emitter, Recipient

FPS = (30, 60, 120)
COPIES = (0, 1, 3)
# Root -> required state, standard onset payload, resistance channel,
# unmodified onset buildup, parent projectile.
FAMILIES = {
    8690000: (2, 834, 0, 30, 12037000),
    8690200: (5, 6600, 1, 50, 12067000),
    8690300: (260, 829, 4, 30, 12036000),
}
CLOUD, PARAM = OBJ + 0x8000, OBJ + 0x5000
WRAPPER = OBJ + 0x4000


class CloudClock(Chain):
    def __init__(self, inputs, row):
        super().__init__(inputs)
        self.frame = 0
        self.requests = []
        self.q(WRAPPER, PARAM)
        self.u.mem_write(PARAM, row)

    def hook(self, u, address, size, user):
        pc = address - BASE
        if pc == 0xf56260:
            u.reg_write(UC_X86_REG_XMM0, 0)  # All three intervals have equal min and max.
            return_from_hook(u)
        elif pc == 0x350fb0:
            self.requests.append((self.frame, u.reg_read(UC_X86_REG_R9) & 0xffffffff))
            return_from_hook(u, 1)
        elif pc == 0x26909a0:
            return_from_hook(u, u.reg_read(UC_X86_REG_RAX))
        else:
            super().hook(u, address, size, user)

    def tick(self, elapsed, remaining, fps):
        self.u.mem_write(CLOUD + 0x2d4, struct.pack('<f', remaining))
        self.u.mem_write(CLOUD + 0x2e4, struct.pack('<f', elapsed))
        self.invoke(0x34fdf0, [CLOUD, WRAPPER], {UC_X86_REG_XMM2: 1 / fps})


def state_active(actor, state):
    return bool(actor.invoke(0x508e20, [OBJ, state]) & 255)


def step(actor, frame, fps):
    actor.frame = frame
    actor.qualify()
    actor.update(1 / fps)
    actor.invoke(0x50aa20, [OBJ])


def check_triggers(inputs):
    onset, rearm, samples = [], [], {}
    for (root, (state, status, channel, buildup, _)), copies in itertools.product(FAMILIES.items(), COPIES):
        actor = Emitter(inputs)
        actor.kind = channel
        cap = buildup * 3
        for offset in (0x9010, 0x902c):
            actor.u.mem_write(OBJ + offset + channel * 4, struct.pack('<i', cap))
        for _ in range(copies):
            actor.grant(root)
        stages = []
        for hit in range(4):
            actor.apply(status)
            for frame in range(12 * hit + 1, 12 * hit + 13):
                step(actor, frame, 60)
            remaining, = struct.unpack('<i', actor.u.mem_read(OBJ + 0x9010 + channel * 4, 4))
            active = state_active(actor, state)
            requests = [r for r in actor.requests if r['behavior'] == root * 100]
            assert remaining == (cap if hit >= 2 else cap - (hit + 1) * buildup)
            assert active == (hit >= 2)
            assert len(requests) == int(bool(copies) and active)
            stages.append(dict(remaining=remaining, active=active, frames=[r['frame'] for r in requests]))
        if requests:
            samples[root] = requests[0]
        onset.append(dict(root=root, copies=copies, stages=stages))

    for (root, (state, status, _, _, _)), fps, copies in itertools.product(FAMILIES.items(), FPS, COPIES):
        actor = Emitter(inputs)
        for _ in range(copies):
            actor.grant(root)
        for frame in range(5 * fps):
            if frame in (fps, 3 * fps):
                slot = actor.insert(status)
            if frame in (2 * fps, 4 * fps):
                actor.invoke(0x505280, [OBJ, slot])
            step(actor, frame, fps)
        assert not state_active(actor, state)
        frames = [r['frame'] for r in actor.requests if r['behavior'] == root * 100]
        assert len(frames) == 2 * bool(copies)
        if frames:
            assert all(start <= shot <= start + .125 * fps for start, shot in zip((fps, 3 * fps), frames))
        rearm.append(dict(root=root, fps=fps, copies=copies, frames=frames))
    return onset, rearm, samples


def check_hits(inputs, params, root, channel, parent):
    checks = []
    for offset, relation in itertools.product((1, 3), ('enemy', 'ally', 'self')):
        bullet = parent + offset
        row = inputs.x['tables']['Bullet'][str(bullet)]
        attack, effect = row['atkId_Bullet'], row['spEffectId0']
        assert effect == root + (1 if offset == 1 else 2)
        raw = params['Bullet'][bullet]
        assert struct.unpack_from('<i', raw)[0] == attack and struct.unpack_from('<i', raw, 0x6c)[0] == effect
        source_type = {'enemy': 6, 'ally': 2, 'self': 1}[relation]
        actor = Recipient(inputs, params['AtkParam_Pc'], {}, set())
        actor.kind = channel
        allowed = actor.can_hit(attack, source_type, same=relation == 'self')
        assert allowed == (relation == 'enemy')
        if allowed:
            actor.u.mem_write(SOURCE + 0x74, bytes([source_type]))
            actor.hit(effect, attack=attack)
            assert [r['id'] for r in actor.sent] == [effect]
        remaining, = struct.unpack('<i', actor.u.mem_read(OBJ + 0x9010 + channel * 4, 4))
        amount = 500 - remaining
        expected = {8690000: (200, 10), 8690200: (300, 40), 8690300: (300, 40)}[root]
        assert amount == (expected[offset // 2] if allowed else 0)
        checks.append(dict(root=root, bullet=bullet, attack=attack, effect=effect, relation=relation, buildup=amount))
    return checks


def check_chain(inputs, params, root, parent, request):
    bullets = params['Bullet']
    queue = ProjectileRequest(inputs, params['BehaviorParam_PC'], params['EquipParamWeapon'], bullets, {root * 100})
    queue.send(request)
    assert queue.lookups == [parent] and len(queue.queued) == 1
    assert queue.queued[0]['behavior'] == root * 100 and queue.queued[0]['dummy'] == 900
    projectiles = []
    for bullet in range(parent, parent + 4):
        actor = WaveFlight(inputs, bullets, bullet, 0)
        frames = actor.emit(60)
        assert frames == [0]
        child = actor.invoke(0x362eb0, [OBJ + 0xd000, bullet]) & 0xffffffff
        expected = bullet + 1 if bullet < parent + 2 else 0xffffffff
        assert child == expected
        setup, = actor.attack_setup(bullet)
        row = bullets[bullet]
        projectiles.append(dict(root=root, bullet=bullet, hitChild=child if child != 0xffffffff else None,
                                life=round(struct.unpack_from('<f', row, 0x10)[0], 6), attack=setup['id'],
                                initialRadius=setup['radius'], endRadius=round(actor.radius(row, 1), 6)))
    cloud = bullets[parent + 2]
    pulse, low, high = struct.unpack_from('<iff', cloud, 0xac)
    assert pulse == parent + 3 and low == high
    duration = projectiles[2]['life']
    clocks = []
    for fps in FPS:
        actor = CloudClock(inputs, cloud)
        actor.invoke(0x3551a0, [CLOUD, WRAPPER, 1])
        timer, = struct.unpack('<f', actor.u.mem_read(CLOUD + 0x2e0, 4))
        assert timer == low
        for frame in range(round(duration * fps)):
            actor.frame = frame + 1
            actor.tick(frame / fps, duration - frame / fps, fps)
        before = len(actor.requests)
        for frame in range(fps):
            actor.tick(duration + frame / fps, 0, fps)
        assert len(actor.requests) == before and before in (9, 10)
        frames = []
        for index, (frame, id) in enumerate(actor.requests, 1):
            assert id == pulse and abs(frame - index * low * fps) <= 1.001
            frames.append(frame)
        clocks.append(dict(root=root, fps=fps, duration=duration, interval=round(timer, 6), frames=frames))
    return dict(root=root, behavior=root * 100, bullet=parent, dummy=900), projectiles, clocks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('exe', 'extracted', 'assets', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    inputs = Inputs(args.exe, args.extracted)
    sources = {name: (args.extracted, *PARAMS[name]) for name in ('AttachEffectParam', 'AtkParam_Pc', 'BehaviorParam_PC', 'Bullet')}
    sources['EquipParamWeapon'] = (args.assets, 0x2a8, WEAPON_SHA)
    params, hashes = {}, {}
    for name, (path, stride, digest) in sources.items():
        raw = path.with_suffix(f'.{name}.param').read_bytes()
        assert sha(raw) == digest
        params[name] = inputs.table(raw, stride)
        hashes[name] = digest

    onset, rearm, samples = check_triggers(inputs)
    print('PASS onset and rearm', flush=True)
    checks = dict(onset=onset, rearm=rearm, queues=[], projectiles=[], clocks=[], hits=[])
    effects = {}
    for root, (state, _, channel, _, parent) in FAMILIES.items():
        assert struct.unpack_from('<3i', params['AttachEffectParam'][root], 0xc) == (root, -1, -1)
        parent_effect, emitter = (inputs.spells[str(id)] for id in (root, root + 3))
        assert (parent_effect['cycleOccurrenceSpEffectId'], parent_effect['invocationConditionsStateChange1']) == (root + 3, state)
        assert (emitter['stateInfo'], emitter['behaviorId'], emitter['invocationConditionsStateChange1']) == (275, root * 100, state)
        queue, projectiles, clocks = check_chain(inputs, params, root, parent, samples[root])
        hits = check_hits(inputs, params, root, channel, parent)
        checks['queues'].append(queue)
        checks['projectiles'].extend(projectiles)
        checks['clocks'].extend(clocks)
        checks['hits'].extend(hits)
        effects[root] = dict(root=root, state=state, emitter=root + 3, parent=parent,
                            duration=clocks[0]['duration'], interval=clocks[0]['interval'],
                            impactBuildup=hits[0]['buildup'], pulseBuildup=hits[3]['buildup'])
    result = dict(schema=1, gameplayVerified=False, regulationSha256=inputs.x['hashes']['regulation.bin'],
                  exeSha256=sha(inputs.raw), paramSha256=sha(inputs.param), paramHashes=hashes,
                  effects=effects, checks=checks)
    args.output.write_text(json.dumps(result, indent=2) + '\n')
    print('PASS self-ailment smoke', {key: len(rows) for key, rows in checks.items()}, flush=True)


if __name__ == '__main__':
    main()
