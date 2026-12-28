"""Transparent windows drawn over the screen: the arrow, the bar and the area picker."""
from __future__ import annotations

import math
from typing import Callable, List, NamedTuple, Optional, Tuple

import cv2
import numpy as np
from PySide6.QtCore import QEasingCurve, QPointF, QRect, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import (
    QColor, QFontMetricsF, QImage, QPainter, QPainterPath, QPainterPathStroker, QPen,
)
from PySide6.QtWidgets import QWidget

from .vision import CELL

Cell = Tuple[int, int]
BLUE = QColor(47, 120, 234)  # Stockfish's move
GOLD = QColor(240, 127, 28)  # a gambit's move
DRAW_MS = 400  # a frame appears around the piece, and the arrow grows out of it
FADE_MS = 160
FRAMED_AT, ARROW_AT = 0.4, 0.2  # when the frame is there, and when the arrow sets out
# Sizes are in squares. Nothing is drawn on the piece that moves or the one it takes.
FRAME = 0.055  # the line around the piece's square
ROUND = 0.15  # its corners
SHAFT = 0.12
HEAD_WIDTH, HEAD_LENGTH = 0.38, 0.31
BEND = 0.2  # the corner in a knight's arrow
NOTCH = 0.06  # how far the back of the head is cut in
SOFT = 0.09  # rounds the corners of the arrow
TAIL_GAP, CORNER_GAP = 0.49, 0.44  # from the middle of the piece to its frame
TIP_GAP = 0.36  # from the arrow to the middle of a piece it takes; else it goes all the way


def _towards(a: QPointF, b: QPointF, distance: float) -> QPointF:
    return a + (b - a) * (distance / math.hypot(b.x() - a.x(), b.y() - a.y()))


def _route(unit: float, start: Cell, end: Cell, takes: bool) -> List[QPointF]:
    """The points the arrow goes through, from the frame to where its tip ends up.
    A knight's arrow goes two squares straight on and then turns the corner."""
    a = QPointF((start[0] + 0.5) * unit, (start[1] + 0.5) * unit)
    b = QPointF((end[0] + 0.5) * unit, (end[1] + 0.5) * unit)
    dx, dy = abs(end[0] - start[0]), abs(end[1] - start[1])
    slant = math.sqrt(2) if dx == dy else 1.0  # the edge is further away at an angle
    tail = (CORNER_GAP if dx == dy else TAIL_GAP) * slant
    if {dx, dy} == {1, 2}:
        corner = QPointF(b.x(), a.y()) if dx > dy else QPointF(a.x(), b.y())
        before, after = _towards(corner, a, BEND * unit), _towards(corner, b, BEND * unit)
        middle = before + after - corner  # of the circle the bend is a quarter of
        turns = [math.pi / 2 * step / 12 for step in range(13)]
        bend = [middle + (corner - after) * math.cos(t) + (corner - before) * math.sin(t)
                for t in turns]
        tip = _towards(b, corner, TIP_GAP * unit) if takes else b
        return [_towards(a, corner, tail * unit), *bend, tip]
    reach = max(dx, dy) * slant
    if takes:  # a piece on the very next square leaves room for a short head only
        reach = max(reach - TIP_GAP * slant, tail + 0.8 * HEAD_LENGTH)
    return [_towards(a, b, tail * unit), _towards(a, b, reach * unit)]


def _first(points: List[QPointF], length: float) -> List[QPointF]:
    """The beginning of a line through these points."""
    passed = points[:1]
    for a, b in zip(points, points[1:]):
        step = math.hypot(b.x() - a.x(), b.y() - a.y())
        if step >= length:
            return passed + [_towards(a, b, length)]
        passed.append(b)
        length -= step
    return passed


def _length(points: List[QPointF]) -> float:
    return sum(math.hypot(b.x() - a.x(), b.y() - a.y()) for a, b in zip(points, points[1:]))


def _through(points: List[QPointF]) -> QPainterPath:
    path = QPainterPath(points[0])
    for point in points[1:]:
        path.lineTo(point)
    return path


