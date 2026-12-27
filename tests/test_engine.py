import chess
import pytest
from chess.engine import Cp, Mate

from chess_recorder.engine import _verdict, describe


@pytest.mark.parametrize("fen, uci, words", [
    (chess.STARTING_FEN, "g1f3", "Knight to f3"),
    ("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1", "e4d5", "Pawn takes d5"),
    ("4k3/8/8/8/8/8/8/R3K2R w KQ - 0 1", "e1g1", "Castle kingside"),
    ("4k3/8/8/8/8/8/8/R3K2R w KQ - 0 1", "e1c1", "Castle queenside"),
    ("8/P6k/8/8/8/8/8/K7 w - - 0 1", "a7a8q", "Pawn to a8, queen"),
])
def test_moves_in_words(fen, uci, words):
    assert describe(chess.Board(fen), chess.Move.from_uci(uci)) == words


def test_verdicts():
    assert [_verdict(Cp(c)) for c in (10, 90, -90, 300, -900)] == [
        "Even game", "Slightly better", "Slightly worse", "Better", "Losing"]
    assert _verdict(Mate(3)) == "Checkmate in 3" and _verdict(Mate(-2)) == "Losing"
