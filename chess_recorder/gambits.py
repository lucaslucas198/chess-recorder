"""The window for picking gambits: a list, and a board that plays them through."""
from __future__ import annotations

from typing import Callable, Dict, List, Optional, Tuple

import chess
import chess.svg
from PySide6.QtCore import QByteArray, QRect, Qt, QTimer
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from .glass import Pane
from .history import History
from .openings import Gambit, Plan, Reply, replies, search
from .overlay import GOLD, Arrow, Cell, paint_arrow
from .vision import cell_of
from .widgets import Segments, Switch

THUMB = 58
USUAL = 4  # of their replies, the most common ones
STEP_MS = 900  # the board plays the line at this pace
BOARD_COLOURS = {
    "square light": "#ebecd0", "square dark": "#739552",
    "square light lastmove": "#f5f682", "square dark lastmove": "#b9ca43",
}
RATING_COLOURS = {"Sound": "#3fb950", "Tricky": "#f0a020", "Risky": "#f4736d"}


def board_svg(board: chess.Board, white: bool) -> QByteArray:
    return QByteArray(chess.svg.board(
        board, orientation=white, coordinates=False, colors=BOARD_COLOURS,
        lastmove=board.peek() if board.move_stack else None,
    ).encode())


def position(gambit: Gambit, plies: Optional[int] = None) -> chess.Board:
    board = chess.Board()
    for uci in gambit.moves[:plies]:
        board.push_uci(uci)
    return board


def numbered(gambit: Gambit) -> str:
    parts: List[str] = []
    for ply, san in enumerate(gambit.sans()):
        parts.append(f"{ply // 2 + 1}. {san}" if ply % 2 == 0 else san)
    return " ".join(parts)


class LittleBoard(QSvgWidget):
    """A board with the same arrow as on the real one."""

    def __init__(self) -> None:
        super().__init__()
        self._arrow: Optional[Tuple[Cell, Cell, bool]] = None

    def show_position(self, board: chess.Board, white: bool, coming: Optional[chess.Move]) -> None:
        self._arrow = coming and (cell_of(coming.from_square, white), cell_of(coming.to_square, white),
                                  board.piece_at(coming.to_square) is not None)
        self.load(board_svg(board, white))

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        if self._arrow:
            start, end, takes = self._arrow
            paint_arrow(QPainter(self), self.width(), Arrow(start, end, GOLD, takes))


_thumbnails: Dict[str, QPixmap] = {}


def thumbnail(gambit: Gambit) -> QPixmap:
    if gambit.key in _thumbnails:
        return _thumbnails[gambit.key]
    ratio = 2
    pixmap = QPixmap(THUMB * ratio, THUMB * ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(board_svg(position(gambit), gambit.white)).render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(ratio)
    _thumbnails[gambit.key] = pixmap
    return pixmap


class Row(QFrame):
    """One gambit in the list: a picture, its name, and a switch."""

    def __init__(self, gambit: Gambit, on: bool, record: str, chosen: Callable,
                 switched: Callable) -> None:
        super().__init__()
        self.gambit, self._chosen = gambit, chosen
        self.setObjectName("row")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.picture = QLabel()
        self.picture.setFixedSize(THUMB, THUMB)
        self.picture.setPixmap(thumbnail(gambit))
        name = QLabel(gambit.name)
        name.setObjectName("name")
        name.setWordWrap(True)
        side = "White" if gambit.white else "Black"
        about = QLabel(f"{side}, against {gambit.against}" if gambit.against else side)
        about.setObjectName("detail")
        about.setWordWrap(True)  # a long one must not push the switch out
        rating = QLabel(gambit.rating)
        rating.setStyleSheet(f"color: {RATING_COLOURS.get(gambit.rating, '')}; font-size: 12px;")
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addStretch()
        words.addWidget(name)
        words.addWidget(about)
        if record:
            yours = QLabel(f"You: {record}")
            yours.setObjectName("opening")
            words.addWidget(yours)
        words.addStretch()
        self.switch = Switch()
        self.switch.set_now(on)
        self.switch.toggled.connect(lambda value: switched(gambit, value))
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 8, 12, 8)
        layout.setSpacing(12)
        layout.addWidget(self.picture)
        layout.addLayout(words, 1)
        layout.addWidget(rating)
        layout.addWidget(self.switch)

    def mark(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, _event) -> None:  # noqa: N802
        self._chosen(self.gambit)


