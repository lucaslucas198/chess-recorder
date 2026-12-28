import sys,time,os,threading; H=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,H+'/..'); out=sys.argv[1]
os.environ["QT_MAC_SET_RAISE_PROCESS"]="0"
from pathlib import Path
from chess_recorder import app as A, menu as A_menu, permissions
A.SETTINGS=Path(out)/"d/s.json"; A.TEMPLATES=Path(out)/"d/p.npz"; A.GAMES=Path(out)/"games"
from PySide6.QtWidgets import QApplication; from PySide6.QtCore import QTimer
try: from AppKit import NSWorkspace
except ImportError: NSWorkspace=None
import mss,mss.tools
def t(): return f"{time.time():.2f}"
print(t(),"PERM screen",permissions.can_see_screen(),"mouse",permissions.can_use_mouse(),flush=True)
app=QApplication([]); g=app.primaryScreen().geometry(); print("SCREEN",g,app.primaryScreen().devicePixelRatio(),flush=True)
LATER=[0]
def at(ms,f): QTimer.singleShot(ms+LATER[0],f)
w=A.Window(); menu=A.Menu(w.place,w.begin); LATER[0]=0
times=[]; paint_=menu.paint
def timed(p,now,gone): a=time.perf_counter(); paint_(p,now,gone); times.append((a,time.perf_counter()-a,gone))
menu.paint=timed; menu.begin()
def press_start():
    if "black" in sys.argv:
        if sys.platform=="darwin":
            import Quartz as Q
            for down in (True,False): Q.CGEventPost(Q.kCGHIDEventTap,Q.CGEventCreateKeyboardEvent(None,49,down))   # space
        else:
            from pynput.keyboard import Controller as Keys, Key
            k=Keys(); k.press(Key.space); k.release(Key.space)
        return
    c=menu.mapToGlobal(menu.rect().topLeft()); s=A_menu.START.center(); hand(lambda:click(c.x()+A_menu.EDGE+s.x(),c.y()+A_menu.EDGE+s.y()))
def frames():
    import statistics as st
    for name,part in (("menu",[x for x in times if not x[2]]),("way in",[x for x in times if x[2]])):
        gaps=[(b[0]-a[0])*1000 for a,b in zip(part,part[1:])]; print(t(),"FRAMES",name,len(part),"gap median %.0f ms, longest %.0f ms, painting %.1f ms"%(st.median(gaps),max(gaps),1000*st.median(x[1] for x in part)) if len(gaps)>1 else "",flush=True)
at(1300,lambda:shot("m1")); at(2000,lambda:(print(t(),"PRESS",flush=True),press_start()))
for i,ms in enumerate((250,400,600)): at(2150+ms,lambda i=i:shot(f"m{i+2}"))
at(3500,lambda:(frames(),print(t(),"MAIN visible",w.isVisible(),"menu",menu.isVisible(),"opacity",w.windowOpacity(),"timer",w.timer.isActive(),flush=True)))
LATER[0]=3200
o=w.view.show_arrow; h=w.view.hide_arrow
def show(*a): print(t(),"APP arrow",a,flush=True); return o(*a)
def hide(*a):
    if w.view.arrow.current: print(t(),"APP arrow hidden",flush=True)
    h(*a)
r_=w.view.show_result
def result(*a): print(t(),"RESULT",a,flush=True); r_(*a); at(900,lambda:shot("win1")); at(1700,lambda:shot("win2")); at(5000,lambda:(log("after the end"),shot("win3"),w._open_gambits())); at(6500,lambda:(shot("a5"),w.gambit_window.close())); at(7500,lambda:(log("closed"),w.close()))
w.view.show_result=result
w.view.show_arrow=show; w.view.hide_arrow=hide
def shot(n):
    try: s=w.capture._mss.grab(w.capture._mss.monitors[0]); mss.tools.to_png(s.rgb,s.size,output=f"{out}/{n}.png")
    except Exception as e: print("SHOT",e,flush=True)
def log(m=""): print(t(),"STATE",m,w.title.text(),"|",w.detail.text(),"|",w.opening.toolTip(),"|",w.level_text.text(),"| elo",w.controller.engine and w.controller.engine.elo,"|",w.controller.auto_problem,"|",w.moves.toPlainText(),flush=True)
last=[None]
def front():
    f=NSWorkspace.sharedWorkspace().frontmostApplication(); n="US" if f and f.processIdentifier()==os.getpid() else f"{f.localizedName()} {f.processIdentifier()}" if f else None
    if n!=last[0]: last[0]=n; print(t(),"FRONT",n,flush=True)
F=QTimer(); F.timeout.connect(front); NSWorkspace and F.start(50)
seen=[None,0]
def face():
    f=(w._face[:1]+tuple(str(x) for x in w._face[1:]),w.tray is not None)
    if f!=seen[0]:
        seen[0]=f; print(t(),"FACE",f,flush=True)
        if w._face and seen[1]<3: seen[1]+=1; n=seen[1]; QTimer.singleShot(350,lambda:shot(f"dock{n}"))
