# How much of a processor core the app needs. speed.py ROOT
import os,sys,time,tempfile; sys.path[:0]=[sys.argv[1],'tests']; from pathlib import Path; T=Path(tempfile.mkdtemp()); os.environ["QT_MAC_SET_RAISE_PROCESS"]="0"; os.environ["QT_QPA_PLATFORM"]="cocoa"
from PySide6.QtWidgets import *; from PySide6.QtCore import *; from PySide6.QtGui import *
import chess,conftest,numpy as np
from chess_recorder import app as A
A.SETTINGS=T/"s.json"; A.GAMES=T/"g"; A.TEMPLATES=T/"t.npz"; A.permissions.can_see_screen=lambda *a,**k:True
a=QApplication([]); sc=a.primaryScreen().geometry()
class Back(QWidget):
    pic=None
    def show_board(s,b,none=False):
        im=np.full((sc.height(),sc.width(),3),60,np.uint8)
        if not none: B=conftest.draw(b,side=560,canvas=(600,600),at=(20,20)); im[90:690,20:620]=B[:600,:600]
        s.im=im; s.pic=QImage(im.data,im.shape[1],im.shape[0],im.shape[1]*3,QImage.Format.Format_BGR888); s.update()
    def paintEvent(s,e): QPainter(s).drawImage(0,0,s.pic)
b=Back(); b.setWindowFlags(Qt.WindowType.FramelessWindowHint); b.setGeometry(sc); b.show_board(chess.Board(),True); b.show()
def wait(s):
    l=QEventLoop(); QTimer.singleShot(int(s*1000),l.quit); l.exec()
def cpu(n,s=6):
    t,c=time.time(),time.process_time(); wait(s); print(f"{sys.argv[1]:8} {n:22} {100*(time.process_time()-c)/(time.time()-t):5.1f}% of a core | {w.title.text()} | {w.detail.text()}",flush=True)
w=A.Window(); w.move(sc.width()-330,60); w.show(); wait(3); w.timer.start(A.TICK_MS) if not w.timer.isActive() else None
cpu("no board"); g=chess.Board(); b.show_board(g); wait(5); os.system(f"screencapture -x out-glass/{sys.argv[1][:3]}.png"); cpu("arrow shown"); g.push_san("e4"); b.show_board(g); wait(3); cpu("their turn")
os._exit(0)
