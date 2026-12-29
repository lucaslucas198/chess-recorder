"""The few things that only Windows has: its mouse, its keys and its clock."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from typing import Tuple

LEFT, RIGHT, ESCAPE = 0x01, 0x02, 0x1B
SWAPPED = 23  # the user has made the right button the main one
MOVE, LEFT_DOWN, LEFT_UP, RIGHT_DOWN, RIGHT_UP = 0x0001, 0x0002, 0x0004, 0x0008, 0x0010
ALL_SCREENS, ABSOLUTE = 0x4000, 0x8000
FULL = 65536  # Windows counts the width and the height of all screens together in this many steps


class _Mouse(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("data", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("extra", ctypes.c_size_t)]


class _Input(ctypes.Structure):
    _fields_ = [("kind", wintypes.DWORD), ("mouse", _Mouse)]  # 0 is the mouse


def _user32():
    return ctypes.windll.user32


def steps(at: int, first: int, size: int) -> int:
    """A pixel in the steps Windows wants. Rounded up, because it rounds down on the way back."""
    return -(-(at - first) * FULL // size)


def act(what: str, place: Tuple[float, float]) -> None:
    """Move, press, drag or release at a place. One event says both where and what, so a hand
    that moves the mouse at the same moment can't come in between."""
    user = _user32()
    left, top, width, height = (user.GetSystemMetrics(which) for which in (76, 77, 78, 79))
    swapped = user.GetSystemMetrics(SWAPPED)
    flags = MOVE | ABSOLUTE | ALL_SCREENS
    if what == "press":
        flags |= RIGHT_DOWN if swapped else LEFT_DOWN
    elif what == "release":
        flags |= RIGHT_UP if swapped else LEFT_UP
    event = _Input(0, _Mouse(steps(round(place[0]), left, width), steps(round(place[1]), top, height),
                             0, flags, 0, 0))
    user.SendInput(1, ctypes.byref(event), ctypes.sizeof(event))


def _down(key: int) -> bool:
    return bool(_user32().GetAsyncKeyState(key) & 0x8000)


def main_button_down() -> bool:
    return _down(RIGHT if _user32().GetSystemMetrics(SWAPPED) else LEFT)


def escape_down() -> bool:
    return _down(ESCAPE)


_punctual = False


def on_time(on: bool) -> None:
    """Timers to the millisecond, also while another program is in front."""
    global _punctual
    if on == _punctual:
        return
    _punctual = on
    try:
        clock = ctypes.windll.winmm
        clock.timeBeginPeriod(1) if on else clock.timeEndPeriod(1)
        # Version 1; what we decide about (saving power, late timers); and that we want neither.
        choice = (wintypes.DWORD * 3)(1, 5 if on else 0, 0)
        kernel = ctypes.windll.kernel32
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        kernel.SetProcessInformation(wintypes.HANDLE(kernel.GetCurrentProcess()), 4,
                                     ctypes.byref(choice), ctypes.sizeof(choice))
    except Exception:  # only a convenience, and older versions of Windows don't have it
        pass
