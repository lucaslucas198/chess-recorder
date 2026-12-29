"""`--self-test`: checks that a finished download has everything it needs."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import chess
import chess.svg
import numpy as np
from PySide6.QtCore import QByteArray
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer


def run() -> int:
    if sys.stdout is not None:
        return _run()
    # A Windows app has nowhere to print to, so it writes the answers down.
    from .store import HOME

    HOME.mkdir(parents=True, exist_ok=True)
    with (HOME / "self-test.txt").open("w", encoding="utf-8") as sys.stdout:
        try:
            return _run()
        except Exception as error:
            print(f"failed: {type(error).__name__}: {error}")
            return 1
        finally:
            sys.stdout.flush()


def _run() -> int:
    from . import permissions, screen
    from .ai import AiReader
    from .engine import Engine, find_engine
    from .gambits import GambitWindow
    from .history import History
    from .logo import app_icon, menu_bar_icon, move_icon
    from .openings import Plan, gambits
    from .rating import RatingReader

    board = chess.Board("r2q1rk1/ppp2ppp/2npbn2/2b1p3/2B1P3/2NPBN2/PPP2PPP/R2Q1RK1 w - - 0 9")
    image = QImage(640, 640, QImage.Format.Format_BGR888)
    painter = QPainter(image)
    drawing = chess.svg.board(board, coordinates=False)
    QSvgRenderer(QByteArray(drawing.encode())).render(painter)
    painter.end()
    pixels = np.frombuffer(image.constBits(), np.uint8).reshape(640, image.bytesPerLine())
    pixels = pixels[:, :1920].reshape(640, 640, 3).copy()
    read = "".join(AiReader().read_symbols(pixels))
    assert read == str(board).replace(" ", "").replace("\n", ""), f"misread the board: {read}"
    print("pieces: ok")

    RatingReader().read(pixels[:88], None, 80)
    print("ratings: ok")
    path = find_engine()
    assert path, "Stockfish is missing"
    engine = Engine(path)
    try:
        engine.watch(board)
        limit = time.monotonic() + 60
        while not (found := engine.look(board)) and time.monotonic() < limit:
            time.sleep(0.02)
        assert found, f"Stockfish gave no answer. {engine.error}"
    finally:
        engine.close()
    print("Stockfish: ok,", path)
    icons = app_icon(), menu_bar_icon(), move_icon(board.piece_at(chess.D3), False)
    assert not any(icon.isNull() for icon in icons)
    print("logo: ok")
    window = GambitWindow(Plan(), History(Path("nowhere")), lambda: None, lambda: None, "")
    assert len(gambits()) == len(window.rows)
    print("gambits: ok")
    screen.Mouse()
    screen.Capture()
    screen._button_probe()()
    print("mouse and screen: ok; may see the screen:", permissions.can_see_screen(),
          "may use the mouse:", permissions.can_use_mouse())
    return 0
