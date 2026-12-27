import chess
import pytest
from chess.engine import Cp, Mate

from chess_recorder.history import History, Record, share_to_score
from chess_recorder.openings import gambits
from chess_recorder.tracker import GameTracker

ALIEN = next(g for g in gambits() if g.name == "Alien Gambit")
LINE = "e4 c6 d4 d5 Nc3 dxe4 Nxe4 Nf6 Ng5 h6 Nxf7 Kxf7"


def play(folder, moves, side, scores):
    """Record a game; `scores` are White's, in centipawns, by half move."""
    tracker = GameTracker(folder)
    for ply, san in enumerate(moves.split(), 1):
        tracker.board.push_san(san)
        tracker.save()
        if ply in scores:
            tracker.note(side, scores[ply], True)
    return tracker


def history(folder):
    found = History(folder)
    found.refresh()
    return found


def test_scores_survive_the_file_and_the_bar():
    assert share_to_score(0.5, "0.0") == Cp(0)
    assert share_to_score(1.0, "M3") == Mate(3) and share_to_score(0.0, "M2") == Mate(-2)
    assert abs(share_to_score(0.6176, "1.3").score() - 130) <= 1


def test_record_of_a_gambit(tmp_path):
    play(tmp_path, LINE + " Nf3", chess.WHITE, {13: Cp(900)})
    play(tmp_path, LINE + " Nf3", chess.WHITE, {13: Cp(-900)})
    play(tmp_path, LINE + " Nf3", chess.WHITE, {13: Mate(2)})
    play(tmp_path, LINE + " Nf3", chess.BLACK, {13: Cp(-900)})  # they played it, not you
    play(tmp_path, "e4 c6", chess.WHITE, {2: Cp(900)})  # too short to count
    found = history(tmp_path)
    assert found.record(ALIEN) == Record(won=2, lost=1)
    assert found.total() == Record(won=3, lost=1)
    assert found.best_first(gambits())[0] == ALIEN


def test_checkmate_needs_no_score(tmp_path):
    play(tmp_path, "a3 a6 h3 h6 b3 b6 f3 e5 g4 Qh4#", chess.BLACK, {1: Cp(0)})
    assert history(tmp_path).total() == Record(won=1)


def test_remembers_a_move_that_cost_a_lot(tmp_path):
    moves = "e4 e5 Nf3 Nc6 Bc4 Nd4 Nxe5 Qg5 Nxf7 Qxg2 Rf1 Qxe4+"
    play(tmp_path, moves, chess.WHITE, {6: Cp(100), 7: Cp(-250), 8: Cp(-250)})
    board = chess.Board()
    for san in moves.split()[:6]:
        board.push_san(san)
    found = history(tmp_path)
    assert found.slip(board).san == "Nxe5"
    assert found.slip(chess.Board()) is None


def test_other_files_are_skipped(tmp_path):
    (tmp_path / "old.pgn").write_text('[Event "?"]\n\n1. e4 e5 *\n')
    (tmp_path / "broken.pgn").write_bytes(b"\xff\xfe\x00")
    (tmp_path / "empty.pgn").write_text("")
    assert history(tmp_path).total().games == 0
    assert history(tmp_path / "missing").total().games == 0


@pytest.mark.parametrize("record, expected", [(Record(), 0.5), (Record(1), 2 / 3), (Record(0, 1), 1 / 3)])
def test_a_few_games_count_only_a_little(record, expected):
    assert record.promise == pytest.approx(expected)
