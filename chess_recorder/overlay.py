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
BLUE = QColor(30, 124, 255)  # Stockfish's move
GOLD = QColor(255, 122, 0)  # a gambit's move
DRAW_MS = 460  # a frame closes around the piece, the arrow grows, the target lights up
FADE_MS = 140
# Sizes are in squares. Nothing is drawn on the piece that moves or the one it takes.
FRAME = 0.055  # the line around the piece's square
ROUND = 0.15  # its corners
GLOW = 0.05  # how far it shines inwards
CORNER = 0.13  # the marks in the corners of the target, without the bend
SHAFT = 0.105
HEAD_WIDTH = 0.33
HEAD_LENGTH = 0.27
TAIL_GAP = 0.56  # from the middle of the piece's square to the arrow
TIP_GAP = 0.32  # and from the arrow to the middle of the target


def _towards(a: QPointF, b: QPointF, distance: float) -> QPointF:
    return a + (b - a) * (distance / math.hypot(b.x() - a.x(), b.y() - a.y()))


def _line(unit: float, start: Cell, end: Cell) -> Tuple[QPointF, QPointF]:
    """Where the arrow begins and where its tip ends up."""
    a = QPointF((start[0] + 0.5) * unit, (start[1] + 0.5) * unit)
    b = QPointF((end[0] + 0.5) * unit, (end[1] + 0.5) * unit)
    dx, dy = abs(end[0] - start[0]), abs(end[1] - start[1])
    slant = math.hypot(dx, dy) / max(dx, dy)  # the edge is further away at an angle
    whole = math.hypot(dx, dy)
    reach = max(whole - TIP_GAP * slant, 0.48 * slant + HEAD_LENGTH)  # the next square is close
    return _towards(a, b, TAIL_GAP * slant * unit), _towards(a, b, reach * unit)


def _stroke(path: QPainterPath, width: float) -> QPainterPath:
    stroker = QPainterPathStroker()
    stroker.setWidth(width)
    stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
    return stroker.createStroke(path)


def _arrow_shape(unit: float, tail: QPointF, tip: QPointF) -> QPainterPath:
    along = _towards(QPointF(0, 0), tip - tail, 1)
    across = QPointF(-along.y(), along.x()) * (HEAD_WIDTH / 2 * unit)
    neck = tip - along * (HEAD_LENGTH * unit)
    head = QPainterPath(tip)
    head.lineTo(neck + across)
    head.lineTo(neck + along * (0.05 * unit))
    head.lineTo(neck - across)
    head.closeSubpath()
    head = head.united(_stroke(head, 0.05 * unit))  # softens the corners
    shaft = neck + along * (0.08 * unit)
    if QPointF.dotProduct(shaft - tail, along) <= SHAFT * unit:
        return head  # to the next square: the head alone fills the gap
    path = QPainterPath(tail + along * (SHAFT / 2 * unit))
    path.lineTo(shaft)
    return _stroke(path, SHAFT * unit).united(head).simplified()


def _part(progress: float, begin: float, finish: float) -> float:
    """How far one stage of the animation is, eased, from 0 to 1."""
    t = min(1.0, max(0.0, (progress - begin) / (finish - begin)))
    return t * t * (3 - 2 * t)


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


def _corners(unit: float, cell: Cell, start: Cell, grown: float) -> QPainterPath:
    """Marks in the corners. An arrow that comes in through a corner takes its place."""
    dx, dy = start[0] - cell[0], start[1] - cell[1]
    taken = (1 if dx < 0 else -1, 1 if dy < 0 else -1) if abs(dx) == abs(dy) else None
    box = _square(unit, cell, FRAME / 2 + 0.01)
    bend, arm = ROUND * unit, CORNER * unit * grown
    marks = QPainterPath()
    for x, right in ((box.left(), 1), (box.right(), -1)):
        for y, down in ((box.top(), 1), (box.bottom(), -1)):
            if (right, down) == taken:
                continue
            marks.moveTo(x, y + down * (bend + arm))
            marks.lineTo(x, y + down * bend)
            marks.quadTo(x, y, x + right * bend, y)
            marks.lineTo(x + right * (bend + arm), y)
    return marks


def _shine(painter: QPainter, unit: float, path: QPainterPath, colour: QColor, seen: float) -> None:
    """A line with a soft light around it."""
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for width, strength in ((FRAME + 2 * GLOW, 0.16), (FRAME + GLOW, 0.24), (FRAME, 1.0)):
        light = QColor(colour)
        light.setAlphaF(strength * seen)
        painter.setPen(QPen(light, width * unit, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(path)


def paint_arrow(
    painter: QPainter, side: float, start: Cell, end: Cell, progress: float = 1.0,
    colour: QColor = BLUE,
) -> None:
    unit = side / 8
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    closed, grown, landed = (_part(progress, *stage) for stage in
                             ((0, 0.45), (0.3, 0.85), (0.7, 1)))
    painter.save()
    painter.setClipRect(_square(unit, start, 0))
    _shine(painter, unit, _frame(unit, start, end, closed), colour, min(1.0, closed * 3))
    if landed:
        painter.setClipRect(_square(unit, end, 0))
        _shine(painter, unit, _corners(unit, end, start, landed), colour, landed)
    painter.restore()
    if grown == 0:
        return

    tail, tip = _line(unit, start, end)
    along = _towards(QPointF(0, 0), tip - tail, 1)
    length = QPointF.dotProduct(tip - tail, along)
    begin = min(length, HEAD_LENGTH * unit)  # it starts out as just the head
    now = tail + along * (begin + (length - begin) * grown)
    shape = _arrow_shape(unit, tail, now)
    fade = QLinearGradient(tail, now)  # it grows out of the frame
    edge = QLinearGradient(tail, now)
    far = length > 2 * HEAD_LENGTH * unit
    for at, strength in ((0.0, 0.45 if far else 1.0), (0.5, 0.9 if far else 1.0), (1.0, 1.0)):
        ink, white = QColor(colour), QColor(255, 255, 255)
        ink.setAlphaF(strength)
        white.setAlphaF(0.75 * strength)
        fade.setColorAt(at, ink)
        edge.setColorAt(at, white)
    painter.setOpacity(painter.opacity() * _part(progress, 0.3, 0.5))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(edge)  # a hairline keeps it clear of dark squares
    painter.drawPath(_stroke(shape, 0.036 * unit).subtracted(shape))
    painter.setBrush(fade)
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
    tail, tip = _line(CELL, start, end)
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
            paint_arrow(painter, self.width(), old.start, old.end, drawn, old.colour)
            painter.restore()
        if self.current:
            new = self.current
            paint_arrow(painter, self.width(), new.start, new.end,
                        float(self._motion.currentValue() or 0.0), new.colour)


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
