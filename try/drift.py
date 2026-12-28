import sys,time,subprocess; sys.path.insert(0,'.')
from chess_recorder.screen import Mouse
from pynput.mouse import Controller
c=Controller(); c.position=(700,400); m=Mouse(); m._button_=None
real=m._mouse.press; n=int(sys.argv[2]); drag=len(sys.argv)>3
p=subprocess.Popen([sys.executable,'try/wave.py','12',sys.argv[1]]); time.sleep(.7); long=[]
for i in range(n): a=time.monotonic(); m.play((300,400+i%3*60),(300,250),None,drag); long.append(time.monotonic()-a); time.sleep(.9-.35*drag)
p.wait(); print("speed",sys.argv[1],"drag" if drag else "click",n,"moves, away at most %.3f s"%max(long),flush=True)
