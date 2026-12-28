#!/bin/bash
# Lets the installed app update itself to a pretend version 99.0, on a test Mac.
# Usage: packaging/check_update.sh
set -euo pipefail
file=Chess-Recorder-Apple-Silicon.dmg
app="/Applications/Chess Recorder.app"
home="$HOME/Library/Application Support/Chess Recorder"
work=$(mktemp -d)
version() { /usr/libexec/PlistBuddy -c "Print :CFBundleShortVersionString" "$app/Contents/Info.plist"; }
rule() { codesign -d -r- "$app" 2>/dev/null | sed -n 's/^#* *designated => //p'; }

mkdir -p "$work/new" "$home/data"
ditto "$app" "$work/new/Chess Recorder.app"
/usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString 99.0" "$work/new/Chess Recorder.app/Contents/Info.plist"
codesign --force --sign - "$work/new/Chess Recorder.app"
hdiutil create -quiet -volname Pretend -srcfolder "$work/new" -format UDZO "$work/$file"
python3 - "$work" "$file" <<'P'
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
for _ in $(seq 60); do [ -f "$home/update/version" ] && break; sleep 1; done
ls -lR "$home/update" || true; pgrep -lx "Chess Recorder" || true; cat "$work/said" || true; sleep 3
# Qt answers "canceled" to the Mac and then closes by itself, so only what happens counts.
osascript -e 'tell application id "io.github.lucaslucas198.chess-recorder" to quit' || true
for _ in $(seq 10); do pgrep -x "Chess Recorder" >/dev/null || break; sleep 1; done
if pgrep -x "Chess Recorder"; then echo "It didn't close:"; sample "Chess Recorder" 1 | head -80 || true; cat "$work/said"; exit 1; fi
for _ in $(seq 90); do [ "$(version 2>/dev/null)" = 99.0 ] && break; sleep 1; done
ls -l "$home/update"; cat "$home/update/log.txt" || true
echo "after: $(version), $(rule)"
[ "$(version)" = 99.0 ]
[ "$(rule)" = "$before" ]  # or the Mac would ask for the permissions again
codesign --verify --deep --strict "$app"
! pgrep -x "Chess Recorder"  # it was closed, so it stays closed
"$app/Contents/MacOS/Chess Recorder" --self-test
