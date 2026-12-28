import os,sys,time; sys.path.insert(0,'.')
from pathlib import Path; out=sys.argv[1]; T=Path(out)/"d"; os.environ["QT_MAC_SET_RAISE_PROCESS"]="0"
from PySide6.QtWidgets import QApplication; from PySide6.QtCore import QEventLoop
a=QApplication([])
from chess_recorder import app as A
A.SETTINGS=T/"s.json"; A.GAMES=T/"g"; A.TEMPLATES=T/"t.npz"
def wait(s):
    t=time.time()
    while time.time()-t<s: a.processEvents(QEventLoop.ProcessEventsFlag.AllEvents,20); time.sleep(.004)
w=A.Window(); w.move(696,44); w.strength=1; w.level.set_now(1); w.begin(); wait(8)
w.timer.stop(); w.options.pace,w.options.pace_max=0.8,2.2
w.pace_dial.numbers[1].setValue(2.2); w.pace_dial.numbers[0].setValue(0.8)
w.auto.set_now(True); w.auto_hint.setText(A.AUTO_ON); w.pace_row.open(True); w.move(696,44); wait(1.5)
os.system(f"screencapture -x {out}/doc.png"); print(w.title.text(),w.detail.text(),w.level_text.text(),w.frameGeometry(),a.primaryScreen().devicePixelRatio())
w.controller.engine and w.controller.engine.close(); os._exit(0)
