"""Trace the extra lightning emitted by Recluse's Thunder Step.

Actual TAE dispatch, effect maintenance, shot requests and attack setup run
in isolation. Animation scheduling and projectile placement are fixtures.
"""
import argparse
import itertools
import json
import math
import struct
from pathlib import Path

from unicorn import UcError
from unicorn.x86_const import (
    UC_X86_REG_RAX, UC_X86_REG_RBX, UC_X86_REG_RCX, UC_X86_REG_RDX,
    UC_X86_REG_RIP, UC_X86_REG_RSP, UC_X86_REG_R8, UC_X86_REG_R9,
    UC_X86_REG_R14, UC_X86_REG_XMM0, UC_X86_REG_XMM1, UC_X86_REG_XMM2,
)

from effect_behavior_graph import BehaviorGraph
from native_ailment_runtime import Ailment
from native_animation_runtime import NativeTae
from native_attack_runtime import Type1Attack
from native_effect_runtime import BASE, OBJ, STACK, STOP, Chain, Inputs, sha

ROOT = 9200006
MARKER = 7034202
EMISSION = 7034203
BEHAVIOR = 841010001
PROJECTILE = 12692020
ROLLS = tuple(range(40080, 40084))


def return_from_hook(u, value=0):
    stack = u.reg_read(UC_X86_REG_RSP)
    u.reg_write(UC_X86_REG_RAX, value & 0xffffffffffffffff)
    u.reg_write(UC_X86_REG_RIP, struct.unpack('<Q', u.mem_read(stack, 8))[0])
    u.reg_write(UC_X86_REG_RSP, stack + 8)


class RollActor(Ailment):
    def __init__(self, inputs, copies):
        super().__init__(inputs, 0, 500)
        self.requests = []
        self.frame = 0
        for channel in range(7):
            for offset in (0x9010, 0x902c):
                self.u.mem_write(OBJ + offset + channel * 4, struct.pack('<i', 500))
        self.q(OBJ + 0x6210, STOP + 0x300)
        self.q(OBJ + 0x6790, STOP + 0x301)
        for offset in (0x118, 0x120, 0x130, 0x150):
            self.q(OBJ + 0x6200 + offset, STOP + 0x302)
        self.q(OBJ + 0xf020, OBJ + 0x9000)
        for offset, pointer in ((0x3c84d4 + 7 + 0x384b2c5, OBJ + 0x18300),
                                (0x3c21ec8, OBJ + 0x18000), (0x3c0f0a8, OBJ + 0x40000)):
            try:
                self.u.mem_read(BASE + offset, 8)
            except UcError:
                self.mapped(self.u, 0, BASE + offset, 8, 0, None)
            self.q(BASE + offset, pointer)
        self.u.mem_write(OBJ + 0x18010, struct.pack('<i', 7))
        self.u.mem_map(OBJ + 0x40000, 0x20000)
        self.q(OBJ + 0x574e8, OBJ + 0x6000)
        for _ in range(copies):
            self.invoke(0x3c7fd0, [OBJ + 0x6000, ROOT, 1])

    def hook(self, u, address, size, user):
        pc = address - BASE
        if address == STOP + 0x300:
            return_from_hook(u, 1)
        elif address == STOP + 0x301:
            return_from_hook(u, OBJ + 0x18100)
        elif address == STOP + 0x302 or pc in (0x3d3390, 0x732800, 0x51b920, 0x6af640, 0x4d1b20):
            return_from_hook(u)
        elif pc in (0x2167950, 0x21674e0, 0x2167a40):
            self.q(OBJ + 0x18200, 100)
            return_from_hook(u, {0x2167950: OBJ + 0x18200, 0x21674e0: 0, 0x2167a40: 1}[pc])
        elif pc == 0xea0ca0:
            return_from_hook(u, -1)
        elif pc == 0x3ced90:
            return_from_hook(u, OBJ + 0xd800)
        elif pc == 0x3975d0:
            assert u.reg_read(UC_X86_REG_RCX) == OBJ + 0x6100
            stack = u.reg_read(UC_X86_REG_RSP)
            args = [struct.unpack('<I', u.mem_read(stack + offset, 4))[0] for offset in (0x28, 0x30)]
            args.extend(u.mem_read(stack + offset, 1)[0] for offset in (0x38, 0x40, 0x48))
            self.requests.append(dict(frame=self.frame, behavior=u.reg_read(UC_X86_REG_RDX),
                                      slot=u.reg_read(UC_X86_REG_R8), args=args,
                                      payload=bytes(u.mem_read(u.reg_read(UC_X86_REG_R9), 18)).hex()))
            return_from_hook(u, 1)
        elif pc != 0x3c7fd0:
            super().hook(u, address, size, user)

    def tick(self, fps):
        self.qualify()
        self.update(1 / fps)
        self.invoke(0x50aa20, [OBJ])
        self.frame += 1

    def roll(self, payload):
        context = OBJ + 0xd100
        self.q(OBJ + 0xd018, OBJ + 0x6000)
        self.q(context + 8, OBJ + 0xd200)
        self.u.mem_write(context, struct.pack('<I', 67))
        self.u.mem_write(context + 0x18, b'\1')
        self.u.mem_write(OBJ + 0xd200, bytes.fromhex(payload))
        self.invoke(0x410ca0, [OBJ + 0xd000, context])


