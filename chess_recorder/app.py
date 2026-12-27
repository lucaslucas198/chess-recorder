"""The window: open it and it looks for a board, then shows the move to play."""
from __future__ import annotations

import json
import sys
import time
from dataclasses import asdict, fields
from pathlib import Path
from typing import Optional, Tuple

import numpy as np
from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication, QScreen
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout,
    QLabel, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

from . import permissions
from .controller import Controller, Options
from .engine import ROOT, Engine, find_engine
from .overlay import AreaPicker, ArrowOverlay, arrow_mask
from .screen import Capture, Mouse, MouseTaken, to_logical, to_native
from .tracker import GameTracker
from .vision import Rect, find_board

SETTINGS = ROOT / "data" / "settings.json"
TEMPLATES = ROOT / "data" / "pieces.npz"
GAMES = ROOT / "games"
TICK_MS = 150
SEARCH_EVERY = 1.5
REFIND_EVERY = 3.0

STYLE = """
#window { background: #1f2226; }
QWidget { color: #e9ecef; font-size: 13px; }
#state { color: #8b939c; font-size: 12px; }
#title { font-size: 25px; font-weight: 600; }
#detail { color: #aeb6bf; }
#hint { color: #8b939c; font-size: 11px; }
#card { background: #2a2e33; border-radius: 12px; }
QPushButton { background: #363b42; border: none; border-radius: 8px; padding: 9px 12px; }
QPushButton:hover { background: #424850; }
QPushButton:pressed { background: #2f343a; }
QPushButton#main { background: #1479e6; color: white; font-weight: 600; }
QPushButton#main:hover { background: #2b8af0; }
QPushButton#more { background: transparent; color: #8b939c; padding: 4px; }
QPushButton#more:hover { color: #e9ecef; }
QPlainTextEdit, QComboBox, QDoubleSpinBox {
  background: #2a2e33; border: 1px solid #3b4148; border-radius: 6px; padding: 4px 6px; }
QComboBox QAbstractItemView { background: #2a2e33; selection-background-color: #1479e6; }
"""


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
        self.options = Options(**{f.name: saved[f.name] for f in fields(Options) if f.name in saved})
        self.options.auto_move = False  # always switched on by hand, every time
        self.engine_path = str(saved.get("engine", ""))

        self.capture = Capture()
        self.mouse: Optional[Mouse] = None
        self.overlay = ArrowOverlay()
        self.area: Optional[QRectF] = None  # the board, in native coordinates
        self.picked_by_hand = False
        self.paused = False
        self.picker: Optional[AreaPicker] = None
        self._last_search = float("-inf")
        self._settings_link = ""

        path = find_engine(self.engine_path)
        self.controller = Controller(
            self._grab_board, ArrowAdapter(self.overlay), self._play_on_screen,
            Engine(path) if path else None, GameTracker(GAMES), self.options, TEMPLATES,
        )
        self._build()
        self._look_for_board()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)

    def begin(self) -> None:
        """Show the window in a corner and start looking for a board."""
        corner = self.screen().availableGeometry()
        self.adjustSize()
        self.move(corner.right() - self.width() - 16, corner.top() + 16)
        self.show()
        permissions.can_see_screen(ask=True)
        self.timer.start(TICK_MS)

    # -------------------------------------------------------------- layout

    def _build(self) -> None:
        def button(text: str, action, name: str = "") -> QPushButton:
            widget = QPushButton(text)
            widget.setObjectName(name)
            widget.setCursor(Qt.CursorShape.PointingHandCursor)
            widget.clicked.connect(lambda _checked=False: action())
            return widget

        def label(name: str, height: int = 0) -> QLabel:
            widget = QLabel()
            widget.setObjectName(name)
            widget.setWordWrap(True)
            if height:
                widget.setFixedHeight(height)
            widget.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
            return widget

        def row(*widgets: QWidget) -> QHBoxLayout:
            box = QHBoxLayout()
            box.setSpacing(8)
            for widget in widgets:
                box.addWidget(widget)
            return box

        self.setObjectName("window")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(STYLE)

        # Always visible: the move, one switch, two buttons.
        self.state, self.title, self.detail = label("state", 16), label("title", 34), label("detail", 52)
        self.fix = button("Open Mac settings", lambda: QDesktopServices.openUrl(QUrl(self._settings_link)), "main")
        self.fix.hide()
        card = QWidget()
        card.setObjectName("card")
        inside = QVBoxLayout(card)
        inside.setContentsMargins(16, 14, 16, 12)
        inside.setSpacing(6)
        for widget in (self.state, self.title, self.detail, self.fix):
            inside.addWidget(widget)

        self.auto = QCheckBox("Play the move for me")
        self.auto.setToolTip("Move your mouse while it plays to take over.")
        self.auto.toggled.connect(self._auto_toggled)
        note = label("hint", 30)
        note.setText("Chess sites ban engine help in games against other people.")
        self.pause = button("Pause", self._toggle)
        self.select = button("Select board", self._pick)
        self.more = button("More", self._toggle_more, "more")

        # Tucked away under More.
        self.moves = QPlainTextEdit()
        self.moves.setReadOnly(True)
        self.moves.setFixedHeight(70)
        self.moves.setPlaceholderText("Recorded moves appear here.")
        self.think = self._seconds(0.1, 60, "think_time")
        self.delay = self._seconds(0, 60, "arrow_delay")
        self.sides = self._choice([("My side", False), ("Both sides", True)], "both_sides")
        self.bottom = self._choice([("Automatic", "auto"), ("White", "white"), ("Black", "black")], "bottom")
        self.style_of_move = self._choice([("Clicking", False), ("Dragging", True)], "drag")
        form = QFormLayout()
        form.addRow("Think for", self.think)
        form.addRow("Extra wait", self.delay)
        form.addRow("Show moves for", self.sides)
        form.addRow("I play", self.bottom)
        form.addRow("Moves pieces by", self.style_of_move)
        self.extras = QWidget()
        below = QVBoxLayout(self.extras)
        below.setContentsMargins(0, 0, 0, 0)
        below.setSpacing(8)
        below.addWidget(self.moves)
        below.addLayout(row(button("Copy game", self._copy), button("Saved games", self._open_games)))
        below.addLayout(form)
        below.addLayout(row(button("Wrong turn", self._switch_turn),
                            button("Stockfish…", self._choose_engine)))
        self.extras.hide()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 10)
        layout.setSpacing(10)
        layout.setSizeConstraint(QVBoxLayout.SizeConstraint.SetFixedSize)
        layout.addWidget(card)
        layout.addWidget(self.auto)
        layout.addWidget(note)
        layout.addLayout(row(self.pause, self.select))
        layout.addWidget(self.more)
        layout.addWidget(self.extras)
        card.setFixedWidth(290)

    def _seconds(self, low: float, high: float, name: str) -> QDoubleSpinBox:
        box = QDoubleSpinBox()
        box.setRange(low, high)
        box.setDecimals(1)
        box.setSingleStep(0.5)
        box.setSuffix(" s")
        box.setValue(getattr(self.options, name))
        box.valueChanged.connect(lambda v: self._set(name, v))
        return box

    def _choice(self, entries, name: str) -> QComboBox:
        box = QComboBox()
        for text, value in entries:
            box.addItem(text, value)
        box.setCurrentIndex(max(0, box.findData(getattr(self.options, name))))
        box.currentIndexChanged.connect(lambda _i: self._set(name, box.currentData()))
        return box

    def _toggle_more(self) -> None:
        opening = self.extras.isHidden()
        self.extras.setVisible(opening)
        self.more.setText("Less" if opening else "More")

    def _say(self, state: str, title: str, detail: str = "", link: str = "") -> None:
        self.state.setText(state)
        self.title.setText(title)
        # Long titles such as "Pawn takes e8, queen" get a smaller font.
        self.title.setStyleSheet("font-size: 18px;" if len(title) > 18 else "")
        self.detail.setText(detail)
        self._settings_link = link
        self.fix.setVisible(bool(link))

    # ------------------------------------------------------------ settings

    def _set(self, name: str, value) -> None:
        setattr(self.options, name, value)
        self._save_settings()
        if name == "bottom":
            self.controller.reset_view()
        elif name in ("both_sides", "think_time"):
            self.controller.position_edited(time.monotonic())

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

    def _look_for_board(self) -> None:
        self.area, self.picked_by_hand = None, False
        self.controller.reset_view()
        if permissions.can_see_screen():
            self._say("Looking", "Open a chess board", "I'll find it on your screen by myself.")
        else:
            self._say("Permission needed", "Allow Screen Recording",
                      "Turn it on for Terminal, then quit Terminal and start me again.",
                      permissions.SCREEN_SETTINGS)

    def _search(self) -> Optional[Tuple[QRectF, QScreen]]:
        """Look for a board on every screen. The area is in native coordinates."""
        self._last_search = time.monotonic()
        for screen in QGuiApplication.screens():
            area = to_native(QRectF(screen.geometry()), screen)
            found = find_board(self.capture.grab(area.x(), area.y(), area.width(), area.height()))
            if found:
                return _board_area(found, area), screen
        return None

    def _use(self, area: QRectF, screen: QScreen, by_hand: bool) -> None:
        self.area, self.picked_by_hand = area, by_hand
        place = to_logical(area, screen).toRect()
        self.overlay.place(place)
        self.controller.reset_view()
        self._say("Watching", "Reading the board…")
        self._step_aside(place, screen)

    def _step_aside(self, board: QRect, screen: QScreen) -> None:
        """Move this window off the board if it covers part of it."""
        size = self.frameGeometry().size()
        if not self.frameGeometry().intersects(board):
            return
        room = screen.availableGeometry()
        left, right = room.left() + 8, room.right() - size.width() - 8
        top, low = room.top() + 8, room.bottom() - size.height() - 8
        for x, y in ((right, top), (left, top), (right, low), (left, low)):
            if not QRect(QPoint(x, y), size).intersects(board):
                self.move(x, y)
                return

    def _pick(self) -> None:
        self._toggle(paused=True)
        screen = self.screen()
        self.hide()
        self.picker = AreaPicker(screen.geometry(), lambda rect: self._picked(rect, screen))
        self.picker.show()
        self.picker.activateWindow()

    def _picked(self, rect: Optional[QRectF], screen: QScreen) -> None:
        # Let the dimmed layer leave the screen, then snap to the exact squares.
        area = to_native(rect, screen) if rect is not None else None
        QTimer.singleShot(300, lambda: self._snap(area, screen))

    def _snap(self, area: Optional[QRectF], screen: QScreen) -> None:
        if area is None:
            self.show()
            self._toggle(paused=False)
            return
        margin = area.width() * 0.08
        whole = to_native(QRectF(screen.geometry()), screen)
        wide = area.adjusted(-margin, -margin, margin, margin).intersected(whole)
        found = find_board(self.capture.grab(wide.x(), wide.y(), wide.width(), wide.height()))
        self.show()
        self._toggle(paused=False)
        self._use(_board_area(found, wide) if found else area, screen, by_hand=True)

    def _toggle(self, paused: Optional[bool] = None) -> None:
        self.paused = not self.paused if paused is None else paused
        self.pause.setText("Resume" if self.paused else "Pause")
        self.auto.setChecked(False)
        if self.paused:
            self.controller.reset_view()
            self._say("Paused", "Paused", "Press Resume to go on.")
        elif self.picked_by_hand:
            self._say("Watching", "Reading the board…")
        else:
            self._look_for_board()
            self._last_search = float("-inf")

    # ----------------------------------------------------------- main loop

    def _grab_board(self) -> np.ndarray:
        a = self.area
        return self.capture.grab(a.x(), a.y(), a.width(), a.height())

    def _tick(self) -> None:
        if self.paused:
            return
        try:
            self._step(time.monotonic())
        except Exception as error:
            self._toggle(paused=True)
            self._say("Stopped", "Something went wrong", str(error))

    def _step(self, now: float) -> None:
        if self.area is None:
            if now - self._last_search >= SEARCH_EVERY:
                board = self._search()
                if board:
                    self._use(*board, by_hand=False)
            return

        changed = self.controller.tick(now)
        if self.controller.lost and not self.picked_by_hand and now - self._last_search > REFIND_EVERY:
            if not self._follow_board():
                return
        if changed:
            self._refresh()
        if self.auto.isChecked() and not self.options.auto_move:
            self.auto.setChecked(False)
        if self.controller.title:
            your_move = self.controller.suggestion is not None and not self.controller.lost
            self._say(self.controller.auto_problem or ("Your move" if your_move else "Watching"),
                      self.controller.title, self.controller.detail)

    def _follow_board(self) -> bool:
        """The page may have been scrolled or closed. False if the board is gone."""
        board = self._search()
        if board is None:
            self._look_for_board()
            return False
        new, old = board[0], self.area
        shift = max(abs(new.x() - old.x()), abs(new.y() - old.y()), abs(new.width() - old.width()))
        if shift > 2:
            self._use(*board, by_hand=False)
        return True

    def _play_on_screen(self, start, end, promotion, drag: bool) -> None:
        if self.mouse is None:
            self.mouse = Mouse()
        unit = self.area.width() / 8

        def point(cell):
            return (self.area.x() + (cell[0] + 0.5) * unit, self.area.y() + (cell[1] + 0.5) * unit)

        try:
            self.mouse.play(point(start), point(end), promotion and point(promotion), drag)
        except MouseTaken:
            raise RuntimeError("You moved the mouse") from None

    # ------------------------------------------------------------- buttons

    def _auto_toggled(self, on: bool) -> None:
        if on and not permissions.can_use_mouse(ask=True):
            self.auto.setChecked(False)
            self.controller.auto_problem = "Allow Accessibility for Terminal, then tick again."
            return
        self.options.auto_move = on
        if on:
            self.controller.auto_problem = ""

    def _switch_turn(self) -> None:
        if self.controller.tracker.switch_turn():
            self.controller.position_edited(time.monotonic())
            self._refresh()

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
    window.begin()
    return app.exec()
