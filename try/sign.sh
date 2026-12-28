#!/bin/bash
# Which signature keeps a Mac's permissions when the app changes? Runs on a throwaway test Mac.
ID=io.github.lucaslucas198.chess-recorder; W=$(mktemp -d); cd "$W"; sw_vers -productVersion
[ "$(uname -m)" = arm64 ] && K=Apple-Silicon || K=Intel
curl -fsSL -o a.dmg "https://github.com/lucaslucas198/chess-recorder/releases/latest/download/Chess-Recorder-$K.dmg"
hdiutil attach -quiet -nobrowse -readonly -mountpoint disk a.dmg; ditto "disk/Chess Recorder.app" base.app; hdiutil detach -quiet disk
A="/Applications/Chess Recorder.app"; DB="/Library/Application Support/com.apple.TCC/TCC.db"
# --- a certificate made here, in its own keychain
mkdir key; P=$(uuidgen)
cat > key/c.cnf <<C
[req]
distinguished_name=d
x509_extensions=x
prompt=no
[d]
CN=Chess Recorder on this Mac
[x]
basicConstraints=critical,CA:false
keyUsage=critical,digitalSignature
extendedKeyUsage=critical,codeSigning
C
/usr/bin/openssl version
/usr/bin/openssl req -x509 -newkey rsa:2048 -nodes -days 7300 -config key/c.cnf -keyout key/k.pem -out key/c.pem 2>/dev/null; echo "cert $?"
/usr/bin/openssl pkcs12 -export -inkey key/k.pem -in key/c.pem -out key/c.p12 -passout "pass:$P"; echo "p12 $?"
KC="$W/key/sign.keychain-db"
security create-keychain -p "$P" "$KC"; security set-keychain-settings "$KC"; security unlock-keychain -p "$P" "$KC"
security import key/c.p12 -k "$KC" -P "$P" -T /usr/bin/codesign; echo "import $?"
security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$P" "$KC" >/dev/null; echo "partition $?"
H=$(/usr/bin/openssl x509 -in key/c.pem -noout -fingerprint -sha1 | cut -d= -f2 | tr -d :); echo "hash $H"
security find-identity -p codesigning "$KC"; echo "search list:"; security list-keychains -d user
sign() { case $1 in
  adhoc) codesign --force --sign - "$2";;
  ident) codesign --force --sign - -r="designated => identifier \"$ID\"" "$2";;
  cert) codesign --force --keychain "$KC" --sign "$H" --timestamp=none "$2";; esac; }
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
security delete-keychain "$KC"
