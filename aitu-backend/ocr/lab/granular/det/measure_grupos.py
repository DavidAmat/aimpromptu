"""The official measure of the Grupos detector on the granular tiles (rules: ``lab/granular/det/README.md`` section 3).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.measure_grupos --pred DIR --split val [--out DIR]

``--pred DIR`` holds ``<sample id>.json`` (the prediction of README section 2, in pixels of the tile). A tile with no file counts as an empty
prediction (and is reported as ``missing_pred``). ``--split test`` refuses to run without ``--read-test-once`` (the orchestrator reads test once).

Writes ``metrics.json`` and ``errors.jsonl`` in ``--out`` (default ``<pred>/../measure-<split>``) and prints the table.

What is measured, per subgrupo of the main grupo of each tile and in all (a sample = one tile; its main grupo is the truth):

- **members right**: some predicted grupo (score >= ``--thr``) has exactly the palos of the main grupo, one to one (centre x within 6 px, vertical
  overlap >= 60 % of the shorter). **figures right** (= *grupo right*): and every member's figure equals the truth's.
- **recall** = grupos right / main grupos. **precision** = predicted grupos that are right / predicted grupos that share a palo with a known
  element of the tile (the main grupo, a whole known grupo, a known figura suelta). A predicted grupo that shares a palo with a known element
  that is cut by the border of the tile, or with a nota de adorno, is *ignored*; one that shares a palo with nothing known is *unknown*, counted
  apart. A second predicted grupo that is also right for the same truth grupo is a duplicate: it counts in the precision as wrong.
  A whole known grupo (not main) that is predicted exactly counts in the precision only (the recall is of the main ones).
- **linea-gruesa**: the union of the polys of a predicted grupo against the union of the polys of a truth grupo (main or whole known), pixel IoU
  >= 0.6, one to one. **palo**: centre x within 5 px and each end (y0, y1) within 0.75 staff space. **cabeza**: centres within 0.5 staff space.
  Each: precision, recall and the median IoU of the matched boxes (for the linea-gruesa the IoU of the polys, and ``median_box_iou`` of the boxes).
  Palos and cabezas are the lists ``palos`` and ``cabezas`` of the prediction with score >= ``--det-thr``; the truth is every box of that label of
  the tile (main or not). A predicted palo or cabeza that matches nothing counts as wrong, minus the ``unknown_inside`` of the tile (objects the
  OCR sees that no truth explains: forgiven, ``precision``) and ``precision_strict`` (nothing forgiven); one that touches the tile's border is
  ignored (it is the part of something cut by the tile).
- the known elements that are not main (whole grupos, figuras sueltas, notas de adorno) come from the pool of the crop (``tiles.crop_candidates``,
  the way the tiles are measured), shifted by ``tile_box``. The pool is cached in ``det/grupos/measure-pool/<crop>.json``.
- a threshold sweep on the grupo score, and the errors of every wrong main grupo by kind (``errors.jsonl``): ``nothing`` (no predicted grupo shares
  a palo with it), ``palo-missing``, ``palo-extra``, ``joined`` (extra palos that belong to another known element), ``split`` (its palos are in two
  or more predicted grupos), ``wrong-members`` (palos missing and extra), ``wrong-figure`` (members right, a figure wrong: member, expected, got).
  Rows of kind ``extra-grupo`` (a predicted grupo on a known figura or on a known grupo, wrong or duplicated) and ``unknown-grupo`` are written
  too, but they are no error of a main grupo.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np

OCR = Path(__file__).resolve().parents[3]
DATASET = OCR / "dataset" / "granular"
ROOT = Path("/mnt/ssd2/aimpromptu/ocr/granular")
POOL_DIR = ROOT / "det" / "grupos" / "measure-pool"
SP = 24.0
MEMBER_DX = 6.0  # members: centre x within this many px ...
MEMBER_OVL = 0.6  # ... and the vertical overlap at least this share of the shorter palo
PALO_DX = 5.0
PALO_END = 0.75 * SP
CAB_DIST = 0.5 * SP
LINE_IOU = 0.6
THRESHOLDS = (0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99)
KINDS = ("nothing", "palo-missing", "palo-extra", "joined", "split", "wrong-members", "wrong-figure")
FIGURE_OF = {1: 8, 2: 16, 3: 32, 4: 64}
POOL_CATS = {"grupos": "grupo", "figuras-sueltas": "figura", "notas-de-adorno": "adorno"}
BORDER = 1.5


# ------------------------------------------------------------------------------------------------ geometry


def cx(b) -> float:
    return (b[0] + b[2]) / 2.0


def cy(b) -> float:
    return (b[1] + b[3]) / 2.0


def area(b) -> float:
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def inter(a, b) -> float:
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def iou(a, b) -> float:
    i = inter(a, b)
    u = area(a) + area(b) - i
    return i / u if u > 0 else 0.0


def v_overlap(a, b) -> float:
    """Vertical overlap of two boxes as a share of the shorter one."""
    short = min(a[3] - a[1], b[3] - b[1])
    if short <= 0:
        return 0.0
    return max(0.0, min(a[3], b[3]) - max(a[1], b[1])) / short


def member_ok(p, t) -> bool:
    """A predicted palo is the truth's palo (README section 3, members)."""
    return abs(cx(p) - cx(t)) <= MEMBER_DX and v_overlap(p, t) >= MEMBER_OVL


