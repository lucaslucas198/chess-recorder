"""A small chess site for trying the app in a real browser. Usage: web.py [black]"""
import json, random, socketserver, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import chess, chess.svg

REPLY = {"e4": "c6", "d4": "d5", "Nc3": "dxe4", "Nxe4": "Nf6", "Ng5": "h6", "Nxf7": "Kxf7"}
B, sel, due = chess.Board(), None, None
BLACK = "black" in sys.argv
LOSE = "lose" in sys.argv
if LOSE: REPLY = {"f3": "e5", "g4": "Qh4#"}
if BLACK: due = time.time() + 9
def log(*a): print(f"{time.time():.3f} SITE", *a, flush=True)

PAGE = """<!doctype html><title>Chess</title><style>
body{margin:0;background:#302e2b;font:600 14px sans-serif;color:#fff;user-select:none}
#b{position:absolute;left:60px;top:70px;width:480px;height:480px}
.s,.p,.d{position:absolute;width:60px;height:60px}.p{transition:transform .15s;pointer-events:none}
.d::after{content:"";position:absolute;inset:20px;border-radius:50%;background:#0003}
.n{position:absolute;left:104px}.n i{color:#a7a6a2;font-style:normal;font-weight:400}.a{position:absolute;left:60px;width:34px;height:34px;background:#8a8886}
#fx{position:absolute;left:60px;top:70px;width:480px;height:480px;pointer-events:none;overflow:hidden;z-index:50}
#fx .t{position:absolute;inset:0;background:linear-gradient(135deg,#ff200055,#ff990033,#a000ff44);animation:g 1.3s infinite alternate ease-in-out}
#fx .r{position:absolute;inset:-50%;background:conic-gradient(#fff0,#ffe06055,#fff0,#ff404055,#fff0);animation:w 4s infinite linear}
#fx i{position:absolute;width:5px;height:5px;border-radius:50%;background:#ffd860;box-shadow:0 0 8px 3px #ff8800;animation:k 2s infinite linear}
.p::after{content:""}@keyframes g{from{opacity:.35}to{opacity:1}}@keyframes w{to{transform:rotate(1turn)}}@keyframes k{from{transform:translateY(40px);opacity:1}to{transform:translateY(-90px);opacity:0}}
#m{display:none;position:absolute;left:160px;top:180px;width:280px;height:220px;background:#262421;border-radius:10px;text-align:center;font-size:24px;padding-top:40px;box-sizing:border-box;box-shadow:0 0 30px #000}</style>
<div class=a style="top:26px"></div><div class=n style="top:34px">chessfan42 <i>(1523)</i></div>
<div class=a style="top:560px"></div><div class=n style="top:568px">me_myself7 <i>(1488)</i></div><div id=b></div><div id=m>Game over</div>
<script>
const b=document.getElementById('b');if(WILD){const f=document.createElement('div');f.id='fx';f.innerHTML='<div class=t></div><div class=r></div>'+Array.from({length:40},(_,i)=>`<i style="left:${i*137%480}px;top:${i*211%480}px;animation-delay:-${i%10/5}s"></i>`).join('');document.body.append(f);window.STAR=1}let v=-1,drag=null,at={};
const F=FLIP;const xy=q=>F?[(7-q%8)*60,(q>>3)*60]:[(q%8)*60,(7-(q>>3))*60];const say=(p,d)=>fetch(p,{method:'POST',body:JSON.stringify(d)}).then(r=>r.json()).then(draw);
const sq=e=>{const r=b.getBoundingClientRect();const c=Math.floor((e.clientX-r.left)/60),w=Math.floor((e.clientY-r.top)/60);return F?7-c+8*w:c+8*(7-w)};
function draw(s){if(s.v===v)return;v=s.v;b.innerHTML='';at={};
 for(let q=0;q<64;q++){const e=document.createElement('div');e.className='s';const[x,y]=xy(q);e.style.transform=`translate(${x}px,${y}px)`;
  const dark=((q%8)+(q>>3))%2==0,hot=s.last.includes(q)||q===s.sel;e.style.background=hot?(dark?'#b9ca43':'#f5f682'):(dark?'#739552':'#ebecd0');b.append(e)}
 for(const q of s.dots){const e=document.createElement('div');e.className='d';const[x,y]=xy(q);e.style.transform=`translate(${x}px,${y}px)`;b.append(e)}
 for(const[q,k]of Object.entries(s.men)){const e=document.createElement('img');e.className='p';e.src='/'+k+'.svg';const moved=s.anim&&+q===s.last[1];
  const put=z=>{const[x,y]=xy(z);e.style.transform=`translate(${x}px,${y}px)`};put(moved?s.last[0]:+q);b.append(e);at[q]=e;if(moved){requestAnimationFrame(()=>requestAnimationFrame(()=>put(+q)));if(s.reply)e.addEventListener('transitionend',()=>fetch('/landed',{method:'POST',body:'{}'}))}}
 if(s.over)setTimeout(()=>document.getElementById('m').style.display='block',POPUP)}
addEventListener('mousedown',e=>{const q=sq(e);const r=b.getBoundingClientRect(),inside=e.clientX>r.left&&e.clientX<r.right&&e.clientY>r.top&&e.clientY<r.bottom;
 drag=inside&&at[q]?[q,at[q],e.clientX,e.clientY]:null;say('/press',{q:inside?q:-1,f:document.hasFocus()})});
addEventListener('mousemove',e=>{if(drag&&e.buttons){const[x,y]=xy(drag[0]);const m=at[drag[0]]||drag[1];m.style.transition='none';m.style.zIndex=9;m.style.transform=`translate(${x+e.clientX-drag[2]}px,${y+e.clientY-drag[3]}px)`}});
addEventListener('mouseup',e=>{if(drag&&sq(e)!==drag[0])say('/drop',{q:sq(e)});drag=null});
let had=null;setInterval(()=>{const f=document.hasFocus();if(f!==had){had=f;fetch('/focus',{method:'POST',body:JSON.stringify({f})})}fetch('/state').then(r=>r.json()).then(draw)},100);
</script>""".replace("WILD", "false" if LOSE else "true").replace("FLIP", "true" if BLACK else "false").replace("POPUP", "500" if BLACK else "450" if LOSE else "1500")

