#!/bin/bash
# Installs or updates Chess Recorder on a Mac: downloads the app, puts it in
# Applications, removes any other copy of the app and opens it. Saved games and
# settings stay.
set -euo pipefail

# So that an old one can't be opened by mistake. Only apps with our own identifier go.
remove_other_copies() {
  local id=io.github.lucaslucas198.chess-recorder disk other
  disk=$(/usr/bin/stat -f %d "$1") || return 0
  {
    ls -d /Applications/*.app "$HOME/Applications"/*.app 2>/dev/null || true
    mdfind "kMDItemCFBundleIdentifier == '$id'" 2>/dev/null || true  # anywhere else
  } | sort -u | while IFS= read -r other; do
    [[ "$other" == *.app && "$other" != /Volumes/* ]] && [ ! "$other" -ef "$1" ] || continue
    # Other disks and backups stay, also when a link leads there.
    [ "$(/usr/bin/stat -f %d "$other" 2>/dev/null)" = "$disk" ] || continue
    [ "$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$other/Contents/Info.plist" 2>/dev/null)" = "$id" ] || continue
    if rm -rf "$other"; then echo "Removed another copy: $other"; else echo "Couldn't remove $other"; fi
  done
}

main() {
  [ "$(uname)" = Darwin ] || { echo "This is for Macs. For Windows and Linux see the README."; exit 1; }
  if [ "$(sw_vers -productVersion | cut -d. -f1)" -lt 14 ]; then
    echo "Chess Recorder needs macOS 14 or newer."; exit 1
  fi
  # Asks the chip itself: a Terminal running under Rosetta would claim to be Intel.
  if [ "$(sysctl -n hw.optional.arm64 2>/dev/null || true)" = 1 ]; then kind=Apple-Silicon; else kind=Intel; fi
  url="${CHESS_RECORDER_URL:-https://github.com/lucaslucas198/chess-recorder/releases/latest/download}/Chess-Recorder-$kind.dmg"

  work=$(mktemp -d)
  trap 'hdiutil detach -quiet "$work/disk" 2>/dev/null || true; rm -rf "$work"' EXIT
  printf '\n  \033[1;34m⌜   ⌝\033[0m\n  \033[1;34m  \033[0;1m♞  \033[0m   \033[1mChess Recorder\033[0m\n  \033[1;34m⌞   ⌟\033[0m\n\n'
  echo "Downloading…"
  curl -fL --progress-bar -o "$work/app.dmg" "$url" ||
    { echo "The download failed. Check your internet and run the same line again."; exit 1; }
  hdiutil attach -quiet -nobrowse -readonly -mountpoint "$work/disk" "$work/app.dmg"

  folder=/Applications
  [ -w "$folder" ] || { folder="$HOME/Applications"; mkdir -p "$folder"; }
  app="$folder/Chess Recorder.app"
  pkill -x "Chess Recorder" && sleep 1 || true
  rm -rf "$app"
  ditto "$work/disk/Chess Recorder.app" "$app"
  remove_other_copies "$app" || true  # the new one is in place, whatever happens here
  echo "Installed in $folder. Opening it…"
  open "$app"
}

main
