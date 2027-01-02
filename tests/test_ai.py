import chess
import numpy as np
import pytest

from chess_recorder.ai import LABELS, AiReader, mixed_up
from chess_recorder.vision import UNKNOWN, to_placement

from conftest import THEMES, draw
from test_vision import played


@pytest.fixture(scope="module")
def ai():
    return AiReader()


@pytest.mark.parametrize("bottom", [chess.WHITE, chess.BLACK])
@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("side", [320, 555, 900])
def test_reads_boards_without_learning(ai, theme, side, bottom):
    for seed in range(8):
        board = played(seed, 10 + 9 * seed)
        symbols = ai.read_symbols(draw(board, bottom, side, theme))
        assert to_placement(symbols, bottom) == board.piece_map(), board.fen()


def table(**odd):
    """A sure reading of two kings on an empty board, changed on some squares."""
    rows = np.full((64, 13), 0.001)
    rows[:, LABELS.index(".")] = 0.99
    for square, label in ((60, "K"), (4, "k")):
        rows[square] = 0.001
        rows[square, LABELS.index(label)] = 0.99
    for square, chances in odd.items():
        rows[int(square[1:])] = 0.001
        for label, chance in chances:
            rows[int(square[1:]), LABELS.index(label)] = chance
    return rows


def read(ai, monkeypatch, rows):
    monkeypatch.setattr(ai, "probabilities", lambda _board: rows.copy())
    return ai.read_symbols(np.zeros((8, 8, 3), np.uint8))


def test_a_doubtful_square_is_not_guessed(ai, monkeypatch):
    symbols = read(ai, monkeypatch, table(s30=[("n", 0.55), ("r", 0.44)]))
    assert symbols[30] == UNKNOWN and symbols[60] == "K"


def test_the_rules_settle_a_second_king_and_a_pawn_on_the_edge(ai, monkeypatch):
    symbols = read(ai, monkeypatch, table(
        s30=[("K", 0.6), ("Q", 0.39)], s1=[("p", 0.6), ("b", 0.39)]))
    assert symbols[30] == "Q" and symbols[1] == "b" and symbols[60] == "K"


def test_the_chances_behind_a_reading_can_be_looked_up(ai, monkeypatch):
    symbols = read(ai, monkeypatch, table(s30=[("n", 0.55), ("r", 0.44)]))
    assert symbols[30] == UNKNOWN
    assert ai.latest.shape == (64, 13) and ai.latest[30, LABELS.index("r")] == 0.44


def test_men_of_the_wrong_side_are_noticed():
    start = list("rnbqkbnr" + "p" * 8 + "." * 32 + "P" * 8 + "RNBQKBNR")
    assert mixed_up(start) == ""
    assert mixed_up([s.upper() if s == "p" else s for s in start]) == "P"
    assert mixed_up([s.lower() if s == "B" else s for s in start]) == "b"
    # three queens after two pawns were promoted are fine, and so is an odd position both sides share
    promoted = list("QQ..k..." + "." * 40 + "PPPPPP.." + "RNBQKBNR")
    assert mixed_up(promoted) == ""
