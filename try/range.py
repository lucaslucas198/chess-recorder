import os,sys,time,tempfile; sys.path.insert(0,'.')
from pathlib import Path; out=sys.argv[1]; os.makedirs(out,exist_ok=True); T=Path(tempfile.mkdtemp())
from PySide6.QtWidgets import *; from PySide6.QtCore import *; from PySide6.QtGui import *
a=QApplication([])
from chess_recorder import app as A
A.SETTINGS=T/"s.json"; A.GAMES=T/"g"; A.TEMPLATES=T/"t.npz"
class Back(QWidget):
    def paintEvent(s,e):
        p=QPainter(s); g=QLinearGradient(0,0,s.width(),s.height())
        for w,c in ((0,"#ff5f6d"),(.3,"#ffffff"),(.6,"#47cacc"),(1,"#3a4cff")): g.setColorAt(w,QColor(c))
        p.fillRect(s.rect(),g)
b=Back(); b.setWindowFlags(Qt.WindowType.FramelessWindowHint); b.setGeometry(a.primaryScreen().geometry()); b.show()
def wait(s):
    t=time.time()
    while time.time()-t<s: a.processEvents(QEventLoop.ProcessEventsFlag.AllEvents,20); time.sleep(.004)
w=A.Window(); w.timer.stop(); w.move(60,60); w._say("Knight to f3","Slightly better","N"); w.auto.set_now(True); w.pace_row.open(True)
w.pace_dial.numbers[1].setValue(2.2); w.pace_dial.numbers[0].setValue(0.8)
w.show(); wait(1.5); os.system(f"screencapture -x {out}/range.png")
w.controller.engine and w.controller.engine.close(); os._exit(0)
