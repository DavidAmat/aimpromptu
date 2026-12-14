# Copied from aitu-backend/ocr/lab/granular/det/figuras/readnet.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The network reader: hollow / filled for every head and the ganchos of every palo of an image, in two batches (``model.py``). ``NetReader(run, device).read(ic, cands)``."""
from __future__ import annotations
from aitu_backend.ocr.weights import det as _weights  # noqa: E402
import numpy as np, torch
from .model import TipNet, HeadNet
from . import prep as PR, read as RD

WEIGHTS = _weights("figuras")
WEIGHTS = _weights("figuras")


def load(run: str, device: str):
    tn, hn = [], []
    for part in run.split(","):
        d = torch.load(WEIGHTS / part / "weights.pt", map_location="cpu")
        a, b = TipNet(), HeadNet(n_out=d["head"]["fc.4.bias"].shape[0]); a.load_state_dict(d["tip"]); b.load_state_dict(d["head"]); tn.append(a.eval().to(device)); hn.append(b.eval().to(device))
    return tn, hn


@torch.no_grad()
def probs(nets, x, device, bs=256):
    out = []
    for i in range(0, len(x), bs):
        t = (1.0 - torch.from_numpy(x[i:i + bs]).float() / 255.0)[:, None].to(device)
        out.append(torch.stack([torch.softmax(n(t).float(), 1) for n in nets]).mean(0).cpu().numpy())
    return np.concatenate(out) if out else np.zeros((0, 1))


class NetReader:
    def __init__(self, run: str, device: str = "cuda"):
        self.tn, self.hn = load(run, device); self.device = device; self.has_small = self.hn[0].fc[-1].out_features == 3

    def read(self, ic, cands):
        """for each candidate {heads, palo, up}: {"hollow": [p of each head], "g": array (6,) of probabilities or None, "stem_x"}"""
        hp, hi = [], []
        for ci, c in enumerate(cands):
            for b in c["heads"]:
                hp.append(PR.pad_cut(ic.img, int(round(0.5 * (b[0] + b[2]))) - PR.HP // 2, int(round(0.5 * (b[1] + b[3]))) - PR.HP // 2, PR.HP, PR.HP)); hi.append(ci)
        pr = probs(self.hn, np.array(hp), self.device) if hp else np.zeros((0, 3))
        if pr.shape[1] == 2: pr = np.concatenate([pr, np.zeros((len(pr), 1))], 1)
        ph = pr[:, 1] / np.maximum(1e-6, pr[:, 0] + pr[:, 1]); ps = pr[:, 2]
        tp, ti = [], []
        for ci, c in enumerate(cands):
            if c["palo"] is None: continue
            p = c["palo"]; xs = 0.5 * (p[0] + p[2]); tip = p[1] if c["up"] else p[3]
            tp.append(PR.tip_patch(ic.img, xs, tip, c["up"])); ti.append(ci)
        pt = probs(self.tn, np.array(tp), self.device) if tp else np.zeros((0, 6))
        out = [{"hollow": [], "small": [], "g": None} for _ in cands]
        k = 0
        for ci, c in enumerate(cands):
            for b in c["heads"]:
                p = float(ph[k]); k_ = k; k += 1
                if p > 0.1 and p <= 0.5 and RD.head_fill(ic, b) < 0.5: p = 0.55   # the network is unsure and the middle of the head is white: hollow (the two val heads it got wrong)
                out[ci]["hollow"].append(p); out[ci]["small"].append(float(ps[k_]))
        for k, ci in enumerate(ti): out[ci]["g"] = self.recount(ic, cands[ci], pt[k], out[ci]["hollow"])
        return out

    @staticmethod
    def recount(ic, c, g, hollow):
        """the network's gancho distribution ``g``, moved to 3 ganchos when the network says 2 and the ink says 3: a column a few px right of the stem crosses three strokes at the free end of a filled palo (every probed column but
        one), the strokes spanning 2.7 spaces or more (a palo with three trémolo strokes or three ganchos: the 2 of the network is a stroke short; the strokes of a neighbour do not run in every column)"""
        if g is None or int(np.argmax(g[:5])) != 2 or float(np.mean(hollow)) > 0.5: return g
        n, res = RD.stroke_count(ic, c["palo"], c["up"], c["heads"])
        if n != 3 or sum(1 for r in res if r == 3) < 4: return g
        fb = RD.flag_box(ic, c["palo"], c["up"], c["heads"])
        if fb is None or (fb[3] - fb[1]) < 2.7 * RD.SP: return g
        g = np.array(g, dtype=float).copy(); g[3], g[2] = max(g[3], g[2]), min(g[3], g[2]); return g


class RuleRead:
    """the rules of ``read.py`` behind the same ``read`` interface"""
    def __init__(self): self.r = RD.RuleReader()

    def read(self, ic, cands):
        out = []
        for c in cands:
            hol = [self.r.hollow(ic, b) for b in c["heads"]]; g = None; gb = None
            if c["palo"] is not None:
                n, gb, conf = self.r.ganchos(ic, c["palo"], c["up"], c["heads"]); g = np.full(6, 0.02); g[n] = 0.9
            out.append({"hollow": [1.0 if h[0] else 0.0 for h in hol], "small": [0.0] * len(hol), "g": g})
        return out