class ShotRequest(Type1Attack):
    def __init__(self, inputs, behaviors, weapons, bullets):
        super().__init__(inputs, behaviors, weapons, {BEHAVIOR})
        self.bullets = bullets
        self.lookups = []
        self.queued = []
        self.q(OBJ + 0x6100, OBJ + 0x6000)
        self.u.mem_write(OBJ + 0x61f6, b"\x40")
        for offset, callback in ((0x66b8, 0x201), (0x6320, 0x200), (0x6418, 0x210),
                                 (0x6548, 0x211), (0x6550, 0x211)):
            self.q(OBJ + offset, STOP + callback)
        self.q(OBJ + 0x90e8, OBJ + 0xa000)

    def hook(self, u, address, size, user):
        pc = address - BASE
        rcx, rdx = u.reg_read(UC_X86_REG_RCX), u.reg_read(UC_X86_REG_RDX)
        if pc in (0x27d0640, 0x484500, 0x3d74f0, 0x33e650, 0x384a30, 0x383ba0):
            return_from_hook(u)
        elif pc == 0xe87800:
            self.lookups.append(rdx)
            u.mem_write(OBJ + 0xb000, self.bullets[rdx])
            u.mem_write(rcx, struct.pack('<QI', OBJ + 0xb000, rdx))
            return_from_hook(u, rcx)
        elif pc == 0xe875a0 or address == STOP + 0x211:
            u.reg_write(UC_X86_REG_XMM0, 0)
            return_from_hook(u)
        elif pc == 0x3d15b0:
            u.mem_write(rdx, struct.pack('<16f', *(int(i % 5 == 0) for i in range(16))))
            return_from_hook(u, rdx)
        elif pc == 0x4b1b90:
            return_from_hook(u, OBJ + 0xb800)
        elif address == STOP + 0x210:
            u.mem_write(rdx, struct.pack('<4f', 1, 1, 1, 1))
            return_from_hook(u, rdx)
        elif pc == 0x4b77c0:
            kind, behavior, magic, bullet, goods, dummy = struct.unpack('<3i4x3i', u.mem_read(rdx + 4, 28))
            self.queued.append(dict(kind=kind, behavior=behavior, magic=magic, bullet=bullet, goods=goods, dummy=dummy))
            return_from_hook(u, 1)
        else:
            super().hook(u, address, size, user)

    def send(self, request):
        self.u.mem_write(OBJ + 0xc000, bytes.fromhex(request['payload']))
        result = self.invoke(0x3975d0, [OBJ + 0x6100, request['behavior'], request['slot'],
                                        OBJ + 0xc000, *request['args'], OBJ + 0xc030])
        assert result & 255


class ProjectileAttack(Chain):
    def __init__(self, inputs):
        super().__init__(inputs)
        self.requests = []

    def hook(self, u, address, size, user):
        pc = address - BASE
        if pc == 0x34a890:
            bits = u.reg_read(UC_X86_REG_XMM2) & 0xffffffff
            radius = struct.unpack('<f', bits.to_bytes(4, 'little'))[0]
            self.requests.append(dict(attack=u.reg_read(UC_X86_REG_RDX) & 0xffffffff, radius=radius))
            return_from_hook(u)
        elif pc in (0x34ad90, 0x34b130, 0x34dc70):
            return_from_hook(u)
        else:
            super().hook(u, address, size, user)


