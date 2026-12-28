"""Transparent windows drawn over the screen: the arrow, the bar and the area picker."""
from __future__ import annotations

import math
from typing import Callable, NamedTuple, Optional, Tuple

import cv2
import numpy as np
from PySide6.QtCore import QEasingCurve, QPointF, QRect, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import (
    QColor, QImage, QPainter, QPainterPath, QPainterPathStroker, QPen,
)
from PySide6.QtWidgets import QWidget

from .vision import CELL

Cell = Tuple[int, int]
BLUE = QColor(61, 134, 238)  # Stockfish's move
GOLD = QColor(245, 138, 44)  # a gambit's move
DRAW_MS = 500  # a frame closes around the piece, the arrow grows, the target lights up
FADE_MS = 160
FRAMED_AT, ARROW_AT = 0.5, 0.25  # when the frame is closed, and when the arrow sets out
# Sizes are in squares. Nothing is drawn on the piece that moves or the one it takes.
FRAME = 0.055  # the line around the piece's square
ROUND = 0.15  # its corners
GLOW = 0.05  # how soft its edges are
TARGET = 0.65  # how strong the frame on the target is
SHAFT = 0.10
HEAD_WIDTH, HEAD_LENGTH = 0.38, 0.31
NOTCH = 0.06  # how far the back of the head is cut in
SOFT = 0.09  # rounds the corners of the arrow
TAIL_GAP, CORNER_GAP = 0.49, 0.44  # from the middle of the piece to its frame
TIP_GAP = 0.36  # from the arrow to the middle of a piece it takes; else it goes all the way


def _towards(a: QPointF, b: QPointF, distance: float) -> QPointF:
    return a + (b - a) * (distance / math.hypot(b.x() - a.x(), b.y() - a.y()))


def _line(unit: float, start: Cell, end: Cell, takes: bool) -> Tuple[QPointF, QPointF]:
    """Where the arrow begins and where its tip ends up."""
    a = QPointF((start[0] + 0.5) * unit, (start[1] + 0.5) * unit)
    b = QPointF((end[0] + 0.5) * unit, (end[1] + 0.5) * unit)
    dx, dy = abs(end[0] - start[0]), abs(end[1] - start[1])
    slant = math.hypot(dx, dy) / max(dx, dy)  # the edge is further away at an angle
    tail = (CORNER_GAP if dx == dy else TAIL_GAP) * slant
    reach = math.hypot(dx, dy)
    if takes:  # a piece on the very next square leaves room for a short head only
        reach = max(reach - TIP_GAP * slant, tail + 0.65 * HEAD_LENGTH)
    return _towards(a, b, tail * unit), _towards(a, b, reach * unit)


def _stroke(path: QPainterPath, width: float) -> QPainterPath:
    stroker = QPainterPathStroker()
    stroker.setWidth(width)
    stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
    return stroker.createStroke(path)


def _arrow_shape(unit: float, tail: QPointF, tip: QPointF) -> QPainterPath:
    along = _towards(QPointF(0, 0), tip - tail, 1)
    across = QPointF(-along.y(), along.x())
    length = QPointF.dotProduct(tip - tail, along) / unit
    head = min(1.0, length / HEAD_LENGTH)  # a short arrow has a small head

    def at(back: float, side: float) -> QPointF:
        return tip - along * (back * unit) + across * (side * unit)

    back, wide = HEAD_LENGTH * head, HEAD_WIDTH / 2 * head - SOFT / 2
    right = [(SOFT / 2, 0.0), (back, wide)]
    if length > HEAD_LENGTH:
        right += [(back - NOTCH, SHAFT / 2 - SOFT / 2), (length, SHAFT / 2 - SOFT / 2)]
    path = QPainterPath(at(*right[0]))
    for point in right[1:]:
        path.lineTo(at(*point))
    for distance, side in reversed(right[1:]):
        path.lineTo(at(distance, -side))
    path.closeSubpath()
    return path.united(_stroke(path, SOFT * unit)).simplified()


def _part(progress: float, begin: float, finish: float) -> float:
    """How far one stage of the animation is, eased, from 0 to 1."""
    t = min(1.0, max(0.0, (progress - begin) / (finish - begin)))
    return t * t * t * (t * (6 * t - 15) + 10)  # no jerk at either end


def _square(unit: float, cell: Cell, inset: float) -> QRectF:
    return QRectF((cell[0] + inset) * unit, (cell[1] + inset) * unit,
                  (1 - 2 * inset) * unit, (1 - 2 * inset) * unit)


