# Copied from aitu-backend/ocr/lab/granular/det/figuras/model.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The two small networks that read a unit of a figura suelta (own code, own weights, no pretrained weights).

``TipNet``: the window around the free end of a palo (136 x 80 px at 24 px per space, the tip at row 14, the stem at column 29, the heads below: a down palo is mirrored) -> 6 logits:
the ganchos 0 .. 4 of a figura suelta, 5 = a palo of a grupo (it ends in beams). ``HeadNet``: a 56 x 56 window centred on a head -> 3 logits: filled (0), hollow (1: redonda, blanca), small (2: a nota de adorno or a small note)."""
from __future__ import annotations
import torch, torch.nn as nn, torch.nn.functional as F

TH, TW, HP = 136, 80, 56


def cb(i, o):
    return nn.Sequential(nn.Conv2d(i, o, 3, padding=1, bias=False), nn.BatchNorm2d(o), nn.ReLU(True), nn.Conv2d(o, o, 3, padding=1, bias=False), nn.BatchNorm2d(o), nn.ReLU(True))


class TipNet(nn.Module):
    def __init__(self, c=(16, 32, 48, 64, 96), n_out=6):
        super().__init__()
        self.b = nn.ModuleList([cb(1, c[0]), cb(c[0], c[1]), cb(c[1], c[2]), cb(c[2], c[3]), cb(c[3], c[4])])
        self.fc = nn.Sequential(nn.Flatten(), nn.Dropout(0.3), nn.Linear(c[4] * 4 * 2, 128), nn.ReLU(True), nn.Dropout(0.2), nn.Linear(128, n_out))

    def forward(self, x):   # x (B, 1, 136, 80) ink = 1
        for i, b in enumerate(self.b):
            x = b(x)
            if i < 4: x = F.max_pool2d(x, 2)
        x = F.adaptive_avg_pool2d(x, (4, 2))
        return self.fc(x)


class HeadNet(nn.Module):
    def __init__(self, c=(16, 32, 64), n_out=3):
        super().__init__()
        self.b = nn.ModuleList([cb(1, c[0]), cb(c[0], c[1]), cb(c[1], c[2])])
        self.fc = nn.Sequential(nn.Flatten(), nn.Dropout(0.2), nn.Linear(c[2] * 4 * 4, 64), nn.ReLU(True), nn.Linear(64, n_out))

    def forward(self, x):   # x (B, 1, 56, 56) ink = 1
        for i, b in enumerate(self.b):
            x = b(x)
            if i < 2: x = F.max_pool2d(x, 2)
        return self.fc(F.adaptive_avg_pool2d(x, (4, 4)))


def n_params(m): return sum(p.numel() for p in m.parameters())


def prep(a):
    """uint8 grey (B, H, W) numpy -> (B, 1, H, W) float, ink = 1"""
    return (1.0 - torch.from_numpy(a).float() / 255.0)[:, None]


if __name__ == "__main__":
    print(n_params(TipNet()), n_params(HeadNet()))
    print(TipNet()(torch.zeros(2, 1, TH, TW)).shape, HeadNet()(torch.zeros(2, 1, HP, HP)).shape)