def _stroke(path: QPainterPath, width: float) -> QPainterPath:
    stroker = QPainterPathStroker()
    stroker.setWidth(width)
    stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
    return stroker.createStroke(path)


def _arrow_shape(unit: float, points: List[QPointF]) -> QPainterPath:
    length, tip = _length(points), points[-1]
    size = min(1.0, length / (HEAD_LENGTH * unit))  # a short arrow has a small head
    neck = _first(points, max(0.0, length - HEAD_LENGTH * unit))[-1]
    along = _towards(QPointF(0, 0), tip - neck, unit)  # so the head turns with the bend
    across = QPointF(-along.y(), along.x())
    back, wide = tip - along * (HEAD_LENGTH * size), across * (HEAD_WIDTH / 2 * size - SOFT / 2)
    head = _through([tip - along * (SOFT / 2), back + wide,
                     back + along * (NOTCH * size), back - wide])
    head.closeSubpath()
    shape = head.united(_stroke(head, SOFT * unit))
    if size == 1.0:
        shaft = _first(points, length - (HEAD_LENGTH - NOTCH) * unit)
        shape = shape.united(_stroke(_through(shaft), SHAFT * unit))
    return shape


def _part(progress: float, begin: float, finish: float) -> float:
    """How far one stage of the animation is, eased, from 0 to 1."""
    t = min(1.0, max(0.0, (progress - begin) / (finish - begin)))
    return t * t * t * (t * (6 * t - 15) + 10)  # no jerk at either end


def _square(unit: float, cell: Cell, inset: float) -> QRectF:
    return QRectF((cell[0] + inset) * unit, (cell[1] + inset) * unit,
                  (1 - 2 * inset) * unit, (1 - 2 * inset) * unit)


def paint_arrow(
    painter: QPainter, side: float, start: Cell, end: Cell, progress: float = 1.0,
    colour: QColor = BLUE, takes: bool = True, framed: bool = False,
) -> None:
    """A frame around the piece and an arrow out of it, in one flat colour.
    `takes`: there is a piece on the target. `framed`: the frame is already there."""
    unit = side / 8
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    seen = painter.opacity()
    grown = _part(progress, ARROW_AT, 1)
    if grown:
        route = _route(unit, start, end, takes)
        length = _length(route)
        begin = min(length, HEAD_LENGTH * unit)  # it starts out as just the head
        painter.setOpacity(seen * _part(progress, ARROW_AT, 0.5))
        painter.fillPath(_arrow_shape(unit, _first(route, begin + (length - begin) * grown)), colour)
    painter.setOpacity(seen * (1.0 if framed else _part(progress, 0, FRAMED_AT)))
    painter.setPen(QPen(colour, FRAME * unit))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(_square(unit, start, FRAME / 2 + 0.01), ROUND * unit, ROUND * unit)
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
    route = _route(CELL, start, end, takes)
    lane = _first(route, max(HEAD_LENGTH * CELL, _length(route)) - HEAD_WIDTH / 2 * CELL)
    painter.fillPath(_stroke(_through(lane), (HEAD_WIDTH + 0.12) * CELL), QColor("black"))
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

    def fade_out(self, at_once: bool = False) -> None:
        if self.current is None:
            return
        self._leaving = (self.current, float(self._motion.currentValue() or 0.0))
        self.current = None
        if at_once:
            self._motion.stop()
            self._gone()
            return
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
        label = self._label.replace("1/2-1/2", "½")
        wide = QFontMetricsF(font).horizontalAdvance(label)
        if wide > self.WIDTH - 2:  # a long score gets smaller letters
            font.setPixelSize(int(10 * (self.WIDTH - 2) / wide))
        painter.setFont(font)
        ahead = self._target >= 0.5  # the score stands at the leader's end
        painter.setPen(theirs if ahead else mine)
        painter.drawText(area.adjusted(-4, 6, 4, -6),
                         Qt.AlignmentFlag.AlignHCenter
                         | (Qt.AlignmentFlag.AlignBottom if ahead else Qt.AlignmentFlag.AlignTop),
                         label)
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
        painter.fillRect(self.rect(), QColor(0, 0, 0, 140))  # the words are readable on a white page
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
