import os
import sys
import types

from chess_recorder import focus


class App:
    def __init__(self, pid):
        self.pid, self.raised = pid, 0

    def processIdentifier(self):  # noqa: N802
        return self.pid

    def activateWithOptions_(self, _options):  # noqa: N802
        self.raised += 1


def test_gives_the_front_back_only_when_we_took_it(monkeypatch):
    browser, us = App(1), App(os.getpid())
    front = [browser]
    workspace = types.SimpleNamespace(frontmostApplication=lambda: front[0])
    kit = types.SimpleNamespace(NSWorkspace=types.SimpleNamespace(sharedWorkspace=lambda: workspace))
    monkeypatch.setitem(sys.modules, "AppKit", kit)
    monkeypatch.setattr(focus, "MAC", True)
    monkeypatch.setattr(focus, "_previous", None)
    assert not focus.give_back()
    focus.remember()
    assert not focus.give_back() and browser.raised == 0  # it is in front already
    front[0] = us
    focus.remember()  # must not remember ourselves
    assert focus.give_back() and browser.raised == 1
