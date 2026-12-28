"""What your own recorded games say: which gambits go well, and which moves cost you.

Everything comes from the PGN files in the games folder. They hold a score for
every move, so nothing has to be worked out again.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Tuple

import chess
import chess.engine
import chess.pgn

from .openings import Gambit

SIDE = "RecorderSide"  # header that says which side was the user's
SHORTEST = 10  # half moves; anything shorter was not really a game
CLEAR = 0.85  # a game that stops with chances this good counts as won
COSTLY = 0.15  # a move that throws away this much of the chances is remembered


class Record(NamedTuple):
    won: int = 0
    lost: int = 0
    other: int = 0  # drawn, or stopped while it was still open

    @property
    def games(self) -> int:
        return self.won + self.lost + self.other

    @property
    def promise(self) -> float:
        """Success so far, 0 to 1. Starts at a half and trusts a few games only a little."""
        return (self.won + self.other / 2 + 1) / (self.games + 2)

    def __str__(self) -> str:
        return f"{self.won} won, {self.lost} lost" + (f", {self.other} other" if self.other else "")


class Slip(NamedTuple):
    san: str
    cost: float


class _Game(NamedTuple):
    side: chess.Color
    outcome: str  # won, lost or other
    places: Dict[str, chess.Color]  # every position of the game
    slips: Dict[str, Slip]


def share_to_score(share: float, label: str) -> chess.engine.Score:
    """The engine's score back from White's share of the chances."""
    if label.startswith("M"):
        moves = int(label[1:])
        return chess.engine.Mate(moves if share > 0.5 else -moves)
    share = min(0.9999, max(0.0001, share))
    return chess.engine.Cp(round(math.log(share / (1 - share)) / 0.00368208))


def _share(node: chess.pgn.GameNode, side: chess.Color) -> Optional[float]:
    score = node.eval()
    if score is None:
        return None
    points = score.white().score(mate_score=100000)
    white = 1 / (1 + math.exp(-0.00368208 * max(-3000, min(3000, points))))
    return white if side else 1 - white


def _read(path: Path) -> Optional[_Game]:
    with path.open(encoding="utf-8") as file:
        game = chess.pgn.read_game(file)
    side = {"White": chess.WHITE, "Black": chess.BLACK}.get(game.headers.get(SIDE)) if game else None
    if side is None:
        return None
    places, slips, last, plies = {}, {}, None, 0
    node: chess.pgn.GameNode = game
    board = game.board()
    before = _share(game, side)
    while True:
        key, turn = board.epd(), board.turn
        places[key] = turn
        following = node.next()
        if following is None:
            break
        after = _share(following, side)
        if turn == side and before is not None and after is not None and before - after >= COSTLY:
            slips[key] = Slip(board.san(following.move), before - after)
        board.push(following.move)
        node, before, plies = following, after, plies + 1
        last = after if after is not None else last
    if plies < SHORTEST:
        return None
    result = {"1-0": chess.WHITE, "0-1": chess.BLACK}.get(board.result())
    if result is not None:
        outcome = "won" if result == side else "lost"
    elif board.is_game_over() or last is None:
        outcome = "other"
    else:
        outcome = "won" if last >= CLEAR else "lost" if last <= 1 - CLEAR else "other"
    return _Game(side, outcome, places, slips)


class History:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._files: Dict[Path, Tuple[float, Optional[_Game]]] = {}
        self._games: List[_Game] = []
        self._slips: Dict[str, Slip] = {}

    def refresh(self) -> None:
        """Read new and changed games. Safe to run on another thread."""
        files, slips = {}, {}
        for path in sorted(self.folder.glob("*.pgn")):
            try:
                changed = path.stat().st_mtime
                known = self._files.get(path)
                files[path] = known if known and known[0] == changed else (changed, _read(path))
            except (OSError, ValueError, AssertionError):
                continue
        games = [game for _changed, game in files.values() if game]
        for game in games:
            slips.update(game.slips)
        self._files, self._games, self._slips = files, games, slips

    def _count(self, games: List[_Game]) -> Record:
        outcomes = [game.outcome for game in games]
        return Record(*(outcomes.count(name) for name in Record._fields))

    def total(self) -> Record:
        return self._count(self._games)

    def record(self, gambit: Gambit) -> Record:
        """How the games went in which the user played this gambit to its end."""
        board = chess.Board()
        for uci in gambit.moves:
            board.push_uci(uci)
        end = board.epd()
        return self._count([g for g in self._games if g.side == gambit.white and end in g.places])

    def slip(self, board: chess.Board) -> Optional[Slip]:
        """The latest move of the user that went wrong in this very position."""
        return self._slips.get(board.epd())

    def best_first(self, found: List[Gambit]) -> List[Gambit]:
        return sorted(found, key=lambda g: -self.record(g).promise)
