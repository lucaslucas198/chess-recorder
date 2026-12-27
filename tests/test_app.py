"""The window, driven with a fake screen in place of the real one."""
import json

import chess
import pytest

from chess_recorder import app
from chess_recorder.engine import Suggestion

from conftest import draw


class FakeCapture:
    def __init__(self):
        self.board, self.at = chess.Board(), (40, 60)

    def grab(self, x, y, width, height):
        screen = draw(self.board, side=400, canvas=(800, 800), at=self.at)
        return screen[round(y):round(y + height), round(x):round(x + width)].copy()


@pytest.fixture
def window(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "SETTINGS", tmp_path / "data" / "settings.json")
    monkeypatch.setattr(app, "TEMPLATES", tmp_path / "data" / "pieces.npz")
    monkeypatch.setattr(app, "GAMES", tmp_path / "games")
    monkeypatch.setattr(app, "Capture", FakeCapture)
    monkeypatch.setattr(app, "find_engine", lambda _path: None)
    w = app.Window()
    w.move(900, 0)
    yield w
    w.timer.stop()
    w.overlay.close()


def ticks(window, monkeypatch, start, seconds):
    for n in range(round(seconds / 0.15)):
        monkeypatch.setattr(app.time, "monotonic", lambda t=start + n * 0.15: t)
        window._tick()


def test_finds_reads_and_follows_the_board(window, monkeypatch):
    window._toggle()
    assert window.timer.isActive() and abs(window.area.x() - 40) < 2
    window.capture.board.push_san("e4")
    # The starting position was never seen, so the app asks for it.
    ticks(window, monkeypatch, 1000, 4)
    assert "starting position" in window.status.text()
    window.capture.board.pop()
    ticks(window, monkeypatch, 1010, 1)
    window.capture.board.push_san("e4")
    ticks(window, monkeypatch, 1020, 1)
    assert window.moves.toPlainText() == "1. e4"

    window.capture.at = (133, 210)  # the page was scrolled
    window.capture.board.push_san("c5")
    ticks(window, monkeypatch, 1030, 6)
    assert abs(window.area.x() - 133) < 2 and abs(window.area.y() - 210) < 2
    assert window.moves.toPlainText() == "1. e4 c5"


def test_draws_a_suggestion(window):
    window.controller.suggestion = Suggestion(chess.Move.from_uci("e2e4"), "e4", "+0.30")
    window._refresh()
    assert window.picture.renderer().isValid()


def test_settings_are_kept_but_auto_move_is_not(window):
    window.delay.setValue(5)
    window.auto.setChecked(True)
    window._save_settings()
    saved = json.loads(app.SETTINGS.read_text())
    assert saved["arrow_delay"] == 5 and "auto_move" not in saved
    again = app.Window()
    assert again.options.arrow_delay == 5 and not again.auto.isChecked()


def test_no_board_on_screen(window):
    window.capture.at = (5000, 5000)
    window._toggle()
    assert not window.timer.isActive() and "No chess board found" in window.status.text()


def test_own_window_is_left_out_of_the_search(window):
    window.setGeometry(0, 0, 340, 700)
    window.show()
    assert window._search() is None  # the board lies under the window
