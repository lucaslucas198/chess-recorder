"""The arrow must stay off the pieces and inside the pixels the reader ignores."""
import numpy as np
import pytest
from PySide6.QtGui import QImage, QPainter

from chess_recorder.overlay import arrow_mask, paint_arrow
from chess_recorder.vision import CELL

SIDE = CELL * 8
MOVES = [((4, 6), (4, 5)), ((4, 6), (4, 4)), ((4, 4), (3, 3)), ((0, 0), (7, 0)), ((7, 7), (0, 0)),
         ((6, 7), (5, 5)), ((6, 3), (4, 2)), ((3, 3), (4, 5)), ((4, 7), (6, 7))]


def painted(start, end, progress):
    image = QImage(SIDE, SIDE, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    paint_arrow(painter, SIDE, start, end, progress)
    painter.end()
    return np.frombuffer(image.constBits(), np.uint8).reshape(SIDE, -1, 4)[:, :SIDE, 3] > 0


def middle(pixels, cell, share):
    """How much of the middle of a square is covered. `share` is the middle's size."""
    edge = round(CELL * (1 - share) / 2)
    x, y = cell[0] * CELL, cell[1] * CELL
    return pixels[y + edge:y + CELL - edge, x + edge:x + CELL - edge].mean()


@pytest.mark.parametrize("start, end", MOVES)
def test_the_arrow_keeps_off_the_pieces(start, end):
    mask = arrow_mask(start, end)
    for progress in (0.05, 0.2, 0.35, 0.5, 0.65, 0.8, 0.95, 1.0):
        assert not (painted(start, end, progress) & ~mask).any()
    whole = painted(start, end, 1.0)
    assert middle(whole, start, 0.7) == 0
    assert middle(whole, end, 0.3) == 0 and middle(whole, end, 0.7) < 0.12
    assert middle(whole, end, 1.0) > 0.05  # but the target is marked