def palo_ok(p, t) -> bool:
    return abs(cx(p) - cx(t)) <= PALO_DX and abs(p[1] - t[1]) <= PALO_END and abs(p[3] - t[3]) <= PALO_END


def cabeza_ok(p, t) -> bool:
    return math.hypot(cx(p) - cx(t), cy(p) - cy(t)) <= CAB_DIST


def clip(b, w, h):
    return [max(0.0, b[0]), max(0.0, b[1]), min(float(w), b[2]), min(float(h), b[3])]


def assign(preds, truths, ok, cost):
    """One to one matching (Hungarian) of the pairs that ``ok`` accepts, cheapest total ``cost``. -> [(i, j)]."""
    if not preds or not truths:
        return []
    from scipy.optimize import linear_sum_assignment

    big = 1e6
    c = np.full((len(preds), len(truths)), big)
    for i, p in enumerate(preds):
        for j, t in enumerate(truths):
            if ok(p, t):
                c[i, j] = cost(p, t)
    rows, cols = linear_sum_assignment(c)
    return [(int(i), int(j)) for i, j in zip(rows, cols) if c[i, j] < big]


def member_cost(p, t) -> float:
    return abs(cx(p) - cx(t)) + (1.0 - v_overlap(p, t))


def match_palos(pred_palos, truth_palos):
    return assign(pred_palos, truth_palos, member_ok, member_cost)


def polys_iou(pa: list, pb: list) -> float:
    """Pixel IoU of the unions of two lists of polygons (each a list of [x, y])."""
    pts = [q for p in pa + pb for q in p]
    if not pts or not pa or not pb:
        return 0.0
    x0, y0 = math.floor(min(q[0] for q in pts)) - 1, math.floor(min(q[1] for q in pts)) - 1
    w, h = math.ceil(max(q[0] for q in pts)) - x0 + 2, math.ceil(max(q[1] for q in pts)) - y0 + 2

    def mask(ps):
        m = np.zeros((h, w), np.uint8)
        for p in ps:
            cv2.fillPoly(m, [np.round(np.array(p, float) - [x0, y0]).astype(np.int32)], 1)
        return m

    a, b = mask(pa), mask(pb)
    u = int((a | b).sum())
    return int((a & b).sum()) / u if u else 0.0


def poly_box(polys):
    pts = [q for p in polys for q in p]
    return [min(q[0] for q in pts), min(q[1] for q in pts), max(q[0] for q in pts), max(q[1] for q in pts)] if pts else None


# ------------------------------------------------------------------------------------------------ the samples and the pool


def load_samples(split: str, read_test_once: bool = False, data: Path = DATASET) -> list[dict]:
    """The grupos samples of a split. ``test`` only with ``read_test_once`` (the orchestrator reads it once)."""
    if split == "test" and not read_test_once:
        raise PermissionError("the test split is read once, by the orchestrator: pass --read-test-once")
    out = []
    with open(data / "samples.jsonl", encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            if d["categoria"] == "grupos" and d["split"] == split:
                out.append(d)
    return out


def element_of(s: dict) -> dict:
    """A candidate sample of ``tiles.crop_candidates`` as an element of the pool: its boxes and polys in crop pixels."""
    tx, ty = s["tile_box"][0], s["tile_box"][1]
    boxes = []
    for b in s["boxes"]:
        if not b["main"]:
            continue
        d = {"label": b["label"], "box": [b["x0"] + tx, b["y0"] + ty, b["x1"] + tx, b["y1"] + ty]}
        if b.get("polys"):
            d["polys"] = [[[x + tx, y + ty] for x, y in p["points"]] for p in b["polys"]]
        boxes.append(d)
    f = s.get("fields", {})
    return {"id": s["id"], "categoria": s["categoria"], "subgrupo": s["subgrupo"], "figures": f.get("figures") or ([f["figure"]] if "figure" in f else []),
            "counts": f.get("counts") or [], "boxes": boxes}


def build_pool(crop: str) -> list[dict]:
    """Every grupo, figura suelta and nota de adorno of a crop (full matcher records measured on the ink), in crop pixels."""
    from lab.granular import tiles as T

    res = T.crop_candidates(crop)
    if res["error"]:
        return []
    return [element_of(s) for s in res["samples"] if s["categoria"] in POOL_CATS]


def pool_of(crop: str, rebuild: bool = False, cache: Path = POOL_DIR) -> list[dict]:
    p = cache / f"{crop}.json"
    if p.is_file() and not rebuild:
        return json.loads(p.read_text())
    pool = build_pool(crop)
    cache.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(pool, separators=(",", ":")))
    return pool


