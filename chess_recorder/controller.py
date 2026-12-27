"""The watch -> record -> suggest -> play loop, free of any window code."""
from __future__ import annotations

from concurrent.futures import Future
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Optional, Protocol, Tuple

import chess
import cv2
import numpy as np

from . import vision
from .engine import Engine, Suggestion, describe
from .standard import standard_reader
from .tracker import START, GameTracker
from .vision import CELL, PieceReader, cell_of

SETTLE = 0.2  # seconds for the arrow to leave the screen before reading again
ARROW_BEFORE_PLAY = 0.7  # the arrow is shown this long before an automatic move
CONFIRM_WITHIN = 3.0  # an automatic move must appear on the board by then
LOST_AFTER = 2.5
Cell = Tuple[int, int]


@dataclass
class Options:
    arrow_delay: float = 0.0  # extra wait after the engine has its answer
    think_time: float = 1.0
    both_sides: bool = False
    bottom: str = "auto"  # auto, white or black
    auto_move: bool = False
    drag: bool = False


class Arrow(Protocol):
    def show(self, start: Cell, end: Cell) -> np.ndarray: ...  # returns covered pixels
    def hide(self) -> None: ...


class Controller:
    def __init__(
        self,
        grab: Callable[[], np.ndarray],
        arrow: Arrow,
        play: Callable[[Cell, Cell, Optional[Cell], bool], None],
        engine: Optional[Engine],
        tracker: GameTracker,
        options: Options,
        templates: Path,
    ) -> None:
        self.grab, self.arrow, self.play = grab, arrow, play
        self.engine, self.tracker, self.options = engine, tracker, options
        self.templates = templates
        self.reader = PieceReader()
        self.reader.load(templates)
        self.standard = standard_reader()
        self.bottom: chess.Color = chess.WHITE
        self.suggestion: Optional[Suggestion] = None
        self.title = self.detail = ""
        self.auto_problem = ""  # why auto-move switched itself off
        self.reset_view()

    def _say(self, title: str, detail: str = "") -> None:
        self.title, self.detail = title, detail

    def reset_view(self) -> None:
        """Forget everything about the picture, keep the recorded game."""
        self.arrow.hide()
        self._covered: Optional[np.ndarray] = None  # set while the arrow shows
        self._arrow_since = 0.0
        self._previous: Optional[np.ndarray] = None
        self._read_frame: Optional[np.ndarray] = None
        self._reading: Optional[Dict[int, chess.Piece]] = None
        self._oriented = False
        self._quiet_until = 0.0
        self._lost_since: Optional[float] = None
        self._lost = False
        self._forget_position(0.0)

    def _forget_position(self, now: float) -> None:
        self.suggestion = None
        self._job: Optional["Future[Suggestion]"] = None
        self._position_since = now
        self._played_at: Optional[float] = None
        self._attempts = 0
        self._engine_failed = False

    def position_edited(self, now: float) -> None:
        """The user corrected the game by hand."""
        self._hide_arrow(now)
        self._forget_position(now)

    @property
    def lost(self) -> bool:
        """True once the board has been unreadable for a while."""
        return self._lost

    # --------------------------------------------------------------- loop

    def tick(self, now: float) -> bool:
        """Advance once. True if the recorded game or suggestion changed."""
        if now < self._quiet_until:
            return False
        frame = cv2.resize(self.grab(), (CELL * 8, CELL * 8), interpolation=cv2.INTER_AREA)

        if self._covered is not None:
            if differs(frame, self._read_frame, self._covered):
                self._hide_arrow(now)
            elif self.options.auto_move and now - self._arrow_since >= ARROW_BEFORE_PLAY:
                self._play(now)
            return False

        steady = self._previous is not None and not differs(frame, self._previous)
        self._previous = frame
        if not steady:
            return False
        if self._read_frame is None or differs(frame, self._read_frame, limit=1.5):
            self._read(frame)

        if self._reading is None:
            self._lost_since = now if self._lost_since is None else self._lost_since
            self._lost = now - self._lost_since > LOST_AFTER
            if self._lost:
                if self.reader.ready:
                    self._say("Can't read the board",
                              "Is something covering it? If you changed the pieces, open a new "
                              "game so I can learn them.")
                else:
                    self._say("Open a new game",
                              "I need to see the starting position once to learn your pieces.")
            self._give_up_on_stuck_move(now)
            return False
        self._lost_since, self._lost = None, False

        event = self.tracker.observe(
            self._reading, now, None if self.options.both_sides else self.bottom
        )
        if event:
            self._forget_position(now)
        matches = self._reading == self.tracker.board.piece_map()
        if not matches:
            self._say("Reading the board…")
            self._give_up_on_stuck_move(now)
            return bool(event)
        return self._suggest(now) or bool(event)

    def _read(self, frame: np.ndarray) -> None:
        self._read_frame, self._reading = frame, None
        start_side = PieceReader.starting_side(frame)
        if start_side is not None:
            self.reader.learn(frame, start_side)
            self.reader.save(self.templates)
            self.bottom, self._oriented = start_side, True
            self._reading = dict(START)
            return
        symbols = self.reader.read_symbols(frame) if self.reader.ready else [vision.UNKNOWN]
        if vision.UNKNOWN in symbols:
            symbols = self.standard.read_symbols(frame)
        if vision.UNKNOWN in symbols or symbols.count("K") != 1 or symbols.count("k") != 1:
            return  # covered, still moving, or not a board any more
        if self.options.bottom != "auto":
            self.bottom, self._oriented = self.options.bottom == "white", True
        elif not self._oriented:
            self.bottom, self._oriented = vision.guess_bottom(symbols), True
        self._reading = vision.to_placement(symbols, self.bottom)
        if self._reading is not None and self.options.bottom == "auto" and self.tracker.synced:
            turned = {63 - square: piece for square, piece in self._reading.items()}
            if turned == self.tracker.board.piece_map():  # the board was flipped
                self.bottom, self._reading = not self.bottom, turned

    # --------------------------------------------------------- suggestions

    def _suggest(self, now: float) -> bool:
        board = self.tracker.board
        if board.is_game_over():
            self._say("Game over", board.result())
            return False
        mover = "White" if board.turn else "Black"
        if not self.options.both_sides and board.turn != self.bottom:
            self._say("Opponent's turn", "Your next move shows up here.")
            return False
        if self.engine is None:
            self._say("Stockfish is missing", "Open More and choose the Stockfish program.")
            return False
        if self._engine_failed:
            return False

        changed = False
        if self.suggestion is None:
            self._say("Thinking…")
            if self._job is None:
                self._job = self.engine.suggest(board, self.options.think_time)
            if not self._job.done():
                return False
            try:
                self.suggestion = self._job.result()
            except Exception as error:  # the engine is a separate program
                self._engine_failed = True
                self._say("Stockfish stopped working", str(error))
                return False
            changed = True

        tip = self.suggestion
        self._say(describe(board, tip.move),
                  f"{mover + ': ' if self.options.both_sides else ''}{tip.verdict} ({tip.score})")
        if self._played_at is not None:
            if now - self._played_at < CONFIRM_WITHIN:
                return changed
            if self._attempts >= 2:
                self._stop_auto("The move did not go through")
                return True
        if now - self._position_since >= self.options.arrow_delay or self._attempts:
            move = self.suggestion.move
            start = cell_of(move.from_square, self.bottom)
            end = cell_of(move.to_square, self.bottom)
            self._covered = self.arrow.show(start, end)
            self._arrow_since = now
        return changed

    def _hide_arrow(self, now: float) -> None:
        if self._covered is not None:
            self.arrow.hide()
            self._covered = None
            self._previous = None
            self._quiet_until = now + SETTLE

    # ------------------------------------------------------------ auto-move

    def _play(self, now: float) -> None:
        assert self.suggestion is not None
        move = self.suggestion.move
        self._hide_arrow(now)
        start = cell_of(move.from_square, self.bottom)
        end = cell_of(move.to_square, self.bottom)
        promotion = None
        if move.promotion:
            order = (chess.QUEEN, chess.KNIGHT, chess.ROOK, chess.BISHOP)
            step = 1 if end[1] == 0 else -1  # the menu opens towards the middle
            promotion = (end[0], end[1] + step * order.index(move.promotion))
        self._attempts += 1
        self._played_at = now
        try:
            self.play(start, end, promotion, self.options.drag)
        except Exception as error:
            self._stop_auto(str(error) or "The mouse was moved")

    def _give_up_on_stuck_move(self, now: float) -> None:
        if self._played_at is not None and now - self._played_at > 2 * CONFIRM_WITHIN:
            self._stop_auto("The move did not go through")

    def _stop_auto(self, reason: str) -> None:
        self.options.auto_move = False
        self.auto_problem = f"{reason}. Auto-move is off."
        self._played_at = None
        self._attempts = 0


def differs(
    a: np.ndarray, b: np.ndarray, covered: Optional[np.ndarray] = None, limit: float = 5.0
) -> bool:
    """True if any square changed noticeably, ignoring `covered` pixels."""
    difference = np.abs(a.astype(np.int16) - b).max(axis=2).astype(np.float32)
    weight = np.ones_like(difference) if covered is None else (~covered).astype(np.float32)
    shape = (8, CELL, 8, CELL)
    total = (difference * weight).reshape(shape).sum(axis=(1, 3))
    count = weight.reshape(shape).sum(axis=(1, 3))
    return bool((total / np.maximum(count, 1) > limit)[count > 60].any())
