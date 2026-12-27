# Builds "Chess Recorder.app". Run from the project folder on a Mac, after init/setup.py's
# install_stockfish(): pyinstaller packaging/mac.spec
import re
import subprocess
from pathlib import Path

root = Path(SPECPATH).parent
version = re.search(r'__version__ = "(.+?)"', (root / "chess_recorder/__init__.py").read_text())[1]

# Stockfish ships for both kinds of Mac in one file. Keep the half this build needs.
stockfish = next(p for p in sorted((root / "engine").rglob("stockfish*"))
                 if p.is_file() and p.stat().st_mode & 0o111 and not p.suffix)
arch = subprocess.check_output(["uname", "-m"], text=True).strip()
small = root / "build" / "stockfish"
small.parent.mkdir(exist_ok=True)
if subprocess.run(["lipo", str(stockfish), "-thin", arch, "-output", str(small)]).returncode:
    small.write_bytes(stockfish.read_bytes())
small.chmod(0o755)

a = Analysis(
    [str(root / "packaging" / "start.py")],
    pathex=[str(root)],
    binaries=[(str(small), "engine")],
    datas=[(str(p), "chess_recorder") for p in (root / "chess_recorder").iterdir()
           if p.suffix in (".onnx", ".json")]
    + [(str(root / "LICENSE"), "licenses"), (str(root / "packaging" / "THIRD-PARTY.md"), "licenses")],
    hiddenimports=["pynput.mouse._darwin", "pynput.keyboard._darwin", "mss.darwin"],
    excludes=["tkinter", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtNetwork"],
)
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="Chess Recorder", console=False)
app = BUNDLE(
    COLLECT(exe, a.binaries, a.datas, name="Chess Recorder"),
    name="Chess Recorder.app",
    icon=str(root / "packaging" / "icon.png"),
    bundle_identifier="io.github.lucaslucas198.chess-recorder",
    version=version,
    info_plist={"LSMinimumSystemVersion": "14.0", "NSHighResolutionCapable": True},
)
