"""Train the piece classifier.

Usage: train.py pieces.npz BOARDS out.onnx minutes [held,out,sets]
BOARDS is a folder with pictures of empty boards, such as wood and marble.
"""
import sys,time,math,glob
import cv2,numpy as np,torch,torch.nn as nn,torch.nn.functional as F
torch.set_num_threads(3); torch.manual_seed(1)
src,boards,out,minutes=sys.argv[1],sys.argv[2],sys.argv[3],float(sys.argv[4]); held=set(sys.argv[5].split(",")) if len(sys.argv)>5 else set()
z=np.load(src); names=[str(n) for n in z["names"]]; bad={"li/disguised","li/firi","li/caliente"}
D=torch.from_numpy(z["d"][...,[0,1,2,3]]).permute(0,1,4,2,3).float()/255
tr=[i for i,n in enumerate(names) if n not in bad|held]; te=[i for i,n in enumerate(names) if n in held]
print(len(tr),"train sets",len(te),"held out",flush=True)
hexs="f0d9b5 b58863 ebecd0 739552 dee3e6 8ca2ad ececd7 4d6d92 e8e9b7 7d945d ffffdd 86a666 d9e4e8 7b9db2 f0f1f0 8476ba ccb7ae 706677 e6e6e6 aaaaaa ead9b5 a97a65 b8b8b8 757575 f3f3f4 6a9b41 d18b47 ffce9e c3a082 efe7d3 2b2b2b 4a4a4a 648b4b eeeed2 769656".split()
PAL=torch.tensor([[int(h[i:i+2],16)/255 for i in(4,2,0)] for h in hexs])
def squares(path):  # all 64, and again a little off, as when a board isn't found to the pixel
    i=cv2.resize(cv2.imread(path),(480,480),interpolation=cv2.INTER_AREA); i=cv2.copyMakeBorder(i,4,4,4,4,cv2.BORDER_REPLICATE)
    return [cv2.resize(i[4+60*r+dy:64+60*r+dy,4+60*c+dx:64+60*c+dx],(48,48),interpolation=cv2.INTER_AREA) for dx,dy in((0,0),(3,-2),(-3,3)) for r in range(8) for c in range(8)]
