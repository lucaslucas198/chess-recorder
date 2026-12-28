O=out-glass; mkdir -p $O
python try/web.py doc > $O/site.log 2>&1 & W=$!; sleep 2
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --use-mock-keychain --user-data-dir=$(mktemp -d) --no-first-run --no-default-browser-check --disable-sync --window-position=10,30 --window-size=680,660 --app=http://127.0.0.1:8123/ > $O/chrome.log 2>&1 & C=$!
for i in $(seq 60); do grep -q opened $O/site.log && break; sleep 1; done; sleep 4
python try/doc.py $O; kill $W $C; true
