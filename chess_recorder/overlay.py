"""Transparent windows drawn over the screen: the arrow, the bar and the area picker."""
from __future__ import annotations

import math
from typing import Callable, NamedTuple, Optional, Tuple

import cv2
import numpy as np
from PySide6.QtCore import QEasingCurve, QPointF, QRect, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import (
    QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPainterPathStroker, QPen,
)
from PySide6.QtWidgets import QWidget

from .vision import CELL

Cell = Tuple[int, int]
BLUE = (QColor(76, 194, 255), QColor(37, 120, 255))  # Stockfish's move, tail to tip
GOLD = (QColor(255, 196, 61), QColor(247, 103, 7))  # a gambit's move
DRAW_MS = 420  # the piece lights up, then the arrow grows out of it
FADE_MS = 130
HEAD_WIDTH = 0.50  # in squares, as are the other sizes
HEAD_LENGTH = 0.40
SHAFT_WIDTH = 0.17
TAIL_GAP = 0.30  # leaves the piece itself visible


def _route(unit: float, start: Cell, end: Cell) -> QPainterPath:
    """Centre line of the arrow. Knights turn a corner, like their move."""
    a = QPointF((start[0] + 0.5) * unit, (start[1] + 0.5) * unit)
    b = QPointF((end[0] + 0.5) * unit, (end[1] + 0.5) * unit)
    dx, dy = end[0] - start[0], end[1] - start[1]
    path = QPainterPath()
    if {abs(dx), abs(dy)} == {1, 2}:
        corner = QPointF(a.x(), b.y()) if abs(dy) == 2 else QPointF(b.x(), a.y())
        path.moveTo(_towards(a, corner, TAIL_GAP * unit))
        path.lineTo(_towards(corner, a, 0.22 * unit))
        path.quadTo(corner, _towards(corner, b, 0.22 * unit))
        path.lineTo(b)
    else:
        path.moveTo(_towards(a, b, TAIL_GAP * unit))
        path.lineTo(b)
    return path


def _towards(a: QPointF, b: QPointF, distance: float) -> QPointF:
    return a + (b - a) * (distance / math.hypot(b.x() - a.x(), b.y() - a.y()))


def _stroke(path: QPainterPath, width: float, round_ends: bool = True) -> QPainterPath:
    stroker = QPainterPathStroker()
    stroker.setWidth(width)
    stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    stroker.setCapStyle(Qt.PenCapStyle.RoundCap if round_ends else Qt.PenCapStyle.FlatCap)
    return stroker.createStroke(path)


def _arrow_shape(unit: float, start: Cell, end: Cell, progress: float) -> QPainterPath:
    route = _route(unit, start, end)
    total = route.length()
    tip_at = max(HEAD_LENGTH * unit * 1.05, total * progress)
    neck_at = tip_at - HEAD_LENGTH * unit
    shaft = QPainterPath(route.pointAtPercent(0))
    for step in range(1, 33):
        shaft.lineTo(route.pointAtPercent(route.percentAtLength((neck_at + 0.08 * unit) * step / 32)))
    tip = route.pointAtPercent(route.percentAtLength(tip_at))
    neck = route.pointAtPercent(route.percentAtLength(neck_at))
    along = _towards(QPointF(0, 0), tip - neck, 1)
    across = QPointF(-along.y(), along.x()) * (HEAD_WIDTH / 2 * unit)
    head = QPainterPath(tip)
    head.lineTo(neck + across)
    head.lineTo(neck + along * (0.07 * unit))
    head.lineTo(neck - across)
    head.closeSubpath()
    head = head.united(_stroke(head, 0.05 * unit))  # softens the corners
    return _stroke(shaft, SHAFT_WIDTH * unit).united(head).simplified()


def _part(progress: float, begin: float, finish: float) -> float:
    """How far one stage of the animation is, eased, from 0 to 1."""
    t = min(1.0, max(0.0, (progress - begin) / (finish - begin)))
    return t * t * (3 - 2 * t)


