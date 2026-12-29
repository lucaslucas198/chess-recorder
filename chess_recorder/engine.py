"""Stockfish, thinking in the background about whatever is on the board."""
from __future__ import annotations

import math
import os
import random
import shutil
import threading
import time
from pathlib import Path
from typing import NamedTuple, Optional

import chess
import chess.engine
import numpy as np

from .store import ROOT

COMMON_PATHS = (
    "/opt/homebrew/bin/stockfish",
    "/usr/local/bin/stockfish",
    "/usr/games/stockfish",
)
FIRST_ANSWER = 0.1  # seconds until the first move is shown; it is refined after
THINK_TIME = 0.8
BEST_THINK_TIME = 2.0  # at full strength, on our turn; the arrow is there long before
WEAK_THINK_TIME = 0.3  # below full strength Stockfish chooses early on, on purpose
WEAKEST, OWN_WEAKEST, STRONGEST = 400, 1320, 3190  # Stockfish's own levels start at 1320
# A rating on Chess.com, and the engine strength that gives away as much in the same positions. From
# about 25,000 positions out of 4,000 rated blitz and rapid games there (training/strength/). On games
# that were not used for it, it misses the players by 9 % on average; the numbers taken as they
# are missed by 26 %. Above 2700 there is little to go by: give or take 200 points.
PLAYERS = ((400, 800), (600, 980), (800, 1130), (1000, 1250), (1200, 1370), (1400, 1500),
           (1600, 1620), (1800, 1730), (2000, 1840), (2200, 1940), (2400, 2020), (2600, 2100),
           (2800, 2190), (3000, 2280), (3190, 2370))
# (how strong it plays, what to ask for). How far Stockfish looks ahead decides nearly all of its
# strength, and that is a whole number: asked for 2100 it plays no better than asked for 2000. These
# are the steps, from 12,686 games between its levels, counted up from 1320: give or take 20 points
# at the start, 90 at 2600.
STEPS = ((1320, 1320), (1561, 1500), (1731, 1650), (1871, 1850), (1984, 2000), (2135, 2200),
         (2277, 2450), (2446, 2600))
# Below 1320 it rates every move at a glance, and a move is drawn from those with this much
# spread, in centipawns. Measured in about 1,700 games that lead down from 1320 step by step.
SPREAD = ((285, 300), (470, 220), (660, 170), (850, 130), (1040, 100), (1186, 80), (1320, 63))


class Analysis(NamedTuple):
    move: chess.Move
    white_share: float  # White's chance of winning, 0 to 1
    label: str  # short score for the bar, from the leader's side: "1.3" or "M3"
    final: bool
    second: Optional[chess.Move] = None  # the next best, if two lines were asked for


def strength_of(rating: int) -> float:
    """How strong the engine has to be to play like someone with this rating."""
    return float(np.interp(rating, *zip(*PLAYERS)))


def level_for(elo: float) -> int:
    """What to ask of Stockfish for the next move. Between two steps it is now one, now the other."""
    for (low, weaker), (high, stronger) in zip(STEPS, STEPS[1:]):
        if elo < high:
            return stronger if random.random() * (high - low) < elo - low else weaker
    return STEPS[-1][1]


def depth_needed(elo: float) -> int:
    """How deep Stockfish has to look to choose its move at this rating (search.h, Skill)."""
    e = (elo - OWN_WEAKEST) / (STRONGEST - OWN_WEAKEST)
    return 1 + int(min(19.0, max(0.0, ((37.2473 * e - 40.8525) * e + 22.2943) * e - 0.311438)))


def spread_for(elo: float) -> float:
    ratings, spreads = zip(*SPREAD)
    return float(np.interp(elo, ratings, spreads))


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
        self.lines = 1  # 2 also looks for the second-best move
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
            except Exception as error:  # whatever it is: without this thread there are no moves
                if process:
                    process.close()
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
            except Exception:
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
        second, lines = None, self.lines
        strength = strength_of(elo) if elo else None
        limited = strength is not None and strength >= OWN_WEAKEST
        level = level_for(strength) if limited else OWN_WEAKEST
        if "UCI_Elo" in process.options:
            process.configure({"UCI_LimitStrength": limited, "UCI_Elo": level})
        chosen = _easy_move(process, board, strength) if strength and not limited else None
        enough = min(WEAK_THINK_TIME, self.think_time) if elo else self.think_time
        deep = depth_needed(level) if limited else 0
        with process.analysis(board, chess.engine.Limit(time=enough), multipv=lines) as analysis:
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
                        if info.get("multipv", 1) == 1:
                            if lines > 1 and latest and latest["pv"][0] != info["pv"][0]:
                                second = latest["pv"][0]  # until the new second line comes
                            latest = info
                        else:
                            second = info["pv"][0]
                    if latest and time.monotonic() - started >= FIRST_ANSWER:
                        self._answer = (fen, elo, _analysis(latest, False, second))
                    if elo and info.get("depth", 0) > deep and time.monotonic() - started >= enough:
                        analysis.stop()
                if elo and not chosen:  # the lines show the best move, not the one it settles for
                    chosen = analysis.wait().move
            finally:
                with self._wake:
                    self._running = None
        if latest and self._wanted is None:
            found = _analysis(latest, True, second)
            if chosen and chosen != found.move:  # then the best one is the other good move
                second = _elsewhere(found.move, chosen) if lines > 1 else None
                found = found._replace(move=chosen, second=second)
            self._answer = (fen, elo, found)


def _easy_move(process: chess.engine.SimpleEngine, board: chess.Board, elo: float) -> chess.Move:
    """A move for a strength below Stockfish's own levels."""
    spread = spread_for(elo)

    def worth(info: chess.engine.InfoDict) -> float:
        points = info["score"].relative.score(mate_score=1500)
        chance = random.random() or 0.5
        return max(-1500, min(1500, points)) - spread * math.log(-math.log(chance))

    glance = process.analyse(board, chess.engine.Limit(depth=1), multipv=256)
    return max((info for info in glance if info.get("pv")), key=worth)["pv"][0]


def _elsewhere(second: Optional[chess.Move], best: chess.Move) -> Optional[chess.Move]:
    """A pawn that becomes another piece would lie right under the first arrow."""
    if second and (second.from_square, second.to_square) != (best.from_square, best.to_square):
        return second
    return None


def _analysis(info: chess.engine.InfoDict, final: bool,
              second: Optional[chess.Move] = None) -> Analysis:
    best = info["pv"][0]
    second = _elsewhere(second, best)
    score = info["score"].white()
    mate = score.mate()
    if mate is not None:
        white_wins = score > chess.engine.Cp(0)
        return Analysis(best, float(white_wins), f"M{abs(mate)}", final, second)
    points = score.score()
    # The curve Lichess uses to turn a score into a chance of winning.
    share = 1 / (1 + math.exp(-0.00368208 * points))
    return Analysis(best, share, f"{abs(points) / 100:.1f}", final, second)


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
