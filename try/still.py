# nobody touches the mouse: is it back exactly?
import sys,time; sys.path.insert(0,'.')
from chess_recorder.screen import Mouse; from pynput.mouse import Controller
c=Controller(); m=Mouse(); off=[]; long=[]
for i in range(20):
    c.position=(700+i,400-i); time.sleep(.15); a=time.monotonic(); m.play((300,400),(300,250),None,False); long.append(time.monotonic()-a); time.sleep(.15); p=c.position; off.append(max(abs(p[0]-700-i),abs(p[1]-400+i)))
print("STILL furthest off after 20 moves %.1f px; away median %.3f, most %.3f s"%(max(off),sorted(long)[10],max(long)),flush=True)