WIDE, HIGH, BOARD = 840, 620, 340
TITLE_BAR = 40  # and a little air; the system draws it above the window


class GambitWindow(Pane):
    def __init__(self, plan: Plan, history: History, changed: Callable[[], None],
                 closed: Callable[[], None], style: str) -> None:
        super().__init__(Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint)
        self.plan, self.history = plan, history
        self._changed, self._closed = changed, closed
        self.rows: Dict[str, Row] = {}
        self.gambit: Optional[Gambit] = None
        self._ply = 0
        self.setWindowTitle("Gambits")
        self.setStyleSheet(style)

        self.find = QLineEdit()
        self.find.setPlaceholderText("Search all openings")
        self.find.setClearButtonEnabled(True)
        self._typing = QTimer(self)
        self._typing.setSingleShot(True)
        self._typing.setInterval(180)
        self._typing.timeout.connect(self._fill)
        self.find.textChanged.connect(lambda _text: self._typing.start())
        self.sides = Segments(("All", "White", "Black"))
        self.sides.setToolTip("Which side you play.")
        self.sides.chosen.connect(lambda _side: self._fill())
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        left = QVBoxLayout()
        left.setSpacing(10)
        left.addWidget(self.find)
        left.addWidget(self.sides)
        left.addWidget(self.scroll, 1)

        self.name = QLabel()
        self.name.setObjectName("title")
        self.name.setWordWrap(True)
        self.facts = QLabel()
        self.facts.setTextFormat(Qt.TextFormat.RichText)
        self.board = LittleBoard()
        self.back, self.pause, self.forward = QPushButton("‹"), QPushButton("Pause"), QPushButton("›")
        self.back.setAccessibleName("Previous move")
        self.forward.setAccessibleName("Next move")
        steps = QHBoxLayout()
        steps.setSpacing(6)
        for button, action in ((self.back, lambda: self._by_hand(-1)), (self.pause, self._pause),
                               (self.forward, lambda: self._by_hand(1))):
            button.setObjectName("soft")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, act=action: act())
            steps.addWidget(button, 2 if button is self.pause else 1)
        self.usual = QHBoxLayout()  # their usual replies; pressing one plays it on the board
        self.usual.setSpacing(6)
        self.moves: List[str] = []
        self.idea, self.line = QLabel(), QLabel()
        for label in (self.idea, self.line):
            label.setWordWrap(True)
        self.line.setObjectName("detail")
        right = QVBoxLayout()
        right.setSpacing(8)
        for widget in (self.name, self.facts, self.board):
            right.addWidget(widget, 0, Qt.AlignmentFlag.AlignHCenter if widget is self.board
                            else Qt.AlignmentFlag(0))
        right.addLayout(steps)
        right.addWidget(self.idea)
        right.addLayout(self.usual)
        right.addWidget(self.line)
        right.addStretch()
        side = QWidget()
        side.setFixedWidth(BOARD)
        side.setLayout(right)
        right.setContentsMargins(0, 0, 0, 0)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(18)
        layout.addLayout(left, 1)
        layout.addWidget(side)
        self._play = QTimer(self)
        self._play.setInterval(STEP_MS)
        self._play.timeout.connect(self._advance)
        self.fit(QRect(0, 0, WIDE, HIGH + TITLE_BAR))
        self._fill()

    def fit(self, room: QRect) -> None:
        """To the middle of the screen. On a small one the little board gives way."""
        wide, high = min(WIDE, room.width()), min(HIGH, room.height() - TITLE_BAR)
        board = max(120, BOARD - (HIGH - high))
        self.board.setFixedSize(board, board)
        self.layout().activate()
        self.resize(wide, high)
        self.move(room.x() + (room.width() - wide) // 2,
                  room.y() + (room.height() - TITLE_BAR - high) // 2)

    # ---------------------------------------------------------------- list

    def _fill(self) -> None:
        side = {1: True, 2: False}.get(self.sides.index)
        found = search(self.find.text(), white=side)
        if not self.find.text().strip():  # the ones that are on come first
            on = [g for g in map(Plan._find, reversed(self.plan.keys)) if side in (None, g.white)]
            found = on + self.history.best_first([g for g in found if g.key not in self.plan.keys])
        body = QWidget()
        body.setObjectName("list")
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, 6, 0)
        column.setSpacing(6)
        self.rows = {}
        for gambit in found:
            record = self.history.record(gambit)
            row = Row(gambit, gambit.key in self.plan.keys, str(record) if record.games else "",
                      self.choose, self._switched)
            self.rows[gambit.key] = row
            column.addWidget(row)
        if not found:
            nothing = QLabel("No opening has that name.")
            nothing.setObjectName("detail")
            column.addWidget(nothing)
        column.addStretch(1)  # or a single result with a long name fills the whole height
        self.scroll.setWidget(body)
        if found:
            self.choose(found[0])

    def _switched(self, gambit: Gambit, on: bool) -> None:
        self.plan.set(gambit.key, on)
        self.choose(gambit)
        self._changed()

    # -------------------------------------------------------------- detail

    def choose(self, gambit: Gambit) -> None:
        for key, row in self.rows.items():
            row.mark(key == gambit.key)
        if self.gambit and self.gambit.key == gambit.key:
            return
        self.gambit, self._ply, self.moves = gambit, 0, gambit.moves
        self.name.setText(gambit.name)
        facts = f"You play {'White' if gambit.white else 'Black'}"
        if gambit.rating:  # + 0 turns -0.0 into 0.0
            facts += (f" &nbsp;·&nbsp; <span style='color:{RATING_COLOURS[gambit.rating]}'>"
                      f"{gambit.rating}</span> ({gambit.score + 0:+.1f})")
        self.facts.setText(facts)
        self.facts.setToolTip("Stockfish's score for you once the gambit is played, in pawns.")
        self.idea.setText(gambit.idea)
        self.idea.setVisible(bool(gambit.idea))
        self.line.setText(numbered(gambit))
        self._show_usual(replies(gambit)[:USUAL])
        self._draw()
        self._resume()

    def _show_usual(self, found: List[Reply]) -> None:
        while self.usual.count():
            old = self.usual.takeAt(0).widget()
            old.hide()  # it is only deleted a moment later
            old.deleteLater()
        after = position(self.gambit)
        for reply in found:
            san = after.san(chess.Move.from_uci(reply.move))
            button = QPushButton(san if reply.share is None else f"{san}  {reply.share:.0%}")
            button.setObjectName("soft")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip("What they play next, and how often. Press it to see your answer.")
            button.clicked.connect(lambda _checked=False, r=reply: self._go_on(r))
            self.usual.addWidget(button, 1)

    def _go_on(self, reply: Reply) -> None:
        """Plays their reply and what comes after it."""
        self.moves = self.gambit.moves + reply.line
        self.line.setText(numbered(self.gambit._replace(moves=self.moves)))
        self._ply = len(self.gambit.moves)
        self._draw()
        self._resume()

    def _draw(self) -> None:
        board = position(self.gambit._replace(moves=self.moves), self._ply)
        coming = None
        if self._ply < len(self.moves) and board.turn == self.gambit.white:
            coming = chess.Move.from_uci(self.moves[self._ply])
        self.board.show_position(board, self.gambit.white, coming)

    def _advance(self) -> None:
        if self._ply >= len(self.moves) + 2:  # rests on the last position a while
            self._ply = 0
        else:
            self._ply += 1
        self._draw()

    def _by_hand(self, step: int) -> None:
        self._stop()
        self._ply = min(len(self.moves), max(0, min(self._ply, len(self.moves)) + step))
        self._draw()

    def _pause(self) -> None:
        self._stop() if self._play.isActive() else self._resume()

    def _stop(self) -> None:
        self._play.stop()
        self.pause.setText("Play")

    def _resume(self) -> None:
        self.pause.setText("Pause")
        if self.isVisible():
            self._play.start()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._resume()

    def hideEvent(self, _event) -> None:  # noqa: N802
        self._play.stop()
        self._closed()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.close()
