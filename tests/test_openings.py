import chess
import pytest

from chess_recorder.openings import Plan, gambits, opening_name, search


def named(name):
    return next(g for g in gambits() if g.name == name)


def test_every_gambit_is_legal_and_ends_with_its_own_player():
    for gambit in gambits():
        assert len(gambit.sans()) == len(gambit.moves)
        assert (len(gambit.moves) % 2 == 1) == gambit.white
        assert gambit.idea and gambit.rating in ("Sound", "Tricky", "Risky")


def test_alien_gambit():
    alien = named("Alien Gambit")
    assert alien.against == "Caro-Kann" and alien.white and alien.sans()[-1] == "Nxf7"
    assert alien.rating == "Risky"


def test_move_order_does_not_matter():
    plan = Plan([named("Alien Gambit").key])
    board = chess.Board()
    for san in ("d4", "d5", "e4", "c6"):
        board.push_san(san)
    assert board.san(plan.next(board).move) == "Nc3"


def test_only_for_the_side_that_plays_it():
    plan = Plan([named("Englund Gambit").key])
    board = chess.Board()
    assert plan.next(board) is None
    board.push_san("d4")
    assert board.san(plan.next(board).move) == "e5"


def test_the_newest_gambit_wins_a_clash_and_off_means_off():
    alien, queens = named("Alien Gambit"), named("Queen's Gambit")
    plan, board = Plan([alien.key]), chess.Board()
    plan.set(queens.key, True)
    assert plan.next(board).gambit.name == "Queen's Gambit"
    plan.set(queens.key, False)
    assert plan.next(board).gambit.name == "Alien Gambit"
    plan.set(alien.key, False)
    assert plan.next(board) is None


def test_damaged_settings_are_ignored():
    assert Plan(["nonsense", "e2e5", ""]).next(chess.Board()) is None


@pytest.mark.parametrize("words, expected", [
    ("alien", "Alien Gambit"), ("caro kann", "Alien Gambit"), ("najdorf", "Najdorf"),
    ("goring", "Göring Gambit"), ("HUBSCH", "Hübsch Gambit")])
def test_search(words, expected):
    assert any(expected in g.name for g in search(words))


def test_names():
    board = chess.Board()
    assert opening_name(board) == ""
    for san in ("e4", "c6"):
        board.push_san(san)
    assert opening_name(board) == "Caro-Kann Defense"


def test_search_for_one_side():
    for side in (True, False):
        assert all(g.white == side for g in search("", white=side))
        assert all(g.white == side for g in search("gambit", white=side))
    assert len(search("", white=True)) + len(search("", white=False)) == len(gambits())


def test_no_gambit_is_there_twice():
    assert len({g.key for g in gambits()}) == len({g.name for g in gambits()}) == len(gambits())
    assert all(g.score is not None and g.idea and g.against for g in gambits())
