"""Runs the whole loop against a pretend chess site and a scripted engine."""
import random
from concurrent.futures import Future

import chess
import chess.svg
import cv2
import numpy as np
import pytest
from PySide6.QtCore import QByteArray
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

from chess_recorder import controller as controller_module
from chess_recorder.ai import LABELS
from chess_recorder.controller import MOUSE_TIME, WAY_BACK, Controller, Options
from chess_recorder.engine import Analysis
from chess_recorder.history import History
from chess_recorder.openings import gambits, replies
from chess_recorder.overlay import Arrow, arrow_mask
from chess_recorder.tracker import GameTracker
from chess_recorder.vision import cell_of, square_at

from conftest import draw


class Site:
    """A chess site: draws its board, with our arrow on top, and takes clicks."""

    def __init__(self, bottom=chess.WHITE, fen=chess.STARTING_FEN):
        self.board, self.bottom = chess.Board(fen), bottom
        self.arrow, self.shown, self.ignore_clicks, self.played = None, [], 0, []
        self.bar = self.drawn = None
        self.results = []
        self.popup = None  # columns and rows it covers: x, y, width, height

    def grab(self):
        key = (self.board.fen(), len(self.board.move_stack), self.bottom)
        if key != self.drawn:
            self.drawn, self.picture = key, draw(self.board, self.bottom, side=384)
        image = self.on_top(self.picture.copy())
        if self.arrow:
            image[self.covered] = (255, 140, 20)
        if self.popup:
            x, y, wide, high = (int(n * 48) for n in self.popup)
            image[y:y + high, x:x + wide] = (38, 36, 33)
        return image

    def on_top(self, image):
        return image

    def show_arrow(self, best, gambit, second):
        self.gambit, self.takes, self.second = gambit, best[2], second and second[:2]
        self.arrow = best[:2]
        self.shown.append(self.arrow)
        self.covered = arrow_mask([Arrow(start, end, takes=takes)
                                   for start, end, takes in filter(None, (best, second))])
        return self.covered

    def hide_arrow(self):
        self.arrow = None

    def show_bar(self, share, label, bottom):
        self.bar = (round(share, 2), label, bottom)

    def hide_bar(self):
        self.bar = None

    def show_result(self, won, bottom):
        self.results.append((won, bottom))

    def play(self, start, end, promotion, drag):
        done = Future()
        done.set_result(None)
        self.played.append((start, end, promotion, drag))
        if self.ignore_clicks:
            self.ignore_clicks -= 1
            return done
        a, b = (square_at(r * 8 + c, self.bottom) for c, r in (start, end))
        self.board.push(self.board.find_move(a, b))
        return done


class FirstMoveEngine:
    """Always likes the first move in the alphabet; White is a bit better."""

    error, final, elo, think_time = "", True, None, 0.8

    def watch(self, board):
        self.board = board.copy(stack=False)

    def look(self, board):
        if self.board.fen() != board.fen():
            return None
        move = sorted(board.legal_moves, key=lambda m: (not m.promotion, m.uci()))[0]
        return Analysis(move, 0.6, "1.1", self.final)


class Clock:
    def __init__(self, controller):
        self.now, self.controller, self.step = 100.0, controller, 0.05

    def run(self, seconds):
        for _ in range(round(seconds / self.step)):
            self.now += self.step
            self.controller.tick(self.now)


@pytest.fixture
def make(tmp_path):
    def build(site, **options):
        controller = Controller(site.grab, site, site.play, FirstMoveEngine(),
                                GameTracker(tmp_path / "games"), Options(**options),
                                tmp_path / "pieces.npz")
        site.clock = Clock(controller)
        return controller, site.clock
    return build


def test_arrow_is_quick_and_follows_the_game(make):
    site = Site()
    controller, clock = make(site)
    clock.run(0.3)
    assert site.arrow == ((0, 6), (0, 5))  # a2a3
    clock.run(3)
    assert len(site.shown) == 1  # steady, no flicker
    site.board.push_san("a3")  # mostly under the arrow
    clock.run(0.5)
    assert site.arrow is None and controller.tracker.moves_text() == "1. a3"
    clock.run(3)
    assert site.arrow is None and controller.title == "Their turn"
    site.board.push_san("e5")
    clock.run(0.5)
    assert site.arrow and controller.tracker.moves_text() == "1. a3 e5"


def test_a_better_move_replaces_the_arrow(make):
    site = Site()
    controller, clock = make(site)
    clock.run(0.5)
    better = Analysis(chess.Move.from_uci("g1f3"), 0.6, "1.1", True)
    controller.engine.look = lambda _board: better
    clock.run(1)
    assert site.shown == [((0, 6), (0, 5)), ((6, 7), (5, 5))]


def test_the_arrow_knows_whether_it_takes_a_piece(make):
    site = Site()
    controller, clock = make(site)
    for move, takes in (("e2e4", False), ("e4d5", True)):
        best = Analysis(chess.Move.from_uci(move), 0.6, "1.1", True)
        controller.engine.look = lambda board, best=best: best if best.move in board.legal_moves else None
        clock.run(0.6)
        assert site.arrow and site.takes == takes
        site.board.push_uci(move)
        clock.run(0.6)
        if not takes:
            site.board.push_san("d5")
            clock.run(0.6)


def test_new_game_as_black_after_one_as_white(make):
    """White opened before the starting position was ever seen."""
    site = Site()
    controller, clock = make(site)
    clock.run(0.5)
    for san in ("e4", "e5", "Nf3", "Nc6"):
        site.board.push_san(san)
        clock.run(0.5)
    site.board, site.bottom, site.shown = chess.Board(), chess.BLACK, []
    site.board.push_san("d4")
    clock.run(0.6)
    assert controller.bottom == chess.BLACK
    assert controller.tracker.moves_text() == "1. d4"
    assert site.shown == [((7, 6), (7, 4))]  # a7a5, a black pawn from the bottom


