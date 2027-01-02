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
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    # The finer probe is for small boards, whose pieces nearly touch the corners.
    for patch, off in ((5, 5), (3, 3)):
        found = _find_board(gray, patch, off)
        if found and not _goes_on(gray, found):
            return found
    return _find_hidden(gray)


def _find_board(gray: np.ndarray, patch: int, off: int) -> Optional[Rect]:
    corners = _checker_corners(gray, patch, off)
    if len(corners) < 30:
        return None
    xs, ys, signs = corners[:, 0], corners[:, 1], corners[:, 2]
    height, width = gray.shape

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
    step, ox, oy = _solve(np.array(cols), np.array(rows), np.array(mx), np.array(my))
    return Rect(ox - step, oy - step, step * 8)


def _checker_corners(gray: np.ndarray, patch: int, off: int) -> np.ndarray:
    """Points where light/dark squares meet diagonally: rows of (x, y, sign).

    Compares four patch-sized areas whose centres lie `off` px from the point.
    """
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


II, JJ = np.meshgrid(np.arange(7), np.arange(7))  # column and row of the inner corners
SIGNS = 1 - 2 * ((II + JJ) % 2)  # +1: light at the top left and bottom right


def _find_hidden(gray: np.ndarray) -> Optional[Rect]:
    """A board whose corners are partly lost under glow, lines, badges or a rough texture.

    Every place and size is tried on a small map of the corners, and the whole grid counts
    together, so that no single corner has to be there.
    """
    shrink = max(1, round(max(gray.shape) / 720))
    small = cv2.resize(gray, None, fx=1 / shrink, fy=1 / shrink, interpolation=cv2.INTER_AREA)
    if min(small.shape) < 130:
        return None
    votes = _votes(small, 5, 4)
    kernel = np.ones((5, 5), np.uint8)
    light, dark = cv2.max(cv2.dilate(votes, kernel), 0), cv2.min(cv2.erode(votes, kernel), 0)
    coarse = (light + dark)[::4, ::4].copy()  # in one piece, which is faster to add up
    for _ in range(3):
        score, x, y, step = _best_grid(coarse)
        if score < 22 * FULL:
            return None
        guess = _nudge(votes, 4 * x, 4 * y, 4 * step)
        found = _fit(gray, *(shrink * (side + 0.5) - 0.5 for side in guess[:2]), shrink * guess[2])
        if found and not _goes_on(gray, found):
            return found
        reach = int(7 * step) + 1  # look elsewhere
        coarse[max(0, int(y - step)):y + reach, max(0, int(x - step)):x + reach] = 0
    return None


FULL = 8  # votes of a clear corner


def _votes(gray: np.ndarray, patch: int, off: int) -> np.ndarray:
    """How clearly two light and two dark squares meet: above 0 if the top left is light."""
    mean = cv2.copyMakeBorder(cv2.blur(gray, (patch, patch)), off, off, off, off,
                              cv2.BORDER_REPLICATE)
    near, far = slice(0, -2 * off), slice(2 * off, None)
    a, b, c, d = mean[near, near], mean[far, far], mean[near, far], mean[far, near]
    light = cv2.subtract(cv2.min(a, b), cv2.max(c, d))  # `subtract` stops at 0
    dark = cv2.subtract(cv2.min(c, d), cv2.max(a, b))
    return cv2.min(light, FULL).astype(np.int16) - cv2.min(dark, FULL)


def _best_grid(votes: np.ndarray) -> Tuple[int, int, int, float]:
    """The 7x7 grid with the most votes: score, first corner, step."""
    best = (0, 0, 0, 0.0)
    height, width = votes.shape
    for step in np.arange(5, (min(height, width) - 1) / 6, 0.25):
        shifts = np.rint(np.arange(7) * step).astype(int)
        total = _in_turn([votes[:, shift:width - shifts[6] + shift] for shift in shifts])
        total = _in_turn([total[shift:height - shifts[6] + shift] for shift in shifts])
        y, x = divmod(int(total.argmax()), total.shape[1])
        if total[y, x] > best[0]:
            best = (int(total[y, x]), x, y, float(step))
    return best


