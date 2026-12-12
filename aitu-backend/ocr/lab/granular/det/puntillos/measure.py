"""The official measure of the Puntillos y numeros detector (rules: ``lab/granular/det/README.md`` section 9) on granular tiles and on whole crops.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.puntillos.measure --pred DIR --split val [--crops-pred DIR2] [--thr 0.5]
    ... --baseline [--split val]     # the OCR of today (``granular/ocr/<crop>.json``: dots, digits) through the same measure

``--pred DIR`` = ``<sample id>.json`` of the tiles of the categoria ``puntillos`` of the split; ``--crops-pred DIR2`` = ``<crop>.json`` of whole crops. ``--split test`` refuses without ``--read-test-once``.

What counts (every prediction with score >= ``--thr`` is classified in this order):
PUNTILLO: ``right`` = centre within 5 px of a truth puntillo of a note and box IoU >= 0.4 (the best score takes a truth, another on the same one is ``dup``); ``right-silencio`` = the same on the
  puntillo of a silencio sample (reported apart); errors: ``picado`` (centred over or under a known head, or on a known picado), ``clave`` (on the dots of a known clave de fa), ``on-text`` (on a known text or
  number), ``extra`` (right of a known head of a unit whose truth has no dot, the truth being complete: ``complete`` crops only), ``extra-dotted`` is NOT an error (a dotted unit may hold a dot the matcher
  did not write: ``unknown``); ``unknown`` = nothing known explains it (a dot right of a silencio no sample explains, a dirt speck...). ``border`` (tiles): touching the tile's border: ignored.
  Recall per subgrupo (puntillo = units with 1 dot, doble-puntillo = units with 2 dots: each dot of the truth found) = dots found / truth dots; precision = right / (right + errors) (``precision_strict``
  counts the unknowns as wrong). **Unit right** (counts most): for every known unit (one stem; units of a ``complete`` crop with no dot count too) the dots given to its heads (by the predicted ``head`` box;
  the most on one head) say the truth's ``dots`` (0, 1, 2); reported per dots 0 / 1 / 2.
NUMERO: ``right`` = box IoU >= 0.5 with a truth number and the same ``n``; ``wrong-n`` (IoU >= 0.5, other ``n``); ``fingering`` (on a text digit 1..5 of the matcher's texto that no truth number explains, or on a
  head's fingering place); ``on-text``; ``unknown`` otherwise (the truth writes numbers only over notes joined by líneas gruesas). Recall per n class (3, other 1 digit, 2 digits).
Writes ``metrics.json``, ``errors-*.jsonl``, ``unknowns-*.jsonl`` and prints a table."""
from __future__ import annotations
import argparse, json, sys
from collections import Counter
from pathlib import Path
import cv2, numpy as np
from . import known as K
from ... import tiles as T

SP = 24.0
OUT = K.G / "det" / "puntillos"
THR_NUM = 0.35   # the numeros count from this score (the classifier's probability); the puntillos from --thr
THRS = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)


def iou(a, b): return K._iou(a, b)


def cen(b): return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


def inside(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0]); h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0: return 0.0
    return w * h / max(1e-9, min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])))


def dot_match(p, t):
    (px, py), (tx, ty) = cen(p), cen(t)
    return abs(px - tx) <= 5 and abs(py - ty) <= 5 and iou(p, t) >= 0.4


