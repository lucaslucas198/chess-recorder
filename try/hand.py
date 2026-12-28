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
def cost(name,f,n=30):
    f(); a=time.perf_counter()
    for _ in range(n): f()
    print(f"cost {name:22s} {(time.perf_counter()-a)/n*1000:6.2f} ms",flush=True)
from chess_recorder import screen,focus
C.position=(600,300); cost("sleep 12 ms",lambda:time.sleep(.012)); cost("sleep 1 ms",lambda:time.sleep(.001)); cost("sleep 0",lambda:time.sleep(0)); cost("read pointer",lambda:C.position); cost("move pointer",lambda:setattr(C,"position",(600,300))); cost("button",screen.button_down); G=screen.Capture(); cost("grab board",lambda:G.grab(60,70,480,480)); cost("who is in front",lambda:focus.give_back((300,300),True))
if hasattr(focus,"stay_awake"): focus.stay_awake(True); print("awake",focus._awake); cost("sleep 12 ms awake",lambda:time.sleep(.012)); focus.stay_awake(False)
for pace in (.18,.7,1.8): go(f"nobody, {pace} s",None,pace)
for d in ((5,0),(3,-3),(-2,5)): go(f"hand {d}",PULL%d,1.8,.25)
go("esc",ESC,1.8,.25)
