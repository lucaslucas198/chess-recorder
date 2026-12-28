# the real thing on a real (virtual) screen: another process pulls at the mouse, or presses Esc
import sys,time,subprocess,threading; sys.path.insert(0,sys.argv[1] if len(sys.argv)>1 else '/home/user/chess-recorder')
from chess_recorder.screen import Mouse,MouseTaken,Escape
from pynput.mouse import Controller
C=Controller(); PULL="""
import time,sys
from pynput.mouse import Controller
c=Controller()
for i in range(60): c.move(%d,%d); time.sleep(.01)
"""
ESC="""
import time
from pynput.keyboard import Controller,Key
c=Controller(); time.sleep(.5); c.press(Key.esc); time.sleep(.05); c.release(Key.esc)
"""
def go(kind,code,pace=1.2,delay=0):
    C.position=(700,90); time.sleep(.2); m=Mouse(); m.set_time(pace); off=[]; e=Escape(lambda:off.append(time.monotonic())); e.watch(True)
    m._mouse.press=lambda b:None; m._mouse.release=lambda b:None
    p=subprocess.Popen([sys.executable,'-c',code]) if code else None
    time.sleep(delay if code else 0); t=time.monotonic()
    try: m.play((300,400),(300,250),None,False,lambda:bool(off)); r="played"
    except MouseTaken: r="let go"
    n=time.monotonic()-t; p and p.wait(); time.sleep(.1); e.watch(False); print(f"{kind:28s} {r:7s} after {n:.2f} s, esc {len(off)}, pointer {tuple(round(x) for x in C.position)}",flush=True)
for pace in (.18,.7,1.8): go(f"nobody, {pace} s",None,pace)
for d in ((5,0),(3,-3),(-2,5)): go(f"hand {d}",PULL%d,1.8,.25)
go("esc",ESC,1.8,.25)