def sample_tile(sample: dict) -> tuple[int, int]:
    tb = sample["tile_box"]
    return tb[2] - tb[0], tb[3] - tb[1]


def known_of(sample: dict, pool: list[dict]) -> list[dict]:
    """The elements of the pool that show in the tile of ``sample`` (not its main one), in tile pixels.

    {"id", "kind": grupo | figura | adorno, "subgrupo", "whole", "palos": [{"box", "figure", "count"}] (clipped, sorted by x, only the ones inside),
     "cabezas": [box], "polys": [[points]], "figures": [...], "counts": [...]}. ``whole``: every box of the element lies in the tile (>= 90 %)."""
    tx, ty = sample["tile_box"][0], sample["tile_box"][1]
    w, h = sample_tile(sample)
    tile = [0.0, 0.0, float(w), float(h)]
    out = []
    for el in pool:
        if el["id"] == sample["id"]:
            continue
        palos_all = sorted([b["box"] for b in el["boxes"] if b["label"] == "palo"], key=cx)
        palos, heads, polys = [], [], []
        whole = True
        for i, b in enumerate(palos_all):
            sb = [b[0] - tx, b[1] - ty, b[2] - tx, b[3] - ty]
            if area(sb) <= 0 or inter(sb, tile) < 0.9 * area(sb):
                whole = False
            inside = clip(sb, w, h)
            if inside[2] > inside[0] and inside[3] - inside[1] >= 0.4 * SP and 0 <= cx(sb) <= w:
                fig = el["figures"][i] if i < len(el["figures"]) else None
                cnt = el["counts"][i] if i < len(el["counts"]) else None
                palos.append({"box": inside, "figure": fig, "count": cnt, "i": i})
        for b in el["boxes"]:
            sb = [b["box"][0] - tx, b["box"][1] - ty, b["box"][2] - tx, b["box"][3] - ty]
            if b["label"] == "cabeza":
                if area(sb) > 0 and inter(sb, tile) < 0.9 * area(sb):
                    whole = False
                if inter(sb, tile) >= 0.5 * area(sb):
                    heads.append(sb)
            elif b["label"] == "linea-gruesa":
                if area(sb) > 0 and inter(sb, tile) < 0.9 * area(sb):
                    whole = False
                polys += [[[x - tx, y - ty] for x, y in p] for p in b.get("polys", [])]
        if not palos:
            continue
        out.append({"id": el["id"], "kind": POOL_CATS[el["categoria"]], "subgrupo": el["subgrupo"], "whole": whole, "palos": palos, "cabezas": heads,
                    "polys": polys, "figures": el["figures"], "counts": el["counts"]})
    return out


def main_truth(sample: dict) -> dict:
    """The main grupo of a tile: palos sorted by x with their figures and counts, heads, polys (tile pixels)."""
    bx = lambda b: [float(b["x0"]), float(b["y0"]), float(b["x1"]), float(b["y1"])]  # noqa: E731
    palos = sorted([bx(b) for b in sample["boxes"] if b["label"] == "palo" and b["main"]], key=cx)
    f = sample["fields"]
    polys = []
    for b in sample["boxes"]:
        if b["label"] == "linea-gruesa" and b["main"]:
            polys += [p["points"] for p in b.get("polys", [])] or [[[b["x0"], b["y0"]], [b["x1"], b["y0"]], [b["x1"], b["y1"]], [b["x0"], b["y1"]]]]
    return {"palos": palos, "figures": list(f["figures"]), "counts": list(f.get("counts") or []),
            "cabezas": [bx(b) for b in sample["boxes"] if b["label"] == "cabeza" and b["main"]], "polys": polys}


# ------------------------------------------------------------------------------------------------ a prediction


def load_pred(path: Path) -> dict | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text())


def member_figure(m: dict):
    if m.get("figure") in (8, 16, 32, 64):
        return m["figure"]
    k = max(int(m.get("left", 0) or 0), int(m.get("right", 0) or 0))
    return FIGURE_OF.get(k)


