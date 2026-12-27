"""Stockfish, run in the background so the window never freezes."""
from __future__ import annotations

import os
import shutil
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple, Optional

import chess
import chess.engine

ROOT = Path(__file__).resolve().parent.parent
COMMON_PATHS = (
    "/opt/homebrew/bin/stockfish",
    "/usr/local/bin/stockfish",
    "/usr/games/stockfish",
)


class Suggestion(NamedTuple):
    move: chess.Move
    san: str
    score: str  # this and the verdict are from the mover's point of view
    verdict: str = ""


def find_engine(configured: str = "") -> Optional[str]:
    if configured and Path(configured).is_file():
        return configured
    bundled = sorted((ROOT / "engine").rglob("stockfish*"))
    for path in bundled:
        is_program = path.suffix == ".exe" if os.name == "nt" else os.access(path, os.X_OK)
        if path.is_file() and is_program:
            return str(path)
    on_path = shutil.which("stockfish")
    if on_path:
        return on_path
    return next((p for p in COMMON_PATHS if Path(p).is_file()), None)


class Engine:
    def __init__(self, path: str) -> None:
        self.path = path
        self._pool = ThreadPoolExecutor(max_workers=1)
        self._process: Optional[chess.engine.SimpleEngine] = None

    def suggest(self, board: chess.Board, seconds: float) -> "Future[Suggestion]":
        return self._pool.submit(self._think, board.copy(stack=False), seconds)

    def _think(self, board: chess.Board, seconds: float) -> Suggestion:
        try:
            if self._process is None:
                self._process = self._launch()
            info = self._process.analyse(board, chess.engine.Limit(time=seconds))
        except chess.engine.EngineError:
            self._quit()  # start afresh next time
            raise
        move = info["pv"][0]
        score = info["score"].relative
        return Suggestion(move, board.san(move), _score_text(score), _verdict(score))

    def _launch(self) -> chess.engine.SimpleEngine:
        flags = {"creationflags": 0x08000000} if os.name == "nt" else {}  # no console
        return chess.engine.SimpleEngine.popen_uci(self.path, **flags)

    def _quit(self) -> None:
        process, self._process = self._process, None
        if process:
            try:
                process.quit()
            except (chess.engine.EngineError, TimeoutError):
                process.close()

    def close(self) -> None:
        self._pool.submit(self._quit)
        self._pool.shutdown(wait=True)


def _score_text(score: chess.engine.Score) -> str:
    mate = score.mate()
    if mate is not None:
        return f"mate in {abs(mate)}" if mate > 0 else f"mated in {abs(mate)}"
    return f"{score.score() / 100:+.2f}"


def _verdict(score: chess.engine.Score) -> str:
    mate = score.mate()
    if mate is not None:
        return f"Checkmate in {mate}" if mate > 0 else "Losing"
    pawns = score.score() / 100
    size = abs(pawns)
    if size < 0.5:
        return "Even game"
    if size < 1.5:
        return "Slightly better" if pawns > 0 else "Slightly worse"
    if size < 4:
        return "Better" if pawns > 0 else "Worse"
    return "Winning" if pawns > 0 else "Losing"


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
