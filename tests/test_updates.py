"""The app finds a newer version, checks what it downloaded and hands it to install.sh."""
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

import pytest

from chess_recorder import store, updates

PACKAGING = Path(__file__).resolve().parent.parent / "packaging"
for_macs = pytest.mark.skipif(os.name == "nt", reason="for Macs")


@pytest.fixture
def github(tmp_path, monkeypatch):
    """A pretend GitHub in a folder."""
    site = tmp_path / "github"
    site.mkdir()

    def curl(*options, timeout):
        source = Path(options[-1].replace("file://", ""))
        if not source.exists():
            return None
        if options[0] == "-o":
            github.downloads += 1
            Path(options[1]).write_bytes(source.read_bytes())
            return b""
        return source.read_bytes()

    def release(version, content=b"the app", digest=None, url=None):
        file = site / updates.FILE
        file.write_bytes(content)
        (site / "latest").write_text(json.dumps({"tag_name": version, "assets": [
            {"name": "Chess-Recorder-Other.dmg", "digest": "", "browser_download_url": ""},
            {"name": file.name, "browser_download_url": url or f"file://{file}",
             "digest": digest or "sha256:" + hashlib.sha256(content).hexdigest()}]}))

    github = type("GitHub", (), {"release": staticmethod(release), "downloads": 0})
    monkeypatch.setenv("CHESS_RECORDER_LATEST", f"file://{site / 'latest'}")
    monkeypatch.setattr(updates, "_curl", curl)
    monkeypatch.setattr(updates.Updates, "_wait_for_the_end", lambda self: None)
    monkeypatch.setattr(updates, "__version__", "1.9.0")
    monkeypatch.setattr(store, "HOME", tmp_path / "Application Support")
    monkeypatch.setattr(store, "SETTINGS", tmp_path / "settings.json")
    return github


def test_a_newer_version_is_fetched_once(github):
    update = updates.Updates()
    github.release("v1.10.0")
    update.check()
    update.check()
    assert update.ready == "1.10.0" and github.downloads == 1
    again = updates.Updates()  # the app was opened again before it was put in place
    again.check()
    assert again.ready == "1.10.0" and github.downloads == 1


@pytest.mark.parametrize("version", ("v1.9.0", "v1.8.9", "v1.9", "nightly", ""))
def test_nothing_happens_without_a_newer_version(github, version):
    update = updates.Updates()
    github.release(version)
    update.check()
    assert not update.ready and not github.downloads


@pytest.mark.parametrize("trouble", ({"digest": "sha256:0"}, {"digest": "none"},
                                     {"url": "https://example.com/app.dmg"}))
def test_a_wrong_download_is_never_used(github, trouble):
    update = updates.Updates()
    github.release("v2.0", **trouble)
    update.check()
    assert not update.ready
    assert not any(update.folder.glob("*"))


def test_no_internet_is_no_trouble(github):
    update = updates.Updates()
    update.check()
    assert not update.ready


def test_only_the_real_page_is_trusted(monkeypatch):
    monkeypatch.delenv("CHESS_RECORDER_LATEST", raising=False)
    assert updates.Updates()._pages == updates.PAGE


@pytest.fixture
def closing(tmp_path):
    """Runs the helper beside a pretend app, and tells what it did when that app was gone."""
    app, folder = tmp_path / "The App.app", tmp_path / "Application Support" / "update"
    app.mkdir()
    folder.mkdir(parents=True)
    script = tmp_path / "install.sh"
    script.write_text('echo "open $CHESS_RECORDER_OPEN" >> "$(dirname "$0")/ran"; echo said')

    def run(meanwhile=lambda: None, force=False):
        pretend = subprocess.Popen(["sleep", "60"])
        helper = subprocess.Popen(["/bin/bash", "-c", updates.HELPER, "update", str(pretend.pid),
                                   str(folder), str(script), str(app)])
        time.sleep(0.5)
        assert helper.poll() is None and not (tmp_path / "ran").exists()  # not while it is open
        meanwhile()
        pretend.kill() if force else pretend.terminate()
        pretend.wait()
        helper.wait(5)
        ran = tmp_path / "ran"
        done = ran.read_text().split("\n")[:-1] if ran.exists() else []
        ran.unlink(missing_ok=True)
        return done

    (folder / "version").write_text("2.0\n")
    return type("Closing", (), {"run": staticmethod(run), "folder": folder, "app": app})


@for_macs
@pytest.mark.parametrize("force", (False, True))
def test_it_is_put_in_place_however_the_app_closes(closing, force):
    assert closing.run(force=force) == ["open no"]
    assert (closing.folder / "log.txt").read_text() == "said\n"
    assert not (closing.folder / "busy").exists()


