# a hand that never keeps still: wave.py SECONDS SPEED(px/s). Real relative motion, as a mouse sends it.
import sys,time,math
T,V=float(sys.argv[1]),float(sys.argv[2])
if sys.platform=="darwin":
    from pynput.mouse import Controller; c=Controller(); move=lambda x,y:c.move(x,y); where=lambda:c.position
else:
    from Xlib import X,display; from Xlib.ext import xtest
    d=display.Display(); root=d.screen().root
    def move(x,y): xtest.fake_input(d,X.MotionNotify,detail=1,x=x,y=y); d.sync()
    def where(): q=root.query_pointer(); return q.root_x,q.root_y
begin=time.time(); at=list(where()); print(f"{begin:.3f} WAVE from",at,flush=True); R=90; r=[0.0,0.0]; far=[]; n=0
while time.time()-begin<T:
    a=(time.time()-begin)*V/R; want=(R*math.sin(a),R*math.sin(a*0.7)); dx,dy=round(want[0]-r[0]),round(want[1]-r[1])
    move(dx,dy); r[0]+=dx; r[1]+=dy; at[0]+=dx; at[1]+=dy; n+=1; time.sleep(.008)
    if n%5==0: w=where(); far.append(math.hypot(w[0]-at[0],w[1]-at[1]))
time.sleep(.3); w=where(); far.sort()
print(f"{time.time():.3f} WAVE ends {w}, the hand has it at {tuple(at)}; away in {100*sum(x>25 for x in far)/len(far):.1f} % of the looks, typical distance {far[len(far)//2]:.1f} px",flush=True)
