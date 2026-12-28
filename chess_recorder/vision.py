"""Finds a chess board in a screenshot and reads the pieces on it.

Nothing here is tied to one chess site. The look of each piece is learned from
the user's own screen while the board shows the starting position.
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Tuple
from zipfile import BadZipFile

import chess
import cv2
import numpy as np

CELL = 48  # every square is scaled to CELL x CELL pixels before it is compared
EMPTY = "."
UNKNOWN = "?"

FOREGROUND_DIFF = 26  # colour distance from the square's own background
MIN_PIECE_AREA = 0.10  # smaller blobs are move dots or coordinate labels
MIN_SCORE = 0.62
MIN_MARGIN = 0.015  # best piece must beat the runner-up by this much


class Rect(NamedTuple):
    x: float
    y: float
    size: float


# --------------------------------------------------------------- finding it


def same(a: np.ndarray, b: np.ndarray) -> bool:
    """True if two pictures are equal in every pixel."""
    return a.shape == b.shape and cv2.norm(a, b, cv2.NORM_INF) == 0


def find_board(image: np.ndarray) -> Optional[Rect]:
    """Locate a board in a BGR image from the 7x7 grid where squares meet."""
    # The finer probe is for small boards, whose pieces nearly touch the corners.
    found = _find_board(image, patch=5, off=5) or _find_board(image, patch=3, off=3)
    if found or min(image.shape[:2]) < 300:
        return found
    # On boards with a busy pattern, such as newspaper, the corners only show from afar.
    small = cv2.resize(image, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    found = _find_board(cv2.medianBlur(small, 5), patch=3, off=5)
    if found is None or min(found.x, found.y) < -2 or max(
            found.x - small.shape[1], found.y - small.shape[0]) + found.size > 2:
        return None  # from afar, only a whole board counts
    return Rect(*(2 * side for side in found))


def _find_board(image: np.ndarray, patch: int, off: int) -> Optional[Rect]:
    corners = _checker_corners(image, patch, off)
    if len(corners) < 30:
        return None
    xs, ys, signs = corners[:, 0], corners[:, 1], corners[:, 2]
    height, width = image.shape[:2]

    # +1 / -1 where a corner of that polarity lies within 2 px.
    lookup = np.zeros((2, height, width), np.uint8)
    for x, y, sign in corners:
        lookup[0 if sign > 0 else 1, y, x] = 1
    kernel = np.ones((5, 5), np.uint8)
    lookup = np.stack([cv2.dilate(layer, kernel) for layer in lookup])

    ii, jj = np.meshgrid(np.arange(7), np.arange(7))  # ii = column, jj = row
    layer = (ii + jj) % 2
    best: Tuple[int, float, float, float] = (0, 0, 0, 0)
    best_rank = (0, 0, 0)
    for x, y, sign in corners:
        if sign < 0:
            continue
        # The first inner corner has a light square at its top left. Its lattice
        # neighbour six squares along has the same polarity.
        same_row = (np.abs(ys - y) <= 2) & (signs > 0) & (xs - x >= 6 * 14)
        for far_x in xs[same_row]:
            step = (far_x - x) / 6
            if y + 6 * step >= height:
                continue
            px = np.rint(x + ii * step).astype(int)
            py = np.rint(y + jj * step).astype(int)
            hits = int(lookup[layer, py, px].sum())
            # Among complete boards take the biggest: pages also show thumbnails.
            rank = (min(hits, 44), round(step / 4), hits)
            if rank > best_rank:
                best_rank = rank
                best = (hits, float(x), float(y), float(step))
    hits, x0, y0, step = best
    if hits < 38:
        return None

    # Refine with every matched corner.
    cols, rows, mx, my = [], [], [], []
    for i in range(7):
        for j in range(7):
            want = 1 if (i + j) % 2 == 0 else -1
            distance = np.hypot(xs - (x0 + i * step), ys - (y0 + j * step))
            distance[signs != want] = 1e9
            k = int(np.argmin(distance))
            if distance[k] <= 3.5:
                cols.append(i), rows.append(j), mx.append(xs[k]), my.append(ys[k])
    n = len(cols)
    lhs = np.zeros((2 * n, 3))
    lhs[:n, 0], lhs[:n, 2] = cols, 1
    lhs[n:, 0], lhs[n:, 1] = rows, 1
    solution, *_ = np.linalg.lstsq(lhs, np.array(mx + my, float), rcond=None)
    step, oy, ox = solution
    return Rect(float(ox - step), float(oy - step), float(step * 8))


def _checker_corners(image: np.ndarray, patch: int, off: int) -> np.ndarray:
    """Points where light/dark squares meet diagonally: rows of (x, y, sign).

    Compares four patch-sized areas whose centres lie `off` px from the point.
    """
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    height, width = gray.shape
    if min(height, width) <= 2 * off:
        return np.zeros((0, 3), int)
    kernel = np.ones((patch, patch), np.uint8)
    low, high = cv2.erode(gray, kernel), cv2.dilate(gray, kernel)

    def quads(a: np.ndarray) -> List[np.ndarray]:  # seen from every point not at the edge
        near, far = slice(0, -2 * off), slice(2 * off, None)
        return [a[near, near], a[far, far], a[near, far], a[far, near]]

    lows, highs = quads(low), quads(high)
    found = []
    for (a, b), (c, d), sign in (((0, 1), (2, 3), 1), ((2, 3), (0, 1), -1)):
        # `subtract` stops at 0
        response = cv2.subtract(cv2.min(lows[a], lows[b]), cv2.max(highs[c], highs[d]))
        mask = np.zeros_like(gray)
        mask[off:-off, off:-off] = cv2.threshold(response, 10, 1, cv2.THRESH_BINARY)[1]
        _, _, stats, centres = cv2.connectedComponentsWithStats(mask, connectivity=8)
        points = np.rint(centres[1:][stats[1:, cv2.CC_STAT_AREA] <= 120]).astype(int)
        found.append(np.column_stack((points, np.full(len(points), sign))))
    return np.concatenate(found)[:4000]


# -------------------------------------------------------------- reading it


def split_cells(board: np.ndarray) -> np.ndarray:
    """Cut a board image into 64 normalised cells, row by row from the top left."""
    side = cv2.resize(board, (CELL * 8, CELL * 8), interpolation=cv2.INTER_AREA)
    grid = side.reshape(8, CELL, 8, CELL, 3).swapaxes(1, 2)
    return grid.reshape(64, CELL, CELL, 3)


PARITY = np.array([(i // 8 + i % 8) % 2 for i in range(64)])  # light and dark squares


def _background(cell: np.ndarray) -> np.ndarray:
    ring = np.concatenate(
        [cell[2:5].reshape(-1, 3), cell[-5:-2].reshape(-1, 3),
         cell[:, 2:5].reshape(-1, 3), cell[:, -5:-2].reshape(-1, 3)]
    )
    return np.median(ring, axis=0)


def silhouette(cell: np.ndarray) -> np.ndarray:
    """Filled mask of whatever stands on the square, 0/1."""
    diff = np.abs(cell.astype(np.int16) - _background(cell)).max(axis=2)
    mask = (diff > FOREGROUND_DIFF).astype(np.uint8)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    filled = np.zeros_like(mask)
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        cx, cy = x + w / 2, y + h / 2
        in_middle = 0.2 * CELL < cx < 0.8 * CELL and 0.15 * CELL < cy < 0.85 * CELL
        if in_middle and w * h > 20:  # skips labels printed in the corners
            cv2.drawContours(filled, [contour], -1, 1, cv2.FILLED)
    return filled


def piece_left(before: np.ndarray, after: np.ndarray, covered: np.ndarray) -> bool:
    """True if a piece seen `before` is gone from its square. `covered` pixels don't count.

    A highlight changes the square around a piece, not the piece, so only the
    pixels of the piece itself are compared.
    """
    change = np.abs(after.astype(np.int16) - before).max(axis=2)

    def cells(flat: np.ndarray) -> np.ndarray:
        return flat.reshape(8, CELL, 8, CELL).swapaxes(1, 2).reshape(64, CELL, CELL)

    for cell, now, changed, under in zip(split_cells(before), split_cells(after),
                                         cells(change), cells(covered)):
        contrast = np.abs(cell.astype(np.int16) - _background(cell)).max(axis=2)
        shape = silhouette(cell)
        piece = (shape > 0) & ~under
        strong = piece & (contrast > 60)
        if strong.sum() >= 25 and (changed[strong] > 30).mean() > 0.5:
            return True
        # Little to go on, such as a white pawn under the arrow on a pale
        # square: does it look more like the empty square than like the piece?
        around = (cv2.dilate(shape, np.ones((3, 3), np.uint8)) == 0) & ~under
        if piece.sum() >= 12 and around.sum() >= 12 and changed[piece].mean() > 12:
            paper = np.median(now[around], axis=0)
            empty = np.abs(now[piece].astype(np.int16) - paper).max(axis=1).mean()
            if empty < 0.5 * changed[piece].mean():
                return True
    return False


class Template(NamedTuple):
    symbol: str
    mask: np.ndarray
    pixels: np.ndarray


class PieceReader:
    """Recognises pieces by silhouette and colour."""

    def __init__(self, min_score: float = MIN_SCORE) -> None:
        self.min_score = min_score
        self.templates: List[Template] = []

    @property
    def ready(self) -> bool:
        return len({t.symbol for t in self.templates}) == 12

    # learning

    @staticmethod
    def starting_side(board: np.ndarray) -> Optional[chess.Color]:
        """Colour at the bottom if this is the starting position, else None."""
        cells = split_cells(board)
        masks = [silhouette(c) for c in cells]
        filled = [m.mean() >= MIN_PIECE_AREA for m in masks]
        if filled != [True] * 16 + [False] * 32 + [True] * 16:
            return None

        def brightness(indices: range) -> float:
            return float(np.mean([cells[i][masks[i] > 0].mean() for i in indices]))

        top, bottom = brightness(range(16)), brightness(range(48, 64))
        if abs(top - bottom) < 25:
            return None
        # Mirrored pieces must look alike, which rules out other full set-ups.
        for row in (0, 56):
            for a, b in ((0, 7), (1, 6), (2, 5)):
                if _overlap(masks[row + a], masks[row + b]) < 0.7:
                    return None
        return chess.WHITE if bottom > top else chess.BLACK

    def learn(self, board: np.ndarray, bottom: chess.Color) -> None:
        cells = split_cells(board)
        start = chess.Board()
        self.templates = []
        for index, cell in enumerate(cells):
            piece = start.piece_at(square_at(index, bottom))
            if piece:
                self.templates.append(
                    Template(piece.symbol(), silhouette(cell), cv2.GaussianBlur(cell, (3, 3), 0))
                )

    # reading

    def read_symbols(self, board: np.ndarray) -> List[str]:
        return [self._classify(cell) for cell in split_cells(board)]

    def _classify(self, cell: np.ndarray) -> str:
        mask = silhouette(cell)
        area = float(mask.mean())
        if area < 0.02:
            return EMPTY
        pixels = cv2.GaussianBlur(cell, (3, 3), 0)
        scores: Dict[str, float] = {}
        for template in self.templates:
            score = _similarity(mask, pixels, template)
            scores[template.symbol] = max(score, scores.get(template.symbol, 0.0))
        ranked = sorted(scores.items(), key=lambda kv: -kv[1])
        if len(ranked) > 1 and ranked[0][1] >= self.min_score:
            if ranked[0][1] - ranked[1][1] >= MIN_MARGIN:
                return ranked[0][0]
            return UNKNOWN
        return EMPTY if area < MIN_PIECE_AREA else UNKNOWN

    # storage

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            path,
            symbols=np.array([t.symbol for t in self.templates]),
            masks=np.stack([t.mask for t in self.templates]),
            pixels=np.stack([t.pixels for t in self.templates]),
        )

    def load(self, path: Path) -> bool:
        try:
            with np.load(path, allow_pickle=False) as data:
                self.templates = [
                    Template(str(s), m, p)
                    for s, m, p in zip(data["symbols"], data["masks"], data["pixels"])
                ]
        except (OSError, KeyError, ValueError, EOFError, BadZipFile):  # damaged: learn them again
            return False
        return self.ready


def _overlap(a: np.ndarray, b: np.ndarray) -> float:
    union = np.count_nonzero(a | b)
    return np.count_nonzero(a & b) / union if union else 0.0


def _similarity(mask: np.ndarray, pixels: np.ndarray, template: Template) -> float:
    both = (mask & template.mask).astype(bool)
    shared = np.count_nonzero(both)
    if shared < 40:
        return 0.0
    difference = np.abs(pixels[both].astype(np.int16) - template.pixels[both]).mean()
    return _overlap(mask, template.mask) * max(0.0, 1.0 - difference / 110.0)


# ------------------------------------------------------------- orientation


def square_at(index: int, bottom: chess.Color) -> chess.Square:
    """Chess square for a cell index counted from the top left of the screen."""
    row, col = divmod(index, 8)
    if bottom == chess.WHITE:
        return chess.square(col, 7 - row)
    return chess.square(7 - col, row)


def cell_of(square: chess.Square, bottom: chess.Color) -> Tuple[int, int]:
    """(column, row) on screen for a chess square."""
    file, rank = chess.square_file(square), chess.square_rank(square)
    return (file, 7 - rank) if bottom == chess.WHITE else (7 - file, rank)


# How strongly a man tends to stay on its own side of the board.
HOMEBODY = {"p": 1, "n": 1, "b": 1, "r": 1.5, "q": 0.3, "k": 2}


def side_lean(symbols: List[str]) -> float:
    """Above 0 if White seems to be at the bottom, below 0 for Black.

    The average height, in rows, at which men stand on their own side. It stays
    beyond 1 either way until well into the endgame.
    """
    lean = weight = 0.0
    for index, symbol in enumerate(symbols):
        if symbol.lower() in HOMEBODY:
            height = index // 8 - 3.5  # positive in the lower half
            strength = HOMEBODY[symbol.lower()]
            lean += strength * (height if symbol.isupper() else -height)
            weight += strength
    return lean / weight if weight else 0.0


def last_mover(board: np.ndarray, symbols: List[str]) -> Optional[chess.Color]:
    """Who moved last, going by the two squares that sites highlight."""
    rings = np.array([_background(cell) for cell in split_cells(board)])
    lit = []
    for shade in (0, 1):
        usual = np.median(rings[PARITY == shade], axis=0)
        off = np.abs(rings - usual).max(axis=1)
        lit += [i for i in range(64) if PARITY[i] == shade and off[i] > 18]
    arrived = [symbols[i] for i in lit if symbols[i] not in (EMPTY, UNKNOWN)]
    if len(lit) != 2 or len(arrived) != 1:
        return None  # no highlight, castling, or squares marked by the user
    return arrived[0].isupper()


def shades(board: np.ndarray) -> np.ndarray:
    """The usual colours of the two kinds of squares."""
    rings = np.array([_background(cell) for cell in split_cells(board)])
    return np.array([np.median(rings[PARITY == shade], axis=0) for shade in (0, 1)])


def overlaid(board: np.ndarray, symbols: List[str], usual: Optional[np.ndarray] = None) -> bool:
    """True if a window or menu lies over part of the board.

    Under it the squares look empty, but they have one colour instead of two.
    Squares that a site or the user marked keep their light and dark. `usual`
    are the `shades` of the board without anything on it, if they are known.
    """
    usual = shades(board) if usual is None else usual
    rings = np.array([_background(cell) for cell in split_cells(board)])
    empty = np.array([symbol == EMPTY for symbol in symbols])
    odd = empty & (np.abs(rings - usual[PARITY]).max(axis=1) > 20)
    parts = [rings[odd & (PARITY == shade)] for shade in (0, 1)]
    if min(map(len, parts)) < 2 or np.abs(usual[0] - usual[1]).max() < 25:
        return False
    return bool(np.abs(np.median(parts[0], axis=0) - np.median(parts[1], axis=0)).max() < 4)


def to_placement(symbols: List[str], bottom: chess.Color) -> Optional[Dict[int, chess.Piece]]:
    """Piece map for the reading, or None if any square could not be read."""
    if UNKNOWN in symbols:
        return None
    return {
        square_at(i, bottom): chess.Piece.from_symbol(s)
        for i, s in enumerate(symbols)
        if s != EMPTY
    }
