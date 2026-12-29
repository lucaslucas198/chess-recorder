# Used by packaging/build_windows.ps1.
import re
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)

root = Path(SPECPATH).parent
version = re.search(r'__version__ = "(.+?)"', (root / "chess_recorder/__init__.py").read_text("utf-8"))[1]
numbers = tuple(([int(part) for part in version.split(".")] + [0] * 4)[:4])
about = VSVersionInfo(
    ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
    kids=[StringFileInfo([StringTable("040904B0", [
              StringStruct("FileDescription", "Chess Recorder"), StringStruct("FileVersion", version),
              StringStruct("ProductName", "Chess Recorder"), StringStruct("ProductVersion", version)])]),
          VarFileInfo([VarStruct("Translation", [1033, 1200])])])

a = Analysis(
    [str(root / "packaging" / "start.py")],
    pathex=[str(root)],
    datas=[(str(p), "chess_recorder") for p in (root / "chess_recorder").iterdir()
           if p.suffix in (".onnx", ".json")]
    + [(str(root / "LICENSE"), "licenses"), (str(root / "packaging" / "THIRD-PARTY.md"), "licenses"),
       (str(root / "packaging" / "update.ps1"), ".")],
    hiddenimports=["pynput.mouse._win32", "pynput.keyboard._win32", "mss.windows"],
    excludes=["tkinter", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtNetwork"],
)
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="Chess Recorder", console=False,
          icon=str(root / "packaging" / "icon.ico"), version=about, upx=False)
COLLECT(exe, a.binaries, a.datas, name="Chess Recorder", upx=False)
