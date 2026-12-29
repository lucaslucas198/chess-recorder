"""The window, driven with a fake screen in place of the real one."""
import chess
import numpy as np
import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest

from chess_recorder import app, permissions
from chess_recorder.openings import gambits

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
    w.view.close()
    if w.gambit_window:
        w.gambit_window.close()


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


class QuietEngine:
    """Has no opinion. Enough for the parts that don't depend on one."""

    error, elo = "", None

    def watch(self, board):
        pass

    def look(self, board):
        return None

    def close(self):
        pass


def test_offers_the_gambits_that_fit(window, run):
    window.controller.engine = QuietEngine()
    run(1)
    assert window.offer.isHidden()  # they have not moved yet
    for san in ("e4", "c6"):
        window.capture.board.push_san(san)
        run(0.6)
    fitting = [g.name for g in window.offered]
    assert "Alien Gambit" in fitting and "Smith-Morra Gambit" not in fitting
    assert window.offer.text() == f"{len(fitting)} gambits fit here" and not window.offer.isHidden()
    window._start_gambit(window.offered[fitting.index("Alien Gambit")])
    run(0.6)
    assert window.controller.move.uci() == "d2d4" and window.offer.isHidden()
    assert "Alien Gambit" in window.detail.text()
    assert app.Window().plan.keys == window.plan.keys  # remembered


def test_nothing_is_read_while_gambits_are_picked(window, run):
    window.controller.engine = QuietEngine()
    run(1)
    window.gambits.click()
    window.capture.board.push_san("e4")
    run(1)
    assert window.controller.tracker.moves_text() == "" and window.view.arrow.current is None
    window.gambit_window.close()
    run(2)
    assert window.controller.tracker.moves_text() == "1. e4"


@pytest.mark.parametrize("wide, high", ((1440, 860), (1097, 637), (1092, 566), (683, 472)))
def test_the_gambit_window_fits_on_the_screen(window, wide, high):
    window._open_gambits()
    picker, room = window.gambit_window, app.QRect(100, 30, wide, high)
    for gambit in gambits()[:12]:
        picker.choose(gambit)
        picker.fit(room)
        app.QApplication.processEvents()
        spot = app.QRect(picker.pos(), picker.size())
        assert room.adjusted(0, 0, 0, -30).contains(spot), (spot, picker.minimumSizeHint())


def test_the_gambit_window(window):
    window.gambits.click()
    picker = window.gambit_window
    room = picker.scroll.viewport().width()
    assert all(r.minimumSizeHint().width() <= room for r in picker.rows.values())
    row = next(r for r in picker.rows.values() if r.gambit.name == "Benko Gambit")
    row.switch.click()
    assert window.plan.keys == [row.gambit.key] and picker.name.text() == "Benko Gambit"
    picker.sides._choose(1)
    assert picker.rows and all(r.gambit.white for r in picker.rows.values())
    picker.sides._choose(0)
    picker.choose(row.gambit)
    usual = [picker.usual.itemAt(i).widget() for i in range(picker.usual.count())]
    assert usual and usual[0].text().startswith("cxb5")
    usual[0].click()
    assert picker.moves[len(row.gambit.moves)] == "c4b5" and "cxb5" in picker.line.text()
    for _ in range(20):
        picker._advance()  # goes round without falling off the end
    picker._by_hand(1), picker._by_hand(-1)
    picker.find.setText("zzz")
    picker._fill()
    assert not picker.rows


def test_the_menu_of_gambits_stays_short(window, monkeypatch):
    texts = []

    class Menu(app.QMenu):
        def exec(self, _where):  # picks the last line, as a person would
            texts.extend(action.text() for action in self.actions() if action.text())
            self.actions()[-1].trigger()

    monkeypatch.setattr(app, "QMenu", Menu)
    window.offered = gambits()
    window._take_offer()
    assert len(texts) == app.MOST_OFFERED + 1 and texts[-1] == "See all gambits…"
    assert window.gambit_window.isVisible() and not window.plan.keys


def test_window_comes_back_where_it_was(window):
    window.begin()
    window.move(40, 50)
    window.close()
    again = app.Window()
    again.begin()
    assert (again.x(), again.y()) == (40, 50)
    again.close()
    app.store.update(app.SETTINGS, place=[99999, 5])  # that screen is gone
    again = app.Window()
    again.begin()
    assert again.x() < 5000
    again.close()