@pytest.mark.parametrize("bottom", [chess.WHITE, chess.BLACK])
def test_only_ever_shows_the_bottom_side(make, bottom):
    site = Site(bottom, fen="r2q1rk1/ppp2ppp/2npbn2/2b1p3/2B1P3/2NPBN2/PPP2PPP/R2Q1RK1 w - - 0 9")
    controller, clock = make(site)
    for uci in ("d1d2", "d8d7", "a1d1", "a8d8", "h2h3", "h7h6"):
        site.board.push_uci(uci)
        clock.run(0.6)
        for start, _end in site.shown:
            man = site.board.piece_at(square_at(start[1] * 8 + start[0], bottom))
            assert man is None or man.color == bottom
        assert (site.arrow is not None) == (site.board.turn == bottom)
        site.shown.clear()


def test_wrong_colour_button(make):
    site = Site(chess.BLACK, fen="8/P6P/6R1/8/2p2k2/3p4/3K4/3B4 b - - 0 49")
    controller, clock = make(site)
    clock.run(0.5)
    before = controller.bottom
    controller.swap_side(clock.now)
    clock.run(1)
    assert controller.bottom != before and controller.tracker.synced


def test_a_wrong_guess_in_an_endgame_corrects_itself(make):
    site = Site(chess.BLACK, fen="8/P6P/6R1/8/2p2k2/3p4/3K4/3B4 w - - 0 49")
    controller, clock = make(site)
    clock.run(0.5)
    controller.reset_view()  # as if the guess had been wrong
    controller.bottom, controller._oriented = chess.WHITE, True
    controller.tracker.synced = False
    clock.run(0.5)
    assert controller.bottom == chess.WHITE
    site.board.push_uci("a7a8q")
    clock.run(0.6)
    assert controller.bottom == chess.BLACK


def test_the_bar_shows_our_side(make):
    site = Site(chess.BLACK)
    make(site)[1].run(1)
    assert site.bar == (0.4, "1.1", chess.BLACK)


def test_black_at_the_bottom(make):
    site = Site(chess.BLACK)
    controller, clock = make(site)
    clock.run(2)
    assert site.arrow is None and controller.bottom == chess.BLACK
    site.board.push_san("e4")
    clock.run(2)
    assert site.arrow == ((7, 6), (7, 4))  # a7a5 seen from Black's side


def test_auto_move_plays_only_our_side(make):
    site = Site()
    controller, clock = make(site, auto_move=True)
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
    controller, clock = make(site, auto_move=True)
    clock.run(8)
    assert len(site.played) == 2 and len(site.board.move_stack) == 1
    assert [drag for *_, drag in site.played] == [False, True]

    site = Site()
    site.ignore_clicks = 99
    controller, clock = make(site, auto_move=True)
    clock.run(20)
    assert len(site.played) == 2
    assert not controller.options.auto_move and "Auto-play is off" in controller.auto_problem


def test_flipping_the_board_keeps_the_game(make):
    site = Site()
    controller, clock = make(site)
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
    controller, clock = make(site, auto_move=True)
    clock.run(3)
    start, end, promotion, _drag = site.played[0]
    assert (start, end) == ((0, 1), (0, 0))
    assert promotion == (0, 3)  # bishop, fourth in the menu


MIDDLE = "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3"


def test_unreadable_pieces_say_so_instead_of_guessing(make):
    site = Site(fen=MIDDLE)
    controller, clock = make(site)
    controller.ai.read_symbols = lambda frame: ["?"] * 64
    clock.run(5)
    assert controller.title == "Can't read the board" and not site.shown


def test_works_in_the_middle_of_a_game_without_learning(make):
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


def test_the_arrow_stays_while_the_piece_is_moved(make):
    site = Site()
    controller, clock = make(site)
    clock.run(1)
    arrow, plain = site.arrow, site.grab

    def picked_up(empty):
        """The piece is selected: its square changes color, dots show where it can go."""
        image = plain()
        square = image[288:336, 0:48]
        if empty:
            square[:] = (90, 200, 200)
        else:
            pale = (abs(square.astype(int) - (99, 136, 181)).max(axis=2) < 25)
            square[pale] = (60, 190, 190)
        image[210:222, 18:30] = (90, 110, 150)
        return image

    controller.grab = lambda: picked_up(empty=False)
    clock.run(2)
    assert site.arrow == arrow and len(site.shown) == 1  # clicked
    controller.holding, controller.grab = (lambda: True), (lambda: picked_up(empty=True))
    clock.run(2)
    assert site.arrow == arrow and len(site.shown) == 1  # held in the air
    controller.holding, controller.grab = (lambda: False), plain
    site.board.push_san("a3")
    clock.run(0.6)
    assert site.arrow is None and controller.tracker.moves_text() == "1. a3"


def test_auto_play_waits_while_the_mouse_is_held(make):
    site = Site()
    controller, clock = make(site, auto_move=True)
    controller.holding = lambda: True
    clock.run(3)
    assert not site.played
    controller.holding = lambda: False
    clock.run(1)
    assert len(site.played) == 1