def grupo_view(g: dict) -> dict:
    ms = sorted(g.get("members", []), key=lambda m: cx(m["palo"]))
    polys = [p["points"] for p in g.get("polys", []) if p.get("points")]
    return {"score": float(g.get("score", 0.0)), "palos": [m["palo"] for m in ms], "figures": [member_figure(m) for m in ms], "polys": polys, "raw": g}


def touches_border(b, w, h) -> bool:
    return b[0] <= BORDER or b[1] <= BORDER or b[2] >= w - BORDER or b[3] >= h - BORDER


# ------------------------------------------------------------------------------------------------ one tile


def classify(g: dict, main: dict, known: list[dict]) -> dict:
    """Where a predicted grupo stands: which element(s) it shares palos with, and the best class (main > whole grupo > figura > ignored > unknown)."""
    sh_main = match_palos(g["palos"], main["palos"])
    sh = {}
    for k in known:
        pairs = match_palos(g["palos"], [p["box"] for p in k["palos"]])
        if pairs:
            sh[k["id"]] = (k, pairs)
    if sh_main:
        return {"cls": "main", "pairs": sh_main, "others": sorted(sh)}
    best = None
    for rank, test in enumerate((lambda k: k["kind"] == "grupo" and k["whole"], lambda k: k["kind"] == "figura" and k["whole"])):
        cand = [k for k, _ in sh.values() if test(k)]
        if cand:
            best = (("grupo", "figura")[rank], cand)
            break
    if best:
        return {"cls": best[0], "elements": [k["id"] for k in best[1]], "others": sorted(sh)}
    if sh:
        return {"cls": "ignored", "others": sorted(sh)}
    return {"cls": "unknown", "others": []}


def exact(g: dict, truth_palos, truth_figures) -> tuple[bool, bool, list]:
    """(members right, figures right, the wrong figures) of a predicted grupo against a truth grupo."""
    if len(g["palos"]) != len(truth_palos):
        return False, False, []
    pairs = match_palos(g["palos"], truth_palos)
    if len(pairs) != len(truth_palos):
        return False, False, []
    wrong = []
    for i, j in pairs:
        if g["figures"][i] != truth_figures[j]:
            wrong.append({"member": j + 1, "expected": truth_figures[j], "got": g["figures"][i]})
    return True, not wrong, sorted(wrong, key=lambda d: d["member"])


def main_outcome(main: dict, kept: list[dict], known: list[dict], tile_palos: list) -> dict:
    """Does a predicted grupo hold exactly the main grupo? If not, what kind of error (README section 3 and the module docstring)."""
    T = main["palos"]
    n = len(T)
    sharing = []
    for gi, g in enumerate(kept):
        pairs = match_palos(g["palos"], T)
        if pairs:
            sharing.append((gi, pairs))
    if not sharing:
        return {"ok": False, "members_right": False, "figures_right": False, "kind": "nothing", "detail": {"n_truth": n}, "gi": None}
    full = [(gi, p) for gi, p in sharing if len(p) == n]
    if full:
        best = None
        for gi, p in full:
            mr, fr, wrong = exact(kept[gi], T, main["figures"])
            key = (mr and fr, mr, kept[gi]["score"])
            if best is None or key > best[0]:
                best = (key, gi, mr, fr, wrong)
        _, gi, mr, fr, wrong = best
        if mr and fr:
            return {"ok": True, "members_right": True, "figures_right": True, "kind": None, "detail": {}, "gi": gi}
        if mr:
            return {"ok": False, "members_right": True, "figures_right": False, "kind": "wrong-figure", "detail": {"figures": wrong}, "gi": gi}
        g = kept[gi]
        matched_pred = {i for i, _ in match_palos(g["palos"], T)}
        extras = [g["palos"][i] for i in range(len(g["palos"])) if i not in matched_pred]
        other = what_extra(extras, known, tile_palos)
        if other:
            return {"ok": False, "members_right": False, "figures_right": False, "kind": "joined", "detail": {"extra": len(extras), "with": other}, "gi": gi}
        return {"ok": False, "members_right": False, "figures_right": False, "kind": "palo-extra", "detail": {"extra": len(extras)}, "gi": gi}
    if len(sharing) >= 2:
        return {"ok": False, "members_right": False, "figures_right": False, "kind": "split", "detail": {"pieces": len(sharing), "palos": [len(p) for _, p in sharing]},
                "gi": sharing[0][0]}
    gi, pairs = sharing[0]
    g = kept[gi]
    extra = len(g["palos"]) - len(pairs)
    if extra == 0:
        return {"ok": False, "members_right": False, "figures_right": False, "kind": "palo-missing", "detail": {"missing": n - len(pairs), "found": len(pairs)}, "gi": gi}
    matched_pred = {i for i, _ in pairs}
    extras = [g["palos"][i] for i in range(len(g["palos"])) if i not in matched_pred]
    return {"ok": False, "members_right": False, "figures_right": False, "kind": "wrong-members",
            "detail": {"missing": n - len(pairs), "extra": extra, "with": what_extra(extras, known, tile_palos)}, "gi": gi}


