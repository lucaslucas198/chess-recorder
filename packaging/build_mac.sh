#!/bin/bash
# Builds the Mac download. Usage: packaging/build_mac.sh NAME.dmg
# Needs requirements.txt, pyinstaller, pillow, and Stockfish in engine/ (init/setup.py).
set -euo pipefail
cd "$(dirname "$0")/.."

pyinstaller --noconfirm --log-level WARN packaging/mac.spec
app="dist/Chess Recorder.app"

# Stockfish goes in afterwards: PyInstaller rewrites programs, and that breaks this one.
stockfish=$(find engine -type f -perm +111 -name 'stockfish*' | head -1)
mkdir -p "$app/Contents/Resources/engine"
ditto "$stockfish" "$app/Contents/Resources/engine/stockfish"
codesign --force --sign - "$app"

rm -rf build/disk && mkdir -p build/disk
ditto "$app" "build/disk/Chess Recorder.app"
ln -s /Applications build/disk/Applications
hdiutil create -quiet -ov -volname "Chess Recorder" -srcfolder build/disk -format UDZO "$1"
ls -lh "$1"
