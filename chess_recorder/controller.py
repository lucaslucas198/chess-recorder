"""The watch -> record -> suggest -> play loop, free of any window code."""
from __future__ import annotations

import random
from concurrent.futures import Future
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Protocol, Tuple, Union

import chess
import cv2
import numpy as np

from . import vision
from .ai import AiReader
from .engine import BEST_THINK_TIME, STRONGEST, THINK_TIME, WEAKEST, Engine, describe, verdict
from .history import History, share_to_score
from .openings import Plan, opening_name
from .tracker import START, GameTracker
from .vision import CELL, PieceReader, cell_of

STEADY_FOR = 0.06  # seconds without movement before the board is read
SETTLE = 0.05  # seconds for the arrow to leave the screen before reading again
MOUSE_TIME = 0.09  # seconds the pointer is away to play a move, if the computer is quick
WAY_BACK = 0.04  # seconds from the piece landing until the pointer is back
MOST_BEHIND = 0.1  # seconds it may start earlier to make up for a slow one
HURRY = 0.25  # seconds a move; below that thinking and clicking get as short as they can be
QUICK = 1.0  # seconds a move; below that it looks more often
RESULT_TIME = 3.4  # seconds for the picture at the end of a game
CONFIRM_WITHIN = 2.0  # (half at a quick pace) once played, a move must appear on the board by then
LOST_AFTER = 1.5
COVERED_FOR = 0.25  # a board covered this long after a move may hide the end of the game
ONE_MOVE = 7  # squares a move can change, with castling, highlights and a check
STILL_THAT_MOVE = 4.0  # seconds in which a covered board still belongs to the last move
CLEAR_LEAN = 1.0  # rows; beyond this there is no doubt about who is at the bottom
Cell = Tuple[int, int]
Way = Tuple[Cell, Cell, bool]


@dataclass
class Options:
    auto_move: bool = False
    pace: float = 1.0  # seconds from their move to ours, everything included
    pace_max: float = 0.0  # if above `pace`, each move takes a random time between the two
    second: bool = False  # also show the second-best move

    @property
    def quick(self) -> bool:
        return self.auto_move and self.pace < QUICK


class View(Protocol):
    # From where to where, and whether there is a piece to take. `gambit` arrows look different.
    # Returns the pixels that are covered.
    def show_arrow(self, best: Way, gambit: bool, second: Optional[Way]) -> np.ndarray: ...
    def hide_arrow(self) -> None: ...
    def show_bar(self, bottom_share: float, label: str, bottom: chess.Color) -> None: ...
    def hide_bar(self) -> None: ...
    def show_result(self, won: Optional[bool], bottom: chess.Color) -> None: ...  # None: draw