def test_rows_slide_open_and_shut(window, run):
    def rests():  # animations need real time, and a busy computer more of it
        seen = [window.height()]
        while len(seen) < 6 or len(set(seen[-6:])) > 1:
            assert len(seen) < 100, seen
            QTest.qWait(60)
            seen.append(window.height())
        return seen[-1]

    window.begin()
    run(1.5)  # the card has its final size
    short = rests()
    window._strength_chosen(app.FIXED)
    assert rests() > short + 30 and window.level_dial.isVisible()
    window._strength_chosen(app.FULL)
    QTest.qWait(50)
    window._strength_chosen(app.FIXED)  # changing your mind halfway
    window._strength_chosen(app.FULL)
    assert rests() == short and window.elo_row.isHidden()


def test_move_time_range_can_be_dragged_and_typed(window):
    assert window.pace_row.isHidden()
    window.auto.setChecked(True)
    dial, options = window.pace_dial, window.options
    first, second = dial.numbers
    assert not window.pace_row.isHidden() and dial.values() == (1.0, 1.0)

    def type_in(box, text):
        box.lineEdit().setText(text)
        box.interpretText()

    type_in(second, "5 s")
    type_in(first, "4 s")
    assert (options.pace, options.pace_max) == (4.0, 5.0)
    type_in(first, "6 s")  # past the other one, which follows
    assert (options.pace, options.pace_max) == (6.0, 6.0)
    type_in(second, "0.5 s")
    assert (options.pace, options.pace_max) == (0.5, 0.5)

    slider = dial.slider
    slider.resize(260, slider.height())

    def drag(knob, to):
        middle = slider.height() // 2
        QTest.mousePress(slider, Qt.MouseButton.LeftButton, pos=QPoint(int(slider.centre(knob)), middle))
        QTest.mouseMove(slider, QPoint(to, middle))
        QTest.mouseRelease(slider, Qt.MouseButton.LeftButton, pos=QPoint(to, middle))

    drag(1, 259)  # the right knob, even with both on one value
    assert (options.pace, options.pace_max) == (0.5, app.SLOWEST)
    drag(0, 0)
    assert (options.pace, options.pace_max) == (app.FASTEST, app.SLOWEST)
    drag(0, 259)  # the left knob stops at the right one
    assert options.pace == options.pace_max == app.SLOWEST
    type_in(first, "4 s")
    window._save_settings()
    again = app.Window().options
    assert (again.pace, again.pace_max) == (4.0, app.SLOWEST)


def test_a_saved_speed_from_before_the_range_is_kept(window):
    app.store.update(app.SETTINGS, pace=2.4)
    again = app.Window().options
    assert (again.pace, again.pace_max) == (2.4, 2.4)


def test_strength(window, run, monkeypatch):
    engine = window.controller.engine = QuietEngine()
    run(1)
    window.level._choose(app.FIXED)
    window.level_dial.slider.setValue(180)
    window._strength_changed()
    assert engine.elo == 1800 and window.level_dial.number.text() == "1800"

    class Reader:
        seen = [1523, 1932, 1932, 900, 900, 250, 250, None, None, None]

        def read(self, above, beside, unit):
            assert above is not None and unit == 50
            return self.seen.pop(0)

    window._reader = Reader()
    window.level._choose(app.MATCH)
    assert engine.elo == 1800 and "Looking" in window.level_text.text()  # not full power

    def look():
        window._last_rating = float("-inf")
        window._look_for_rating(app.time.monotonic())
        window._reading_rating.result(5)
        window.strength, before = app.FULL, window.strength  # collect, don't ask again
        window._look_for_rating(app.time.monotonic())
        window.strength = before
        window._apply_strength()

    look(), look()
    assert engine.elo == 1800  # two different readings
    look()
    assert engine.elo == 2032 and window.level_text.text() == "They are 1932, I play 2032"
    look(), look()
    assert engine.elo == 1000 and not window.elo_row.is_open
    look(), look()
    assert engine.elo == 400 and window.level_text.text() == "They are 250, I play 400"
    look(), look()
    assert engine.elo == 400  # it may only be covered for a moment
    look()
    assert engine.elo == 1800 and window.elo_row.is_open and "set it here" in window.level_text.text()
    window.level._choose(app.FULL)
    assert engine.elo is None
    assert app.Window().elo == 1800


def test_steps_back_even_if_the_mac_notices_the_click_late(window, run, monkeypatch):
    run(1)
    front, given = ["browser"], []

    def give_back(board, from_anyone=False):
        if front[0] != "us":
            return False
        front[0] = "browser"
        given.append(board)
        return True

    monkeypatch.setattr(app.focus, "give_back", give_back)
    window._strength_chosen(1)
    run(0.1)
    front[0] = "us"  # only now does the Mac say so
    run(0.1)
    assert front[0] == "browser"
    assert abs(given[0][0] - 240) < 2 and abs(given[0][1] - 260) < 2  # the middle of the board
    run(2)
    front[0] = "us"  # the user went to our window without pressing anything: let them
    run(2)
    assert front[0] == "us" and len(given) == 1