class ContactHistory(Chain):
    def __init__(self, inputs, lifetime):
        super().__init__(inputs)
        manager, self.history = OBJ + 0xc000, OBJ + 0xc200
        self.projectile, self.target = OBJ + 0x9000, OBJ + 0xa000
        self.accepted = None
        address = BASE + 0x3c0f428
        self.mapped(self.u, 0, address, 8, 0, None)
        self.q(address, manager)
        self.q(manager + 8, self.history)
        self.u.mem_write(self.history + 0x18, struct.pack('<I', 1))
        for index in range(8):
            entry = OBJ + 0xd000 + index * 0x20
            self.invoke(0x52eb10, [entry, 1])
            self.q(entry + 0x10, entry + 0x20 if index < 7 else 0)
        self.q(manager + 0x20, OBJ + 0xd000)
        assert self.invoke(0x52efd0, [manager, 0], {UC_X86_REG_XMM2: lifetime}) == self.history
        self.q(self.projectile + 0x298, self.history)
        self.u.mem_write(self.history + 0x18, struct.pack('<I', 2))

    def hook(self, u, address, size, user):
        if address - BASE in (0x3615be, 0x361851):
            self.accepted = address - BASE == 0x3615be
            u.emu_stop()
        else:
            super().hook(u, address, size, user)

    def contact(self, target_id):
        self.q(self.target + 8, target_id)
        self.accepted = None
        self.u.reg_write(UC_X86_REG_R14, self.projectile)
        self.u.reg_write(UC_X86_REG_RBX, self.target)
        self.q(STACK + 0x8008, STOP)
        self.u.reg_write(UC_X86_REG_RSP, STACK + 0x8008)
        self.u.emu_start(BASE + 0x36158d, STOP, count=200000)
        assert self.accepted is not None
        return self.accepted

    def advance(self, fps):
        self.invoke(0x52e7f0, [self.history], {UC_X86_REG_XMM1: 1 / fps})


def read_roll_events(inputs, path):
    metadata = json.loads(path.read_text())
    bundle = next(bundle for bundle in metadata['bundles'] if any(track['ID'] == 2527 for track in bundle['taes']))
    assert bundle['sha256'] == '806e6b218d747277ab45e14f45ca80b9ecf8c13ada22f89db2d3ef23caa62b2a'
    track = next(track for track in bundle['taes'] if track['ID'] == 2527)
    raw = Path(str(path) + '.2527.tae').read_bytes()
    runtime = Chain(inputs)
    tae = NativeTae(runtime, raw, track['sha256'])
    events = []
    for animation in ROLLS:
        context = OBJ + 0xd100
        runtime.u.mem_write(context, bytes(0x40))
        while runtime.invoke(0x27d0400, [tae.animations[animation], context]):
            if struct.unpack('<I', runtime.u.mem_read(context, 4))[0] != 67:
                continue
            data = struct.unpack('<Q', runtime.u.mem_read(context + 8, 8))[0]
            payload = bytes(runtime.u.mem_read(data, 16))
            if struct.unpack_from('<i', payload)[0] != MARKER:
                continue
            timing = struct.unpack('<Q', runtime.u.mem_read(context + 0x20, 8))[0]
            start, end = struct.unpack('<f4xf', runtime.u.mem_read(timing, 12))
            events.append(dict(animation=animation, payload=payload.hex(), start=start, end=end))
    assert [event['animation'] for event in events] == list(ROLLS)
    return events, sha(raw)