def _frame(painter: QPainter, unit: float, cell: Cell, colour: QColor, strength: float,
           glow: bool) -> None:
    """A rounded frame just inside a square. Leaves the middle, and the piece, clear."""
    painter.setBrush(Qt.BrushStyle.NoBrush)
    lines = [(0.085, QColor(255, 255, 255), 150), (0.045, colour, 255)]
    if glow:
        lines = [(0.26, colour, 34), (0.19, colour, 50), (0.13, colour, 80)] + lines
    for width, ink, alpha in lines:
        inset = unit * max(0.055, width / 2)
        area = QRectF(cell[0] * unit + inset, cell[1] * unit + inset,
                      unit - 2 * inset, unit - 2 * inset)
        ink = QColor(ink)
        ink.setAlphaF(alpha / 255 * strength)
        painter.setPen(QPen(ink, unit * width))
        painter.drawRoundedRect(area, unit * 0.12, unit * 0.12)


def paint_arrow(
    painter: QPainter, side: float, start: Cell, end: Cell, progress: float = 1.0,
    colours: Tuple[QColor, QColor] = BLUE,
) -> None:
    unit = side / 8
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    _frame(painter, unit, start, colours[0], _part(progress, 0, 0.35), glow=True)
    _frame(painter, unit, end, colours[1], _part(progress, 0.7, 1), glow=False)
    grown = _part(progress, 0.25, 0.95)
    if grown == 0:
        return

    # The arrow. Everything is drawn at once so that it can fade in as a whole.
    painter.setOpacity(painter.opacity() * _part(progress, 0.25, 0.45))
    shape = _arrow_shape(unit, start, end, grown)
    painter.setPen(Qt.PenStyle.NoPen)
    for spread, alpha in ((0.13, 16), (0.09, 24), (0.05, 34)):  # soft shadow
        painter.setBrush(QColor(0, 0, 0, alpha))
        painter.drawPath(shape.united(_stroke(shape, spread * unit)).translated(0, unit * 0.025))
    painter.setBrush(QColor(255, 255, 255, 235))
    painter.drawPath(shape.united(_stroke(shape, 0.045 * unit)))
    a = QPointF((start[0] + 0.5) * unit, (start[1] + 0.5) * unit)
    b = QPointF((end[0] + 0.5) * unit, (end[1] + 0.5) * unit)
    fill = QLinearGradient(a, b)
    fill.setColorAt(0, colours[0])
    fill.setColorAt(1, colours[1])
    painter.setBrush(fill)
    painter.drawPath(shape)


