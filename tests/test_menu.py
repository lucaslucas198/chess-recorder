import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from chess_recorder import menu as menus
from chess_recorder.menu import EDGE, START, Menu


@pytest.fixture
def menu(monkeypatch):
    monkeypatch.setattr(menus, "LEAVE_MS", 120)
    monkeypatch.setattr(menus, "LINGER_MS", 40)
    done = []
    monkeypatch.setattr(QApplication, "quit", lambda *_: done.append("quit"))
    m = Menu(lambda: QRect(300, 40, 294, 250), lambda: done.append("entered"))
    m.done = done
    m.begin()
    yield m
    m._frames.stop()
    m.hide()


def place(point: QPointF) -> QPoint:
    return QPoint(round(point.x()) + EDGE, round(point.y()) + EDGE)


def test_start_shrinks_into_the_main_window_once(menu):
    for _ in range(2):  # a double click must not open it twice
        QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=place(START.center()))
    assert menu.leaving and menu.done == []
    QTest.qWait(400)
    assert menu.done == ["entered"] and not menu.isVisible()
    assert menu.pos() == QPoint(300 - EDGE, 40 - EDGE)  # exactly where the window opens
    assert (menu._shape.width(), menu._shape.height()) == (294, 250)


@pytest.mark.parametrize("key", [Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_K])
def test_any_key_starts(menu, key):
    QTest.keyClick(menu, key)
    assert menu.leaving


def test_shortcuts_and_shift_do_not_start(menu):
    QTest.keyClick(menu, Qt.Key.Key_Shift)
    menu.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_C,
                                 Qt.KeyboardModifier.ControlModifier))
    assert not menu.leaving and menu.done == []


def test_letting_go_beside_the_button_does_nothing(menu):
    QTest.mousePress(menu, Qt.MouseButton.LeftButton, pos=place(START.center()))
    QTest.mouseRelease(menu, Qt.MouseButton.LeftButton, pos=QPoint(60, 60))
    assert not menu.leaving and menu.done == []


@pytest.mark.parametrize("how", ["escape", "cross"])
def test_it_can_be_closed(menu, how):
    if how == "escape":
        QTest.keyClick(menu, Qt.Key.Key_Escape)
    else:
        QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=place(menus.CLOSE.center()))
    assert menu.done == ["quit"] and not menu.isVisible()