def what_extra(extras, known, tile_palos) -> list[str]:
    """The kinds of known element whose palos the extra members of a predicted grupo are (empty: they are nothing known)."""
    out = []
    for e in extras:
        hit = None
        for k in known:
            if any(member_ok(e, p["box"]) for p in k["palos"]):
                hit = k["kind"] + ("" if k["whole"] else "-cut")
                break
        if hit is None and any(member_ok(e, p) for p in tile_palos):
            hit = "known"
        if hit:
            out.append(hit)
    return out


def evaluate_tile(sample: dict, known: list[dict], pred: dict | None, thr: float = 0.5, det_thr: float = 0.5) -> dict:
    """The whole measure of one tile at one threshold. ``pred`` None is an empty prediction."""
    pred = pred or {}
    w, h = sample_tile(sample)
    main = main_truth(sample)
    kept = [grupo_view(g) for g in pred.get("grupos", []) if g.get("score", 0.0) >= thr and len(g.get("members", [])) >= 2]
    tile_palos = [[float(b["x0"]), float(b["y0"]), float(b["x1"]), float(b["y1"])] for b in sample["boxes"] if b["label"] == "palo"]
    tile_heads = [[float(b["x0"]), float(b["y0"]), float(b["x1"]), float(b["y1"])] for b in sample["boxes"] if b["label"] == "cabeza"]
    outcome = main_outcome(main, kept, known, tile_palos)
    # every predicted grupo: class and (for the precision) right or wrong
    cls = [classify(g, main, known) for g in kept]
    targets = [("main", main["palos"], main["figures"], main["polys"])] + [
        (k["id"], [p["box"] for p in k["palos"]], [p["figure"] for p in k["palos"]], k["polys"]) for k in known if k["kind"] == "grupo" and k["whole"]]
    right_for: dict[str, int] = {}  # target -> index of the predicted grupo that is right for it (the best score)
    for ti, (tid, tp, tf, _) in enumerate(targets):
        best = None
        for gi, g in enumerate(kept):
            mr, fr, _ = exact(g, tp, tf)
            if mr and fr and (best is None or g["score"] > kept[best]["score"]):
                best = gi
        if best is not None:
            right_for[tid] = best
    counted = tp = unknown = ignored = 0
    extra_rows = []
    for gi, (g, c) in enumerate(zip(kept, cls)):
        if c["cls"] == "unknown":
            unknown += 1
            extra_rows.append({"kind": "unknown-grupo", "grupo": gi, "score": g["score"], "members": len(g["palos"])})
            continue
        if c["cls"] == "ignored":
            ignored += 1
            continue
        counted += 1
        if gi in right_for.values():
            tp += 1
            continue
        if c["cls"] == "main":
            continue  # wrong for the main grupo: told by the main error
        what = {"grupo": "known-grupo", "figura": "figura"}.get(c["cls"], c["cls"])
        extra_rows.append({"kind": "extra-grupo", "grupo": gi, "score": g["score"], "on": what, "members": len(g["palos"])})
    # duplicates of a right grupo (a second predicted grupo exact for the same target) are in `counted` and not in `tp`
    for gi, (g, c) in enumerate(zip(kept, cls)):
        if c["cls"] == "main" and gi not in right_for.values() and outcome["ok"]:
            extra_rows.append({"kind": "extra-grupo", "grupo": gi, "score": g["score"], "on": "main-extra", "members": len(g["palos"])})
    # lineas gruesas
    line_truth = [(tid, tpolys) for tid, _, _, tpolys in targets if tpolys]
    line_pred = [(gi, g["polys"]) for gi, (g, c) in enumerate(zip(kept, cls)) if g["polys"] and c["cls"] in ("main", "grupo", "figura")]
    pairs = []
    for i, (_, pp) in enumerate(line_pred):
        for j, (_, tt) in enumerate(line_truth):
            v = polys_iou(pp, tt)
            if v >= LINE_IOU:
                pairs.append((v, i, j))
    pairs.sort(reverse=True)
    used_i, used_j, line_ious, line_box_ious = set(), set(), [], []
    for v, i, j in pairs:
        if i in used_i or j in used_j:
            continue
        used_i.add(i)
        used_j.add(j)
        line_ious.append(v)
        line_box_ious.append(iou(poly_box(line_pred[i][1]), poly_box(line_truth[j][1])))
    line = {"tp": len(used_i), "pred": len(line_pred), "truth": len(line_truth), "ious": line_ious, "box_ious": line_box_ious}
    pr_palos = [p["box"] for p in pred.get("palos", []) if p.get("score", 1.0) >= det_thr]
    pr_heads = [p["box"] for p in pred.get("cabezas", []) if p.get("score", 1.0) >= det_thr]
    palo = box_metric(pr_palos, tile_palos, palo_ok, sample["unknown_inside"].get("palo", 0), w, h)
    cabeza = box_metric(pr_heads, tile_heads, cabeza_ok, sample["unknown_inside"].get("cabeza", 0), w, h)
    return {"id": sample["id"], "subgrupo": sample["subgrupo"], "main": outcome, "n_pred": len(kept), "counted": counted, "tp": tp, "unknown": unknown, "ignored": ignored,
            "extra": extra_rows, "line": line, "palo": palo, "cabeza": cabeza, "n_truth": len(main["palos"]), "figures": main["figures"]}


