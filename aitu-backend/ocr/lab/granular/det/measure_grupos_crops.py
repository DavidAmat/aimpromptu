"""The measure of the Grupos detector on whole pasajes crops, against the ``.ann`` truth (no boxes: only which notes form a grupo).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.measure_grupos_crops --pred DIR --crops FILE [--out DIR]

``--pred DIR`` holds ``<crop>.json`` (the prediction of ``lab/granular/det/README.md`` section 2, crop pixels). ``--crops FILE``: one crop id per
line. Only pasajes crops of ``train`` and ``dev`` in ``dataset/samples/splits-3.1.csv`` are allowed: a ``val`` or ``test`` crop (or one that is
not in the file) refuses the whole run.

How a predicted grupo is read: each member's heads get a pentagrama and a place. A head within 0.25 staff space of a head of the OCR JSON
(``granular/ocr/<crop>.json``) takes that head's pentagrama and place (the place of the OCR was counted on the ledger lines of the ink with
``lab/ocrs/layer1_staff.py``); any other head gets them from the staff lines of the crop (saved in the same JSON: the lines are interpolated at the
head's x; the pentagrama is the nearest one; place 0 is the bottom line, one step per half space; heads far on ledger lines are 1.5 % off by one place). A member = (its set of (pentagrama, place), its x = the mean x of its heads).

The truth grupos are the units of one ``b<id>`` of the ``.ann`` (notas de adorno excluded; a grupo that leaves the crop is not counted: the first
unit has a left count above 0 or the last a right count above 0). A truth member = one stem position: its heads (pentagrama, place), its figure,
its x (the x of the OCR head the matcher paired with it, else the estimate of its column: ``match.align_heads``). A predicted member is a truth
member when the (pentagrama, place) sets are equal and the x differ by 2 staff spaces or less (one to one, cheapest total |dx|).

For each truth grupo, the best predicted grupo (the one with all the members right and the figures right, else all members right, else the most
members shared) tells the outcome:

- ``exact``: the same members and the same figures;
- ``wrong-figure``: the same members, a figure wrong (member, expected, got);
- ``missing-members``: the predicted grupo lacks some members (and has no extra); ``extra-members``: all members and more (extra members that are
  another truth grupo's or a figura's: ``joined``); ``wrong-members``: missing and extra; ``split``: its members are in two or more predicted
  grupos, none with all;
- ``not-found``: no predicted grupo shares a member with it.

**Cause.** A failure is *head-caused* when a head of the truth grupo is not among the predicted heads (``cabezas`` and the heads of the members:
same pentagrama and place, x within 2 staff spaces of the truth head), or when a member of the best predicted grupo holds a head that matches no
truth head of the crop (a wrong or extra head). Else it is *grupo-caused*. (The x of a truth head comes from the OCR of today: an approximation.)

Predicted grupos: ``exact`` for some truth grupo; ``duplicate`` (also exact for a truth grupo another predicted grupo already has right);
``related`` (shares a member with a truth grupo but is not right: told by the truth grupo's error); ``ignored`` (its members are a nota de adorno's or
belong to a truth grupo that leaves the crop); ``nothing`` (matches nothing: also split in ``on-figura`` when it holds a figura suelta's note).
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from lab.granular import match as M
from lab.granular.det.measure_grupos import assign, cx, cy, member_figure, rate

OCR = Path(__file__).resolve().parents[3]
SAMPLES = OCR / "dataset" / "samples"
SP = 24.0
GATE = 2.0 * SP
ALLOWED = ("train", "dev")


# ------------------------------------------------------------------------------------------------ which crops


def split_of_crops() -> dict[str, str]:
    return {r["crop"]: r["split"] for r in csv.DictReader(open(SAMPLES / "splits-3.1.csv"))}


def read_crops(path: Path) -> list[str]:
    return [x.strip() for x in Path(path).read_text().splitlines() if x.strip() and not x.startswith("#")]


def check_crops(crops: list[str], split_map: dict[str, str] | None = None) -> None:
    """Refuse every crop that is not a pasajes train or dev one. Raises PermissionError naming them."""
    sm = split_map if split_map is not None else split_of_crops()
    bad = [c for c in crops if sm.get(c) not in ALLOWED]
    if bad:
        raise PermissionError(f"{len(bad)} crops are not pasajes train or dev (val and test are never opened): " + ", ".join(f"{c} ({sm.get(c, 'not in splits-3.1.csv')})" for c in bad[:8]))


# ------------------------------------------------------------------------------------------------ geometry of a crop


def staff_geometry(ocr: dict) -> list[dict]:
    """[{"name", "lines": [(x0, y0, x1, y1)] * 5}] of the crop (the pentagramas of the OCR JSON, in the order of the ctx)."""
    return [{"name": s["name"], "lines": [tuple(ln) for ln in s["lines"]]} for s in ocr["staffs"]]


def _y_at(line, x):
    x0, y0, x1, y1 = line
    return y0 if x1 == x0 else y0 + (y1 - y0) * (min(max(x, x0), x1) - x0) / (x1 - x0)


def head_refs(ocr: dict) -> list[tuple]:
    """(x, y, pentagrama, place) of the heads of the OCR JSON: their place was counted on the ledger lines of the ink (``layer1_staff``)."""
    return [(h["x"], h["y"], h["staff"], h["place"]) for h in ocr.get("heads", [])]


REF_DIST = 0.25 * SP


def head_place(box, staffs: list[dict], refs: list[tuple] | None = None) -> tuple[str, int] | None:
    """(pentagrama, place) of a head box. With ``refs`` (the heads of the OCR JSON): the place of the one within 0.25 space of the centre of the box (it was counted on the
    ledger lines, which the lines of the staffs cannot tell); else the nearest pentagrama (distance to its middle line), place 0 = the bottom line, one step per half space."""
    x, y = cx(box), cy(box)
    if refs:
        best = min(refs, key=lambda r: (r[0] - x) ** 2 + (r[1] - y) ** 2)
        if (best[0] - x) ** 2 + (best[1] - y) ** 2 <= REF_DIST ** 2:
            return best[2], best[3]
    best = None
    for s in staffs:
        ys = [_y_at(ln, x) for ln in s["lines"]]
        d = abs(y - ys[2])
        if best is None or d < best[0]:
            best = (d, s["name"], ys)
    if best is None:
        return None
    _, name, ys = best
    sp = (ys[4] - ys[0]) / 4.0
    if sp <= 0:
        return None
    return name, int(round((ys[4] - y) / (sp / 2.0)))


# ------------------------------------------------------------------------------------------------ the truth


def truth_of(cid: str) -> dict | None:
    """{"grupos": [{gid, subgrupo, members: [{key, x, figure, ths}]}], "figuras": [member], "adornos": [member], "heads": [(staff, place, x)], "skipped": n} or None."""
    t = M.load_truth(cid)
    ocr = M.load_ocr(cid)
    if t is None or ocr is None or "heads" not in ocr or "staffs" not in ocr:
        return None
    M.align_heads(t, ocr)
    oh = ocr["heads"]

    def hx(th):
        if th.ocr is not None:
            return oh[th.ocr]["x"]
        return t.est_col.get(th.ci)

    def member(tus, figure):
        ths = [th for tu in tus for th in tu.heads if th.place != 999]
        xs = [x for x in (hx(th) for th in ths) if x is not None]
        return {"key": frozenset((th.staff, th.place) for th in ths), "x": float(np.mean(xs)) if xs else None, "figure": figure,
                "heads": [(th.staff, th.place, hx(th)) for th in ths], "ths": ths}

    out = {"grupos": [], "figuras": [], "adornos": [], "out_of_crop": [], "heads": [], "skipped": 0, "ocr": ocr}
    for th in t.heads:
        if th.place != 999:
            out["heads"].append((th.staff, th.place, hx(th)))
    by_gid = defaultdict(list)
    for tu in t.units:
        if tu.unit.grupo is not None:
            by_gid[tu.unit.grupo].append(tu)
        else:
            m = member([tu], tu.unit.figure)
            (out["adornos"] if M._is_gr(tu.unit) else out["figuras"]).append(m)
    for gid, tus in sorted(by_gid.items()):
        grace = [tu for tu in tus if M._is_gr(tu.unit)]
        normal = [tu for tu in tus if not M._is_gr(tu.unit)]
        out["adornos"] += [member([tu], None) for tu in grace]
        if not normal or gid not in t.positions:
            continue
        pos = t.positions[gid]
        members = []
        for p in pos:
            us = [tu for tu in normal if tu.ci == p.column and any(tu.unit is u for _, u in p.units)]
            if us:
                members.append(member(us, p.units[0][1].figure))
        first, last = pos[0].units, pos[-1].units
        if any(u.counts and u.counts[0] > 0 for _, u in first) or any(u.counts and u.counts[1] > 0 for _, u in last):
            out["skipped"] += 1
            out["out_of_crop"] += members
            continue
        if len(members) < 2 or any(not m["key"] for m in members):
            out["skipped"] += 1
            continue
        out["grupos"].append({"gid": gid, "subgrupo": M.grupo_subgrupo([tu.unit for tu in M.members_by_position(normal, pos)]), "members": members})
    return out


# ------------------------------------------------------------------------------------------------ the prediction


def pred_members(pred: dict, staffs: list[dict], refs: list[tuple] | None = None) -> list[dict]:
    """The predicted grupos of a crop as lists of members (key = set of (pentagrama, place), x = mean x of the heads)."""
    out = []
    for gi, g in enumerate(pred.get("grupos", [])):
        ms = []
        for m in sorted(g.get("members", []), key=lambda m: cx(m["palo"])):
            hs = [h for h in (head_place(b, staffs, refs) for b in m.get("heads", [])) if h]
            xs = [cx(b) for b in m.get("heads", [])]
            ms.append({"key": frozenset(hs), "x": float(np.mean(xs)) if xs else cx(m["palo"]), "figure": member_figure(m), "n_heads": len(m.get("heads", [])),
                       "heads": [(h[0], h[1], cx(b)) for h, b in ((head_place(b, staffs, refs), b) for b in m.get("heads", [])) if h]})
        if len(ms) >= 2:
            out.append({"gi": gi, "score": float(g.get("score", 1.0)), "members": ms})
    return out


def member_ok(p, t) -> bool:
    if not p["key"] or p["key"] != t["key"]:
        return False
    return p["x"] is None or t["x"] is None or abs(p["x"] - t["x"]) <= GATE


def match_members(pm: list[dict], tm: list[dict]) -> list[tuple[int, int]]:
    return assign(pm, tm, member_ok, lambda p, t: abs((p["x"] or 0) - (t["x"] or 0)))


def head_found(h, pred_heads) -> bool:
    return any(h[0] == q[0] and h[1] == q[1] and (h[2] is None or abs(h[2] - q[2]) <= GATE) for q in pred_heads)


# ------------------------------------------------------------------------------------------------ one crop


def evaluate_crop(cid: str, truth: dict, pred: dict | None) -> dict:
    staffs = staff_geometry(truth["ocr"])
    pred = pred or {}
    refs = head_refs(truth["ocr"])
    pgs = pred_members(pred, staffs, refs)
    pred_heads = [(h[0], h[1], cx(b["box"])) for b in pred.get("cabezas", []) if (h := head_place(b["box"], staffs, refs))]
    pred_heads += [h for g in pgs for m in g["members"] for h in m["heads"]]
    rows, tgs = [], truth["grupos"]
    best_of = {}
    pair_of = {}
    shares = {}
    for ti, G in enumerate(tgs):
        for g in pgs:
            pairs = match_members(g["members"], G["members"])
            if pairs:
                shares[(ti, g["gi"])] = pairs
    right_for = {}
    for ti, G in enumerate(tgs):
        nG = len(G["members"])
        cands = []
        for g in pgs:
            pairs = shares.get((ti, g["gi"]))
            if not pairs:
                continue
            full = len(pairs) == nG and len(g["members"]) == nG
            figs_ok = full and all(g["members"][i]["figure"] == G["members"][j]["figure"] for i, j in pairs)
            cands.append((figs_ok, full, len(pairs), g["score"], g["gi"]))
        cands.sort(reverse=True)
        best_of[ti] = cands[0] if cands else None
        if cands and cands[0][0]:
            right_for[ti] = cands[0][4]
    exact_gis = set(right_for.values())
    other_truth = [(ti2, G2) for ti2, G2 in enumerate(tgs)]
    for ti, G in enumerate(tgs):
        nG = len(G["members"])
        b = best_of[ti]
        missing_heads = [h for m in G["members"] for h in m["heads"] if not head_found(h, pred_heads)]
        if b is None:
            kind, detail, gi = "not-found", {"members": nG}, None
        elif b[0]:
            kind, detail, gi = "exact", {}, b[4]
        else:
            gi = b[4]
            g = next(x for x in pgs if x["gi"] == gi)
            pairs = shares[(ti, gi)]
            sharing = [x["gi"] for x in pgs if shares.get((ti, x["gi"]))]
            if b[1]:
                wrong = [{"member": j + 1, "expected": G["members"][j]["figure"], "got": g["members"][i]["figure"]} for i, j in pairs if g["members"][i]["figure"] != G["members"][j]["figure"]]
                kind, detail = "wrong-figure", {"figures": sorted(wrong, key=lambda d: d["member"])}
            elif len(pairs) == nG:
                used = {i for i, _ in pairs}
                extras = [g["members"][i] for i in range(len(g["members"])) if i not in used]
                joined = [(tj, G2) for tj, G2 in other_truth if tj != ti and any(match_members([e], G2["members"]) for e in extras)]
                kind = "extra-members"
                detail = {"extra": len(extras), "joined_with": [G2["gid"] for _, G2 in joined]}
            elif len(sharing) >= 2:
                kind, detail = "split", {"pieces": len(sharing)}
            elif len(g["members"]) == len(pairs):
                kind, detail = "missing-members", {"missing": nG - len(pairs), "found": len(pairs)}
            else:
                kind, detail = "wrong-members", {"missing": nG - len(pairs), "extra": len(g["members"]) - len(pairs)}
        wrong_heads = []
        if gi is not None and kind != "exact":
            g = next(x for x in pgs if x["gi"] == gi)
            truth_heads = truth["heads"]
            for m in g["members"]:
                for h in m["heads"]:
                    if not any(h[0] == q[0] and h[1] == q[1] and (q[2] is None or abs(h[2] - q[2]) <= GATE) for q in truth_heads):
                        wrong_heads.append(h[:2])
        cause = None
        if kind != "exact":
            cause = "head" if (missing_heads or wrong_heads) else "grupo"
        rows.append({"crop": cid, "gid": G["gid"], "subgrupo": G["subgrupo"], "kind": kind, "cause": cause, "detail": detail, "n_members": nG,
                     "figures": [m["figure"] for m in G["members"]], "heads_missing": len(missing_heads), "heads_wrong": len(wrong_heads), "predicted_grupo": gi})
    # predicted grupos that are no truth grupo's right answer
    pred_rows = []
    for g in pgs:
        shared = [ti for ti in range(len(tgs)) if shares.get((ti, g["gi"]))]
        if g["gi"] in exact_gis:
            continue
        if shared:
            def is_exact(ti):
                G = tgs[ti]
                pairs = shares[(ti, g["gi"])]
                return len(pairs) == len(G["members"]) == len(g["members"]) and all(g["members"][i]["figure"] == G["members"][j]["figure"] for i, j in pairs)

            cls = "duplicate" if any(is_exact(ti) for ti in shared) else "related"
        else:
            ms = g["members"]
            if any(any(member_ok(m, t) for t in truth["adornos"] + truth["out_of_crop"]) for m in ms):
                cls = "ignored"
            elif any(any(member_ok(m, t) for t in truth["figuras"]) for m in ms):
                cls = "nothing-on-figura"
            else:
                cls = "nothing"
        wh = []
        if cls in ("nothing", "nothing-on-figura"):
            for m in g["members"]:
                for h in m["heads"]:
                    if not any(h[0] == q[0] and h[1] == q[1] and (q[2] is None or abs(h[2] - q[2]) <= GATE) for q in truth["heads"]):
                        wh.append(h[:2])
        pred_rows.append({"crop": cid, "predicted_grupo": g["gi"], "class": cls, "score": g["score"], "members": len(g["members"]), "cause": ("head" if wh else "grupo") if cls.startswith("nothing") else None,
                          "heads_wrong": len(wh)})
    n_exact = len(exact_gis)
    return {"crop": cid, "truth": rows, "pred": pred_rows, "n_pred": len(pgs), "n_exact_pred": n_exact, "skipped": truth["skipped"]}


# ------------------------------------------------------------------------------------------------ all crops


def summarise(results: list[dict]) -> dict:
    rows = [r for res in results for r in res["truth"]]
    prs = [r for res in results for r in res["pred"]]

    def block(rs):
        n = len(rs)
        kinds = Counter(r["kind"] for r in rs)
        fail = [r for r in rs if r["kind"] != "exact"]
        heads_ok = [r for r in rs if r["heads_missing"] == 0]
        d = {"truth_grupos": n, "exact": kinds["exact"], "exact_rate": rate(kinds["exact"], n), "wrong_figure": kinds["wrong-figure"],
             "wrong_members": sum(kinds[k] for k in ("missing-members", "extra-members", "wrong-members", "split")), "not_found": kinds["not-found"],
             "by_kind": dict(kinds), "failures_head_caused": sum(r["cause"] == "head" for r in fail), "failures_grupo_caused": sum(r["cause"] == "grupo" for r in fail),
             "by_kind_cause": {f"{k}/{c}": v for (k, c), v in sorted(Counter((r["kind"], r["cause"]) for r in fail).items())},
             "truth_grupos_with_all_heads_found": len(heads_ok), "exact_among_those": sum(r["kind"] == "exact" for r in heads_ok),
             "exact_rate_when_heads_found": rate(sum(r["kind"] == "exact" for r in heads_ok), len(heads_ok))}
        return d

    by = defaultdict(list)
    for r in rows:
        by[r["subgrupo"]].append(r)
    cls = Counter(r["class"] for r in prs)
    n_pred = sum(res["n_pred"] for res in results)
    n_exact = sum(res["n_exact_pred"] for res in results)
    return {"crops": len(results), "all": block(rows), "by_subgrupo": {s: block(v) for s, v in sorted(by.items())},
            "predicted": {"total": n_pred, "exact": n_exact, "precision": rate(n_exact, n_pred - cls["ignored"]), "duplicate": cls["duplicate"], "related_wrong": cls["related"],
                          "ignored": cls["ignored"], "match_nothing": cls["nothing"] + cls["nothing-on-figura"], "nothing": cls["nothing"], "nothing_on_figura": cls["nothing-on-figura"],
                          "match_nothing_head_caused": sum(1 for r in prs if r["class"].startswith("nothing") and r["cause"] == "head"),
                          "match_nothing_grupo_caused": sum(1 for r in prs if r["class"].startswith("nothing") and r["cause"] == "grupo")}}


def print_summary(s: dict, out=print) -> None:
    a = s["all"]
    out(f"{s['crops']} crops, {a['truth_grupos']} truth grupos (those that leave the crop and the notas de adorno are not counted)")
    out(f"  found exactly (members + figures): {a['exact']} ({100 * (a['exact_rate'] or 0):.1f} %)")
    out(f"  found with a wrong figure: {a['wrong_figure']}; with wrong members: {a['wrong_members']}; not found: {a['not_found']}")
    out(f"  failures caused by a head (missing or wrong head): {a['failures_head_caused']}; by the grupo itself: {a['failures_grupo_caused']}")
    out(f"  by kind and cause: {a['by_kind_cause']}")
    out(f"  grupos whose heads were all found: {a['truth_grupos_with_all_heads_found']}, exact among them {a['exact_among_those']} ({100 * (a['exact_rate_when_heads_found'] or 0):.1f} %)")
    p = s["predicted"]
    out(f"  predicted grupos: {p['total']}; exact {p['exact']} (precision {100 * (p['precision'] or 0):.1f} % without the ignored); duplicates {p['duplicate']}; wrong but related to a truth grupo {p['related_wrong']}; "
        f"ignored (adorno / leaves the crop) {p['ignored']}; matching nothing {p['match_nothing']} (on a figura suelta {p['nothing_on_figura']}; head-caused {p['match_nothing_head_caused']}, grupo-caused {p['match_nothing_grupo_caused']})")
    out(f"  {'subgrupo':26s} {'n':>5s} {'exact':>6s} {'fig':>4s} {'memb':>5s} {'none':>5s} {'head':>5s} {'grupo':>5s}")
    for sub, b in s["by_subgrupo"].items():
        out(f"  {sub:26s} {b['truth_grupos']:5d} {b['exact']:6d} {b['wrong_figure']:4d} {b['wrong_members']:5d} {b['not_found']:5d} {b['failures_head_caused']:5d} {b['failures_grupo_caused']:5d}")


def run(pred_dir: Path, crops: list[str], out_dir: Path | None = None, quiet: bool = False, split_map: dict | None = None) -> dict:
    check_crops(crops, split_map)
    pred_dir = Path(pred_dir)
    results, no_truth, missing = [], [], 0
    for cid in crops:
        truth = truth_of(cid)
        if truth is None:
            no_truth.append(cid)
            continue
        p = pred_dir / f"{cid}.json"
        pred = json.loads(p.read_text()) if p.is_file() else None
        missing += pred is None
        results.append(evaluate_crop(cid, truth, pred))
    s = summarise(results)
    s.update({"pred": str(pred_dir), "no_truth_or_ocr": no_truth, "missing_pred": missing})
    out_dir = Path(out_dir) if out_dir else pred_dir.parent / "measure-crops"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "metrics.json").write_text(json.dumps(s, indent=1))
    with open(out_dir / "errors.jsonl", "w") as f:
        for res in results:
            for r in res["truth"]:
                if r["kind"] != "exact":
                    f.write(json.dumps({"what": "truth-grupo", **r}, ensure_ascii=False) + "\n")
            for r in res["pred"]:
                if r["class"] in ("nothing", "nothing-on-figura", "duplicate"):
                    f.write(json.dumps({"what": "predicted-grupo", **r}, ensure_ascii=False) + "\n")
    if not quiet:
        print(f"{len(results)} crops measured; {len(no_truth)} without truth or OCR; {missing} without prediction (counted as empty)")
        print_summary(s)
        print(f"wrote {out_dir}/metrics.json and errors.jsonl")
    return s


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="The measure of the Grupos detector on whole pasajes crops")
    ap.add_argument("--pred", required=True, type=Path)
    ap.add_argument("--crops", required=True, type=Path, help="a file with one crop id per line (pasajes train or dev only)")
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args(argv)
    try:
        run(a.pred, read_crops(a.crops), a.out)
    except PermissionError as e:
        print("refused:", e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
