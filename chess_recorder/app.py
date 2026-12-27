"""The control window."""
from __future__ import annotations

import json
import sys
import time
from dataclasses import asdict, fields
from pathlib import Path
from typing import Optional, Tuple

import chess
import chess.svg
import numpy as np
from PySide6.QtCore import QByteArray, QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication, QScreen
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout,
    QLabel, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

from .controller import Controller, Options
from .engine import ROOT, Engine, find_engine
from .overlay import AreaPicker, ArrowOverlay, arrow_mask
from .screen import MAC, Capture, Mouse, MouseTaken, to_logical, to_native
from .tracker import GameTracker
from .vision import Rect, find_board

SETTINGS = ROOT / "data" / "settings.json"
TEMPLATES = ROOT / "data" / "pieces.npz"
GAMES = ROOT / "games"
TICK_MS = 150
REFIND_EVERY = 3.0


class ArrowAdapter:
    def __init__(self, overlay: ArrowOverlay) -> None:
        self.overlay = overlay

    def show(self, start, end) -> np.ndarray:
        self.overlay.show_arrow(start, end)
        return arrow_mask(start, end)

    def hide(self) -> None:
        self.overlay.hide()


class Window(QWidget):
    def __init__(self) -> None:
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint)
        self.setWindowTitle("Chess Recorder")
        saved = self._load_settings()
        self.options = Options(**{
            f.name: saved[f.name] for f in fields(Options) if f.name in saved
        })
        self.options.auto_move = False  # always switched on by hand, every time
        self.engine_path = str(saved.get("engine", ""))

        self.capture = Capture()
        self.mouse: Optional[Mouse] = None
        self.overlay = ArrowOverlay()
        self.area: Optional[QRectF] = None  # the board, in native coordinates
        self.screen_of_board: Optional[QScreen] = None
        self.found_by_itself = False  # not drawn by the user
        self.picker: Optional[AreaPicker] = None
        self._last_search = 0.0

        path = find_engine(self.engine_path)
        self.controller = Controller(
            self._grab_board, ArrowAdapter(self.overlay), self._play_on_screen,
            Engine(path) if path else None, GameTracker(GAMES), self.options, TEMPLATES,
        )
        self._build()
        self._refresh()
        if not path:
            self.status.setText("Stockfish was not found. Press “Choose Stockfish…”.")
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)

    # -------------------------------------------------------------- layout

    def _build(self) -> None:
        def button(text: str, action) -> QPushButton:
            widget = QPushButton(text)
            widget.clicked.connect(lambda _checked=False: action())
            return widget

        def row(*widgets: QWidget) -> QHBoxLayout:
            box = QHBoxLayout()
            for widget in widgets:
                box.addWidget(widget)
            return box

        self.watch = button("Find board and start", self._toggle)
        self.status = QLabel("Open a chess board on your screen, then press the button.")
        self.status.setWordWrap(True)
        self.status.setFixedHeight(64)
        self.picture = QSvgWidget()
        self.picture.setFixedSize(240, 240)

        self.auto = QCheckBox("Play the move for me")
        self.auto.setToolTip("Move your mouse while it plays to take over.")
        self.auto.toggled.connect(self._auto_toggled)
        note = QLabel("For bots, analysis and your own boards. Sites ban engine help "
                      "in games against people.")
        note.setWordWrap(True)
        note.setFixedHeight(34)
        note.setStyleSheet("color: gray; font-size: 11px;")

        self.delay = self._seconds(0, 60, self.options.arrow_delay, "arrow_delay")
        self.think = self._seconds(0.1, 60, self.options.think_time, "think_time")
        self.sides = self._choice(
            [("The side at the bottom", False), ("Both sides", True)], "both_sides")
        self.bottom = self._choice(
            [("Detect", "auto"), ("White", "white"), ("Black", "black")], "bottom")
        self.style_of_move = self._choice([("Click, click", False), ("Drag", True)], "drag")
        form = QFormLayout()
        form.addRow("Show arrow after", self.delay)
        form.addRow("Engine thinks for", self.think)
        form.addRow("Suggest for", self.sides)
        form.addRow("Bottom of board", self.bottom)
        form.addRow("Move pieces by", self.style_of_move)

        self.moves = QPlainTextEdit()
        self.moves.setReadOnly(True)
        self.moves.setFixedHeight(76)
        self.moves.setPlaceholderText("Recorded moves appear here.")

        layout = QVBoxLayout(self)
        layout.addWidget(self.watch)
        layout.addLayout(row(button("Select board by hand", self._pick),
                             button("Choose Stockfish…", self._choose_engine)))
        layout.addWidget(self.status)
        layout.addWidget(self.picture, alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(self.moves)
        layout.addLayout(row(button("Copy PGN", self._copy), button("Saved games", self._open_games)))
        layout.addLayout(row(button("Switch turn", self._switch_turn)))
        layout.addWidget(self.auto)
        layout.addWidget(note)
        layout.addLayout(form)
        self.setFixedWidth(340)
        self.setFixedHeight(layout.sizeHint().height())

    def _seconds(self, low: float, high: float, value: float, name: str) -> QDoubleSpinBox:
        box = QDoubleSpinBox()
        box.setRange(low, high)
        box.setDecimals(1)
        box.setSingleStep(0.5)
        box.setSuffix(" s")
        box.setValue(value)
        box.valueChanged.connect(lambda v: self._set(name, v))
        return box

    def _choice(self, entries, name: str) -> QComboBox:
        box = QComboBox()
        for text, value in entries:
            box.addItem(text, value)
        box.setCurrentIndex(max(0, box.findData(getattr(self.options, name))))
        box.currentIndexChanged.connect(lambda _i: self._set(name, box.currentData()))
        return box

    def _set(self, name: str, value) -> None:
        setattr(self.options, name, value)
        self._save_settings()
        if name == "bottom":
            self.controller.reset_view()
        elif name in ("both_sides", "think_time"):
            self.controller.position_edited(time.monotonic())

    # ------------------------------------------------------------ settings

    @staticmethod
    def _load_settings() -> dict:
        try:
            data = json.loads(SETTINGS.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_settings(self) -> None:
        SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        data = {**asdict(self.options), "engine": self.engine_path}
        data.pop("auto_move")
        SETTINGS.write_text(json.dumps(data, indent=2), encoding="utf-8")

    # ------------------------------------------------------ finding a board

    def _toggle(self) -> None:
        if self.timer.isActive():
            self._stop("Paused.")
        elif board := self._search():
            self._use(*board, by_itself=True)
            self._start()
        else:
            hint = (" On a Mac, also check System Settings > Privacy & Security > "
                    "Screen Recording for the app you started this from.") if MAC else ""
            self.status.setText("No chess board found. Make sure the whole board is visible, "
                                "or select it by hand." + hint)

    def _search(self) -> Optional[Tuple[QRectF, QScreen]]:
        """Look for a board on every screen. The area is in native coordinates."""
        self._last_search = time.monotonic()
        for screen in QGuiApplication.screens():
            area = to_native(QRectF(screen.geometry()), screen)
            image = self.capture.grab(area.x(), area.y(), area.width(), area.height())
            # This window shows a small board too; blank it out of the search.
            own = to_native(QRectF(self.frameGeometry()), screen).translated(-area.topLeft())
            left, top = max(0, int(own.left())), max(0, int(own.top()))
            image[top:max(0, int(own.bottom()) + 1), left:max(0, int(own.right()) + 1)] = 0
            found = find_board(image)
            if found:
                return _board_area(found, area), screen
        return None

    def _use(self, area: QRectF, screen: QScreen, by_itself: bool) -> None:
        self.area = area
        self.screen_of_board, self.found_by_itself = screen, by_itself
        self.overlay.place(to_logical(self.area, screen).toRect())
        self.controller.reset_view()

    def _pick(self) -> None:
        self._stop("Drag a square around the board.")
        screen = self.screen()
        self.hide()
        self.picker = AreaPicker(screen.geometry(), lambda rect: self._picked(rect, screen))
        self.picker.show()
        self.picker.activateWindow()

    def _picked(self, rect: Optional[QRectF], screen: QScreen) -> None:
        self.show()
        if rect is None:
            self.status.setText("No area selected.")
            return
        area = to_native(rect, screen)
        # Let the dimmed layer leave the screen, then snap to the exact squares.
        QTimer.singleShot(300, lambda: self._snap(area, screen))

    def _snap(self, area: QRectF, screen: QScreen) -> None:
        margin = area.width() * 0.08
        whole = to_native(QRectF(screen.geometry()), screen)
        wide = area.adjusted(-margin, -margin, margin, margin).intersected(whole)
        found = find_board(self.capture.grab(wide.x(), wide.y(), wide.width(), wide.height()))
        self._use(_board_area(found, wide) if found else area, screen, by_itself=False)
        self._start()

    def _start(self) -> None:
        self.watch.setText("Pause")
        self.status.setText("Board found. Reading it…")
        self.timer.start(TICK_MS)

    def _stop(self, message: str) -> None:
        self.timer.stop()
        self.auto.setChecked(False)
        self.controller.reset_view()
        self.watch.setText("Find board and start")
        self.status.setText(message)

    # ----------------------------------------------------------- main loop

    def _grab_board(self) -> np.ndarray:
        a = self.area
        return self.capture.grab(a.x(), a.y(), a.width(), a.height())

    def _tick(self) -> None:
        now = time.monotonic()
        try:
            changed = self.controller.tick(now)
        except Exception as error:
            self._stop(f"Stopped: {error}")
            return
        if self.controller.lost and self.found_by_itself and now - self._last_search > REFIND_EVERY:
            self._follow_board()
        if changed:
            self._refresh()
        if self.auto.isChecked() and not self.options.auto_move:
            self.auto.setChecked(False)
        self.status.setText(" ".join(
            filter(None, (self.controller.auto_problem, self.controller.status))
        ) or "Reading the board…")

    def _follow_board(self) -> None:
        """The board may have moved or been scrolled: look for it again."""
        board = self._search()
        if board is None:
            return
        new, old = board[0], self.area
        shift = max(abs(new.x() - old.x()), abs(new.y() - old.y()), abs(new.width() - old.width()))
        if shift > 2:
            self._use(*board, by_itself=True)

    def _play_on_screen(self, start, end, promotion, drag: bool) -> None:
        if self.mouse is None:
            self.mouse = Mouse()
        unit = self.area.width() / 8

        def point(cell):
            return (self.area.x() + (cell[0] + 0.5) * unit, self.area.y() + (cell[1] + 0.5) * unit)

        try:
            self.mouse.play(point(start), point(end), promotion and point(promotion), drag)
        except MouseTaken:
            hint = " (or macOS Accessibility permission is missing)" if MAC else ""
            raise RuntimeError(f"You moved the mouse{hint}") from None

    # ------------------------------------------------------------- buttons

    def _auto_toggled(self, on: bool) -> None:
        self.options.auto_move = on
        if on:
            self.controller.auto_problem = ""

    def _switch_turn(self) -> None:
        if self.controller.tracker.switch_turn():
            self.controller.position_edited(time.monotonic())
            self._refresh()
        else:
            self.status.setText("The other side can't be to move in this position.")

    def _choose_engine(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose the Stockfish program")
        if not path:
            return
        if self.controller.engine:
            self.controller.engine.close()
        self.engine_path = path
        self.controller.engine = Engine(path)
        self.controller.position_edited(time.monotonic())
        self._save_settings()

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(self.controller.tracker.pgn())

    @staticmethod
    def _open_games() -> None:
        GAMES.mkdir(exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(GAMES)))

    def _refresh(self) -> None:
        board, tip = self.controller.tracker.board, self.controller.suggestion
        arrows = [(tip.move.from_square, tip.move.to_square)] if tip else []
        svg = chess.svg.board(
            board, orientation=self.controller.bottom, arrows=arrows,
            lastmove=board.peek() if board.move_stack else None,
        )
        self.picture.load(QByteArray(svg.encode()))
        self.moves.setPlainText(self.controller.tracker.moves_text())
        bar = self.moves.verticalScrollBar()
        bar.setValue(bar.maximum())

    def closeEvent(self, event) -> None:  # noqa: N802
        self.timer.stop()
        self.overlay.close()
        if self.controller.engine:
            self.controller.engine.close()
        event.accept()
        QApplication.quit()


def _board_area(board: Rect, searched: QRectF) -> QRectF:
    return QRectF(searched.x() + board.x, searched.y() + board.y, board.size, board.size)


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Chess Recorder")
    app.setQuitOnLastWindowClosed(False)  # the window hides while an area is picked
    window = Window()
    window.show()
    return app.exec()