def _in_turn(parts: List[np.ndarray]) -> np.ndarray:
    """The first minus the second plus the third, and so on."""
    total = parts[0] - parts[1]
    for i, part in enumerate(parts[2:]):
        (np.subtract if i % 2 else np.add)(total, part, out=total)
    return total


def _nudge(votes: np.ndarray, x: float, y: float, step: float) -> Tuple[float, float, float]:
    """The middle of the grids around a first guess that fit best."""
    votes = cv2.blur(votes.astype(np.float32), (3, 3))
    around = np.arange(-8, 9)
    steps = step + np.arange(-2, 2.1, 0.25)
    scores = np.zeros((len(steps), 17, 17), np.float32)
    height, width = votes.shape
    for k, wide in enumerate(steps):
        cols = np.rint(x + 3 * (step - wide) + np.add.outer(np.arange(7) * wide, around))
        rows = np.rint(y + 3 * (step - wide) + np.add.outer(np.arange(7) * wide, around))
        rows = rows.clip(0, height - 1).astype(int)
        cols = cols.clip(0, width - 1).astype(int)
        part = votes[rows][:, :, cols]
        scores[k] = np.einsum("jyix,ji->yx", part, SIGNS)
    k, dy, dx = np.nonzero(scores >= scores.max() * 0.98)
    wide = steps[k]
    return (float((x + 3 * (step - wide) + around[dx]).mean()),
            float((y + 3 * (step - wide) + around[dy]).mean()), float(wide.mean()))


def _fit(gray: np.ndarray, x: float, y: float, step: float) -> Optional[Rect]:
    """The exact board near a first guess of its first inner corner, or None."""
    patch = max(3, round(step * 0.1)) | 1
    off = patch // 2 + max(1, round(step * 0.04))
    reach = max(3, round(step * 0.1))
    edge = reach + patch + off + 2
    left, top = int(x) - edge, int(y) - edge
    size = int(6 * step) + 2 * edge + 2
    # What lies outside the picture is flat, so nothing meets there.
    height, width = gray.shape
    part = gray[max(0, top):top + size, max(0, left):left + size]
    part = cv2.copyMakeBorder(part, max(0, -top), max(0, top + size - height), max(0, -left),
                              max(0, left + size - width), cv2.BORDER_REPLICATE)
    votes = _votes(part, patch, off)
    cols = np.rint(x - left + II * step).astype(int).ravel()
    rows = np.rint(y - top + JJ * step).astype(int).ravel()
    span = np.arange(-reach, reach + 1)
    windows = votes[(rows[:, None] + span)[:, :, None], (cols[:, None] + span)[:, None, :]]
    windows = (windows * SIGNS.ravel()[:, None, None]).clip(0).astype(np.float32)
    peaks = windows.max((1, 2))
    windows *= windows >= 0.8 * peaks[:, None, None]
    weights = windows.sum((1, 2)) + 1e-6
    mx = cols + (windows.sum(1) * span).sum(1) / weights
    my = rows + (windows.sum(2) * span).sum(1) / weights
    sharp = peaks >= 2
    good = sharp
    for limit in (reach, 3, 2, 2):
        if good.sum() < 20:
            return None
        step, ox, oy = _solve(II.ravel()[good], JJ.ravel()[good], mx[good], my[good])
        away = np.maximum(np.abs(mx - ox - II.ravel() * step), np.abs(my - oy - JJ.ravel() * step))
        good = sharp & (away <= limit)
    board = Rect(ox + left - step, oy + top - step, step * 8)
    # On a rough or hand-drawn board the corners are off, and the outer edges know better.
    if np.median(away[sharp]) > max(0.4, step * 0.0118):
        return _by_edges(gray, board)
    return board


