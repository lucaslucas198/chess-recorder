import json

import pytest

from chess_recorder import permissions, store
from chess_recorder.app import STYLE
from chess_recorder.welcome import Welcome


@pytest.fixture
def mac(monkeypatch):
    class Mac:
        screen = mouse = False
        asked = []
        restarted = 0

    Mac.asked = []

    def check(name):
        def allowed(ask=False):
            if ask:
                Mac.asked.append(name)
            return getattr(Mac, name)
        return allowed

    def restart():
        Mac.restarted += 1

    monkeypatch.setattr(permissions, "can_see_screen", check("screen"))
    monkeypatch.setattr(permissions, "can_use_mouse", check("mouse"))
    monkeypatch.setattr(permissions, "restart", restart)
    monkeypatch.setattr(permissions, "INSTALLED", True)
    return Mac


def test_asks_for_one_thing_after_the_other(mac):
    started = []
    window = Welcome(lambda: started.append(1), STYLE)
    window.check()
    window._ask_next(), window._ask_next()
    assert mac.asked == ["screen"] and "restart" in window.go.text()
    mac.screen = True
    window.check()
    assert mac.asked == ["screen", "mouse"] and window.go.text() == "Continue"
    assert not window.screen_step.button.isEnabled() and window.mouse_step.button.isEnabled()
    window._go()  # the mouse can be skipped
    assert started == [1] and mac.restarted == 0


def test_restarts_when_the_screen_is_still_closed(mac):
    window = Welcome(lambda: pytest.fail("must not start"), STYLE)
    window.check()
    window._go()
    assert mac.restarted == 1


def test_an_update_clears_only_what_stopped_working(mac, monkeypatch):
    ran = []
    monkeypatch.setattr(permissions.subprocess, "run", lambda command, **_: ran.append(command))
    monkeypatch.setattr(permissions, "MAC", True)
    mac.mouse = True
    permissions.forget_old_version()
    assert ran == [["tccutil", "reset", "ScreenCapture", permissions.APP_ID]]
    monkeypatch.setattr(permissions, "INSTALLED", False)  # never Terminal's own permissions
    permissions.forget_old_version()
    assert len(ran) == 1


def test_settings_keep_what_others_wrote(tmp_path):
    path = tmp_path / "deep" / "settings.json"
    store.update(path, welcomed=True)
    store.update(path, elo=1500)
    assert json.loads(path.read_text()) == {"welcomed": True, "elo": 1500}
    path.write_text("nonsense")
    assert store.load(path) == {}
