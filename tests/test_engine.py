import time

import chess
import pytest
from chess.engine import Cp, Mate, PovScore

from chess_recorder.engine import (
    SPREAD, STEPS, Engine, _analysis, _easy_move, depth_needed, describe, find_engine, level_for, spread_for, strength_of, verdict,
)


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
        for elo in [800] * 6 + [1320] * 6 + [None]:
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


def test_levels():
    # The numbers of Stockfish's own formula, and an even slope below it.
    assert [depth_needed(elo) for elo in (1320, 1500, 2000, 3000, 3190)] == [1, 2, 5, 14, 19]
    spreads = [spread_for(elo) for elo in range(400, 1321, 40)]
    assert spreads == sorted(spreads, reverse=True) and spreads[-1] == 63
    assert (level_for(1320), level_for(2446)) == (1320, 2600)
    average = [sum(level_for(elo) for _ in range(300)) / 300 for elo in range(1320, 2447, 110)]
    assert average == sorted(average)
    played = [strength_of(rating) for rating in range(400, 3191, 10)]  # of players on Chess.com
    assert played == sorted(played) and played[0] > SPREAD[0][0] and played[-1] < STEPS[-1][0]


@pytest.mark.skipif(find_engine() is None, reason="Stockfish is not installed")
def test_real_engine_below_its_own_levels():
    process = chess.engine.SimpleEngine.popen_uci(find_engine())
    try:
        board = chess.Board("rnb1kbnr/pppp1ppp/8/4p3/4P2q/5N2/PPPP1PPP/RNBQKB1R w KQkq - 0 1")
        wins = {elo: sum(_easy_move(process, board, elo).uci() == "f3h4" for _ in range(60))
                for elo in (400, 1300)}
        assert wins[1300] > 55 and wins[400] < wins[1300]  # takes the queen, most of the time
    finally:
        process.quit()


def test_an_unexpected_error_does_not_end_the_thinking(monkeypatch):
    from chess_recorder import engine as module

    class Program:
        options = {}
        close = quit = lambda self: None

    boards = []

    def analyse(self, process, board):
        boards.append(board)
        if len(boards) == 1:
            raise ValueError("odd answer")

    monkeypatch.setattr(module.Engine, "_launch", lambda self: Program())
    monkeypatch.setattr(module.Engine, "_analyse", analyse)
    engine = module.Engine("nothing")

    def wait_for(done):
        end = time.monotonic() + 3
        while not done() and time.monotonic() < end:
            time.sleep(0.01)
        return done()

    engine.watch(chess.Board())
    assert wait_for(lambda: engine.error == "odd answer")
    engine.watch(chess.Board())
    assert wait_for(lambda: len(boards) == 2) and not engine.error
    engine.close()
    assert not engine._thread.is_alive()


def test_real_engine_finds_the_second_best_move():
    engine = Engine(find_engine())

    def answer(fen, lines, elo=None):
        engine.lines, engine.elo, engine.think_time = lines, elo, 0.3
        board = chess.Board(fen)
        engine.watch(board)
        until = time.monotonic() + 5
        while time.monotonic() < until:
            found = engine.look(board)
            if found and found.final:
                return found
            time.sleep(0.01)
        raise AssertionError("no answer")

    try:
        mate = "6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1"
        assert answer(mate, 2).move.uci() == "a1a8"
        assert answer(mate, 2).second not in (None, chess.Move.from_uci("a1a8"))
        weak = answer(chess.STARTING_FEN, 2, 700)
        assert weak.second and weak.second != weak.move
        # The same pawn becoming another piece is no other arrow.
        promotion = answer("7k/2P5/6K1/8/8/8/8/8 w - - 0 1", 2)  # mate as a queen or a rook
        assert promotion.move.uci()[:4] == "c7c8"
        assert promotion.second is None or promotion.second.uci()[:4] != "c7c8"
        assert answer("7k/8/8/8/8/8/6q1/7K w - - 0 1", 2).second is None  # only one legal move
        assert answer(chess.STARTING_FEN, 1).second is None
    finally:
        engine.close()
