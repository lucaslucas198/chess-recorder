from chess_recorder import glass


def test_no_glass_without_real_mac_windows(monkeypatch):
    """Asking the system for the window behind an offscreen one crashes."""
    called = []
    monkeypatch.setattr(glass, "MAC", True)
    monkeypatch.setattr(glass, "_put_behind", called.append)
    pane = glass.Pane()
    pane.show()
    assert not called
    pane.close()
