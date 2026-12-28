#!/bin/bash
# Installs or updates Chess Recorder on a Mac: downloads the app, puts it in
# Applications and opens it. Nothing else is changed.
set -euo pipefail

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
  curl -fL --progress-bar -o "$work/app.dmg" "$url"
  hdiutil attach -quiet -nobrowse -readonly -mountpoint "$work/disk" "$work/app.dmg"

  folder=/Applications
  [ -w "$folder" ] || { folder="$HOME/Applications"; mkdir -p "$folder"; }
  app="$folder/Chess Recorder.app"
  pkill -x "Chess Recorder" && sleep 1 || true
  rm -rf "$app"
  ditto "$work/disk/Chess Recorder.app" "$app"
  echo "Installed in $folder. Opening it…"
  open "$app"
}

main