G=QTimer(); G.timeout.connect(face); G.start(50)
def tray():
    r=w.tray.geometry(); print(t(),"TRAY",r,flush=True); hand(lambda:click(r.center().x(),r.center().y()))
def tray_shot(): shot("tray"); log("menu bar menu open")
def key(code):
    import Quartz as Q
    for down in (True,False): Q.CGEventPost(Q.kCGHIDEventTap,Q.CGEventCreateKeyboardEvent(None,code,down))
from pynput.mouse import Controller,Button
M=Controller()
def hand(f): threading.Thread(target=f,daemon=True).start()
def click(x,y): M.position=(x,y); time.sleep(.1); M.press(Button.left); time.sleep(.06); M.release(Button.left)
def drag():
    a=w.area; X,Y,u=a.x()+4.5*a.width()/8,a.y()+6.5*a.height()/8,a.width()/8
    M.position=(X,Y); time.sleep(.1); M.press(Button.left)
    for i in range(1,21): M.position=(X,Y-u*i/10); M.move(0,0); time.sleep(.06)
    time.sleep(.5); print(t(),"HELD arrow still there:",w.view.arrow.current is not None,flush=True); M.release(Button.left)
from chess_recorder.openings import gambits
gambit_key=next(g for g in gambits() if g.name=="Alien Gambit").key
if "black" in sys.argv:
    at(3000,lambda:(w.pace_dial.slider.setValue(w.pace_dial.slider.maximum()),w.auto.setChecked(True)))
    for k in range(5,60,6): at(k*1000,lambda k=k:(log("so far"),shot(f"b{k}")))
elif "speed" in sys.argv:
    # how long from their piece landing to our move, at several speeds
    play_=w.controller.play; engine=w.controller.engine
    def timed_play(*a):
        b=time.perf_counter(); r=play_(*a); print(f"{time.time():.3f} PLAY",round(a[4],3),"thought",round(engine.think_time,3),"handed over in %.3f"%(time.perf_counter()-b),flush=True); return r
    w.controller.play=timed_play
    def speed(s): print(f"{time.time():.3f} PACE",s,flush=True); w._pace_moved(s,s)
    at(2000,lambda:(speed(.3),w.auto.setChecked(True)))
    for k,s in ((14000,.5),(22000,1.0),(32000,2.0)): at(k,lambda s=s:speed(s))
    at(43000,lambda:(log("after the speeds"),w.close()))
elif "fast" in sys.argv:
    play_=w.controller.play
    def told(*a): print(f"{time.time():.3f} PLAY drag",a[3],flush=True); return play_(*a)
    w.controller.play=told
    def speed(s): print(f"{time.time():.3f} PACE",s,flush=True); w._pace_moved(s,s)
    at(1500,lambda:setattr(M,"position",(780,600))); at(2300,lambda:(speed(.1),w.auto.setChecked(True)))
    at(15000,lambda:speed(.2)); at(24000,lambda:speed(.3))
    at(33000,lambda:(log("after"),print(t(),"SWITCH still on =",w.auto.isChecked(),flush=True),w.close()))
elif "wave" in sys.argv:
    import subprocess
    play_=w.controller.play
    def told(*a): print(f"{time.time():.3f} PLAY drag",a[3],flush=True); return play_(*a)
    w.controller.play=told
    def speed(s): print(f"{time.time():.3f} PACE",s,flush=True); w._pace_moved(s,s)
    c=w.mapToGlobal(w.rect().center()); at(1500,lambda:setattr(M,"position",(780,600)))
    at(2000,lambda:subprocess.Popen([sys.executable,H+"/wave.py","36","700"]))
    at(2300,lambda:(speed(.3),w.second.isChecked() or w.second.click(),w.auto.setChecked(True)))
    at(1950,lambda:shot("board")); at(9000,lambda:shot("two"))
    at(15000,lambda:speed(1.0)); at(27000,lambda:speed(.5))
    at(39500,lambda:(log("after the waving"),print(t(),"SWITCH still on =",w.auto.isChecked(),flush=True),w.close()))
