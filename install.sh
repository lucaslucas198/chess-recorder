#!/bin/bash
# Installs or updates Chess Recorder on a Mac: downloads the app, puts it in
# Applications, removes any other copy of the app and opens it. Saved games and
# settings stay. The app runs this file itself when it updates.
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

# A Mac gives its permissions to a signature. The download has none that lasts, because
# that costs money at Apple, so every update would have to ask for them again. This signs
# the app with a key made on this Mac, which never leaves it and is used for nothing else.
sign_here() {
  local home="$HOME/Library/Application Support/Chess Recorder/signing" word name keys
  keys="$home/keys.keychain-db"
  if [ ! -s "$home/done" ]; then
    rm -rf "$home"; mkdir -p "$home"; chmod 700 "$home"
    word=$(uuidgen); (umask 077; echo "$word" > "$home/word")
    printf '%s\n' '[req]' 'distinguished_name=who' 'x509_extensions=use' 'prompt=no' '[who]' \
      'CN=Chess Recorder on this Mac' '[use]' 'basicConstraints=critical,CA:false' \
      'keyUsage=critical,digitalSignature' 'extendedKeyUsage=critical,codeSigning' > "$home/plan"
    (umask 077; /usr/bin/openssl req -x509 -newkey rsa:2048 -nodes -days 7300 -config "$home/plan" \
      -keyout "$home/key.pem" -out "$home/name.pem" &&
      /usr/bin/openssl pkcs12 -export -inkey "$home/key.pem" -in "$home/name.pem" \
        -out "$home/both.p12" -passout "pass:$word") || return 1
    security create-keychain -p "$word" "$keys" &&
      security set-keychain-settings "$keys" &&
      security unlock-keychain -p "$word" "$keys" &&
      security import "$home/both.p12" -k "$keys" -P "$word" -T /usr/bin/codesign &&
      security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$word" "$keys" || return 1
    rm -f "$home/key.pem" "$home/both.p12" "$home/plan"
    echo yes > "$home/done"
  fi
  word=$(cat "$home/word")
  name=$(/usr/bin/openssl x509 -in "$home/name.pem" -noout -fingerprint -sha1 | cut -d= -f2 | tr -d :)
  # codesign only finds a key in the keychains this Mac searches, so ours joins them for a moment.
  local -a before=(); local one good=0
  while IFS= read -r one; do
    one=${one#*\"}; one=${one%\"*}
    [ "$one" = "$keys" ] || before+=("$one")
  done < <(security list-keychains -d user)
  [ ${#before[@]} -gt 0 ] || return 1  # never leave the Mac without its own
  security list-keychains -d user -s "${before[@]}" "$keys"
  security unlock-keychain -p "$word" "$keys" &&
    codesign --force --timestamp=none --sign "$name" "$1" &&
    codesign --verify --strict "$1" || good=1
  security list-keychains -d user -s "${before[@]}"
  return $good
}

main() {
  [ "$(uname)" = Darwin ] || { echo "This is for Macs. For Windows and Linux see the README."; exit 1; }
  if [ "$(sw_vers -productVersion | cut -d. -f1)" -lt 14 ]; then
    echo "Chess Recorder needs macOS 14 or newer."; exit 1
  fi
  # Asks the chip itself: a Terminal running under Rosetta would claim to be Intel.
  if [ "$(sysctl -n hw.optional.arm64 2>/dev/null || true)" != 1 ]; then
    echo "Chess Recorder needs a Mac with Apple silicon (M1 or newer)."; exit 1
  fi
  url="${CHESS_RECORDER_URL:-https://github.com/lucaslucas198/chess-recorder/releases/latest/download}/Chess-Recorder-Apple-Silicon.dmg"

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
  # Everything that can fail happens beside the old one, which stays until the new one is ready.
  new="$folder/.Chess Recorder.new"
  rm -rf "$new"
  ditto "$work/disk/Chess Recorder.app" "$new/Chess Recorder.app"
  if ! sign_here "$new/Chess Recorder.app" >/dev/null 2>"$work/why"; then
    echo "Your Mac will ask for the permissions again after each update. ($(tail -n 1 "$work/why"))"
    rm -rf "$new"  # a half-made signature would keep it from opening
    ditto "$work/disk/Chess Recorder.app" "$new/Chess Recorder.app"
  fi
  codesign --verify --deep --strict "$new/Chess Recorder.app"
  running=no
  if pkill -x "Chess Recorder"; then running=yes; sleep 1; fi
  if [ -e "$app" ]; then mv "$app" "$new/old.app"; fi  # if the Mac forbids this, nothing has changed
  mv "$new/Chess Recorder.app" "$app" || { mv "$new/old.app" "$app"; exit 1; }
  rm -rf "$new"
  remove_other_copies "$app" || true  # the new one is in place, whatever happens here
  if [ "${CHESS_RECORDER_OPEN:-yes}" = no ] && [ $running = no ]; then echo "Installed in $folder."; return; fi
  echo "Installed in $folder. Opening it…"
  open "$app"
}

main
