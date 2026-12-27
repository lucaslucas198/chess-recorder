"""Transparent windows drawn over the screen: the arrow and the area picker."""
from __future__ import annotations

import math
from typing import Callable, Optional, Tuple

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from .vision import CELL

Cell = Tuple[int, int]
ARROW = QColor(20, 140, 255, 205)


def paint_arrow(painter: QPainter, side: float, start: Cell, end: Cell) -> None:
    unit = side / 8
    a = QPointF((start[0] + 0.5) * unit, (start[1] + 0.5) * unit)
    b = QPointF((end[0] + 0.5) * unit, (end[1] + 0.5) * unit)
    length = math.hypot(b.x() - a.x(), b.y() - a.y())
    ux, uy = (b.x() - a.x()) / length, (b.y() - a.y()) / length
    head, half_head, half_shaft = unit * 0.42, unit * 0.27, unit * 0.09

    def at(along: float, across: float) -> QPointF:
        return QPointF(a.x() + ux * along - uy * across, a.y() + uy * along + ux * across)

    neck, tail = length - head, unit * 0.32
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(ARROW)
    painter.drawPolygon(QPolygonF([
        at(tail, -half_shaft), at(neck, -half_shaft), at(neck, -half_head), at(length, 0),
        at(neck, half_head), at(neck, half_shaft), at(tail, half_shaft),
    ]))
    inset = unit * 0.06
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(ARROW, unit * 0.06))
    for col, row in (start, end):
        painter.drawRect(QRectF(col * unit + inset, row * unit + inset,
                                unit - 2 * inset, unit - 2 * inset))


def arrow_mask(start: Cell, end: Cell) -> np.ndarray:
    """Pixels the arrow covers, on a board scaled to 8*CELL. True = covered."""
    side = CELL * 8
    image = QImage(side, side, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    paint_arrow(painter, side, start, end)
    painter.end()
    pixels = np.frombuffer(image.constBits(), np.uint8).reshape(side, image.bytesPerLine() // 4, 4)
    covered = (pixels[:, :side, 3] > 0).astype(np.uint8)
    return cv2.dilate(covered, np.ones((5, 5), np.uint8)).astype(bool)


class _Overlay(QWidget):
    def __init__(self, extra: Qt.WindowType = Qt.WindowType.Widget) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.NoDropShadowWindowHint | extra
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        # macOS hides tool windows of inactive apps, and the browser is active.
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)


class ArrowOverlay(_Overlay):
    """Shows one arrow. Clicks pass straight through it."""

    def __init__(self) -> None:
        super().__init__(Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._cells: Optional[Tuple[Cell, Cell]] = None

    def place(self, area: QRect) -> None:
        self.setGeometry(area)

    def show_arrow(self, start: Cell, end: Cell) -> None:
        self._cells = (start, end)
        self.show()
        self.raise_()
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        if self._cells:
            paint_arrow(QPainter(self), self.width(), *self._cells)


class AreaPicker(_Overlay):
    """Dims one screen and lets the user drag a square around the board."""

    def __init__(self, area: QRect, done: Callable[[Optional[QRectF]], None]) -> None:
        super().__init__()
        self._done, self._from, self._to = done, None, None
        self.setGeometry(area)
        self.setCursor(Qt.CursorShape.CrossCursor)

    def _rect(self) -> QRectF:
        dx, dy = self._to.x() - self._from.x(), self._to.y() - self._from.y()
        side = max(abs(dx), abs(dy))
        corner = self._from + QPointF(math.copysign(side, dx), math.copysign(side, dy))
        return QRectF(self._from, corner).normalized()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._from = self._to = event.position()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._from is not None:
            self._to = event.position()
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._from is None:
            return
        self._to = event.position()
        rect = self._rect().translated(QPointF(self.geometry().topLeft()))
        self._finish(rect if rect.width() >= 120 else None)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self._finish(None)

    def _finish(self, rect: Optional[QRectF]) -> None:
        self.close()
        self._done(rect)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 90))
        painter.setPen(QColor("white"))
        font = painter.font()
        font.setPointSize(18)
        painter.setFont(font)
        painter.drawText(self.rect().adjusted(0, 40, 0, 0),
                         Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                         "Drag from one corner of the board to the opposite corner. Esc cancels.")
        if self._from is not None:
            painter.setPen(QPen(ARROW, 2))
            painter.drawRect(self._rect())
