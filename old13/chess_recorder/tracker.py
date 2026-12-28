"""Turns a stream of piece placements into a recorded game."""
from __future__ import annotations

import datetime
from pathlib import Path
from typing import Dict, List, Optional

import chess
import chess.engine
import chess.pgn

from .history import SIDE

Placement = Dict[int, chess.Piece]

START: Placement = chess.Board().piece_map()
RESYNC_AFTER = 1.5  # seconds an unexplained position must stay before we trust it


class GameTracker:
    def __init__(self, games_dir: Path) -> None:
        self.games_dir = games_dir
        self.board = chess.Board()
        self.synced = False  # True once the board matches the screen
        self.path: Optional[Path] = None
        self.side: Optional[chess.Color] = None  # the user's
        self._scores: Dict[str, chess.engine.Score] = {}  # White's view, by position
        self._odd: Optional[Placement] = None
        self._odd_since = 0.0

    def new_game(self, board: Optional[chess.Board] = None) -> None:
        self.board = board or chess.Board()
        self.path = None
        self._scores = {}
        self._odd = None

    def note(self, side: chess.Color, score: chess.engine.Score, final: bool) -> None:
        """Remember what the engine thinks of the position on the board."""
        key = self.board.epd()
        news = self.side != side or self._scores.get(key) != score
        self.side, self._scores[key] = side, score
        if final and news and self.path:
            self.save()

    # ---------------------------------------------------------- observing

    def observe(
        self, seen: Placement, now: float, likely_turn: Optional[chess.Color] = None,
        covered: bool = False,
    ) -> Optional[str]:
        """Take in one steady reading. Returns what changed, or None.

        A picture can't show whose turn it is. `likely_turn` is assumed when a
        game is joined in the middle; the next move corrects it if it was wrong.
        With something `covered`, only moves that explain it all are believed.
        """
        if seen == self.board.piece_map():
            self._odd = None
            if not self.synced:
                self.synced = True
                return "synced"
            return None

        if seen == START:
            self.new_game()
            self.synced = True
            return "new game"

        if self.synced:
            event = self._explain(seen)
            if event:
                self._odd = None
                self.save()
                return event

        opening = find_line(chess.Board(), seen, 2)
        if opening:  # a new game whose first moves were quick
            self.new_game()
            for move in opening:
                self.board.push(move)
            self.synced = True
            self.save()
            return "new game"

        if covered:
            return None

        # Nothing legal explains it: the app was started mid-game, a move was
        # missed, or the position was set up by hand.
        if self._odd != seen:
            self._odd, self._odd_since = seen, now
        wait = RESYNC_AFTER if self.synced else 0.0
        if now - self._odd_since < wait or self._piece_in_hand(seen):
            return None
        board = self._board_from(seen, likely_turn)
        if board is None:
            return None
        self.new_game(board)
        self.synced = True
        return "resynced"

    def _explain(self, seen: Placement) -> Optional[str]:
        line = find_line(self.board, seen, 2)
        if line:
            for move in line:
                self.board.push(move)
            return "moved"

        # Takeback, or a move that was corrected before it was finished.
        trial = self.board.copy()
        for back in range(1, 5):
            if not trial.move_stack:
                break
            trial.pop()
            if trial.piece_map() == seen:
                self.board = trial
                return "took back"
            if back <= 2:
                line = find_line(trial, seen, 1)
                if line:
                    trial.push(line[0])
                    self.board = trial
                    return "moved"

        # Joined mid-game with the wrong side to move.
        if not self.board.move_stack and self.board.fen() != chess.STARTING_FEN:
            other = self._with_turn(not self.board.turn)
            if other:
                line = find_line(other, seen, 1)
                if line:
                    other.push(line[0])
                    self.board = other
                    return "moved"
        return None

    def _piece_in_hand(self, seen: Placement) -> bool:
        """True if the only change is one missing man: it is being dragged."""
        if not self.synced:
            return False
        known = self.board.piece_map()
        return len(known) - len(seen) == 1 and all(known.get(s) == p for s, p in seen.items())

    def _board_from(
        self, seen: Placement, likely_turn: Optional[chess.Color]
    ) -> Optional[chess.Board]:
        board = chess.Board(None)
        board.set_piece_map(seen)
        if likely_turn is not None:
            board.turn = likely_turn
        elif self.synced:
            board.turn = self.board.turn
        for color, rank in ((chess.WHITE, 0), (chess.BLACK, 7)):
            if board.king(color) == chess.square(4, rank):
                for file in (0, 7):
                    corner = chess.square(file, rank)
                    if board.piece_at(corner) == chess.Piece(chess.ROOK, color):
                        board.castling_rights |= chess.BB_SQUARES[corner]
        if not board.is_valid():
            board.turn = not board.turn
        return board if board.is_valid() else None

    def fits_turned(self, seen: Placement) -> bool:
        """True if a reading only makes sense with the board the other way up.

        `seen` was read upside down, as was the whole game so far. A pawn move
        gives that away: pawns would be walking backwards.
        """
        if not self.synced or seen == self.board.piece_map():
            return False
        for board in (self.board, self._with_turn(not self.board.turn)):
            if board and find_line(board, seen, 2):
                return False
        upright = {63 - square: piece for square, piece in seen.items()}
        for turn in (chess.WHITE, chess.BLACK):
            board = chess.Board(None)
            board.set_piece_map({63 - s: p for s, p in self.board.piece_map().items()})
            board.turn = turn
            if find_line(board, upright, 1):
                return True
        return False

    # ----------------------------------------------------- user corrections

    def _with_turn(self, turn: chess.Color) -> Optional[chess.Board]:
        board = self.board.copy(stack=False)
        board.turn = turn
        board.ep_square = None
        return board if board.is_valid() else None

    def switch_turn(self) -> bool:
        board = self._with_turn(not self.board.turn)
        if board is None:
            return False
        self.new_game(board)
        return True

    # --------------------------------------------------------------- output

    def moves_text(self) -> str:
        board = self.board.root()
        return board.variation_san(self.board.move_stack) if self.board.move_stack else ""

    def pgn(self) -> str:
        game = chess.pgn.Game.from_board(self.board)
        game.headers["Event"] = "Recorded from screen"
        game.headers["Site"] = "?"
        game.headers["Date"] = datetime.date.today().strftime("%Y.%m.%d")
        if self.side is not None:
            game.headers[SIDE] = "White" if self.side else "Black"
        board = game.board()
        node: Optional[chess.pgn.GameNode] = game
        while node is not None:
            score = self._scores.get(board.epd())
            if score is not None:
                node.set_eval(chess.engine.PovScore(score, chess.WHITE))
            node = node.next()
            if node is not None:
                board.push(node.move)
        return str(game) + "\n"

    def save(self) -> Optional[Path]:
        if not self.board.move_stack:
            return None
        if self.path is None:
            self.games_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            self.path = self.games_dir / f"{stamp}.pgn"
            suffix = 2
            while self.path.exists():
                self.path = self.games_dir / f"{stamp}_{suffix}.pgn"
                suffix += 1
        self.path.write_text(self.pgn(), encoding="utf-8")
        return self.path


def find_line(board: chess.Board, target: Placement, depth: int) -> Optional[List[chess.Move]]:
    """Shortest run of legal moves, up to `depth`, that produces `target`."""
    for limit in range(1, depth + 1):
        line = _search(board.copy(stack=False), target, limit)
        if line:
            return line
    return None


def _search(board: chess.Board, target: Placement, depth: int) -> Optional[List[chess.Move]]:
    current = board.piece_map()
    changed = sum(current.get(s) != target.get(s) for s in chess.SQUARES)
    if changed > 4 * depth:  # castling changes the most squares: four
        return None
    for move in board.legal_moves:
        board.push(move)
        if depth == 1:
            if board.piece_map() == target:
                board.pop()
                return [move]
        else:
            rest = _search(board, target, depth - 1)
            if rest:
                board.pop()
                return [move] + rest
        board.pop()
    return None