anim, version = False, 0
def state():
    global due, version, anim
    if due and time.time() > due:
        due = None
        if B.is_game_over(): log("over", B.result())
        else:
            r = REPLY.get(B.root().variation_san(B.move_stack).split()[-1]) if B.ply() < 13 and B.move_stack and not BLACK else None
            try: m = B.parse_san(r) if r else None
            except ValueError: m = None
            m = m or sorted(B.legal_moves, key=str)[0]
            log("reply", B.san(m)); B.push(m); version += 1; anim = True
    last = [B.peek().from_square, B.peek().to_square] if B.move_stack else []
    return dict(v=version, men={q: ("w" if p.color else "b") + p.symbol().upper() for q, p in B.piece_map().items()},
                last=last, sel=sel, anim=anim, reply=anim and due is None, over=B.is_game_over(),
                dots=[m.to_square for m in B.legal_moves if m.from_square == sel] if sel is not None else [])
def go(q, slide):
    global sel, due, version, anim
    try: m = B.find_move(sel, q)
    except ValueError: return False
    log("move", B.san(m)); B.push(m); sel = None; due = time.time() + .9; version += 1; anim = slide
    return True
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def out(self, body, kind):
        body = body.encode(); self.send_response(200); self.send_header("Content-Type", kind); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        if self.path == "/state": self.out(json.dumps(state()), "application/json")
        elif self.path.endswith(".svg"):
            k = self.path[1:3]; self.out(chess.svg.piece(chess.Piece.from_symbol(k[1] if k[0] == "w" else k[1].lower())), "image/svg+xml")
        else: log("page opened") if self.path == "/" else 0; self.out(PAGE, "text/html")
    def do_POST(self):
        global sel, version, anim
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/focus": log("FOCUS", d["f"])
        elif self.path == "/landed": log("landed")
        else:
            q = d["q"]; log(self.path[1:], chess.square_name(q) if q >= 0 else "page", d.get("f", ""))
            if q >= 0 and not (sel is not None and q != sel and go(q, self.path == "/press")) and self.path == "/press":
                p = B.piece_at(q); sel = q if p and p.color == B.turn else None; version += 1; anim = False
        self.out(json.dumps(state()), "application/json")
class Server(ThreadingHTTPServer):
    request_queue_size = 64
    def server_bind(self):  # the usual one looks up this computer's name on the network, and macOS asks about that
        socketserver.TCPServer.server_bind(self); self.server_name, self.server_port = self.server_address
Server(("127.0.0.1", 8123), H).serve_forever()
