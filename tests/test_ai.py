import chess
import numpy as np
import pytest

from chess_recorder.ai import LABELS, AiReader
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
