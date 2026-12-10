"""The training examples (copy-paste): a clean real sign (``harvest.py``), resized, worn and stretched, pasted at the left of a real head of a real
crop (train and dev of pasajes only), over staff lines, palos, slurs and other pasted signs. The box is known by construction. A few come from the
Verovio crops of ``aitu_ocr/synth`` (box only). Run it to see 48 of them (``net/gen.png``)."""
import json,glob,cv2,numpy as np,random,sys,os
from pathlib import Path
cv2.setNumThreads(1)
G='/mnt/ssd2/aimpromptu/ocr/granular/'; N=G+'alteraciones-trial/net/'
KINDS=['#','b','n','x','bb']; W,H=128,160
BAD={8,10,107,132,262,274,390,394}
ANCH={'#':.5,'n':.5,'b':.70,'x':.5,'bb':.70}
def load_glyphs():
    L=json.load(open(N+'glyphs.json')); out={k:[] for k in KINDS}
    for i,o in enumerate(L):
        if i in BAD: continue
        g=cv2.imread(N+'glyphs/'+o['file'],0); out[o['kind']].append((g,o['pdf']))
    return out
class BG:
    """the crops (train/dev): image, heads, signs"""
    def __init__(self,limit=None,exclude=()):
        sys.path.insert(0,'ocr')
        from lab.granular import tiles as t
        self.C=[]
        for f in sorted(glob.glob(G+'match/units/*.json'))[:limit]:
            cid=Path(f).stem; pdf=cid.split('__p0')[0]
            if pdf in exclude: continue
            o,_=t.load_ocr(cid)
            if not o or 'heads' not in o: continue
            im=cv2.imread(str(t.CROPS/t._crop_rows()[cid]['image']),0)
            hs=[(h['x'],h['y'],h['w'],h['h']) for h in o['heads'] if h['x']>40]
            if not hs: continue
            sg=np.array([(s['x'],s['y']) for s in o.get('signs',[])]).reshape(-1,2)
            self.C.append((im,hs,sg,pdf))
class VER:
    def __init__(self):
        self.L=[]
        K={'accid_flat':'b','accid_natural':'n','accid_sharp':'#','accid_dsharp':'x','accid_dflat':'bb'}
        S='/mnt/ssd2/aimpromptu/ocr/synth/set-a1'
        for f in sorted(glob.glob(S+'/labels/*.json')):
            st=Path(f).stem
            if int(st[-6:])%5==0: continue
            d=json.load(open(f)); H_={}
            for o in d['objects']:
                if o['cls'].startswith('head') and o.get('ann'): H_[json.dumps({k:o['ann'].get(k) for k in('line','part','unit','head')})]=o
            for o in d['objects']:
                if o['cls'] in K and not o.get('clipped') and o.get('ann'):
                    h=H_.get(json.dumps({k:o['ann'].get(k) for k in('line','part','unit','head')}))
                    if h: self.L.append((f'{S}/images/{st}.png',K[o['cls']],o['box'],h['c'][1]))
def warp(g,R,small):
    h,w=g.shape
    s=R.uniform(.88,1.14)*(R.uniform(.6,.82) if small else 1); sx,sy=s*R.uniform(.94,1.06),s*R.uniform(.94,1.06)
    if h>1.6*w and R.random()<.2: sy*=R.uniform(1.05,1.3)
    a=R.gauss(0,.02); sh=R.gauss(0,.03); p=6
    M=np.array([[sx,sh+a,0],[-a,sy,0]],np.float32); c=M[:,:2]@np.array([w/2,h/2]); nw,nh=int(w*sx)+2*p+6,int(h*sy)+2*p+6
    M[:,2]=np.array([nw/2,nh/2])-c+np.array([R.random(),R.random()])
    o=cv2.warpAffine(g,M,(nw,nh),flags=cv2.INTER_AREA if s<.8 else cv2.INTER_LINEAR,borderValue=255)
    r=R.random()
    if r<.2: o=cv2.erode(o,np.ones((2,2)))
    elif r<.3: o=cv2.dilate(o,np.ones((2,2)) if R.random()<.5 else np.ones((1,2)))
    if R.random()<.15:
        for _ in range(R.randint(1,4)):
            y,x=R.randrange(nh),R.randrange(nw); cv2.circle(o,(x,y),R.randint(1,2),255,-1)
    return o
