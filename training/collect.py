"""Turn folders of piece images into one training file.

Usage: collect.py FOLDER, where FOLDER/lila is a checkout of lichess-org/lila
(only public/piece is needed) and FOLDER/cc/<set>/wp.png ... are other sets.
Writes FOLDER/pieces_all.npz and an overview, FOLDER/sheet.png.
"""
import os,sys; os.environ["QT_QPA_PLATFORM"]="offscreen"
import numpy as np,cv2,glob
from PySide6.QtGui import QGuiApplication,QImage,QPainter,QColor
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtCore import QRectF,Qt
app=QGuiApplication([]); S=sys.argv[1]; N=96; P="PNBRQKpnbrqk"
names,data=[],[]
for d in sorted(glob.glob(S+"/lila/public/piece/*")):
    out=[]
    for s in P:
        f=f"{d}/{'w' if s.isupper() else 'b'}{s.upper()}.svg"
        if not os.path.exists(f): 
            alt=glob.glob(f[:-4]+".*"); 
            if not alt: break
            i=cv2.imread(alt[0],-1)
            if i is None or i.ndim<3 or i.shape[2]<4: break
            out.append(cv2.resize(i,(N,N),interpolation=cv2.INTER_AREA)); continue
        r=QSvgRenderer(f); im=QImage(N,N,QImage.Format_ARGB32); im.fill(0); p=QPainter(im); p.setRenderHint(QPainter.Antialiasing); r.setAspectRatioMode(Qt.KeepAspectRatio); r.render(p,QRectF(0,0,N,N)); p.end()
        out.append(np.frombuffer(im.constBits(),np.uint8).reshape(N,N,4).copy())
    if len(out)==12: names.append("li/"+os.path.basename(d)); data.append(out)
    else: print("skip",d)
for d in sorted(glob.glob(S+"/cc/*/")):
    out=[]
    for s in P:
        i=cv2.imread(f"{d}{'w' if s.isupper() else 'b'}{s.lower()}.png",-1)
        if i is None or i.ndim<3: break
        if i.shape[2]==3: i=np.dstack([i,np.full(i.shape[:2],255,np.uint8)])
        h,w=i.shape[:2]
        if h!=w: m=max(h,w); j=np.zeros((m,m,4),np.uint8); j[m-h:,(m-w)//2:(m-w)//2+w]=i; i=j
        out.append(cv2.resize(i,(N,N),interpolation=cv2.INTER_AREA))
    if len(out)==12: names.append("cc/"+d.split("/")[-2]); data.append(out)
    else: print("skip",d)
D=np.array(data,np.uint8); print(D.shape); np.savez_compressed(S+"/pieces_all.npz",names=np.array(names),d=D)
T=48; rows=[]
for n,s in zip(names,D):
    r=np.zeros((T,T*12+110,3),np.uint8)+30; cv2.putText(r,n[:16],(2,28),0,.38,(255,255,255),1)
    for k in range(12):
        c=cv2.resize(s[k],(T,T),interpolation=cv2.INTER_AREA).astype(float); a=c[:,:,3:]/255; bg=np.array([82,149,115.]) if k%2 else np.array([208,236,235.]); r[:,110+k*T:110+k*T+T]=c[:,:,:3]*a+bg*(1-a)
    rows.append(r)
while len(rows)%3: rows.append(rows[0]*0)
h=len(rows)//3; cv2.imwrite(S+"/sheet.png",np.hstack([np.vstack(rows[i*h:i*h+h]) for i in range(3)]))
