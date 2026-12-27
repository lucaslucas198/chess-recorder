import chess
import pytest
from chess.engine import Cp, Mate, PovScore

from chess_recorder.engine import Engine, _analysis, describe, find_engine, verdict


@pytest.mark.parametrize("fen, uci, words", [
    (chess.STARTING_FEN, "g1f3", "Knight to f3"),
    ("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1", "e4d5", "Pawn takes d5"),
    ("4k3/8/8/8/8/8/8/R3K2R w KQ - 0 1", "e1g1", "Castle kingside"),
    ("4k3/8/8/8/8/8/8/R3K2R w KQ - 0 1", "e1c1", "Castle queenside"),
    ("8/P6k/8/8/8/8/8/K7 w - - 0 1", "a7a8q", "Pawn to a8, queen"),
])
def test_moves_in_words(fen, uci, words):
    assert describe(chess.Board(fen), chess.Move.from_uci(uci)) == words


def bar(score, turn=chess.WHITE):
    found = _analysis({"score": PovScore(score, turn), "pv": [chess.Move.null()]}, True)
    return round(found.white_share, 2), found.label


def test_bar_values():
    assert bar(Cp(0)) == (0.5, "0.0")
    assert bar(Cp(130)) == (0.62, "1.3") and bar(Cp(130), chess.BLACK) == (0.38, "1.3")
    assert bar(Mate(3)) == (1, "M3") and bar(Mate(3), chess.BLACK) == (0, "M3")
    assert bar(Mate(-2)) == (0, "M2")


def test_verdicts():
    assert [verdict(s, "1.0") for s in (0.1, 0.5, 0.6, 0.95)] == [
        "You're losing", "Even game", "Slightly better", "You're winning"]
    assert verdict(1, "M3") == "Checkmate in 3" and verdict(0, "M2") == "Checkmated in 2"


@pytest.mark.skipif(find_engine() is None, reason="Stockfish is not installed")
def test_real_engine_answers_fast_and_switches_position():
    import time
    engine = Engine(find_engine())
    try:
        engine.watch(chess.Board())
        limit = time.monotonic() + 20
        while engine.look(chess.Board()) is None and time.monotonic() < limit:
            time.sleep(0.01)
        mate = chess.Board("6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1")
        engine.watch(mate)  # interrupts the first search
        asked = time.monotonic()
        while engine.look(mate) is None and time.monotonic() < asked + 5:
            time.sleep(0.005)
        assert time.monotonic() - asked < 0.6
        assert engine.look(mate).move.uci() == "a1a8" and engine.look(mate).label == "M1"
        assert engine.look(chess.Board()) is None
    finally:
        engine.close()


@pytest.mark.skipif(find_engine() is None, reason="Stockfish is not installed")
def test_real_engine_plays_weaker_when_asked():
    import time
    engine, board = Engine(find_engine()), chess.Board()
    try:
        moves = set()
        for elo in [1320] * 12 + [None]:
            engine.elo = elo
            assert engine.look(board) is None  # an answer at another strength is no use
            engine.watch(board)
            limit = time.monotonic() + 10
            while not ((found := engine.look(board)) and found.final) and time.monotonic() < limit:
                time.sleep(0.01)
            assert found.final and not engine.error
            if elo:
                moves.add(found.move)
                engine._answer = None
        assert len(moves) > 1  # at full strength it would hardly vary
    finally:
        engine.close()
