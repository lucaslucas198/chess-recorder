"""macOS privacy permissions. Everywhere else, everything is allowed."""
from __future__ import annotations

import sys

MAC = sys.platform == "darwin"
SCREEN_SETTINGS = "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"
MOUSE_SETTINGS = "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"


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
