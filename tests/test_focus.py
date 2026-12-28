import os
import sys
import types

import pytest

from chess_recorder import focus


class App:
    def __init__(self, pid):
        self.pid, self.raised = pid, 0

    def processIdentifier(self):  # noqa: N802
        return self.pid

    def activateWithOptions_(self, _options):  # noqa: N802
        self.raised += 1


@pytest.fixture
def mac(monkeypatch):
    """A Mac with Chrome (1), Terminal (2) and us; `windows` go from front to back."""
    apps = types.SimpleNamespace(chrome=App(1), terminal=App(2), us=App(os.getpid()))
    apps.front, apps.windows = apps.us, []
    known = {app.pid: app for app in (apps.chrome, apps.terminal, apps.us)}
    workspace = types.SimpleNamespace(frontmostApplication=lambda: apps.front)
    monkeypatch.setitem(sys.modules, "AppKit", types.SimpleNamespace(
        NSWorkspace=types.SimpleNamespace(sharedWorkspace=lambda: workspace),
        NSRunningApplication=types.SimpleNamespace(
            runningApplicationWithProcessIdentifier_=known.get)))
    monkeypatch.setitem(sys.modules, "Quartz", types.SimpleNamespace(
        kCGWindowListOptionOnScreenOnly=1, kCGWindowListExcludeDesktopElements=16,
        kCGNullWindowID=0, CGWindowListCopyWindowInfo=lambda _options, _id: apps.windows))
    monkeypatch.setattr(focus, "MAC", True)
    monkeypatch.setattr(focus, "_previous", None)
    return apps


def window(app, x, y, width, height, layer=0):
    return {"kCGWindowOwnerPID": app.pid, "kCGWindowLayer": layer,
            "kCGWindowBounds": {"X": x, "Y": y, "Width": width, "Height": height}}


def test_gives_the_front_back_only_when_we_took_it(mac):
    assert not focus.give_back()  # nobody to give it to
    mac.front = mac.chrome
    focus.remember()
    assert not focus.give_back() and mac.chrome.raised == 0  # it is in front already
    mac.front = mac.us
    focus.remember()  # must not remember ourselves
    assert focus.give_back() and mac.chrome.raised == 1


def test_the_program_under_the_board_gets_the_front(mac):
    mac.front = mac.terminal
    focus.remember()
    mac.windows = [window(mac.us, 0, 0, 900, 900),  # our clear overlay
                   window(mac.terminal, 0, 0, 900, 24, layer=25),  # a menu bar
                   window(mac.terminal, 600, 0, 300, 300), window(mac.chrome, 0, 0, 900, 900)]
    mac.front = mac.us
    assert focus.give_back((300, 300))
    assert mac.chrome.raised == 1 and mac.terminal.raised == 0


def test_other_programs_are_only_passed_for_an_automatic_move(mac):
    mac.windows, mac.front = [window(mac.chrome, 0, 0, 900, 900)], mac.terminal
    assert not focus.give_back((300, 300)) and mac.chrome.raised == 0
    assert focus.give_back((300, 300), from_anyone=True) and mac.chrome.raised == 1
    mac.front = mac.chrome
    assert not focus.give_back((300, 300), from_anyone=True) and mac.chrome.raised == 1