def box_metric(preds, truths, ok, unknown_inside: int, w, h) -> dict:
    def cost(p, t):
        return math.hypot(cx(p) - cx(t), cy(p) - cy(t)) + abs(p[1] - t[1]) / 100.0

    pairs = assign(preds, truths, ok, cost)
    matched = {i for i, _ in pairs}
    unmatched = [p for i, p in enumerate(preds) if i not in matched]
    fp_inside = sum(1 for p in unmatched if not touches_border(p, w, h))
    return {"tp": len(pairs), "pred": len(preds), "truth": len(truths), "fp": fp_inside, "fp_forgiven": max(0, fp_inside - unknown_inside),
            "ious": [iou(preds[i], truths[j]) for i, j in pairs]}


# ------------------------------------------------------------------------------------------------ aggregate


def median(v):
    return float(np.median(v)) if len(v) else None


def rate(a, b):
    return round(a / b, 4) if b else None


def summarise(rs: list[dict]) -> dict:
    n = len(rs)
    mr = sum(r["main"]["members_right"] for r in rs)
    fr = sum(r["main"]["figures_right"] for r in rs)
    counted = sum(r["counted"] for r in rs)
    tp = sum(r["tp"] for r in rs)
    out = {"n": n, "members_right": mr, "members_right_rate": rate(mr, n), "figures_right": fr, "grupo_right": fr, "recall": rate(fr, n),
           "predicted": counted, "predicted_right": tp, "precision": rate(tp, counted),
           "unknown": sum(r["unknown"] for r in rs), "ignored": sum(r["ignored"] for r in rs),
           "errors": dict(Counter(r["main"]["kind"] for r in rs if r["main"]["kind"]))}
    p, rc = out["precision"], out["recall"]
    out["f1"] = round(2 * p * rc / (p + rc), 4) if p and rc else (0.0 if n else None)
    ln = [r["line"] for r in rs]
    ltp, lpred, ltruth = sum(x["tp"] for x in ln), sum(x["pred"] for x in ln), sum(x["truth"] for x in ln)
    out["linea-gruesa"] = {"tp": ltp, "pred": lpred, "truth": ltruth, "precision": rate(ltp, lpred), "recall": rate(ltp, ltruth),
                           "median_iou": median([v for x in ln for v in x["ious"]]), "median_box_iou": median([v for x in ln for v in x["box_ious"]])}
    for lab in ("palo", "cabeza"):
        m = [r[lab] for r in rs]
        t, pr, tr = sum(x["tp"] for x in m), sum(x["pred"] for x in m), sum(x["truth"] for x in m)
        fp, fpf = sum(x["fp"] for x in m), sum(x["fp_forgiven"] for x in m)
        out[lab] = {"tp": t, "pred": pr, "truth": tr, "recall": rate(t, tr), "precision": rate(t, t + fpf), "precision_strict": rate(t, t + fp),
                    "median_iou": median([v for x in m for v in x["ious"]])}
    return out


def table_of(rs: list[dict]) -> dict:
    by = defaultdict(list)
    for r in rs:
        by[r["subgrupo"]].append(r)
    t = {s: summarise(v) for s, v in sorted(by.items())}
    t["all"] = summarise(rs)
    return t


