"""The window: open it and it looks for a board, then shows the move to play."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Optional, Tuple

import chess
import chess.svg
import numpy as np
from PySide6.QtCore import (
    QByteArray, QEasingCurve, QPoint, QRect, QRectF, QSize, Qt, QTimer, QUrl, QVariantAnimation,
)
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication, QPainter, QScreen
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QAbstractButton, QApplication, QFileDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton,
    QVBoxLayout, QWidget,
)

from . import permissions
from .controller import Controller, Options
from .engine import ROOT, Engine, find_engine
from .overlay import AreaPicker, ArrowOverlay, EvalBar, arrow_mask
from .screen import Capture, Mouse, MouseTaken, to_logical, to_native
from .tracker import GameTracker
from .vision import Rect, find_board

SETTINGS = ROOT / "data" / "settings.json"
TEMPLATES = ROOT / "data" / "learned.npz"
GAMES = ROOT / "games"
TICK_MS = 40
SEARCH_EVERY = 0.7
REFIND_EVERY = 2.0

STYLE = """
#window { background: #1d1f23; }
QWidget { color: #f1f3f5; font-size: 13px; }
#card { background: #282b30; border-radius: 14px; }
#icon { background: #e4dfd2; border-radius: 10px; }
#title { font-size: 20px; font-weight: 700; }
#detail { color: #a3abb4; }
QPushButton { background: transparent; color: #a3abb4; border: none; border-radius: 8px;
  padding: 7px 10px; }
QPushButton:hover { background: #2e3238; color: #f1f3f5; }
QPushButton:pressed { background: #26292e; }
QPushButton#main { background: #2578ff; color: white; font-weight: 600; }
QPushButton#main:hover { background: #3d88ff; }
QPushButton#soft { background: #2e3238; color: #f1f3f5; }
QPushButton#soft:hover { background: #393e45; }
QPlainTextEdit { background: #282b30; border: none; border-radius: 10px; padding: 6px 8px; }
QToolTip { background: #282b30; color: #f1f3f5; border: 1px solid #393e45; }
"""


class ScreenView:
    """What the controller draws on the screen."""

    def __init__(self) -> None:
        self.arrow, self.bar = ArrowOverlay(), EvalBar()

    def place(self, board: QRect, screen: QRect) -> None:
        self.arrow.setGeometry(board)
        self.bar.place(board, screen)

    def show_arrow(self, start, end) -> np.ndarray:
        self.arrow.show_arrow(start, end)
        return arrow_mask(start, end)

    def hide_arrow(self) -> None:
        self.arrow.hide()

    def show_bar(self, bottom_share: float, label: str, bottom: chess.Color) -> None:
        self.bar.show_share(bottom_share, label, bottom)

    def hide_bar(self) -> None:
        self.bar.hide()


class Switch(QAbstractButton):
    """A sliding on/off switch."""

    def __init__(self) -> None:
        super().__init__()
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._motion = QVariantAnimation(self)
        self._motion.setDuration(140)
        self._motion.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._motion.setStartValue(0.0)
        self._motion.setEndValue(0.0)
        self._motion.valueChanged.connect(lambda _value: self.update())
        self.toggled.connect(self._slide)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(42, 24)

    def _slide(self, on: bool) -> None:
        now = float(self._motion.currentValue())
        self._motion.stop()
        self._motion.setStartValue(now)
        self._motion.setEndValue(1.0 if on else 0.0)
        self._motion.start()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        at = float(self._motion.currentValue())
        off, on = QColor("#454b53"), QColor("#2578ff")
        painter.setBrush(QColor(*(round(a + (b - a) * at) for a, b in
                                  zip(off.getRgb()[:3], on.getRgb()[:3]))))
        painter.drawRoundedRect(self.rect(), 12, 12)
        painter.setBrush(QColor("white"))
        painter.drawEllipse(QRectF(3 + 18 * at, 3, 18, 18))


class Window(QWidget):
    def __init__(self) -> None:
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint)
        self.setWindowTitle("Chess Recorder")
        self.engine_path = self._load_engine_path()
        self.options = Options()  # auto-play is switched on by hand, every time

        self.capture = Capture()
        self.mouse: Optional[Mouse] = None
        self.view = ScreenView()
        self.area: Optional[QRectF] = None  # the board, in native coordinates
        self.picked_by_hand = False
        self.paused = False
        self.picker: Optional[AreaPicker] = None
        self._last_search = float("-inf")
        self._icon = ""

        path = find_engine(self.engine_path)
        self.controller = Controller(
            self._grab_board, self.view, self._play_on_screen,
            Engine(path) if path else None, GameTracker(GAMES), self.options, TEMPLATES,
        )
        self._build()
        self._look_for_board()
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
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

        def label(name: str, height: int) -> QLabel:
            widget = QLabel()
            widget.setObjectName(name)
            widget.setWordWrap(True)
            widget.setFixedHeight(height)
            widget.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
            return widget

        def row(*widgets: QWidget, spacing: int = 6) -> QHBoxLayout:
            box = QHBoxLayout()
            box.setSpacing(spacing)
            for widget in widgets:
                box.addWidget(widget)
            return box

        self.setObjectName("window")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(STYLE)

        # The move.
        self.icon = QSvgWidget()
        self.icon.setObjectName("icon")
        self.icon.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.icon.setFixedSize(52, 52)
        self.title, self.detail = label("title", 26), label("detail", 20)
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(self.title)
        words.addWidget(self.detail)
        self.fix = button("", self._fix, "main")
        self.fix.hide()
        card = QWidget()
        card.setObjectName("card")
        card.setFixedWidth(270)
        inside = QVBoxLayout(card)
        inside.setContentsMargins(14, 14, 14, 14)
        inside.setSpacing(10)
        top = QHBoxLayout()
        top.setSpacing(12)
        top.addWidget(self.icon)
        top.addLayout(words, 1)
        inside.addLayout(top)
        inside.addWidget(self.fix)

        # One switch and one quiet row of buttons.
        self.auto = Switch()
        self.auto.setToolTip("Plays the move with your mouse. Move the mouse to take over.\n"
                             "Not for games against people: chess sites ban engine help.")
        self.auto.toggled.connect(self._auto_toggled)
        auto_row = QHBoxLayout()
        auto_row.setContentsMargins(4, 0, 4, 0)
        auto_row.addWidget(QLabel("Auto-play"), 1)
        auto_row.addWidget(self.auto)
        self.pause = button("Pause", self._toggle)
        self.select = button("Select board", self._pick)
        self.more = button("More", self._toggle_more)

        # Under More: the recorded game, and two corrections.
        self.moves = QPlainTextEdit()
        self.moves.setReadOnly(True)
        self.moves.setFixedHeight(70)
        self.moves.setPlaceholderText("Your game is recorded here.")
        self.extras = QWidget()
        below = QVBoxLayout(self.extras)
        below.setContentsMargins(0, 0, 0, 0)
        below.setSpacing(6)
        below.addWidget(self.moves)
        below.addLayout(row(button("Copy game", self._copy, "soft"),
                            button("Saved games", self._open_games, "soft")))
        below.addLayout(row(button("Wrong color", self._wrong_side, "soft"),
                            button("Wrong turn", self._wrong_turn, "soft")))
        self.extras.hide()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 10)
        layout.setSpacing(10)
        layout.setSizeConstraint(QVBoxLayout.SizeConstraint.SetFixedSize)
        layout.addWidget(card)
        layout.addLayout(auto_row)
        layout.addLayout(row(self.pause, self.select, self.more, spacing=2))
        layout.addWidget(self.extras)

    def _toggle_more(self) -> None:
        opening = self.extras.isHidden()
        self.extras.setVisible(opening)
        self.more.setText("Less" if opening else "More")

    def _say(self, title: str, detail: str = "", piece: str = "", fix: str = "") -> None:
        if (title, detail, fix) != (self.title.text(), self.detail.text(), self.fix.text()):
            self.title.setText(title)
            self.title.setStyleSheet("font-size: 16px;" if len(title) > 16 else "")
            self.detail.setText(detail)
            # Instructions need more room than a verdict.
            self.detail.setFixedHeight(20 if len(detail) < 27 else 70)
            self.fix.setText(fix)
            self.fix.setVisible(bool(fix))
        if piece != self._icon or not self._icon:
            self._icon = piece
            self.icon.setVisible(bool(piece))
            if piece:
                self.icon.load(QByteArray(chess.svg.piece(chess.Piece.from_symbol(piece)).encode()))

    # ------------------------------------------------------------ settings

    @staticmethod
    def _load_engine_path() -> str:
        try:
            return str(json.loads(SETTINGS.read_text(encoding="utf-8")).get("engine", ""))
        except (OSError, ValueError, AttributeError):
            return ""

    # ------------------------------------------------------ finding a board

    def _look_for_board(self) -> None:
        self.area, self.picked_by_hand = None, False
        self.controller.reset_view()
        if permissions.can_see_screen():
            self._say("Open a chess board", "I'll find it by myself.")
        else:
            self._say("One permission", "Turn on Screen Recording for Terminal, then quit "
                      "Terminal and start me again.", fix="Open settings")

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
        self.view.place(place, screen.geometry())
        self.controller.reset_view()
        self._say("Reading the board…")
        self._step_aside(place.united(self.view.bar.geometry()), screen)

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
        QTimer.singleShot(250, lambda: self._snap(area, screen))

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
            self._say("Paused")
        elif self.picked_by_hand:
            self._say("Reading the board…")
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
            self._say("Something went wrong", str(error))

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
        self._show_state()

    def _show_state(self) -> None:
        c = self.controller
        if not c.title:
            return
        piece = ""
        if c.move is not None and not c.lost:
            man = c.tracker.board.piece_at(c.move.from_square)
            piece = man.symbol() if man else ""
        self._say(c.title, c.auto_problem or c.detail, piece,
                  "" if c.engine else "Choose Stockfish")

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
            self.controller.auto_problem = "Allow Accessibility for Terminal, then switch it on again."
            return
        self.options.auto_move = on
        if on:
            self.controller.auto_problem = ""

    def _wrong_side(self) -> None:
        self.controller.swap_side(time.monotonic())

    def _wrong_turn(self) -> None:
        self.controller.swap_turn(time.monotonic())

    def _fix(self) -> None:
        if self.controller.engine:
            QDesktopServices.openUrl(QUrl(permissions.SCREEN_SETTINGS))
        else:
            self._choose_engine()

    def _choose_engine(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose the Stockfish program")
        if not path:
            return
        self.engine_path = path
        self.controller.engine = Engine(path)
        SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS.write_text(json.dumps({"engine": path}), encoding="utf-8")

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
        self.view.arrow.close()
        self.view.bar.close()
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
