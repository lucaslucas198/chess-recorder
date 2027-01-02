"""Opening names, and gambits the user wants to play."""
from __future__ import annotations

import json
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional

import chess

DATA = Path(__file__).with_name("openings.json")
REPLIES = Path(__file__).with_name("replies.json")


class Gambit(NamedTuple):
    name: str
    white: bool  # who plays it
    against: str
    moves: List[str]
    idea: str
    score: Optional[float]  # Stockfish's view after the last move, for its player

    @property
    def key(self) -> str:
        return " ".join(self.moves)

    @property
    def rating(self) -> str:
        if self.score is None:
            return ""
        if self.score >= -0.4:
            return "Sound"
        return "Tricky" if self.score >= -1.2 else "Risky"

    def sans(self) -> List[str]:
        board, sans = chess.Board(), []
        for uci in self.moves:
            move = chess.Move.from_uci(uci)
            sans.append(board.san(move))
            board.push(move)
        return sans


class Step(NamedTuple):
    move: chess.Move
    gambit: Gambit
    number: int  # which of the player's own moves in the line this is
    total: int  # 0 once the gambit itself is played and this answers one of their usual replies


class Reply(NamedTuple):
    """What opponents play against a gambit, and the answer to it."""
    move: str
    share: Optional[float]  # of the real games; None if there were too few
    answer: str
    then: List["Reply"]  # the most usual first

    @property
    def line(self) -> List[str]:
        """This reply, the answer, and how it usually goes on."""
        return [self.move, self.answer] + (self.then[0].line if self.then else [])


@lru_cache(maxsize=1)
def _data() -> dict:
    return json.loads(DATA.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _names() -> Dict[str, str]:
    return {epd: name for name, _moves, epd in _data()["names"]}


def opening_name(board: chess.Board) -> str:
    """Name of the position on the board, or "" if it has none."""
    return _names().get(board.epd(), "")


@lru_cache(maxsize=1)
def gambits() -> List[Gambit]:
    return [Gambit(g["name"], g["white"], g["against"], g["moves"].split(), g["idea"], g["score"])
            for g in _data()["gambits"]]


@lru_cache(maxsize=1)
def _replies() -> dict:
    return json.loads(REPLIES.read_text(encoding="utf-8"))


def replies(gambit: Gambit) -> List[Reply]:
    """Their usual replies once the gambit is played (training/gambits/ found the answers)."""
    def read(tree: dict) -> List[Reply]:
        return [Reply(move, share, answer, read(then)) for move, (share, answer, then) in tree.items()]
    return read(_replies().get(gambit.key, {}))


@lru_cache(maxsize=8192)
def _plain(text: str) -> str:
    """Without capitals and accents, so that "goring" finds the Göring Gambit."""
    apart = unicodedata.normalize("NFKD", text.lower().replace("ø", "o"))
    return "".join(c for c in apart if not unicodedata.combining(c)).replace("’", "'")


def search(text: str, limit: int = 40, white: Optional[bool] = None) -> List[Gambit]:
    """Every named opening matching the words, the gambits first. `white`: only for that side."""
    words = _plain(text).split()
    ours = [g for g in gambits() if white in (None, g.white)]
    if not words:
        return ours

    def matches(*fields: str) -> bool:
        return all(w in _plain(" ".join(fields)) for w in words)

    found = [g for g in ours if matches(g.name, g.against)]
    seen = {g.key for g in found}
    others = sorted((row for row in _data()["names"] if matches(row[0])),
                    key=lambda row: (len(row[0]), len(row[1])))
    for name, moves, _epd in others:
        if len(found) >= limit:
            break
        if moves not in seen and white in (None, len(moves.split()) % 2 == 1):
            found.append(_from_line(name, moves))
    return found


def _from_line(name: str, moves: str) -> Gambit:
    line = moves.split()
    return Gambit(name, len(line) % 2 == 1, "", line, "", None)


@lru_cache(maxsize=1)
def _passing() -> Dict[str, List[Gambit]]:
    """For each position, the gambits whose player has a move of the line to make there."""
    places: Dict[str, List[Gambit]] = {}
    for gambit in gambits():
        board = chess.Board()
        for uci in gambit.moves:
            if board.turn == gambit.white:
                places.setdefault(board.epd(), []).append(gambit)
            board.push_uci(uci)
    return places


class Plan:
    """The gambits that are switched on. Newest first when two would clash."""

    def __init__(self, keys: List[str] = ()) -> None:
        self.keys: List[str] = []
        self._steps: Dict[str, Step] = {}
        self._answers: Dict[str, Step] = {}
        for key in keys:
            self.set(key, True)

    def set(self, key: str, on: bool) -> None:
        self.keys = [k for k in self.keys if k != key] + ([key] if on else [])
        self._steps, self._answers = {}, {}
        for each in self.keys:
            try:
                self._learn(self._find(each))
            except (ValueError, AssertionError):  # a damaged settings file
                continue

    @staticmethod
    def _find(key: str) -> Gambit:
        for gambit in gambits():
            if gambit.key == key:
                return gambit
        name = next((n for n, moves, _ in _data()["names"] if moves == key), "Your line")
        return _from_line(name, key)

    def _learn(self, gambit: Gambit) -> None:
        board = chess.Board()
        total = len(gambit.moves[0 if gambit.white else 1::2])
        steps = {}
        for ply, uci in enumerate(gambit.moves):
            move = board.parse_uci(uci)
            if board.turn == gambit.white:
                steps[board.epd()] = Step(move, gambit, ply // 2 + 1, total)
            board.push(move)
        self._steps.update(steps)
        self._study(gambit, board, replies(gambit))

    def _study(self, gambit: Gambit, board: chess.Board, found: List[Reply]) -> None:
        for reply in found:
            board.push(board.parse_uci(reply.move))
            answer = board.parse_uci(reply.answer)
            self._answers[board.epd()] = Step(answer, gambit, board.fullmove_number, 0)
            board.push(answer)
            self._study(gambit, board, reply.then)
            board.pop()
            board.pop()

    def offers(self, board: chess.Board) -> List[Gambit]:
        """Gambits that fit what the opponent played, and are not on yet."""
        if board.fullmove_number < 2 and board.turn == chess.WHITE:
            return []  # the opponent has not shown anything
        return [g for g in _passing().get(board.epd(), []) if g.key not in self.keys]

    def next(self, board: chess.Board) -> Optional[Step]:
        """The gambit's move here. Works by position, so move order is free."""
        place = board.epd()
        return self._steps.get(place) or self._answers.get(place)
