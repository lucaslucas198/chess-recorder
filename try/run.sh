# Plays a game in a real browser with the app. Usage: run.sh OUT PYTHON [black]
O=${1:-out}; PY=${2:-python}; mkdir -p $O
$PY try/web.py $3 > $O/site.log 2>&1 & W=$!; sleep 2
FLAGS="--user-data-dir=$(mktemp -d) --no-first-run --no-default-browser-check --disable-sync --window-position=10,30 --window-size=680,660 --app=http://127.0.0.1:8123/"
if [ "$(uname)" = Darwin ]; then open -na "Google Chrome" --args $FLAGS
else /opt/pw-browsers/chromium --no-sandbox $FLAGS >/dev/null 2>&1 & C=$!; fi
for i in $(seq 60); do grep -q opened $O/site.log && break; sleep 1; done; sleep 4
$PY try/drive.py $O $3 > $O/app.log 2>&1 & D=$!
( for i in $(seq 130); do sleep 1; kill -0 $D 2>/dev/null || exit 0; done; kill $D ) &
wait $D; kill $W $C 2>/dev/null
cat $O/site.log $O/app.log | sort -s -k1,1 | cut -c1-230
