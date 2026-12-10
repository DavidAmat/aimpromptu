"""Trains the network (GPU through kb-compute, about 12 minutes):

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python ocr/lab/granular/signnet/train.py --steps 14000 --out all

``--hold a,b``: prints left out of the training, measured every 1 000 steps. Weights: /mnt/ssd2/aimpromptu/ocr/models/signnet/<out>.pt"""
import sys,time,random,argparse,json; sys.path.insert(0,sys.path[0])
import numpy as np,torch,torch.nn.functional as F
from torch.utils.data import IterableDataset,DataLoader
import data as D
from model import SignNet
a=argparse.ArgumentParser(); a.add_argument('--steps',type=int,default=12000); a.add_argument('--out',default='a'); a.add_argument('--hold',default=''); a.add_argument('--pv',type=float,default=.08); a.add_argument('--bs',type=int,default=64); a=a.parse_args()
hold=tuple(x for x in a.hold.split(',') if x)
bg=D.BG(exclude=hold); V=D.VER(); Gl=D.load_glyphs(); Gh={k:[x for x in v if x[1] in hold] for k,v in Gl.items()}; Gl={k:[x for x in v if x[1] not in hold or k=='x'] for k,v in Gl.items()}
print(len(bg.C),{k:len(v) for k,v in Gl.items()},flush=True)
class DS(IterableDataset):
    def __iter__(self):
        w=torch.utils.data.get_worker_info(); R=random.Random(w.seed); g=D.Gen(bg,V,Gl,a.pv)
        while True:
            x,b,m,hm,k=g(R); yield x,b,m,hm
def test_set(n=600):
    if not hold: return None
    b2=D.BG(); b2.C=[c for c in b2.C if c[3] in hold]; G2={k:(v if len(v)>=3 else Gl[k]) for k,v in Gh.items()}; g=D.Gen(b2,V,G2,0); R=random.Random(9); return [g(R) for _ in range(n)]
TS=test_set()
def loss_fn(o,b,m,hm):
    ml,ex,ey=o; L=0
    for t,e in((b[:,0],ex[:,0]),(b[:,2],ex[:,1]),(b[:,1],ey[:,0]),(b[:,3],ey[:,1])):
        n=e.shape[1]; pos=torch.arange(n,device=e.device)[None]; tg=torch.exp(-((pos-t[:,None])/.8)**2); tg=tg/tg.sum(1,keepdim=True); L=L-(tg*F.log_softmax(e.float(),1)).sum(1).mean()
    ml=ml.float()
    if hm.any():
        x,y=ml[hm],m[hm].float(); bce=F.binary_cross_entropy_with_logits(x,y); p=torch.sigmoid(x); dice=1-(2*(p*y).sum((1,2))+1)/(p.sum((1,2))+y.sum((1,2))+1); L=L+20*bce+2*dice.mean()
    return L
@torch.no_grad()
def evaluate(net):
    net.eval(); E=[];K=[]
    for i in range(0,len(TS),100):
        x=torch.tensor(np.stack([t[0] for t in TS[i:i+100]])).cuda(); ml,ex,ey=net(x); p=torch.stack([ex[:,0].argmax(1),ey[:,0].argmax(1),ex[:,1].argmax(1),ey[:,1].argmax(1)],1).cpu().numpy(); E.append(p-np.stack([t[1] for t in TS[i:i+100]]))
    e=np.abs(np.concatenate(E)).max(1); net.train(); k=np.array([t[4] for t in TS])
    return f"held-out worst side: median {np.median(e):.1f} p95 {np.percentile(e,95):.1f} <=1 {np.mean(e<=1):.3f} <=2 {np.mean(e<=2):.3f} <=3 {np.mean(e<=3):.3f} | "+' '.join(f"{q} {np.mean(e[k==q]<=2):.2f}" for q in D.KINDS)
torch.backends.cudnn.benchmark=True
net=SignNet().cuda(); opt=torch.optim.AdamW(net.parameters(),2e-3,weight_decay=1e-4); sch=torch.optim.lr_scheduler.OneCycleLR(opt,3e-3,a.steps,pct_start=.1)
dl=iter(DataLoader(DS(),batch_size=a.bs,num_workers=8,persistent_workers=True,prefetch_factor=4,pin_memory=True)); t=time.time(); run=0
for s in range(1,a.steps+1):
    x,b,m,hm=[v.cuda(non_blocking=True) for v in next(dl)]
    with torch.autocast('cuda',dtype=torch.bfloat16): o=net(x)
    l=loss_fn(o,b,m,hm); opt.zero_grad(); l.backward(); torch.nn.utils.clip_grad_norm_(net.parameters(),5.); opt.step(); sch.step(); run=.98*run+.02*l.item() if s>1 else l.item()
    if s%1000==0 or s==200: print(s,f"{run:.2f} {time.time()-t:.0f}s",evaluate(net) if TS else '',flush=True); torch.save(net.state_dict(),f'/mnt/ssd2/aimpromptu/ocr/models/signnet/{a.out}.pt')
