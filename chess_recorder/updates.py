"""Keeps the installed app up to date.

Asks GitHub for the newest version, downloads it in the background and checks it. A helper
beside the app waits until it is gone, however it was closed, and puts the new version in place:
on a Mac with the same install.sh that people paste into Terminal, on Windows by running the
new version's own setup (packaging/update.ps1).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Optional, Tuple

from . import __version__, store
from .permissions import MAC, WINDOWS

PAGE = "https://github.com/lucaslucas198/chess-recorder/"
LATEST = "https://api.github.com/repos/lucaslucas198/chess-recorder/releases/latest"
FIRST, EVERY = 5, 6 * 3600  # seconds until it asks, and then between two times
FILE = "Chess-Recorder-Windows.exe" if WINDOWS else "Chess-Recorder-Apple-Silicon.dmg"
SYSTEM = Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32"
CURL = str(SYSTEM / "curl.exe") if WINDOWS else "/usr/bin/curl"
HIDDEN = {"creationflags": 0x08000000} if WINDOWS else {}  # or a black window flashes up
TRIES = 2  # an update that can't be put in place must not be tried for ever


# Runs on its own, so it also works when the app crashes or is forced to quit.
HELPER = """
pid=$1 folder=$2 script=$3 app=$4
was=$(ls -di "$app")
while kill -0 "$pid" 2>/dev/null; do sleep 0.3; done
cd "$folder" && [ -f version ] || exit 0
[ "$(ls -di "$app")" = "$was" ] || exit 0  # someone else has replaced the app meanwhile
[ -f busy ] && kill -0 "$(cat busy)" 2>/dev/null && exit 0
echo $$ > busy
cat version >> tries
open=no; [ -f reopen ] && open=yes; rm -f reopen
CHESS_RECORDER_OPEN=$open /bin/bash "$script" > log.txt 2>&1
rm -f busy
"""


def number(version: str) -> Tuple[int, ...]:
    """1.10.0 is newer than 1.9.0. Empty for anything that isn't a plain version."""
    found = re.fullmatch(r"v?(\d+(?:\.\d+)*)", version or "")
    return tuple(int(part) for part in found[1].split(".")) if found else ()


def _curl(*options: str, timeout: int) -> Optional[bytes]:
    """The system's own program, because it knows the system's certificates."""
    try:
        done = subprocess.run([CURL, "-fsSL", "-m", str(timeout), *options], capture_output=True,
                              stdin=subprocess.DEVNULL, timeout=timeout + 10, **HIDDEN)
        return done.stdout if done.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def _digest(path: Path) -> str:
    total = hashlib.sha256()
    with path.open("rb") as file:
        for part in iter(lambda: file.read(1 << 20), b""):
            total.update(part)
    return f"sha256:{total.hexdigest()}"


class Updates:
    def __init__(self) -> None:
        self.ready = ""  # the version that waits to be put in place
        self._waiting = False  # the helper runs
        self.folder = store.HOME / "update"
        # A test can point it at a pretend release.
        self._latest = os.environ.get("CHESS_RECORDER_LATEST", LATEST)
        self._pages = PAGE if self._latest == LATEST else "file://"
        self._over = threading.Event()

    def start(self) -> None:
        if (MAC or WINDOWS) and store.INSTALLED:
            threading.Thread(target=self._work, daemon=True).start()

    def _work(self) -> None:
        wait = FIRST
        while not self._over.wait(wait):
            wait = EVERY
            try:
                self.check()
            except Exception:  # no internet, or an odd answer: there is a next time
                pass

    def check(self) -> None:
        """Download a newer version, if there is one and it isn't here yet."""
        answer = _curl(self._latest, timeout=20)
        release = json.loads(answer) if answer else {}
        version = str(release.get("tag_name", "")).lstrip("v")
        if not release or number(version) <= number(__version__):
            if release and not self.ready:
                shutil.rmtree(self.folder, ignore_errors=True)  # what is left of the last one
            return
        if version == self.ready or self._tries(version) >= TRIES:
            return
        file = next((a for a in release.get("assets", []) if a.get("name") == FILE), None)
        digest = str((file or {}).get("digest") or "")
        url = str((file or {}).get("browser_download_url") or "")
        if not (url.startswith(self._pages) and digest.startswith("sha256:")):
            return
        target = self.folder / FILE
        if not (target.exists() and _digest(target) == digest):
            shutil.rmtree(self.folder, ignore_errors=True)
            self.folder.mkdir(parents=True)
            part = self.folder / "part"
            if _curl("-o", str(part), url, timeout=1800) is None or _digest(part) != digest:
                part.unlink(missing_ok=True)
                return
            part.rename(target)
        (self.folder / "version").write_text(version + "\n")
        self._wait_for_the_end()
        self.ready = version

    def _tries(self, version: str) -> int:
        try:
            return (self.folder / "tries").read_text().split().count(version)
        except OSError:
            return 0

    def _wait_for_the_end(self) -> None:
        if self._waiting:
            return  # it takes whatever version is there in the end
        self._waiting = True
        # The new version must not take the inner values of this one for its own.
        clean = {name: value for name, value in os.environ.items() if not name.startswith("_PYI")}
        if WINDOWS:
            inside = Path(getattr(sys, "_MEIPASS", ""))
            script = store.HOME / "update.ps1"  # the one in the app is about to be replaced
            shutil.copyfile(inside / "update.ps1", script)
            subprocess.Popen(
                [str(SYSTEM / "WindowsPowerShell" / "v1.0" / "powershell.exe"), "-NoProfile",
                 "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script),
                 str(os.getpid()), str(self.folder), sys.executable, str(self.folder / FILE)],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                cwd=str(store.HOME), env=clean, **HIDDEN)
            return
        contents = Path(sys.executable).resolve().parents[1]
        subprocess.Popen(
            ["/bin/bash", "-c", HELPER, "update", str(os.getpid()), str(self.folder),
             str(contents / "Resources" / "install.sh"), str(contents.parent)],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True, cwd="/",
            env={**clean, "CHESS_RECORDER_URL": self.folder.as_uri()})

    def open_again(self) -> None:
        """The app closes to be updated, and should come back."""
        try:
            if self.ready:
                (self.folder / "reopen").touch()
        except OSError:  # the folder is gone: then it just closes
            pass

    def stop(self) -> None:
        self._over.set()
