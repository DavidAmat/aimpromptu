# Copied from aitu-backend/ocr/lab/granular/det/octavas/model.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""The network of the Octavas detector: a small fully convolutional U-Net (own code, own weights, ~1 M parameters, no pretrained weight).

Input: the grey image (B,1,H,W) as ink = 1 - grey/255 (H, W multiples of 32). Output at 1 / 2 of the resolution, logits (B,3,H/2,W/2): 0 ``dash`` (the ink of the dashed or dotted line of an octava, its hook
included), 1 ``num8`` (the ink of the number 8 / 8va / 8vb / 8a bassa of an octava), 2 ``num15`` (the number 15 / 15ma / 15mb). A number with no line (fingering), the dashes of "cresc. - - -", a pedal line, a
dotted slur... are 0 everywhere. Two dilated context layers at 1/32 give a view of about 20 staff spaces (a dash is an octava's by the number that stands before the line)."""
import torch, torch.nn as nn, torch.nn.functional as F

NCH = 3


def cb(i, o, s=1):
    return nn.Sequential(nn.Conv2d(i, o, 3, s, 1, bias=False), nn.BatchNorm2d(o), nn.ReLU(True), nn.Conv2d(o, o, 3, 1, 1, bias=False), nn.BatchNorm2d(o), nn.ReLU(True))


def dil(c, d):
    return nn.Sequential(nn.Conv2d(c, c, 3, 1, d, dilation=d, bias=False), nn.BatchNorm2d(c), nn.ReLU(True))


class OctNet(nn.Module):
    def __init__(self, c=(12, 24, 40, 64, 96, 128)):
        super().__init__()
        self.e0 = nn.Sequential(nn.Conv2d(1, c[0], 3, 1, 1, bias=False), nn.BatchNorm2d(c[0]), nn.ReLU(True))
        self.e1, self.e2, self.e3, self.e4, self.e5 = (cb(c[k], c[k + 1], 2) for k in range(5))
        self.ctx = nn.Sequential(dil(c[5], 2), dil(c[5], 4), dil(c[5], 8))
        self.u4, self.u3, self.u2, self.u1 = cb(c[5] + c[4], c[4]), cb(c[4] + c[3], c[3]), cb(c[3] + c[2], c[2]), cb(c[2] + c[1], c[1])
        self.head = nn.Conv2d(c[1], NCH, 1)
        nn.init.constant_(self.head.bias, -3.0)

    def forward(self, x):
        e0 = self.e0(x); e1 = self.e1(e0); e2 = self.e2(e1); e3 = self.e3(e2); e4 = self.e4(e3); e5 = self.ctx(self.e5(e4))
        up = lambda a, b: torch.cat([F.interpolate(a, size=b.shape[-2:], mode="nearest"), b], 1)
        d4 = self.u4(up(e5, e4)); d3 = self.u3(up(d4, e3)); d2 = self.u2(up(d3, e2)); d1 = self.u1(up(d2, e1))
        return self.head(d1)


def prep(img_u8):
    """numpy uint8 (H,W) or (B,H,W) -> float tensor (B,1,H,W) of ink"""
    import numpy as np
    a = torch.from_numpy(np.ascontiguousarray(img_u8)).float()
    if a.dim() == 2: a = a[None]
    return (1.0 - a / 255.0)[:, None]