class Controller:
    def __init__(
        self,
        grab: Callable[[], np.ndarray],
        view: View,
        play: Callable[[Cell, Cell, Optional[Cell], bool], "Future[Union[float, bool, None]]"],
        engine: Optional[Engine],
        tracker: GameTracker,
        options: Options,
        templates: Path,
        plan: Optional[Plan] = None,
        holding: Callable[[], bool] = lambda: False,
        history: Optional[History] = None,
    ) -> None:
        self.grab, self.view, self.play = grab, view, play
        self.engine, self.tracker, self.options = engine, tracker, options
        self.plan = plan or Plan()
        self.history = history
        self.holding = holding  # is the mouse button down?
        self._playing: Optional["Future[Union[float, bool, None]]"] = None
        self._behind = 0.0  # seconds that moves lately came too late
        self._due: Optional[float] = None  # when the move being played should be done
        self.opening = ""
        self.event = ""  # what happened last on the board
        self.ai = AiReader()
        self._shot: Optional[np.ndarray] = None  # what the screen showed last
        # Exact templates, learned only for piece styles the network misreads.
        self.templates = templates
        self.learned = PieceReader()
        self.learned.load(templates)
        self.bottom: chess.Color = chess.WHITE
        self.title = self.detail = ""
        self._celebrated = self.result = ""
        self.auto_problem = ""  # why auto-move switched itself off
        self.reset_view()

    def _say(self, title: str, detail: str = "") -> None:
        self.title, self.detail = title, detail

    def reset_view(self) -> None:
        """Forget everything about the picture, keep the recorded game."""
        self.view.hide_arrow()
        self.view.hide_bar()
        self._covered: Optional[np.ndarray] = None  # set while the arrow shows
        self._covering: Optional[np.ndarray] = None  # the same without the arrow before it
        self._replaced_at = 0.0
        self._previous: Optional[np.ndarray] = None
        self._still_since = 0.0
        self._read_frame: Optional[np.ndarray] = None
        self._reading: Optional[Dict[int, chess.Piece]] = None
        self._mover: Optional[chess.Color] = None  # who moved last, if it shows
        self._oriented = False
        self._forced = False  # the user said which side they are
        self._quiet_until = 0.0
        self._lost_since: Optional[float] = None
        self._lost = False
        self._overlaid = False
        self._shades: Optional[np.ndarray] = None  # of the board with nothing on it
        self._raw: List[str] = []  # the last symbols, even if they make no sense
        self._left: Optional[Tuple[chess.Move, float, bool]] = None
        self._forget_position()

    def _forget_position(self) -> None:
        self.move: Optional[chess.Move] = None  # the move the arrow shows
        self.second: Optional[chess.Move] = None  # and the other arrow
        self._draw = random.random()  # where in the range this move's time lies
        self._watched = ""
        self._turn_since: Optional[float] = None  # when their move had landed
        self._played_at: Optional[float] = None
        self._attempts = 0
        self._checked = False

    @property
    def pace(self) -> float:
        """Seconds from their move to ours, this time."""
        o = self.options
        return o.pace + self._draw * max(0.0, o.pace_max - o.pace)

    @property
    def lost(self) -> bool:
        """True once the board has been unreadable for a while."""
        return self._lost

    # -------------------------------------------------- corrections by hand

    def swap_side(self, now: float) -> None:
        self._hide_arrow(now)
        self.bottom, self._forced = not self.bottom, True
        self._start_over()

    def swap_turn(self, now: float) -> None:
        if self.tracker.switch_turn():
            self._hide_arrow(now)
            self._forget_position()

    def think_again(self, now: float) -> None:
        """Another gambit or another strength was chosen."""
        self._hide_arrow(now)
        self._forget_position()

    def set_elo(self, elo: Optional[int], now: float) -> None:
        """How well the engine should play. None is as well as it can."""
        elo = elo and max(WEAKEST, min(STRONGEST, elo))
        if self.engine and elo != self.engine.elo:
            self.engine.elo = elo
            self.think_again(now)

    def _start_over(self) -> None:
        self.tracker.synced = False
        self._read_frame = None
        self._forget_position()

    # --------------------------------------------------------------- loop

    def tick(self, now: float) -> bool:
        """Advance once. True if the recorded game changed."""
        if self._playing is not None and not self._finish_playing(now):
            return False
        if now < self._quiet_until:
            return False
        frame = self._look()

        if self._covered is not None:
            self._watch_through_arrow(frame, now)
            return False

        if self._previous is None or differs(frame, self._previous):
            self._previous, self._still_since = frame, now
            return False
        self._previous = frame
        if now - self._still_since < self._steady_for():
            return False
        if self._read_frame is None or differs(frame, self._read_frame, limit=1.5):
            self._read(frame)

        event = None
        if self._reading is not None:
            likely_turn = self.bottom if self._mover is None else not self._mover
            event = self.tracker.observe(self._reading, now, likely_turn, self._overlaid)
        known = event or self._reading == self.tracker.board.piece_map()
        if self._reading is None or (self._overlaid and not known):
            self._lost_since = now if self._lost_since is None else self._lost_since
            if now - self._lost_since >= COVERED_FOR and self._ended_unseen(now):
                return True
            self._lost = now - self._lost_since > LOST_AFTER
            if self._lost:
                self.view.hide_bar()
                self._say("Can't read the board",
                          "Is something covering it? If not, open a new game once so I can "
                          "learn these pieces.")
            self._give_up_on_stuck_move(now)
            return False
        self._lost_since, self._lost = None, False

        if event:
            self.event, self.auto_problem = event, ""
            self._forget_position()
            self._turn_since = self._still_since
            self._name_opening(event)
        if self._reading == self.tracker.board.piece_map():
            self._advise(now)
        else:
            self._give_up_on_stuck_move(now)
        return bool(event)

    def _steady_for(self) -> float:
        return STEADY_FOR / 2 if self.options.quick else STEADY_FOR

    def _look(self) -> np.ndarray:
        """The board as it is now. Mostly nothing has changed, then it is the same picture."""
        shot = self.grab()
        if self._shot is None or not vision.same(shot, self._shot):
            self._shot = shot
            self._frame = cv2.resize(shot, (CELL * 8, CELL * 8), interpolation=cv2.INTER_AREA)
        return self._frame

    def _watch_through_arrow(self, frame: np.ndarray, now: float) -> None:
        """Keep the arrow while a piece is picked up; go once a move is played."""
        if now - self._replaced_at > 0.2:  # the arrow before this one has left the screen
            self._covered = self._covering
        if not differs(frame, self._read_frame, self._covered):
            self._previous = None
            self._advise(now)
            return
        if self.holding():
            self._previous = None
            return
        if self._previous is None or differs(frame, self._previous, self._covered):
            self._previous, self._still_since = frame, now
            return
        self._previous = frame
        if now - self._still_since < self._steady_for():
            return
        # Selecting a piece only colours squares. A move always empties one.
        if vision.piece_left(self._read_frame, frame, self._covered):
            changed = changes(frame, self._read_frame, self._covered)
            moved = all(changed[row, column] for column, row in (
                cell_of(square, self.bottom)
                for square in (self.move.from_square, self.move.to_square)))
            # Anything else, or more squares than one move can change, is something
            # that was put over the board.
            self._left = ((self.move, now, self._played_at is not None)
                          if moved and changed.sum() <= ONE_MOVE else None)
            self._hide_arrow(now)
        else:
            self._advise(now)

    # ------------------------------------------------------------- reading

    def _read(self, frame: np.ndarray) -> None:
        self._read_frame, self._reading, self._mover = frame, None, None
        symbols = self._symbols(frame)
        if symbols is None:
            return
        self._overlaid = vision.overlaid(frame, symbols, self._shades)
        if not self._overlaid:
            self._shades = vision.shades(frame)
        clear = self._choose_side(symbols)
        reading = vision.to_placement(symbols, self.bottom)
        if self.tracker.synced and not self._forced:
            turned = {63 - square: piece for square, piece in reading.items()}
            flipped = turned == self.tracker.board.piece_map()  # the board was turned round
            if flipped or (not clear and self.tracker.fits_turned(reading)):
                self.bottom, reading = not self.bottom, turned
                self.tracker.synced = flipped
        self._reading = reading
        self._mover = vision.last_mover(frame, symbols)

    def _ended_unseen(self, now: float) -> bool:
        """Sites put a window over the board when a game ends, often before the last
        position could be read. Works out whether that is what happened."""
        board = self.tracker.board
        if not self.tracker.synced or board.is_game_over():
            return False
        endings = []
        for move in board.legal_moves:
            board.push(move)
            if board.is_game_over():
                endings.append(move)
            board.pop()
        found = None
        if self._left and now - self._left[1] < STILL_THAT_MOVE:
            # The piece with the arrow was moved. With a pawn on the last row it
            # could just be the menu of pieces, unless the menu was clicked too.
            move, _when, clicked = self._left
            if move in endings and (clicked or not move.promotion):
                found = move
        if found is None:
            shown = [move for move in endings if self._shows(move)]
            found = shown[0] if len(shown) == 1 else None
        if found is None:
            return False
        board.push(found)
        self.tracker.save()
        self.event = "moved"
        self._forget_position()
        self._advise(now)
        return True

    def _shows(self, move: chess.Move) -> bool:
        """True if what can be seen of a covered board fits this move."""
        after = self.tracker.board.copy(stack=False)
        after.push(move)

        def fits(square: int) -> bool:
            column, row = cell_of(square, self.bottom)
            piece = after.piece_at(square)
            return self._raw[row * 8 + column] == (piece.symbol() if piece else ".")

        return (len(self._raw) == 64 and fits(move.from_square) and fits(move.to_square)
                and sum(map(fits, chess.SQUARES)) >= 36)

    def _symbols(self, frame: np.ndarray) -> Optional[List[str]]:
        symbols = None
        if self.learned.ready:
            symbols = self.learned.read_symbols(frame)
        if symbols is None or vision.UNKNOWN in symbols:
            symbols = self.ai.read_symbols(frame)
        self._raw = symbols
        if vision.UNKNOWN not in symbols and symbols.count("K") == symbols.count("k") == 1:
            return symbols
        start_side = PieceReader.starting_side(frame)
        if start_side is None:
            return None  # covered, still moving, or not a board any more
        self.learned.learn(frame, start_side)
        self.learned.save(self.templates)
        rows = str(chess.Board() if start_side else chess.Board().transform(chess.flip_vertical)
                   .transform(chess.flip_horizontal))
        return rows.split()

    def _choose_side(self, symbols: List[str]) -> bool:
        """Your men are at the bottom. True if there is no doubt. Checked on every reading, never remembered
        from an earlier game; only an unclear endgame keeps the last answer."""
        lean = vision.side_lean(symbols)
        if self._forced and "".join(symbols).count(".") > 32:
            return True
        self._forced = False
        clear = abs(lean) >= CLEAR_LEAN
        if clear or not self._oriented:
            self.bottom, self._oriented = lean >= 0, True
        return clear

    def _name_opening(self, event: str) -> None:
        name = opening_name(self.tracker.board)
        if name or event != "moved":  # out of the book, the last name stays
            self.opening = name

    # --------------------------------------------------------- suggestions

    def _advise(self, now: float) -> None:
        board = self.tracker.board
        if board.is_game_over():
            result = board.result()
            white = {"1-0": 1.0, "0-1": 0.0}.get(result, 0.5)
            self._show_bar(white, result)
            won = None if white == 0.5 else (white == 1.0) == self.bottom
            self.result = {True: "You won!", False: "You lost"}.get(won, "Draw")
            self._say(self.result,
                      "Checkmate" if board.is_checkmate() else "Game over")
            if board.move_stack and self._celebrated != board.fen():
                self._celebrated = board.fen()
                self.tracker.side = self.bottom
                self.tracker.save()
                self.view.show_result(won, self.bottom)
                self._quiet_until = now + RESULT_TIME  # it covers the board
                self._previous = None
            return
        self.result = ""  # a new game, or a takeback
        ours = board.turn == self.bottom
        if self._turn_since is None:
            self._turn_since = now
        step = self.plan.next(board) if ours else None
        if self.engine is None:
            self._say("Stockfish is missing", "Press the button to choose it.")
            return
        if self._watched != board.fen():
            self._watched = board.fen()
            most = BEST_THINK_TIME if ours and self.engine.elo is None else THINK_TIME
            self.engine.lines = 2 if ours and self.options.second else 1
            if ours and self.options.auto_move:  # what the mouse leaves of the time
                left = self._turn_since + self.pace - self._lead() - now
                most = max(0.02 if self.pace < HURRY else 0.04, min(most, left - 0.03))
            self.engine.think_time = most
            self.engine.watch(board)
        analysis = self.engine.look(board)
        if analysis:
            share = self._show_bar(analysis.white_share, analysis.label)
            self.tracker.note(self.bottom, share_to_score(analysis.white_share, analysis.label),
                              analysis.final)
        weakened = self.engine.elo is not None
        if step:  # the gambit knows its move, no need to wait
            self._say(describe(board, step.move),
                      f"{step.gambit.name}, move {step.number} of {step.total}" if step.total
                      else f"{step.gambit.name}, learned reply")
            others = [analysis.move, analysis.second] if analysis else []
            self._suggest(step.move, True, True, now,
                          next((move for move in others if move != step.move), None),
                          bool(analysis and analysis.final))
            return
        if analysis is None:
            if self.engine.error:
                self._say("Stockfish stopped working",
                          f"I'll try again at the next move. Reason: {self.engine.error}")
            elif ours:
                self._say("Thinking…")
            else:
                self._say("Their turn")
            return

        if not ours:
            self._say("Their turn", verdict(share, analysis.label))
            return
        if weakened and not analysis.final:
            self._say("Thinking…")  # its real choice comes at the end
            return
        slip = self.history.slip(board) if self.history else None
        if slip and slip.san != board.san(analysis.move):
            detail = f"{slip.san} went wrong before"
        else:
            detail = verdict(share, analysis.label)
        self._say(describe(board, analysis.move), detail)
        self._suggest(analysis.move, analysis.final, False, now, analysis.second, analysis.final)

    def _suggest(self, move: chess.Move, final: bool, gambit: bool, now: float,
                 second: Optional[chess.Move], settled: bool) -> None:
        if self._played_at is not None:
            if now - self._played_at < CONFIRM_WITHIN / (2 if self.options.quick else 1):
                return
            if not self._checked and self._covered is not None:
                self._checked = True  # look at the bare board before clicking again
                self._hide_arrow(now)
                self._read_frame = None
                return
            if self._attempts >= 2:
                self._stop_auto("The move did not go through")
        second = second if self.options.second else None
        # The second arrow may join later, but it doesn't jump about while the engine thinks.
        if (self._covered is None or move != self.move
                or second != self.second and (settled or self.second is None)):
            self._show_arrow(move, second, gambit, now)
        if (self.options.auto_move and final and not self.holding()
                and now >= self._turn_since + self.pace - self._lead()):
            self._play(now)

    def _show_bar(self, white_share: float, label: str) -> float:
        share = white_share if self.bottom else 1 - white_share
        self.view.show_bar(share, label, self.bottom)
        return share

    def _show_arrow(self, move: chess.Move, second: Optional[chess.Move], gambit: bool,
                    now: float) -> None:
        def way(move: chess.Move) -> Way:
            return (cell_of(move.from_square, self.bottom), cell_of(move.to_square, self.bottom),
                    self.tracker.board.piece_at(move.to_square) is not None)

        self._covering = self.view.show_arrow(way(move), gambit, second and way(second))
        # The old arrow may still be on screen for a moment.
        self._covered = self._covering if self._covered is None else self._covering | self._covered
        self._replaced_at = now
        self.move, self.second = move, second

    def _hide_arrow(self, now: float) -> None:
        if self._covered is not None:
            self.view.hide_arrow()
            self._covered = None
            self._previous = None
            self._quiet_until = now + SETTLE

    # ------------------------------------------------------------ auto-move

    def _lead(self) -> float:
        """How long before the end of its time a move has to start."""
        return MOUSE_TIME + self._behind

    def _play(self, now: float) -> None:
        move = self.move
        start = cell_of(move.from_square, self.bottom)
        end = cell_of(move.to_square, self.bottom)
        promotion = None
        if move.promotion:
            order = (chess.QUEEN, chess.KNIGHT, chess.ROOK, chess.BISHOP)
            step = 1 if end[1] == 0 else -1  # the menu opens towards the middle
            promotion = (end[0], end[1] + step * order.index(move.promotion))
        self._attempts += 1
        self._checked = False
        # Click first; a site that only takes dragging gets that next, and more slowly.
        self._playing = self.play(start, end, promotion, self._attempts > 1)
        self._due = None if promotion or self._attempts > 1 else self._turn_since + self.pace

    def _finish_playing(self, now: float) -> bool:
        """The mouse works in the background. True once it is done."""
        if not self._playing.done():
            return False
        done, self._playing = self._playing, None
        error = done.exception()
        if not error and done.result() is False:  # it never began, so this one doesn't count
            self._played_at = None
            self._attempts = max(0, self._attempts - 1)
            return True
        self._played_at = now
        if not error and done.result() and self._due:  # it says when it was done
            late = done.result() - WAY_BACK - self._due
            if late < 2 * MOST_BEHIND:  # else it wasn't the computer that took so long
                self._behind = min(MOST_BEHIND, max(0.0, self._behind + late / 2))
        if error:
            self._stop_auto(str(error))
        elif self.options.quick and self.move is not None:  # don't wait to see it on the board
            self._left = (self.move, now, True)
            self._hide_arrow(now)
        return True

    def _give_up_on_stuck_move(self, now: float) -> None:
        if self._played_at is not None and now - self._played_at > 2 * CONFIRM_WITHIN:
            self._stop_auto("The move did not go through")

    def _stop_auto(self, reason: str) -> None:
        self.options.auto_move = False
        self.auto_problem = f"{reason}. Auto-play is off."
        self._played_at = None
        self._attempts = 0


def changes(
    a: np.ndarray, b: np.ndarray, covered: Optional[np.ndarray] = None, limit: float = 5.0
) -> np.ndarray:
    """Which squares changed noticeably, by row and column, ignoring `covered` pixels."""
    if a is b:
        return np.zeros((8, 8), bool)
    blue, green, red = cv2.split(cv2.absdiff(a, b))
    difference = cv2.max(cv2.max(blue, green), red)
    if covered is None:
        return _per_square(difference) / np.float32(CELL * CELL) > limit
    difference[covered] = 0
    count = CELL * CELL - _per_square(covered.astype(np.uint8))
    return (_per_square(difference) / np.maximum(count, 1) > limit) & (count > 60)


def _per_square(values: np.ndarray) -> np.ndarray:
    """The sum over each square of the board."""
    corners = cv2.integral(values)[::CELL, ::CELL]
    return np.diff(np.diff(corners, axis=0), axis=1).astype(np.float32)


def differs(
    a: np.ndarray, b: np.ndarray, covered: Optional[np.ndarray] = None, limit: float = 5.0
) -> bool:
    return bool(changes(a, b, covered, limit).any())
