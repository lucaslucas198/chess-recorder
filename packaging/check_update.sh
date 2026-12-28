#!/bin/bash
# Lets the installed app update itself to a pretend version 99.0, on a test Mac.
# Usage: packaging/check_update.sh NAME.dmg (the download that is installed)
set -euo pipefail
app="/Applications/Chess Recorder.app"
home="$HOME/Library/Application Support/Chess Recorder"
work=$(mktemp -d)
version() { /usr/libexec/PlistBuddy -c "Print :CFBundleShortVersionString" "$app/Contents/Info.plist"; }
rule() { codesign -d -r- "$app" 2>/dev/null | sed -n 's/^#* *designated => //p'; }

mkdir -p "$work/new" "$home/data"
ditto "$app" "$work/new/Chess Recorder.app"
/usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString 99.0" "$work/new/Chess Recorder.app/Contents/Info.plist"
codesign --force --sign - "$work/new/Chess Recorder.app"
hdiutil create -quiet -volname Pretend -srcfolder "$work/new" -format UDZO "$work/$1"
python3 - "$work" "$1" <<'P'
import hashlib, json, pathlib, sys
work, name = pathlib.Path(sys.argv[1]), sys.argv[2]
(work / "latest").write_text(json.dumps({"tag_name": "v99.0", "assets": [{
    "name": name, "browser_download_url": (work / name).as_uri(),
    "digest": "sha256:" + hashlib.sha256((work / name).read_bytes()).hexdigest()}]}))
P
echo '{"welcomed": true}' > "$home/data/settings.json"
echo "before: $(version), $(rule)"; before=$(rule)
pkill -x "Chess Recorder" && sleep 2 || true
open --stderr "$work/said" --env "CHESS_RECORDER_LATEST=file://$work/latest" "$app"
for _ in $(seq 60); do [ -f "$home/update/$1" ] && break; sleep 1; done
ls -lR "$home/update" || true; pgrep -lx "Chess Recorder" || true; cat "$work/said" || true; sleep 3
screencapture -x "$HOME/before.png" || true
osascript -e 'tell application id "io.github.lucaslucas198.chess-recorder" to quit'; echo "osascript $?"
for i in 1 2 3 4 5 6; do sleep 1; date +%T; pgrep -lx "Chess Recorder" || echo closed; done
cat "$work/said"; cat "$home/data/settings.json"; ls -lR "$home/update"
if pgrep -x "Chess Recorder"; then sample "Chess Recorder" 1 2>/dev/null | head -60; screencapture -x "$HOME/after.png"; fi
for _ in $(seq 90); do [ "$(version 2>/dev/null)" = 99.0 ] && break; sleep 1; done
cat "$home/update/log.txt"
echo "after: $(version), $(rule)"
[ "$(version)" = 99.0 ]
[ "$(rule)" = "$before" ]  # or the Mac would ask for the permissions again
codesign --verify --deep --strict "$app"
! pgrep -x "Chess Recorder"  # it was closed, so it stays closed
"$app/Contents/MacOS/Chess Recorder" --self-test