def _by_edges(gray: np.ndarray, board: Rect) -> Optional[Rect]:
    """The board between its four outer edges, where its squares are not all the same size."""
    step = board.size / 8
    reach = max(4, round(step * 0.12))
    sides = []
    for across, start, along in ((gray, board.x, board.y), (gray.T, board.y, board.x)):
        lines = across[max(0, int(along + step / 8)):int(along + board.size - step / 8):2]
        for middle in (start, start + board.size):
            first = round(middle) - reach - 3
            span = np.arange(first, first + 2 * reach + 7).clip(0, lines.shape[1] - 1)
            strip = lines[:, span].astype(np.int16)
            # An edge is one all the way along.
            jump = np.abs(strip[:, 2:-1] + strip[:, 3:] - strip[:, :-3] - strip[:, 1:-2])
            jump = np.percentile(jump, 30, axis=0) / 2
            peak = jump.max()
            if peak < 4:
                return None
            clear = np.nonzero(jump > 0.4 * peak)[0]  # the outermost: squares may have a frame
            sides.append(float(first + 2 + (clear[0] + 1 if middle == start else clear[-1] - 1)))
    left, right, top, bottom = sides
    if abs(right - left - bottom + top) > 2.5:
        return None
    size = (right - left + bottom - top) / 2
    return Rect((left + right - size) / 2, (top + bottom - size) / 2, size)


def _solve(cols: np.ndarray, rows: np.ndarray, mx: np.ndarray, my: np.ndarray
           ) -> Tuple[float, float, float]:
    """Step and first corner of the grid nearest to the measured corners."""
    n = len(cols)
    lhs = np.zeros((2 * n, 3))
    lhs[:n, 0], lhs[:n, 1] = cols, 1
    lhs[n:, 0], lhs[n:, 2] = rows, 1
    solution, *_ = np.linalg.lstsq(lhs, np.concatenate((mx, my)).astype(float), rcond=None)
    step, ox, oy = (round(float(side), 6) for side in solution)  # 50, not 49.99999999
    return step, ox, oy


def _goes_on(gray: np.ndarray, board: Rect) -> bool:
    """True if this is not 8x8 squares but part of a bigger pattern, or too few of them."""
    step = board.size / 8
    lines = np.arange(9)  # 0 and 8 are the outer edges, where nothing may meet
    meets = _meet(gray, board.x + step * lines, board.y + step * lines)
    meets *= (-1) ** np.add.outer(lines, lines)
    usual = np.median(meets[1:8, 1:8])
    if usual <= 1:
        return True
    meets = meets > max(1, usual * 0.25)
    last = [side - 1 for side in gray.shape]
    for side, start, limit in ((meets, board.y, last[0]), (meets.T, board.x, last[1])):
        for outer, inner in ((0, 1), (8, 7)):
            seen = 0 < start + step * inner < limit
            if side[outer, 1:8].sum() >= 6 or seen and side[inner, 1:8].sum() < 2:
                return True
    # Squares three times as big also have their corners in the right places.
    thirds = np.arange(1, 8) + 1 / 3
    finer = _meet(gray, board.x + step * thirds, board.y + step * thirds) * SIGNS
    return (finer > max(1, usual * 0.25)).sum() > 30


def _meet(gray: np.ndarray, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """`_votes` at a few points only: one row for each of `ys`. 0 outside the picture."""
    step = xs[1] - xs[0]
    size = max(3, round(step * 0.1))
    gap = 1 + round(step * 0.04)
    span = np.concatenate((np.arange(-size - gap, -gap), np.arange(gap, gap + size)))
    cols, rows = (np.rint(np.add.outer(side, span)).astype(int) for side in (xs, ys))
    height, width = gray.shape
    part = gray[rows.clip(0, height - 1).ravel()][:, cols.clip(0, width - 1).ravel()]
    mean = part.reshape(len(ys), 2, size, len(xs), 2, size).mean((2, 5)).transpose(0, 2, 1, 3)
    a, b, c, d = mean[..., 0, 0], mean[..., 1, 1], mean[..., 0, 1], mean[..., 1, 0]
    return (np.maximum(np.minimum(a, b) - np.maximum(c, d), 0)
            - np.maximum(np.minimum(c, d) - np.maximum(a, b), 0))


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
