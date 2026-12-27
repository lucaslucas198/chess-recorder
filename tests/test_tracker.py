import io

import chess
import chess.pgn
import pytest

from chess_recorder.tracker import RESYNC_AFTER, GameTracker


@pytest.fixture
def tracker(tmp_path):
    t = GameTracker(tmp_path)
    assert t.observe(chess.Board().piece_map(), 0) == "synced"
    return t


def after(*sans, fen=chess.STARTING_FEN):
    board = chess.Board(fen)
    for san in sans:
        board.push_san(san)
    return board


def test_records_special_moves_and_saves_pgn(tracker):
    line = "e4 a6 e5 d5 exd6 Bg4 Nf3 Bxf3 Be2 Qxd6 O-O Nc6 Bxf3 O-O-O".split()
    for n in range(1, len(line) + 1):
        assert tracker.observe(after(*line[:n]).piece_map(), n) == "moved"
    assert tracker.board.fen() == after(*line).fen()
    game = chess.pgn.read_game(io.StringIO(tracker.path.read_text()))
    assert game.end().board().fen() == after(*line).fen()
    assert len(list(tracker.games_dir.iterdir())) == 1


def test_two_moves_between_readings(tracker):
    assert tracker.observe(after("e4", "e5").piece_map(), 1) == "moved"
    assert tracker.moves_text() == "1. e4 e5"


def test_takeback_and_correction(tracker):
    tracker.observe(after("e4", "e5").piece_map(), 1)
    assert tracker.observe(after("e4").piece_map(), 2) == "took back"
    assert tracker.observe(after("e4", "e5").piece_map(), 3) == "moved"
    assert tracker.observe(after("e4", "e6").piece_map(), 4) == "moved"
    assert tracker.moves_text() == "1. e4 e6"


def test_a_lifted_piece_is_not_a_new_position(tracker):
    seen = after("e4").piece_map()
    tracker.observe(seen, 1)
    del seen[chess.G8]
    for now in range(2, 60):
        assert tracker.observe(seen, now) is None
    assert tracker.moves_text() == "1. e4"


def test_unexplained_position_needs_time(tracker):
    far = after("e4", "e5", "Nf3", "Nc6", "Bb5", "a6").piece_map()
    assert tracker.observe(far, 10) is None
    assert tracker.observe(far, 10 + RESYNC_AFTER) == "resynced"
    assert tracker.board.has_castling_rights(chess.WHITE)


def test_joined_mid_game_with_black_to_move(tmp_path):
    t = GameTracker(tmp_path)
    middle = after("e4", "e5", "Nf3")
    assert t.observe(middle.piece_map(), 0) == "resynced"
    assert t.board.turn == chess.WHITE  # can't be known from a picture
    middle.push_san("Nc6")
    assert t.observe(middle.piece_map(), 1) == "moved"
    assert t.board.turn == chess.WHITE and t.board.peek().uci() == "b8c6"


def test_new_game_gets_its_own_file(tracker):
    tracker.observe(after("e4").piece_map(), 1)
    tracker.observe(after("e4", "e5").piece_map(), 2)
    assert tracker.observe(chess.Board().piece_map(), 3) == "new game"
    tracker.observe(after("d4").piece_map(), 4)
    assert len(list(tracker.games_dir.iterdir())) == 2


def test_underpromotion(tmp_path):
    t = GameTracker(tmp_path)
    fen = "8/P6k/8/8/8/8/8/K7 w - - 0 1"
    t.observe(chess.Board(fen).piece_map(), 0)
    assert t.observe(after("a8=N", fen=fen).piece_map(), 1) == "moved"
    assert t.board.peek().promotion == chess.KNIGHT


def test_likely_turn_is_used_when_joining(tmp_path):
    t = GameTracker(tmp_path)
    t.observe(after("e4", "e5", "Nf3").piece_map(), 0, chess.BLACK)
    assert t.board.turn == chess.BLACK


def test_new_game_that_is_already_one_move_old(tracker):
    line = ["e4", "e5", "Nf3", "Nc6", "Bb5", "a6"]
    for n in range(1, 7):
        tracker.observe(after(*line[:n]).piece_map(), n)
    assert tracker.observe(after("d4").piece_map(), 9) == "new game"
    assert tracker.moves_text() == "1. d4" and len(list(tracker.games_dir.iterdir())) == 2
