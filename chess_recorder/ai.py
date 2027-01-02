"""A small neural network that recognises pieces it has not been shown before.

It was trained on more than 100 on-screen piece sets (see training/). It runs
locally through OpenCV, so nothing leaves the computer.
"""
from __future__ import annotations

from pathlib import Path
from typing import List

import cv2
import numpy as np

from .vision import EMPTY, UNKNOWN, split_cells

MODEL = Path(__file__).with_name("pieces.onnx")
LABELS = "PNBRQKpnbrqk" + EMPTY
# Every square must be at least this likely. In tests on piece sets the network
# had never seen, 899 of 900 boards were read right or refused at this level.
MIN_SURE = 0.7
MIN_SURE_BY_RULES = 0.2  # enough where the rules struck out the first choice


def mixed_up(symbols: List[str]) -> str:
    """The men whose side can't be right: more than eight pawns, or more bishops (rooks ...) than
    promoting allows while the other side has none."""
    wrong = ""
    for side, other in (("PNBRQ", "pnbrq"), ("pnbrq", "PNBRQ")):
        count = [symbols.count(man) for man in side]
        extra = [0] + [max(0, n - most) for n, most in zip(count[1:], (2, 2, 2, 1))]
        if count[0] > 8:
            wrong += side[0]
        elif count[0] + sum(extra) > 8:
            wrong += "".join(man for man, twin, n in zip(side, other, extra) if n and twin not in symbols)
    return wrong


class AiReader:
    def __init__(self, model: Path = MODEL) -> None:
        # As bytes: OpenCV can't open a path with letters like é on Windows.
        self._net = cv2.dnn.readNetFromONNX(np.frombuffer(model.read_bytes(), np.uint8))
        self._cells = np.zeros((64, 1, 1, 3), np.uint8)
        self._table = np.zeros((64, len(LABELS)))
        self.latest = self._table  # the probabilities behind the last `read_symbols`

    def probabilities(self, board: np.ndarray) -> np.ndarray:
        """64 x 13 table: how likely each label is on each square."""
        cells = split_cells(board)
        if cells.shape != self._cells.shape:
            fresh = np.arange(64)
        else:  # a move changes a few squares, so only look at those again
            fresh = np.flatnonzero((cells != self._cells).any(axis=(1, 2, 3)))
        if len(fresh):
            self._net.setInput(cells[fresh].astype(np.float32).transpose(0, 3, 1, 2) / 255)
            scores = self._net.forward()
            scores = np.exp(scores - scores.max(axis=1, keepdims=True))
            self._table[fresh] = scores / scores.sum(axis=1, keepdims=True)
            self._cells = cells.copy()
        return self._table.copy()

    def read_symbols(self, board: np.ndarray) -> List[str]:
        """One symbol per square, or UNKNOWN where it can't be sure."""
        table = self.probabilities(board)
        self.latest = sure = table.copy()
        # The rules of chess settle the doubtful squares: no pawns on the outer
        # rows, and exactly one king each.
        for pawn in ("P", "p"):
            table[:8, LABELS.index(pawn)] = table[56:, LABELS.index(pawn)] = 0
        kings = [LABELS.index("K"), LABELS.index("k")]
        places = [int(np.argmax(table[:, k])) for k in kings]
        table[:, kings] = 0
        best = table.argmax(axis=1)
        for place, king in zip(places, kings):
            best[place] = king
        symbols = [
            LABELS[label] if self._acceptable(sure[square], label) else UNKNOWN
            for square, label in enumerate(best)
        ]
        for kind in mixed_up(symbols):
            symbols = [UNKNOWN if symbol == kind else symbol for symbol in symbols]
        return symbols

    @staticmethod
    def _acceptable(row: np.ndarray, label: int) -> bool:
        limit = MIN_SURE if label == row.argmax() else MIN_SURE_BY_RULES
        return bool(row[label] >= limit)
