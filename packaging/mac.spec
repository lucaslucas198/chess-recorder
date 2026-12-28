# Used by packaging/build_mac.sh.
import re
from pathlib import Path

root = Path(SPECPATH).parent
version = re.search(r'__version__ = "(.+?)"', (root / "chess_recorder/__init__.py").read_text())[1]

a = Analysis(
    [str(root / "packaging" / "start.py")],
    pathex=[str(root)],
    datas=[(str(p), "chess_recorder") for p in (root / "chess_recorder").iterdir()
           if p.suffix in (".onnx", ".json")]
    + [(str(root / "LICENSE"), "licenses"), (str(root / "packaging" / "THIRD-PARTY.md"), "licenses"),
       (str(root / "install.sh"), ".")],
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
