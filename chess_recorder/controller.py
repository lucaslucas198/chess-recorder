"""The watch -> record -> suggest -> play loop, free of any window code."""
from __future__ import annotations

import random
from concurrent.futures import Future
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, FrozenSet, List, Optional, Protocol, Set, Tuple, Union

import chess
import cv2
import numpy as np

from . import vision
from .ai import LABELS, AiReader
from .engine import BEST_THINK_TIME, STRONGEST, THINK_TIME, WEAKEST, Engine, describe, verdict
from .history import History, share_to_score
from .openings import Plan, opening_name
from .tracker import START, GameTracker
from .vision import CELL, EMPTY, UNKNOWN, PieceReader, cell_of, square_at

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
# Some boards never rest: they glow, pulse and spark. Those are read while they move.
RESTLESS = 0.35  # seconds of movement after which a board is taken for one of them
CALM = 0.25  # seconds without movement that end such a spell
RESTLESS_FOR = 1.5  # seconds it is still taken for one after that
READ_EVERY = 0.035  # seconds between two readings of a board that moves
AGREE_FOR = 0.12  # seconds over which its readings must agree before a change is believed
PASSING_FOR = 0.25  # the same if it may be a piece on its way to another square
SAME_CHANGE = 0.3  # seconds after which a change that was seen before counts as a new one
COVER_FADES = 0.6  # seconds; on a moving board a menu may be overlooked now and then
UNREADABLE_FOR = 1.0  # seconds without a sensible reading before the arrow makes way
SLACK = 12  # pixels a piece may have moved between two readings to be recognised as sliding
SUSPECT_FOR = 1.0  # seconds in which a man that seemed to have left isn't filled in again
MOST_UNCLEAR = 6  # squares that may be filled in from what is known of the game
GATHER_FOR = 2.0  # seconds over which readings with other unclear squares are put together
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
        self._read_at = 0.0
        self._reading: Optional[Dict[int, chess.Piece]] = None
        self._filled = False  # some of its squares were unclear
        self._seen: Optional[np.ndarray] = None  # the last picture, to spot a board that never rests
        self._seen_since = 0.0  # since when it has been the same in every pixel
        self._anchor: Optional[np.ndarray] = None  # the picture at the last change
        self._stirred_since = self._stirred = self._restless_until = float("-inf")
        self._change: Optional[Dict[int, chess.Piece]] = None  # a reading that isn't believed yet
        self._change_since = self._change_seen = self._landed = 0.0
        self._other: Optional[Dict[int, chess.Piece]] = None  # what was read once instead of it
        self._other_since = 0.0
        self._other_frame: Optional[np.ndarray] = None
        self._before: Optional[np.ndarray] = None  # the picture read before the last one
        self._overlaid_at = float("-inf")
        self._gathered: List[str] = []
        self._gathered_since = 0.0
        self._through: Optional[np.ndarray] = None  # the picture last read with the arrow on it
        self._change_wait: Optional[float] = None
        self._signs: Optional[Tuple[FrozenSet[int], float]] = None  # that a move was played, since when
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
        self._patience = 1  # grows when the arrow made way for nothing
        self._suspects: Tuple[Set[int], float] = set(), 0.0  # men that were not seen then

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

        restless = self._is_restless(frame, now)
        if self._previous is None or differs(frame, self._previous):
            self._still_since = now
            resting = False
        else:
            resting = now - self._still_since >= self._steady_for()
        self._previous = frame
        if restless:  # a slow slide or a glow can look still from one moment to the next
            resting = resting and now - self._seen_since >= self._steady_for()
        elif not resting:
            return False
        if (self._read_frame is None or (resting or now - self._read_at >= READ_EVERY)
                and differs(frame, self._read_frame, limit=1.5)):
            self._read(frame, now, resting)

        event = None
        believed = self._reading is not None and self._believe(now, resting)
        if believed:
            likely_turn = self.bottom if self._mover is None else not self._mover
            event = self.tracker.observe(self._reading, now, likely_turn, self._overlaid)
        known = event or believed and self._reading == self.tracker.board.piece_map()
        if not believed or (self._overlaid and not known):
            self._lost_since = now if self._lost_since is None else self._lost_since
            if (now - self._lost_since >= COVERED_FOR
                    and (self._reading is None or self._overlaid) and self._ended_unseen(now)):
                return True
            self._lost = now - self._lost_since > LOST_AFTER and not self._shows_the_end()
            if self._lost or self._overlaid:
                self._patience = 1  # the arrow made way for a reason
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
            self._turn_since = self._landed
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

    def _is_restless(self, frame: np.ndarray, now: float) -> bool:
        """True if this board doesn't come to rest, so that waiting for it would take forever.

        It is compared with the picture at the last change, not with the last one: a slow glow
        changes too little from one look to the next.
        """
        if frame is not self._seen:
            self._seen, self._seen_since = frame, now
            if self._anchor is None:
                self._anchor = frame
            elif differs(frame, self._anchor, self._covered):
                if now - self._stirred > CALM:
                    self._stirred_since = now
                self._anchor, self._stirred = frame, now
                if now - self._stirred_since >= RESTLESS:
                    self._restless_until = now + RESTLESS_FOR
        return now < self._restless_until

    def _believe(self, now: float, resting: bool) -> bool:
        """Is this reading the position? On a board that moves, or with unclear squares filled in,
        a change must be seen for a moment: it could be a piece on its way or a flash of light."""
        tracker = self.tracker
        if tracker.synced and self._reading == tracker.board.piece_map():
            self._change = None
            return True
        if self._change is None or now - self._change_seen > SAME_CHANGE:
            self._start_change(now)
        elif self._reading != self._change:
            if self._reading != self._other:
                self._other, self._other_since, self._other_frame = self._reading, now, self._read_frame
            if self._other_frame is self._read_frame and now - self._other_since < AGREE_FOR / 2:
                return False  # one odd look among many was only a flash
            self._start_change(self._other_since)
        self._other = None
        # (Only right after a reading: what has come to rest may not be read again.)
        if not resting and now - self._read_at < 2 * READ_EVERY and self._slides():
            self._change_since = now
        self._change_seen = now
        self._landed = min(self._still_since, self._change_since)
        if resting and not self._filled:
            return True
        if self.holding() and tracker.synced and tracker.board.turn == self.bottom:
            self._change = None  # the user has the piece in the air
            return False
        if self._change_wait is None:
            short = tracker.synced and not tracker.passing(self._reading)
            self._change_wait = AGREE_FOR if short else PASSING_FOR
        return now - self._change_since >= self._change_wait

    def _start_change(self, since: float) -> None:
        self._change, self._change_since = self._reading, since
        self._change_wait = self._other = None

    def _slides(self) -> bool:
        """Is what seems to have arrived on a square still moving across it?"""
        if self._before is None or self._before is self._read_frame:
            return False
        known = self.tracker.board.piece_map()
        for square, piece in self._reading.items():
            if known.get(square) != piece:
                column, row = cell_of(square, self.bottom)
                area = np.s_[row * CELL:(row + 1) * CELL, column * CELL:(column + 1) * CELL]
                middle = self._before[area][SLACK:-SLACK, SLACK:-SLACK]
                off = cv2.matchTemplate(self._read_frame[area], middle, cv2.TM_SQDIFF)
                least, _, (x, y), _ = cv2.minMaxLoc(off)
                if max(abs(x - SLACK), abs(y - SLACK)) > 2 and least < 0.6 * off[SLACK, SLACK]:
                    return True
        return False

    def _watch_through_arrow(self, frame: np.ndarray, now: float) -> None:
        """Keep the arrow while a piece is picked up; go once a move is played."""
        if now - self._replaced_at > 0.2:  # the arrow before this one has left the screen
            self._covered = self._covering
        restless = self._is_restless(frame, now)
        if not differs(frame, self._read_frame, self._covered):
            self._previous = self._signs = None
            self._advise(now)
            return
        if self.holding():
            self._previous = self._signs = None
            return
        if restless:
            self._read_through_arrow(frame, now)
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

    def _read_through_arrow(self, frame: np.ndarray, now: float) -> None:
        """The same on a board that never rests. There the pixels say little, so the men are read.

        The arrow stays while they fit the position, and goes once a man has clearly left.
        """
        if now - self._read_at >= READ_EVERY and self._through is not frame:
            self._through, self._read_at = frame, now
            # We know where our own arrow is, so it is painted over with what is around it.
            bare = cv2.inpaint(frame, self._covered.astype(np.uint8), 3, cv2.INPAINT_TELEA)
            self._raw = self._look_at(bare)
        elif self._signs is None:
            self._advise(now)
            return
        board, seen = self.tracker.board, self._raw
        known = self._as_symbols(board.piece_map())
        odd = {i for i in range(64) if seen[i] not in (known[i], UNKNOWN)}
        gone = {i for i in odd if seen[i] == EMPTY}  # a move always empties a square
        readable = seen.count(UNKNOWN) <= MOST_UNCLEAR
        filled = self._complete(seen) if odd and readable else None
        moved = filled is not None and filled != board.piece_map()
        if not gone and not moved and readable and len(odd) <= 2:
            self._signs = None
            self._advise(now)
            return
        signs = frozenset(odd if gone or moved else {-1})
        if self._signs and self._signs[0] & signs:
            self._signs = self._signs[0] & signs, self._signs[1]
        else:
            self._signs = signs, now
        wait = AGREE_FOR if gone or moved else UNREADABLE_FOR
        if now - self._signs[1] < wait * (1 if moved else self._patience):
            return
        self._suspects = {i for i in range(64) if EMPTY != known[i] != seen[i]}, now
        start, end = (row * 8 + column for column, row in (
            cell_of(square, self.bottom) for square in (self.move.from_square, self.move.to_square)))
        self._left = ((self.move, now, self._played_at is not None)
                      if start in gone and seen[end] != known[end] and len(odd) <= 4 else None)
        self._patience *= 4  # if nothing has changed after all, be slower to believe it
        self._hide_arrow(now)

    # ------------------------------------------------------------- reading

    def _read(self, frame: np.ndarray, now: float, resting: bool) -> None:
        self._before, self._read_frame, self._read_at = self._read_frame, frame, now
        self._reading, self._mover, self._filled = None, None, False
        symbols = self._symbols(frame, resting)
        if symbols is None:
            symbols = self._fill(now)
            self._filled = symbols is not None
        if symbols is None:
            return
        if (now < self._restless_until and self.tracker.synced
                and self._as_symbols(self.tracker.board.piece_map()) == symbols):
            # As good as always on such a board, which is read all the time: nothing more to find out.
            self._reading, self._overlaid = self.tracker.board.piece_map(), False
            return
        self._overlaid = vision.overlaid(frame, symbols, self._shades)
        if now < self._restless_until and not self._overlaid:
            # The whole board may be tinted just now: then its colours are those of this moment.
            self._overlaid = vision.overlaid(frame, symbols)
        if self._overlaid:
            self._overlaid_at = now
        else:
            self._shades = vision.shades(frame)
            self._overlaid = now < self._restless_until and now - self._overlaid_at < COVER_FADES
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
            return self._raw[row * 8 + column] == (piece.symbol() if piece else EMPTY)

        return (len(self._raw) == 64 and fits(move.from_square) and fits(move.to_square)
                and sum(map(fits, chess.SQUARES)) >= 36)

    def _shows_the_end(self) -> bool:
        """True if this is still the game that has ended, with the site's window over it."""
        board = self.tracker.board
        if not self.tracker.synced or not board.is_game_over() or len(self._raw) != 64:
            return False
        final = self._as_symbols(board.piece_map())
        others = sum(seen not in (UNKNOWN, EMPTY, man) for seen, man in zip(self._raw, final))
        return others <= 3 and sum(seen == man for seen, man in zip(self._raw, final)) >= 28

    def _look_at(self, frame: np.ndarray) -> List[str]:
        """A symbol for every square, some perhaps unknown."""
        if self.learned.ready:
            symbols = self.learned.read_symbols(frame)
            if UNKNOWN not in symbols:
                return symbols
        return self.ai.read_symbols(frame)

    def _symbols(self, frame: np.ndarray, resting: bool) -> Optional[List[str]]:
        self._raw = symbols = self._look_at(frame)
        if makes_sense(symbols):
            return symbols
        start_side = PieceReader.starting_side(frame)
        if start_side is None:
            return None  # covered, still moving, or not a board any more
        if resting:  # with sparks over them they would be learned wrongly
            self.learned.learn(frame, start_side)
            self.learned.save(self.templates)
        rows = str(chess.Board() if start_side else chess.Board().transform(chess.flip_vertical)
                   .transform(chess.flip_horizontal))
        return rows.split()

    def _fill(self, now: float) -> Optional[List[str]]:
        """Work out the few squares that could not be read, or None."""
        raw = self._raw
        if not 0 < raw.count(UNKNOWN) <= MOST_UNCLEAR:
            return None
        if not self.tracker.synced:
            return self._gather(raw, now)
        before = self.bottom, self._oriented, self._forced
        self._choose_side(raw)
        found = self._complete(raw)
        squares, since = self._suspects
        if (found == self.tracker.board.piece_map() and now - since < SUSPECT_FOR
                and any(raw[i] == UNKNOWN for i in squares)):
            found = None  # a man seemed to have left there: wait until it can be seen
        if found is None:
            self.bottom, self._oriented, self._forced = before
            return None
        return self._as_symbols(found)

    def _complete(self, symbols: List[str]) -> Optional[Dict[int, chess.Piece]]:
        """What the game says about the unclear squares."""
        sure = {square_at(i, self.bottom): None if symbol == EMPTY else chess.Piece.from_symbol(symbol)
                for i, symbol in enumerate(symbols) if symbol != UNKNOWN}
        chances = self.ai.latest

        def chance(square: int, piece: Optional[chess.Piece]) -> float:
            column, row = cell_of(square, self.bottom)
            return chances[row * 8 + column, LABELS.index(piece.symbol() if piece else EMPTY)]

        return self.tracker.complete(sure, chance)

    def _as_symbols(self, placement: Dict[int, chess.Piece]) -> List[str]:
        men = (placement.get(square_at(i, self.bottom)) for i in range(64))
        return [man.symbol() if man else EMPTY for man in men]

    def _gather(self, raw: List[str], now: float) -> Optional[List[str]]:
        """With no game to go by: sparks hide another square each time, so put a few readings
        together. Two that disagree anywhere are not of the same position."""
        old = self._gathered
        if (old and now - self._gathered_since < GATHER_FOR
                and all(a == b or UNKNOWN in (a, b) for a, b in zip(old, raw))):
            self._gathered = [b if a == UNKNOWN else a for a, b in zip(old, raw)]
        else:
            self._gathered, self._gathered_since = raw, now
        return self._gathered if makes_sense(self._gathered) else None

    def _choose_side(self, symbols: List[str]) -> bool:
        """Your men are at the bottom. True if there is no doubt. Checked on every reading, never remembered
        from an earlier game; only an unclear endgame keeps the last answer."""
        lean = vision.side_lean(symbols)
        if self._forced and "".join(symbols).count(EMPTY) > 32:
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
            self._previous = self._anchor = self._through = self._signs = None
            self._read_at = float("-inf")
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


def makes_sense(symbols: List[str]) -> bool:
    return UNKNOWN not in symbols and symbols.count("K") == symbols.count("k") == 1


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