def measure(samples: list[dict], pool_of_crop, pred_dir: Path, thr: float = 0.5, det_thr: float = 0.5, thresholds=THRESHOLDS) -> dict:
    """-> {"results": [tile result at thr], "table": ..., "sweep": [...], "missing_pred": n, "times": ...}."""
    preds, missing, times = {}, 0, defaultdict(list)
    for s in samples:
        p = load_pred(pred_dir / f"{s['id']}.json")
        if p is None:
            missing += 1
        else:
            for k in ("time_cpu", "time_gpu"):
                if isinstance(p.get(k), (int, float)):
                    times[k].append(float(p[k]))
        preds[s["id"]] = p
    knowns = {s["id"]: known_of(s, pool_of_crop(s["crop"])) for s in samples}
    results = [evaluate_tile(s, knowns[s["id"]], preds[s["id"]], thr, det_thr) for s in samples]
    sweep = []
    for t in sorted(set(thresholds) | {thr}):
        rs = results if t == thr else [evaluate_tile(s, knowns[s["id"]], preds[s["id"]], t, det_thr) for s in samples]
        tab = table_of(rs)
        row = {"thr": t, **{k: tab["all"][k] for k in ("members_right_rate", "recall", "precision", "f1", "predicted", "unknown", "figures_right")},
               "by_subgrupo": {s: {"recall": v["recall"], "precision": v["precision"]} for s, v in tab.items() if s != "all"}}
        sweep.append(row)
    return {"results": results, "table": table_of(results), "sweep": sweep, "missing_pred": missing, "known": knowns,
            "time": {k: {"median_s": median(v), "mean_s": float(np.mean(v)), "n": len(v)} for k, v in times.items()}}


def error_rows(samples: list[dict], results: list[dict], thr: float) -> list[dict]:
    by = {s["id"]: s for s in samples}
    rows = []
    for r in results:
        s = by[r["id"]]
        base = {"id": r["id"], "crop": s["crop"], "subgrupo": r["subgrupo"], "thr": thr, "n_truth": r["n_truth"], "n_pred": r["n_pred"]}
        m = r["main"]
        if not m["ok"]:
            rows.append({**base, "kind": m["kind"], "detail": m["detail"], "figures": r["figures"], "predicted_grupo": m["gi"]})
        for e in r["extra"]:
            rows.append({**base, **e})
    return rows


# ------------------------------------------------------------------------------------------------ truth as a prediction (for the proofs)


def _heads_of_palos(palos, heads):
    """Each head to the nearest palo (gap in x, then in y)."""
    out = [[] for _ in palos]
    for hb in heads:
        best, bd = None, 1e9
        for i, p in enumerate(palos):
            gx = max(p[0] - hb[2], hb[0] - p[2], 0.0)
            gy = max(p[1] - hb[3], hb[1] - p[3], 0.0)
            d = gx + gy + abs(cx(p) - cx(hb)) * 0.01
            if d < bd:
                best, bd = i, d
        if best is not None:
            out[best].append(hb)
    return out


def _pred_grupo(palos, heads, figures, counts, polys, score=1.0):
    hs = _heads_of_palos(palos, heads)
    members = []
    for i, p in enumerate(palos):
        left = right = 0
        if i < len(counts) and counts[i]:
            left, right = (int(x) for x in str(counts[i]).split("/"))
        elif figures[i]:
            left = right = {8: 1, 16: 2, 32: 3, 64: 4}.get(figures[i], 1)
        hy = np.mean([cy(b) for b in hs[i]]) if hs[i] else None
        up = bool(hy is not None and hy > cy(p))
        members.append({"palo": [float(v) for v in p], "tip": [cx(p), float(p[1] if up else p[3])], "up": up, "heads": hs[i], "left": left, "right": right,
                        "figure": figures[i], "score": score})
    allb = [b for m in members for b in [m["palo"]] + m["heads"]]
    box = [min(b[0] for b in allb), min(b[1] for b in allb), max(b[2] for b in allb), max(b[3] for b in allb)]
    return {"score": score, "box": box, "members": members, "polys": [{"level": 1, "stub": False, "points": [list(q) for q in p]} for p in polys]}


def truth_to_pred(sample: dict, known: list[dict], score: float = 1.0) -> dict:
    """The truth of a tile written as a prediction: the main grupo, every known grupo (the notas de adorno and the cut ones too), every box."""
    main = main_truth(sample)
    gs = [_pred_grupo(main["palos"], main["cabezas"], main["figures"], main["counts"], main["polys"], score)]
    for k in known:
        if k["kind"] == "figura" or len(k["palos"]) < 2:
            continue
        gs.append(_pred_grupo([p["box"] for p in k["palos"]], k["cabezas"], [p["figure"] for p in k["palos"]], [p["count"] for p in k["palos"]], k["polys"], score))
    box = lambda b: [float(b["x0"]), float(b["y0"]), float(b["x1"]), float(b["y1"])]  # noqa: E731
    return {"grupos": gs, "cabezas": [{"box": box(b), "score": score} for b in sample["boxes"] if b["label"] == "cabeza"],
            "palos": [{"box": box(b), "score": score} for b in sample["boxes"] if b["label"] == "palo"]}


