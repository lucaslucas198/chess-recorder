import os

# Without a screen Qt has no fonts on Windows.
os.environ.setdefault("QT_QPA_PLATFORM", "windows" if os.name == "nt" else "offscreen")

import chess
import chess.svg
import numpy as np
import pytest
from PySide6.QtCore import QByteArray, QRectF
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

from chess_recorder.vision import cell_of

THEMES = {
    "brown": ("#f0d9b5", "#b58863"),
    "green": ("#ebecd0", "#739552"),
    "blue": ("#dee3e6", "#8ca2ad"),
}


@pytest.fixture(scope="session", autouse=True)
def qt():
    yield QGuiApplication.instance() or QApplication([])


def draw(board, bottom=chess.WHITE, side=560, theme="brown", canvas=None, at=(0, 0), highlight=True):
    """Render a position the way chess sites do, as a BGR array."""
    width, height = canvas or (side, side)
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor("#302e2b"))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    unit = side / 8
    last = board.peek() if highlight and board.move_stack else None
    for square in chess.SQUARES:
        col, row = cell_of(square, bottom)
        area = QRectF(at[0] + col * unit, at[1] + row * unit, unit, unit)
        light = (col + row) % 2 == 0
        painter.fillRect(area, QColor(THEMES[theme][0 if light else 1]))
        if last and square in (last.from_square, last.to_square):
            painter.fillRect(area, QColor(255, 255, 51, 128))
        painter.setPen(QColor(THEMES[theme][1 if light else 0]))
        font = painter.font()
        font.setPixelSize(max(8, int(unit * 0.18)))
        painter.setFont(font)
        if col == 0:
            painter.drawText(area.topLeft() + type(area.topLeft())(2, unit * 0.2), str(8 - row))
        piece = board.piece_at(square)
        if piece:
            QSvgRenderer(QByteArray(chess.svg.piece(piece).encode())).render(painter, area)
    painter.end()
    raw = np.frombuffer(image.constBits(), np.uint8).reshape(height, image.bytesPerLine() // 4, 4)
    return raw[:, :width, :3].copy()
