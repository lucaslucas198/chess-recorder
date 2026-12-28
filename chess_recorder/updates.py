"""Keeps the installed Mac app up to date.

Asks GitHub for the newest version, downloads it in the background and checks it. It is
put in place by the same install.sh that people paste into Terminal, once the app closes.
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
from .permissions import MAC

PAGE = "https://github.com/lucaslucas198/chess-recorder/"
LATEST = "https://api.github.com/repos/lucaslucas198/chess-recorder/releases/latest"
FIRST, EVERY = 5, 6 * 3600  # seconds until it asks, and then between two times
TRIES = 2  # an update that can't be put in place must not be tried for ever


def number(version: str) -> Tuple[int, ...]:
    """1.10.0 is newer than 1.9.0. Empty for anything that isn't a plain version."""
    found = re.fullmatch(r"v?(\d+(?:\.\d+)*)", version or "")
    return tuple(int(part) for part in found[1].split(".")) if found else ()


def _curl(*options: str, timeout: int) -> Optional[bytes]:
    """The Mac's own program, because it knows the Mac's certificates."""
    try:
        done = subprocess.run(["/usr/bin/curl", "-fsSL", "-m", str(timeout), *options],
                              capture_output=True, timeout=timeout + 10)
        return done.stdout if done.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def _digest(path: Path) -> str:
    total = hashlib.sha256()
    with path.open("rb") as file:
        for part in iter(lambda: file.read(1 << 20), b""):
            total.update(part)
    return f"sha256:{total.hexdigest()}"


def _kind() -> str:
    try:  # asks the chip, as install.sh does
        chip = subprocess.run(["/usr/sbin/sysctl", "-n", "hw.optional.arm64"],
                              capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        chip = ""
    return "Apple-Silicon" if chip == "1" else "Intel"


class Updates:
    def __init__(self) -> None:
        self.ready = ""  # the version that waits to be put in place
        self.reopen = False
        self.folder = store.HOME / "update"
        # A test can point it at a pretend release.
        self._latest = os.environ.get("CHESS_RECORDER_LATEST", LATEST)
        self._pages = PAGE if self._latest == LATEST else "file://"
        self._over = threading.Event()

    def start(self) -> None:
        if MAC and store.INSTALLED:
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
        name = f"Chess-Recorder-{_kind()}.dmg"
        file = next((a for a in release.get("assets", []) if a.get("name") == name), None)
        digest = str((file or {}).get("digest") or "")
        url = str((file or {}).get("browser_download_url") or "")
        if not (url.startswith(self._pages) and digest.startswith("sha256:")):
            return
        target = self.folder / name
        if not (target.exists() and _digest(target) == digest):
            shutil.rmtree(self.folder, ignore_errors=True)
            self.folder.mkdir(parents=True)
            part = self.folder / "part"
            if _curl("-o", str(part), url, timeout=1800) is None or _digest(part) != digest:
                part.unlink(missing_ok=True)
                return
            part.rename(target)
        self.ready = version

    @staticmethod
    def _tries(version: str) -> int:
        tried = store.load(store.SETTINGS).get("update_tried")
        return tried[1] if isinstance(tried, list) and tried[:1] == [version] else 0

    def finish(self) -> None:
        """The app closes. Put the new version in place, and open it if that was asked for."""
        print("finish", repr(self.ready), file=sys.stderr, flush=True)
        self._over.set()
        if not self.ready:
            return
        store.update(store.SETTINGS, update_tried=[self.ready, self._tries(self.ready) + 1])
        script = Path(sys.executable).resolve().parents[1] / "Resources" / "install.sh"
        with (self.folder / "log.txt").open("wb") as log:
            subprocess.Popen(
                ["/bin/bash", str(script)], stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                start_new_session=True, cwd="/",
                env={**os.environ, "CHESS_RECORDER_URL": self.folder.as_uri(),
                     "CHESS_RECORDER_OPEN": "yes" if self.reopen else "no"})
        self.ready = ""
