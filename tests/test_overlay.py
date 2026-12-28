"""The arrow must stay off the pieces and inside the pixels the reader ignores."""
import numpy as np
import pytest
from PySide6.QtGui import QColor, QImage, QPainter

from chess_recorder.overlay import BLUE, PURPLE, Arrow, ArrowOverlay, arrow_mask, paint_arrow
from chess_recorder.vision import CELL

SIDE = CELL * 8
MOVES = [((4, 6), (4, 5)), ((4, 6), (4, 4)), ((4, 4), (3, 3)), ((0, 0), (7, 0)), ((7, 7), (0, 0)),
         ((6, 7), (5, 5)), ((6, 3), (4, 2)), ((3, 3), (4, 5)), ((4, 7), (6, 7))]


def painted(start, end, takes=True, side=SIDE):
    image = QImage(side, side, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    paint_arrow(painter, side, Arrow(start, end, takes=takes))
    painter.end()
    return np.frombuffer(image.constBits(), np.uint8).reshape(side, -1, 4)[:, :side, 3] > 0


def middle(pixels, cell, share):
    """How much of the middle of a square is covered. `share` is the middle's size."""
    edge = round(CELL * (1 - share) / 2)
    x, y = cell[0] * CELL, cell[1] * CELL
    return pixels[y + edge:y + CELL - edge, x + edge:x + CELL - edge].mean()


@pytest.mark.parametrize("start, end", MOVES)
def test_the_arrow_keeps_off_the_pieces(start, end):
    for takes in (True, False):
        assert not (painted(start, end, takes) & ~arrow_mask([Arrow(start, end, takes=takes)])).any()
    whole = painted(start, end)
    assert middle(whole, start, 0.7) == 0
    assert middle(whole, end, 0.3) == 0 and middle(whole, end, 0.7) < 0.12
    assert middle(whole, end, 1.0) > 0.005  # but the tip is on the target
    free = painted(start, end, takes=False)  # nothing there to cover
    assert middle(free, start, 0.7) == 0 and middle(free, end, 0.3) > 0.1


@pytest.mark.parametrize("unit", (48, 60, 73, 100))
def test_the_outline_is_exactly_the_square(unit):
    pixels = painted((2, 5), (2, 2), side=unit * 8)
    x, y = 2 * unit, 5 * unit
    square = pixels[y:y + unit, x:x + unit]
    assert square[0].all() and square[-1].all() and square[:, 0].all() and square[:, -1].all()
    pixels[y:y + unit, x:x + unit] = False
    pixels[:y, x:x + unit] = False  # the arrow itself
    assert not pixels.any()  # and nothing beside it


def test_two_arrows_have_their_own_colours_and_the_best_lies_on_top():
    arrow = ArrowOverlay()
    arrow.resize(400, 400)
    best, second = Arrow((4, 6), (4, 4), BLUE, False), Arrow((4, 6), (4, 5), PURPLE, False)
    arrow.show_arrows([best, second])
    assert arrow.current == best
    picture = arrow.grab().toImage()
    k = picture.width() / 400
    assert QColor(picture.pixel(round(201 * k), round(301 * k))).rgb() == BLUE.rgb()  # one square, both moves
    other = Arrow((3, 6), (3, 4), PURPLE, False)
    arrow.show_arrows([best, other])
    picture = arrow.grab().toImage()
    assert QColor(picture.pixel(round(151 * k), round(320 * k))).rgb() == PURPLE.rgb()
    arrow.show_arrows([])
    assert arrow.current is None
    assert not (arrow_mask([best]) & ~arrow_mask([best, other])).any()
    arrow.close()


def test_a_knights_arrow_turns_a_corner():
    # e4 to f6 and e4 to g5: two squares straight on, then one to the side
    for end, passed, missed in (((5, 2), ((4, 3), (4, 2)), (5, 3)),
                                ((6, 3), ((5, 4), (6, 4)), (5, 3))):
        arrow = painted((4, 4), end, takes=False)
        assert all(middle(arrow, cell, 0.6) > 0.1 for cell in passed)
        assert middle(arrow, missed, 0.6) == 0
        assert middle(arrow, end, 0.3) > 0.1
