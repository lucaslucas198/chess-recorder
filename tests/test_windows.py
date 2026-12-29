"""What only Windows has. The arithmetic is checked everywhere, the rest there."""
import os

import pytest

from chess_recorder import screen, windows


@pytest.mark.parametrize("first, size", ((0, 1024), (0, 1920), (-1920, 4480), (-2560, 6400), (0, 7680)))
def test_every_pixel_is_hit(first, size):
    for at in range(first, first + size):
        assert first + (windows.steps(at, first, size) * size >> 16) == at


class _User32:
    def __init__(self, swapped=0):
        self.swapped, self.sent = swapped, []

    def GetSystemMetrics(self, which):  # noqa: N802
        return {76: -1920, 77: 0, 78: 3840, 79: 1080, 23: self.swapped}[which]

    def SendInput(self, count, event, _size):  # noqa: N802
        self.sent.append((count, event._obj.mouse.dx, event._obj.mouse.dy, event._obj.mouse.flags))


@pytest.mark.parametrize("swapped, down, up", ((0, 2, 4), (1, 8, 16)))
def test_a_click_says_where_it_is(monkeypatch, swapped, down, up):
    user = _User32(swapped)
    monkeypatch.setattr(windows, "_user32", lambda: user)
    for what in ("move", "press", "release"):
        windows.act(what, (0.0, 540.2))
    assert [flags & 0x1F for *_, flags in user.sent] == [1, 1 | down, 1 | up]
    assert {sent[:3] for sent in user.sent} == {(1, 32768, 32768)}


@pytest.mark.skipif(os.name != "nt", reason="for Windows")
def test_the_real_pointer_goes_there():
    from pynput.mouse import Controller

    mouse, home = Controller(), Controller().position
    try:
        for place in ((3, 5), (100, 200), (511, 383), (777, 701)):
            windows.act("move", place)
            assert mouse.position == place
        assert not screen.button_down()
    finally:
        mouse.position = home


def test_the_clock_is_only_a_convenience(monkeypatch):
    monkeypatch.setattr(windows.ctypes, "windll", None, raising=False)
    monkeypatch.setattr(windows, "_punctual", False)
    windows.on_time(False)
    windows.on_time(True)  # whatever goes wrong there, the app goes on
    assert windows._punctual
