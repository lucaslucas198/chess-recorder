"""Where things are kept, and the settings file."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

INSTALLED = bool(getattr(sys, "frozen", False))  # the downloaded app, not the source folder
ROOT = Path(__file__).resolve().parent.parent


def _home() -> Path:
    """Folder for the user's own files. An installed app can't keep them inside itself."""
    if not INSTALLED:
        return ROOT
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Chess Recorder"
    return Path(os.environ.get("APPDATA") or Path.home() / ".local" / "share") / "Chess Recorder"


HOME = _home()
SETTINGS = HOME / "data" / "settings.json"
TEMPLATES = HOME / "data" / "learned.npz"
GAMES = HOME / "games"


def load(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def update(path: Path, **values) -> None:
    fresh = path.with_name(path.name + ".new")
    try:  # beside the old one first, so that a crash never leaves half a file
        path.parent.mkdir(parents=True, exist_ok=True)
        fresh.write_text(json.dumps({**load(path), **values}), encoding="utf-8")
        os.replace(fresh, path)
    except OSError:  # a full disk must not keep the app from working, or from closing
        pass