def arrow_mask(start: Cell, end: Cell) -> np.ndarray:
    """Pixels the arrow may cover, on a board scaled to 8*CELL. True = covered.

    Includes the whole lane the head passes through while the arrow grows.
    """
    side = CELL * 8
    image = QImage(side, side, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    paint_arrow(painter, side, start, end)
    painter.fillPath(_stroke(_route(CELL, start, end), (HEAD_WIDTH + 0.16) * CELL), QColor("black"))
    painter.end()
    pixels = np.frombuffer(image.constBits(), np.uint8).reshape(side, image.bytesPerLine() // 4, 4)
    covered = (pixels[:, :side, 3] > 0).astype(np.uint8)
    return cv2.dilate(covered, np.ones((3, 3), np.uint8)).astype(bool)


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


class _Glass(_Overlay):
    """An overlay that never takes focus. Clicks pass straight through it.

    It stays on screen and just paints nothing when it has nothing to show.
    Showing or raising a window can pull the whole app to the front on a Mac,
    and then the browser needs an extra click.
    """

    def __init__(self) -> None:
        super().__init__(Qt.WindowType.WindowTransparentForInput
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._motion = QVariantAnimation(self)
        self._motion.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._motion.valueChanged.connect(lambda _value: self.update())


class _Drawn(NamedTuple):
    start: Cell
    end: Cell
    colours: Tuple[QColor, QColor]


class ArrowOverlay(_Glass):
    def __init__(self) -> None:
        super().__init__()
        self.current: Optional[_Drawn] = None
        self._leaving: Optional[Tuple[_Drawn, float]] = None  # and how much was drawn
        self._motion.setDuration(DRAW_MS)
        self._motion.setEasingCurve(QEasingCurve.Type.Linear)  # the stages ease themselves
        self._motion.setStartValue(0.0)
        self._motion.setEndValue(1.0)
        self._fade = QVariantAnimation(self)
        self._fade.setDuration(FADE_MS)
        self._fade.setStartValue(1.0)
        self._fade.setEndValue(0.0)
        self._fade.valueChanged.connect(lambda _value: self.update())
        self._fade.finished.connect(self._gone)

    def show_arrow(self, start: Cell, end: Cell, gambit: bool = False) -> None:
        self.fade_out()  # an older arrow melts away while the new one is drawn
        self.current = _Drawn(start, end, GOLD if gambit else BLUE)
        self._motion.stop()
        self._motion.start()
        if not self.isVisible():
            self.show()

    def fade_out(self) -> None:
        if self.current is None:
            return
        self._leaving = (self.current, float(self._motion.currentValue() or 0.0))
        self.current = None
        self._motion.stop()
        self._fade.stop()
        self._fade.start()

    def _gone(self) -> None:
        self._leaving = None
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        if self._leaving:
            old, drawn = self._leaving
            painter.save()
            painter.setOpacity(float(self._fade.currentValue()))
            paint_arrow(painter, self.width(), old.start, old.end, drawn, old.colours)
            painter.restore()
        if self.current:
            new = self.current
            paint_arrow(painter, self.width(), new.start, new.end,
                        float(self._motion.currentValue() or 0.0), new.colours)


class EvalBar(_Glass):
    """Who is winning. Your colour fills up from the bottom."""

    WIDTH, GAP = 22, 8

    def __init__(self) -> None:
        super().__init__()
        self._label, self._bottom, self._target = "", True, 0.5
        self._on = False
        self._motion.setDuration(450)
        self._motion.setStartValue(0.5)
        self._motion.setEndValue(0.5)

    def place(self, board: QRect, screen: QRect) -> None:
        left = board.left() - self.GAP - self.WIDTH
        fits = left >= screen.left()
        self.setGeometry(left if fits else board.right() + self.GAP, board.top(),
                         self.WIDTH, board.height())

    def show_share(self, share: float, label: str, bottom_is_white: bool) -> None:
        if (share, label, bottom_is_white) != (self._target, self._label, self._bottom):
            now = float(self._motion.currentValue())
            self._label, self._bottom, self._target = label, bottom_is_white, share
            self._motion.stop()
            self._motion.setStartValue(now)
            self._motion.setEndValue(share)
            self._motion.start()
        if not self._on:
            self._on = True
            self.update()
        if not self.isVisible():
            self.show()

    def clear(self) -> None:
        self._on = False
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        if not self._on:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        outline = QPainterPath()
        outline.addRoundedRect(area, 6, 6)
        painter.setClipPath(outline)
        white, black = QColor("#f7f7f5"), QColor("#35332f")
        mine, theirs = (white, black) if self._bottom else (black, white)
        # A sliver of the losing side always stays, unless it is mate or over.
        share = float(self._motion.currentValue())
        if 0 < self._target < 1:
            share = min(0.96, max(0.04, share))
        edge = area.height() * (1 - share)
        painter.fillRect(area, theirs)
        painter.fillRect(QRectF(area.x(), area.y() + edge, area.width(), area.height()), mine)
        painter.fillRect(QRectF(area.x(), area.center().y() - 0.5, area.width(), 1),
                         QColor(128, 128, 128, 130))
        font = painter.font()
        font.setPixelSize(10)
        font.setBold(True)
        painter.setFont(font)
        ahead = self._target >= 0.5  # the score stands at the leader's end
        painter.setPen(theirs if ahead else mine)
        painter.drawText(area.adjusted(-4, 6, 4, -6),
                         Qt.AlignmentFlag.AlignHCenter
                         | (Qt.AlignmentFlag.AlignBottom if ahead else Qt.AlignmentFlag.AlignTop),
                         self._label)
        painter.setClipping(False)
        painter.setPen(QPen(QColor(140, 140, 140, 150), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(outline)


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
            painter.setPen(QPen(BLUE[1], 2))
            painter.drawRect(self._rect())
