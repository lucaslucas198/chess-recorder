"""What happens on the board when a game ends: confetti, or a king that falls over."""
from __future__ import annotations

import math
import random
from typing import List, NamedTuple, Optional

import chess
import chess.svg
from PySide6.QtCore import QByteArray, QEasingCurve, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtSvg import QSvgRenderer

from .overlay import _Glass, _part

LENGTH_MS = 3200
PAPERS = ("#2578ff", "#4cc2ff", "#ffc43d", "#f76b07", "#3fb950", "#ffffff", "#f0605a")


class _Paper(NamedTuple):
    x: float
    sideways: float
    up: float
    size: float
    turn: float
    colour: QColor


def _confetti() -> List[_Paper]:
    dice = random.Random()
    papers = []
    for i in range(150):
        left = i % 2 == 0  # shot from both lower corners
        speed = dice.uniform(0.05, 1.6)
        papers.append(_Paper(0.0 if left else 1.0, speed * (0.75 if left else -0.75),
                             dice.uniform(1.0, 1.9), dice.uniform(0.010, 0.020),
                             dice.uniform(-9, 9), QColor(dice.choice(PAPERS))))
    return papers


class ResultEffect(_Glass):
    """Plays once over the board, then leaves nothing behind."""

    def __init__(self) -> None:
        super().__init__()
        self._won: Optional[bool] = None
        self._papers: List[_Paper] = []
        self._king = QSvgRenderer()
        self._motion.setDuration(LENGTH_MS)
        self._motion.setEasingCurve(QEasingCurve.Type.Linear)
        self._motion.setStartValue(0.0)
        self._motion.setEndValue(1.0)
        self._motion.finished.connect(self.update)

    @property
    def playing(self) -> bool:
        return self._motion.state() == self._motion.State.Running

    def play(self, won: Optional[bool], bottom: chess.Color) -> None:
        self._won, self._papers = won, _confetti() if won else []
        king = chess.svg.piece(chess.Piece(chess.KING, bottom))
        self._king.load(QByteArray(king.encode()))
        self._motion.stop()
        self._motion.start()
        if not self.isVisible():
            self.show()

    def stop(self) -> None:
        self._motion.stop()
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        if not self.playing:
            return
        painter = QPainter(self)
        paint_result(painter, self.width(), self._won, float(self._motion.currentValue() or 0.0),
                     self._papers, self._king)


def paint_result(painter: QPainter, side: float, won: Optional[bool], t: float,
                 papers: List[_Paper], king: QSvgRenderer) -> None:
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    seen = _part(t, 0, 0.07) * (1 - _part(t, 0.88, 1))  # everything comes and goes together
    painter.setOpacity(seen)
    painter.fillRect(QRectF(0, 0, side, side), QColor(14, 16, 20, 110 if won else 165))

    # The king jumps for joy, tips over, or just stands there.
    size, middle = side * 0.30, QPointF(side / 2, side * 0.40)
    painter.save()
    if won:
        hop = abs(math.sin(t * math.pi * 5)) * max(0.0, 1 - t * 1.4) * side * 0.09
        middle -= QPointF(0, hop)
        _glow(painter, middle, size, t)
    grow = _part(t, 0, 0.12)
    foot = middle + QPointF(size * 0.28, size * 0.42)
    fall = min(1.0, max(0.0, (t - 0.16) / 0.20)) if won is False else 0.0
    painter.translate(foot - QPointF(size * 0.70 * fall * fall, 0))  # ends up in the middle
    if won is False:
        angle = 90 * fall * fall  # faster and faster, then one small bounce
        if t > 0.36:
            angle -= 9 * abs(math.sin((t - 0.36) * 28)) * max(0.0, 1 - (t - 0.36) * 7)
        painter.rotate(angle)
    painter.scale(0.6 + 0.4 * grow, 0.6 + 0.4 * grow)
    king.render(painter, QRectF(middle.x() - foot.x() - size / 2, middle.y() - foot.y() - size / 2,
                                size, size))
    painter.restore()

    words = {True: "Victory!", False: "Defeat"}.get(won, "Draw")
    pop = _part(t, 0.05, 0.17)
    font = QFont()
    font.setPixelSize(max(12, round(side * 0.115 * (0.7 + 0.3 * pop))))
    font.setWeight(QFont.Weight.Black)
    outline = QPainterPath()
    outline.addText(0, 0, font, words)
    box = outline.boundingRect()
    outline.translate(side / 2 - box.center().x(), side * 0.70 - box.center().y())
    painter.setOpacity(seen * pop)
    painter.setPen(QPen(QColor(0, 0, 0, 120), side * 0.014, Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.drawPath(outline)
    painter.fillPath(outline, QColor({True: "#ffd257", False: "#c3c9d1"}.get(won, "#ffffff")))

    painter.setOpacity(seen)
    painter.setPen(Qt.PenStyle.NoPen)
    seconds = t * LENGTH_MS / 1000
    for paper in papers:
        slow = (1 - math.exp(-1.6 * seconds)) / 1.6  # air holds paper back
        x = (paper.x + paper.sideways * slow) * side
        y = (1.0 - paper.up * slow + 0.20 * seconds * seconds) * side
        if y > side:
            continue
        painter.save()
        painter.translate(x, y)
        painter.rotate(math.degrees(paper.turn * seconds))
        painter.scale(1, 0.35 + 0.65 * abs(math.cos(paper.turn * seconds)))  # it flutters
        size = paper.size * side
        painter.setBrush(paper.colour)
        painter.drawRoundedRect(QRectF(-size / 2, -size, size, 2 * size), 1, 1)
        painter.restore()


def _glow(painter: QPainter, middle: QPointF, size: float, t: float) -> None:
    painter.save()
    painter.translate(middle)
    painter.rotate(t * 50)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(255, 210, 87, 46))
    for _ in range(12):
        painter.rotate(30)
        ray = QPainterPath(QPointF(0, 0))
        ray.lineTo(size * 1.05, -size * 0.14)
        ray.lineTo(size * 1.05, size * 0.14)
        painter.drawPath(ray)
    painter.restore()