# ------------------------------------------------------------------------------------------------ the truth of a crop or a tile
def truth_of(cid: str, tile=None, sample=None) -> dict:
    """the known of a crop in its own pixels, or cut to a tile (``tile`` = tile_box in crop pixels): what lies inside the tile, shifted. ``main`` marks the units of the tile's sample."""
    kn = K.known(cid)
    if tile is None:
        return {**kn, "size": (kn["W"], kn["H"]), "main_units": None, "tile": False}
    x0, y0, x1, y1 = tile; mv = lambda b: [b[0] - x0, b[1] - y0, b[2] - x0, b[3] - y0]; box = [0, 0, x1 - x0, y1 - y0]
    inb = lambda b: inside(mv(b), box) >= 0.5
    hmap, heads = {}, []
    for i, h in enumerate(kn["heads"]):
        if inside(mv(h["box"]), box) >= 0.4: hmap[i] = len(heads); heads.append({**h, "box": mv(h["box"])})
    units = []; umap = {}
    for ui, u in enumerate(kn["units"]):
        hs = [hmap[i] for i in u["heads"] if i in hmap]
        if hs and len(hs) == len(u["heads"]): umap[ui] = len(units); units.append({**u, "heads": hs})
    for h in heads: h["unit"] = umap.get(h["unit"], None)
    dots = [{**d, "box": mv(d["box"]), "head": hmap.get(d["head"]) if d["head"] is not None else None} for d in kn["dots"] if inb(d["box"])]
    main, main_dots = set(), set()
    if sample is not None and sample["categoria"] != "silencios":
        mains = [[tile[0] + b["x0"] - x0, tile[1] + b["y0"] - y0, tile[0] + b["x1"] - x0, tile[1] + b["y1"] - y0] for b in sample["boxes"] if b["label"] == "puntillo" and b["main"]]
        for i, d in enumerate(dots):
            if any(dot_match(d["box"], m) for m in mains):
                main_dots.add(i)
                if d["head"] is not None and heads[d["head"]]["unit"] is not None: main.add(heads[d["head"]]["unit"])
    return {"W": x1 - x0, "H": y1 - y0, "size": (x1 - x0, y1 - y0), "heads": heads, "units": units, "dots": dots, "complete": kn["complete"], "tile": True, "main_units": main, "main_dots": main_dots,
            "sil": [{**s, "box": mv(s["box"]), "dot": mv(s["dot"]) if s["dot"] else None} for s in kn["sil"] if inb(s["box"])], "picados": [{"box": mv(d["box"])} for d in kn["picados"] if inb(d["box"])],
            "claves": [{**c, "box": mv(c["box"])} for c in kn["claves"] if inb(c["box"])], "numeros": [{**n, "box": mv(n["box"])} for n in kn["numeros"] if inb(n["box"])],
            "texto": [{**t, "box": mv(t["box"])} for t in kn["texto"] if inb(t["box"])]}


def truth_as_pred(tr: dict) -> dict:
    """the truth written as a prediction (the test of the measure: it must give 100 %)"""
    pun = []
    for d in tr["dots"]:
        h = tr["heads"][d["head"]]["box"] if d["head"] is not None else None
        pun.append({"box": d["box"], "of": "nota", "head": h, "order": d["order"], "pentagrama": None, "score": 1.0})
    for s in tr["sil"]:
        if s["dot"]: pun.append({"box": s["dot"], "of": "silencio", "head": s["box"], "order": 1, "pentagrama": None, "score": 1.0})
    return {"puntillos": pun, "numeros": [{"box": n["box"], "n": n["n"], "bracket": None, "grupo": None, "pentagrama": None, "score": 1.0} for n in tr["numeros"]]}


