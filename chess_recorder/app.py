"""The window: open it and it looks for a board, then shows the move to play."""
from __future__ import annotations

import os
import sys
import time
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

import chess
import chess.svg
import numpy as np
from PySide6.QtCore import QByteArray, QPoint, QRect, QRectF, Qt, QTimer, QUrl, QVariantAnimation
from PySide6.QtGui import QCursor, QDesktopServices, QGuiApplication, QIcon, QScreen
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QHBoxLayout, QLabel, QMenu, QPlainTextEdit, QProxyStyle, QPushButton,
    QStyle, QSystemTrayIcon, QVBoxLayout, QWidget,
)

from . import __version__, focus, permissions, store
from .controller import HURRY, Controller, Options
from .effects import ResultEffect
from .engine import STRONGEST, WEAKEST, Engine, find_engine
from .gambits import THUMB, GambitWindow, thumbnail
from .glass import Pane
from .history import History
from .logo import app_icon, logo_picture, menu_bar_icon, move_icon, result_icon
from .menu import Menu
from .openings import Gambit, Plan
from .overlay import BLUE, GOLD, PURPLE, AreaPicker, Arrow, ArrowOverlay, EvalBar, arrow_mask
from .rating import RatingReader, strips
from .screen import Capture, Escape, Mouse, NoPicture, button_down, to_logical, to_native
from .store import GAMES, SETTINGS, TEMPLATES
from .tracker import GameTracker
from .updates import Updates
from .vision import Rect, find_board, same
from .welcome import Welcome
from .widgets import Dial, Fold, RangeDial, Row, Segments, Switch

TICK_MS = 40
QUICK_TICK_MS = 15  # while Auto-play is set to a quick pace
A_LITTLE = 100  # how much better than the opponent "Match them" plays
ARRIVE_MS = 220
SEARCH_EVERY = 0.7
REFIND_EVERY = 2.0
FACE_EVERY = 0.25  # the Dock icon follows at most this often
LEAVE_FOR = 1.0  # seconds to keep trying to give the front back after a click here
FOCUS_EVERY = 0.4
RATING_EVERY = 2.0
RATING_FIRST = 0.6  # until their rating has been read
MISSES = 3  # looks without a rating before asking for it
MOST_OFFERED = 6  # gambits in the menu, the best for the user first
FASTEST, SLOWEST = 0.1, 10.0  # seconds for one automatic move
FULL, MATCH, FIXED = range(3)  # how strong the engine plays

# Flat and quiet: one shade for panes, no outlines, no shading. Greys are see-through for the glass.
STYLE = """
#window { background: #1d1f23; }
#window[glass="true"] { background: transparent; }
QWidget { color: #f1f3f5; font-size: 13px; }
#card { background: rgba(255,255,255,0.055); border-radius: 14px; }
#icon { background: #e4dfd2; border-radius: 10px; }
#title { font-size: 20px; font-weight: 700; }
#detail { color: #aab2bb; }
#hint { color: #aab2bb; font-size: 12px; }
#opening { color: #f5a742; font-size: 12px; }
#name { font-weight: 600; }
#row { background: rgba(255,255,255,0.055); border-radius: 12px; border: 1px solid transparent; }
#row:hover { background: rgba(255,255,255,0.08); }
#row[selected="true"] { border: 1px solid #2578ff; }
#list { background: transparent; }
QScrollArea { background: transparent; border: none; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background: rgba(255,255,255,0.18); border-radius: 4px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }
QLineEdit { background: rgba(255,255,255,0.055); border: 1px solid rgba(255,255,255,0.13); border-radius: 10px; padding: 8px 10px;
  placeholder-text-color: #aab2bb; }
QSlider::groove:horizontal { height: 4px; background: rgba(255,255,255,0.14); border-radius: 2px; }
QSlider::sub-page:horizontal { background: #2578ff; border-radius: 2px; }
QSlider::handle:horizontal { width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; background: #ffffff; }
QDoubleSpinBox { background: rgba(255,255,255,0.055); border: 1px solid rgba(255,255,255,0.13); border-radius: 8px; padding: 4px 2px;
  selection-background-color: #2578ff; }
QDoubleSpinBox:focus { border: 1px solid #2578ff; }
QLineEdit:focus { border: 1px solid #2578ff; }
QPushButton { background: transparent; color: #aab2bb; border: none; border-radius: 8px;
  padding: 7px 10px; }
QPushButton:hover { background: rgba(255,255,255,0.08); color: #f1f3f5; }
QPushButton:pressed { background: rgba(255,255,255,0.04); }
QPushButton#main { background: #2578ff; color: white; font-weight: 600; }
QPushButton#main:hover { background: #3d88ff; }
QPushButton#main:disabled { background: transparent; color: #3fb950; }
QPushButton#offer { background: #4a3517; color: #ffc97a; font-weight: 600; }
QPushButton#offer:hover { background: #5c421d; }
QMenu { background: #282b30; border: 1px solid #393e45; border-radius: 10px; padding: 6px; }
QMenu::item { padding: 6px 14px 6px 10px; border-radius: 8px; }
QMenu::item:selected { background: #393e45; }
QPushButton#soft { background: rgba(255,255,255,0.08); color: #f1f3f5; }
QPushButton#soft:hover { background: rgba(255,255,255,0.13); }
QPlainTextEdit { background: rgba(255,255,255,0.055); border: none; border-radius: 10px; padding: 10px 12px;
  placeholder-text-color: #aab2bb; }
QToolTip { background: #282b30; color: #f1f3f5; border: 1px solid #393e45; }
"""