@for_macs
def test_it_opens_again_only_when_asked(closing):
    update = updates.Updates()
    update.folder = closing.folder
    update.open_again()  # nothing is ready
    assert closing.run() == ["open no"]
    update.ready = "2.0"
    assert closing.run(update.open_again) == ["open yes"]
    assert closing.run() == ["open no"]


@for_macs
def test_it_leaves_an_app_alone_that_was_replaced_meanwhile(closing):
    def replace():
        closing.app.rename(closing.app.with_suffix(".old"))
        closing.app.mkdir()

    assert closing.run(replace) == []


@for_macs
def test_two_helpers_never_work_at_once(closing):
    (closing.folder / "busy").write_text(str(os.getpid()))
    assert closing.run() == []
    (closing.folder / "busy").write_text("999999999")  # left behind by a Mac that was switched off
    assert closing.run() == ["open no"]


@for_macs
def test_it_gives_up_after_two_tries(github, closing):
    github.release("v2.0")
    for ready in ("2.0", "2.0", ""):
        update = updates.Updates()
        update.check()
        assert update.ready == ready
        closing.run()
    github.release("v2.1")
    update.check()
    assert update.ready == "2.1"  # the next version gets its own chance


def test_only_one_helper_waits(monkeypatch):
    started = []
    monkeypatch.setattr(updates, "WINDOWS", False)
    monkeypatch.setenv("_PYI_ARCHIVE_FILE", "/old")
    monkeypatch.setattr(updates.subprocess, "Popen", lambda *a, **k: started.append((a[0], k)))
    update = updates.Updates()
    update._wait_for_the_end()
    update._wait_for_the_end()
    (command, options), = started
    assert command[4] == str(os.getpid()) and command[6].endswith("Resources/install.sh")
    assert options["start_new_session"] and options["env"]["CHESS_RECORDER_URL"].startswith("file://")
    assert "_PYI_ARCHIVE_FILE" not in options["env"]


def test_the_helper_on_windows(monkeypatch, tmp_path):
    started = []
    monkeypatch.setenv("_PYI_ARCHIVE_FILE", "old")
    monkeypatch.setattr(updates, "WINDOWS", True)
    monkeypatch.setattr(updates.sys, "_MEIPASS", str(PACKAGING), raising=False)
    monkeypatch.setattr(store, "HOME", tmp_path)
    monkeypatch.setattr(updates.subprocess, "Popen", lambda *a, **k: started.append((a[0], k)))
    update = updates.Updates()
    update._wait_for_the_end()
    update._wait_for_the_end()
    (command, options), = started
    script = command[command.index("-File") + 1]
    assert Path(script).parent == tmp_path and Path(script).exists()  # not the one it replaces
    assert command[command.index("-File") + 2:] == [
        str(os.getpid()), str(update.folder), updates.sys.executable, str(update.folder / updates.FILE)]
    assert "_PYI_ARCHIVE_FILE" not in options["env"]


@pytest.fixture
def closing_on_windows(tmp_path):
    """Runs update.ps1 beside a pretend app, with a pretend setup."""
    folder = tmp_path / "J\u00f3zef's update"
    folder.mkdir()
    app, setup, ran = tmp_path / "app.exe", tmp_path / "setup.cmd", tmp_path / "ran"
    app.write_bytes(b"old")
    setup.write_text(f'@echo ran >> "{ran}"\r\n')
    (folder / "version").write_text("2.0\n")

    def run(meanwhile=lambda: None):
        pretend = subprocess.Popen(["ping", "-n", "60", "127.0.0.1"], stdout=subprocess.DEVNULL)
        helper = subprocess.Popen([
            "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
            str(PACKAGING / "update.ps1"), str(pretend.pid), str(folder), str(app), str(setup)])
        time.sleep(4)
        assert helper.poll() is None and not ran.exists()  # not while it is open
        meanwhile()
        pretend.kill()
        helper.wait(30)
        done = ran.exists()
        ran.unlink(missing_ok=True)
        return done

    return type("Closing", (), {"run": staticmethod(run), "folder": folder, "app": app})


@pytest.mark.skipif(os.name != "nt", reason="for Windows")
def test_windows_puts_it_in_place(closing_on_windows):
    this = closing_on_windows
    assert this.run()
    assert (this.folder / "tries").read_text().split() == ["2.0"]
    assert not (this.folder / "busy").exists()
    assert not this.run(lambda: this.app.write_bytes(b"someone else's"))
    (this.folder / "busy").write_text(str(os.getpid()))
    assert not this.run()  # two never work at once