# ------------------------------------------------------------------------------------------------ classification
def classify_puntillos(preds, tr):
    """-> [(class, detail, truth index or None)] in the order of ``preds`` (sorted by score) and the matched truth dots {i: pred index}"""
    out, taken, taken_s = [], {}, {}
    W, H = tr["size"]
    for k, p in enumerate(preds):
        b = p["box"]; px, py = cen(b)
        best = None
        for i, d in enumerate(tr["dots"]):
            if dot_match(b, d["box"]):
                sc = iou(b, d["box"])
                if best is None or sc > best[0]: best = (sc, i)
        if best is not None:
            if best[1] in taken: out.append(("dup", "", best[1])); continue
            taken[best[1]] = k; out.append(("right", "", best[1])); continue
        bs = None
        for i, s in enumerate(tr["sil"]):
            if s["dot"] and dot_match(b, s["dot"]): bs = i
        if bs is not None:
            if bs in taken_s: out.append(("dup", "", None)); continue
            taken_s[bs] = k; out.append(("right-silencio", "", bs)); continue
        if tr["tile"] and (b[0] <= 1 or b[1] <= 1 or b[2] >= W - 1 or b[3] >= H - 1): out.append(("border", "", None)); continue
        # known explanations
        if any(inside(b, c["box"]) >= 0.5 and c["kind"] == "clave-de-fa" for c in tr["claves"]): out.append(("clave", "", None)); continue
        if any(iou(b, q["box"]) >= 0.3 for q in tr["picados"]): out.append(("picado", "record", None)); continue
        if any(inside(b, t["box"]) >= 0.5 for t in tr["numeros"]) or any(inside(b, t["box"]) >= 0.5 and not t["text"].strip().isdigit() for t in tr["texto"]): out.append(("on-text", "", None)); continue
        pk = None
        for h in tr["heads"]:
            if h["small"] or h["unit"] is None: continue
            hb = h["box"]; hx, hy = cen(hb); dx, dy = px - hb[2], py - hy
            if abs(px - hx) <= 0.7 * SP and 0.7 * SP < abs(py - hy) <= 2.8 * SP and pk is None: pk = h
            if -0.4 * SP <= dx <= 2.8 * SP and abs(dy) <= 1.2 * SP:
                u = tr["units"][h["unit"]]
                if u["dots"] == 0 and tr["complete"]: out.append(("extra", f"right of {h['name']}", None)); break
                if u["dots"] > 0: out.append(("unknown", "extra-in-dotted-unit", None)); break
        else:
            if pk is not None: out.append(("picado", "derived", None)); continue
            out.append(("unknown", "", None))
            continue
        # break of the for loop: appended already
    return out, taken, taken_s


def classify_numeros(preds, tr):
    out, taken = [], {}
    for k, p in enumerate(preds):
        b = p["box"]
        best = None
        for i, n in enumerate(tr["numeros"]):
            v = iou(b, n["box"])
            if v >= 0.5 and (best is None or v > best[0]): best = (v, i)
        if best is not None:
            t = tr["numeros"][best[1]]
            if p.get("n") != t["n"]: out.append(("wrong-n", f"{p.get('n')} on {t['n']}", best[1])); continue
            if best[1] in taken: out.append(("dup", "", best[1])); continue
            taken[best[1]] = k; out.append(("right", "", best[1])); continue
        found = None
        for i, n in enumerate(tr["numeros"]):
            if iou(b, n["box"]) >= 0.2 or inside(b, n["box"]) >= 0.6: found = i
        if found is not None: out.append(("box", "", found)); continue
        fing = None
        for t in tr["texto"]:
            if inside(b, t["box"]) >= 0.5 or iou(b, t["box"]) >= 0.4:
                txt = t["text"].strip()
                fing = ("fingering" if txt in ("1", "2", "3", "4", "5") and "truth" not in t["src"] else ("on-text" if not txt.isdigit() else "digit"))
        if fing == "fingering": out.append(("fingering", "", None)); continue
        if fing == "on-text": out.append(("on-text", "", None)); continue
        if tr["tile"] and (b[0] <= 1 or b[1] <= 1 or b[2] >= tr["size"][0] - 1 or b[3] >= tr["size"][1] - 1): out.append(("border", "", None)); continue
        out.append(("unknown", fing or "", None))
    return out, taken


def unit_stats(preds_cls, preds, tr, only_main=False):
    """-> list of (unit index, truth dots, predicted dots)"""
    cnt: dict = {}
    for (c, d, i), p in zip(preds_cls, preds):
        if c in ("border", "dup", "right-silencio") or p.get("of") == "silencio": continue
        hb = p.get("head")
        if hb is None: continue
        best = None
        for hi, h in enumerate(tr["heads"]):
            if h["unit"] is None: continue
            v = iou(hb, h["box"]); dc = np.hypot(*(np.array(cen(hb)) - np.array(cen(h["box"]))))
            if (v >= 0.3 or dc <= 0.6 * SP) and (best is None or dc < best[0]): best = (dc, hi)
        if best is not None: cnt[best[1]] = cnt.get(best[1], 0) + 1
    res = []
    for ui, u in enumerate(tr["units"]):
        if u["small"]: continue
        if only_main and tr["main_units"] is not None and ui not in tr["main_units"]: continue
        if u["dots"] == 0 and not tr["complete"]: continue
        pd = max([cnt.get(hi, 0) for hi in u["heads"]] + [0])
        res.append((ui, u["dots"], pd))
    return res