def test_plays_a_gambit_that_is_switched_on(make):
    site = Site()
    controller, clock = make(site)
    alien = next(g for g in gambits() if g.name == "Alien Gambit")
    controller.plan.set(alien.key, True)
    controller.think_again(clock.now)
    for ours, theirs in (("e4", "c6"), ("d4", "d5"), ("Nc3", "dxe4"), ("Nxe4", "Nf6"),
                         ("Ng5", "h6"), ("Nxf7", "Kxf7")):
        clock.run(0.7)
        move = site.board.parse_san(ours)
        assert controller.move == move and site.gambit
        assert controller.detail.startswith("Alien Gambit, move")
        site.board.push(move)
        clock.run(0.7)
        site.board.push_san(theirs)
    clock.run(0.7)
    answer = next(r for r in replies(alien) if r.move == "e8f7").answer
    assert controller.move.uci() == answer and site.gambit
    assert controller.detail == "Alien Gambit, learned reply"
    assert controller.opening == "Caro-Kann Defense: Alien Gambit"
    site.board.push_uci(answer)
    clock.run(0.7)
    site.board.push(next(m for m in site.board.legal_moves  # one nobody plays
                         if site.board.san(m) in ("a5", "Rh7", "Na6", "Qa5")))
    clock.run(0.7)
    assert not site.gambit and site.arrow  # Stockfish takes over


def test_leaves_the_gambit_when_they_play_something_else(make):
    site = Site()
    controller, clock = make(site)
    controller.plan.set(next(g for g in gambits() if g.name == "Alien Gambit").key, True)
    clock.run(0.6)
    assert site.gambit
    site.board.push_san("e4")
    clock.run(0.6)
    site.board.push_san("e5")
    clock.run(0.6)
    assert site.arrow and not site.gambit


def test_a_weaker_engine_waits_for_its_real_choice(make):
    site = Site()
    controller, clock = make(site)
    controller.engine.final = False
    controller.set_elo(250, clock.now)
    assert controller.engine.elo == 400
    controller.set_elo(800, clock.now)
    assert controller.engine.elo == 800
    clock.run(1)
    assert site.arrow is None and site.bar
    controller.engine.final = True
    clock.run(0.3)
    assert site.arrow


def test_learns_from_a_recorded_game(make, tmp_path):
    """Play a bad move, start again, and get reminded of it."""
    site = Site()
    controller, clock = make(site)
    history = controller.history = History(tmp_path / "games")
    plain = controller.engine.look

    def look(board):  # everything after g4 looks bad for White
        found = plain(board)
        return found and found._replace(white_share=0.3 if len(site.board.move_stack) > 2 else 0.6)

    controller.engine.look = look
    clock.run(0.6)
    for san in ("e4", "e5", "g4", "d5", "h4", "a5", "h5", "a4", "h6", "a3"):
        site.board.push_san(san)
        clock.run(0.6)
    history.refresh()
    assert history.total().games == 1
    site.board = chess.Board()
    clock.run(0.6)
    for san in ("e4", "e5"):
        site.board.push_san(san)
        clock.run(0.6)
    assert controller.detail == "g4 went wrong before" and site.arrow


@pytest.mark.parametrize("bottom, won", [(chess.WHITE, False), (chess.BLACK, True)])
def test_the_end_of_a_game_is_shown_once(make, bottom, won):
    site = Site(bottom)
    controller, clock = make(site)
    clock.run(0.5)
    for san in ("f3", "e5", "g4", "Qh4#"):
        site.board.push_san(san)
        clock.run(0.6)
    assert site.results == [(won, bottom)]
    assert controller.title == ("You won!" if won else "You lost")
    clock.run(8)
    assert len(site.results) == 1


def test_no_party_for_a_game_that_was_already_over(make):
    site = Site(fen="rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3")
    make(site)[1].run(2)
    assert not site.results


@pytest.mark.parametrize("pace", (0.3, 0.5, 1.0, 3.0))
def test_a_move_takes_as_long_as_the_speed_says(make, pace):
    site = Site()
    controller, clock = make(site, auto_move=True, pace=pace)
    clock.step = 0.015
    clock.run(pace + 1)
    assert len(site.played) == 1
    for reply in ("a7a6", "b7b6", "c7c6"):  # from their move on the screen to the end of ours
        site.board.push_uci(reply)
        begin, count = clock.now, len(site.played)
        while len(site.played) == count:
            clock.run(0.015)
        thinking = controller.engine.think_time
        assert abs(clock.now - begin + MOUSE_TIME - pace) < 0.04
        assert 0.04 <= thinking <= pace - MOUSE_TIME
        clock.run(1.2)


@pytest.mark.parametrize("draw_", (0.0, 0.5, 1.0))
def test_each_move_takes_a_time_from_the_range(make, monkeypatch, draw_):
    monkeypatch.setattr("random.random", lambda: draw_)
    site = Site()
    controller, clock = make(site, auto_move=True, pace=4.0, pace_max=5.0)
    assert controller.pace == pytest.approx(4.0 + draw_)
    clock.step = 0.015
    clock.run(6)
    assert len(site.played) == 1
    for reply in ("a7a6", "b7b6"):
        site.board.push_uci(reply)
        begin, count = clock.now, len(site.played)
        while len(site.played) == count:
            clock.run(0.015)
        assert abs(clock.now - begin + MOUSE_TIME - (4.0 + draw_)) < 0.04
        clock.run(1.2)


def test_the_time_is_picked_again_for_every_move(make):
    site = Site()
    controller, clock = make(site, auto_move=True, pace=4.0, pace_max=5.0)
    clock.run(7)
    picked = [controller.pace]
    for reply in ("a7a6", "b7b6", "c7c6", "d7d6"):
        site.board.push_uci(reply)
        clock.run(7)
        picked.append(controller.pace)
    assert len(site.played) == 5 and len(set(picked)) == 5
    assert all(4.0 <= seconds <= 5.0 for seconds in picked)


