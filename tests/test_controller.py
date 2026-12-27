"""Runs the whole loop against a pretend chess site and a scripted engine."""
from concurrent.futures import Future

import chess
import pytest

from chess_recorder.controller import Controller, Options
from chess_recorder.engine import Suggestion
from chess_recorder.overlay import arrow_mask
from chess_recorder.tracker import GameTracker
from chess_recorder.vision import square_at

from conftest import draw


class Site:
    """A chess site: draws its board, with our arrow on top, and takes clicks."""

    def __init__(self, bottom=chess.WHITE, fen=chess.STARTING_FEN):
        self.board, self.bottom = chess.Board(fen), bottom
        self.arrow, self.shown, self.ignore_clicks, self.played = None, [], 0, []

    def grab(self):
        image = draw(self.board, self.bottom, side=384)
        if self.arrow:
            covered = arrow_mask(*self.arrow)
            image[covered] = (255, 140, 20)
        return image

    def show(self, start, end):
        self.arrow = (start, end)
        self.shown.append(self.arrow)
        return arrow_mask(start, end)

    def hide(self):
        self.arrow = None

    def play(self, start, end, promotion, drag):
        assert self.arrow is None, "the arrow must be gone before clicking"
        self.played.append((start, end, promotion))
        if self.ignore_clicks:
            self.ignore_clicks -= 1
            return
        a, b = (square_at(r * 8 + c, self.bottom) for c, r in (start, end))
        self.board.push(self.board.find_move(a, b))


class FirstMoveEngine:
    def suggest(self, board, seconds):
        future = Future()
        move = sorted(board.legal_moves, key=lambda m: (not m.promotion, m.uci()))[0]
        future.set_result(Suggestion(move, board.san(move), "+0.00"))
        return future


class Clock:
    def __init__(self, controller):
        self.now, self.controller = 100.0, controller

    def run(self, seconds):
        for _ in range(round(seconds / 0.15)):
            self.now += 0.15
            self.controller.tick(self.now)


@pytest.fixture
def make(tmp_path):
    def build(site, **options):
        controller = Controller(site.grab, site, site.play, FirstMoveEngine(),
                                GameTracker(tmp_path / "games"), Options(**options),
                                tmp_path / "pieces.npz")
        return controller, Clock(controller)
    return build


def test_arrow_waits_then_follows_the_game(make):
    site = Site()
    controller, clock = make(site, arrow_delay=3)
    clock.run(2.4)
    assert site.arrow is None
    clock.run(1.5)
    assert site.arrow == ((0, 6), (0, 5))  # a2a3
    clock.run(3)
    assert len(site.shown) == 1  # steady, no flicker
    site.board.push_san("a3")  # hidden mostly under the arrow
    clock.run(1.5)
    assert site.arrow is None and controller.tracker.moves_text() == "1. a3"
    clock.run(5)
    assert site.arrow is None  # Black is not ours
    site.board.push_san("e5")
    clock.run(5)
    assert site.arrow and controller.tracker.moves_text() == "1. a3 e5"


def test_black_at_the_bottom(make):
    site = Site(chess.BLACK)
    controller, clock = make(site, arrow_delay=0)
    clock.run(2)
    assert site.arrow is None and controller.bottom == chess.BLACK
    site.board.push_san("e4")
    clock.run(2)
    assert site.arrow == ((7, 6), (7, 4))  # a7a5 seen from Black's side


def test_auto_move_plays_only_our_side(make):
    site = Site()
    controller, clock = make(site, arrow_delay=1, auto_move=True)
    clock.run(5)
    assert [m.uci() for m in site.board.move_stack] == ["a2a3"]
    clock.run(8)
    assert len(site.played) == 1 and controller.options.auto_move
    site.board.push_san("e5")
    clock.run(5)
    assert len(site.board.move_stack) == 3


def test_auto_move_retries_once_then_stops(make):
    site = Site()
    site.ignore_clicks = 1  # the first click only focuses the browser
    controller, clock = make(site, arrow_delay=0, auto_move=True)
    clock.run(8)
    assert len(site.played) == 2 and len(site.board.move_stack) == 1

    site = Site()
    site.ignore_clicks = 99
    controller, clock = make(site, arrow_delay=0, auto_move=True)
    clock.run(20)
    assert len(site.played) == 2
    assert not controller.options.auto_move and "Auto-move is off" in controller.auto_problem


def test_flipping_the_board_keeps_the_game(make):
    site = Site()
    controller, clock = make(site, arrow_delay=99)
    clock.run(1)
    for san in ("e4", "e5", "Nf3"):
        site.board.push_san(san)
        clock.run(1)
    site.bottom = chess.BLACK
    clock.run(6)
    assert controller.bottom == chess.BLACK
    assert controller.tracker.moves_text() == "1. e4 e5 2. Nf3"


def test_promotion_menu_square(make):
    make(Site())[1].run(1)  # learn the pieces first
    site = Site(fen="8/P6k/8/8/8/8/8/K7 w - - 0 1")
    controller, clock = make(site, arrow_delay=0, auto_move=True)
    clock.run(3)
    start, end, promotion = site.played[0]
    assert (start, end) == ((0, 1), (0, 0))
    assert promotion == (0, 3)  # bishop, fourth in the menu


MIDDLE = "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3"


def test_unknown_pieces_ask_for_a_new_game(make):
    site = Site(fen=MIDDLE)
    controller, clock = make(site)
    controller.standard.templates = []  # as if the site used its own pieces
    clock.run(5)
    assert controller.title == "Open a new game" and not site.shown


def test_standard_pieces_work_in_the_middle_of_a_game(make):
    site = Site(fen=MIDDLE)
    controller, clock = make(site)
    clock.run(2)
    assert site.arrow and controller.title == "Pawn to a3"


def test_joining_as_black_on_whites_turn_sorts_itself_out(make):
    site = Site(chess.BLACK, fen=MIDDLE)
    controller, clock = make(site)
    clock.run(2)
    assert site.arrow  # assumes it is our turn
    site.board.push_san("Bb5")
    clock.run(3)
    assert controller.tracker.board.turn == chess.BLACK and site.arrow
    assert controller.tracker.board.fen().split()[0] == site.board.fen().split()[0]
