"""Rated blitz/rapid/classical Lichess games in which one of the app's gambits was played.
games.py YYYY-MM SECONDS OUT  -> json lines [gambit number, average rating, result for the gambit's player, "next 16 moves"]
No names are kept."""
import sys,re,json,time,collections,requests,zstandard,chess
MONTH,SECONDS,OUT=sys.argv[1],int(sys.argv[2]),sys.argv[3]; CAP=30000; AFTER=16
G=json.load(open('chess_recorder/openings.json'))['gambits']
clean=lambda s:s.rstrip('+#').encode()
trie={}
def orders(moves):  # every order of the same moves that is legal and ends in the same position
    end=chess.Board(); [end.push_uci(m) for m in moves]; end=end.epd(); found=[]
    def go(b,w,k,path):
        if len(found)>=400: return
        if not w and not k:
            if b.epd()==end: found.append(path)
            return
        mine=w if b.turn else k
        for i,m in enumerate(mine):
            mv=chess.Move.from_uci(m)
            if mv in b.legal_moves:
                san=clean(b.san(mv)); b.push(mv); rest=mine[:i]+mine[i+1:]
                go(b,*((rest,k) if not b.turn else (w,rest)),path+[san]); b.pop()
    go(chess.Board(),moves[::2],moves[1::2],[]); return found
for i,g in enumerate(G):
    for path in orders(g['moves'].split()):
        node=trie
        for san in path: node=node.setdefault(san,{})
        node.setdefault(None,[]).append(i)
count=collections.Counter(); n=0; t0=time.time(); out=open(OUT,'w')
game=re.compile(rb'\n(1\. [^\n]*)\n'); strip=re.compile(rb'\{[^}]*\}|\d+\.+|[?!+#]'); elo=re.compile(rb'\[(?:White|Black)Elo "(\d+)"')
r=requests.get(f'https://database.lichess.org/standard/lichess_db_standard_rated_{MONTH}.pgn.zst',stream=True,timeout=60,headers={'User-Agent':'chess-opening-study/1.0'}); r.raise_for_status()
f=zstandard.ZstdDecompressor(max_window_size=2**31).stream_reader(r.raw,read_size=1<<22); buf=b''
while time.time()-t0<SECONDS:
    d=f.read(1<<24)
    if not d: break
    buf+=d; last=0
    for m in game.finditer(buf):
        n+=1; a,b=m.span(1); head=buf[last:a]; last=b
        if b'Bullet' in head or b'"BOT"' in head or b'Rated' not in head: continue
        hits=[]
        for size in (420,4000):  # a short look is enough for most games
            piece=buf[a:min(b,a+size)]; whole=len(piece)==b-a
            if not whole:
                cut=piece.rfind(b'}') if b'{' in piece else piece.rfind(b' '); piece=piece[:cut+1]
            toks=strip.sub(b'',piece).split(); node=trie; hits=[]
            for t,x in enumerate(toks):
                node=node.get(x)
                if node is None: break
                if None in node: hits.append((t+1,node[None]))
            if whole or (node is None and not hits): break
        if not hits: continue
        end=buf[max(a,b-8):b]; res=1 if end.endswith(b'1-0') else 0 if end.endswith(b'0-1') else .5 if end.endswith(b'1/2') else None
        es=[int(x) for x in elo.findall(head)]
        if res is None or len(es)!=2: continue
        for k,ids in hits:
            for i in ids:
                if count[i]>=CAP: continue
                nxt=[x.decode() for x in toks[k:k+AFTER] if x[:1].isalpha()]
                if not nxt: continue
                count[i]+=1; out.write(json.dumps([i,sum(es)//2,res if G[i]['white'] else 1-res,' '.join(nxt)])+'\n')
    buf=buf[last:]
out.close(); print(MONTH,n,'games',round(time.time()-t0),'s, cpu',round(time.process_time()),'; fewest:',sorted((count[i],G[i]['name']) for i in range(len(G)))[:25])