class ScreenView:
    """What the controller draws on the screen."""

    def __init__(self) -> None:
        self.arrow, self.bar, self.result = ArrowOverlay(), EvalBar(), ResultEffect()

    def place(self, board: QRect, screen: QRect) -> None:
        self.arrow.setGeometry(board)
        self.result.setGeometry(board)
        self.bar.place(board, screen)

    def show_arrow(self, best, gambit: bool, second=None) -> np.ndarray:
        arrows = [Arrow(best[0], best[1], GOLD if gambit else BLUE, best[2])]
        if second:
            arrows.append(Arrow(second[0], second[1], PURPLE, second[2]))
        self.arrow.show_arrows(arrows)
        return arrow_mask(arrows)

    def hide_arrow(self) -> None:
        self.arrow.show_arrows([])

    def show_bar(self, bottom_share: float, label: str, bottom: chess.Color) -> None:
        self.bar.show_share(bottom_share, label, bottom)

    def hide_bar(self) -> None:
        self.bar.clear()

    def show_result(self, won: Optional[bool], bottom: chess.Color) -> None:
        self.result.play(won, bottom)

    def close(self) -> None:
        for overlay in (self.arrow, self.bar, self.result):
            overlay.close()


class _BigIcons(QProxyStyle):
    """Menu pictures big enough to see the position."""

    def pixelMetric(self, metric, option=None, widget=None) -> int:  # noqa: N802
        if metric == QStyle.PixelMetric.PM_SmallIconSize:
            return THUMB
        return super().pixelMetric(metric, option, widget)