def test_the_shortest_time_leaves_the_engine_next_to_nothing(make):
    site = Site()
    controller, clock = make(site, auto_move=True, pace=0.1)
    clock.step = 0.015
    clock.run(1)
    site.board.push_uci("a7a6")
    begin = clock.now
    while len(site.played) < 2:
        clock.run(0.015)
    assert clock.now - begin < 0.08 and controller.engine.think_time == 0.02


def test_a_click_the_page_missed_is_repeated_as_a_drag(make):
    site = Site()
    site.ignore_clicks = 1
    controller, clock = make(site, auto_move=True, pace=0.3)
    clock.run(2.5)
    assert [move[3] for move in site.played[:2]] == [False, True]
    assert controller.tracker.moves_text() == "1. a3" and controller.options.auto_move


MATE_IN_ONE = "6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1"  # Ra8#


def with_mate(controller, move):
    controller.engine.look = lambda board: (
        Analysis(chess.Move.from_uci(move), 1.0, "M1", True) if board.turn else None)


@pytest.mark.parametrize("auto", [True, False])
@pytest.mark.parametrize("popup", [(2, 2, 4, 4), (0, 0, 8, 5)])  # in the middle, or over the king
def test_a_win_counts_even_if_a_popup_hides_it(make, auto, popup):
    site = Site(fen=MATE_IN_ONE)
    controller, clock = make(site, auto_move=auto, pace=0.5)
    with_mate(controller, "a1a8")
    if auto:
        while not site.played:
            clock.run(0.05)
    else:
        clock.run(1)
        site.board.push_uci("a1a8")
    clock.run(0.25)
    site.popup = popup
    clock.run(2)
    assert site.results == [(True, chess.WHITE)] and controller.title == "You won!"
    assert controller.tracker.board.is_checkmate()


def test_a_loss_counts_even_if_a_popup_hides_it(make):
    site = Site(bottom=chess.BLACK, fen="6k1/5ppp/8/8/8/8/r4PPP/R5K1 w - - 0 1")
    controller, clock = make(site)
    clock.run(1)
    site.board.push_uci("a1a2")
    clock.run(1)
    site.board.push_uci("g8h8")
    clock.run(1)
    site.board.push_uci("a2a8")
    site.popup = (3, 2, 4, 4)  # at once
    clock.run(2)
    assert site.results == [(False, chess.BLACK)]


@pytest.mark.parametrize("popup", [(2, 2, 4, 4), (0, 2, 8, 6), (0, 0, 8, 8), (0, 6, 3, 2), (0, 7, 2, 1),
                                   (0, 0, 2, 8), (0, 0, 4, 2)])
def test_a_popup_in_the_middle_of_a_game_is_not_the_end(make, popup):
    site = Site(fen=MATE_IN_ONE)
    controller, clock = make(site)
    with_mate(controller, "a1a8")
    clock.run(1)
    site.popup = popup
    clock.run(3)
    assert not site.results and not controller.tracker.board.is_game_over()
    site.popup = None
    clock.run(2)
    assert site.arrow and not site.results


def test_a_menu_over_the_board_does_not_take_the_pieces_away(make):
    site = Site(fen="r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3")
    controller, clock = make(site)
    clock.run(1)
    before = controller.tracker.board.piece_map()
    site.popup = (0, 4, 4, 3)  # over eight white pawns and a knight, not over a king
    clock.run(4)
    assert controller.lost and controller.tracker.board.piece_map() == before
    site.popup = None
    site.board.push_san("Bb5")
    clock.run(1.5)
    assert not controller.lost and controller.tracker.board.peek().uci() == "f1b5"


def test_starting_with_a_menu_over_the_board(make):
    site = Site(fen="r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3")
    site.popup = (0, 4, 4, 3)
    controller, clock = make(site)
    clock.run(3)
    assert controller.lost and site.arrow is None
    site.popup = None
    clock.run(1)
    assert controller.tracker.board.piece_map() == site.board.piece_map() and site.arrow


def test_a_move_waits_until_the_button_is_up(make):
    site = Site()
    controller, clock = make(site, auto_move=True)
    controller.holding = lambda: True  # the user drags something
    clock.run(8)
    assert not site.played and controller.options.auto_move
    real, tries = site.play, []

    def play(*move):  # and pressed it again just before we began
        tries.append(move)
        return app_future(False) if len(tries) < 4 else real(*move)

    controller.holding, controller.play = (lambda: False), play
    clock.run(1)
    assert [move[3] for move in site.played] == [False] and controller.options.auto_move
    assert controller.tracker.moves_text() == "1. a3"


def test_a_slow_computer_starts_its_moves_earlier(make):
    site = Site()
    controller, clock = make(site, auto_move=True, pace=0.5)
    clock.step = 0.015
    real, late = site.play, []

    def play(*move):
        """The clicks take 0.09 s longer than they should."""
        real(*move)
        done = clock.now + MOUSE_TIME + 0.09
        late.append(done - WAY_BACK - controller._turn_since - 0.5)
        return app_future(done)

    controller.play = play
    for reply in ("a6", "b6", "c6", "d6", "e6", "f6"):
        clock.run(1)
        site.board.push_san(reply)
    clock.run(1)
    assert len(late) == 7 and late[0] > 0.05
    assert all(abs(seconds) < 0.02 for seconds in late[4:])
    controller._behind = 0.0
    controller._due, controller._playing = clock.now - 5, app_future(clock.now)
    controller._finish_playing(clock.now)
    assert controller._behind == 0  # five seconds is not the computer's fault


