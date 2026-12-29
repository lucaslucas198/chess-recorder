# a hand that never keeps still: wave.py SECONDS SPEED(px/s). Relative motion, as a mouse sends it.
import sys,time,math
T,V=float(sys.argv[1]),float(sys.argv[2]); how="relative"
if sys.platform=="darwin":
    import ctypes as C
    from pynput.mouse import Controller; c=Controller(); where=lambda:c.position
    io=C.CDLL("/System/Library/Frameworks/IOKit.framework/IOKit"); lib=C.CDLL(None)
    io.IOServiceMatching.restype=C.c_void_p; io.IOServiceGetMatchingService.argtypes=[C.c_uint32,C.c_void_p]; io.IOServiceGetMatchingService.restype=C.c_uint32
    io.IOServiceOpen.argtypes=[C.c_uint32,C.c_uint32,C.c_uint32,C.POINTER(C.c_uint32)]; me=C.c_uint32.in_dll(lib,"mach_task_self_").value
    link=C.c_uint32(0); s=io.IOServiceGetMatchingService(0,io.IOServiceMatching(b"IOHIDSystem")); r1=io.IOServiceOpen(s,me,1,C.byref(link))
    class P(C.Structure): _fields_=[("x",C.c_int16),("y",C.c_int16)]
    io.IOHIDPostEvent.argtypes=[C.c_uint32,C.c_uint32,P,C.c_void_p,C.c_uint32,C.c_uint32,C.c_uint32]
    def rel(x,y):
        data=(C.c_int32*32)(x,y); return io.IOHIDPostEvent(link,5,P(0,0),C.byref(data),2,0,4)
    a=where(); r2=rel(40,0); time.sleep(.1); b=where(); rel(-40,0); time.sleep(.1); moved=b[0]-a[0]
    gain=40/moved if r1==0 and r2==0 and moved>5 else 0
    print("HAND open",r1,"post",r2,"moved",moved,flush=True)
    if gain: move=lambda x,y:rel(x,y); unit=moved/40
    else:   # reads and sets, but keeps off while the pointer is away
        how="polite"; unit=1; mine=[where()]
        def move(x,y):
            w=where()
            if math.hypot(w[0]-mine[0][0],w[1]-mine[0][1])>40+0*x:
                mine.append(w); 
                if len(mine)<4: return False
                mine[:]=[w]; return False
            c.position=(w[0]+x,w[1]+y); mine[:]=[(w[0]+x,w[1]+y)]
elif sys.platform=="win32":
    import ctypes as C
    from pynput.mouse import Controller; c=Controller(); where=lambda:c.position; unit=1; u=C.windll.user32
    u.SystemParametersInfoW(4,0,(C.c_int*3)(0,0,0),0); u.SystemParametersInfoW(0x71,0,C.c_void_p(10),0)   # a pixel for a step
    def move(x,y): u.mouse_event(1,x,y,0,0)
else:
    from Xlib import X,display; from Xlib.ext import xtest
    d=display.Display(); root=d.screen().root; unit=1
    def move(x,y): xtest.fake_input(d,X.MotionNotify,detail=1,x=x,y=y); d.sync()
    def where(): q=root.query_pointer(); return q.root_x,q.root_y
begin=time.time(); at=list(where()); print(f"{begin:.3f} WAVE {how} unit {unit:.2f} from",at,flush=True); R=90; r=[0.0,0.0]; far=[]; n=0
while time.time()-begin<T:
    a=(time.time()-begin)*V/R; want=(R*math.sin(a),R*math.sin(a*0.7)); dx,dy=round(want[0]-r[0]),round(want[1]-r[1])
    r[0]+=dx; r[1]+=dy
    if (dx or dy) and move(dx,dy) is not False: at[0]+=dx*unit; at[1]+=dy*unit
    n+=1; time.sleep(.008)
    if n%5==0: w=where(); far.append(math.hypot(w[0]-at[0],w[1]-at[1]))
time.sleep(.3); w=where(); far.sort()
print(f"{time.time():.3f} WAVE ends {w}, the hand has it at {tuple(round(x) for x in at)}; more than 60 px off in {100*sum(x>60 for x in far)/len(far):.1f} % of the looks, typical distance {far[len(far)//2]:.1f} px",flush=True)
