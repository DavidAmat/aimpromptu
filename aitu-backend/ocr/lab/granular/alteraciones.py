"""Phase 3B.1: the box of an alteración: exactly its sign, whole, tight, and nothing else (the user's G2 review, 2026-12-10).

The sign is SEGMENTED, not looked for in a window: a small network (``signnet/``, own code and weights) sees 160 x 128 px of raw ink (staff lines in)
around the OCR's rough place of the sign, and is told what is already known, which kind of sign it is (the truth) and at which height its head
stands; it answers which columns and rows the sign begins and ends at, and which ink is the sign's. It learned on real clean signs of these
very prints pasted on the real crops (their true box is known by construction), touching heads, palos, slurs and other signs.

The network runs once, over every sign of the matchers' records, and its answers are kept (``match/alteraciones/<crop>.json``); ``tiles.py`` only reads
them (no torch there):

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.alteraciones [--device cpu|cuda] [--only SUBSTR]

An answer is taken only when it is sure (``verdict``); a sign that is not is REJECTED, never left approximate.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from functools import lru_cache
from pathlib import Path

import numpy as np

GRAN = Path("/mnt/ssd2/aimpromptu/ocr/granular")
OUT = GRAN / "match" / "alteraciones"
MODELS = Path("/mnt/ssd2/aimpromptu/ocr/models/signnet")
NAMES = ("all", "hold")  # two networks trained apart (``hold`` never saw five of the prints): they must agree
SP = 24.0
KINDS = ("#", "b", "n", "x", "bb")
W, H = 128, 160  # px of the network's window

# what "sure" means (``verdict``)
MIN_PEAK = 0.70  # of each side's probability, the share within 2 px of its peak (mean of nine shifted looks; the worst of the four sides)
MAX_SPREAD = 4.0  # px: how much a side moves when the window is shifted (10th to 90th percentile)
MAX_APART = 3.0  # px: how much a side differs between the two networks
MAX_MASK = 4.0  # px: how much a side differs from the bounds of the ink the network marked as the sign
MAX_ANCHOR = 0.42 * SP  # the sign's anchor (opening, crossing, bowl) from its head's height
ANCHOR = {"#": 0.5, "n": 0.5, "x": 0.5, "b": 0.69, "bb": 0.69}  # where the anchor is in the box's height
# (min w, max w, min h, max h) of a sign, in staff spaces: the small ones of notas de adorno included
SIZE = {"#": (0.55, 1.6, 1.3, 3.7), "n": (0.4, 1.35, 1.3, 4.1), "b": (0.45, 1.45, 1.2, 3.4), "x": (0.55, 1.6, 0.55, 1.6), "bb": (0.9, 2.5, 1.2, 3.4)}
# rare signs (doble bemol) the rules were not sure of and whose box the orchestrator saw right, zoomed (2026-12-10)
SEEN_RIGHT = {("debussy__full_works__p0221__l4__c1", "bb:5"), ("debussy__full_works__p0221__l4__c1", "bb:0")}


# ------------------------------------------------------------------------------------------------ the verdict


def box_of_row(row: dict) -> list[int]:
    return [int(v) for v in row["box"]]


def verdict(row: dict) -> str | None:
    """None when the box of this answer is sure; else why not."""
    b = row["box"]
    w, h = (b[2] - b[0]) / SP, (b[3] - b[1]) / SP
    w0, w1, h0, h1 = SIZE[row["kind"]]
    if not (w0 <= w <= w1 and h0 <= h <= h1):
        return "size"
    if row.get("hy") is not None and abs(b[1] + ANCHOR[row["kind"]] * (b[3] - b[1]) - row["hy"]) > MAX_ANCHOR:
        return "not-at-its-head"
    if row["peak"] < MIN_PEAK or row["spread"] > MAX_SPREAD:
        return "unsure"
    if row["apart"] > MAX_APART:
        return "networks-disagree"
    if row["mask"] > MAX_MASK:
        return "ink-disagrees"
    return None


@lru_cache(maxsize=64)
def load(cid: str) -> dict:
    """{"<kind>:<sign index>": answer} of a crop (a sign of an armadura: "<record key>:<n>")."""
    p = OUT / f"{cid}.json"
    return json.loads(p.read_text()) if p.is_file() else {}


def key_of(kind: str, si: int) -> str:
    return f"{kind}:{si}"


def box(cid: str, key: str) -> tuple[list[int] | None, str | None]:
    """(box in crop px or None, why it was rejected) of the sign ``key`` (``key_of`` of the truth's kind and the OCR's sign index, or the armadura's)."""
    row = load(cid).get(key)
    if row is None:
        return None, "not-measured"
    if (cid, key) in SEEN_RIGHT:
        return box_of_row(row), None
    why = verdict(row)
    if why is None and key.startswith("armadura"):
        why = same_sign_twice(load(cid), key)
    return (None, why) if why else (box_of_row(row), None)


def same_sign_twice(rows: dict, key: str) -> str | None:
    """Two signs of one armadura can not be the same ink: the boxes go left to right and hardly overlap."""
    head, n = key.rsplit(":", 1)
    b = rows[key]["box"]
    for m in (int(n) - 1, int(n) + 1):
        q = rows.get(f"{head}:{m}")
        if q is None:
            continue
        a, c = (q["box"], b) if m < int(n) else (b, q["box"])
        if (c[0] + c[2]) / 2 - (a[0] + a[2]) / 2 < 0.35 * SP:
            return "same-sign-twice"
    return None


# ------------------------------------------------------------------------------------------------ what is asked


def head_y(part: dict, sign: dict, heads: list[dict]) -> float | None:
    """The height of the sign's own head: the same note name (and pentagrama, when the record says it), at its right, the nearest."""
    c = [h for h in heads if h["name"] == part["name"] and (part.get("staff") is None or h["staff"] == part["staff"]) and -0.5 * SP < h["x"] - sign["x"] < 7 * SP
         and abs(h["y"] - sign["y"]) < 1.6 * SP]
    return min(c, key=lambda h: h["x"] - sign["x"])["y"] if c else None


# the places (0 = bottom line, 1 = the space over it...) of an armadura's signs in the treble pentagrama; the bass ones are two places lower
KEY_PLACES = {"#": (8, 5, 9, 6, 3, 7, 4), "b": (4, 7, 3, 6, 2, 5, 1)}


def armadura_signs(rec: dict, staff_lines: list) -> list[dict]:
    """[{n, kind, cx, cy, hy}] of an armadura record: the kind and the height of each sign follow from the key and the clef (of the two clefs, the one
    whose heights agree with the strokes the matcher found)."""
    f = rec["fields"]
    signs = [p for p in rec["parts"] if p["label"] == "signo-armadura"]
    nat, new, old = f["n_naturals"], f["key"], f["old_key"]
    bottom, top = staff_lines[4], staff_lines[0]
    y_at = lambda ln, x: ln[1] + (ln[3] - ln[1]) * (x - ln[0]) / max(ln[2] - ln[0], 1)  # noqa: E731
    out = []
    for i, p in enumerate(signs):
        b = p["box"]
        kind = "n" if i < nat else new[-1]
        order = KEY_PLACES[old[-1] if i < nat else new[-1]]
        j = (i + (int(old[:-1]) - nat if i < nat else 0)) if i < nat else i - nat
        place = order[j % 7]
        x = (b[0] + b[2]) / 2 if b[2] - b[0] <= 1.5 * SP else b[0] + 0.5 * SP
        yb, yt = y_at(bottom, x), y_at(top, x)
        out.append({"n": p["n"], "kind": kind, "cx": x, "y_of": (yb, (yb - yt) / 8), "place": place, "mid": (b[1] + b[3]) / 2})

    def hy(o, drop):
        return o["y_of"][0] - (o["place"] - drop) * o["y_of"][1]

    lift = lambda o: 0.22 * 2.6 * SP if o["kind"] == "b" else 0.0  # noqa: E731  the middle of a flat is over its head's height
    drop = min((0, 2), key=lambda d: sum(abs(hy(o, d) - lift(o) - o["mid"]) for o in out))
    return [{"n": o["n"], "kind": o["kind"], "cx": o["cx"], "cy": hy(o, drop) - lift(o), "hy": hy(o, drop), "mid": o["mid"], "lift": lift(o)} for o in out]


def jobs(cid: str) -> list[dict]:
    """Every sign of the matchers' records of a crop, the armaduras' too: {key, kind, cx, cy, hy}."""
    from lab.granular import tiles as t

    o, _ = t.load_ocr(cid)
    out = {}
    up = t.match_dir("units") / f"{cid}.json"
    for r in json.loads(up.read_text()) if up.is_file() else []:
        if r.get("match") != "full":
            continue
        for p in r["parts"]:
            if p["label"] == "alteracion" and p.get("ocr"):
                si = p["ocr"][1]
                s = o["signs"][si]
                out.setdefault(key_of(p["sign"], si), {"kind": p["sign"], "cx": s["x"], "cy": s["y"], "hy": head_y(p, s, o["heads"])})
    mp = t.match_dir("marks") / f"{cid}.json"
    for r in json.loads(mp.read_text()) if mp.is_file() else []:
        if r.get("match") == "full" and r["categoria"] == "armadura":
            lines = next(s["lines"] for s in o["staffs"] if s["name"] == r["staves"][0])
            for g in armadura_signs(r, lines):
                # some prints put a sign an octave from its usual place: the place of the key is tried first, then where the matcher saw the strokes
                out[key_of(r["key"], g["n"])] = {"kind": g["kind"], "cx": g["cx"], "cy": g["cy"], "hy": g["hy"], "armadura": True, "also": [(g["mid"], g["mid"] + g["lift"])]}
    return [dict(v, key=k) for k, v in out.items()]


# ------------------------------------------------------------------------------------------------ the network's answer


def window(img: np.ndarray, x0: int, y0: int) -> np.ndarray:
    h, w = img.shape
    o = np.full((H, W), 255, np.uint8)
    a, b, c, d = max(0, x0), max(0, y0), min(w, x0 + W), min(h, y0 + H)
    if c > a and d > b:
        o[b - y0 : d - y0, a - x0 : c - x0] = img[b:d, a:c]
    return o


def planes(win: np.ndarray, kind: str, hy: float) -> np.ndarray:
    """What the network sees: the ink, the row of the sign's head, the kind."""
    x = np.zeros((2 + len(KINDS), H, W), np.float32)
    x[0] = (255 - win.astype(np.float32)) / 255
    x[1] = np.exp(-(((np.arange(H) - hy) / 6.0) ** 2))[:, None]
    x[2 + KINDS.index(kind)] = 1
    return x


SHIFTS = ((0, 0), (5, 0), (-5, 0), (0, 6), (0, -6), (4, 4), (-4, -4), (4, -4), (-4, 4))


def ask(net, img: np.ndarray, kind: str, cx: float, cy: float, hy: float, device: str = "cpu") -> dict:
    """The box (the median of nine shifted looks, centred on the first answers) and how sure it is."""
    import cv2
    import torch

    @torch.no_grad()
    def look(points):
        pos = [(int(round(x - W / 2)), int(round(y - H / 2))) for x, y in points]
        x = torch.tensor(np.stack([planes(window(img, a, b), kind, hy - b) for a, b in pos])).to(device)
        m, ex, ey = net(x)
        pr = [torch.softmax(e.float(), 1) for e in (ex[:, 0], ey[:, 0], ex[:, 1], ey[:, 1])]
        bx = np.stack([p.argmax(1).cpu().numpy() for p in pr], 1) + np.array([[a, b, a + 1, b + 1] for a, b in pos])
        pk = np.stack([(torch.nn.functional.avg_pool1d(p[:, None], 5, 1, 2)[:, 0] * 5).max(1).values.cpu().numpy() for p in pr], 1)
        return bx, pk, m, pos

    b = look([(cx, cy)])[0][0]
    for _ in range(2):
        c = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
        bx, pk, m, pos = look([(c[0] + dx, c[1] + dy) for dx, dy in SHIFTS])
        b = np.median(bx, 0)
    ink = (torch.sigmoid(m[0]).cpu().numpy() > 0.5).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    ys, xs = np.nonzero(np.isin(lab, [i for i in range(1, n) if st[i][4] >= 12]))
    off = 99.0
    if len(xs):
        mb = [xs.min() + pos[0][0], ys.min() + pos[0][1], xs.max() + 1 + pos[0][0], ys.max() + 1 + pos[0][1]]
        off = float(max(abs(u - v) for u, v in zip(b, mb)))
    return {"box": [int(round(v)) for v in b], "peak": round(float(pk.mean(0).min()), 3), "spread": float((np.percentile(bx, 90, 0) - np.percentile(bx, 10, 0)).max()), "mask": off}


def load_net(name: str, device: str = "cpu"):
    import torch

    from lab.granular.signnet.model import SignNet

    net = SignNet()
    net.load_state_dict(torch.load(MODELS / f"{name}.pt", map_location=device))
    return net.to(device).eval()


def answer(nets: list, img: np.ndarray, j: dict, device: str = "cpu") -> dict:
    """The answer about one sign; of an armadura's, the first sure one of the places where it can stand (else the one with the sharpest sides)."""
    tries = [answer_at(nets, img, dict(j, cy=cy, hy=hy), device) for cy, hy in [(j["cy"], j["hy"])]]
    for cy, hy in j.get("also", []):
        if verdict(tries[-1]) is None:
            break
        tries.append(answer_at(nets, img, dict(j, cy=cy, hy=hy), device))
    return next((r for r in tries if verdict(r) is None), max(tries, key=lambda r: r["peak"]))


def answer_at(nets: list, img: np.ndarray, j: dict, device: str = "cpu") -> dict:
    rows = [ask(n, img, j["kind"], j["cx"], j["cy"], j["hy"] if j["hy"] is not None else j["cy"], device) for n in nets]
    r = dict(rows[0], kind=j["kind"], hy=j["hy"], apart=float(max(abs(u - v) for q in rows[1:] for u, v in zip(q["box"], rows[0]["box"]))) if len(rows) > 1 else 0.0)
    r["box2"] = rows[-1]["box"]
    if j.get("armadura"):
        r["hy"] = None  # its height was a guess: the answer is not judged by it
    return r


def main(argv=None) -> int:
    import cv2
    import torch

    from lab.granular import tiles as t

    ap = argparse.ArgumentParser()
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--only", default="")
    a = ap.parse_args(argv)
    torch.set_num_threads(4)
    nets = [load_net(n, a.device) for n in NAMES]
    OUT.mkdir(parents=True, exist_ok=True)
    t0, why, n = time.time(), Counter(), 0
    for cid in sorted({f.stem for sub in ("units", "marks") for f in t.match_dir(sub).glob("*.json")}):
        if a.only and a.only not in cid:
            continue
        todo = jobs(cid)
        if not todo:
            continue
        img = cv2.imread(str(t.CROPS / t._crop_rows()[cid]["image"]), cv2.IMREAD_GRAYSCALE)
        res = {j["key"]: answer(nets, img, j, a.device) for j in todo}
        (OUT / f"{cid}.json").write_text(json.dumps(res))
        for r in res.values():
            n += 1
        for k, r in res.items():
            why[(("armadura " if k.startswith("armadura") else "") + r["kind"], verdict(r) or "sure")] += 1
    print(f"{n} signs, {time.time() - t0:.0f} s")
    for k in sorted({q for q, _ in why}):
        print(k, {w: c for (q, w), c in sorted(why.items()) if q == k})
    return 0


if __name__ == "__main__":
    sys.exit(main())