def thinks(controller, **answers):
    """The engine's answer can be changed from the test."""
    state = {"best": "e2e4", "second": "d2d4", "final": True, **answers}

    def look(board):
        best, second = (chess.Move.from_uci(state[name]) for name in ("best", "second"))
        return Analysis(best, 0.6, "0.3", state["final"], second) if best in board.legal_moves else None

    controller.engine.look = look
    return state


def test_the_second_arrow_shows_only_when_wanted(make):
    site = Site()
    controller, clock = make(site)
    thinks(controller)
    clock.run(0.5)
    assert site.arrow == ((4, 6), (4, 4)) and site.second is None and controller.engine.lines == 1
    controller.options.second = True
    controller.think_again(clock.now)
    clock.run(0.5)
    assert site.arrow == ((4, 6), (4, 4)) and site.second == ((3, 6), (3, 4))
    assert controller.engine.lines == 2


def test_the_second_arrow_does_not_jump_about(make):
    site = Site()
    controller, clock = make(site, second=True)
    state = thinks(controller, final=False)
    clock.run(0.5)
    count = len(site.shown)
    state["second"] = "c2c4"
    clock.run(0.5)
    assert len(site.shown) == count and site.second == ((3, 6), (3, 4))
    state["final"] = True
    clock.run(0.5)
    assert site.second == ((2, 6), (2, 4)) and len(site.shown) == count + 1


@pytest.mark.parametrize("played", ("e4", "d4", "Nf3", "a3"))
def test_every_move_is_noticed_with_two_arrows(make, played):
    site = Site()
    controller, clock = make(site, second=True)
    thinks(controller)
    clock.run(1)
    site.board.push_san(played)
    clock.run(0.6)
    assert controller.tracker.moves_text() == f"1. {played}" and site.arrow is None


def app_future(value):
    done = Future()
    done.set_result(value)
    return done


@pytest.mark.parametrize("pace", (0.3, 1.0))
def test_auto_play_keeps_up_with_an_opponent_who_answers_at_once(make, pace):
    site = Site()
    controller, clock = make(site, auto_move=True, pace=pace)
    clock.step, played = 0.015, controller.play

    def play(*move):
        done = played(*move)
        site.board.push(sorted(site.board.legal_moves, key=chess.Move.uci)[-1])  # a premove
        return done

    controller.play = play
    clock.run(8)
    assert controller.options.auto_move and len(site.played) >= 7 / (pace + 0.5)
    moves = controller.tracker.board.move_stack
    assert moves == site.board.move_stack[:len(moves)] and len(moves) >= 2 * len(site.played) - 2


def test_full_strength_gets_the_most_time(make):
    for elo, seconds in ((None, 2.0), (1500, 0.8)):
        controller, clock = make(Site())
        controller.engine.elo = elo
        clock.run(0.5)
        assert controller.engine.think_time == seconds


# ------------------------------------------------- boards that never rest


def paper(site):
    """Where the squares themselves show, and not a man, 0/1."""
    if site.drawn == site.papered:
        return site.bare
    cells = site.picture.reshape(8, 48, 8, 48, 3).astype(int)
    bare = np.abs(cells - cells[:, 3:4, :, 44:45]).max(axis=4) < 12
    site.papered, site.bare = site.drawn, bare.reshape(384, 384, 1)
    return site.bare


Y, X = np.mgrid[-1:1:48j, -1:1:48j]
SPIRAL = 3 * np.arctan2(Y, X) + 5 * np.hypot(X, Y)


def swirl(image, now, site):
    """Light turns round behind the man that moved last, and on an empty square."""
    bare = paper(site)
    for column, row in {(3, 4)} | ({cell_of(site.board.peek().to_square, site.bottom)}
                                   if site.board.move_stack else set()):
        light = 0.5 + 0.5 * np.sin(SPIRAL + 9 * now)
        area = np.s_[row * 48:row * 48 + 48, column * 48:column * 48 + 48]
        part = (0.5 * light)[..., None] * bare[area]
        image[area] = image[area] * (1 - part) + np.array((120, 230, 90)) * part
    return image


def sparks(image, now, _site):
    """Dots everywhere and a flash of lightning, somewhere else all the time."""
    dice = random.Random(int(now * 30))
    for _ in range(40):
        cv2.circle(image, (dice.randrange(384), dice.randrange(384)), dice.choice((1, 1, 2)),
                   (230, 255, 220), -1, cv2.LINE_AA)
    x = dice.randrange(60, 320)
    bolt = [(x + dice.randrange(-20, 20), y) for y in range(140, 260, 20)]
    cv2.polylines(image, [np.array(bolt)], False, (250, 240, 200), 2, cv2.LINE_AA)
    return image


def pulse(image, now, _site):
    """All of it turns blue and back."""
    return cv2.add(image, (30 + 30 * np.sin(5.5 * now), 0, 0, 0))


def storm(image, now, site):
    return sparks(pulse(swirl(image, now, site), now, site), now, site)


