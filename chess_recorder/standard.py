"""The default Lichess piece set, so those boards are read without learning."""
from __future__ import annotations

import chess
import chess.svg
import numpy as np
from PySide6.QtCore import QByteArray, QRectF
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

from .vision import CELL, PieceReader, cell_of

LIGHT, DARK = QColor("#f0d9b5"), QColor("#b58863")
MIN_SCORE = 0.8  # strict, because other piece sets can look vaguely similar


def standard_reader() -> PieceReader:
    side = CELL * 8
    image = QImage(side, side, QImage.Format.Format_RGB32)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    board = chess.Board()
    for square in chess.SQUARES:
        col, row = cell_of(square, chess.WHITE)
        area = QRectF(col * CELL, row * CELL, CELL, CELL)
        painter.fillRect(area, DARK if (col + row) % 2 else LIGHT)
        piece = board.piece_at(square)
        if piece:
            QSvgRenderer(QByteArray(chess.svg.piece(piece).encode())).render(painter, area)
    painter.end()
    raw = np.frombuffer(image.constBits(), np.uint8).reshape(side, image.bytesPerLine() // 4, 4)
    reader = PieceReader(MIN_SCORE)
    reader.learn(raw[:, :side, :3].copy(), chess.WHITE)
    return reader
