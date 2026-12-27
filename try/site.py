# fake site: names+ratings, click-select highlight + dots, drag, scripted Caro-Kann replies
import sys,time,os; H=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[H+'/..',H+'/../tests']
import chess
from PySide6.QtWidgets import QApplication,QWidget
from PySide6.QtGui import QPainter,QImage,QColor,QFont,QFontDatabase
from PySide6.QtCore import QTimer,Qt,QRectF,QByteArray
from PySide6.QtSvg import QSvgRenderer
import chess.svg
from conftest import draw
from chess_recorder.vision import square_at,cell_of
app=QApplication([])
fam=QFont().family()
REPLY={"e4":"c6","d4":"d5","Nc3":"dxe4","Nxe4":"Nf6","Ng5":"h6","Nxf7":"Kxf7"}
class W(QWidget):
    def __init__(s):
        super().__init__(); s.b=chess.Board(); s.sel=s.drag=None; s.setWindowFlags(Qt.FramelessWindowHint); s.setGeometry(60,30,800,710)
    def paintEvent(s,e):
        im=draw(s.b,True,480,"green"); q=QImage(im.tobytes(),480,480,480*3,QImage.Format_BGR888)
        p=QPainter(s); p.setRenderHint(QPainter.Antialiasing); p.fillRect(s.rect(),QColor("#302e2b")); p.drawImage(70,110,q)
        for y,n,r in ((70,"chessfan42","(1523)"),(606,"me_myself7","(1488)")):
            p.fillRect(70,y,34,34,QColor("#8a8886")); f=QFont(fam); f.setPixelSize(15); p.setFont(f)
            p.setPen(QColor("#ffffff")); p.drawText(112,y+16,n); w=p.fontMetrics().horizontalAdvance(n+" ")
            p.setPen(QColor("#a7a6a2")); p.drawText(112+w,y+16,r); f.setPixelSize(22); p.setFont(f); p.setPen(QColor("#fff")); p.drawText(470,y+24,"9:41")
        if s.sel is not None:
            c,r=cell_of(s.sel,True); p.fillRect(QRectF(70+c*60,110+r*60,60,60),QColor("#b9ca43")); pc=s.b.piece_at(s.sel)
            if pc and not s.drag: QSvgRenderer(QByteArray(chess.svg.piece(pc).encode())).render(p,QRectF(70+c*60,110+r*60,60,60))
            p.setPen(Qt.NoPen); p.setBrush(QColor(0,0,0,36))
            for m in s.b.legal_moves:
                if m.from_square==s.sel: c,r=cell_of(m.to_square,True); p.drawEllipse(QRectF(70+c*60+27,110+r*60+20,20,20))
            if pc and s.drag: QSvgRenderer(QByteArray(chess.svg.piece(pc).encode())).render(p,QRectF(s.drag.x()-30,s.drag.y()-30,60,60))
    def at(s,e): return square_at(int((e.position().y()-110)//60)*8+int((e.position().x()-70)//60),True)
    def go(s,q):
        try: s.b.push(s.b.find_move(s.sel,q))
        except Exception as x: s.sel=None; s.update(); return False
        b=s.b.copy(); m=b.pop(); san=b.san(m); print(f"{time.time():.2f} SITE move {san}",flush=True); s.sel=None; s.update(); QTimer.singleShot(900,lambda:s.reply(san)); return True
    def mousePressEvent(s,e):
        q=s.at(e); print(f"{time.time():.2f} SITE press {chess.square_name(q)}",flush=True)
        if s.sel is not None and s.go(q): return
        s.sel=q if s.b.piece_at(q) and s.b.piece_at(q).color==s.b.turn else None; s.update()
    def mouseMoveEvent(s,e):
        if s.sel is not None: s.drag=e.position(); s.update()
    def mouseReleaseEvent(s,e):
        d,s.drag=s.drag,None
        if d is not None and s.sel is not None and s.at(e)!=s.sel: s.go(s.at(e))
        s.update()
    def reply(s,san):
        r=REPLY.get(san)
        if s.b.is_game_over(): print(f"{time.time():.2f} SITE over {s.b.result()}",flush=True); return
        m=s.b.parse_san(r) if r and s.b.ply()<14 else sorted(s.b.legal_moves,key=str)[0]
        print(f"{time.time():.2f} SITE reply {s.b.san(m)}",flush=True); s.b.push(m); s.update()
w=W(); w.show(); w.raise_(); w.activateWindow(); QTimer.singleShot(1500,lambda:print(f"{time.time():.2f} SITE up",flush=True)); app.exec()