class MovingSite(Site):
    def __init__(self, effect, *args, **more):
        super().__init__(*args, **more)
        self.effect, self.slide, self.hidden, self.papered = effect, None, 0, None

    def hide_arrow(self):
        self.hidden += self.arrow is not None
        super().hide_arrow()

    def push(self, san, seconds=0.0):
        """Play a move that takes a while to slide into place."""
        move = self.board.parse_san(san)
        man = self.board.piece_at(move.from_square)
        before = self.board.copy()
        before.remove_piece_at(move.from_square)
        self.board.push(move)
        self.slide = (draw(before, self.bottom, side=384, highlight=False), sprite(man), move,
                      self.clock.now, seconds)

    def on_top(self, image):
        now = self.clock.now if hasattr(self, "clock") else 0.0
        if self.slide:
            picture, man, move, begin, seconds = self.slide
            part = (now - begin) / seconds if seconds else 1.0
            if part < 1:
                a, b = (np.array(cell_of(s, self.bottom)) * 48 for s in (move.from_square,
                                                                        move.to_square))
                x, y = np.rint(a + (b - a) * part).astype(int)
                image = picture.copy()
                area = image[y:y + 48, x:x + 48]
                area[:] = area * (1 - man[..., 3:] / 255) + man[..., :3]
            else:
                self.slide = None
        return self.effect(image, now, self) if self.effect else image


