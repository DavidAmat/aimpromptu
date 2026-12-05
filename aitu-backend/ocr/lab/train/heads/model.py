"""Head network (e01): a fully convolutional net, grey crop at 12 px per staff space in, maps at stride 4 out.

Output channels: 6 centre heatmaps (logits; order CLASSES) and 2 offsets (x, y of the centre inside its cell, 0..1).
Own PyTorch code, BSD-style license of torch only: no pretrained weights, nothing else.
"""
from __future__ import annotations

import torch
from torch import nn

CLASSES = ("filled", "hollow", "whole", "filled_small", "hollow_small", "whole_small")
KINDS = ("filled", "hollow", "whole")
STRIDE = 4
PX_PER_SPACE = 12.0


def conv(i, o, k=3, s=1, d=1):
    return nn.Sequential(nn.Conv2d(i, o, k, s, padding=d * (k // 2), dilation=d, bias=False), nn.BatchNorm2d(o), nn.ReLU(inplace=True))


class Block(nn.Module):
    def __init__(self, c, d):
        super().__init__()
        self.a, self.b = conv(c, c, 3, 1, d), nn.Sequential(nn.Conv2d(c, c, 3, padding=d, dilation=d, bias=False), nn.BatchNorm2d(c))
        self.act = nn.ReLU(inplace=True)

    def forward(self, x):
        return self.act(x + self.b(self.a(x)))


class HeadNet(nn.Module):
    """Stem (stride 2) -> stage 1 (stride 4, 96 channels) -> residual blocks with dilations 1,2,4,8,1,2,4,8 (receptive
    field about 150 px of the 12 px/space input, 12 staff spaces) -> 1x1 heads."""

    def __init__(self, width=96, dil=(1, 2, 4, 8, 1, 2, 4, 8)):
        super().__init__()
        self.stem = nn.Sequential(conv(1, 32, 3, 2), conv(32, 48), conv(48, width, 3, 2))
        self.blocks = nn.Sequential(*[Block(width, d) for d in dil])
        self.out = nn.Sequential(conv(width, width), nn.Conv2d(width, len(CLASSES) + 2, 1))
        self.out[-1].bias.data[: len(CLASSES)] = -4.0  # rare positives

    def forward(self, x):  # x: (B,1,H,W) in 0..1, H and W multiples of 4
        return self.out(self.blocks(self.stem(x)))


def n_params(m):
    return sum(p.numel() for p in m.parameters())
