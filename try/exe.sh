O=out; mkdir -p $O; python try/web.py > $O/site.log 2>&1 & W=$!; sleep 2
"/c/Program Files/Google/Chrome/Application/chrome.exe" --user-data-dir=$(mktemp -d) --no-first-run --no-default-browser-check --disable-sync --window-position=10,30 --window-size=680,660 --app=http://127.0.0.1:8123/ > $O/chrome.log 2>&1 &
for i in $(seq 60); do grep -q opened $O/site.log && break; sleep 1; done; sleep 4
python try/exe.py > $O/app.log 2>&1; kill $W; cat $O/site.log $O/app.log | sort -s -k1,1 | cut -c1-200 | grep -v landed
[ $(grep -c "SITE move" $O/site.log) -ge 8 ]
