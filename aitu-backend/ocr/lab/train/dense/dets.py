"""Run the dense net on a grey crop and decode every object. Coordinates of the output: pixels of the crop PNG (24 px per staff space)."""
from __future__ import annotations

import cv2
import numpy as np
import torch

from ..heads.model import CLASSES as HC, STRIDE
from .model import CH, SIGNS, DenseNet

K = 1 / 0.5  # 12 px/space maps -> crop pixels
KINDS = ("filled", "hollow", "whole")


def load_net(path, dev="cuda"):
    net = DenseNet().to(dev)
    net.load_state_dict(torch.load(path, map_location=dev))
    return net.eval()


@torch.no_grad()
def infer(net, img12, dev=None):
    dev = dev or next(net.parameters()).device.type
    h, w = img12.shape
    H, W = -(-h // 16) * 16, -(-w // 16) * 16
    pad = np.full((H, W), 255, np.uint8)
    pad[:h, :w] = img12
    x = torch.from_numpy(pad).float().div(255)[None, None].to(dev)
    with torch.autocast(dev, dtype=torch.bfloat16, enabled=dev == "cuda"):
        y1, y2 = net(x)
    y1, y2 = y1.float(), y2.float()
    sg = lambda t: torch.sigmoid(t)[0].cpu().numpy()
    g = lambda k: slice(CH[k][0], CH[k][0] + CH[k][1])
    return {"heads": sg(y1[:, :6]), "hoff": sg(y1[:, 6:8]), "stem": sg(y2[:, g("stem")])[0], "beam": sg(y2[:, g("beam")])[0], "clutter": sg(y2[:, g("clutter")])[0],
            "tip": sg(y2[:, g("tip")])[0], "tip_off": sg(y2[:, g("tip_off")]), "left": torch.softmax(y2[:, g("left")], 1)[0].cpu().numpy(),
            "right": torch.softmax(y2[:, g("right")], 1)[0].cpu().numpy(), "flag": torch.softmax(y2[:, g("flag")], 1)[0].cpu().numpy(),
            "sign": sg(y2[:, g("sign")]), "dot": sg(y2[:, g("dot")])[0], "tuplet": sg(y2[:, g("tuplet")])[0], "finger": sg(y2[:, g("finger")])[0],
            "obj_off": sg(y2[:, g("obj_off")]), "obj_size": y2[0, g("obj_size")].cpu().numpy(), "shape": (h, w)}


def peaks(m, thr):
    t = torch.from_numpy(m)[None, None]
    pk = (t == torch.nn.functional.max_pool2d(t, 3, 1, 1)) & (t >= thr)
    ys, xs = torch.nonzero(pk[0, 0], as_tuple=True)
    return list(zip(ys.tolist(), xs.tolist()))


def comps(mask_prob, thr, min_cells=1):
    n, lab, stats, _ = cv2.connectedComponentsWithStats((mask_prob >= thr).astype(np.uint8), connectivity=8)
    return n, lab, stats


def decode(m, thr=None):
    thr = {"head": 0.2, "tip": 0.3, "obj": 0.3, "mask": 0.5, **(thr or {})}
    h, w = m["shape"]
    out = {"coords": "crop PNG pixels, 24 px per staff space", "heads": [], "stems": [], "beams": [], "signs": [], "dots": [], "digits": [], "clutter": []}
    hm = m["heads"]
    s, c = hm.max(0), hm.argmax(0)
    for yy, xx in peaks(s, thr["head"]):
        px, py = (xx + m["hoff"][0, yy, xx]) * STRIDE, (yy + m["hoff"][1, yy, xx]) * STRIDE
        if px < w + 8 and py < h + 8:
            out["heads"].append({"cls": "head_" + KINDS[c[yy, xx] % 3], "small": bool(c[yy, xx] >= 3), "c": [round(float(px * K), 1), round(float(py * K), 1)], "score": round(float(s[yy, xx]), 3)})
    n, lab, st = comps(m["stem"], thr["mask"])
    for yy, xx in peaks(m["tip"], thr["tip"]):
        tx, ty = (xx + m["tip_off"][0, yy, xx]) * STRIDE, (yy + m["tip_off"][1, yy, xx]) * STRIDE
        l, r, f = (int(m[k][:, yy, xx].argmax()) for k in ("left", "right", "flag"))
        d = {"tip": [round(float(tx * K), 1), round(float(ty * K), 1)], "left": l, "right": r, "flag": f, "score": round(float(m["tip"][yy, xx]), 3),
             "conf": [round(float(m[k][:, yy, xx].max()), 3) for k in ("left", "right", "flag")]}
        # stem line: the component of the stem mask near the tip cell
        win = lab[max(yy - 1, 0):yy + 2, max(xx - 1, 0):xx + 2]
        ids = [i for i in np.unique(win) if i > 0]
        if ids:
            i = ids[0]
            x0, y0, cw, ch, _ = st[i]
            ys_, xs_ = np.nonzero(lab == i)
            cxm = float(xs_.mean() + 0.5) * STRIDE
            ya, yb = y0 * STRIDE, (y0 + ch) * STRIDE
            base = yb if abs(ty - ya) < abs(ty - yb) else ya
            d["stem"] = [round(cxm * K, 1), round(float(base * K), 1)]
        out["stems"].append(d)
    for k in ("sign", "dot", "tuplet", "finger"):
        arr = m[k] if m[k].ndim == 3 else m[k][None]
        for ch_ in range(len(arr)):
            for yy, xx in peaks(arr[ch_], thr["obj"]):
                px, py = (xx + m["obj_off"][0, yy, xx]) * STRIDE, (yy + m["obj_off"][1, yy, xx]) * STRIDE
                bw, bh = [max(float(v), 0.2) * 12 for v in m["obj_size"][:, yy, xx]]
                d = {"c": [round(float(px * K), 1), round(float(py * K), 1)], "box": [round(float((px - bw / 2) * K), 1), round(float((py - bh / 2) * K), 1), round(float((px + bw / 2) * K), 1), round(float((py + bh / 2) * K), 1)],
                     "score": round(float(arr[ch_][yy, xx]), 3)}
                if k == "sign":
                    d.update(cls="accid_" + SIGNS[ch_ % 5], small=ch_ >= 5)
                    out["signs"].append(d)
                elif k == "dot":
                    d["cls"] = "dot"
                    out["dots"].append(d)
                else:
                    d["cls"] = "tuplet_num" if k == "tuplet" else "fingering"
                    out["digits"].append(d)
    for key, name in (("beam", "beams"), ("clutter", "clutter")):
        cs, _ = cv2.findContours((m[key] >= thr["mask"]).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for cnt in cs:
            if cv2.contourArea(cnt) < 2 and key == "beam":
                continue
            poly = cv2.approxPolyDP(cnt, 0.7, True)[:, 0, :].astype(float) * STRIDE * K
            out[name].append({"cls": key, "poly": np.round(poly, 1).tolist(), "score": round(float(m[key][cv2.drawContours(np.zeros(m[key].shape, np.uint8), [cnt], 0, 1, -1) > 0].mean()), 3)})
    return out