def test_an_open_window_of_ours_is_not_sent_back(window, run, monkeypatch):
    run(1)
    given = []
    monkeypatch.setattr(app.focus, "give_back", lambda *a: bool(given.append(a)))
    window._step_back()
    window._open_gambits()
    given.clear()
    run(2)
    assert not given


def test_the_whole_row_switches_auto_play(window, run):
    run(0.5)
    window.show()
    QTest.mouseClick(window.auto.parentWidget(), Qt.MouseButton.LeftButton, pos=QPoint(20, 10))
    assert window.auto.isChecked()
    QTest.mouseClick(window.auto, Qt.MouseButton.LeftButton)
    assert not window.auto.isChecked()


def test_the_corrections_say_what_is_right(window, run):
    run(1)
    window._toggle_more()
    assert (window.side.text(), window.turn.text()) == ("I play Black", "It's their turn")
    window._wrong_turn()
    assert window.turn.text() == "It's my turn"
    window._wrong_side()
    assert window.side.text() == "I play White"


def test_auto_play_goes_on_after_a_pause(window):
    window._toggle(paused=True)
    window.auto.setChecked(True)
    assert not window.paused and window.auto.isChecked() and window.options.auto_move


def test_old_hints_go_with_the_board(window):
    window.opening.setText("King's Pawn Game")
    window.opening.show()
    window._look_for_board()
    assert window.opening.isHidden() and window.offer.isHidden()


def test_a_board_chosen_by_hand_is_followed_when_it_is_gone(window, monkeypatch):
    window.area, window.picked_by_hand = app.QRectF(0, 0, 400, 400), True
    monkeypatch.setattr(window, "_search", lambda: None)
    assert window._follow_board() and window.area is not None  # nothing better yet: it stays


def test_auto_play_without_permission_says_so_before_a_board_is_found(window, monkeypatch):
    monkeypatch.setattr(app.permissions, "can_use_mouse", lambda ask=False: False)
    window._look_for_board()
    window.auto.setChecked(True)
    assert not window.auto.isChecked() and "Accessibility" in window.detail.text()


@pytest.mark.parametrize("typed, elo", [
    ("3500", 3190), ("99999", 3190), ("350", 400), ("1605", 1605), ("1,600", 1600), ("abc", 1700), ("", 1700)])
def test_any_number_can_be_typed(window, typed, elo):
    box = window.level_dial.number
    box.setValue(1700)
    box.selectAll()
    QTest.keyClick(box, Qt.Key.Key_Delete)
    QTest.keyClicks(box, typed)
    QTest.keyClick(box, Qt.Key.Key_Return)
    assert window.elo == elo and box.text() == str(elo)


def test_seconds_can_be_typed_with_a_comma(window):
    box = window.pace_dial.numbers[1]
    box.selectAll()
    QTest.keyClicks(box, "2,4")
    QTest.keyClick(box, Qt.Key.Key_Return)
    assert window.options.pace_max == 2.4


def test_our_own_number_is_not_their_rating(window, run, monkeypatch):
    monkeypatch.setattr(window, "_step_aside", lambda *_: None)
    window.capture.at = (40, 200)
    run(1)
    window.show()
    window.move(480, 20)  # beside the board, as on a small screen
    window._strength_chosen(app.FIXED)  # its number shows, 1600
    QTest.qWait(300)
    image = window.grab().toImage().convertToFormat(QImage.Format.Format_RGB32)
    ours = np.array(image.constBits(), np.uint8).reshape(image.height(), -1, 4)[:, :image.width(), :3]
    screen, at = window.capture.grab(0, 0, 800, 800), window.geometry()
    screen[at.top():at.top() + at.height(), at.left():at.left() + at.width()] = ours
    window.capture.grab = lambda x, y, w, h: screen[round(y):round(y + h), round(x):round(x + w)].copy()
    monkeypatch.setattr(window, "strength", app.MATCH)
    window._last_rating = float("-inf")
    window._look_for_rating(app.time.monotonic())
    assert window._reading_rating.result(20) is None


@pytest.mark.parametrize("paused", [False, True])
def test_closing_the_gambits_without_a_board(window, run, paused):
    window.capture.at = (5000, 5000)
    run(1)
    if paused:
        window.pause.click()
    window.gambits.click()
    window.gambit_window.close()
    run(1)
    assert window.title.text() == ("Paused" if paused else "Open a chess board")


@pytest.mark.parametrize("junk", [b"", b"PK\x03\x04 cut short", b"hello"])
def test_starts_with_a_damaged_file_of_pieces(window, junk):
    app.TEMPLATES.parent.mkdir(exist_ok=True)
    app.TEMPLATES.write_bytes(junk)
    assert not app.Window().controller.learned.ready


