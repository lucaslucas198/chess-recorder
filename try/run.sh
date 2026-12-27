O=out; mkdir -p $O
python try/site.py > $O/site.log 2>&1 & W=$!; sleep 4
python - <<'P'
import time;from PySide6.QtWidgets import QApplication
P
python try/drive.py $O > $O/app.log 2>&1 & D=$!; ( sleep 70; kill $D 2>/dev/null ) & wait $D; kill $W
screencapture -x $O/end.png; cat $O/site.log $O/app.log | sort -s -k1,1; ls -la $O
