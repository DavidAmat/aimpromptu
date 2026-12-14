# Copied from aitu-backend/ocr/lab/granular/det/silencios/model.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The network of the Silencios detector: a small fully convolutional U-Net (own code, own weights, ~2 M parameters, no pretrained weight).

Input: the grey image (B,1,H,W) as ink = 1 - grey/255 (H, W multiples of 32). Output at 1 / 4 of the resolution: ``heat`` (B,5,H/4,W/4) logits, one channel per
subgrupo (redonda-o-blanca, negra, corchea, semicorchea, fusa-o-mas-corta) peaking at the centre of the symbol's box, and ``reg`` (B,4,H/4,W/4):
the distances (left, top, right, bottom) in staff spaces from the cell's centre to the box's sides. No position input, no fixed size: any image."""
import torch, torch.nn as nn, torch.nn.functional as F

STRIDE = 4


def cb(i, o, s=1):
    return nn.Sequential(nn.Conv2d(i, o, 3, s, 1, bias=False), nn.BatchNorm2d(o), nn.ReLU(True), nn.Conv2d(o, o, 3, 1, 1, bias=False), nn.BatchNorm2d(o), nn.ReLU(True))


class SilNet(nn.Module):
    def __init__(self, c=(16, 24, 48, 96, 128, 192)):
        super().__init__()
        self.e0 = nn.Sequential(nn.Conv2d(1, c[0], 3, 1, 1, bias=False), nn.BatchNorm2d(c[0]), nn.ReLU(True))
        self.e1, self.e2, self.e3, self.e4, self.e5 = (cb(c[k], c[k + 1], 2) for k in range(5))
        self.ctx = nn.Sequential(nn.Conv2d(c[5], c[5], 3, 1, 4, dilation=4, bias=False), nn.BatchNorm2d(c[5]), nn.ReLU(True))
        self.u4, self.u3, self.u2 = cb(c[5] + c[4], c[4]), cb(c[4] + c[3], c[3]), cb(c[3] + c[2], c[2])
        self.head = nn.Sequential(nn.Conv2d(c[2], 48, 3, 1, 1), nn.ReLU(True))
        self.heat = nn.Conv2d(48, 5, 1)
        self.reg = nn.Conv2d(48, 4, 1)
        nn.init.constant_(self.heat.bias, -4.0)

    def forward(self, x):
        e0 = self.e0(x); e1 = self.e1(e0); e2 = self.e2(e1); e3 = self.e3(e2); e4 = self.e4(e3); e5 = self.ctx(self.e5(e4))
        up = lambda a, b: torch.cat([F.interpolate(a, size=b.shape[-2:], mode="nearest"), b], 1)
        d4 = self.u4(up(e5, e4)); d3 = self.u3(up(d4, e3)); d2 = self.u2(up(d3, e2))
        h = self.head(d2)
        return self.heat(h), F.softplus(self.reg(h)) * 0.5   # reg in staff spaces (positive)


def prep(img_u8):
    """numpy uint8 (H,W) or (B,H,W) -> float tensor (B,1,H,W) of ink"""
    import numpy as np
    a = torch.from_numpy(np.ascontiguousarray(img_u8)).float()
    if a.dim() == 2:
        a = a[None]
    return (1.0 - a / 255.0)[:, None]
