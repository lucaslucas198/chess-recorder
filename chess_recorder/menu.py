"""The menu screen: a knight, a Start button, and the way into the main window.

It paints everything itself. On the way out, squares sweep over it from the
button, and it shrinks into the place of the main window.
"""
from __future__ import annotations

import math
from typing import Callable, Optional

import chess
import chess.svg
from PySide6.QtCore import QByteArray, QElapsedTimer, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QWidget

from .logo import corner_marks
from .overlay import BLUE, _part

CARD = QSize(420, 500)
EDGE = 24  # room for the shadow around the card
TILE = 42  # squares of the board in the background
FRAME_MS = 16
ENTER_MS, LEAVE_MS, LINGER_MS = 900, 850, 260
DARK = QColor("#1d1f23")  # the main window's colour
START = QRectF(110, 366, 200, 50)
CLOSE = QRectF(CARD.width() - 42, 12, 30, 30)
MODIFIERS = (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier
             | Qt.KeyboardModifier.AltModifier)
QUIET_KEYS = (Qt.Key.Key_Shift, Qt.Key.Key_Control, Qt.Key.Key_Meta, Qt.Key.Key_Alt,
              Qt.Key.Key_CapsLock, Qt.Key.Key_Tab)


def _spring(t: float) -> float:
    """From 0 to 1, a little too far, and back."""
    return 1 + 2.4 * (t - 1) ** 3 + 1.4 * (t - 1) ** 2 if t < 1 else 1.0


def _rim(box: QRectF) -> QLinearGradient:
    """Light along the edge of a piece of glass, most of it at the top."""
    light = QLinearGradient(box.topLeft(), box.bottomLeft())
    for where, strength in ((0, 120), (0.35, 26), (1, 52)):
        light.setColorAt(where, QColor(255, 255, 255, strength))
    return light


def _clear(colour: QColor, strength: float) -> QColor:
    faint = QColor(colour)
    faint.setAlphaF(max(0.0, min(1.0, strength)))
    return faint


