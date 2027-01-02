"""Reads the opponent's rating off the screen, next to the board.

Your men are at the bottom, so the opponent's name is above the board or, on
sites that put names at the side, beside its top half. Runs locally.
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import List, NamedTuple, Optional, Tuple

import cv2
import numpy as np

MODEL = Path(__file__).with_name("ratings.onnx")
HEIGHT, WIDTH = 24, 256
CLASSES = "0123456789()?~ "  # ~ stands for any other character
MIN_SURE = 0.6  # for every digit, in each look
LOWEST, HIGHEST = 100, 3500
MARGINS = (1, 2, 3)  # pixels around a line; most looks must agree on a number
# A number on its own, perhaps in brackets: not part of a name, clock or score.
ALONE = re.compile(r"(?<![^ (])(\d{3,4})(?=\??\)?(?: |$))")
SPLIT = re.compile(r"(?:^| )\(?\d+ \d+[?)]*(?= |$)")  # a number read as two halves


class Line(NamedTuple):
    x: int
    y: int
    height: int
    text: str
    sure: List[float]  # for each character


class RatingReader:
    def __init__(self, model: Path = MODEL) -> None:
        self._net = cv2.dnn.readNetFromONNX(np.frombuffer(model.read_bytes(), np.uint8))  # see ai.py

    def read(self, above: Optional[np.ndarray], beside: Optional[np.ndarray],
             unit: float) -> Optional[int]:
        """The opponent's rating, or None. The strip above the board counts first.

        `unit` is the size of a square, in pixels of these pictures.
        """
        for strip, lowest_first in ((above, True), (beside, False)):
            if strip is None or min(strip.shape[:2]) < 8:
                continue
            looks = [self.lines(strip, unit, margin) for margin in MARGINS]
            found = []
            for same in zip(*looks):  # one line of text, looked at a few times
                votes = Counter(number for line in same for number in set(_ratings(line)))
                found += [(same[0].y, same[0].x, number) for number, count in votes.items()
                          if count > len(MARGINS) / 2]
            if found:  # the one closest to the board, or to its top edge
                key = (lambda f: (-f[0], f[1])) if lowest_first else (lambda f: f)
                return min(found, key=key)[2]
        return None

    def lines(self, strip: np.ndarray, unit: float, margin: int = 2) -> List[Line]:
        grey = cv2.cvtColor(strip, cv2.COLOR_BGR2GRAY)
        boxes = _text_boxes(grey, unit, margin)
        crops = [grey[y:y + h, x:x + w] for x, y, w, h in boxes]
        batch = np.stack([_normalised(c) for c in crops])[:, None] if crops else None
        if batch is None:
            return []
        self._net.setInput(batch)
        scores = self._net.forward()[:, :, 0]
        scores = np.exp(scores - scores.max(axis=1, keepdims=True))
        scores /= scores.sum(axis=1, keepdims=True)
        return [Line(x, y, h, *_decode(s)) for (x, y, _w, h), s in zip(boxes, scores)]


def _ratings(line: Line) -> List[int]:
    found = []
    if SPLIT.search(line.text):
        return found
    for match in ALONE.finditer(line.text):
        number = int(match[1])
        if (LOWEST <= number <= HIGHEST and match[1][0] != "0"
                and min(line.sure[match.start(1):match.end(1)]) >= MIN_SURE):
            found.append(number)
    return found


def _text_boxes(grey: np.ndarray, unit: float, margin: int) -> List[Tuple[int, int, int, int]]:
    """Boxes around things that have the size and shape of a line of text."""
    paper = cv2.medianBlur(grey, min(51, (min(grey.shape) - 1) // 2 * 2 + 1))
    ink = (cv2.absdiff(grey, paper) > 28).astype(np.uint8)
    # Pictures and frames are taller than letters.
    _n, parts, stats, _centres = cv2.connectedComponentsWithStats(ink)
    ink[(stats[:, cv2.CC_STAT_HEIGHT] > unit * 0.34)[parts]] = 0
    # A name may have a "_" in it, too low down to join the letters beside it.
    for x, y, w, h, _area in stats[1:]:
        if w >= 3 * h and unit * 0.05 <= w <= unit * 0.25:
            ink[max(0, y - round(unit * 0.09)):y, x:x + w] = 255
    # Letters and words of one line grow together, but not a picture next to them.
    joined = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((1, max(5, round(unit * 0.09))), np.uint8))
    _n, _labels, stats, _centres = cv2.connectedComponentsWithStats(joined)
    boxes = []
    for x, y, w, h, _area in stats[1:]:
        if 7 <= h <= unit * 0.45 and w >= h * 1.2:
            left, top = max(0, x - margin), max(0, y - margin)
            boxes.append((left, top, min(grey.shape[1], x + w + margin) - left,
                          min(grey.shape[0], y + h + margin) - top))
    return boxes[:60]


def _normalised(crop: np.ndarray) -> np.ndarray:
    """Same as in training/ratings.py: ink is positive, paper is zero."""
    width = max(4, round(crop.shape[1] * HEIGHT / crop.shape[0]))
    crop = cv2.resize(crop.astype(np.float32), (width, HEIGHT), interpolation=cv2.INTER_LINEAR)
    crop = crop[:, -WIDTH:]  # the rating is at the end of a long line
    paper = np.median(np.concatenate([crop[0], crop[-1], crop[:, 0], crop[:, -1]]))
    ink = np.abs(crop - paper)
    out = np.zeros((HEIGHT, WIDTH), np.float32)
    out[:, :crop.shape[1]] = ink / max(30.0, float(ink.max()))
    return out


def _decode(scores: np.ndarray) -> Tuple[str, List[float]]:
    text, sure, last = "", [], 0
    for step, label in enumerate(scores.argmax(axis=0)):
        chance = float(scores[label, step])
        if label and label != last:
            text += CLASSES[label - 1]
            sure.append(chance)
        elif label:
            sure[-1] = max(sure[-1], chance)
        last = label
    return text, sure


def strips(x: float, y: float, side: float, screen: Tuple[float, float, float, float]):
    """Where to look, around a board: (above, beside), as x, y, width, height."""
    left, top, width, height = screen
    unit = side / 8
    above_top = max(top, y - unit * 1.1)
    # The bar and the page's own labels sit right at the edge.
    above = (x, above_top, side, y - above_top)
    beside_left = x + side + unit * 0.1
    beside = (beside_left, max(top, y), min(left + width - beside_left, unit * 6), side / 2)
    return tuple(r if r[2] >= 40 and r[3] >= 10 else None for r in (above, beside))