def read_graph(path, script_path):
    script = script_path.read_bytes()
    assert sha(script) == '96339bb15f57559cd42a940d616fcc2a18a10f50845cfc22b46b356ab66c3b29'
    text = script.decode()
    assert 'if env(GetHeroID) == HERO_MAGIC and env(GetSpEffectID, 1800200) == TRUE then\r\n' in text
    assert 'SetVariable("RollingVariationIndex", ROLLING_CREATEMAGIC_THUNDER)' in text
    assert 'ROLLING_CREATEMAGIC_THUNDER = 8' in text
    graph = BehaviorGraph(path)
    selector = graph.named('Rolling_Variation_Selector', 'hkbManualSelectorGenerator')
    binding = graph.selector_binding(selector)
    assert binding['name'] == 'RollingVariationIndex'
    thunder = graph.children(selector)[8]
    assert graph.name(thunder) == 'Magic_ThunderStep_Selector'
    clips = [graph.string(graph.reference(graph.children(branch)[0], 'animationName'))
             for branch in graph.children(thunder)]
    assert clips == [f'a527_{animation:06}' for animation in ROLLS], clips
    return dict(binding=binding, index=8, clips=clips, hashes=dict(hks=sha(script), graph=graph.metadata['hkxSha256']))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('exe', 'extracted', 'animations', 'behavior', 'assets', 'script', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    inputs = Inputs(args.exe, args.extracted)
    tables = inputs.x['tables']
    param_hashes = {
        'AtkParam_Pc': '1ec1893420053cbfb06e3efb269ade4ba9d6a617d1d3dbb370e837847be05676',
        'BehaviorParam_PC': 'f8fa3fd27cb98d45a3e24c69d71d8751df9202e6e379dc34fd77d4ef2e1240bb',
        'Bullet': 'ddce4888040a061cf982a237e8f6e3ddce5f2162a238865a072f75d27b5e9d44',
        'Magic': '17742eeafe4fade863f3a7ee5f7ff483bd4897f765802fe4a1954dfa8107b63e',
    }
    raws = {name: args.extracted.with_suffix(f'.{name}.param').read_bytes() for name in param_hashes}
    assert {name: sha(raw) for name, raw in raws.items()} == param_hashes
    assert sha(inputs.param) == '07ec636c5565d4551efeb53e6f08bc633b2aa4f2129f13c61b0638d69b1bc176'
    weapon_raw = args.assets.with_suffix('.EquipParamWeapon.param').read_bytes()
    assert sha(weapon_raw) == '28adf74850c88ca0b4bb01f355c4f1f8e1b662a56d77894ae74d591b72c1a0ea'
    behaviors = Inputs.table(raws['BehaviorParam_PC'], 0x20)
    bullets = Inputs.table(raws['Bullet'], 0x15c)
    weapons = Inputs.table(weapon_raw, 0x2a8)
    assert (behaviors[BEHAVIOR][9], struct.unpack_from('<i', behaviors[BEHAVIOR], 12)[0]) == (1, PROJECTILE)
    magic = tables['Magic']['8002']
    assert (magic['refType'], magic['refCategory2'], magic['refId2']) == (127, 2, 1800200)
    assert struct.unpack_from('<i', Inputs.table(raws['Magic'], 0xac)[8002], 0x6c)[0] == 1800200
    marker, emission = (inputs.spells[str(id)] for id in (MARKER, EMISSION))
    assert (marker['invocationConditionsStateChange1'], marker['cycleOccurrenceSpEffectId']) == (2047, EMISSION)
    assert (emission['effectEndurance'], emission['motionInterval'], emission['stateInfo']) == (1.5, 2, 275)

    core_path = Path(__file__).resolve().parents[1] / 'data/effect-mixed-magic-evidence.json'
    core = json.loads(core_path.read_text())
    assert core['effects'] == [7034200, 7034201] and core['root'] == ROOT
    assert core['exeSha256'] == sha(inputs.raw) and core['paramSha256'] == sha(inputs.param)
    assert core['regulationSha256'] == inputs.x['hashes']['regulation.bin']
    assert core['paramHashes']['Magic'] == param_hashes['Magic']
    events, tae_hash = read_roll_events(inputs, args.animations)
    graph = read_graph(args.behavior, args.script)
    launches, repeats, attacks, contacts = [], [], [], []
    for event, copies, fps in itertools.product(events, (0, 1, 3), (30, 60, 120)):
        actor = RollActor(inputs, copies)
        for _ in range(fps):
            actor.tick(fps)
        actor.frame = 0
        actor.roll(event['payload'])
        for _ in range(5):
            actor.tick(fps)
        assert [request['frame'] for request in actor.requests] == ([1] if copies else [])
        shot = ShotRequest(inputs, behaviors, weapons, bullets)
        for request in actor.requests:
            assert request['behavior'] == BEHAVIOR and request['args'] == [16, 16, 1, 0, 255]
            shot.send(request)
        assert shot.lookups == ([PROJECTILE] if copies else [])
        assert shot.queued == ([dict(kind=0, behavior=BEHAVIOR, magic=-1, bullet=-1, goods=-1, dummy=905)] if copies else []), shot.queued
        launches.append(dict(animation=event['animation'], copies=copies, fps=fps,
                             requests=actor.requests, lookups=shot.lookups, queued=shot.queued))
    print('PASS', len(launches), 'native launch cases', flush=True)

    sequences = [(0, gap) for gap in (.4, 1, 1.45, 1.6, 2)] + [(0, .4, 1.6)]
    for fps, copies, times in itertools.product((30, 60, 120), (0, 1, 3), sequences):
        actor = RollActor(inputs, copies)
        for _ in range(fps):
            actor.tick(fps)
        actor.frame = 0
        scheduled = [round(time * fps) for time in times]
        for frame in range(scheduled[-1] + 5):
            if frame in scheduled:
                actor.roll(events[0 if frame == 0 else 3]['payload'])
            actor.tick(fps)
        expected = [frame + 1 for frame, time in zip(scheduled, times) if copies and (time == 0 or time >= 1.6)]
        frames = [request['frame'] for request in actor.requests]
        assert frames == expected, (fps, copies, times, frames)
        repeats.append(dict(fps=fps, copies=copies, times=times, frames=frames))
    print('PASS', len(repeats), 'repeat cases', flush=True)

    for suffix in (20, 22, 23, 24, 25, 26, 29, 30, 31, 32, 33, 34, 35, 36):
        id = 12692000 + suffix
        row = tables['Bullet'][str(id)]
        runtime = ProjectileAttack(inputs)
        raw = bullets[id]
        runtime.u.mem_write(OBJ + 0x9000, raw)
        runtime.q(OBJ + 0x4008, OBJ + 0x9000)
        runtime.invoke(0x362c10, [OBJ + 0x4000, OBJ + 0x8000])
        assert len(runtime.requests) == 1
        request = runtime.requests[0]
        attack = row['atkId_Bullet']
        assert request['attack'] == attack and math.isclose(request['radius'], row['hitRadius'], abs_tol=1e-6)
        assert row['isUseSharedHitList'] == 1 and raw[0x9b] & 4 and raw[0xd7] == 0
        damage = tables['AtkParam_Pc'][str(attack)]['atkThun'] if attack else 0
        assert damage == ({31: 186, 32: 186, 35: 50, 36: 50}.get(suffix, 0))
        attacks.append(dict(bullet=id, hitChild=row['HitBulletID'], intervalChild=row['intervalCreateBulletId'],
                            historyLifetime=row['dmgHitRecordLifeTime'],
                            attack=request, thunderBase=damage))
    for lifetime, fps in itertools.product((.3, .5), (30, 60, 120)):
        history = ContactHistory(inputs, lifetime)
        assert history.contact(123) and not history.contact(123)
        for frame in range(1, fps + 1):
            history.advance(fps)
            if history.contact(123):
                break
        assert abs(frame / fps - lifetime) <= 1.01 / fps
        assert not history.contact(123) and history.contact(789)
        contacts.append(dict(lifetime=lifetime, fps=fps, expiryFrame=frame))
    for lifetime, order in itertools.product((.3, .5), ((123, 456), (456, 123))):
        history = ContactHistory(inputs, lifetime)
        for target in order:
            assert history.contact(target)
        assert not history.contact(123) and not history.contact(456)
        history.advance(60)
        # A native list update can reorder live entries, so single-target
        # suppression does not prove a universal per-target hit interval.
        first = struct.unpack('<Q', history.u.mem_read(history.history, 8))[0]
        head = struct.unpack('<Q', history.u.mem_read(first, 8))[0]
        assert head == 456 and history.invoke(0x52e7b0, [history.history, 123]) & 255
        assert not history.contact(456) and history.contact(123)
        contacts.append(dict(lifetime=lifetime, order=order, head=head, repeatedLowIdAccepted=True))
    counts = dict(launch=len(launches), repeat=len(repeats), attack=len(attacks), contact=len(contacts))
    assert counts == dict(launch=36, repeat=54, attack=14, contact=10)
    result = dict(
        schema=1, effects=core['effects'], root=ROOT, magic=8002, baseline=1800200,
        marker=MARKER, emission=EMISSION, emissionLifetime=emission['effectEndurance'],
        behavior=BEHAVIOR, projectile=PROJECTILE, exeSha256=sha(inputs.raw),
        regulationSha256=core['regulationSha256'], paramSha256=sha(inputs.param), paramHashes=param_hashes,
        coreEvidenceSha256=sha(core_path.read_bytes()), assetHashes=dict(tae=tae_hash, weapon=sha(weapon_raw)),
        graph=graph, events=events, checks=dict(launch=launches, repeat=repeats, attack=attacks, contact=contacts),
        native=dict(events='27D0F10 → 27D0400 → 410CA0 → 40FF20',
                    emission='5057D0 → 50ACD0 → 50AA20 → 397570 → 3975D0',
                    queue='3975D0 → 384340 → 383ED0 → 384BC0 → 4B77C0',
                    attackSetup='362C10 → 34A890', contact='36158D → 52E760 / 52DE70, 52E7F0'),
        fixtures=['Selected animation events and frame schedule; actor identity and notification sinks.',
                  'Native shot arguments transferred to an isolated request-conversion actor with a fixed transform.',
                  'Shot queue and attack-instance setup recorded at native submission boundaries.',
                  'Contact gate receives explicit target identities and a referenced hit-history list.',
                  'Scene placement, collision scheduling and final damage are outside this probe.'],
        gameplayVerified=False,
    )
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print('PASS', sum(counts.values()), counts, flush=True)


if __name__ == '__main__':
    main()