# ------------------------------------------------------------------------------------------------ the measure
def new_acc():
    return {"truth": Counter(), "found": Counter(), "pred_right": 0, "pred_err": Counter(), "pred_unk": 0, "pred_sil": 0, "units": Counter(), "units_right": Counter(), "n_truth": Counter(), "n_right": Counter(),
            "n_found": Counter(), "np_right": 0, "np_err": Counter(), "np_unk": 0, "ious": [], "wrong_head": 0, "right_dots": 0}


def n_class(n): return "n3" if n == 3 else ("n-1digit" if n < 10 else "n-2digits")


def measure_one(acc, preds, tr, thr, uid, errors_out, unknowns_out, tile_main_only=False):
    pp = sorted([p for p in preds.get("puntillos", []) if p["score"] >= thr], key=lambda p: -p["score"])
    npn = sorted([p for p in preds.get("numeros", []) if p["score"] >= THR_NUM], key=lambda p: -p["score"])
    cls, taken, taken_s = classify_puntillos(pp, tr)
    for (c, d, i), p in zip(cls, pp):
        if c == "right": acc["pred_right"] += 1
        elif c == "right-silencio": acc["pred_sil"] += 1
        elif c == "unknown": acc["pred_unk"] += 1; unknowns_out.append({"id": uid, "item": "puntillo", "box": p["box"], "score": p["score"], "detail": d})
        elif c in ("border", "dup"):
            if c == "dup": acc["pred_err"]["dup"] += 1; errors_out.append({"id": uid, "kind": "dup", "item": "puntillo", "box": p["box"], "score": p["score"]})
        else: acc["pred_err"][c] += 1; errors_out.append({"id": uid, "kind": c, "detail": d, "item": "puntillo", "box": p["box"], "score": p["score"]})
    # recall: the truth dots by the subgrupo of their unit
    main_dots = tr.get("main_dots") if tile_main_only else None
    for i, d in enumerate(tr["dots"]):
        if main_dots is not None and i not in main_dots: continue
        u = tr["units"][tr["heads"][d["head"]]["unit"]] if d["head"] is not None and tr["heads"][d["head"]]["unit"] is not None else None
        sub = "doble-puntillo" if (u and u["dots"] >= 2) else "puntillo"
        acc["truth"][sub] += 1
        if i in taken:
            acc["found"][sub] += 1; acc["ious"].append(iou(pp[taken[i]]["box"], d["box"]))
            if d["head"] is not None and pp[taken[i]].get("head") is not None:
                hb = tr["heads"][d["head"]]["box"]
                if np.hypot(*(np.array(cen(pp[taken[i]]["head"])) - np.array(cen(hb)))) > 0.6 * SP and iou(pp[taken[i]]["head"], hb) < 0.3: acc["wrong_head"] += 1
        else:
            why = next((c for (c, dd, j), q in zip(cls, pp) if j == i and c != "right"), "missed-nothing")
            errors_out.append({"id": uid, "kind": "missed:" + why, "item": "puntillo", "truth": d["box"], "sub": sub})
    if not tile_main_only:
        for i, s in enumerate(tr["sil"]):
            if s["dot"]:
                acc["truth"]["silencio-puntillo"] += 1
                if i in taken_s: acc["found"]["silencio-puntillo"] += 1
                else: errors_out.append({"id": uid, "kind": "missed:silencio-dot", "item": "puntillo", "truth": s["dot"], "sub": "silencio-puntillo"})
    for ui, td, pd in unit_stats(cls, pp, tr, only_main=tile_main_only):
        k = f"dots{td}"; acc["units"][k] += 1; acc["units"]["all"] += 1
        if pd == td: acc["units_right"][k] += 1; acc["units_right"]["all"] += 1
        else: errors_out.append({"id": uid, "kind": "unit-wrong", "item": "unit", "truth_dots": td, "pred_dots": pd, "box": tr["heads"][tr["units"][ui]["heads"][0]]["box"]})
    # numeros
    ncls, ntaken = classify_numeros(npn, tr)
    for (c, d, i), p in zip(ncls, npn):
        if c == "right": acc["np_right"] += 1
        elif c == "unknown": acc["np_unk"] += 1; unknowns_out.append({"id": uid, "item": "numero", "box": p["box"], "n": p.get("n"), "score": p["score"], "detail": d})
        elif c in ("border", "box"):
            if c == "box": acc["np_err"]["box"] += 1; errors_out.append({"id": uid, "kind": "box", "item": "numero", "box": p["box"], "n": p.get("n"), "score": p["score"]})
        else: acc["np_err"][c] += 1; errors_out.append({"id": uid, "kind": c, "detail": d, "item": "numero", "box": p["box"], "n": p.get("n"), "score": p["score"]})
    if not tile_main_only:
        for i, n in enumerate(tr["numeros"]):
            k = n_class(n["n"]); acc["n_truth"][k] += 1; acc["n_truth"]["all"] += 1
            near = [(c, p) for (c, d, j), p in zip(ncls, npn) if j == i]
            if any(c in ("right", "wrong-n", "dup", "box") for c, p in near): acc["n_found"][k] += 1; acc["n_found"]["all"] += 1
            if i in ntaken: acc["n_right"][k] += 1; acc["n_right"]["all"] += 1
            else: errors_out.append({"id": uid, "kind": "missed-numero:" + (near[0][0] if near else "nothing"), "item": "numero", "truth": n["box"], "n": n["n"], "pred_n": near[0][1].get("n") if near else None})


