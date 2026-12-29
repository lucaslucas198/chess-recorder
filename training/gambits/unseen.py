"""On games from a month the study never saw: how far does the app know its way, and do the learned answers win more?"""
import json,sys,collections,chess
G=json.load(open('chess_recorder/openings.json'))['gambits']; T=json.load(open(sys.argv[1]))
know=collections.Counter(); alive=collections.Counter(); yes=[];no=[]; per=collections.defaultdict(lambda:[[],[]])
roots=[]
for g in G:
    b=chess.Board(); [b.push_uci(x) for x in g['moves'].split()]; roots.append(b)
def san_tree(tree,b):
    out={}
    for m,v in tree.items():
        mv=b.parse_uci(m); s=b.san(mv).rstrip('+#'); b.push(mv); a=b.parse_uci(v[1]); sa=b.san(a).rstrip('+#'); b.push(a); out[s]=(sa,san_tree(v[-1],b)); b.pop(); b.pop()
    return out
S=[san_tree(T[g['moves']],b) for g,b in zip(G,roots)]
for l in open(sys.argv[2]):
    if not l.endswith('\n'): continue
    i,elo,res,m=json.loads(l)
    if elo<1000: continue
    m=m.split(); t=S[i]
    for k in range(0,len(m)-1,2):
        alive[k//2]+=1
        if m[k] not in t: break
        know[k//2]+=1; a,t=t[m[k]]; per[(i,k//2,a)][m[k+1]!=a].append(res)
        if m[k+1]!=a: break
print('knows an answer to their n-th reply (when it was still on its path):',{k+1:f"{know[k]/alive[k]:.0%} of {alive[k]}" for k in range(8) if alive[k]>50})
# same place, learned answer against whatever else people played there: weighted by the smaller group
w=s=v=0
for (i,k,a),(y,n) in per.items():
    if len(y)<10 or len(n)<10: continue
    p,q=sum(y)/len(y),sum(n)/len(n); e=len(y)*len(n)/(len(y)+len(n)); w+=e; s+=e*(p-q); v+=e*e*.24*(1/len(y)+1/len(n))
print(f"players who chose the learned answer scored {100*s/w:+.1f} points per 100 games against those who did not, ± {100*v**.5/w:.1f} (in {sum(len(y)>=10<=len(n) for y,n in per.values())} positions)")