def sprite(man):
    image = QImage(48, 48, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    painter = QPainter(image)
    QSvgRenderer(QByteArray(chess.svg.piece(man).encode())).render(painter)
    painter.end()
    return np.frombuffer(image.constBits(), np.uint8).reshape(48, 48, 4).astype(float)


def until(clock, done, limit=3.0):
    """Seconds until `done`. Fails if that takes too long."""
    begin = clock.now
    while not done():
        assert clock.now - begin < limit, "it never happened"
        clock.run(clock.step)
    return clock.now - begin


class Smudges:
    """Makes the network unsure about some squares: {square: {"P": 0.5, ".": 0.4}}.

    Stands between the network and the app, so that the tests do not depend on what it can read.
    """

    def __init__(self, controller, site, squares=()):
        self.squares, self.site, self.count = dict(squares), site, 0
        self.only_with_arrow = False
        self.plain, controller.ai.probabilities = controller.ai.probabilities, self

    def __call__(self, board):
        self.count += 1
        table = self.plain(board)
        if not self.only_with_arrow or self.site.arrow:
            for name, chances in self.squares.items():
                column, row = cell_of(chess.parse_square(name), self.site.bottom)
                table[row * 8 + column] = 0.001
                for label, chance in chances.items():
                    table[row * 8 + column, LABELS.index(label)] = chance
        return table


@pytest.mark.parametrize("effect", [swirl, sparks, pulse, storm])
def test_a_board_that_never_rests_is_read_and_keeps_its_arrow(make, effect):
    site = MovingSite(effect)
    controller, clock = make(site)
    clock.step = 0.04
    assert until(clock, lambda: site.arrow) < 1
    clock.run(4)
    assert len(site.shown) == 1 and not site.hidden  # no flicker
    site.push("a3", 0.2)  # mostly under the arrow
    assert until(clock, lambda: controller.tracker.board.move_stack) < 0.8
    clock.run(1)
    assert site.arrow is None and controller.title == "Their turn"


GAME = "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6 Be3 e5 Nb3 Be6 Qd2 Be7 O-O-O O-O".split()


@pytest.mark.parametrize("bottom", [chess.WHITE, chess.BLACK])
@pytest.mark.parametrize("effect, step, moves", [
    (swirl, 0.04, 8), (sparks, 0.04, 8), (pulse, 0.04, 8), (storm, 0.04, 18),
    (swirl, 0.015, 4), (pulse, 0.015, 4), (storm, 0.015, 8)])
def test_a_whole_game_on_a_board_that_never_rests(make, effect, bottom, step, moves):
    site = MovingSite(effect, bottom)
    controller, clock = make(site)
    clock.step = step
    until(clock, lambda: controller.tracker.synced and controller.title)
    for count, san in enumerate(GAME[:moves], 1):
        clock.run(0.25)
        site.shown.clear()
        site.push(san, 0.2)
        taken = until(clock, lambda: len(controller.tracker.board.move_stack) >= count, 1.5)
        assert taken < 0.8
        assert controller.tracker.board.move_stack == site.board.move_stack  # nothing made up
        clock.run(0.3)
        assert (site.arrow is not None) == (site.board.turn == bottom)
        assert len(site.shown) == (site.board.turn == bottom)
    assert not controller.lost


@pytest.mark.parametrize("effect", [None, swirl, storm])
@pytest.mark.parametrize("fen, move, seconds", [
    (chess.STARTING_FEN, "e4", 0.6), (chess.STARTING_FEN, "Nf3", 0.5),
    ("7k/8/8/8/8/8/5PPP/R6K w - - 0 1", "Ra7", 0.3),
    ("7k/8/8/8/8/8/5PPP/R6K w - - 0 1", "Ra7", 1.2),
    ("6k1/8/8/8/8/8/5PPP/B6K w - - 0 1", "Be5", 0.5)])
def test_a_piece_on_its_way_is_not_a_position(make, effect, fen, move, seconds):
    site = MovingSite(effect, fen=fen)
    controller, clock = make(site)
    thinks_nothing(controller)
    clock.step = 0.015
    clock.run(1.2)
    known = controller.tracker.board.fen()
    assert controller.tracker.synced
    site.push(move, seconds)
    clock.run(0.03)
    while site.slide:  # its last few pixels make no difference
        clock.run(0.015)
        assert controller.tracker.board.fen() in (known, site.board.fen())
    until(clock, lambda: controller.tracker.board.fen() != known, 0.5)
    assert controller.tracker.board.move_stack == site.board.move_stack


def thinks_nothing(controller):
    controller.engine.look = lambda _board: None


def test_auto_play_keeps_its_time_on_a_board_that_never_rests(make):
    site = MovingSite(storm)
    controller, clock = make(site, auto_move=True, pace=0.6)
    clock.step = 0.015
    until(clock, lambda: site.played)
    for reply in ("a6", "b6", "Nc6", "e5", "Qe7"):
        clock.run(0.5)
        count = len(site.played)
        site.push(reply)
        taken = until(clock, lambda: len(site.played) > count)
        assert abs(taken + MOUSE_TIME - 0.6) < 0.08
    clock.run(1)
    assert controller.tracker.board.move_stack == site.board.move_stack
    assert controller.options.auto_move and len(site.played) == 6


def test_the_arrow_stays_while_a_piece_is_dragged_over_a_moving_board(make):
    site = MovingSite(swirl)
    controller, clock = make(site)
    clock.step = 0.04
    clock.run(1)
    controller.holding = lambda: True
    site.push("e4", 3)  # by hand, and slowly
    clock.run(2.9)
    assert site.arrow and not site.hidden and not controller.tracker.board.move_stack
    clock.run(0.2)
    controller.holding = lambda: False
    until(clock, lambda: controller.tracker.board.move_stack, 0.6)
    assert controller.tracker.moves_text() == "1. e4"


@pytest.mark.parametrize("effect", [None, swirl])
@pytest.mark.parametrize("bottom", [chess.WHITE, chess.BLACK])
def test_a_badge_over_the_piece_that_moved(make, effect, bottom):
    """Sites put a star on the piece that moved last, and then nobody can tell what it is."""
    site = MovingSite(effect, bottom)
    controller, clock = make(site)
    clock.step = 0.04
    smudges = Smudges(controller, site)
    until(clock, lambda: controller.tracker.synced)
    for count, san in enumerate(GAME, 1):
        clock.run(0.2)
        site.shown.clear()
        site.push(san, 0.2)
        move = site.board.peek()
        man = site.board.piece_at(move.to_square).symbol()
        smudges.squares = {chess.square_name(move.to_square): {man: 0.5, "Q": 0.3, "b": 0.15}}
        if count % 3 == 0:  # and something on an empty square, and on the king
            smudges.squares.update(h5={".": 0.6, "p": 0.3}, **{
                chess.square_name(site.board.king(chess.BLACK)): {"k": 0.5, "r": 0.4}})
        assert until(clock, lambda: len(controller.tracker.board.move_stack) >= count, 1.5) < 0.8
        assert controller.tracker.board.move_stack == site.board.move_stack
        clock.run(0.3)
        assert len(site.shown) == (site.board.turn == bottom)
    assert not controller.lost


@pytest.mark.parametrize("effect", [None, swirl])
def test_an_unclear_square_never_makes_up_a_move(make, effect):
    site = MovingSite(effect)
    controller, clock = make(site)
    clock.run(1)
    smudges = Smudges(controller, site)
    for squares in ({"e2": {"P": 0.5, ".": 0.4}, "e4": {".": 0.5, "P": 0.4}},
                    {"g1": {".": 0.6, "N": 0.3}, "f3": {"q": 0.6}},
                    {"d1": {"K": 0.5, "q": 0.4}, "e1": {"Q": 0.5}},
                    {"a2": {"P": 0.3}, "b2": {"B": 0.5}, "c2": {".": 0.5}, "d2": {"p": 0.5}}):
        smudges.squares = squares
        site.popup = (3, 3, 0.2, 0.2)  # so that it looks again
        clock.run(2)
        site.popup = None
        clock.run(2)
        assert not controller.tracker.board.move_stack and site.board.fen() == chess.STARTING_FEN
    smudges.squares = {}
    clock.run(1)
    assert site.arrow and not controller.lost


def test_too_many_unclear_squares_are_refused(make):
    site = Site()
    controller, clock = make(site)
    clock.run(1)
    Smudges(controller, site, {f"{file}2": {"P": 0.5} for file in "abcdefgh"})
    site.board.push_san("e4")
    clock.run(3)
    assert controller.lost and not controller.tracker.board.move_stack


@pytest.mark.parametrize("effect", [None, sparks])
def test_without_a_known_position_nothing_is_filled_in(make, effect):
    site = MovingSite(effect, fen=MIDDLE)
    controller, clock = make(site)
    smudges = Smudges(controller, site, {"c3": {".": 0.6, "N": 0.3}})
    clock.run(4)
    assert controller.lost and not controller.tracker.synced and not site.shown
    smudges.squares = {}
    site.popup = (3, 3, 0.2, 0.2)  # so that it looks again
    clock.run(1)
    assert site.arrow


def test_sparks_are_looked_past_by_reading_more_than_once(make):
    """Each time another square is unclear, so that no single picture can be read."""
    site = MovingSite(swirl, fen=MIDDLE)
    controller, clock = make(site)
    smudges = Smudges(controller, site)
    plain, names = controller.ai.probabilities, ("c6", "e4", "g8", "b2")

    def reads(board):
        smudges.squares = {names[smudges.count % 4]: {"q": 0.5, ".": 0.4}}
        return plain(board)

    controller.ai.probabilities = reads
    assert until(clock, lambda: site.arrow) < 1.5
    assert controller.tracker.board.piece_map() == site.board.piece_map()


def test_a_misreading_under_the_arrow_does_not_make_it_flicker(make):
    site = MovingSite(swirl)
    controller, clock = make(site)
    clock.step = 0.04
    smudges = Smudges(controller, site, {"a2": {".": 0.99}})  # a man that seems to be gone
    smudges.only_with_arrow = True
    clock.run(6)
    assert len(site.shown) <= 3 and site.arrow
    smudges.squares = {}
    site.push("a3", 0.2)
    until(clock, lambda: controller.tracker.board.move_stack)


def test_a_slow_capture_on_a_sparkling_board(make):
    """The square it leaves is unclear now and then, and the man it takes stands there until the end."""
    site = MovingSite(swirl, fen="6k1/5ppp/8/3p4/8/8/3R1PPP/6K1 w - - 0 1")
    controller, clock = make(site)
    with_mate(controller, "d2d5")
    clock.step = 0.04
    clock.run(1)
    smudges = Smudges(controller, site)
    plain = controller.ai.probabilities

    def blinks(board):
        smudges.squares = {"d2": {".": 0.5, "Q": 0.3}} if smudges.count % 3 == 2 else {}
        return plain(board)

    controller.ai.probabilities = blinks
    site.shown.clear()
    site.push("Rxd5", 0.9)
    assert until(clock, lambda: controller.tracker.board.move_stack) < 1.5
    assert not site.shown and controller.tracker.board.peek().uci() == "d2d5"


def test_one_wrong_look_does_not_take_the_arrow_away(make):
    site = MovingSite(swirl)
    controller, clock = make(site)
    clock.step = 0.04
    clock.run(1)
    smudges = Smudges(controller, site)
    for name in ("a2", "e2", "g8"):
        smudges.squares = {name: {".": 0.99}}
        clock.run(0.04)
        smudges.squares = {}
        clock.run(0.4)
    assert not site.hidden and site.arrow


def test_two_flashes_apart_are_not_an_agreement(make):
    """Between them the board looked different, so neither was there to stay."""
    site = MovingSite(None)
    controller, clock = make(site)
    clock.run(0.5)
    site.board.push_san("a3")  # Black's turn, so no arrow
    clock.run(0.5)
    start = chess.Board()
    start.push_san("a3")
    readings = []
    for san in ("e5", "d5"):
        after = start.copy()
        after.push_san(san)
        readings.append(after.piece_map())
    one, flash = readings
    for tick, reading in enumerate((one, flash, one, one, flash)):
        controller._read_frame, controller._reading = np.zeros((384, 384, 3), np.uint8), reading
        believed = controller._believe(50 + 0.05 * tick, False)
    assert not believed


def test_a_slide_that_ends_as_the_glow_fades_is_still_noticed(make):
    """From then on the board hardly changes, but it is never quite the same either."""
    glow = {"on": True}

    def fading(image, now, site):
        if glow["on"]:
            return swirl(image, now, site)
        image[380:384, 200:204] = int(now * 1000) % 200
        return image

    site = MovingSite(fading, chess.BLACK)
    controller, clock = make(site)
    clock.step = 0.02
    clock.run(1)
    site.push("e4", 0.5)
    clock.run(0.46)
    glow["on"] = False
    assert until(clock, lambda: site.arrow) < 0.5


@pytest.mark.parametrize("effect", [swirl, pulse])
def test_a_menu_over_a_board_that_never_rests(make, effect):
    site = MovingSite(effect, fen=MIDDLE)
    controller, clock = make(site)
    clock.run(1.5)
    before = controller.tracker.board.piece_map()
    site.popup = (0, 4, 4, 3)
    clock.run(4)
    assert controller.lost and controller.tracker.board.piece_map() == before
    site.popup = None
    clock.run(1)
    assert not controller.lost and site.arrow
    site.push("Bb5", 0.2)
    clock.run(1)
    assert controller.tracker.board.peek().uci() == "f1b5"


@pytest.mark.parametrize("effect", [swirl, pulse])
@pytest.mark.parametrize("popup", [(2, 2, 4, 4), (0, 0, 8, 5)])
def test_a_win_counts_on_a_board_that_never_rests(make, effect, popup):
    site = MovingSite(effect, fen=MATE_IN_ONE)
    controller, clock = make(site)
    with_mate(controller, "a1a8")
    clock.step = 0.04
    clock.run(1.5)
    site.popup = popup
    clock.run(2)
    assert not site.results  # a menu is not the end
    site.popup = None
    clock.run(1)
    site.push("Ra8#")
    clock.run(0.28)
    site.popup = popup
    clock.run(2)
    assert site.results == [(True, chess.WHITE)]


@pytest.mark.parametrize("bottom", [chess.WHITE, chess.BLACK])
def test_nothing_is_worked_out_again_at_rest(make, monkeypatch, bottom):
    site = Site(bottom)
    controller, clock = make(site)
    smudges = Smudges(controller, site)
    clock.run(1)
    count, split = smudges.count, []
    monkeypatch.setattr(controller_module.cv2, "split",
                        lambda picture, real=cv2.split: split.append(1) or real(picture))
    clock.run(3)
    assert smudges.count == count
    assert len(split) == (60 if bottom else 0)  # once a look: is the arrow still right?


@pytest.mark.parametrize("effect", [None, swirl, pulse])
@pytest.mark.parametrize("popup", [(2, 2, 4, 4), (1, 2, 6, 4)])
def test_the_result_stays_while_a_window_covers_the_finished_game(make, effect, popup):
    fen = "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4"  # men under the window
    site = MovingSite(effect, fen=fen) if effect else Site(fen=fen)
    controller, clock = make(site)
    with_mate(controller, "h5f7")
    clock.step = 0.04
    clock.run(1.5)
    site.board.push_uci("h5f7")
    clock.run(1)  # the mate is seen first, the window comes later
    site.popup = popup
    clock.run(7)
    assert controller.title == "You won!" and not controller.lost
    site.popup = None
    site.board = chess.Board()  # the next game
    controller.engine = FirstMoveEngine()
    clock.run(3)
    assert controller.title != "You won!" and site.arrow