BOARDS=[torch.from_numpy(np.array(squares(f))).permute(0,3,1,2).float()/255 for f in sorted(glob.glob(boards+"/*"))]; TEX=torch.stack(BOARDS); print(len(TEX),"boards",flush=True)
yy,xx=torch.meshgrid(torch.linspace(-1,1,48),torch.linspace(-1,1,48),indexing="ij"); rr=(xx**2+yy**2).sqrt()
R=lambda n,a,b:torch.rand(n,1,1,1)*(b-a)+a
def batch(sets,n,hard=True):
    y=torch.where(torch.rand(n)<.16,12,torch.randint(0,12,(n,))); s=torch.tensor(sets)[torch.randint(0,len(sets),(n,))]
    c=PAL[torch.randint(0,len(PAL),(n,))]; rnd=torch.rand(n)<.25; c=torch.where(rnd[:,None],torch.rand(n,3)*.8+.2,c); bg=c[:,:,None,None].expand(n,3,48,48)
    pic=torch.rand(n,1,1,1)<.45; bg=torch.where(pic,TEX[torch.randint(0,len(TEX),(n,)),torch.randint(0,TEX.shape[1],(n,))],bg)
    # sometimes another colour or contrast, so that it learns wood and not these woods
    bg=torch.where(pic&(torch.rand(n,1,1,1)<.5),((bg-.5)*R(n,.7,1.4)+.5+(torch.rand(n,3,1,1)-.5)*.3).clamp(0,1),bg)
    grad=(xx[None,None]*R(n,-1,1)+yy[None,None]*R(n,-1,1)); bg=bg+grad*R(n,0,.05)+F.interpolate(torch.randn(n,1,6,48),size=(48,48))*R(n,0,.03)*(torch.rand(n,1,1,1)<.3)
    hl=torch.tensor([[.2,1,1],[.4,.9,.6],[.9,.7,.3],[.3,.3,.95],[.3,.8,.4]])[torch.randint(0,5,(n,))][:,:,None,None]; a=R(n,.2,.6)*(torch.rand(n,1,1,1)<.25); bg=bg*(1-a)+hl*a
    # move dots, capture rings, corner labels
    dot=(rr[None,None]<R(n,.2,.4)).float()*R(n,.1,.35)*(torch.rand(n,1,1,1)<.12); bg=bg*(1-dot)
    ring=((rr[None,None]>R(n,.72,.9))&(rr[None,None]<R(n,.95,1.45))).float()*R(n,.1,.35)*(torch.rand(n,1,1,1)<.07); bg=bg*(1-ring)
    lab=F.interpolate((torch.rand(n,1,4,3)<.55).float(),size=(8,6)); L=torch.zeros(n,1,48,48); L[:,:,2:10,1:7]=lab*(torch.rand(n,1,1,1)<.2); L[:,:,38:46,40:46]+=lab*(torch.rand(n,1,1,1)<.2); lc=PAL[torch.randint(0,len(PAL),(n,))][:,:,None,None]; bg=bg*(1-L)+lc*L
    sp=D[s,y.clamp(max=11)]; sc=torch.rand(n)*.32+.94; th=torch.zeros(n,2,3); th[:,0,0]=sc;th[:,1,1]=sc; th[:,:,2]=(torch.rand(n,2)-.5)*.14
    pm=torch.cat([sp[:,:3]*sp[:,3:],sp[:,3:]],1); pm=F.grid_sample(pm,F.affine_grid(th,(n,4,48,48),align_corners=False),align_corners=False); on=(y<12).float()[:,None,None,None]; pm=pm*on
    im=bg*(1-pm[:,3:])+pm[:,:3]
    k=n//3
    r=int(torch.randint(24,46,(1,))); im=torch.cat([F.interpolate(F.interpolate(im[:k],size=(r,r),mode="bilinear",antialias=True,align_corners=False),size=(48,48),mode="bilinear",align_corners=False),im[k:]])
    im=(im-.5)*R(n,.85,1.12)+.5+R(n,-.06,.06)+torch.randn(n,3,1,1)*.015+torch.randn_like(im)*R(n,0,.025)
    return im.clamp(0,1),y
def cb(i,o,s): return nn.Sequential(nn.Conv2d(i,o,3,s,1,bias=False),nn.BatchNorm2d(o),nn.ReLU())
class Net(nn.Module):
    def __init__(s):
        super().__init__(); s.f=nn.Sequential(cb(3,24,2),cb(24,48,2),cb(48,64,1),nn.MaxPool2d(2),cb(64,96,1),nn.MaxPool2d(2),nn.Flatten(),nn.Dropout(.25),nn.Linear(96*9,96),nn.ReLU(),nn.Linear(96,13))
    def forward(s,x): return s.f((x-.5)*4)
m=Net(); print(sum(p.numel() for p in m.parameters()),"params",flush=True)
opt=torch.optim.AdamW(m.parameters(),1e-3,weight_decay=1e-2); t0=time.time(); step=0; T=minutes*60
while (el:=time.time()-t0)<T:
    f=el/T; lr=3e-3*min(1,step/100+.05)*(.5*(1+math.cos(math.pi*f))+.01)
    for g in opt.param_groups:g["lr"]=lr
    x,y=batch(tr,256); loss=F.cross_entropy(m(x),y,label_smoothing=.03); opt.zero_grad(); loss.backward(); opt.step(); step+=1
    if step%200==0: print(step,round(el),round(loss.item(),3),flush=True)
m.eval()
with torch.no_grad():
    for lab,ss in(("train",tr),("held",te)):
        if not ss: continue
        tot=0
        for i in ss:
            x,y=batch([i],600); a=(m(x).argmax(1)==y).float().mean().item(); tot+=a
            if lab=="held" or a<.97: print(lab,names[i],round(a,4))
        print(lab,"mean",round(tot/len(ss),4),flush=True)
torch.save(m.state_dict(),out+".pt")
torch.onnx.export(m,torch.zeros(1,3,48,48),out,opset_version=13,dynamo=False,input_names=["cells"],output_names=["scores"],dynamic_axes={"cells":{0:"n"},"scores":{0:"n"}})
print("saved",step)
