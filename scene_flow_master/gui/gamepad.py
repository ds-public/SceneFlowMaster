"""ゲームパッドの入力。Windows の XInput を使う。XInput に対応しない機種は扱わない。

ボタンの名前は、刻印ではなく位置で表す。03-DataFormat.md の inputs と同じ名前とする。
"""

import ctypes
import math
import sys
import time

BITS = dict(DPadUp=0x1, DPadDown=0x2, DPadLeft=0x4, DPadRight=0x8, Start=0x10, Select=0x20, LeftShoulder=0x100, RightShoulder=0x200,
            South=0x1000, East=0x2000, West=0x4000, North=0x8000)
# トリガーを、押したとみなす深さと、離したとみなす深さ。境目で細かく切り替わらないよう、差を付ける
TRIGGER, TRIGGER_OFF = 0.4, 0.25
# つながっていない番号を調べるのは時間がかかるため、間を空ける（秒）
LOOK = 2.0


class _Pad(ctypes.Structure):
    _fields_ = [("buttons", ctypes.c_uint16), ("left_trigger", ctypes.c_uint8), ("right_trigger", ctypes.c_uint8),
                ("left_x", ctypes.c_int16), ("left_y", ctypes.c_int16), ("right_x", ctypes.c_int16), ("right_y", ctypes.c_int16)]


class _State(ctypes.Structure):
    _fields_ = [("packet", ctypes.c_uint32), ("pad", _Pad)]


def _library():
    if sys.platform != "win32":
        return None
    for name in ("xinput1_4", "xinput9_1_0"):
        try:
            return ctypes.WinDLL(name)
        except OSError:
            continue
    return None


def pressed(pad, before=frozenset()):
    """押しているボタンの名前。before は、前に押していたもの。"""
    found = {name for name, bit in BITS.items() if pad.buttons & bit}
    triggers = dict(LeftTrigger=pad.left_trigger / 255, RightTrigger=pad.right_trigger / 255)
    return found | {name for name, value in triggers.items() if value >= (TRIGGER_OFF if name in before else TRIGGER)}


class Gamepad:
    """つながっているすべてのゲームパッドを、1 つとして扱う。"""

    def __init__(self, library=None, clock=time.monotonic):
        self.library, self.clock = library or _library(), clock
        self.states, self.absent = {}, {}
        # 左右のスティックの傾き。右と上が正。read で読み直す
        self.sticks = (0.0, 0.0), (0.0, 0.0)

    @property
    def connected(self):
        return bool(self.states)

    def read(self):
        """押しているボタンの名前の集まり。"""
        if self.library is None:
            return set()
        now, found, sticks = self.clock(), set(), []
        for index in range(4):
            if self.absent.get(index, now) > now:
                continue
            state = _State()
            if self.library.XInputGetState(index, ctypes.byref(state)):
                self.states.pop(index, None)
                self.absent[index] = now + LOOK
                continue
            self.absent.pop(index, None)
            self.states[index] = pressed(state.pad, self.states.get(index, frozenset()))
            found |= self.states[index]
            pad = state.pad
            sticks.append(((pad.left_x / 32767, pad.left_y / 32767), (pad.right_x / 32767, pad.right_y / 32767)))
        # 複数あれば、側ごとに、最も深く倒したものを使う
        self.sticks = tuple(max((pair[side] for pair in sticks), key=lambda way: math.hypot(*way), default=(0.0, 0.0)) for side in (0, 1))
        return found