def summarise(a):
    f = lambda x, y: x / y if y else None
    rows = {}
    for sub in ("puntillo", "doble-puntillo", "silencio-puntillo"):
        rows[sub] = {"truth": a["truth"][sub], "found": a["found"][sub], "recall": f(a["found"][sub], a["truth"][sub])}
    r, e, u = a["pred_right"], sum(a["pred_err"].values()), a["pred_unk"]
    rows["puntillos_all"] = {"truth": a["truth"]["puntillo"] + a["truth"]["doble-puntillo"], "found": a["found"]["puntillo"] + a["found"]["doble-puntillo"],
                             "recall": f(a["found"]["puntillo"] + a["found"]["doble-puntillo"], a["truth"]["puntillo"] + a["truth"]["doble-puntillo"]),
                             "pred_right": r, "pred_errors": e, "pred_unknown": u, "pred_right_silencio": a["pred_sil"], "precision": f(r, r + e), "precision_strict": f(r, r + e + u), "errors": dict(a["pred_err"]),
                             "median_iou": float(np.median(a["ious"])) if a["ious"] else None, "wrong_head": a["wrong_head"]}
    rows["units"] = {k: {"n": a["units"][k], "right": a["units_right"][k], "acc": f(a["units_right"][k], a["units"][k])} for k in ("all", "dots0", "dots1", "dots2")}
    ne, nu = sum(a["np_err"].values()), a["np_unk"]
    rows["numeros"] = {"truth": a["n_truth"]["all"], "right": a["n_right"]["all"], "found": a["n_found"]["all"], "recall": f(a["n_right"]["all"], a["n_truth"]["all"]), "pred_right": a["np_right"],
                       "pred_errors": ne, "pred_unknown": nu, "precision": f(a["np_right"], a["np_right"] + ne), "precision_strict": f(a["np_right"], a["np_right"] + ne + nu), "errors": dict(a["np_err"]),
                       "per_class": {k: {"truth": a["n_truth"][k], "right": a["n_right"][k], "found": a["n_found"][k]} for k in ("n3", "n-1digit", "n-2digits")}}
    return rows


def units_of(split: str, tiles: bool):
    if tiles:
        out = []
        for lst in K.samples_by_crop().values():
            for s in lst:
                if s["split"] == split and s["categoria"] == "puntillos": out.append((s["id"], s["crop"], s))
        return sorted(out, key=lambda u: u[0])
    return [(c, c, None) for c in K.crops_of(split)]


