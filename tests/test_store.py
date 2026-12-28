"""The settings survive a crash, and trouble with the disk stops nothing."""
from chess_recorder import store


def test_settings_are_kept_together(tmp_path):
    path = tmp_path / "data" / "settings.json"
    store.update(path, elo=1500)
    store.update(path, pace=0.3)
    assert store.load(path) == {"elo": 1500, "pace": 0.3}
    assert [file.name for file in path.parent.iterdir()] == ["settings.json"]


def test_a_failing_disk_keeps_the_old_settings(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    store.update(path, elo=1500)

    def full(*_):
        raise OSError("No space left on device")

    monkeypatch.setattr(store.os, "replace", full)
    store.update(path, elo=900)
    assert store.load(path) == {"elo": 1500}
