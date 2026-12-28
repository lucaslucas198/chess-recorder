# how the app takes being closed: python try/quit.py welcome|window  terminate|event|close
import sys,os,time,atexit,threading,tempfile; from pathlib import Path; sys.path.insert(0,os.path.dirname(os.path.abspath(__file__))+'/..')
where,how=sys.argv[1:3]; sys.argv=["x"]; T=time.time()
def say(*a): print(f"{time.time()-T:5.1f}",*a,flush=True)
from PySide6.QtWidgets import QApplication; from PySide6.QtCore import QTimer
from chess_recorder import app as A,store,updates,permissions
d=Path(tempfile.mkdtemp()); A.SETTINGS=store.SETTINGS=d/'s.json'; A.GAMES=d/'g'; A.TEMPLATES=d/'t'
if where=="window": store.update(store.SETTINGS,welcomed=True); permissions.can_see_screen=lambda ask=False: True
else: permissions.can_see_screen=lambda ask=False: False
class U(updates.Updates):
    def start(self): self.ready="9"
    def finish(self): say("finish reached",self.ready)
A.Updates=U; atexit.register(lambda:say("atexit"))
def go():
    say("windows",[(type(w).__name__,w.isVisible()) for w in QApplication.topLevelWidgets()][:9]); say(how)
    if how=="terminate":
        from AppKit import NSApp; NSApp().terminate_(None)
    elif how=="event":
        import subprocess; subprocess.Popen(["osascript","-e",f'tell application "System Events" to set n to name of first process whose unix id is {os.getpid()}',"-e","tell application n to quit"])
    else: [w.close() for w in QApplication.topLevelWidgets() if type(w).__name__ in ("Welcome","Window")]
t=threading.Timer(12,lambda:(say("STILL RUNNING"),os._exit(3))); t.daemon=True; t.start()
init=QApplication.exec
def exec_(*a): QTimer.singleShot(4000,go); r=init(); say("exec returned"); return r
QApplication.exec=staticmethod(exec_)
say("main returned",A.main())
