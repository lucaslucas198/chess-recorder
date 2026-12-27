"""Keeps the browser in front on a Mac, so it never needs an extra click.

A Mac sends the first click on a background window to waking it up. So when a
click on our own window has brought us to the front, we step back again.
"""
from __future__ import annotations

import os

from .permissions import MAC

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


def give_back() -> bool:
    """Bring that app to the front again. True if we were in the way."""
    if not MAC or _previous is None:
        return False
    try:
        if _front().processIdentifier() != os.getpid():
            return False
        _previous.activateWithOptions_(2)  # NSApplicationActivateIgnoringOtherApps
        return True
    except Exception:
        return False