class Window(Pane):
    def __init__(self) -> None:
        super().__init__(Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint)
        self.setWindowTitle("Chess Recorder")
        saved = store.load(SETTINGS)
        self.engine_path = str(saved.get("engine", ""))
        keys = saved.get("gambits", [])
        self.plan = Plan([str(k) for k in keys] if isinstance(keys, list) else [])
        self.options = Options()  # auto-play is switched on by hand, every time
        for name in ("pace", "pace_max"):  # the range a move's time is picked from
            seconds = saved.get(name)
            if isinstance(seconds, (int, float)):
                setattr(self.options, name, max(FASTEST, min(SLOWEST, seconds)))
        self.options.pace_max = max(self.options.pace, self.options.pace_max)
        self.options.second = saved.get("second") is True

        self.capture = Capture()
        self.mouse: Optional[Mouse] = None
        self._hands = ThreadPoolExecutor(max_workers=1)  # the mouse, so the window stays smooth
        self.gambit_window: Optional[GambitWindow] = None
        self._last_focus = self._leave_until = 0.0
        self.strength = saved.get("strength") if saved.get("strength") in (MATCH, FIXED) else FULL
        elo = saved.get("elo")
        self.elo = max(WEAKEST, min(STRONGEST, elo)) if isinstance(elo, int) else 1600
        self.opponent: Optional[int] = None  # their rating, once it was read twice
        self._reader: Optional[RatingReader] = None
        self._reading_rating: Optional["Future[Optional[int]]"] = None
        self._seen_rating: Optional[int] = None
        self._last_rating = float("-inf")
        self._misses = 0  # looks in a row in which no rating was found
        self._eyes = ThreadPoolExecutor(max_workers=1)
        self.history = History(GAMES)
        self._learning: Optional["Future[None]"] = None
        self.view = ScreenView()
        self.area: Optional[QRectF] = None  # the board, in native coordinates
        self.picked_by_hand = False
        self.paused = False
        self.picker: Optional[AreaPicker] = None
        self._last_search = float("-inf")
        self._searched: Dict[str, Tuple[np.ndarray, Optional[Rect]]] = {}  # by screen
        self._icon = ""
        self._face: tuple = ()  # what the icon in the Dock or taskbar shows
        self._last_face = float("-inf")
        self.tray: Optional[QSystemTrayIcon] = None
        self.updates = Updates()
        self._escape = Escape(lambda: setattr(self.options, "auto_move", False))

        path = find_engine(self.engine_path)
        self.controller = Controller(
            self._grab_board, self.view, self._play_on_screen,
            Engine(path) if path else None, GameTracker(GAMES), self.options, TEMPLATES,
            self.plan, button_down, self.history,
        )
        self._build()
        self._apply_strength()
        self._look_for_board()
        self._learn()
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self._tick)

    def place(self) -> QRect:
        """Go to a corner, or to where the window was last time."""
        corner = self.screen().availableGeometry()
        self.adjustSize()
        self.move(corner.right() - self.width() - 16, corner.top() + 16)
        place = store.load(SETTINGS).get("place")
        if isinstance(place, list) and len(place) == 2 and all(type(n) is int for n in place):
            spot = QRect(QPoint(*place), self.size())  # where it was, if that is still on a screen
            if any(s.availableGeometry().contains(spot) for s in QGuiApplication.screens()):
                self.move(spot.topLeft())
        return QRect(self.pos(), self.size())

    def begin(self) -> None:
        """Fade in and then start looking for a board."""
        self.place()
        self._arrival = QVariantAnimation(self)
        self._arrival.setDuration(ARRIVE_MS)
        self._arrival.setStartValue(0.0)
        self._arrival.setEndValue(1.0)
        self._arrival.valueChanged.connect(lambda seen: self.setWindowOpacity(float(seen)))
        self._arrival.finished.connect(lambda: self.timer.start(TICK_MS))
        self.setWindowOpacity(0.0)
        self.show()
        self._arrival.start()
        if QSystemTrayIcon.isSystemTrayAvailable():
            self._add_tray()

    # -------------------------------------------------------------- layout

    def _build(self) -> None:
        def button(text: str, action, name: str = "", opens: bool = False) -> QPushButton:
            widget = QPushButton(text)
            widget.setObjectName(name)
            widget.setCursor(Qt.CursorShape.PointingHandCursor)
            widget.clicked.connect(lambda _checked=False: action())
            if not opens:  # after a click here, the browser should stay in front
                widget.clicked.connect(lambda _checked=False: self._step_back())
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

        self.setStyleSheet(STYLE)

        # The move.
        self.logo = QLabel()  # until there is a piece to show
        self.logo.setPixmap(logo_picture())
        self.logo.setScaledContents(True)
        self.logo.setFixedSize(52, 52)
        self.logo.hide()
        self.icon = QSvgWidget()
        self.icon.setObjectName("icon")
        self.icon.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.icon.setFixedSize(52, 52)
        self.title, self.detail = label("title", 26), label("detail", 20)
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(self.title)
        words.addWidget(self.detail)
        self.opening = label("opening", 18)
        self.opening.setWordWrap(False)
        self.opening.hide()
        self.offered: List[Gambit] = []
        self.offer = button("", self._take_offer, "offer")
        self.offer.setFixedHeight(28)
        self.offer.hide()
        self.fix = button("", self._fix, "main", opens=True)
        self.fix.hide()
        card = QWidget()
        card.setObjectName("card")
        card.setFixedWidth(270)
        # Room for one line below the move, or the switch would jump away from under the pointer.
        card.setMinimumHeight(14 + 52 + 10 + 28 + 14)
        inside = QVBoxLayout(card)
        inside.setContentsMargins(14, 14, 14, 14)
        inside.setSpacing(10)
        top = QHBoxLayout()
        top.setSpacing(12)
        top.addWidget(self.logo, 0, Qt.AlignmentFlag.AlignTop)  # stays put when the words need two lines
        top.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignTop)
        top.addLayout(words, 1)
        inside.addLayout(top)
        inside.addWidget(self.opening)
        inside.addWidget(self.offer)
        inside.addWidget(self.fix)

        # One switch and one quiet row of buttons.
        self.auto = Switch()
        self.auto.setToolTip("Plays the move with a quick click. You can go on using your mouse.\n"
                             "Press Esc to switch it off.\n"
                             "Not for games against people: chess sites ban engine help.")
        self.auto.toggled.connect(self._auto_toggled)
        auto_row = Row(self.auto.click)  # a click anywhere in the row will do
        auto_row.setToolTip(self.auto.toolTip())
        auto_line = QHBoxLayout(auto_row)
        auto_line.setContentsMargins(4, 0, 4, 0)
        auto_line.addWidget(QLabel("Auto-play"), 1)
        self.auto_text = QLabel("Esc stops it")
        self.auto_text.setObjectName("detail")
        self.auto_text.hide()
        auto_line.addWidget(self.auto_text)
        auto_line.addWidget(self.auto)
        self.level = Segments(("Full", "Match them", "Set Elo"))
        self.level.setToolTip("Full: the best Stockfish can do.\n"
                              "Match them: a little better than your opponent. It reads their rating next to the board.")
        self.level.set_now(self.strength)
        self.level.chosen.connect(self._strength_chosen)
        self.level_text = QLabel()
        self.level_text.setObjectName("detail")
        level_row = QHBoxLayout()
        level_row.setContentsMargins(4, 0, 4, 0)
        level_row.addWidget(QLabel("Strength"), 1)
        level_row.addWidget(self.level_text)
        self.level_dial = Dial(WEAKEST, STRONGEST, 10, self.elo)
        self.level_dial.setToolTip("Drag it, or type a number and press Return.")
        self.level_dial.moved.connect(self._elo_moved)
        self.level_dial.settled.connect(lambda _value: self._strength_changed())
        self.pace_dial = RangeDial("Move time", FASTEST, SLOWEST, 0.1, self.options.pace,
                                   self.options.pace_max, " s")
        self.pace_dial.setToolTip("Each move takes a random time between these two, from their move to yours.\n"
                                  "Drag the knobs, or type a number and press Return.")
        self.pace_dial.moved.connect(self._pace_moved)
        self.pace_dial.settled.connect(self._save_settings)
        self.pace_row, self.elo_row = Fold(self.pace_dial), Fold(self.level_dial)
        for number in (self.level_dial.number, *self.pace_dial.numbers):
            number.editingFinished.connect(self._step_back)  # typing needs the front; then give it back
        self.gambits = button("Gambits", self._open_gambits, opens=True)
        self.pause = button("Pause", self._toggle)
        self.select = button("Select the board by hand", self._pick, "soft", opens=True)
        self.more = button("More", self._toggle_more)

        # Under More: the recorded game, and two corrections.
        self.moves = QPlainTextEdit()
        self.moves.setReadOnly(True)
        self.moves.document().setDocumentMargin(0)
        self.moves.setFixedHeight(70)  # three whole lines
        self.moves.setPlaceholderText("Your game is recorded here.")
        extras = QWidget()
        below = QVBoxLayout(extras)
        below.setContentsMargins(0, 0, 0, 0)
        below.setSpacing(6)
        self.second = Switch()
        self.second.setToolTip("Shows a purple arrow for the next best move as well.\n"
                               "Below full strength it can be the stronger one.")
        self.second.set_now(self.options.second)
        self.second.toggled.connect(self._second_toggled)
        second_row = Row(self.second.click)
        second_row.setToolTip(self.second.toolTip())
        second_line = QHBoxLayout(second_row)
        second_line.setContentsMargins(4, 0, 4, 4)
        second_line.addWidget(QLabel("Second-best move"), 1)
        second_line.addWidget(self.second)
        below.addWidget(second_row)
        below.addWidget(self.moves)
        self.score = QLabel()
        self.score.setObjectName("hint")
        self.score.setContentsMargins(4, 0, 4, 0)
        self.score.setToolTip("A game that stops before the end counts as won or lost\n"
                              "when one side was clearly winning.")
        below.addWidget(self.score)
        self.copy = button("Copy game", self._copy, "soft")
        below.addLayout(row(self.copy, button("Saved games", self._open_games, "soft", opens=True)))
        wrong = QLabel("Did I get something wrong?")
        wrong.setObjectName("hint")
        wrong.setContentsMargins(4, 6, 4, 0)
        below.addWidget(wrong)
        self.side = button("", self._wrong_side, "soft")  # they say what is right instead
        self.turn = button("", self._wrong_turn, "soft")
        below.addLayout(row(self.side, self.turn))
        below.addWidget(self.select)
        self.update_button = button("", self._update_now, "soft")
        self.update_button.setToolTip("Or just close the app: the new version is there next time.")
        self.update_button.hide()
        below.addWidget(self.update_button)
        self.extras = Fold(extras)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 10)
        layout.setSpacing(10)
        layout.setSizeConstraint(QVBoxLayout.SizeConstraint.SetFixedSize)
        layout.addWidget(card)
        layout.addWidget(auto_row)
        layout.addWidget(self.pace_row)
        layout.addLayout(level_row)
        layout.addWidget(self.level)
        layout.addWidget(self.elo_row)
        layout.addLayout(row(self.gambits, self.pause, self.more))
        layout.addWidget(self.extras)

    def _toggle_more(self) -> None:
        opening = not self.extras.is_open
        total = self.history.total()
        self.score.setText(f"Your games: {total}" if total.games
                           else "I learn from your games as you play them.")
        self._name_corrections()
        self.extras.open(opening)
        self.more.setText("Less" if opening else "More")

    def _offer_update(self) -> None:
        text = f"Restart to update to {self.updates.ready}" if self.updates.ready else ""
        if text != self.update_button.text():
            self.update_button.setText(text)
            self.update_button.setVisible(bool(text))
            self.extras.fit()

    def _update_now(self) -> None:
        self.updates.open_again()
        self.close()

    def _name_corrections(self) -> None:
        c = self.controller
        self.side.setText(f"I play {'Black' if c.bottom else 'White'}")
        self.turn.setText("It's their turn" if c.tracker.board.turn == c.bottom else "It's my turn")

    def _say(self, title: str, detail: str = "", piece: str = "", fix: str = "") -> None:
        pictured = bool(piece) or not fix and len(detail) < 26  # longer words need the room
        if (title, detail, fix) != (self.title.text(), self.detail.text(), self.fix.text()):
            self.title.setText(title)
            self.title.setStyleSheet("font-size: 15px;" if piece and len(title) > 17 else
                                     "font-size: 17px;" if len(title) > 16 else "")
            self.detail.setText(detail)
            self.detail.setVisible(bool(detail))  # a title alone stands in the middle
            for words, least in ((self.title, 26), (self.detail, 20)):  # as high as they need
                words.ensurePolished()
                words.setFixedHeight(min(96, max(least, words.heightForWidth(178 if pictured else 242))))
        if not fix:
            self.fix.hide()
        self.logo.setVisible(pictured and not piece)
        if piece != self._icon or not self._icon:
            self._icon = piece
            self.icon.setVisible(bool(piece))
            if piece:
                self.icon.load(QByteArray(chess.svg.piece(chess.Piece.from_symbol(piece)).encode()))
        self.fix.setText(fix)
        self.fix.setVisible(bool(fix))  # what goes, goes first, or the window jumps

    # ------------------------------------------------------------ settings

    def _save_settings(self) -> None:
        store.update(SETTINGS, engine=self.engine_path, gambits=self.plan.keys,
                     strength=self.strength, elo=self.elo, pace=self.options.pace,
                     pace_max=self.options.pace_max, second=self.options.second)

    # ------------------------------------------------------------ strength

    def _strength_chosen(self, choice: int) -> None:
        self.strength = choice
        self._last_rating, self._misses = float("-inf"), 0
        self._strength_changed()
        self._step_back()

    def _elo_moved(self, elo: float) -> None:
        self.elo = round(elo)

    def _pace_moved(self, shortest: float, longest: float) -> None:
        self.options.pace, self.options.pace_max = round(shortest, 1), round(longest, 1)
        self._set_tick()

    def _strength_changed(self) -> None:
        self._save_settings()
        self._apply_strength()

    def _apply_strength(self) -> None:
        elo, text = None, ""
        if self.strength == FIXED:
            elo, text = self.elo, ""
        elif self.strength == MATCH and self.opponent is None:
            elo = self.elo  # never full power by surprise
            text = "Can't see their rating, set it here" if self._unseen else "Looking for their rating…"
        elif self.strength == MATCH:
            elo = max(WEAKEST, self.opponent + A_LITTLE)
            text = f"They are {self.opponent}, I play {elo}"
            if elo > STRONGEST:  # beyond the levels there is only all it has
                elo, text = None, f"They are {self.opponent}, I play my best"
        self.level_text.setText(text)
        self.elo_row.open(self.strength == FIXED or self.strength == MATCH and self._unseen)
        self.controller.set_elo(elo, time.monotonic())

    @property
    def _unseen(self) -> bool:
        return self.opponent is None and self._misses >= MISSES

    def _look_for_rating(self, now: float) -> None:
        """Reads the opponent's rating every now and then, off to the side."""
        if self._reading_rating is not None:
            if not self._reading_rating.done():
                return
            job, self._reading_rating = self._reading_rating, None
            found = None if job.exception() else job.result()
            if found is not None and found == self._seen_rating and found != self.opponent:
                self.opponent = found  # read twice in a row, so it isn't a passing glitch
                self._apply_strength()
            self._seen_rating = found
            self._misses = 0 if found is not None else self._misses + 1
            if self._misses == MISSES:  # another opponent, or a page without ratings
                self.opponent = None
                self._apply_strength()
        if self.strength != MATCH or now - self._last_rating < (
                RATING_FIRST if self.opponent is None and self._misses < MISSES else RATING_EVERY):
            return
        self._last_rating = now
        screen = to_native(QRectF(self.board_screen.geometry()), self.board_screen)
        a = self.area
        places = strips(a.x(), a.y(), a.width(),
                        (screen.x(), screen.y(), screen.width(), screen.height()))
        ours = to_native(QRectF(self.frameGeometry()), self.screen())

        def without_us(shot: np.ndarray, place) -> np.ndarray:
            """Our own window beside the board shows ratings too."""
            k = shot.shape[1] / place[2]
            left, top, right, bottom = (max(0, round(n * k)) for n in (
                ours.left() - place[0], ours.top() - place[1],
                ours.right() - place[0], ours.bottom() - place[1]))
            shot[top:bottom, left:right] = 0
            return shot

        shots = [place and without_us(self.capture.grab(*place), place) for place in places]

        def work() -> Optional[int]:
            if self._reader is None:
                self._reader = RatingReader()
            if permissions.MAC:
                try:
                    shots[:] = [place and without_us(self.capture.grab_sharp(*place), place)
                                for place in places]
                except Exception:
                    pass  # the ordinary pictures will do
            picture = next((i, p) for i, p in enumerate(shots) if p is not None)
            scale = picture[1].shape[1] / places[picture[0]][2]
            return self._reader.read(*shots, a.width() / 8 * scale)

        self._reading_rating = self._eyes.submit(work)

    # ------------------------------------------------------ finding a board

    def _look_for_board(self) -> None:
        self.area, self.picked_by_hand = None, False
        self.controller.reset_view()
        self._offer([])
        self.opening.setToolTip("")
        self.opening.hide()
        if permissions.can_see_screen():
            self._say("Open a chess board", "I'll find it by myself.", fix="Select it by hand")
        else:
            self._say("One permission", f"Turn on Screen Recording for {permissions.WHO}, then "
                      f"quit {permissions.WHO} and start it again.", fix="Open settings")

    def _search(self) -> Optional[Tuple[QRectF, QScreen]]:
        """Look for a board on every screen. The area is in native coordinates."""
        self._last_search = time.monotonic()
        for screen in QGuiApplication.screens():
            area = to_native(QRectF(screen.geometry()), screen)
            shot = self.capture.grab(area.x(), area.y(), area.width(), area.height())
            seen = self._searched.get(screen.name())
            if seen is None or not same(shot, seen[0]):  # an unchanged screen gives the same answer
                seen = self._searched[screen.name()] = (shot, find_board(shot))
            if seen[1]:
                return _board_area(seen[1], area), screen
        return None

    def _use(self, area: QRectF, screen: QScreen, by_hand: bool) -> None:
        self._searched.clear()
        self.area, self.picked_by_hand, self.board_screen = area, by_hand, screen
        place = to_logical(area, screen).toRect()
        self.view.place(place, screen.geometry())
        self.controller.reset_view()
        self._say("Reading the board…")
        self._step_aside(place.united(self.view.bar.geometry()), screen)
        # After the start this window is in front. Not while a menu, a question or
        # a number is being used.
        typing = any(n.hasFocus() for n in (self.level_dial.number, *self.pace_dial.numbers))
        if not (typing or QApplication.activePopupWidget() or QApplication.activeModalWidget()):
            self._step_back()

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
        try:
            found = find_board(self.capture.grab(wide.x(), wide.y(), wide.width(), wide.height()))
        except Exception:  # no picture: what the user drew will do
            found = None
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

    # ------------------------------------------------- icons outside the window

    def _add_tray(self) -> None:
        """The knight in the menu bar, with the few things one needs in a hurry."""
        self.tray = QSystemTrayIcon(menu_bar_icon(), self)
        menu = QMenu()
        self._tray_menu = menu  # the icon doesn't keep it alive
        now = menu.addAction("")
        now.setEnabled(False)
        menu.addSeparator()
        auto = menu.addAction("Auto-play")
        auto.setCheckable(True)
        auto.triggered.connect(lambda on: self.auto.setChecked(on))
        pause = menu.addAction("Pause")
        pause.triggered.connect(lambda _on=False: self._toggle())
        menu.addAction("Show window").triggered.connect(lambda _on=False: self._come_forward())
        menu.addSeparator()
        menu.addAction("Quit Chess Recorder").triggered.connect(lambda _on=False: self.close())

        def refresh() -> None:
            now.setText(self.title.text() or "Chess Recorder")
            auto.setChecked(self.auto.isChecked())
            pause.setText("Resume" if self.paused else "Pause")

        menu.aboutToShow.connect(refresh)
        refresh()
        self.tray.setContextMenu(menu)
        self.tray.setToolTip("Chess Recorder")
        if not permissions.MAC:  # there, any click opens the menu
            self.tray.activated.connect(
                lambda why: why == QSystemTrayIcon.ActivationReason.Trigger and self._come_forward())
        self.tray.show()

    def _come_forward(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _show_face(self, now: float) -> None:
        """The icon in the Dock or taskbar shows the piece to move, and how the game ended."""
        c, arrow = self.controller, self.view.arrow.current
        board, face = c.tracker.board, ()
        if self.paused or self.area is None and not c.result:
            pass
        elif c.result:
            face = "result", board.outcome().winner if board.outcome() else None, c.bottom
        elif arrow and c.move and board.piece_at(c.move.from_square):
            face = "move", board.piece_at(c.move.from_square), arrow.colour == GOLD
        elif board.turn == c.bottom and self._face[:1] == ("move",):
            return  # the next arrow is on its way
        if face == self._face or now - self._last_face < FACE_EVERY:
            return
        self._face, self._last_face = face, now
        if not face:
            icon = app_icon()
        elif face[0] == "move":
            icon = move_icon(*face[1:])
        else:
            winner, side = face[1:]
            icon = result_icon(None if winner is None else winner == side, side)
        QApplication.setWindowIcon(icon)

    # ----------------------------------------------------------- main loop

    def _grab_board(self) -> np.ndarray:
        a = self.area
        return self.capture.grab(a.x(), a.y(), a.width(), a.height())

    def _tick(self) -> None:
        now = time.monotonic()
        if now - self._last_focus > FOCUS_EVERY:
            self._last_focus = now
            focus.remember()
            self._offer_update()
        picking = self.gambit_window is not None and self.gambit_window.isVisible()
        if now < self._leave_until and not (picking or QApplication.activePopupWidget()
                                            or QApplication.activeModalWidget()):
            if self._give_front():
                self._leave_until = 0.0
        self._show_face(now)
        if self.auto.isChecked() and not self.options.auto_move:
            self.auto.setChecked(False)
        if self.paused or picking:
            return
        try:
            self._step(now)
        except NoPicture:  # it comes back by itself
            pass
        except Exception as error:
            self._toggle(paused=True)
            self._say("Something went wrong", f"Press Resume to try again. Reason: {error}")

    def _step(self, now: float) -> None:
        if self.area is None:
            if now - self._last_search >= SEARCH_EVERY:
                board = self._search()
                if board:
                    self._use(*board, by_hand=False)
            return

        changed = self.controller.tick(now)
        if self.controller.lost and now - self._last_search > REFIND_EVERY:
            if not self._follow_board():
                return
        if changed:
            self._refresh()
            if self.controller.tracker.board.is_game_over():
                self._learn()
            if self.controller.event == "new game":
                self._learn()
                self._seen_rating, self._misses = None, 0  # the old rating holds until then
                self._last_rating = float("-inf")
        c = self.controller
        if not (self.options.quick and self.opponent and c.tracker.board.turn == c.bottom):
            self._look_for_rating(now)  # not while a quick move is due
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
                  "" if c.engine and not c.engine.error else "Choose Stockfish")
        board = c.tracker.board
        step = self.plan.next(board)
        self._offer([] if c.lost or not c.engine or board.turn != c.bottom
                    or step and step.total
                    else self.history.best_first(self.plan.offers(board)))
        name = "" if c.lost else c.opening
        if name != self.opening.toolTip():
            self.opening.setToolTip(name)
            self.opening.ensurePolished()  # or the first name is measured in another font
            self.opening.setText(self.opening.fontMetrics().elidedText(
                name, Qt.TextElideMode.ElideRight, 240))
        self.opening.setVisible(bool(name) and not self.offered)  # one line at a time

    def _follow_board(self) -> bool:
        """The page may have been scrolled or closed. False if the board is gone."""
        board = self._search()
        if board is None:
            if self.picked_by_hand:
                return True  # what the user chose stays until a board shows up
            over = self.controller.tracker.board.is_game_over() and self.controller.result
            self._look_for_board()
            if over:  # sites cover the board at the end; keep the good or bad news
                self._say(over, "Open a new game when you're ready.")
            return False
        new, old = board[0], self.area
        shift = max(abs(new.x() - old.x()), abs(new.y() - old.y()), abs(new.width() - old.width()))
        if shift > 2:
            self._use(*board, by_hand=False)
        return True

    def _step_back(self) -> None:
        """Leave the front to the browser, or its first click would be lost."""
        # Right after a click the Mac doesn't say yet that we are in front, so
        # `_tick` keeps trying for a moment.
        self._leave_until = 0.0 if self._give_front() else time.monotonic() + LEAVE_FOR

    def _give_front(self, from_anyone: bool = False) -> bool:
        middle = self.area and (self.area.x() + self.area.width() / 2,
                                self.area.y() + self.area.height() / 2)
        return focus.give_back(middle, from_anyone)

    def _play_on_screen(self, start, end, promotion, drag: bool) -> "Future[Union[float, bool, None]]":
        if self.mouse is None:
            self.mouse = Mouse()
        area = self.area
        unit = area.width() / 8

        def point(cell):
            return (area.x() + (cell[0] + 0.5) * unit, area.y() + (cell[1] + 0.5) * unit)

        was_in_front = self._give_front(from_anyone=True)
        hurry = self.controller.pace < HURRY

        def work() -> Union[float, bool, None]:
            """When it was done, or False if it didn't begin."""
            if was_in_front:
                time.sleep(0.25)  # until the browser is really in front
            if self.paused or self.area is not area or not self.options.auto_move or button_down():
                return False
            self.mouse.hurry = hurry
            self.mouse.play(point(start), point(end), promotion and point(promotion), drag)
            return None if was_in_front else time.monotonic()

        return self._hands.submit(work)

    # ------------------------------------------------------------- buttons

    def _set_tick(self) -> None:
        self.timer.setInterval(QUICK_TICK_MS if self.options.quick else TICK_MS)

    def _auto_toggled(self, on: bool) -> None:
        if on and not permissions.can_use_mouse(ask=True):
            self.auto.setChecked(False)
            self.controller.auto_problem = (f"Allow Accessibility for {permissions.WHO}, "
                                            "then switch it on again.")
            if self.area is None and not self.paused:  # no board yet that could show it
                self._say(self.title.text(), self.controller.auto_problem, fix=self.fix.text())
            return
        if on and self.paused:  # whoever switches it on wants to go on
            self._toggle(paused=False)
            self.auto.setChecked(True)
            return
        self.options.auto_move = on
        self.pace_row.open(on)
        self.auto_text.setVisible(on)
        self._escape.watch(on)
        self._set_tick()
        focus.stay_awake(on)
        if on:
            self.controller.auto_problem = ""
            self._step_back()

    def _second_toggled(self, on: bool) -> None:
        self.options.second = on
        self._save_settings()
        self.controller.think_again(time.monotonic())
        self._step_back()

    def _open_gambits(self) -> None:
        if self.gambit_window is None:
            self.gambit_window = GambitWindow(self.plan, self.history, self._gambits_changed,
                                              self._gambits_closed, STYLE)
        # Its little board must not be taken for the real one.
        self.controller.reset_view()
        self._say("Pick your gambits", "Close that window to go on.")
        self._offer([])
        window = self.gambit_window
        room = self.screen().availableGeometry()
        window.move(room.center() - window.rect().center())
        window.show()
        window.activateWindow()

    def _gambits_closed(self) -> None:
        if self.area is None and not self.paused:
            self._look_for_board()
        else:
            self._say("Paused" if self.paused else "Reading the board…")
        self._step_back()

    def _offer(self, found: List[Gambit]) -> None:
        """One button for the gambits that fit the position."""
        if found == self.offered:
            return
        self.offered = found
        self.offer.ensurePolished()
        self.offer.setText(self.offer.fontMetrics().elidedText(
            f"Play {found[0].name}", Qt.TextElideMode.ElideRight, 222) if len(found) == 1
            else f"{len(found)} gambits fit here")
        self.offer.setVisible(bool(found))

    def _take_offer(self) -> None:
        found = self.offered
        if len(found) == 1:
            self._start_gambit(found[0])
        elif found:
            menu, see_all = QMenu(self), []
            menu.setStyle(_BigIcons())
            menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)  # or the round corners sit in a box
            for gambit in found[:MOST_OFFERED]:
                record = self.history.record(gambit)
                action = menu.addAction(QIcon(thumbnail(gambit)),
                                        f"{gambit.name}  ·  {gambit.rating}" + (
                                            f"  ·  you: {record}" if record.games else ""))
                action.triggered.connect(lambda _on=False, g=gambit: self._start_gambit(g))
            if len(found) > MOST_OFFERED:
                menu.addSeparator()
                menu.addAction("See all gambits…").triggered.connect(lambda _on=False: see_all.append(1))
            menu.exec(QCursor.pos())
            if see_all:
                self._open_gambits()
                return  # and leave that window in front
        self._step_back()

    def _learn(self) -> None:
        """Go through the recorded games, off to the side."""
        if self._learning is None or self._learning.done():
            self._learning = self._eyes.submit(self.history.refresh)

    def _start_gambit(self, gambit: Gambit) -> None:
        self.plan.set(gambit.key, True)
        self._offer([])
        self._gambits_changed()

    def _gambits_changed(self) -> None:
        self._save_settings()
        self.controller.think_again(time.monotonic())

    def _wrong_side(self) -> None:
        self.controller.swap_side(time.monotonic())
        self._name_corrections()

    def _wrong_turn(self) -> None:
        self.controller.swap_turn(time.monotonic())
        self._name_corrections()

    def _fix(self) -> None:
        if not permissions.can_see_screen():
            QDesktopServices.openUrl(QUrl(permissions.SCREEN_SETTINGS))
        elif self.area is None:
            self._pick()
        else:
            self._choose_engine()

    def _choose_engine(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose the Stockfish program")
        if not path:
            return
        self.engine_path = path
        if self.controller.engine:  # perhaps the wrong file
            self.controller.engine.close()
        self.controller.engine = Engine(path)
        self._apply_strength()
        self._save_settings()

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(self.controller.tracker.pgn())
        self.copy.setText("Copied")
        QTimer.singleShot(1500, lambda: self.copy.setText("Copy game"))

    @staticmethod
    def _open_games() -> None:
        GAMES.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(GAMES)))

    def _refresh(self) -> None:
        self._name_corrections()
        self.moves.setPlainText(self.controller.tracker.moves_text())
        bar = self.moves.verticalScrollBar()
        bar.setValue(bar.maximum())

    def closeEvent(self, event) -> None:  # noqa: N802
        self.timer.stop()
        self.options.auto_move = False  # lets go of the mouse
        self._escape.watch(False)
        store.update(SETTINGS, place=[self.x(), self.y()])
        self.view.close()
        if self.tray:
            self.tray.hide()
        if self.gambit_window:
            self.gambit_window.close()
        if self.controller.engine:
            self.controller.engine.close()
        event.accept()
        QApplication.exit()  # quit() would ask the Mac to close the app, which it may be doing already


