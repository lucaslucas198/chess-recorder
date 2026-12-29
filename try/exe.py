# Plays with the installed app, from outside: starts it, presses Start, switches Auto-play on.
import ctypes as C,os,subprocess,time,mss,mss.tools
from ctypes import wintypes
from pynput.mouse import Controller,Button
from pynput.keyboard import Controller as Keys,Key
C.windll.shcore.SetProcessDpiAwareness(2); u=C.windll.user32
def t(): return f"{time.time():.2f}"
def shot(n):
    with mss.mss() as m: s=m.grab(m.monitors[0]); mss.tools.to_png(s.rgb,s.size,output=f"out/{n}.png")
def windows():
    found=[]
    @C.WINFUNCTYPE(wintypes.BOOL,wintypes.HWND,wintypes.LPARAM)
    def each(h,_):
        b=C.create_unicode_buffer(99); u.GetWindowTextW(h,b,99)
        if u.IsWindowVisible(h) and b.value=="Chess Recorder": r=wintypes.RECT(); u.GetWindowRect(h,C.byref(r)); found.append((h,r.left,r.top,r.right-r.left,r.bottom-r.top))
        return True
    u.EnumWindows(each,0); return found
env={k:v for k,v in os.environ.items() if k!="CHESS_RECORDER_LATEST"}
a=time.time(); p=subprocess.Popen([os.environ["LOCALAPPDATA"]+r"\Programs\Chess Recorder\Chess Recorder.exe"],env=env)
while not windows() and time.time()-a<40: time.sleep(.1)
print(t(),"APP window after %.1f s"%(time.time()-a),windows(),flush=True); time.sleep(3); shot("e1")
k=Keys(); k.press(Key.space); k.release(Key.space); time.sleep(4); print(t(),"APP windows",windows(),flush=True); shot("e2")
w=min((x for x in windows() if x[3]>200),key=lambda x:x[3]*x[4]); m=Controller(); home=m.position
m.position=(w[1]+257,w[2]+183); time.sleep(.2); m.press(Button.left); time.sleep(.06); m.release(Button.left); time.sleep(1.5); shot("e3")
m.position=(760,600); time.sleep(20); shot("e4"); print(t(),"APP still runs",p.poll() is None,flush=True)
u.PostMessageW(w[0],0x10,0,0); time.sleep(4); print(t(),"APP closed, code",p.poll(),"left:",subprocess.run("tasklist | findstr /i stockfish",shell=True,capture_output=True,text=True).stdout,flush=True); p.poll() is None and p.kill()
