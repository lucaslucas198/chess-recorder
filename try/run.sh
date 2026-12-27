O=${1:-out}; PY=${2:-python}; mkdir -p $O
$PY try/site.py > $O/site.log 2>&1 & W=$!
for i in $(seq 60); do grep -q up $O/site.log && break; sleep 1; done
$PY try/drive.py $O > $O/app.log 2>&1 & D=$!; ( for i in $(seq 130); do sleep 1; kill -0 $D 2>/dev/null || exit 0; done; kill $D ) & wait $D; kill $W
cat $O/site.log $O/app.log | sort -s -k1,1 | cut -c1-230
