"""Dense network (e05): the trunk of the head net (HeadNet, width 128) plus a second output branch for everything else.

Heads branch `out` (6 centre heatmaps + 2 offsets) has the layout and, at init, the weights of B1 (e02). Branch `out2` (all stride 4):
see CH below. Own PyTorch code.
"""
from __future__ import annotations

import torch
from torch import nn

from ..heads.model import CLASSES as HEAD_CLASSES, STRIDE, Block, conv  # noqa: F401

SIGNS = ("sharp", "flat", "natural", "dsharp", "dflat")  # x2: normal, small -> channel kind + 5 * small
# name -> (start, count) in the out2 branch
CH = {"stem": (0, 1), "beam": (1, 1), "clutter": (2, 1), "tip": (3, 1), "tip_off": (4, 2), "left": (6, 5), "right": (11, 5), "flag": (16, 5),
      "sign": (21, 10), "dot": (31, 1), "tuplet": (32, 1), "finger": (33, 1), "obj_off": (34, 2), "obj_size": (36, 2)}
N2 = 38


class DenseNet(nn.Module):
    def __init__(self, width=128, dil=(1, 2, 4, 8, 1, 2, 4, 8)):
        super().__init__()
        self.stem = nn.Sequential(conv(1, 32, 3, 2), conv(32, 48), conv(48, width, 3, 2))
        self.blocks = nn.Sequential(*[Block(width, d) for d in dil])
        self.out = nn.Sequential(conv(width, width), nn.Conv2d(width, len(HEAD_CLASSES) + 2, 1))
        self.out2 = nn.Sequential(conv(width, width), conv(width, width), nn.Conv2d(width, N2, 1))
        b = self.out2[-1].bias.data
        b.zero_()
        for k in ("tip", "sign", "dot", "tuplet", "finger"):
            s, n = CH[k]
            b[s:s + n] = -4.0
        for k in ("stem", "beam", "clutter"):
            b[CH[k][0]] = -2.0

    def forward(self, x):
        f = self.blocks(self.stem(x))
        return self.out(f), self.out2(f)

    def load_heads(self, path):
        """Trunk and head branch from a HeadNet state dict (B1)."""
        sd = torch.load(path, map_location="cpu")
        own = self.state_dict()
        n = 0
        for k, v in sd.items():
            if k in own and own[k].shape == v.shape:
                own[k] = v
                n += 1
        self.load_state_dict(own)
        return n


def n_params(m):
    return sum(p.numel() for p in m.parameters())
