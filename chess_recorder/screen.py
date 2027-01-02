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
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterator, Optional, Tuple

import cv2
import mss
import numpy as np
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QScreen

MAC = sys.platform == "darwin"
WINDOWS = sys.platform == "win32"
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


class NoPicture(Exception):
    """Windows shows nothing for now: the lock screen, or a question about administrator rights."""


class Capture:
    def __init__(self) -> None:
        self._open()

    def _open(self) -> None:
        # Newer mss releases have an MSS class; older ones only have mss.mss().
        self._mss = mss.MSS() if hasattr(mss, "MSS") else mss.mss()

    def grab(self, x: float, y: float, width: float, height: float) -> np.ndarray:
        """BGR image of an area given in native coordinates."""
        area = {"left": round(x), "top": round(y), "width": round(width), "height": round(height)}
        try:
            shot = self._mss.grab(area)
            return np.asarray(shot)[:, :, :3].copy()
        except Exception:
            if MAC:
                return self._grab_with_screencapture(area)
            if not WINDOWS:
                raise
        try:  # another screen or resolution makes the old connection useless
            self._open()
            return np.asarray(self._mss.grab(area))[:, :, :3].copy()
        except Exception as error:
            raise NoPicture(str(error)) from error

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
    if WINDOWS:
        from .windows import main_button_down

        return main_button_down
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
    if WINDOWS:
        from .windows import escape_down

        return escape_down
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
        except Exception:  # only a convenience: the switch stops it too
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


class Mouse:
    """Plays a move in between, while the user goes on using the mouse.

    The pointer jumps to the piece and to its square, clicks, and a moment later it is back where
    the hand has moved it by then. Every click says for itself where it is, so a hand that is
    moving can't spoil it.
    """

    READY = 0.01  # seconds at a place before the button goes down
    HOLD = 0.016  # seconds the button stays down
    GAP = 0.028  # seconds for the page to pick the piece
    MENU = 0.25  # seconds for the menu of pieces to open
    SLOWLY = 0.05  # seconds for each step of a drag
    FASTEST = 5000  # points a second a hand can move the pointer

    hurry = False  # for moves that have next to no time: shorter waits

    def __init__(self) -> None:
        from pynput import mouse  # needs a display, so imported on first use

        self._button = mouse.Button.left
        self._mouse = mouse.Controller()
        self._act = self._act_anywhere
        if MAC:
            import Quartz

            self._act = self._act_on_a_mac
            try:  # or the Mac may ignore the real mouse for 0.25 s after each of our moves
                Quartz.CGSetLocalEventsSuppressionInterval(0.0)
            except Exception:
                pass
        elif WINDOWS:
            from .windows import act

            self._act = act

    def play(self, start: Point, end: Point, promotion: Optional[Point], drag: bool) -> None:
        with self._away():
            if drag:
                self._drag(start, end)
            else:
                self._click(start)
                self._wait(self.GAP)
                self._click(end)
        if promotion:
            time.sleep(self.MENU)
            with self._away():
                self._click(promotion)

    @contextmanager
    def _away(self) -> Iterator[None]:
        """Leave the place where the hand is, and come back to it."""
        self._home = self._last = self._before = self._mouse.position
        self._looked = time.monotonic()
        try:
            yield
        finally:
            self._follow()
            self._act("move", self._home)

    def _follow(self) -> None:
        """The hand goes on moving meanwhile. Note how far."""
        at, now = self._mouse.position, time.monotonic()
        possible = 30 + self.FASTEST * (now - self._looked)
        self._looked = now
        late = math.dist(at, self._before) < min(5.0, math.dist(at, self._last))
        # Else the system still says where the pointer was before our last jump.
        if not late and math.dist(at, self._last) < possible:
            self._home = (self._home[0] + at[0] - self._last[0], self._home[1] + at[1] - self._last[1])

    def _go(self, what: str, place: Point) -> None:
        self._follow()
        place = (round(place[0]), round(place[1]))
        if place != self._last:
            self._before = self._last
        self._last = place
        self._act(what, place)

    def _click(self, place: Point) -> None:
        self._go("move", place)
        self._wait(self.READY)
        self._go("press", place)
        try:
            self._wait(self.HOLD)
        finally:
            self._go("release", place)

    def _drag(self, start: Point, end: Point) -> None:
        self._go("move", start)
        self._nap(self.SLOWLY)
        self._go("press", start)
        try:
            for step in range(1, 7):
                self._nap(self.SLOWLY)
                part = min(1.0, step / 5)  # the last step waits on the square
                self._go("drag", (start[0] + (end[0] - start[0]) * part,
                                  start[1] + (end[1] - start[1]) * part))
            self._nap(self.SLOWLY)
        finally:
            self._go("release", end)

    def _wait(self, seconds: float) -> None:
        self._nap(seconds / 2 if self.hurry else seconds)

    @staticmethod
    def _nap(seconds: float) -> None:
        """A Mac may sleep far longer than it was asked to, so watch the clock instead."""
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            time.sleep(0)

    def _act_anywhere(self, what: str, place: Point) -> None:
        self._mouse.position = place
        if what == "press":
            self._mouse.press(self._button)
        elif what == "release":
            self._mouse.release(self._button)

    @staticmethod
    def _act_on_a_mac(what: str, place: Point) -> None:
        import Quartz

        kind = {"move": Quartz.kCGEventMouseMoved, "press": Quartz.kCGEventLeftMouseDown,
                "drag": Quartz.kCGEventLeftMouseDragged,
                "release": Quartz.kCGEventLeftMouseUp}[what]
        event = Quartz.CGEventCreateMouseEvent(None, kind, place, Quartz.kCGMouseButtonLeft)
        if what in ("press", "release"):
            Quartz.CGEventSetIntegerValueField(event, Quartz.kCGMouseEventClickState, 1)
        Quartz.CGEventSetFlags(event, 0)  # a key the user holds must not change the click
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
