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
from typing import Optional, Tuple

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

    @staticmethod
    def _grab_with_screencapture(area: dict) -> np.ndarray:
        """Fallback for macOS releases that drop the API mss relies on."""
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "shot.png"
            spec = "{left},{top},{width},{height}".format(**area)
            subprocess.run(["screencapture", "-x", "-R", spec, str(target)], check=True, timeout=10)
            image = cv2.imread(str(target))
        if image is None:
            raise RuntimeError("macOS did not return a screenshot")
        return cv2.resize(image, (area["width"], area["height"]), interpolation=cv2.INTER_AREA)


class MouseTaken(Exception):
    """The user moved the mouse while a move was being played."""


class Mouse:
    def __init__(self) -> None:
        from pynput import mouse  # needs a display, so imported on first use

        self._button = mouse.Button.left
        self._mouse = mouse.Controller()

    def _go(self, point: Point) -> None:
        self._mouse.position = (round(point[0]), round(point[1]))
        time.sleep(0.03)
        self._check(point)

    def _check(self, point: Point) -> None:
        x, y = self._mouse.position
        if abs(x - point[0]) > 6 or abs(y - point[1]) > 6:
            raise MouseTaken()

    def _click(self, point: Point) -> None:
        self._go(point)
        self._mouse.click(self._button)
        time.sleep(0.05)

    def play(self, start: Point, end: Point, promotion: Optional[Point], drag: bool) -> None:
        before = self._mouse.position
        if drag:
            self._go(start)
            self._mouse.press(self._button)
            try:
                for step in range(1, 9):
                    t = step / 8
                    self._go((start[0] + (end[0] - start[0]) * t, start[1] + (end[1] - start[1]) * t))
            finally:
                self._mouse.release(self._button)
        else:
            self._click(start)
            self._click(end)
        if promotion:
            time.sleep(0.35)  # the piece menu needs a moment to open
            self._click(promotion)
        self._mouse.position = before
