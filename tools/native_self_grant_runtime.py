"""Native self-grants with an isolated local-player identity and notification sinks."""
import struct

from unicorn import UcError
from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RIP, UC_X86_REG_RSP

from native_ailment_runtime import Ailment
from native_effect_runtime import BASE, OBJ, STOP


def return_from_hook(u, value=0):
    stack = u.reg_read(UC_X86_REG_RSP)
    u.reg_write(UC_X86_REG_RAX, value & 0xffffffffffffffff)
    u.reg_write(UC_X86_REG_RIP, struct.unpack('<Q', u.mem_read(stack, 8))[0])
    u.reg_write(UC_X86_REG_RSP, stack + 8)


class SelfGrantActor(Ailment):
    def __init__(self, inputs):
        super().__init__(inputs, 0, 500)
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

    def hook(self, u, address, size, user):
        pc = address - BASE
        if address == STOP + 0x300:
            return_from_hook(u, 1)
        elif address == STOP + 0x301:
            return_from_hook(u, OBJ + 0x18100)
        elif address == STOP + 0x302 or pc in (0x3d3390, 0x732800, 0x51b920, 0x6af640):
            return_from_hook(u)
        elif pc in (0x2167950, 0x21674e0, 0x2167a40):
            self.q(OBJ + 0x18200, 100)
            return_from_hook(u, {0x2167950: OBJ + 0x18200, 0x21674e0: 0, 0x2167a40: 1}[pc])
        elif pc == 0xea0ca0:
            return_from_hook(u, -1)
        elif pc != 0x3c7fd0:
            super().hook(u, address, size, user)

    def grant(self, effect):
        self.invoke(0x3c7fd0, [OBJ + 0x6000, effect, 1])


class AnimationSelfGrantActor(SelfGrantActor):
    def hook(self, u, address, size, user):
        pc = address - BASE
        if pc in (0x3ced90, 0x4d1b20):
            self.stubs.add('3CED90 / 4D1B20 explicit animation owner and neutral owner predicate')
            return_from_hook(u, OBJ + 0xd800 if pc == 0x3ced90 else 0)
        else:
            super().hook(u, address, size, user)

    def dispatch_animation(self, context, time):
        self.q(OBJ + 0xd018, OBJ + 0x6000)
        self.u.mem_write(context + 0x14, struct.pack('<f', time))
        self.u.mem_write(context + 0x18, b'\1')
        self.invoke(0x410ca0, [OBJ + 0xd000, context])
