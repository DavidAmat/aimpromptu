# Copied from aitu-backend/ocr/lab/granular/det/puntillos/model.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""The network of the Puntillos y numeros detector: a small fully convolutional U-Net (own code, own weights, ~2.6 M parameters, no pretrained weight), CenterNet style, output at 1/2 of the resolution
(a puntillo is 8 to 12 px wide: a stride of 4 would give it a cell or two).

Input: the grey image (B,1,H,W) as ink = 1 - grey/255 (H, W multiples of 32). Output at 1/2: ``heat`` (B,4,H/2,W/2) logits (0 puntillo, 1 numero, 2 text digit that is no numero (fingering), 3 dot that is
no puntillo: the two auxiliary classes are the negatives that matter most), ``reg`` (B,4,H/2,W/2) the distances (left, top, right, bottom) in staff spaces from the cell's centre to the box's sides,
``ncls`` (B,NN,H/2,W/2) logits of the number read at a numero's centre (class n - 2 for n = 2..24, 23 = another number). Two dilated context layers at 1/32 give a view of about 16 staff spaces (a dot is a
puntillo by the head on its left; a number is a tuplet's by the beamed grupo under or over it)."""
import torch, torch.nn as nn, torch.nn.functional as F

STRIDE = 2
NCH = 4
NN = 24


def cb(i, o, s=1):
    return nn.Sequential(nn.Conv2d(i, o, 3, s, 1, bias=False), nn.BatchNorm2d(o), nn.ReLU(True), nn.Conv2d(o, o, 3, 1, 1, bias=False), nn.BatchNorm2d(o), nn.ReLU(True))


def dil(c, d):
    return nn.Sequential(nn.Conv2d(c, c, 3, 1, d, dilation=d, bias=False), nn.BatchNorm2d(c), nn.ReLU(True))


class PunNet(nn.Module):
    def __init__(self, c=(16, 32, 48, 96, 128, 192)):
        super().__init__()
        self.e0 = nn.Sequential(nn.Conv2d(1, c[0], 3, 1, 1, bias=False), nn.BatchNorm2d(c[0]), nn.ReLU(True))
        self.e1, self.e2, self.e3, self.e4, self.e5 = (cb(c[k], c[k + 1], 2) for k in range(5))
        self.ctx = nn.Sequential(dil(c[5], 2), dil(c[5], 4), dil(c[5], 4))
        self.u4, self.u3, self.u2, self.u1 = cb(c[5] + c[4], c[4]), cb(c[4] + c[3], c[3]), cb(c[3] + c[2], c[2]), cb(c[2] + c[1], c[1])
        self.head = nn.Sequential(nn.Conv2d(c[1], 48, 3, 1, 1), nn.ReLU(True))
        self.heat = nn.Conv2d(48, NCH, 1)
        self.reg = nn.Conv2d(48, 4, 1)
        self.ncls = nn.Conv2d(48, NN, 1)
        nn.init.constant_(self.heat.bias, -4.0)

    def forward(self, x):
        e0 = self.e0(x); e1 = self.e1(e0); e2 = self.e2(e1); e3 = self.e3(e2); e4 = self.e4(e3); e5 = self.ctx(self.e5(e4))
        up = lambda a, b: torch.cat([F.interpolate(a, size=b.shape[-2:], mode="nearest"), b], 1)
        d4 = self.u4(up(e5, e4)); d3 = self.u3(up(d4, e3)); d2 = self.u2(up(d3, e2)); d1 = self.u1(up(d2, e1))
        h = self.head(d1)
        return self.heat(h), F.softplus(self.reg(h)) * 0.5, self.ncls(h)


def prep(img_u8):
    """numpy uint8 (H,W) or (B,H,W) -> float tensor (B,1,H,W) of ink"""
    import numpy as np
    a = torch.from_numpy(np.ascontiguousarray(img_u8)).float()
    if a.dim() == 2:
        a = a[None]
    return (1.0 - a / 255.0)[:, None]


def n_to_class(n: int) -> int:
    return n - 2 if 2 <= n <= 24 else 23


def class_to_n(k: int) -> int:
    return k + 2 if k < 23 else 0