def read_pred(path: Path):
    if not path.is_file(): return None
    d = json.load(open(path)); return {"puntillos": d.get("puntillos", []), "numeros": d.get("numeros", [])}


def measure(pred_dir, split, thr, errors_out, unknowns_out, tiles=False, pdfs=(), preds_fn=None, only_crops=None, skip_crops=()):
    acc = new_acc(); missing = 0
    for uid, cid, s in units_of(split, tiles):
        if pdfs and cid.split("__p0")[0] not in pdfs: continue
        if only_crops is not None and cid not in only_crops: continue
        if cid in skip_crops: continue
        try: tr = truth_of(cid, s["tile_box"] if s else None, s)
        except Exception as e:  # noqa
            print("no truth", cid, repr(e)[:80], file=sys.stderr); continue
        pr = preds_fn(uid, cid, s) if preds_fn else read_pred(Path(pred_dir) / f"{uid}.json")
        if pr is None: missing += 1; pr = {"puntillos": [], "numeros": []}
        measure_one(acc, pr, tr, thr, uid, errors_out, unknowns_out, tile_main_only=tiles)
    return acc, missing


# ------------------------------------------------------------------------------------------------ the OCR of today
def ocr_preds(cid: str, tile=None, assigned=True) -> dict:
    """the OCR's dots (every one a puntillo; ``assigned``: only a dot right of an OCR head) and digits (a numero with no ``n``) in the pixels of the crop or the tile"""
    o, _ = T.load_ocr(cid)
    if not o: return {"puntillos": [], "numeros": []}
    dx, dy = (tile[0], tile[1]) if tile else (0, 0); pun, num = [], []
    for d in o.get("dots", []):
        b = [d["x"] - dx - 5, d["y"] - dy - 5, d["x"] - dx + 5, d["y"] - dy + 5]; hd = None; bestd = None
        for h in o.get("heads", []):
            hb = [h["x"] - dx - h["w"] / 2, h["y"] - dy - h["h"] / 2, h["x"] - dx + h["w"] / 2, h["y"] - dy + h["h"] / 2]
            ddx, ddy = b[0] + 5 - hb[2], b[1] + 5 - (hb[1] + hb[3]) / 2
            if -0.4 * SP <= ddx <= 2.8 * SP and abs(ddy) <= 1.2 * SP and (bestd is None or ddx + abs(ddy) < bestd): bestd, hd = ddx + abs(ddy), hb
        if assigned and hd is None: continue
        pun.append({"box": b, "of": "nota", "head": hd, "order": 1, "pentagrama": None, "score": 1.0})
    for d in o.get("digits", []):
        num.append({"box": [d["x"] - dx - 10, d["y"] - dy - 13, d["x"] - dx + 10, d["y"] - dy + 13], "n": None, "bracket": None, "grupo": None, "pentagrama": None, "score": 1.0})
    if tile:
        W, H = tile[2] - tile[0], tile[3] - tile[1]
        pun = [p for p in pun if 0 <= cen(p["box"])[0] < W and 0 <= cen(p["box"])[1] < H]; num = [p for p in num if 0 <= cen(p["box"])[0] < W and 0 <= cen(p["box"])[1] < H]
    return {"puntillos": pun, "numeros": num}


