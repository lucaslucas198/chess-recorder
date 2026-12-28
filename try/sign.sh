#!/bin/bash
# Which signature keeps a Mac's permissions when the app changes? Runs on a throwaway test Mac.
ID=io.github.lucaslucas198.chess-recorder; W=$(mktemp -d); cp install.sh "$W/install.sh.src"; cd "$W"; sw_vers -productVersion
[ "$(uname -m)" = arm64 ] && K=Apple-Silicon || K=Intel
curl -fsSL -o a.dmg "https://github.com/lucaslucas198/chess-recorder/releases/latest/download/Chess-Recorder-$K.dmg"
hdiutil attach -quiet -nobrowse -readonly -mountpoint disk a.dmg; ditto "disk/Chess Recorder.app" base.app; hdiutil detach -quiet disk
A="/Applications/Chess Recorder.app"; DB="/Library/Application Support/com.apple.TCC/TCC.db"
sed '/^main() {/,$d' install.sh.src > fn.sh; . ./fn.sh; set +euo pipefail
security list-keychains -d user
sign() { case $1 in
  adhoc) codesign --force --sign - "$2";;
  ident) codesign --force --sign - -r="designated => identifier \"$ID\"" "$2";;
  cert) sign_here "$2"; echo "sign_here $?";; esac; }
look() { rm -f out.txt; open -W -n --stdout "$W/out.txt" --stderr "$W/err.txt" "$A" --args --self-test & p=$!; for i in $(seq 40); do kill -0 $p 2>/dev/null || break; sleep 1; done; kill $p 2>/dev/null; echo "   $1: $(grep -o 'may see.*' out.txt || tail -c 300 err.txt)"; }
for mode in adhoc ident cert; do
  echo "=== $mode"
  rm -rf "$A"; ditto base.app "$A"; time sign $mode "$A" || { echo "signing failed"; continue; }
  codesign --verify --strict "$A" && echo "   valid"; codesign -d -r- "$A" 2>&1 | grep designated
  R=$(codesign -d -r- "$A" 2>&1 | sed -n 's/^#* *designated => //p'); echo "$R" | csreq -r- -b req.bin; X=$(xxd -p req.bin | tr -d '\n')
  for s in kTCCServiceScreenCapture kTCCServiceAccessibility; do
    sudo sqlite3 "$DB" "DELETE FROM access WHERE service='$s' AND client='$ID'; INSERT INTO access (service,client,client_type,auth_value,auth_reason,auth_version,csreq,indirect_object_identifier_type,indirect_object_identifier,flags,last_modified) VALUES ('$s','$ID',0,2,4,1,X'$X',0,'UNUSED',0,strftime('%s','now'));" || echo "db failed"
  done
  sudo pkill tccd; sleep 2; look "version 1"
  /usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString 9.9" "$A/Contents/Info.plist"; echo changed > "$A/Contents/Resources/changed.txt"; sign $mode "$A"; sudo pkill tccd; sleep 1; look "version 2"
done
security list-keychains -d user
