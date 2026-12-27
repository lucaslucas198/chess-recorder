"""The window, driven with a fake screen in place of the real one."""
import chess
import pytest
from PySide6.QtCore import QRect

from chess_recorder import app, permissions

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
    monkeypatch.setattr(app, "TEMPLATES", tmp_path / "data" / "learned.npz")
    monkeypatch.setattr(app, "GAMES", tmp_path / "games")
    monkeypatch.setattr(app, "Capture", FakeCapture)
    monkeypatch.setattr(app, "find_engine", lambda _path: None)
    w = app.Window()
    yield w
    w.timer.stop()
    w.view.arrow.close()
    w.view.bar.close()


@pytest.fixture
def run(window, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(app.time, "monotonic", lambda: clock[0])

    def advance(seconds):
        for _ in range(round(seconds / 0.05)):
            clock[0] += 0.05
            window._tick()
    return advance


def test_finds_the_board_without_a_click_and_follows_it(window, run):
    run(1)
    assert abs(window.area.x() - 40) < 2
    window.capture.board.push_san("e4")
    run(1)
    assert window.moves.toPlainText() == "1. e4"
    window.capture.at = (133, 210)  # the page was scrolled
    window.capture.board.push_san("c5")
    run(6)
    assert abs(window.area.x() - 133) < 2 and abs(window.area.y() - 210) < 2
    assert window.moves.toPlainText() == "1. e4 c5"


def test_waits_for_a_board_to_appear_and_again_after_it_is_closed(window, run):
    window.capture.at = (5000, 5000)
    run(3)
    assert window.area is None and window.title.text() == "Open a chess board"
    window.capture.at = (40, 60)
    run(3)
    assert window.area is not None
    window.capture.at = (5000, 5000)
    run(7)
    assert window.area is None and window.title.text() == "Open a chess board"


def test_pause_and_resume(window, run):
    run(1)
    window.pause.click()
    window.capture.board.push_san("e4")
    run(2)
    assert window.title.text() == "Paused" and window.moves.toPlainText() == ""
    window.pause.click()
    run(3)
    assert window.moves.toPlainText() == "1. e4"


def test_auto_play_starts_off(window):
    window.auto.setChecked(True)
    assert window.options.auto_move
    assert not app.Window().options.auto_move


def test_missing_stockfish_offers_a_button(window, run):
    run(1)
    assert window.title.text() == "Stockfish is missing"
    assert window.fix.text() == "Choose Stockfish" and not window.fix.isHidden()


def test_mac_without_permission_says_what_to_do(window, monkeypatch):
    monkeypatch.setattr(permissions, "can_see_screen", lambda ask=False: False)
    window._look_for_board()
    assert "Screen Recording" in window.detail.text() and not window.fix.isHidden()
    monkeypatch.setattr(permissions, "can_use_mouse", lambda ask=False: False)
    window.auto.setChecked(True)
    assert not window.auto.isChecked() and not window.options.auto_move


def test_moves_off_the_board(window):
    window.show()
    window.move(420, 20)
    room = window.screen().availableGeometry()
    board = QRect(room.right() - 390, room.top(), 390, 390)
    window._step_aside(board, window.screen())
    assert not window.frameGeometry().intersects(board)
