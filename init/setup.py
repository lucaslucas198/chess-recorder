"""First-time setup: private Python environment, packages and Stockfish.

Safe to run again; finished steps are skipped. Uses only the standard library.
"""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import venv
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENV = ROOT / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
MARKER = VENV / "requirements.installed"
ENGINE = ROOT / "engine"
RELEASES = "https://github.com/official-stockfish/Stockfish/releases/latest/download/"


def install_packages() -> None:
    wanted = (ROOT / "requirements.txt").read_text()
    if PYTHON.exists() and MARKER.exists() and MARKER.read_text() == wanted:
        return
    print("Installing Python packages (one time, a few hundred MB)…", flush=True)
    venv.create(VENV, with_pip=True)
    subprocess.run(
        [str(PYTHON), "-m", "pip", "install", "--disable-pip-version-check", "-q",
         "-r", str(ROOT / "requirements.txt")],
        check=True,
    )
    MARKER.write_text(wanted)


def stockfish_asset() -> str:
    arm = platform.machine().lower() in ("arm64", "aarch64")
    if sys.platform == "darwin":
        return "stockfish-macos-universal.tar.gz"
    cpu = "arm64" if arm else "x86-64"
    if os.name == "nt":
        return f"stockfish-windows-{cpu}-universal.zip"
    return f"stockfish-linux-{cpu}-universal.tar.gz"


def install_stockfish() -> None:
    if shutil.which("stockfish") or ENGINE.exists():
        return
    asset = stockfish_asset()
    print(f"Downloading Stockfish ({asset})…", flush=True)
    partial = ROOT / "engine.partial"
    shutil.rmtree(partial, ignore_errors=True)
    partial.mkdir()
    archive = partial / asset
    # curl uses the system's certificates; Python from python.org on a Mac may have none.
    if shutil.which("curl"):
        subprocess.run(["curl", "-fL", "-sS", "-o", str(archive), RELEASES + asset], check=True)
    else:
        urllib.request.urlretrieve(RELEASES + asset, archive)
    if asset.endswith(".zip"):
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(partial)
    else:
        with tarfile.open(archive) as bundle:
            if hasattr(tarfile, "data_filter"):
                bundle.extractall(partial, filter="data")
            else:
                bundle.extractall(partial)
    archive.unlink()
    partial.rename(ENGINE)


def main() -> None:
    if sys.version_info < (3, 9):
        sys.exit("Chess Recorder needs Python 3.9 or newer.")
    install_packages()
    try:
        install_stockfish()
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"Could not download Stockfish ({error}). Recording still works. For "
              "suggestions, install it from https://stockfishchess.org/download/ and "
              "press “Choose Stockfish…”.")


if __name__ == "__main__":
    main()
