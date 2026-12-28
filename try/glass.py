import os,sys,time,platform,subprocess,tempfile; sys.path.insert(0,'.')
from pathlib import Path; out=sys.argv[1]; os.makedirs(out,exist_ok=True); T=Path(tempfile.mkdtemp()); os.environ["QT_MAC_SET_RAISE_PROCESS"]="0"
from PySide6.QtWidgets import *; from PySide6.QtCore import *; from PySide6.QtGui import *
a=QApplication([]); print("macOS",platform.mac_ver()[0],"screen",a.primaryScreen().geometry(),a.primaryScreen().devicePixelRatio())
from chess_recorder import app as A, glass
A.SETTINGS=T/"s.json"; A.GAMES=T/"g"; A.TEMPLATES=T/"t.npz"
import chess
from chess_recorder.gambits import GambitWindow; from chess_recorder.welcome import Welcome
class Back(QWidget):
    def paintEvent(s,e):
        p=QPainter(s); g=QLinearGradient(0,0,s.width(),s.height())
        for w,c in ((0,"#ff5f6d"),(.3,"#ffc371"),(.55,"#ffffff"),(.75,"#47cacc"),(1,"#3a4cff")): g.setColorAt(w,QColor(c))
        p.fillRect(s.rect(),g); p.setPen(QColor("black")); f=QFont(); f.setPixelSize(22); p.setFont(f)
        for y in range(20,s.height(),34): p.drawText(10,y,"The quick brown fox jumps over the lazy dog. "*6)
b=Back(); b.setWindowFlags(Qt.WindowType.FramelessWindowHint); b.setGeometry(a.primaryScreen().geometry()); b.show()
def wait(s):
    t=time.time()
    while time.time()-t<s: a.processEvents(QEventLoop.ProcessEventsFlag.AllEvents,20); time.sleep(.004)
def snap(n): wait(1.2); print(n,os.system(f"screencapture -x {out}/{n}.png"),flush=True)
def cpu(label):
    ws=lambda: sum(float(x) for x in subprocess.run("ps -Ao %cpu,comm | grep WindowServer | grep -v grep | awk '{print $1}'",shell=True,capture_output=True,text=True).stdout.split())
    t,c=time.time(),time.process_time(); wait(6); print(label,"app cpu %.1f%%"%(100*(time.process_time()-c)/(time.time()-t)),"WindowServer",ws(),flush=True)
import AppKit,objc
def tree(w):
    v=objc.objc_object(c_void_p=int(w.winId())).window(); print(type(w).__name__,"glass",w.property("glass"),[s.className() for s in v.contentView().superview().subviews()],"opaque",v.isOpaque(),flush=True)
w=A.Window(); w.timer.stop(); w.move(60,60); w._say("Knight to f3","Slightly better","N"); w.opening.setText("Italian Game"); w.opening.show(); w.strength=1; w.level.set_now(1); w.opponent=1523; w._apply_strength(); w.auto.set_now(True); w.pace_row.open(True)
w.show(); w.opponent=1523; tree(w)
wl=Welcome(lambda:None,A.STYLE); wl.move(420,60); wl.show(); tree(wl); snap("main"); wl.hide()
w._toggle_more(); g=GambitWindow(w.plan,w.history,lambda:None,lambda:None,A.STYLE); g.move(400,60); g.show(); tree(g); snap("gambits"); g.hide(); w._toggle_more(); wait(.5)
cpu("main window at rest"); w.hide()
m=A.Menu(lambda:QRect(60,60,320,300),lambda:None); m.begin(); wait(2); snap("menu"); cpu("menu"); m.hide()
try: glass._put_behind(w); print("again ok")
except Exception as e: print("ERR",repr(e))
w.controller.engine and w.controller.engine.close(); os._exit(0)