def show(name, M):
    S = M["subgrupos"]; f = lambda v: "   -   " if v is None else f"{v:7.3f}"
    print(f"== {name}: split {M['split']} thr {M['thr']} missing_pred {M.get('missing_pred')}")
    for k in ("puntillo", "doble-puntillo", "silencio-puntillo"):
        r = S[k]; print(f"  {k:20s} truth {r['truth']:4d} found {r['found']:4d} recall {f(r['recall'])}")
    r = S["puntillos_all"]
    print(f"  puntillos all: recall {f(r['recall'])} precision {f(r['precision'])} strict {f(r['precision_strict'])} (right/err/unk {r['pred_right']}/{r['pred_errors']}/{r['pred_unknown']}, silencio right {r['pred_right_silencio']}) medIoU {f(r['median_iou'])} wrong-head {r['wrong_head']} errors {r['errors']}")
    print("  units:", {k: (v['right'], v['n'], round(v['acc'], 3) if v['acc'] is not None else None) for k, v in S["units"].items()})
    r = S["numeros"]
    print(f"  numeros: truth {r['truth']} right {r['right']} (found {r['found']}) recall {f(r['recall'])} precision {f(r['precision'])} strict {f(r['precision_strict'])} (r/e/u {r['pred_right']}/{r['pred_errors']}/{r['pred_unknown']}) errors {r['errors']} classes {r['per_class']}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pred", default=""); ap.add_argument("--crops-pred", default=""); ap.add_argument("--split", default="val", choices=("train", "val", "test")); ap.add_argument("--thr", type=float, default=0.5)
    ap.add_argument("--baseline", action="store_true"); ap.add_argument("--raw-dots", action="store_true", help="baseline: every OCR dot is a puntillo (not only the ones right of an OCR head)")
    ap.add_argument("--thr-num", type=float, default=0.35); ap.add_argument("--only-pdfs", default=""); ap.add_argument("--out", default=""); ap.add_argument("--read-test-once", action="store_true"); ap.add_argument("--quiet", action="store_true"); ap.add_argument("--no-sweep", action="store_true")
    a = ap.parse_args(argv)
    global THR_NUM
    THR_NUM = a.thr_num
    if a.split == "test" and not a.read_test_once:
        print("refused: granular test is read once, by the orchestrator (--read-test-once)", file=sys.stderr); return 2
    pdfs = tuple(x for x in a.only_pdfs.split(",") if x); M_all = {}
    base = Path(a.pred or a.crops_pred or OUT / "baseline"); out = Path(a.out) if a.out else (OUT / "baseline" if a.baseline else base.parent / f"measure-{a.split}"); out.mkdir(parents=True, exist_ok=True)
    for name, d, tiles in (("tiles", a.pred, True), ("crops", a.crops_pred, False)):
        if not d and not a.baseline: continue
        errs, unk = [], []
        fn = None
        if a.baseline:
            fn = (lambda uid, cid, s: ocr_preds(cid, s["tile_box"] if s else None, not a.raw_dots))
        acc, missing = measure(d, a.split, a.thr, errs, unk, tiles, pdfs, fn)
        M = {"split": a.split, "thr": a.thr, "missing_pred": missing, "subgrupos": summarise(acc)}
        if not a.no_sweep and not a.baseline:
            sweep = []
            for t in THRS:
                acc2, _ = measure(d, a.split, t, [], [], tiles, pdfs, fn); s2 = summarise(acc2)
                sweep.append({"thr": t, "p_recall": s2["puntillos_all"]["recall"], "p_precision": s2["puntillos_all"]["precision"], "unit_acc": s2["units"]["all"]["acc"], "n_recall": s2["numeros"]["recall"], "n_precision": s2["numeros"]["precision"]})
            M["sweep"] = sweep
        sp_ = Path(__file__).with_name("truth-suspect.txt")
        suspect = {l.split("#")[0].strip() for l in open(sp_) if l.split("#")[0].strip()} if sp_.is_file() else set()
        if suspect and a.split == "val":   # the same measure without the crops whose truth looks wrong
            acc3, _ = measure(d, a.split, a.thr, [], [], tiles, pdfs, fn, None, suspect); M["without_suspect_truths"] = {"crops_skipped": sorted(suspect), "subgrupos": summarise(acc3)}
        M_all[name] = M
        with open(out / f"errors-{name}.jsonl", "w") as f_:
            for e in errs: f_.write(json.dumps(e) + "\n")
        with open(out / f"unknowns-{name}.jsonl", "w") as f_:
            for e in unk: f_.write(json.dumps(e) + "\n")
        if not a.quiet:
            show(name, M)
            if "without_suspect_truths" in M: show(name + " WITHOUT the " + str(len(suspect)) + " suspect truths", {**M, "subgrupos": M["without_suspect_truths"]["subgrupos"]})
            for s_ in M.get("sweep", []): print("   thr", s_["thr"], {k: (round(v, 3) if v is not None else None) for k, v in s_.items() if k != "thr"})
    json.dump(M_all, open(out / "metrics.json", "w"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
