# For positions out of real games: what the player's move gave away, and what the app's levels give away there.
# loss.py GAMES.jsonl PART PARTS SECONDS PER_GAME OUT
import sys,json,random,time,math,chess,chess.engine,numpy as np
sys.path.insert(0,'.')  # run it from the main folder
from chess_recorder.engine import depth_needed,find_engine,STEPS
F,part,parts,limit,per,out=sys.argv[1],int(sys.argv[2]),int(sys.argv[3]),float(sys.argv[4]),int(sys.argv[5]),sys.argv[6]
LEVELS=[1320,1500,1650,1850,2000,2200,2450,2600]; SPREADS=[0,15,30,45,63,80,100,130,170,220,300,420,600]
share=lambda cp:1/(1+math.exp(-0.00368208*cp))
def pts(s): return max(-1500,min(1500,s.score(mate_score=1500)))
path=find_engine(); ref,weak=[chess.engine.SimpleEngine.popen_uci(path) for _ in (0,1)]
for e in(ref,weak): e.configure({"Threads":1,"Hash":32})
games=[json.loads(l) for l in open(F)]; 
# one after the other from every rating, so that stopping early leaves all bands equally full
bands={}
for i,g in enumerate(games): bands.setdefault((g[0],(g[1]+g[2])//200),[]).append((i,g))
rnd=random.Random(3); [rnd.shuffle(v) for v in bands.values()]; keys=sorted(bands); order=[bands[k][n] for n in range(max(map(len,bands.values()))) for k in keys if n<len(bands[k])]
if part==0: print(ref.id['name'],len(games),'games',flush=True)
rng=random.Random(part); t0=time.time(); f=open(f'{out}.{part}','w'); n=0
for j,(i,g) in enumerate(order):
    if j%parts!=part: continue
    if time.time()-t0>limit: break
    b=chess.Board(); line=[]
    try:
        for s in g[5].split(): line.append(b.push_san(s))
    except ValueError: continue
    if len(line)<20: continue
    picks=set(rng.sample(range(8,len(line)),min(per,len(line)-8))); b=chess.Board()
    for ply,m in enumerate(line):
        if ply in picks and b.legal_moves.count()>1:
            info=ref.analyse(b,chess.engine.Limit(depth=8),multipv=256,game=object()); val={x["pv"][0]:pts(x["score"].relative) for x in info if x.get("pv")}
            if m in val:
                top=share(max(val.values())); L=lambda mv:top-share(val[mv]); row=[g[0],g[1] if b.turn else g[2],ply,round(max(val.values())),round(L(m),4)]
                gl=weak; gl.configure({"UCI_LimitStrength":False}); g1=[(x["pv"][0],pts(x["score"].relative)) for x in gl.analyse(b,chess.engine.Limit(depth=1),multipv=256,game=object()) if x.get("pv")]
                g1=[(mv,v) for mv,v in g1 if mv in val]; v=np.array([v for _,v in g1],float); l=np.array([L(mv) for mv,_ in g1]); ez=[];eb=[]
                for s in SPREADS:   # the chance of each move is known exactly, no need to draw
                    p=(v==v.max()).astype(float) if s==0 else np.exp((v-v.max())/s); p/=p.sum(); ez.append(round(float(p@l),4)); eb.append(round(float(p@(l>.2)),4))
                lv=[]
                for e in LEVELS:
                    weak.configure({"UCI_LimitStrength":True,"UCI_Elo":e}); mv=weak.play(b,chess.engine.Limit(depth=max(1,depth_needed(e))),game=object()).move; lv.append(mv)
                some=list({m,max(val,key=val.get),*lv}); deep={x["pv"][0]:pts(x["score"].relative) for x in ref.analyse(b,chess.engine.Limit(depth=13),root_moves=some,multipv=len(some),game=object())}
                if any(q not in deep for q in some): continue
                best=share(max(deep.values())); D=lambda q:round(best-share(deep[q]),4)
                f.write(json.dumps(row+[ez,eb,[D(q) for q in lv],D(m)])+'\n'); n+=1
        b.push(m)
    f.flush()
print(part,n,'positions in',round(time.time()-t0),'s, per second',round(n/(time.time()-t0),1),flush=True); ref.close(); weak.close()
