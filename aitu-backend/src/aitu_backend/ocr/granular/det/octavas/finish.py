# Copied from aitu-backend/ocr/lab/granular/det/octavas/finish.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Finishes each octava on the ink (the orchestrator, 2026-12-10): the line runs to its LAST dash (the network may stop early on big dots or a worn print), the hook has a box of its own (``hook_box``), the number is whole.

``finish(pred, img)`` changes the ``octavas`` of a prediction in place; ``predict.Detector.detect`` calls it. The ends say which notes sound an octava away, so they matter most."""
from __future__ import annotations
import cv2, numpy as np

SP = 24.0


def _ink(img):
    return img < int(np.clip(cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0], 128, 180))


def finish(pred: dict, img: np.ndarray) -> dict:
    if not pred["octavas"]: return pred
    H, W = img.shape; n, _, st, cen = cv2.connectedComponentsWithStats(_ink(img).astype(np.uint8), connectivity=8)
    st, cen = st[1:], cen[1:]; ok = (st[:, 4] >= 3) & ((st[:, 2] <= 5 * SP) | ((st[:, 3] <= 0.5 * SP) & (st[:, 2] <= 10 * SP))) & (st[:, 3] <= 3 * SP); st, cen = st[ok], cen[ok]
    L, T_, R, B = st[:, 0].astype(float), st[:, 1].astype(float), (st[:, 0] + st[:, 2]).astype(float), (st[:, 1] + st[:, 3]).astype(float); xc, yc = cen[:, 0], cen[:, 1]; w, h = R - L, B - T_
    for o in pred["octavas"]:
        x0, y0, x1, y1 = o["linea"]; (lx0, ly0), (lx1, ly1) = o["line"]; y_net = lambda x: ly0 + (ly1 - ly0) * (x - lx0) / max(1.0, lx1 - lx0)
        near = (xc >= x0 - 2) & (xc <= x1 + 2) & (np.abs(yc - y_net(xc)) <= 0.45 * SP) & (h <= 0.8 * SP)
        if not near.any(): continue
        ym = np.median(yc[near] - y_net(xc[near])); near &= np.abs(yc - y_net(xc) - ym) <= 6
        if not near.any(): continue
        yl = np.median(yc[near]); a, b = 0.0, yl
        if near.sum() >= 6 and xc[near].max() - xc[near].min() > 6 * SP: a, b = np.polyfit(xc[near], yc[near], 1)
        y_at = lambda x: a * x + b
        hm = float(np.median(h[near])); order = np.argsort(L[near]); g = (L[near][order][1:] - R[near][order][:-1]); g = g[g > 0]; gap = float(np.clip(2.2 * (np.median(g) if len(g) else 0.5 * SP), 0.8 * SP, 2.0 * SP))
        dash = (np.abs(yc - y_at(xc)) <= 0.25 * SP) & (h <= 1.6 * hm + 3) & (h >= 0.4 * hm)
        num_x1 = o["numero"][2] if o.get("numero") else None
        d = 1.0 if o["side"] == "above" else -1.0

        def hook_at(x1):
            """the pieces of the hook at the end ``x1`` of the line, or []"""
            ye = y_at(x1); cur, hx, parts = ye, None, []
            for _ in range(8):
                edge, far = (T_, B) if d > 0 else (B, T_)
                m = (d * (edge - cur) >= -0.6 * SP) & (d * (edge - cur) <= 1.5 * SP) & (d * (far - cur) > 2) & (h <= 2.2 * SP)
                if hx is None:
                    corner = (np.abs(R - x1) <= 4) & (np.abs(edge - ye) <= 0.4 * SP) & (h >= 0.45 * SP) & (d * (far - ye) >= 0.5 * SP)
                    m &= ((np.abs(xc - x1) <= 0.4 * SP) & (w <= 0.45 * SP) & (np.abs(yc - ye) > 0.25 * SP)) | corner
                else: m &= (np.abs(xc - hx) <= 5) & (w <= 0.45 * SP)
                c = np.nonzero(m)[0]
                if not len(c): break
                i = c[np.argmin(d * edge[c])]; parts.append(i); hx = float(xc[i]) if w[i] <= 0.45 * SP else float(R[i] - 3); cur = float(far[i])
                if d * (cur - ye) > 4 * SP: break
            tall = any(h[i] >= 0.45 * SP and (h[i] > 1.4 * w[i] or abs(R[i] - x1) <= 4) for i in parts)
            return parts if tall or len(parts) >= 2 else []
        while not hook_at(x1):   # to the right, dash by dash: a hook ends the octava
            c = np.nonzero(dash & (R > x1 + 1) & (L <= x1 + gap) & (L >= x0 - 3))[0]
            if not len(c): break
            x1 = float(R[c[np.argmin(L[c])]])
        while num_x1 is not None:   # to the left, as far as the number
            c = np.nonzero(dash & (L < x0 - 1) & (R >= x0 - gap) & (L >= num_x1 - 2))[0]
            if not len(c): break
            x0 = float(L[c[np.argmax(R[c])]])
        # the hook: a column of dashes or dots from the last dash towards the notes (its first one may be one piece with the last dash)
        parts = hook_at(x1)
        if parts:
            o["hook"] = True; o["hook_box"] = [min(float(L[i]) if w[i] <= 0.6 * SP else float(R[i]) - 6 for i in parts), min(float(T_[i]) for i in parts), max(float(R[i]) for i in parts), max(float(B[i]) for i in parts)]
        else: o["hook"] = False; o["hook_box"] = None
        on = dash & (L >= x0 - 1) & (R <= x1 + 1)
        if on.any(): y0, y1 = float(T_[on].min()), float(B[on].max())   # the line's box is thin: its dashes and nothing else (the hook has a box of its own)
        o["linea"] = [x0, y0, x1, y1]; o["line"] = [[x0, float(y_at(x0))], [x1, float(y_at(x1))]]; o["has_end"] = bool(x1 < W - 0.8 * SP)
        if o.get("numero") and o["numero"][3] - o["numero"][1] < 1.0 * SP:   # half of an 8: the other half stands right above or below
            q = o["numero"]; m = (np.minimum(R, q[2]) - np.maximum(L, q[0]) > 0.5 * (q[2] - q[0])) & (h <= 1.6 * SP) & (w <= 1.4 * SP) & (T_ <= q[3] + 4) & (B >= q[1] - 4)
            if m.any(): o["numero"] = [min(q[0], float(L[m].min())), min(q[1], float(T_[m].min())), max(q[2], float(R[m].max())), max(q[3], float(B[m].max()))]
    return pred
