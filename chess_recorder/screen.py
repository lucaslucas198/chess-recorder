"""Screen capture and mouse control.

Both use "native" coordinates: points on macOS, physical pixels on Windows and
Linux. Qt uses logical coordinates, so `to_native` / `to_logical` convert.
"""
from __future__ import annotations

import math
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable, Deque, Optional, Tuple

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


def _escape_probe() -> Callable[[], bool]:
    """How to ask whether Esc is down on this system, whichever app is in front."""
    if MAC:
        import Quartz

        state = Quartz.kCGEventSourceStateCombinedSessionState
        return lambda: bool(Quartz.CGEventSourceKeyState(state, 53))
    if sys.platform == "win32":
        import ctypes

        return lambda: bool(ctypes.windll.user32.GetAsyncKeyState(0x1B) & 0x8000)
    from Xlib import display

    link = display.Display()
    key = link.keysym_to_keycode(0xFF1B)
    return lambda: bool(link.query_keymap()[key // 8] & 1 << key % 8)


class Escape:
    """Calls `pressed` when Esc goes down in any app, while it is watching."""

    def __init__(self, pressed: Callable[[], None]) -> None:
        self._pressed = pressed
        self._watching: Optional[threading.Event] = None  # set to end the watch
        self._monitor = None

    def watch(self, on: bool) -> None:
        if on == (self._watching is not None):
            return
        if not on:
            self._watching.set()
            self._watching = None
        else:
            self._watching = threading.Event()
            threading.Thread(target=self._look, args=(self._watching,), daemon=True).start()
        if MAC:
            self._ask_the_mac(on)

    def _look(self, over: threading.Event) -> None:
        try:
            down = _escape_probe()
            while not over.wait(0.02):
                if down():
                    self._pressed()
                    return
        except Exception:  # only a convenience: the switch and the mouse stop it too
            pass

    def _ask_the_mac(self, on: bool) -> None:
        """The Mac's own way to hear keys. It needs Accessibility, as clicking does."""
        try:
            from AppKit import NSEvent, NSEventMaskKeyDown

            if self._monitor is not None:
                NSEvent.removeMonitor_(self._monitor)
                self._monitor = None
            if on:
                self._monitor = NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(
                    NSEventMaskKeyDown,
                    lambda event: self._pressed() if event.keyCode() == 53 else None)
        except Exception:
            self._monitor = None


class MouseTaken(Exception):
    """The user moved the mouse, or stopped auto-play, while a move was being played."""


class MouseClicked(MouseTaken):
    """The user clicked meanwhile. The pointer was not where they meant to click."""


class Mouse:
    """Moves pieces like a hand: click the piece, click the square, go back.

    It lets go as soon as the user touches the mouse.
    """

    HOLD = 0.04  # seconds the button stays down, less when in a hurry
    STEP = 0.012
    LEAST = 0.008  # seconds a button stays down or up, however late it is
    HOME = 0.12  # seconds to go back to where the pointer was

    def __init__(self) -> None:
        self.set_time(1.2)
        from pynput import mouse  # needs a display, so imported on first use

        self._button = mouse.Button.left
        self._mouse = mouse.Controller()
        self._stopped: Callable[[], bool] = lambda: False
        # Where we put the pointer last. The system may report a place a little late.
        self._trail: Deque[Point] = deque(maxlen=8)
        self._due = 0.0  # when the next thing should happen
        if MAC:
            try:  # or the Mac may ignore the real mouse for 0.25 s after each of our moves
                import Quartz

                Quartz.CGSetLocalEventsSuppressionInterval(0.0)
            except Exception:
                pass

        self._forget()

    def _forget(self) -> None:
        self._trail.clear()
        self._drift = 0.0
        self._free_since = 0.0  # when we last let go of the button
        self._pressing = False  # is it our own finger on the button?
        self._clicked = 0  # how many looks in a row showed the user's

    def set_time(self, seconds: float) -> None:
        """How long a whole move should take."""
        self._hold = min(self.HOLD, seconds * 0.15)
        spare = seconds - 4 * self._hold
        self._glide_time = spare * 0.36  # to travel to a square, twice
        self._pause = spare * 0.28  # between picking the piece and picking the square
        # A Mac may sleep far longer than it was asked to. In a hurry, watch the clock instead.
        self._hurry = seconds < 0.3

    def play(self, start: Point, end: Point, promotion: Optional[Point], drag: bool,
             stopped: Callable[[], bool] = lambda: False) -> None:
        self._stopped = stopped
        self._forget()
        # Everything has its moment on the clock. What comes late shortens what follows.
        self._due = time.monotonic()
        home = self._mouse.position
        self._glide(start, self._glide_time)
        if drag:
            self._drag(start, end)
        else:
            self._click()
            self._rest(self._pause)
            self._glide(end, self._glide_time)
            self._click()
        if promotion:
            self._due = time.monotonic()
            self._rest(max(0.2, self._pause))  # the piece menu needs a moment to open
            self._glide(promotion, self._glide_time)
            self._click()
        try:
            self._due = time.monotonic()
            self._glide(home, min(self.HOME, self._glide_time))
        except MouseClicked:
            raise
        except MouseTaken:
            pass  # the move is done, and the user has the mouse

    def _drag(self, start: Point, end: Point) -> None:
        self._pressing = True
        self._mouse.press(self._button)
        try:
            self._rest(self._hold)
            self._glide(end, self._glide_time)
            self._rest(self._hold)
        except MouseTaken:
            self._put(start)  # never drop the piece just anywhere
            time.sleep(self.HOLD)
            raise
        finally:
            self._let_go()

    def _click(self) -> None:
        self._rest(self._hold)
        self._arrived()
        self._pressing = True
        self._mouse.press(self._button)
        try:
            self._rest(self._hold, feel=False)
        finally:
            self._let_go()

    def _let_go(self) -> None:
        self._mouse.release(self._button)
        self._pressing, self._free_since = False, time.monotonic()

    def _put(self, place: Point) -> None:
        place = (round(place[0]), round(place[1]))
        self._trail.append(place)
        self._mouse.position = place

    def _glide(self, target: Point, seconds: float) -> None:
        self._feel()
        x, y = self._mouse.position
        begin, self._due = self._due, self._due + seconds
        t = 0.0
        while t < 1:
            self._nap(min(self._due, time.monotonic() + self.STEP))
            self._feel()
            now = time.monotonic()
            t = 1.0 if now >= self._due else (now - begin) / seconds
            smooth = t * t * (3 - 2 * t)  # starts and stops gently
            self._put((x + (target[0] - x) * smooth, y + (target[1] - y) * smooth))

    def _rest(self, seconds: float, feel: bool = True) -> None:
        self._due = max(self._due + seconds, time.monotonic() + self.LEAST)
        while time.monotonic() < self._due:
            self._nap(min(self._due, time.monotonic() + self.STEP))
            if feel:
                self._feel()

    def _nap(self, until: float) -> None:
        while (left := until - time.monotonic()) > 0:
            time.sleep(0 if self._hurry else min(left, 0.002))

    def _off(self) -> float:
        """How far the pointer is from every place we put it lately."""
        x, y = self._mouse.position
        return min(math.hypot(x - a, y - b) for a, b in self._trail)

    def _feel(self) -> None:
        """Let go when a hand pulls at the mouse, also while we are moving it."""
        if self._stopped():
            raise MouseTaken()
        if self._pressing or time.monotonic() - self._free_since < 0.03 or not button_down():
            self._clicked = 0  # our own click may still be on its way
        else:
            self._clicked += 1
            if self._clicked == 2:
                raise MouseClicked()
        if self._trail:
            self._drift = max(0.0, self._drift + min(self._off() - 2, 8))
            if self._drift > 15:
                raise MouseTaken()

    def _arrived(self) -> None:
        """Never click beside the square."""
        for _ in range(5):
            x, y = self._mouse.position
            if math.hypot(x - self._trail[-1][0], y - self._trail[-1][1]) <= 25:
                return
            time.sleep(0.02)
        raise MouseTaken()