# ------------------------------------------------------------------------------------------------ report


def fmt(v, pct=True):
    if v is None:
        return "  - "
    return f"{100 * v:5.1f}" if pct else f"{v:.2f}"


def print_table(tab: dict, sweep: list, thr: float, out=print) -> None:
    out(f"threshold on the grupo score: {thr}")
    out(f"{'subgrupo':26s} {'n':>4s} {'members':>8s} {'grupo':>6s} {'recall':>6s} {'prec':>6s} {'unkn':>5s} | {'linea P':>7s} {'R':>6s} {'IoU':>5s} | {'palo P':>6s} {'R':>6s} {'IoU':>5s} | {'cab P':>6s} {'R':>6s} {'IoU':>5s}")
    for s, v in tab.items():
        l, p, c = v["linea-gruesa"], v["palo"], v["cabeza"]
        out(f"{s:26s} {v['n']:4d} {fmt(v['members_right_rate']):>8s} {v['figures_right']:6d} {fmt(v['recall']):>6s} {fmt(v['precision']):>6s} {v['unknown']:5d} | "
            f"{fmt(l['precision']):>7s} {fmt(l['recall']):>6s} {fmt(l['median_iou'], False):>5s} | {fmt(p['precision']):>6s} {fmt(p['recall']):>6s} {fmt(p['median_iou'], False):>5s} | "
            f"{fmt(c['precision']):>6s} {fmt(c['recall']):>6s} {fmt(c['median_iou'], False):>5s}")
    out("errors of the main grupos (kind: count): " + ", ".join(f"{k} {v}" for k, v in sorted(tab["all"]["errors"].items(), key=lambda kv: -kv[1])))
    out("sweep on the grupo score: thr  recall  precision  f1  predicted  unknown")
    for r in sweep:
        out(f"   {r['thr']:.2f}  {fmt(r['recall']):>6s} {fmt(r['precision']):>6s} {fmt(r['f1'], False):>5s} {r['predicted']:6d} {r['unknown']:5d}")


def run(pred_dir: Path, split: str, out_dir: Path | None = None, thr: float = 0.5, det_thr: float = 0.5, read_test_once: bool = False, rebuild_pool: bool = False,
        quiet: bool = False) -> dict:
    samples = load_samples(split, read_test_once)
    m = measure(samples, lambda c: pool_of(c, rebuild_pool), Path(pred_dir), thr, det_thr)
    out_dir = Path(out_dir) if out_dir else Path(pred_dir).parent / f"measure-{split}"
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = error_rows(samples, m["results"], thr)
    (out_dir / "errors.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    metrics = {"split": split, "pred": str(pred_dir), "thr": thr, "det_thr": det_thr, "n_tiles": len(samples), "missing_pred": m["missing_pred"], "table": m["table"],
               "sweep": m["sweep"], "time": m["time"], "errors_by_kind": dict(Counter(r["kind"] for r in rows))}
    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=1))
    if not quiet:
        print(f"{len(samples)} tiles of {split}; {m['missing_pred']} without prediction (counted as empty)")
        print_table(m["table"], m["sweep"], thr)
        print("time per image:", m["time"] or "not given in the predictions (time_cpu / time_gpu)")
        print(f"wrote {out_dir}/metrics.json and errors.jsonl ({len(rows)} rows: {dict(Counter(r['kind'] for r in rows))})")
    return metrics


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="The measure of the Grupos detector on the granular tiles")
    ap.add_argument("--pred", required=True, type=Path, help="folder with <sample id>.json")
    ap.add_argument("--split", required=True, choices=("train", "val", "test"))
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--thr", type=float, default=0.5, help="threshold on the grupo score for the table")
    ap.add_argument("--det-thr", type=float, default=0.5, help="threshold on the score of the cabezas and palos lists")
    ap.add_argument("--read-test-once", action="store_true", help="the orchestrator only: allow the test split")
    ap.add_argument("--rebuild-pool", action="store_true")
    a = ap.parse_args(argv)
    if a.split == "test" and not a.read_test_once:
        print("refused: the test split is read once, by the orchestrator (--read-test-once)", file=sys.stderr)
        return 2
    run(a.pred, a.split, a.out, a.thr, a.det_thr, a.read_test_once, a.rebuild_pool)
    return 0


if __name__ == "__main__":
    sys.exit(main())
