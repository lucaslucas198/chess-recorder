# rating on Chess.com -> the app's own (engine) scale, where both give away equally much in the same positions
import json,glob,sys,numpy as np
sys.path.insert(0,'.')  # run it from the main folder
from chess_recorder.engine import STEPS,SPREAD
LEVELS=np.array([1320,1500,1650,1850,2000,2200,2450,2600]); SPREADS=np.array([0,15,30,45,63,80,100,130,170,220,300,420,600.])
lev_e=np.interp(LEVELS,[b for _,b in STEPS],[a for a,_ in STEPS])
sp_e=np.interp(SPREADS[::-1],[s for _,s in SPREAD][::-1],[e for e,_ in SPREAD][::-1])[::-1]
def load(pats):
    R=[]
    for p in pats:
        for g in sorted(glob.glob(p)):
            for l in open(g):
                try: x=json.loads(l)
                except ValueError: continue
                R.append(x)
    return R
easy=[x for x in load(['r1.?','low.0']) if x[1]<1700]; deep=load(['r1.?','high.?','hi2.?']); deep=[x for x in deep if x[1]>=900 and len(x[7])==8]
er=np.array([x[1] for x in easy],float); eh=np.array([x[4] for x in easy]); ez=np.array([x[5] for x in easy]); et=np.array([x[0]=='rapid' for x in easy])
dr=np.array([x[1] for x in deep],float); dh=np.array([x[8] for x in deep]); dl=np.array([x[7] for x in deep],float); dt=np.array([x[0]=='rapid' for x in deep])
use=(SPREADS>=45)&(SPREADS<=300)
def smooth(y):   # a level's loss can't fall with a weaker level; small samples can say so
    c=np.polyfit(lev_e/1000,np.log(np.maximum(y,1e-3)),1); return np.exp(np.polyval(c,lev_e/1000))
def band(r,h,L,xs,lo,hi,kind,sel):
    k=(r>=lo)&(r<hi)&sel; n=k.sum()
    if n<150: return None
    H=h[k].mean(); m=L[k].mean(0); y=smooth(m) if kind=='l' else m
    if kind=='l':
        c=np.polyfit(lev_e/1000,np.log(y),1); e=1000*(np.log(H)-c[1])/c[0]; dloss=abs(c[0])*H/1000
    else:
        X=np.log(SPREADS[use]); e=np.interp(H,m[use],sp_e[use]); a=np.interp(H*.97,m[use],sp_e[use]); b=np.interp(H*1.03,m[use],sp_e[use]); dloss=max(1e-5,.06*H/max(1,abs(a-b)))
    paired=h[k]-(L[k][:,np.argmin(abs(m-H))]); return (r[k].mean(),e,paired.std()/n**.5/dloss,n)
def points(seE,seD,show=False):
    P=[]
    for lo in range(200,1500,150):
        b=band(er,eh,ez,sp_e,lo,lo+150,'e',seE)
        if b and b[1]<1290: P.append(b+('easy',))
        if show and b: print('easy %4d -> %5.0f ± %3.0f  n %d'%b)
    for lo in range(1100,3150,200):
        b=band(dr,dh,dl,lev_e,lo,lo+200,'l',seD)
        if b: P.append(b+('levels',))
        if show and b: print('levels %4d -> %5.0f ± %3.0f  n %d'%b)
    return P
def curve(P,deg=2):
    x=np.array([p[0] for p in P])/1000; y=np.array([p[1] for p in P]); w=1/np.maximum([p[2] for p in P],25)
    return np.polyfit(x,y,deg,w=w)
if __name__=='__main__':
    A=np.ones(len(er),bool);B=np.ones(len(dr),bool); print(len(easy),len(deep),'positions'); P=points(A,B,True); c=curve(P); c1=curve(P,1)
    g=np.arange(400,3200,200); print('curve ',dict(zip(g.tolist(),np.polyval(c,g/1000).round().astype(int).tolist()))); print('line  ',dict(zip(g.tolist(),np.polyval(c1,g/1000).round().astype(int).tolist())))
    rng=np.random.default_rng(1); S=[]
    for _ in range(60):
        i=rng.integers(0,len(er),len(er)); j=rng.integers(0,len(dr),len(dr)); keep=(er,eh,ez,dr,dh,dl)
        er,eh,ez,dr,dh,dl=er[i],eh[i],ez[i],dr[j],dh[j],dl[j]; S.append(np.polyval(curve(points(A,B)),g/1000)); er,eh,ez,dr,dh,dl=keep
    print('± (1 sd)',dict(zip(g.tolist(),np.std(S,0).round().astype(int).tolist())))
    for name,a,b in(('blitz',~et,~dt),('rapid',et,dt)): print(name,dict(zip(g.tolist(),np.polyval(curve(points(a,b),1),g/1000).round().astype(int).tolist())))