class Menu(QWidget):
    def __init__(self, goal: Callable[[], QRect], entered: Callable[[], None]) -> None:
        """`goal` tells where the main window will be, `entered` opens it."""
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("Chess Recorder")
        self.setFixedSize(CARD.width() + 2 * EDGE, CARD.height() + 2 * EDGE)
        self.setMouseTracking(True)
        self._goal, self._entered = goal, entered
        self._knight = QSvgRenderer(QByteArray(
            chess.svg.piece(chess.Piece(chess.KNIGHT, chess.WHITE)).encode()))
        self._clock = QElapsedTimer()
        self._left_at = -1  # when Start was pressed
        self._from = self._to = QPoint()
        self._shape = QRectF(0, 0, CARD.width(), CARD.height())
        self._last = QSize(CARD)
        self._over = self._held = self._over_close = False
        self._warm = 0.0  # the button under the mouse, 0 to 1
        self._rest: Optional[QPixmap] = None  # the empty card with its shadow
        self._frames = QTimer(self)
        self._frames.setTimerType(Qt.TimerType.PreciseTimer)
        self._frames.timeout.connect(self._step)

    # -------------------------------------------------------------- coming and going

    def begin(self) -> None:
        room = self.screen().availableGeometry()
        self.move(room.center() - self.rect().center())
        self._clock.start()
        self.show()
        self.raise_()
        self.activateWindow()
        self._frames.start(FRAME_MS)

    @property
    def leaving(self) -> bool:
        return self._left_at >= 0

    def enter(self) -> None:
        if self.leaving:
            return
        goal = self._goal()
        self._from, self._to = self.pos(), goal.topLeft() - QPoint(EDGE, EDGE)
        self._last = goal.size()
        self._left_at = self._clock.elapsed()
        self.setCursor(Qt.CursorShape.ArrowCursor)

    def _gone(self) -> float:
        """How far the way out is, from 0 to 1."""
        if not self.leaving:
            return 0.0
        return min(1.0, (self._clock.elapsed() - self._left_at) / LEAVE_MS)

    def _step(self) -> None:
        self._warm += ((1.0 if self._over else 0.0) - self._warm) * 0.2
        gone = self._gone()
        if gone >= 1:
            self._frames.stop()
            self._entered()
            QTimer.singleShot(LINGER_MS, self.close)  # the window fades in over the empty card
        if self.leaving:
            way = _part(gone, 0.35, 1)
            self.move(self._from + (self._to - self._from) * way)
            self._shape = QRectF(0, 0, CARD.width() + (self._last.width() - CARD.width()) * way,
                                 CARD.height() + (self._last.height() - CARD.height()) * way)
        self.update()

    # -------------------------------------------------------------- mouse and keys

    @staticmethod
    def _at(event) -> QPointF:
        return event.position() - QPointF(EDGE, EDGE)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self.leaving:
            return
        self._over = START.contains(self._at(event))
        self._over_close = CLOSE.contains(self._at(event))
        self.setCursor(Qt.CursorShape.PointingHandCursor if self._over or self._over_close
                       else Qt.CursorShape.ArrowCursor)

    def leaveEvent(self, _event) -> None:  # noqa: N802
        self._over = self._over_close = False

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or self.leaving:
            return
        if START.contains(self._at(event)):
            self._held = True
        elif not CLOSE.contains(self._at(event)) and self.windowHandle():
            self.windowHandle().startSystemMove()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        held, self._held = self._held, False
        if held and START.contains(self._at(event)):
            self.enter()
        elif not held and CLOSE.contains(self._at(event)) and not self.leaving:
            self._quit()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self._quit()
        elif event.key() not in QUIET_KEYS and not event.modifiers() & MODIFIERS:
            self.enter()

    def _quit(self) -> None:
        if not self.leaving:
            self.close()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._frames.stop()
        event.accept()
        if self._gone() < 1:
            QApplication.quit()

    # -------------------------------------------------------------- painting

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.translate(EDGE, EDGE)
        self.paint(painter, self._clock.elapsed() if self._clock.isValid() else 0, self._gone())

    def paint(self, painter: QPainter, now: float, gone: float) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        come = min(1.0, now / ENTER_MS)
        appear = _part(come, 0, 0.3)
        painter.setOpacity(appear)
        round_ = 22 - 12 * _part(gone, 0.35, 1)
        card = QPainterPath()
        card.addRoundedRect(self._shape, round_, round_)
        if appear < 1 or self.leaving or gone:
            self._ground(painter, card)
        else:  # at rest it is always the same
            painter.drawPixmap(QPointF(-EDGE, -EDGE), self._resting(painter, card))
        painter.save()
        painter.setClipPath(card)
        if gone < 0.55:
            self._board(painter, now / 1000)
            self._hero(painter, now / 1000, come)
            self._words(painter, now / 1000, come)
            self._buttons(painter, now / 1000, come)
        if gone:
            self._sweep(painter, gone)
        painter.restore()
        painter.setPen(QPen(_rim(self._shape), 1.2))  # like glass
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(card)

    @staticmethod
    def _ground(painter: QPainter, card: QPainterPath) -> None:
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for width in range(2, 2 * EDGE, 6):  # the shadow
            painter.setPen(QPen(QColor(0, 0, 0, 11), width))
            painter.drawPath(card.translated(0, 3))
        painter.fillPath(card, DARK)

    def _resting(self, painter: QPainter, card: QPainterPath) -> QPixmap:
        sharp = painter.device().devicePixelRatioF()
        if self._rest is None or self._rest.devicePixelRatioF() != sharp:
            self._rest = QPixmap(round(self.width() * sharp), round(self.height() * sharp))
            self._rest.setDevicePixelRatio(sharp)
            self._rest.fill(Qt.GlobalColor.transparent)
            inner = QPainter(self._rest)
            inner.setRenderHint(QPainter.RenderHint.Antialiasing)
            inner.translate(EDGE, EDGE)
            self._ground(inner, card)
            inner.end()
        return self._rest

    def _board(self, painter: QPainter, seconds: float) -> None:
        """A tilted board that drifts by, with a light running over it."""
        painter.save()
        painter.translate(CARD.width() / 2, CARD.height() * 0.36)
        painter.rotate(-18)
        drift = seconds * 7 % (2 * TILE)
        painter.setPen(Qt.PenStyle.NoPen)
        first = math.floor(seconds * 7 / (2 * TILE)) * 2  # the same square keeps its light
        for row in range(-8, 9):
            for column in range(-9, 8):
                if (row + column) % 2:
                    continue
                x, y = column * TILE + drift, row * TILE
                middle = math.hypot(x + TILE / 2, y + TILE / 2) / 290
                if middle >= 1:
                    continue
                wave = math.sin((column - first) * 0.55 + row * 0.8 - seconds * 1.3)
                light = 0.045 + 0.075 * max(0.0, wave) ** 3
                painter.fillRect(QRectF(x, y, TILE, TILE),
                                 _clear(QColor(150, 185, 255), light * (1 - middle ** 2)))
        painter.restore()

    def _hero(self, painter: QPainter, seconds: float, come: float) -> None:
        middle = QPointF(CARD.width() / 2, 142)
        breath = math.sin(seconds * 2.1)
        glow = QRadialGradient(middle, 135)
        glow.setColorAt(0, _clear(BLUE, 0.42 + 0.07 * breath))
        glow.setColorAt(0.55, _clear(BLUE, 0.12))
        glow.setColorAt(1, _clear(BLUE, 0))
        painter.fillRect(QRectF(middle.x() - 135, middle.y() - 135, 270, 270), glow)
        landed = _spring(min(1.0, max(0.0, (come - 0.1) / 0.6)))
        size = 146 * (0.55 + 0.45 * landed)
        lift = -60 * (1 - landed) - 5 * breath * _part(come, 0.6, 1)
        shade = QRadialGradient(QPointF(0, 0), 1)
        shade.setColorAt(0, QColor(0, 0, 0, 120))
        shade.setColorAt(1, QColor(0, 0, 0, 0))
        painter.save()  # its shadow stays on the ground
        painter.translate(middle.x(), middle.y() + 66)
        painter.scale(62 + 0.3 * lift, 9)
        painter.fillRect(QRectF(-1, -1, 2, 2), shade)
        painter.restore()
        found = _spring(min(1.0, max(0.0, (come - 0.35) / 0.55)))  # they close in on it
        reach = 92 + 46 * (1 - found) + 2.5 * breath * _part(come, 0.8, 1)
        painter.save()
        painter.setOpacity(painter.opacity() * _part(come, 0.35, 0.65))
        painter.setPen(QPen(BLUE.lighter(125), 9, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(corner_marks(QRectF(middle.x() - reach, middle.y() - reach,
                                             2 * reach, 2 * reach), 24, 17))
        painter.restore()
        painter.save()
        painter.setOpacity(painter.opacity() * _part(come, 0.1, 0.35))
        self._knight.render(painter, QRectF(middle.x() - size / 2, middle.y() - size / 2 + lift,
                                            size, size))
        painter.restore()

    def _words(self, painter: QPainter, seconds: float, come: float) -> None:
        def line(text: str, top: float, size: int, colour: QColor, weight, begin: float) -> None:
            seen = _part(come, begin, begin + 0.4)
            font = QFont()
            font.setPixelSize(size)
            font.setWeight(weight)
            painter.save()
            painter.setFont(font)
            painter.setOpacity(painter.opacity() * seen)
            painter.setPen(colour)
            painter.drawText(QRectF(0, top + 14 * (1 - seen), CARD.width(), size * 1.5),
                             Qt.AlignmentFlag.AlignCenter, text)
            painter.restore()

        line("Chess Recorder", 252, 34, QColor("#ffffff"), QFont.Weight.Black, 0.3)
        line("Your best move, right on the board", 306, 14, QColor("#a3abb4"),
             QFont.Weight.Normal, 0.4)
        pulse = 0.72 + 0.28 * math.sin(seconds * 2.6)
        line("or press any key", 430, 12, _clear(QColor("#a3abb4"), pulse),
             QFont.Weight.Normal, 0.6)

    def _buttons(self, painter: QPainter, seconds: float, come: float) -> None:
        landed = _spring(min(1.0, max(0.0, (come - 0.45) / 0.55)))
        painter.save()
        painter.setOpacity(painter.opacity() * _part(come, 0.45, 0.7))
        painter.translate(START.center())
        size = (0.8 + 0.2 * landed) * (0.96 if self._held else 1 + 0.03 * self._warm)
        painter.scale(size, size)
        box = QRectF(-START.width() / 2, -START.height() / 2, START.width(), START.height())
        painter.setPen(Qt.PenStyle.NoPen)
        ring = seconds / 2.2 % 1  # a ring that leaves the button now and then
        painter.setBrush(_clear(BLUE, 0.30 * (1 - ring) ** 2))
        out = 13 * ring
        painter.drawRoundedRect(box.adjusted(-out, -out, out, out), 25 + out, 25 + out)
        fill = QLinearGradient(box.topLeft(), box.bottomLeft())
        fill.setColorAt(0, QColor("#4b97ff"))
        fill.setColorAt(1, QColor("#1668f0"))
        pill = QPainterPath()
        pill.addRoundedRect(box, 25, 25)
        painter.fillPath(pill, fill)
        painter.fillPath(pill, QColor(255, 255, 255, round(26 * self._warm)))
        painter.setClipPath(pill, Qt.ClipOperation.IntersectClip)
        at = (seconds / 3.2 % 1) * 2.4 - 0.7  # a shine runs over it
        shine = QLinearGradient(box.left() + at * box.width() - 35, 0,
                                box.left() + at * box.width() + 35, 18)
        for where, light in ((0, 0), (0.5, 70), (1, 0)):
            shine.setColorAt(where, QColor(255, 255, 255, light))
        painter.fillRect(box, shine)
        gloss = QLinearGradient(0, box.top(), 0, box.center().y())
        gloss.setColorAt(0, QColor(255, 255, 255, 70))
        gloss.setColorAt(1, QColor(255, 255, 255, 0))
        painter.fillRect(QRectF(box.left(), box.top(), box.width(), box.height() / 2), gloss)
        painter.setPen(QPen(_rim(box), 1.6))
        painter.drawRoundedRect(box.adjusted(0.8, 0.8, -0.8, -0.8), 24.2, 24.2)
        font = QFont()
        font.setPixelSize(18)
        font.setWeight(QFont.Weight.Bold)
        painter.setFont(font)
        painter.setPen(QColor("white"))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, "Start")
        painter.restore()
        painter.setPen(QPen(QColor("#f1f3f5" if self._over_close else "#6d757f"), 1.8,
                            Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        cross = CLOSE.adjusted(10, 10, -10, -10)
        painter.drawLine(cross.topLeft(), cross.bottomRight())
        painter.drawLine(cross.topRight(), cross.bottomLeft())

    def _sweep(self, painter: QPainter, gone: float) -> None:
        """Squares pop up from the button outwards: blue first, then the window's colour."""
        source = START.center()
        far = math.hypot(CARD.width() / 2, source.y())
        painter.setPen(Qt.PenStyle.NoPen)
        for row in range(math.ceil(CARD.height() / TILE)):
            for column in range(math.ceil(CARD.width() / TILE)):
                middle = QPointF((column + 0.5) * TILE, (row + 0.5) * TILE)
                away = math.hypot(middle.x() - source.x(), middle.y() - source.y()) / far
                begin = 0.32 * away + (0.05 if (row + column) % 2 else 0.0)
                grown = _part(gone, begin, begin + 0.16)
                if not grown:
                    continue
                cool = _part(gone, begin + 0.10, begin + 0.36)
                light = BLUE.lighter(118) if (row + column) % 2 else BLUE
                colour = QColor(*(round(a + (b - a) * cool) for a, b in
                                  zip(light.getRgb()[:3], DARK.getRgb()[:3])))
                half = TILE / 2 * grown + 0.6
                painter.fillRect(QRectF(middle.x() - half, middle.y() - half, 2 * half, 2 * half),
                                 colour)
