"""The network of ``lab/granular/alteraciones.py``: a U-Net that marks THE sign's ink, and from it the sign's four sides. Own code and weights (1.6 M)."""
import torch,torch.nn as nn,torch.nn.functional as F
def cb(i,o): return nn.Sequential(nn.Conv2d(i,o,3,padding=1,bias=False),nn.BatchNorm2d(o),nn.ReLU(True),nn.Conv2d(o,o,3,padding=1,bias=False),nn.BatchNorm2d(o),nn.ReLU(True))
class SignNet(nn.Module):
    """7 planes of 160x128 (ink, head's row, kind) -> ink mask of THE sign + the four sides as distributions over columns/rows"""
    def __init__(self,c=24):
        super().__init__(); d=[c,c*2,c*3,c*4,c*6]
        self.down=nn.ModuleList(); i=7+2
        for k in d: self.down.append(cb(i,k)); i=k
        self.up=nn.ModuleList([cb(d[k]+d[k+1],d[k]) for k in range(4)])
        self.mask=nn.Conv2d(c,1,1)
        mk=lambda:nn.Sequential(nn.Conv1d(3*c,48,9,padding=4),nn.ReLU(True),nn.Conv1d(48,48,9,padding=4),nn.ReLU(True),nn.Conv1d(48,2,1))
        self.fx,self.fy=mk(),mk()
        yy,xx=torch.meshgrid(torch.linspace(-1,1,160),torch.linspace(-1,1,128),indexing='ij'); self.register_buffer('pos',torch.stack([xx,yy])[None],persistent=False)
    def forward(self,x):
        x=torch.cat([x,self.pos.expand(len(x),-1,-1,-1)],1); s=[]
        for k,b in enumerate(self.down):
            x=b(x); s.append(x)
            if k<4: x=F.max_pool2d(x,2)
        for k in range(3,-1,-1): x=self.up[k](torch.cat([s[k],F.interpolate(x,scale_factor=2,mode='nearest')],1))
        m=self.mask(x); w=torch.sigmoid(m)
        def pool(dim): return torch.cat([(x*w).amax(dim),(x*w).sum(dim)/ (w.sum(dim)+1),x.mean(dim)],1)
        ex,ey=self.fx(pool(2)),self.fy(pool(3))   # B,2,W (x0,x1) ; B,2,H (y0,y1)
        return m[:,0],ex,ey
