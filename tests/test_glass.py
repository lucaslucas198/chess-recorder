"""The glass must stay out of the way where there is no real Mac window."""
from chess_recorder import glass


def test_no_glass_without_a_real_mac_window(monkeypatch):
    asked = []
    monkeypatch.setattr(glass, "MAC", True)
    monkeypatch.setattr(glass, "_put_behind", asked.append)
    pane = glass.Pane()
    pane.show()
    assert not asked and not pane.property("glass")

    monkeypatch.setattr(glass.QGuiApplication, "platformName", lambda: "cocoa")
    pane.hide()
    pane.show()
    assert asked == [pane] and pane.property("glass")
    pane.close()
