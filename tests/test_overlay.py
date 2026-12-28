"""The arrow must stay off the pieces and inside the pixels the reader ignores."""
import numpy as np
import pytest
from PySide6.QtGui import QImage, QPainter

from PySide6.QtTest import QTest

from chess_recorder.overlay import FRAMED_AT, ArrowOverlay, arrow_mask, paint_arrow
from chess_recorder.vision import CELL

SIDE = CELL * 8
MOVES = [((4, 6), (4, 5)), ((4, 6), (4, 4)), ((4, 4), (3, 3)), ((0, 0), (7, 0)), ((7, 7), (0, 0)),
         ((6, 7), (5, 5)), ((6, 3), (4, 2)), ((3, 3), (4, 5)), ((4, 7), (6, 7))]


def painted(start, end, progress, takes=True):
    image = QImage(SIDE, SIDE, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    paint_arrow(painter, SIDE, start, end, progress, takes=takes)
    painter.end()
    return np.frombuffer(image.constBits(), np.uint8).reshape(SIDE, -1, 4)[:, :SIDE, 3] > 0


def middle(pixels, cell, share):
    """How much of the middle of a square is covered. `share` is the middle's size."""
    edge = round(CELL * (1 - share) / 2)
    x, y = cell[0] * CELL, cell[1] * CELL
    return pixels[y + edge:y + CELL - edge, x + edge:x + CELL - edge].mean()


@pytest.mark.parametrize("start, end", MOVES)
def test_the_arrow_keeps_off_the_pieces(start, end):
    for takes in (True, False):
        mask = arrow_mask(start, end, takes)
        for progress in (0.05, 0.2, 0.35, 0.5, 0.65, 0.8, 0.95, 1.0):
            assert not (painted(start, end, progress, takes) & ~mask).any()
    whole = painted(start, end, 1.0)
    assert middle(whole, start, 0.7) == 0
    assert middle(whole, end, 0.3) == 0 and middle(whole, end, 0.7) < 0.12
    assert middle(whole, end, 1.0) > 0.005  # but the tip is on the target
    free = painted(start, end, 1.0, takes=False)  # nothing there to cover
    assert middle(free, start, 0.7) == 0 and middle(free, end, 0.3) > 0.1


def test_the_frame_stays_when_the_same_piece_gets_another_move():
    arrow = ArrowOverlay()
    arrow.resize(400, 400)
    arrow.show_arrow((2, 4), (5, 1), takes=True)
    assert not arrow.current.framed
    QTest.qWait(600)
    arrow.show_arrow((2, 4), (3, 3), takes=False)
    assert arrow.current.framed and arrow._motion.currentValue() < FRAMED_AT
    arrow.show_arrow((6, 7), (5, 5), takes=False)  # another piece gets a new one
    assert not arrow.current.framed
    arrow.close()


def test_a_knights_arrow_turns_a_corner():
    # e4 to f6 and e4 to g5: two squares straight on, then one to the side
    for end, passed, missed in (((5, 2), ((4, 3), (4, 2)), (5, 3)),
                                ((6, 3), ((5, 4), (6, 4)), (5, 3))):
        arrow = painted((4, 4), end, 1.0, takes=False)
        assert all(middle(arrow, cell, 0.6) > 0.1 for cell in passed)
        assert middle(arrow, missed, 0.6) == 0
        assert middle(arrow, end, 0.3) > 0.1