elif "hand" in sys.argv:
    # someone wants to switch it off in the middle of a move: another process pulls at the mouse
    import subprocess
    PULL="""
import sys,time,math
from pynput.mouse import Controller,Button
c=Controller(); X,Y=map(float,sys.argv[1:3])
for i in range(400):
    x,y=c.position; d=math.hypot(X-x,Y-y)
    if d<4: break
    k=min(1,9/d); c.move(round((X-x)*k),round((Y-y)*k)); time.sleep(.01)
print('at the switch after %.2f s'%(i*.01),flush=True); time.sleep(.12); c.press(Button.left); time.sleep(.07); c.release(Button.left)
"""
    ESC="""
import time
from pynput.keyboard import Controller,Key
c=Controller(); c.press(Key.esc); time.sleep(.05); c.release(Key.esc)
"""
    def when_moving(f,tries=[0]):
        if w._moving is not None and not w._moving.done(): f()
        else: at(20-LATER[0],lambda:when_moving(f))
    said=[None]
    def look():
        n=(w.auto.isChecked(),w.auto_text.isHidden(),bool(w._moving and not w._moving.done()))
        if n!=said[0]: said[0]=n; print(t(),"AUTO on",n[0],"| moving",n[2],"|",w.controller.tracker.moves_text()[-24:],"|",w.controller.auto_problem,flush=True)
    L=QTimer(); L.timeout.connect(look); L.start(10)
    def pull():
        s=w.auto.mapToGlobal(w.auto.rect().center()); print(t(),"HAND goes to the switch",s,"from",M.position,flush=True); subprocess.Popen([sys.executable,"-c",PULL,str(s.x()),str(s.y())])
    def esc(): print(t(),"ESC",flush=True); subprocess.Popen([sys.executable,"-c",ESC])
    try:
        import Quartz; print("may hear keys:",Quartz.CGPreflightListenEventAccess(),"suppression call:",hasattr(Quartz,"CGSetLocalEventsSuppressionInterval"),flush=True)
    except ImportError: pass
    at(2000,lambda:(w.pace_dial.slider.setValue(w.pace_dial.slider.minimum()),w._pace_moved(3.0),w.auto.setChecked(True)))
    at(2500,lambda:when_moving(pull)); at(3500,lambda:shot("h1"))
    at(13000,lambda:(print(t(),"SWITCH after the hand: on =",w.auto.isChecked(),flush=True),w.auto.setChecked(True)))
    at(13500,lambda:when_moving(esc))
    at(24000,lambda:(print(t(),"SWITCH after Esc: on =",w.auto.isChecked(),flush=True),w._pace_moved(0.3)))
    at(26000,lambda:w.auto.setChecked(True))
    at(24300,lambda:hand(lambda:(setattr(M,"position",(w.auto.mapToGlobal(w.auto.rect().center()).x(),w.auto.mapToGlobal(w.auto.rect().center()).y())),print(t(),"RESTS on the switch",flush=True))))
    at(32500,lambda:w._pace_moved(1.0)); at(33000,lambda:(log("after resting on the switch"),print(t(),"POINTER",M.position,w.auto.mapToGlobal(w.auto.rect().center()),flush=True),when_moving(lambda:hand(lambda:(M.press(Button.left),time.sleep(.09),M.release(Button.left))))))
    def when_resting(f):
        s=w.auto.mapToGlobal(w.auto.rect().center())
        if w._moving is not None and w._moving.done() and abs(M.position[0]-s.x())+abs(M.position[1]-s.y())<9: f()
        else: at(10-LATER[0],lambda:when_resting(f))
    at(35500,lambda:(print(t(),"SWITCH after a click during a move: on =",w.auto.isChecked(),flush=True),setattr(M,"position",(w.auto.mapToGlobal(w.auto.rect().center()).x(),w.auto.mapToGlobal(w.auto.rect().center()).y()))))
    at(36500,lambda:(w._pace_moved(0.3),w.auto.setChecked(True)))
    at(39500,lambda:when_resting(lambda:(print(t(),"CLICK while resting",flush=True),hand(lambda:(M.press(Button.left),time.sleep(.06),M.release(Button.left))))))
    at(42500,lambda:(print(t(),"SWITCH after a click between moves: on =",w.auto.isChecked(),flush=True),shot("h2"),w.close()))
elif "lose" in sys.argv:
    def own():  # a click on our own window: the browser must be back in front for the next move
        b=w.levels if hasattr(w,"levels") else w.level; p=b.mapToGlobal(b.rect().center()); print(t(),"CLICK our window",p,flush=True); click(p.x(),p.y())
    def man(a,b):
        for q in (a,b): x,y=ord(q[0])-97,8-int(q[1]); u=w.area.width()/8; click(w.area.x()+(x+.5)*u,w.area.y()+(y+.5)*u); time.sleep(.25)
    if sys.platform=="darwin":
        at(1500,tray); hand(lambda:(time.sleep((2300+LATER[0])/1000),os.system(f"screencapture -x {out}/tray.png"),key(53)))
    at(3500,lambda:hand(lambda:man("f2","f3"))); at(5500,lambda:hand(own)); at(7000,lambda:(log("so far"),hand(lambda:man("g2","g4"))))
else:
    at(4000,lambda:(log("start"),shot("a1"),hand(lambda:click(w.area.x()+w.area.width()+25,w.area.y()+300))))   # a click on the page beside the board: it must be in front afterwards
    at(6000,lambda:(w.plan.set(gambit_key,True),w._gambits_changed(),w._strength_chosen(1),w.level.set_now(1)))
    at(9000,lambda:(log("before drag"),hand(drag)))
    at(9900,lambda:shot("a2"))
    at(13000,lambda:(log("after drag"),shot("a3"),w.auto.setChecked(True)))
    at(14000,lambda:print("BUTTON",A.button_down(),flush=True))
    at(30000,lambda:(log("full strength, fastest"),shot("a4"),w._strength_chosen(0),w.level.set_now(0),w.pace_dial.slider.setValue(w.pace_dial.slider.maximum())))
at(20000 if "lose" in sys.argv else 110000,lambda:(log("no end reached"),shot("late"),w.close()))
app.exec()
