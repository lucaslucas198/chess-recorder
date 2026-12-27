import numpy as np
import pytest
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QImage, QPainter

from chess_recorder.rating import Line, RatingReader, _ratings, strips


@pytest.fixture(scope="module")
def reader():
    return RatingReader()


def page(width, height, *texts, picture=True):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor("#302e2b"))
    painter = QPainter(image)
    if picture:
        painter.fillRect(0, height - 44, 36, 36, QColor("#8a8886"))
    for x, y, size, text in texts:
        font = painter.font()
        font.setPixelSize(size)
        painter.setFont(font)
        painter.setPen(QColor("#e8e6e3"))
        painter.drawText(QRectF(x, y, width, 60), text)
    painter.end()
    raw = np.frombuffer(image.constBits(), np.uint8).reshape(height, image.bytesPerLine() // 4, 4)
    return raw[:, :width, :3].copy()


def test_name_above_the_board(reader):
    above = page(640, 88, (46, 44, 15, "chessfan (1523)"), (560, 46, 22, "9:41"))
    assert reader.read(above, None, 80) == 1523


def test_name_beside_the_board(reader):
    beside = page(400, 320, (30, 90, 15, "somebody 1847"), (10, 130, 15, "1  e4  e5"), picture=False)
    assert reader.read(None, beside, 80) == 1847


def test_no_rating(reader):
    assert reader.read(page(640, 88, (46, 44, 15, "chessfan"), (560, 46, 22, "9:41")), None, 80) is None
    assert reader.read(np.full((88, 640, 3), 40, np.uint8), None, 80) is None
    assert reader.read(None, None, 80) is None


@pytest.mark.parametrize("text, expected", [
    ("~~~~ (1523)", [1523]), ("~~~42 987?", [987]), ("~~~1523", []), ("10~00", []),
    ("~~ (1 505)", []), ("141 6", []), ("(0123)", []), ("9999", []), ("~~12 (640?)", [640]),
])
def test_which_numbers_count(text, expected):
    assert _ratings(Line(0, 0, 15, text, [1.0] * len(text))) == expected


def test_doubtful_digits_do_not_count():
    assert _ratings(Line(0, 0, 15, "1523", [1.0, 0.5, 1.0, 1.0])) == []


def test_where_to_look():
    above, beside = strips(100, 100, 800, (0, 0, 1440, 900))
    assert above[1] == 0 and above[3] == 100  # up to the edge of the screen
    assert beside[0] == 910 and beside[0] + beside[2] <= 1440 and beside[3] == 400
    assert strips(0, 0, 900, (0, 0, 900, 900)) == (None, None)
