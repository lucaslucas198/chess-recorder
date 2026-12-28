"""Screen capture and mouse control.

Both use "native" coordinates: points on macOS, physical pixels on Windows and
Linux. Qt uses logical coordinates, so `to_native` / `to_logical` convert.
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable, Optional, Tuple

import cv2
import mss
import numpy as np
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QScreen

MAC = sys.platform == "darwin"
Point = Tuple[float, float]


def _ratio(screen: QScreen) -> float:
    return 1.0 if MAC else screen.devicePixelRatio()


def to_native(rect: QRectF, screen: QScreen) -> QRectF:
    # Qt keeps a screen's origin unscaled and scales only what lies inside it.
    origin, k = QPointF(screen.geometry().topLeft()), _ratio(screen)
    return QRectF(origin + (rect.topLeft() - origin) * k, rect.size() * k)


def to_logical(rect: QRectF, screen: QScreen) -> QRectF:
    origin, k = QPointF(screen.geometry().topLeft()), _ratio(screen)
    return QRectF(origin + (rect.topLeft() - origin) / k, rect.size() / k)


class Capture:
    def __init__(self) -> None:
        # Newer mss releases have an MSS class; older ones only have mss.mss().
        self._mss = mss.MSS() if hasattr(mss, "MSS") else mss.mss()

    def grab(self, x: float, y: float, width: float, height: float) -> np.ndarray:
        """BGR image of an area given in native coordinates."""
        area = {"left": round(x), "top": round(y), "width": round(width), "height": round(height)}
        try:
            shot = self._mss.grab(area)
            return np.asarray(shot)[:, :, :3].copy()
        except Exception:
            if not MAC:
                raise
            return self._grab_with_screencapture(area)

    def grab_sharp(self, x: float, y: float, width: float, height: float) -> np.ndarray:
        """Like `grab`, with every pixel of a Retina screen. Slow: not for the main loop."""
        area = {"left": round(x), "top": round(y), "width": round(width), "height": round(height)}
        return self._grab_with_screencapture(area, shrink=False)

    @staticmethod
    def _grab_with_screencapture(area: dict, shrink: bool = True) -> np.ndarray:
        """Fallback for macOS releases that drop the API mss relies on."""
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "shot.png"
            spec = "{left},{top},{width},{height}".format(**area)
            subprocess.run(["screencapture", "-x", "-R", spec, str(target)], check=True, timeout=10)
            image = cv2.imread(str(target))
        if image is None:
            raise RuntimeError("macOS did not return a screenshot")
        if not shrink:
            return image
        return cv2.resize(image, (area["width"], area["height"]), interpolation=cv2.INTER_AREA)


def _button_probe() -> Callable[[], bool]:
    """How to ask whether the main mouse button is down on this system."""
    if MAC:
        import Quartz

        state = Quartz.kCGEventSourceStateCombinedSessionState
        return lambda: bool(Quartz.CGEventSourceButtonState(state, Quartz.kCGMouseButtonLeft))
    if sys.platform == "win32":
        import ctypes

        return lambda: bool(ctypes.windll.user32.GetAsyncKeyState(1) & 0x8000)
    from Xlib import X, display

    root = display.Display().screen().root
    return lambda: bool(root.query_pointer().mask & X.Button1Mask)


_probe: Optional[Callable[[], bool]] = None


def button_down() -> bool:
    global _probe
    try:
        if _probe is None:
            _probe = _button_probe()
        return _probe()
    except Exception:  # only a convenience: without it the arrow hides a little early
        _probe = lambda: False  # noqa: E731
        return False


class MouseTaken(Exception):
    """The user moved the mouse while a move was being played."""


class Mouse:
    """Moves pieces like a hand: click the piece, click the square."""

    HOLD = 0.04  # seconds the button stays down; less can go unnoticed by a page

    def __init__(self) -> None:
        self.set_time(1.2)
        from pynput import mouse  # needs a display, so imported on first use

        self._button = mouse.Button.left
        self._mouse = mouse.Controller()
        self._at: Optional[Point] = None

    def set_time(self, seconds: float) -> None:
        """How long a whole move should take."""
        spare = max(0.05, seconds - 4 * self.HOLD)
        self._glide_time = spare * 0.36  # to travel to a square, twice
        self._pause = spare * 0.28  # between picking the piece and picking the square

    def play(self, start: Point, end: Point, promotion: Optional[Point], drag: bool) -> None:
        self._at = None
        self._glide(start)
        if drag:
            self._mouse.press(self._button)
            try:
                time.sleep(self.HOLD)
                self._glide(end)
                time.sleep(self.HOLD)
            finally:
                self._mouse.release(self._button)
        else:
            self._click()
            time.sleep(self._pause)
            self._glide(end)
            self._click()
        if promotion:
            time.sleep(max(0.3, self._pause))  # the piece menu needs a moment to open
            self._glide(promotion)
            self._click()

    def _click(self) -> None:
        time.sleep(self.HOLD)
        self._check()
        self._mouse.press(self._button)
        time.sleep(self.HOLD)
        self._mouse.release(self._button)

    def _glide(self, target: Point) -> None:
        self._check()
        x, y = self._mouse.position
        steps = max(1, round(self._glide_time / 0.012))
        for step in range(1, steps + 1):
            t = step / steps
            t = t * t * (3 - 2 * t)  # starts and stops gently
            self._at = (x + (target[0] - x) * t, y + (target[1] - y) * t)
            self._mouse.position = (round(self._at[0]), round(self._at[1]))
            time.sleep(0.012)
        self._check()

    def _check(self) -> None:
        """Stop if the user has taken the mouse."""
        if self._at is None:
            return
        for _ in range(5):  # the system may report the position a little late
            x, y = self._mouse.position
            if abs(x - self._at[0]) <= 25 and abs(y - self._at[1]) <= 25:
                return
            time.sleep(0.02)
        raise MouseTaken()
