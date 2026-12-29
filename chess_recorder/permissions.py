"""macOS privacy permissions. Everywhere else, everything is allowed.

macOS never lets an app switch these on by itself. It can only ask.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from .store import INSTALLED

MAC = sys.platform == "darwin"
WINDOWS = sys.platform == "win32"
APP_ID = "io.github.lucaslucas198.chess-recorder"
WHO = "Chess Recorder" if INSTALLED else "Terminal"  # the name in the Mac's lists
_PANE = "x-apple.systempreferences:com.apple.preference.security?Privacy_"
SCREEN_SETTINGS = _PANE + "ScreenCapture"
MOUSE_SETTINGS = _PANE + "Accessibility"


def can_see_screen(ask: bool = False) -> bool:
    if not MAC:
        return True
    try:
        from Quartz import CGPreflightScreenCaptureAccess, CGRequestScreenCaptureAccess

        return bool(CGPreflightScreenCaptureAccess() or (ask and CGRequestScreenCaptureAccess()))
    except Exception:  # can't tell, so just try
        return True


def can_use_mouse(ask: bool = False) -> bool:
    if not MAC:
        return True
    try:
        from ApplicationServices import AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt

        return bool(AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: ask}))
    except Exception:
        return True


def forget_old_version() -> None:
    """A Mac ties permissions to one exact version of an app without a paid Apple
    signature. After an update the old switch still looks on but does nothing, so
    clear this app's own entries. Then macOS asks again."""
    if not (MAC and INSTALLED):
        return
    for service, allowed in (("ScreenCapture", can_see_screen), ("Accessibility", can_use_mouse)):
        if not allowed():
            try:
                subprocess.run(["tccutil", "reset", service, APP_ID], capture_output=True, timeout=10)
            except (OSError, subprocess.TimeoutExpired):
                pass  # the app must start all the same


def restart() -> bool:
    """Open the installed app again. The caller quits. False if it has to be done by hand."""
    if not (MAC and INSTALLED):
        return False
    bundle = Path(sys.executable).resolve().parents[2]  # Chess Recorder.app/Contents/MacOS/…
    subprocess.Popen(["/bin/sh", "-c", 'sleep 1; open "$0"', str(bundle)], start_new_session=True)
    return True
