# Copied from aitu-backend/ocr/lab/granular/det/grupos/model.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The network of the Grupos detector: a U-Net on the raw grey image at 24 px per staff space, output at stride 2 (12 cells per space). Own code and
weights, no pretrained weights (the rules of ``lab/granular/det/README.md``).

    net = GruposNet()         # 3.1 M parameters; forward(x) with x (B, 1, H, W) in [0, 1], H and W multiples of 16

Levels: stride 1 (16 ch, only two convolutions: the beams are 4 px apart), 2 (32), 4 (72), 8 (112), 16 (160, then four residual dilated blocks 1, 2, 4, 8:
the receptive field is about 40 staff spaces, a grupo is wide). Decoder back to stride 2.

Output channels (``CH``), all at stride 2:
beam, palo: mask logits; head: centre logit; head_reg: dx, dy (spaces, from the cell centre), w, h (spaces); tip: centre logit (the palo's end at the
beam side, or its free end); tip_reg: dx, dy to the tip (spaces, from the cell centre) and the vector tip -> base of the palo (the other end); left,
right: 5 logits each (the líneas gruesas on each side of the palo, 0..4); kind: 2 logits (member of a grupo / lone); link: the vector (spaces) from
the tip to the previous and to the next tip of its grupo; depth: 5 logits on the cells of the líneas gruesas, the number of bars (levels and stubs) that cover
the cell's column (the left count of a palo is the depth just left of it, the right count just right of it).
"""

from __future__ import annotations

import torch
import torch.nn as nn
import torch.nn.functional as F

CH = {"beam": (0, 1), "palo": (1, 1), "head": (2, 1), "head_reg": (3, 4), "tip": (7, 1), "tip_reg": (8, 4), "left": (12, 5), "right": (17, 5), "kind": (22, 2),
      "link": (24, 4), "depth": (28, 5)}
NOUT = 33


def cb(i, o, d=1):
    return nn.Sequential(nn.Conv2d(i, o, 3, padding=d, dilation=d, bias=False), nn.BatchNorm2d(o), nn.ReLU(True),
                         nn.Conv2d(o, o, 3, padding=d, dilation=d, bias=False), nn.BatchNorm2d(o), nn.ReLU(True))


class Res(nn.Module):
    def __init__(self, c, d):
        super().__init__()
        self.a = nn.Sequential(nn.Conv2d(c, c, 3, padding=d, dilation=d, bias=False), nn.BatchNorm2d(c), nn.ReLU(True),
                               nn.Conv2d(c, c, 3, padding=d, dilation=d, bias=False), nn.BatchNorm2d(c))

    def forward(self, x):
        return F.relu(x + self.a(x))


class GruposNet(nn.Module):
    def __init__(self, c=(16, 32, 72, 112, 160), dil=(1, 2, 4, 8)):
        super().__init__()
        self.e0 = nn.Sequential(nn.Conv2d(1, c[0], 3, padding=1, bias=False), nn.BatchNorm2d(c[0]), nn.ReLU(True),
                                nn.Conv2d(c[0], c[0], 3, padding=1, bias=False), nn.BatchNorm2d(c[0]), nn.ReLU(True))
        self.e1 = cb(c[0], c[1])
        self.e2 = cb(c[1], c[2])
        self.e3 = cb(c[2], c[3])
        self.e4 = cb(c[3], c[4])
        self.mid = nn.Sequential(*[Res(c[4], d) for d in dil])
        self.d3 = cb(c[4] + c[3], c[3])
        self.d2 = cb(c[3] + c[2], c[2])
        self.d1 = cb(c[2] + c[1] + 4 * c[0], c[1])
        self.out = nn.Sequential(nn.Conv2d(c[1], c[1], 3, padding=1), nn.ReLU(True), nn.Conv2d(c[1], NOUT, 1))
        b = self.out[-1].bias.data
        b.zero_()
        for k in ("beam", "palo"):
            b[CH[k][0]] = -2.0
        for k in ("head", "tip"):
            b[CH[k][0]] = -4.0

    def forward(self, x):
        s0 = self.e0(x)  # stride 1
        s1 = self.e1(F.max_pool2d(s0, 2))  # stride 2
        s2 = self.e2(F.max_pool2d(s1, 2))
        s3 = self.e3(F.max_pool2d(s2, 2))
        s4 = self.mid(self.e4(F.max_pool2d(s3, 2)))
        u = lambda a, ref: F.interpolate(a, size=ref.shape[-2:], mode="nearest")
        y = self.d3(torch.cat([u(s4, s3), s3], 1))
        y = self.d2(torch.cat([u(y, s2), s2], 1))
        s0d = F.pixel_unshuffle(s0, 2)  # the full resolution features folded onto the stride 2 grid (the beams' thickness)
        y = self.d1(torch.cat([u(y, s1), s1, s0d], 1))
        return self.out(y)


def n_params(m):
    return sum(p.numel() for p in m.parameters())


def split(y):
    """Dict of the channel groups of an output (B, NOUT, H, W)."""
    return {k: y[:, a:a + n] for k, (a, n) in CH.items()}


if __name__ == "__main__":
    net = GruposNet()
    print(n_params(net))
    print(net(torch.zeros(2, 1, 448, 704)).shape)
