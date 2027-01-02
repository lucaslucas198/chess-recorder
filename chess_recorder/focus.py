"""Keeps the browser in front on a Mac, so it never needs an extra click.

A Mac spends the first click on a background window on waking it up. So when we
are in front, after starting or a click on our window, we step back again.
"""
from __future__ import annotations

import os
from typing import Optional, Tuple

from .permissions import MAC, WINDOWS

_previous = None


def _front():
    from AppKit import NSWorkspace

    return NSWorkspace.sharedWorkspace().frontmostApplication()


def remember() -> None:
    """Note which other app is in front. Call this now and then."""
    global _previous
    if not MAC:
        return
    try:
        app = _front()
        if app is not None and app.processIdentifier() != os.getpid():
            _previous = app
    except Exception:  # only a convenience
        pass


def _under(x: float, y: float):
    """The app whose window is at this place on the screen, ours not counted."""
    import Quartz
    from AppKit import NSRunningApplication

    shown = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    for window in Quartz.CGWindowListCopyWindowInfo(shown, Quartz.kCGNullWindowID) or []:
        pid, at = window["kCGWindowOwnerPID"], window["kCGWindowBounds"]
        if (window.get("kCGWindowLayer") == 0 and pid != os.getpid()
                and at["X"] <= x < at["X"] + at["Width"]
                and at["Y"] <= y < at["Y"] + at["Height"]):
            return NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    return None


def give_back(board: Optional[Tuple[float, float]] = None, from_anyone: bool = False) -> bool:
    """Bring the browser to the front if we are in its way. True if we were.

    `board` is a place on the board: the app there is the right one. Without it
    the last app in front is taken. `from_anyone` also passes over other apps.
    """
    if not MAC:
        return False
    try:
        front = _front().processIdentifier()
        if front != os.getpid() and not (from_anyone and board):
            return False
        app = (board and _under(*board)) or _previous
        if app is None or app.processIdentifier() == front:
            return False
        app.activateWithOptions_(2)  # NSApplicationActivateIgnoringOtherApps
        return True
    except Exception:  # only a convenience
        return False


_awake = None


def stay_awake(on: bool) -> None:
    """Systems let the timers of an app that isn't in front run late. Not while we play."""
    global _awake
    if WINDOWS:
        from .windows import on_time

        on_time(on)
    if not MAC or on == (_awake is not None):
        return
    try:
        from Foundation import (NSActivityLatencyCritical,
                                NSActivityUserInitiatedAllowingIdleSystemSleep, NSProcessInfo)

        info = NSProcessInfo.processInfo()
        if on:
            _awake = info.beginActivityWithOptions_reason_(
                NSActivityLatencyCritical | NSActivityUserInitiatedAllowingIdleSystemSleep,
                "Auto-play")
        else:
            info.endActivity_(_awake)
            _awake = None
    except Exception:  # only a convenience
        _awake = None