def test_another_stockfish_can_be_chosen_when_one_fails(window, run, monkeypatch):
    broken = window.controller.engine = QuietEngine()
    broken.error, closed = "It is no engine", []
    broken.close = lambda: closed.append(True)
    run(1)
    assert window.title.text() == "Stockfish stopped working" and window.fix.text() == "Choose Stockfish"
    monkeypatch.setattr(app.QFileDialog, "getOpenFileName", lambda *_: ("/right/one", ""))
    monkeypatch.setattr(app, "Engine", lambda _path: QuietEngine())
    window.fix.click()
    run(1)
    assert closed and window.controller.engine is not broken and window.fix.isHidden()


def test_a_pause_stops_the_move_that_is_about_to_be_played(window, monkeypatch):
    class Hands:
        played = []

        def play(self, *move):
            self.played.append(move)

    window.mouse = Hands()
    monkeypatch.setattr(window, "_give_front", lambda **_: True)  # so it waits a moment first
    for stop in (False, True):
        window.area, window.options.auto_move = app.QRectF(0, 0, 400, 400), True
        moving = window._play_on_screen((4, 6), (4, 4), None, False)
        if stop:
            window._toggle(paused=True)
        assert moving.exception(5) is None
        assert len(Hands.played) == 1


def test_a_failed_picture_does_not_hide_the_window_for_good(window, monkeypatch):
    def broken(*_place):
        raise OSError("no picture")

    monkeypatch.setattr(window.capture, "grab", broken)
    window.hide()
    window._snap(app.QRectF(10, 10, 400, 400), app.QApplication.primaryScreen())
    assert window.isVisible() and window.picked_by_hand


def test_esc_switches_auto_play_off(window):
    window.auto.setChecked(True)
    assert window.options.auto_move and not window.auto_text.isHidden()
    window._escape._pressed()
    window._tick()
    assert not window.auto.isChecked() and window.auto_text.isHidden()


def test_auto_play_does_not_click_while_the_user_does(window, monkeypatch):
    class Hands:
        played = []

        def play(self, *move):
            self.played.append(move)

    window.mouse = Hands()
    window.area, window.options.auto_move = app.QRectF(0, 0, 400, 400), True
    monkeypatch.setattr(app, "button_down", lambda: True)
    assert window._play_on_screen((4, 6), (4, 4), None, False).result(5) is False
    monkeypatch.setattr(app, "button_down", lambda: False)
    assert window._play_on_screen((4, 6), (4, 4), None, False).result(5) > 0  # when it was done
    assert Hands.played == [((225, 325), (225, 225), None, False)] and window.options.auto_move


def test_the_second_arrow_is_a_setting_that_stays(window):
    assert not window.options.second and not window.second.isChecked()
    window.second.click()
    assert window.options.second and app.store.load(app.SETTINGS)["second"] is True


def test_a_new_version_shows_as_one_quiet_button(window, monkeypatch, tmp_path):
    window.updates.folder = tmp_path
    window._offer_update()
    assert window.update_button.isHidden()
    window.updates.ready = "9.9"
    window._offer_update()
    assert not window.update_button.isHidden() and "9.9" in window.update_button.text()
    monkeypatch.setattr(window, "close", lambda: None)
    window.update_button.click()
    assert (tmp_path / "reopen").exists()


def test_against_the_very_best_it_plays_its_best(window):
    chosen = []
    window.controller.set_elo = lambda elo, _now: chosen.append(elo)
    window.strength = app.MATCH
    for rating, elo in ((3090, 3190), (3091, None), (3600, None)):
        window.opponent = rating
        window._apply_strength()
        assert chosen[-1] == elo
    assert window.level_text.text() == "They are 3600, I play my best"


def test_the_switch_stays_where_it_is_during_a_game(window):
    def place():
        window.adjustSize()
        app.QApplication.processEvents()
        return window.auto.mapTo(window, app.QPoint(0, 0)).y()

    window.show()
    window._say("Pawn to e4", "Even game", "P")
    seen = [place()]
    window.opening.setText("Italian Game")
    window.opening.show()
    seen.append(place())
    window._say("Their turn", "You're winning")
    seen.append(place())
    window.opening.hide()
    window._offer(gambits()[:2])
    seen.append(place())
    window._say("Pawn takes e8, queen", "Rd1 went wrong before", "P")
    seen.append(place())
    assert len(set(seen)) == 1, seen


def test_the_update_button_is_not_cut_off_while_more_is_open(window):
    window.show()
    window._toggle_more()
    window.extras.fit()  # as after the animation
    before = window.extras.height()
    window.updates.ready = "9.9"
    window._offer_update()
    app.QApplication.processEvents()
    button = window.update_button
    assert window.extras.height() > before
    assert button.mapTo(window.extras, app.QPoint(0, button.height())).y() <= window.extras.height()
