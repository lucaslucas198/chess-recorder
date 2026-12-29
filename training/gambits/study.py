"""Find an answer to what opponents play against each gambit.
study.py STOCKFISH OUT GAMES...   (GAMES come from games.py)
Their replies: the ones real opponents choose. Ours: of the moves Stockfish calls as good as the best,
the one that wins the most in real games."""
import sys,json,math,collections,time  # run it from the main folder
from concurrent.futures import ProcessPoolExecutor
import chess,chess.engine
SF,OUT,FILES=sys.argv[1],sys.argv[2],sys.argv[3:]
OWN=7          # answers after the gambit itself
REACH=.012     # replies seen in fewer of the games than this are left to the engine
SHARE=.04      # ... and rare ones in their position
NODES=1500000; WIDE=5
CLOSE=.02      # of winning chance: this close counts as equally good
ENOUGH=40      # games before results count
share=lambda c:1/(1+math.exp(-0.00368208*c))
cp=lambda s:max(-2000,min(2000,s.score(mate_score=2000)))
def study(job):
    number,g,games=job; engine=chess.engine.SimpleEngine.popen_uci(SF); engine.configure({"Threads":1,"Hash":64}); cost=[0]
    def look(board,wide=WIDE,moves=None):
        cost[0]+=1; r=engine.analyse(board,chess.engine.Limit(nodes=NODES),multipv=wide,root_moves=moves,game=object())
        return [(x['pv'][0],cp(x['score'].pov(board.turn))) for x in r if x.get('pv')]
    def split(board,games):
        by=collections.defaultdict(list)
        for m,r in games:
            if m: by[m[0]].append((m[1:],r))
        found={}
        for san,rest in by.items(): found[board.parse_san(san)]=rest
        return found
    def theirs(board,games,reach,own):
        if own>=OWN or board.is_game_over(): return {}
        by=split(board,games); n=sum(map(len,by.values())); out={}
        replies=[(m,len(r)/n,r) for m,r in by.items() if len(r)>=4 and len(r)/n>=SHARE and reach*len(r)/n>=REACH] if n>=12 else []
        if not replies and own<3:  # too rare to know: what Stockfish would answer
            found=look(board,3); replies=[(m,None,by.get(m,[])) for m,c in found if share(found[0][1])-share(c)<.03]
        for m,s,rest in sorted(replies,key=lambda x:-(x[1] or 0)):
            board.push(m)
            if not board.is_game_over():
                a=answer(board,rest,reach*(s if s else 1/len(replies)),own); 
                if a: out[m.uci()]=[s and round(s,3)]+a
            board.pop()
        return out
    def answer(board,games,reach,own):
        by=split(board,games); found=look(board); best=found[0][1]
        good=[(m,c) for m,c in found if share(best)-share(c)<=CLOSE]
        def results(m): r=by.get(m,[]); return len(r),(sum(x[1] for x in r)/len(r) if r else 0)
        base=sum(r for _,r in games)/len(games) if games else .5
        def worth(mc):  # results, careful with few games: towards the average, less a standard error
            n,avg=results(mc[0]); 
            return share(mc[1])+(((avg*n+base*30)/(n+30)-base)-.5/(n+30)**.5 if n>=ENOUGH else -.5/30**.5)
        played=[x for x in good if results(x[0])[0]>=ENOUGH]
        m,c=max(good,key=worth) if played else good[0]
        n,avg=results(m); board.push(m); lines=theirs(board,by.get(m,[]),reach,own+1); board.pop()
        return [m.uci(),c,n,round(avg,3),lines]
    board=chess.Board(); [board.push_uci(x) for x in g['moves'].split()]
    t=time.time(); tree=theirs(board,games,1.,0); engine.quit()
    print(f"{g['name']:28} {len(games):6d} games, {cost[0]:4d} looks, {time.time()-t:4.0f} s",flush=True)
    return number,tree
if __name__=='__main__':
    G=json.load(open('chess_recorder/openings.json'))['gambits']; games=collections.defaultdict(list)
    for f in FILES:
        for l in open(f):
            if not l.endswith('\n'): continue
            i,elo,res,m=json.loads(l)
            if elo>=1000: games[i].append((m.split(),res))
    jobs=sorted(((i,g,games[i]) for i,g in enumerate(G)),key=lambda j:-len(j[2]))
    with ProcessPoolExecutor(4) as pool: trees=dict(pool.map(study,jobs))
    json.dump({G[i]['moves']:trees[i] for i in range(len(G))},open(OUT,'w'),separators=(',',':'))
    slim=lambda t:{m:[v[0],v[1],slim(v[-1])] for m,v in t.items()}
    json.dump({G[i]['moves']:slim(trees[i]) for i in range(len(G))},open('chess_recorder/replies.json','w'),separators=(',',':'))
