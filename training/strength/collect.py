# rated Chess.com games from its public data API, serially; names are used only to find the next games, never stored
import json,re,random,time,sys,collections,requests
random.seed(5); S=requests.Session(); S.headers['User-Agent']='chess-strength-study/1.0'
NEED,PER,LIMIT=int(sys.argv[1]),3,float(sys.argv[2]); t0=time.time(); clean=re.compile(r'\{[^}]*\}|\d+\.+')
have=collections.Counter(); out=open('chesscom.jsonl','w'); calls=0
def get(u):
    global calls
    for k in range(4):
        calls+=1
        try: r=S.get('https://api.chess.com/pub/'+u,timeout=25)
        except requests.RequestException: time.sleep(3); continue
        if r.status_code==200: return r.json()
        if r.status_code==429: time.sleep(15*(k+1)); continue
        return None
pool=collections.defaultdict(set); done=set(); seen=set()
start=[]
for c in ('US','IN','GB','DE','BR','PH','FR','CA','ES','PL'):
    j=get(f'country/{c}/players'); p=(j or {}).get('players',[]); start+=random.sample(p,min(40,len(p)))
random.shuffle(start); print('names',len(start),flush=True)
BANDS=range(200,2700,100)
def band(r): return min(2600,max(100,r//100*100))
def take(u):
    j=get(f'player/{u}/games/2026/11'); g=(j or {}).get('games',[]); random.shuffle(g); mine=collections.Counter()
    for x in g:
        if not x.get('rated') or x.get('rules')!='chess' or x['time_class'] not in('blitz','rapid') or 'pgn' not in x: continue
        w,b=x['white']['rating'],x['black']['rating']
        other=x['black'] if x['white']['username'].lower()==u.lower() else x['white']; pool[band(other['rating'])].add(other['username'].lower())
        if abs(w-b)>100 or x['url'] in seen: continue
        k=(x['time_class'],(w+b)//200*100)
        if mine[k[0]]>=PER or have[k]>=NEED: continue
        m=clean.sub(' ',x['pgn'].split('\n\n',1)[-1]).split()[:-1]
        if len(m)<20: continue
        seen.add(x['url']); mine[k[0]]+=1; have[k]+=1
        res='1-0' if x['white']['result']=='win' else '0-1' if x['black']['result']=='win' else '1/2-1/2'
        ends={x['white']['result'],x['black']['result']}
        out.write(json.dumps([k[0],w,b,res,'timeout' not in ends and 'abandoned' not in ends,' '.join(m)])+'\n'); out.flush()
n=0
while time.time()-t0<LIMIT:
    short=[b for b in BANDS if pool[b]-done and min(have[('blitz',b)],have[('rapid',b)])<NEED]
    if start and (n%4==0 or not short): u=start.pop()
    elif short: b=min(short,key=lambda b:have[('blitz',b)]+have[('rapid',b)]+random.random()); u=random.choice(sorted(pool[b]-done))
    else: break
    n+=1
    if u in done: continue
    done.add(u); take(u)
    if n%40==0: print(round(time.time()-t0),'s calls',calls,'kept',sum(have.values()),{s:[have[(s,b)] for b in BANDS] for s in('blitz','rapid')},flush=True)
print('end',calls,sum(have.values()),flush=True)
for s in('blitz','rapid'): print(s,{b:have[(s,b)] for b in BANDS})
