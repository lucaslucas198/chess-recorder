"""The app's logo: a knight in the corner marks that the app puts around a square.

Everything is drawn here, so it is sharp at every size: the icon in the Dock and
the taskbar, the small one in the menu bar, and the live one that shows the move.
"""
from __future__ import annotations

import sys
from functools import lru_cache
from typing import Optional

import chess
import chess.svg
from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor, QFont, QIcon, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
    QRadialGradient,
)
from PySide6.QtSvg import QSvgRenderer

from .overlay import BLUE, GOLD

KNIGHT = chess.Piece(chess.KNIGHT, chess.WHITE)
WIN, LOSS = QColor("#ffc83d"), QColor("#8a94a1")
SIZES = (16, 24, 32, 48, 64, 128, 256, 512)
LIVE_SIZES = (24, 32, 48, 256)  # a taskbar and the Dock
MARGIN = 0.098 if sys.platform == "darwin" else 0.02  # Mac icons keep an empty edge


def corner_marks(box: QRectF, bend: float, arm: float) -> QPainterPath:
    path = QPainterPath()
    for x, right in ((box.left(), 1), (box.right(), -1)):
        for y, down in ((box.top(), 1), (box.bottom(), -1)):
            path.moveTo(x, y + down * (bend + arm))
            path.lineTo(x, y + down * bend)
            path.quadTo(x, y, x + right * bend, y)
            path.lineTo(x + right * (bend + arm), y)
    return path


def paint_logo(painter: QPainter, area: QRectF, piece: chess.Piece = KNIGHT, square: str = "",
               colour: QColor = BLUE, margin: float = MARGIN, turn: float = 0.0) -> None:
    """`margin` is the empty edge that a Mac icon has. `square` turns it into the live icon."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(area.topLeft())
    painter.scale(area.width(), area.width())
    tile = QRectF(margin, margin, 1 - 2 * margin, 1 - 2 * margin)
    pixels = painter.deviceTransform().m11()  # what it really gets on the screen
    unit, small, tiny = tile.width(), pixels < 56, pixels < 28
    painter.translate(tile.topLeft())
    painter.scale(unit, unit)
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(0, 0, 1, 1), 0.225, 0.225)
    painter.setClipPath(shape)
    back = QLinearGradient(0, 0, 0, 1)
    bright = piece.color == chess.BLACK  # a black piece would vanish on the dark tile
    back.setColorAt(0, colour.lighter(150) if bright else QColor("#2b3240"))
    back.setColorAt(1, colour if bright else QColor("#12151b"))
    painter.fillRect(QRectF(0, 0, 1, 1), back)
    if not small:  # a hint of a board
        for row in range(4):
            for column in range(4):
                if (row + column) % 2 == 0:
                    painter.fillRect(QRectF(column / 4, row / 4, 0.25, 0.25),
                                     QColor(170, 200, 255, 15))
    glow = QRadialGradient(QPointF(0.5, 0.52), 0.52)
    for at, strength in ((0, 0.75), (0.5, 0.32), (1, 0)):
        light = colour.lighter(170) if bright else QColor(colour)
        light.setAlphaF(strength)
        glow.setColorAt(at, light)
    painter.fillRect(QRectF(0, 0, 1, 1), glow)

    if tiny:  # nobody could read it
        square = ""
    lift = 0.09 if square else 0.0
    inset = 0.13 if small else 0.145
    line = 0.085 if small else 0.052
    if not (tiny or small and square):
        painter.setPen(QPen(QColor("white") if bright else colour.lighter(125), line,
                            Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                            Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(corner_marks(QRectF(inset, inset, 1 - 2 * inset, 1 - 2 * inset), 0.10, 0.07))
    if square:
        size = 0.86 if small else 0.64
    else:
        size = 1.0 if tiny else 0.76 if small else 0.70
    painter.save()
    painter.translate(0.5, 0.5 - lift)
    painter.rotate(turn)
    drawing = QSvgRenderer(QByteArray(chess.svg.piece(piece).encode()))
    drawing.render(painter, QRectF(-size / 2, -size / 2, size, size))
    painter.restore()
    if square:
        font = QFont()
        font.setPixelSize(100)
        font.setWeight(QFont.Weight.Black)
        text = QPainterPath()
        text.addText(0, 0, font, square)
        box = text.boundingRect()
        painter.translate(0.5, 0.80)
        painter.scale(0.0030, 0.0030)
        painter.translate(-box.center().x(), -box.center().y())
        painter.setPen(QPen(QColor(10, 14, 22, 230), 26, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(text)
        painter.fillPath(text, QColor("white"))
    painter.restore()


def _icon(sizes, **look) -> QIcon:
    icon = QIcon()
    for size in sizes:
        picture = QPixmap(size, size)
        picture.fill(Qt.GlobalColor.transparent)
        painter = QPainter(picture)
        paint_logo(painter, QRectF(0, 0, size, size), **look)
        painter.end()
        icon.addPixmap(picture)
    return icon


@lru_cache(maxsize=1)
def app_icon() -> QIcon:
    return _icon(SIZES)


def logo_picture() -> QPixmap:
    """For inside a window, without the empty edge."""
    return _icon((256,), margin=0.0).pixmap(256, 256)


def move_icon(piece: chess.Piece, square: str, gambit: bool) -> QIcon:
    """The piece to move and where to."""
    return _icon(LIVE_SIZES, piece=piece, square=square, colour=GOLD if gambit else BLUE)


def result_icon(won: Optional[bool], side: chess.Color) -> QIcon:
    """A king in gold, one that fell over, or one that just stands there."""
    return _icon(LIVE_SIZES, piece=chess.Piece(chess.KING, side),
                 colour=WIN if won else LOSS, turn=78 if won is False else 0)


def menu_bar_icon() -> QIcon:
    """On a Mac only the shape counts: macOS makes it black or white. Elsewhere the logo."""
    if sys.platform != "darwin":
        return app_icon()
    icon = QIcon()
    drawing = QSvgRenderer(QByteArray(
        chess.svg.piece(chess.Piece(chess.KNIGHT, chess.BLACK)).encode()))
    for size in (18, 36, 54):
        picture = QImage(size, size, QImage.Format.Format_ARGB32)
        picture.fill(0)
        painter = QPainter(picture)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        edge = size * 0.10  # the drawing has some air around it
        drawing.render(painter, QRectF(-edge, -edge, size + 2 * edge, size + 2 * edge))
        painter.end()
        for y in range(size):  # its light lines become holes
            for x in range(size):
                dot = picture.pixelColor(x, y)
                picture.setPixelColor(x, y, QColor(0, 0, 0, round(
                    dot.alpha() * (1 - dot.lightnessF()))))
        icon.addPixmap(QPixmap.fromImage(picture))
    icon.setIsMask(True)
    return icon
