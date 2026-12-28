"""Stockfish, thinking in the background about whatever is on the board."""
from __future__ import annotations

import math
import os
import shutil
import threading
import time
from pathlib import Path
from typing import NamedTuple, Optional

import chess
import chess.engine

from .store import ROOT

COMMON_PATHS = (
    "/opt/homebrew/bin/stockfish",
    "/usr/local/bin/stockfish",
    "/usr/games/stockfish",
)
FIRST_ANSWER = 0.1  # seconds until the first move is shown; it is refined after
THINK_TIME = 0.8
WEAK_THINK_TIME = 0.3  # below full strength Stockfish chooses early on, on purpose
WEAKEST, STRONGEST = 1320, 3190  # the ratings Stockfish can play at


class Analysis(NamedTuple):
    move: chess.Move
    white_share: float  # White's chance of winning, 0 to 1
    label: str  # short score for the bar, from the leader's side: "1.3" or "M3"
    final: bool


def find_engine(configured: str = "") -> Optional[str]:
    if configured and Path(configured).is_file():
        return configured
    for path in sorted((ROOT / "engine").rglob("stockfish*")):
        is_program = path.suffix == ".exe" if os.name == "nt" else os.access(path, os.X_OK)
        if path.is_file() and is_program:
            return str(path)
    on_path = shutil.which("stockfish")
    if on_path:
        return on_path
    return next((p for p in COMMON_PATHS if Path(p).is_file()), None)


class Engine:
    """`watch` a position, then `look` for the answer as often as you like."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.error = ""
        self.elo: Optional[int] = None  # None is full strength
        self.think_time = THINK_TIME
        self._wake = threading.Condition()
        self._wanted: Optional[chess.Board] = None
        self._running: Optional[chess.engine.SimpleAnalysisResult] = None
        self._answer: Optional[tuple] = None  # (fen, elo, Analysis)
        self._closed = False
        self._thread = threading.Thread(target=self._work, daemon=True)
        self._thread.start()

    def watch(self, board: chess.Board) -> None:
        with self._wake:
            self.error = ""
            self._wanted = board.copy(stack=False)
            if self._running:
                self._running.stop()
            self._wake.notify()

    def look(self, board: chess.Board) -> Optional[Analysis]:
        """What it found so far. Below full strength, only the bar comes early."""
        answer = self._answer
        return answer[2] if answer and answer[:2] == (board.fen(), self.elo) else None

    def close(self) -> None:
        with self._wake:
            self._closed = True
            if self._running:
                self._running.stop()
            self._wake.notify()
        self._thread.join(timeout=3)

    # --------------------------------------------------- the engine's thread

    def _work(self) -> None:
        process: Optional[chess.engine.SimpleEngine] = None
        while True:
            try:
                if process is None:
                    process = self._launch()
                with self._wake:
                    while self._wanted is None and not self._closed:
                        self._wake.wait()
                    if self._closed:
                        break
                    board, self._wanted = self._wanted, None
                self._analyse(process, board)
            except (chess.engine.EngineError, OSError) as error:
                self.error = str(error) or type(error).__name__
                process = None
                with self._wake:  # try again when there is a new position
                    while self._wanted is None and not self._closed:
                        self._wake.wait()
                    if self._closed:
                        break
        if process:
            try:
                process.quit()
            except (chess.engine.EngineError, TimeoutError):
                process.close()

    def _launch(self) -> chess.engine.SimpleEngine:
        flags = {"creationflags": 0x08000000} if os.name == "nt" else {}  # no console
        process = chess.engine.SimpleEngine.popen_uci(self.path, **flags)
        # Leave cores free for the browser and the arrow.
        threads = max(1, min(4, (os.cpu_count() or 2) - 1))
        for name, value in (("Threads", threads), ("Hash", 128)):
            if name in process.options:
                process.configure({name: value})
        process.analyse(chess.Board(), chess.engine.Limit(time=0.05))  # warm up
        return process

    def _analyse(self, process: chess.engine.SimpleEngine, board: chess.Board) -> None:
        if board.is_game_over():
            return
        fen, elo, started, latest = board.fen(), self.elo, time.monotonic(), None
        if "UCI_Elo" in process.options:
            process.configure({"UCI_LimitStrength": elo is not None, "UCI_Elo": elo or WEAKEST})
        limit = chess.engine.Limit(time=min(WEAK_THINK_TIME, self.think_time) if elo
                                    else self.think_time)
        chosen = None
        with process.analysis(board, limit) as analysis:
            with self._wake:
                if self._wanted is not None or self._closed:
                    return
                self._running = analysis
            try:
                for info in analysis:
                    if self._wanted is not None:
                        return
                    if info.get("pv") and "score" in info and not (
                        info.get("lowerbound") or info.get("upperbound")
                    ):
                        latest = info
                    if latest and time.monotonic() - started >= FIRST_ANSWER:
                        self._answer = (fen, elo, _analysis(latest, final=False))
                if elo:  # the lines show the best move, not the one it settles for
                    chosen = analysis.wait().move
            finally:
                with self._wake:
                    self._running = None
        if latest and self._wanted is None:
            found = _analysis(latest, final=True)
            self._answer = (fen, elo, found._replace(move=chosen) if chosen else found)


def _analysis(info: chess.engine.InfoDict, final: bool) -> Analysis:
    score = info["score"].white()
    mate = score.mate()
    if mate is not None:
        white_wins = score > chess.engine.Cp(0)
        return Analysis(info["pv"][0], float(white_wins), f"M{abs(mate)}", final)
    points = score.score()
    # The curve Lichess uses to turn a score into a chance of winning.
    share = 1 / (1 + math.exp(-0.00368208 * points))
    return Analysis(info["pv"][0], share, f"{abs(points) / 100:.1f}", final)


def verdict(share: float, label: str) -> str:
    """How things stand for the player who has `share` of the chances."""
    if label.startswith("M"):
        moves = label[1:]
        return f"Checkmate in {moves}" if share > 0.5 else f"Checkmated in {moves}"
    for limit, words in ((0.2, "You're losing"), (0.38, "You're worse"), (0.46, "Slightly worse"),
                         (0.54, "Even game"), (0.62, "Slightly better"), (0.8, "You're better")):
        if share < limit:
            return words
    return "You're winning"


def describe(board: chess.Board, move: chess.Move) -> str:
    """The move in plain words, such as "Knight to f3"."""
    if board.is_castling(move):
        return "Castle kingside" if chess.square_file(move.to_square) == 6 else "Castle queenside"
    name = chess.piece_name(board.piece_type_at(move.from_square)).capitalize()
    verb = "takes" if board.is_capture(move) else "to"
    text = f"{name} {verb} {chess.square_name(move.to_square)}"
    if move.promotion:
        text += f", {chess.piece_name(move.promotion)}"
    return text