def _board_area(board: Rect, searched: QRectF) -> QRectF:
    return QRectF(searched.x() + board.x, searched.y() + board.y, board.size, board.size)


def dress(app: QApplication) -> None:
    app.setApplicationName("Chess Recorder")
    app.setWindowIcon(app_icon())
    if permissions.WINDOWS and hasattr(app.styleHints(), "setColorScheme"):
        app.styleHints().setColorScheme(Qt.ColorScheme.Dark)  # or the title bars are white


def main() -> int:
    if permissions.WINDOWS:  # or the taskbar shows Python's icon
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(permissions.APP_ID)
    # Qt would otherwise pull this app in front of the browser on a Mac.
    os.environ.setdefault("QT_MAC_SET_RAISE_PROCESS", "0")
    app = QApplication(sys.argv)
    dress(app)
    app.setQuitOnLastWindowClosed(False)  # the window hides while an area is picked
    if "--self-test" in sys.argv:
        from .selftest import run

        return run()
    saved, windows = store.load(SETTINGS), []
    updates = Updates()  # from the very start, so that a fix gets through whatever happens next
    updates.start()
    app.aboutToQuit.connect(updates.stop)

    def start() -> None:
        store.update(SETTINGS, welcomed=True)
        window = Window()  # loaded first, so that the menu never stutters
        if window.controller.engine:  # also when only the menu was open
            app.aboutToQuit.connect(window.controller.engine.close)
        window.updates = updates
        windows.extend((window, Menu(window.place, window.begin)))
        windows[-1].begin()

    if saved.get("version") != __version__:
        permissions.forget_old_version()
        store.update(SETTINGS, version=__version__)
    if permissions.MAC and not (saved.get("welcomed") and permissions.can_see_screen()):
        windows.append(Welcome(start, STYLE))
        windows[-1].begin()
    else:
        start()
    return app.exec()