def stretch(g,R):
    """longer or shorter strokes: a row near the top and one near the bottom end repeated (where the sign is thin strokes)"""
    ys=np.nonzero((g<150).any(1))[0]; a,b=ys[0],ys[-1]; n=len(ys); t,u=R.randint(0,max(1,n//6)),R.randint(0,max(1,n//6))
    i,j=a+max(3,n//9),b-max(3,n//9)
    return np.vstack([g[:i],np.repeat(g[i:i+1],t,0),g[i:j],np.repeat(g[j:j+1],u,0),g[j:]])
def glyph(Gl,kind,pdf,R,small):
    def pick(k):
        L=Gl[k]; same=[x for x in L if x[1]==pdf]
        g=R.choice(same if same and R.random()<.5 else L)[0]
        return g
    if kind=='bb':
        g=pick('b'); h,w=g.shape; st=max(6,int(w*R.uniform(.62,1.05))); o=np.full((h,w+st),255,np.uint8); o[:,:w]=g; o[:,st:st+w]=np.minimum(o[:,st:st+w],g); g=o
    elif kind=='x':
        g=pick('x')
        for _ in range(R.randrange(4)): g=np.rot90(g)
        if R.random()<.5: g=g[:,::-1]
        g=g.copy()
        if R.random()<.15:
            q=R.randint(20,28); r=R.randint(4,6); g=np.full((q,q),255,np.uint8)
            for cx in(r,q-r-1):
                for cy in(r,q-r-1): cv2.circle(g,(cx,cy),r,0,-1)
    else:
        g=pick(kind)
        if kind in '#n' and R.random()<.3: g=stretch(g,R)
    return warp(g,R,small)
def crop(im,x0,y0,fill=255):
    h,w=im.shape; o=np.full((H,W),fill,np.uint8); a,b=max(0,x0),max(0,y0); c,d=min(w,x0+W),min(h,y0+H)
    if c>a and d>b: o[b-y0:d-y0,a-x0:c-x0]=im[b:d,a:c]
    return o
def planes(p,kind,hy):
    x=np.zeros((7,H,W),np.float32); x[0]=(255-p.astype(np.float32))/255
    x[1]=np.exp(-((np.arange(H)-hy)/6.)**2)[:,None]; x[2+KINDS.index(kind)]=1
    return x
def jit(R):
    s=4 if R.random()<.85 else 10
    return R.gauss(0,s),R.gauss(0,s)
def composite(Gl,bg,R):
    for _ in range(60):
        im,hs,sg,pdf=R.choice(bg.C); hx,hy,hw,hh=R.choice(hs)
        kind=R.choices(KINDS,[.27,.24,.31,.12,.06])[0]; small=R.random()<.13
        g=glyph(Gl,kind,pdf,R,small); m=g<150
        if m.sum()<60: continue
        ys,xs=np.nonzero(m); gx0,gy0,gx1,gy1=xs.min(),ys.min(),xs.max()+1,ys.max()+1; gw,gh=gx1-gx0,gy1-gy0
        gap=R.uniform(-4,14) if R.random()<.72 else R.uniform(14,85)
        X=int(round(hx-hw/2-gap-gw)); Y=int(round(hy-ANCH[kind]*gh+R.gauss(0,3.5)))
        cx,cy=X+gw/2,Y+gh/2
        if len(sg) and (np.hypot((sg[:,0]-cx)*1.3,(sg[:,1]-cy)*.8)<24).any(): continue
        jx,jy=jit(R)
        if kind=='bb': jx+=R.choice([0,0,gw*.22,-gw*.2])
        x0,y0=int(cx+jx-W/2),int(cy+jy-H/2)
        if X-x0<3 or Y-y0<3 or X+gw-x0>W-3 or Y+gh-y0>H-3: continue
        p=crop(im,x0,y0); sub=np.zeros((H,W),bool)
        def paste(g,ox,oy):
            a=max(0,ox);b=max(0,oy);c=min(W,ox+g.shape[1]);d=min(H,oy+g.shape[0])
            if c>a and d>b: p[b:d,a:c]=np.minimum(p[b:d,a:c],g[b-oy:d-oy,a-ox:c-ox])
        before=p.copy()
        if R.random()<.5:
            for _ in range(R.randint(1,2)):
                g2=glyph(Gl,R.choices(KINDS,[.3,.3,.3,.07,.03])[0],pdf,R,small)
                sgn=R.choice([-1,1]); dx=R.choice([-1,1])*R.uniform(gw*.7,gw+18); dy=sgn*R.uniform(0,84)
                if R.random()<.3: dx=R.uniform(-10,10); dy=sgn*R.uniform(gh*.85,gh+24)
                paste(g2,int(cx-x0+dx-g2.shape[1]/2),int(cy-y0+dy-g2.shape[0]/2))
        ox,oy=X-x0-gx0,Y-y0-gy0
        sub=np.zeros((H,W),bool); sub[oy+gy0:oy+gy1,ox+gx0:ox+gx1]=m[gy0:gy1,gx0:gx1]
        if (p[sub]<150).mean()>.5: continue
        paste(g,ox,oy)
        return p,kind,hy-y0,[X-x0,Y-y0,X-x0+gw,Y-y0+gh],sub
    raise RuntimeError
_ic={}
def verovio(V,R):
    while True:
        f,kind,b,hy=R.choice(V.L)
        if f not in _ic:
            if len(_ic)>300: _ic.clear()
            _ic[f]=cv2.imread(f,0)
        im=_ic[f]; cx,cy=(b[0]+b[2])/2,(b[1]+b[3])/2; jx,jy=jit(R); x0,y0=int(cx+jx-W/2),int(cy+jy-H/2)
        q=[b[0]-x0,b[1]-y0,b[2]-x0,b[3]-y0]
        if min(q)<2 or q[2]>W-2 or q[3]>H-2: continue
        return crop(im,x0,y0),kind,hy-y0,[int(round(v)) for v in q],None
def damage(p,R):
    r=R.random(); q=p.astype(np.float32)
    if r<.25: q=cv2.GaussianBlur(q,(0,0),R.uniform(.4,1.1))
    if R.random()<.15: # low resolution scan
        f=R.uniform(.35,.7); q=cv2.resize(cv2.resize(q,None,fx=f,fy=f,interpolation=cv2.INTER_AREA),(W,H),interpolation=R.choice([cv2.INTER_LINEAR,cv2.INTER_NEAREST,cv2.INTER_CUBIC]))
    if R.random()<.25: q=255-(255-q)*R.uniform(.5,1)
    if R.random()<.2: q=q+np.random.default_rng(R.randrange(1<<30)).normal(0,R.uniform(2,12),q.shape)
    if R.random()<.1: q=np.where(q<R.uniform(110,170),0,255)
    return np.clip(q,0,255).astype(np.uint8)
class Gen:
    def __init__(self,bg,V,Gl,pv=.2): self.bg,self.V,self.Gl,self.pv=bg,V,Gl,pv
    def __call__(self,R):
        p,k,hy,b,m=verovio(self.V,R) if R.random()<self.pv else composite(self.Gl,self.bg,R)
        p=damage(p,R)
        if R.random()<.05: hy=hy+R.gauss(0,8)
        return planes(p,k,hy),np.array([b[0],b[1],b[2]-1,b[3]-1],np.int64),(m if m is not None else np.zeros((H,W),bool)),m is not None,k
if __name__=='__main__':
    R=random.Random(1); bg=BG(limit=150); V=VER(); Gl=load_glyphs(); print(len(bg.C),len(V.L),{k:len(v) for k,v in Gl.items()})
    gen=Gen(bg,V,Gl); import time; t=time.time(); cells=[]
    for i in range(48):
        x,b,m,hm,k=gen(R); c=cv2.cvtColor((255-x[0]*255).astype(np.uint8),cv2.COLOR_GRAY2BGR)
        if hm: c[m]=c[m]*.5+np.array([0,0,127])
        c=cv2.resize(c,None,fx=1.5,fy=1.5); cv2.rectangle(c,(int(b[0]*1.5)-1,int(b[1]*1.5)-1),(int((b[2]+1)*1.5),int((b[3]+1)*1.5)),(0,90,230),1); cv2.putText(c,k,(3,14),0,.5,(200,0,0),1); cells.append(cv2.copyMakeBorder(c,1,1,1,1,cv2.BORDER_CONSTANT,value=0))
    print((time.time()-t)/48)
    cv2.imwrite(N+'gen.png',np.vstack([np.hstack(cells[i:i+12]) for i in range(0,48,12)]))
