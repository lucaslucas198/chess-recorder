"""Draws packaging/icon.png: a white knight with the app's arrow."""
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess
import chess.svg
from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtSvg import QSvgRenderer

app = QGuiApplication([])
image = QImage(1024, 1024, QImage.Format.Format_ARGB32)
image.fill(0)
p = QPainter(image)
p.setRenderHint(QPainter.RenderHint.Antialiasing)
tile = QPainterPath()
tile.addRoundedRect(QRectF(100, 100, 824, 824), 185, 185)
shade = QLinearGradient(0, 100, 0, 924)
shade.setColorAt(0, QColor("#7fa35f"))
shade.setColorAt(1, QColor("#5d7d43"))
p.setClipPath(tile)
p.fillRect(0, 0, 1024, 1024, shade)
p.fillRect(QRectF(512, 100, 412, 412), QColor("#ebecd0"))
p.fillRect(QRectF(100, 512, 412, 412), QColor("#ebecd0"))
knight = chess.svg.piece(chess.Piece.from_symbol("N"))
QSvgRenderer(QByteArray(knight.encode())).render(p, QRectF(130, 300, 610, 610))
blue = QColor(37, 120, 255)
for color, width in ((QColor("white"), 104), (blue, 76)):
    p.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawLine(QPointF(600, 424), QPointF(735, 289))
head = QPainterPath(QPointF(842, 182))
head.lineTo(822, 392)
head.lineTo(632, 202)
head.closeSubpath()
p.setBrush(blue)
for color, width in ((QColor("white"), 52), (blue, 24)):
    p.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawPath(head)
p.end()
image.save(str(Path(__file__).with_name("icon.png")))
