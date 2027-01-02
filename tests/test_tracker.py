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


# ------------------------------------------------- squares that can't be read


def unclear(board, **squares):
    """What is sure of a board, and the chances on the squares that are not: e4={"P": 0.5, ".": 0.4}."""
    hidden = {chess.parse_square(name): chances for name, chances in squares.items()}
    sure = {s: board.piece_at(s) for s in chess.SQUARES if s not in hidden}
    return sure, lambda square, piece: hidden[square].get(piece.symbol() if piece else ".", 0.001)


def test_a_covered_piece_that_did_not_move_is_filled_in(tracker):
    for chances in ({"N": 0.5, "B": 0.4}, {"q": 0.6, ".": 0.3}):  # even if it looks like something else
        assert tracker.complete(*unclear(chess.Board(), g1=chances)) == chess.Board().piece_map()


@pytest.mark.parametrize("hidden", [
    {"e4": {"P": 0.5, "p": 0.4}},  # where it landed
    {"e2": {".": 0.5, "q": 0.3}},  # where it came from
    {"e4": {"P": 0.5, "p": 0.4}, "b8": {"n": 0.5, "r": 0.4}, "h1": {"Q": 0.5}},
])
def test_a_move_to_or_from_an_unclear_square_is_filled_in(tracker, hidden):
    board = after("e4")
    assert tracker.complete(*unclear(board, **hidden)) == board.piece_map()


def test_filling_in_never_invents_a_move(tracker):
    start, moved = chess.Board(), after("e4")
    lifted = after("e4")  # e2 is empty, but no pawn is seen on e4
    lifted.remove_piece_at(chess.E4)
    assert tracker.complete(*unclear(lifted, e4={".": 0.6, "q": 0.3})) is None
    assert tracker.complete(*unclear(lifted, e4={"q": 0.5, "P": 0.02})) is None
    assert tracker.complete(*unclear(lifted, d5={".": 0.6, "p": 0.3})) is None
    # Both squares unclear: only if both speak for it.
    both = {"e2": {"P": 0.4, ".": 0.4}, "e4": {"P": 0.4, ".": 0.4}}
    assert tracker.complete(*unclear(moved, **both)) is None
    both = {"e2": {"P": 0.02, ".": 0.6}, "e4": {"P": 0.6, ".": 0.1}}
    assert tracker.complete(*unclear(moved, **both)) == moved.piece_map()
    both = {"e2": {"P": 0.6, ".": 0.1}, "e4": {"P": 0.1, ".": 0.6}}
    assert tracker.complete(*unclear(start, **both)) == start.piece_map()


def test_two_moves_that_fit_need_a_clear_winner(tracker):
    fen = "7k/P7/8/8/8/8/8/K7 w - - 0 1"
    tracker.new_game(chess.Board(fen))
    queen = after("a8=Q+", fen=fen)
    assert tracker.complete(*unclear(queen, a8={"Q": 0.45, "B": 0.4})) is None
    assert tracker.complete(*unclear(queen, a8={"Q": 0.6, "B": 0.05})) == queen.piece_map()


def test_quick_answers_takebacks_and_new_games_are_filled_in(tracker):
    tracker.observe(after("e4", "e5").piece_map(), 1)
    hidden = {"c6": {"n": 0.5, "b": 0.4}}
    both = after("e4", "e5", "Nf3", "Nc6")
    assert tracker.complete(*unclear(both, **hidden)) == both.piece_map()
    back = after("e4")
    assert tracker.complete(*unclear(back, e7={"p": 0.5, "b": 0.4})) == back.piece_map()
    for new in (chess.Board(), after("d4")):
        for san in ("Nf3", "Nc6", "Bb5", "a6"):
            tracker.board.push_san(san) if san in map(tracker.board.san, tracker.board.legal_moves) else None
        assert tracker.complete(*unclear(new, b1={"N": 0.5, "K": 0.4})) == new.piece_map()
    other = after("d4", "d5", "c4", "e6", "Nc3", "Nf6", "Bg5")
    assert tracker.complete(*unclear(other, **hidden)) is None


@pytest.mark.parametrize("sans, passing", [
    (["e3"], True), (["e4"], False), (["Nf3"], False), (["e4", "e6"], True), (["e4", "e5"], False),
])
def test_a_slide_may_not_have_ended_yet(tracker, sans, passing):
    assert tracker.passing(after(*sans).piece_map()) is passing


def test_a_rook_may_still_be_on_its_way(tracker):
    fen = "7k/8/8/p7/8/8/8/R6K w - - 0 1"
    tracker.new_game(chess.Board(fen))
    assert tracker.passing(after("Ra4", fen=fen).piece_map())
    assert not tracker.passing(after("Rxa5", fen=fen).piece_map())
