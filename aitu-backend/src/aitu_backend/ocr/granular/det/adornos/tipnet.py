# Copied from aitu-backend/ocr/lab/granular/det/adornos/tipnet.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""The reader of a small note's tip (own network, trained by ``train.py``): from the window around the free end of a palo, on the image enlarged by 1.35 (``figuras.prep.tip_patch``: the tip at row 14, the stem at
column 29, the heads below), the number of ganchos (0 .. 4) and whether a slash (``gr/``) crosses the palo. The weights start from the Figuras reader (``f4a``, our own) and are fitted on real notas de adorno
and on normal palos shrunk like them, with a slash drawn across half of them."""
from __future__ import annotations
from aitu_backend.ocr.weights import det as _weights  # noqa: E402
import numpy as np, torch
from ..figuras.model import TipNet
from ..figuras import prep as PR

WEIGHTS = str(_weights("adornos"))


class SlashTip(TipNet):
    """TipNet with 7 outputs: logits 0..4 = the ganchos, 5 unused (a grupo), 6 = a slash crosses the palo"""
    def __init__(self): super().__init__(n_out=7)


def load(run: str, device: str):
    nets = []
    for part in run.split(","):
        d = torch.load(f"{WEIGHTS}/{part}/weights.pt", map_location="cpu"); n = SlashTip(); n.load_state_dict(d["tip"]); nets.append(n.eval().to(device))
    return nets


class TipReader:
    def __init__(self, run: str, device: str = "cuda"): self.nets = load(run, device); self.device = device

    @torch.no_grad()
    def read(self, img_e: np.ndarray, palos) -> list:
        """``palos``: [(x, tip y, up)] in the pixels of the enlarged image ``img_e`` -> [(ganchos probabilities (5,), slash probability)]"""
        if not palos: return []
        x = np.array([PR.tip_patch(img_e, xs, tip, up) for xs, tip, up in palos]); out = []
        for i in range(0, len(x), 128):
            t = (1.0 - torch.from_numpy(x[i:i + 128]).float() / 255.0)[:, None].to(self.device)
            lg = torch.stack([n(t).float() for n in self.nets]).mean(0)
            g = torch.softmax(lg[:, :5], 1).cpu().numpy(); s = torch.sigmoid(lg[:, 6]).cpu().numpy(); out += [(g[k], float(s[k])) for k in range(len(g))]
        return out