def _frame(unit: float, cell: Cell, away_from: Cell, closed: float) -> QPainterPath:
    """The rounded square. It is drawn from behind the piece, both ways round,
    until the ends meet where the arrow starts."""
    ring = QPainterPath()
    inset = FRAME / 2 + 0.01
    ring.addRoundedRect(_square(unit, cell, inset), ROUND * unit, ROUND * unit)
    if closed >= 1:
        return ring
    behind = QPointF((cell[0] + 0.5) * unit, (cell[1] + 0.5) * unit) - QPointF(
        away_from[0] - cell[0], away_from[1] - cell[1]) * unit
    points = [ring.pointAtPercent(i / 120) for i in range(120)]
    first = min(range(120), key=lambda i: (points[i] - behind).manhattanLength())
    reach = round(60 * closed)
    part = QPainterPath(points[(first - reach) % 120])
    for i in range(first - reach + 1, first + reach + 1):
        part.lineTo(points[i % 120])
    return part


def _soft_line(painter: QPainter, unit: float, path: QPainterPath, colour: QColor,
               seen: float = 1.0, filled: bool = False) -> None:
    """A line, or a filled shape, with the same soft edge. Everything is drawn with this."""
    line = 0.0 if filled else FRAME
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for width, strength in ((line + 2 * GLOW, 0.16), (line + GLOW, 0.24), (line, 1.0)):
        light = QColor(colour)
        light.setAlphaF(strength * seen)
        if width:
            painter.setPen(QPen(light, width * unit, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.drawPath(path)
        else:
            painter.fillPath(path, light)


def paint_arrow(
    painter: QPainter, side: float, start: Cell, end: Cell, progress: float = 1.0,
    colour: QColor = BLUE, takes: bool = True, framed: bool = False,
) -> None:
    """The same frame on both squares, lighter on the target, and an arrow between them.
    `takes`: there is a piece on the target. `framed`: the first frame is already there."""
    unit = side / 8
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    closed, grown, landed = (_part(progress, *stage) for stage in
                             ((0, FRAMED_AT), (ARROW_AT, 0.85), (0.55, 1)))
    if framed:
        closed = 1.0
    if landed:
        painter.save()
        painter.setClipRect(_square(unit, end, 0))
        _soft_line(painter, unit, _frame(unit, end, start, 1), colour, TARGET * landed)
        painter.restore()
    if grown:
        tail, tip = _line(unit, start, end, takes)
        along = _towards(QPointF(0, 0), tip - tail, 1)
        length = QPointF.dotProduct(tip - tail, along)
        begin = min(length, HEAD_LENGTH * unit)  # it starts out as just the head
        shape = _arrow_shape(unit, tail, tail + along * (begin + (length - begin) * grown))
        _soft_line(painter, unit, shape, colour, _part(progress, ARROW_AT, 0.5), filled=True)
    painter.save()  # the frame goes over the arrow's end, so that the two are one
    painter.setClipRect(_square(unit, start, 0))
    _soft_line(painter, unit, _frame(unit, start, end, closed), colour, min(1.0, closed * 3))
    painter.restore()


def arrow_mask(start: Cell, end: Cell, takes: bool = True) -> np.ndarray:
    """Pixels the arrow may cover, on a board scaled to 8*CELL. True = covered.

    Includes the whole lane the head passes through while the arrow grows.
    """
    side = CELL * 8
    image = QImage(side, side, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    paint_arrow(painter, side, start, end, takes=takes)
    tail, tip = _line(CELL, start, end, takes)
    lane = QPainterPath(tail)
    lane.lineTo(_towards(tail, tip, max(HEAD_LENGTH * CELL, math.hypot(
        tip.x() - tail.x(), tip.y() - tail.y())) - HEAD_WIDTH / 2 * CELL))
    painter.fillPath(_stroke(lane, (HEAD_WIDTH + 0.12) * CELL), QColor("black"))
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
    colour: QColor
    takes: bool
    framed: bool  # the frame was there already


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

    def show_arrow(self, start: Cell, end: Cell, gambit: bool = False,
                   takes: bool = True) -> None:
        colour, old = GOLD if gambit else BLUE, self.current
        # Another move with the same piece: its frame stays and only the arrow turns.
        framed = (old is not None and (old.start, old.colour) == (start, colour)
                  and (old.framed or float(self._motion.currentValue() or 0.0) >= FRAMED_AT))
        self.fade_out()  # an older arrow melts away while the new one is drawn
        self.current = _Drawn(start, end, colour, takes, framed)
        self._motion.stop()
        self._motion.start()
        if framed:
            self._motion.setCurrentTime(round(ARROW_AT * DRAW_MS))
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
            paint_arrow(painter, self.width(), old.start, old.end, drawn, old.colour,
                        old.takes, old.framed)
            painter.restore()
        if self.current:
            new = self.current
            paint_arrow(painter, self.width(), new.start, new.end,
                        float(self._motion.currentValue() or 0.0), new.colour, new.takes, new.framed)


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
            self.update()  # nothing moves when only the words changed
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
            painter.setPen(QPen(BLUE, 2))
            painter.drawRect(self._rect())
