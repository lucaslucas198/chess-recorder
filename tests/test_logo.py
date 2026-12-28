"""The logo, and the icon in the Dock or taskbar that follows the game."""
import chess
import pytest
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QImage, QPainter

from chess_recorder import app, logo
from chess_recorder.overlay import BLUE, GOLD

from test_app import run, window  # noqa: F401  (fixtures)


def picture(icon, size=48):
    return icon.pixmap(size, size).toImage()


def test_the_logo_is_there_at_every_size_with_clear_corners():
    icon = logo.app_icon()
    assert {s.width() for s in icon.availableSizes()} == set(logo.SIZES)
    for size in logo.SIZES:
        image = picture(icon, size)
        assert image.pixelColor(0, 0).alpha() < 40
        assert image.pixelColor(size // 2, size // 2).alpha() == 255


def test_every_piece_and_result_has_its_own_icon():
    knight, rook = chess.Piece.from_symbol("N"), chess.Piece.from_symbol("r")
    icons = [logo.move_icon(knight, True), logo.move_icon(rook, False),
             logo.result_icon(True, chess.WHITE), logo.result_icon(False, chess.WHITE),
             logo.result_icon(None, chess.WHITE), logo.app_icon()]
    images = [picture(icon) for icon in icons]
    for i, one in enumerate(images):
        assert all(one != other for other in images[i + 1:])


def test_a_knight_move_shows_the_plain_logo():
    knight = logo.move_icon(chess.Piece.from_symbol("N"), False)
    assert picture(knight) == picture(logo.app_icon())  # no letters on it


def test_the_mac_menu_bar_gets_a_plain_shape(monkeypatch):
    monkeypatch.setattr(logo.sys, "platform", "darwin")
    icon = logo.menu_bar_icon()
    assert icon.isMask()
    image = picture(icon, 36)
    dots = [image.pixelColor(x, y) for x in range(36) for y in range(36)]
    assert {d.lightness() for d in dots if d.alpha() == 255} == {0}
    assert 0.2 < sum(d.alpha() > 128 for d in dots) / len(dots) < 0.8


@pytest.fixture
def faces(monkeypatch):
    seen = []
    monkeypatch.setattr(app, "move_icon", lambda *look: seen.append(look) or logo.app_icon())
    monkeypatch.setattr(app, "result_icon", lambda *look: seen.append(look) or logo.app_icon())
    monkeypatch.setattr(app, "app_icon", lambda: seen.append("logo") or logo.app_icon())
    return seen


def test_the_icon_follows_the_game(window, run, faces):  # noqa: F811
    run(1)
    assert faces == []  # no move yet, so it stays the logo
    c = window.controller
    c.move = chess.Move.from_uci("g1f3")
    window.view.show_arrow((6, 7), (5, 5), False, takes=False)
    run(0.5)
    assert faces == [(chess.Piece.from_symbol("N"), False)]
    window.view.hide_arrow()
    run(0.5)
    assert len(faces) == 1  # still thinking about the same turn
    window._toggle(paused=True)
    run(0.5)
    assert faces[1:] == ["logo"]


@pytest.mark.parametrize("bottom, won", [(chess.WHITE, False), (chess.BLACK, True)])
def test_the_icon_shows_how_it_ended(window, run, faces, bottom, won):  # noqa: F811
    run(1)
    c = window.controller
    for move in ("f3", "e5", "g4", "Qh4#"):
        c.tracker.board.push_san(move)
    c.bottom, c.result = bottom, "over"
    window._show_face(app.time.monotonic() + 1)
    assert faces[-1] == (won, bottom)


def test_the_icon_forgets_the_last_game(window, run, faces):  # noqa: F811
    run(1)
    for move in ("f3", "e5", "g4", "Qh4#"):
        window.capture.board.push_san(move)
        run(0.6)
    run(4)
    assert faces[-1] == (False, chess.WHITE)
    window.capture.board = chess.Board()
    run(2)
    assert faces[-1] == "logo"


def test_the_menu_bar_icon_knows_what_is_going_on(window, run):  # noqa: F811
    run(1)
    window._add_tray()
    now, _, auto, pause, *_ = window._tray_menu.actions()
    pause.trigger()
    assert window.paused
    window._tray_menu.aboutToShow.emit()
    assert (now.text(), pause.text(), auto.isChecked()) == ("Paused", "Resume", False)
    pause.trigger()
    assert not window.paused
    auto.trigger()
    assert window.auto.isChecked()
    window.tray.hide()
