"""How far the drawing of a reading puts each note head from the original print (horizontal x only; 3B.4.6).

    cd aitu-backend && PYTHONPATH=ocr:src taskset -c 28-31 .venv/bin/python -m lab.granular.fix.spacing.measure \
        --readings DIR [--crops-from DIR] --out DIR --name NAME

For every crop of ``--readings`` (``<crop>.ann`` + ``<crop>.boxes.json``; the crops named by the ``.ann`` of ``--crops-from``
when given) the drawing is measured twice: ``today`` (the engine's own gaps: ``render(sheet, places=({}, {}, {}))``) and ``layout``
(the layout built from the boxes, ``fix/spacing/layout.py``, drawn at the original's relative x).
Per head: d = drawn x - original x (centre of its box / 24, in staff spaces); offset = median of d over the crop; error = |d - offset|.
Per crop: heads, mean, p90, max (all heads, the main heads and the notas de adorno apart), columns out of order (adjacent main
columns in drawn order whose original centre goes back by more than ``ORDER_TOL`` staff spaces), span ratio (drawn span of the heads
over the original's) and the seconds the drawing took. A crop whose drawing fails is counted, never a stop.

Per crop and mode also ``overlaps``: the ink overlaps of the drawing (``aitu_ocr.drawing.overlaps``).

Written to ``<out>/<name>/``: ``crops.jsonl`` (a row a crop, both modes), ``summary.md``, ``layouts/<crop>.layout.json``.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import numpy as np

from aitu_ocr import drawing as D
from aitu_ocr.annotation import parse
from aitu_ocr.second_pass import second_pass

from . import layout as LY

SPACE = LY.SPACE
#: A main column drawn after another whose original centre is this much (staff spaces) to its left is out of order.
ORDER_TOL = 0.25
MODES = ("today", "layout")


class DrawError(RuntimeError):
    """The drawing of a crop failed (the second pass, the layout or the engine)."""


def draw_heads(ann_text: str, layout: dict | None = None):
    """(drawing, note_of, parsed annotation): the drawing of one reading with its heads' drawn x; ``layout`` None = today's gaps."""
    anns = [ann_text] if layout is None or not D.CLEF_PLACE else D.clefs_placed([ann_text], layout)
    res = second_pass(anns)
    places = ({}, {}, {}) if layout is None else D.places_of(anns, res.note_of, res.sheet, layout)
    out = D.render(res.sheet, places=places)
    if out.error or out.heads is None:
        raise DrawError(out.error or "no heads")
    return out, res.note_of, parse(ann_text)


def positions(ann_text: str, boxes: dict, layout: dict | None = None) -> list[dict]:
    """One row a head (not ``est``, with a box) of the reading: {line, part, unit, head, name, col, grace, orig, drawn}, ``orig`` the
    centre of its box and ``drawn`` the drawn x of its centre, in staff spaces (``drawn`` None: no head of that note was drawn).
    ``layout`` None: the drawing of today; a layout dict: the drawing at the original's x. Raises ``DrawError`` when the drawing fails."""
    try:
        out, note_of, ann = draw_heads(ann_text, layout)
    except DrawError:
        raise
    except Exception as e:  # noqa: BLE001 - second pass / layout / engine: one error type for the callers
        raise DrawError(f"{type(e).__name__}: {e}") from e
    col_of = {(c.line or 0) - 1: ci for ci, c in enumerate(ann.columns)}
    rows = []
    for h in boxes.get("heads", []):
        if h.get("est") or not h.get("box"):
            continue
        ci = col_of.get(h["line"])
        n = note_of.get((0, ci, h["part"], h["unit"], h["head"])) if ci is not None else None
        if n is None or n.frame is None:
            continue
        x0, _, x1, _ = h["box"]
        cands = out.heads.get((n.frame, n.midi, n.staff)) or []
        rows.append(
            {"line": h["line"], "part": h["part"], "unit": h["unit"], "head": h["head"], "name": h.get("name"), "col": ci,
             "grace": bool(n.grace), "orig": (x0 + x1) / 2 / SPACE, "cands": cands, "drawn": None}
        )
    ds = [statistics.fmean(r["cands"]) - r["orig"] for r in rows if r["cands"]]
    off = statistics.median(ds) if ds else 0.0
    for r in rows:
        c = r.pop("cands")
        r["drawn"] = min(c, key=lambda v: abs(v - r["orig"] - off)) if c else None
    return rows


def _errs(rows: list[dict], off: float) -> list[float]:
    return [abs(r["drawn"] - r["orig"] - off) for r in rows]


def _agg(prefix: str, errs: list[float]) -> dict:
    if not errs:
        return {f"n_{prefix}": 0, f"mean_{prefix}": None, f"p90_{prefix}": None, f"max_{prefix}": None}
    a = np.asarray(errs)
    return {f"n_{prefix}": len(a), f"mean_{prefix}": round(float(a.mean()), 4), f"p90_{prefix}": round(float(np.percentile(a, 90)), 4), f"max_{prefix}": round(float(a.max()), 4)}


def column_order(rows: list[dict]) -> list[dict]:
    """The adjacent main columns in drawn order whose original centre goes back by more than ``ORDER_TOL``:
    [{"a": line, "b": line, "back": staff spaces}] (columns drawn at one x are not compared)."""
    cols: dict[int, dict] = {}
    for r in rows:
        if r["grace"] or r["drawn"] is None:
            continue
        c = cols.setdefault(r["col"], {"line": r["line"], "o": [], "d": []})
        c["o"].append(r["orig"])
        c["d"].append(r["drawn"])
    seq = sorted(({"line": c["line"], "o": statistics.median(c["o"]), "d": statistics.median(c["d"])} for c in cols.values()), key=lambda c: (c["d"], c["line"]))
    out = []
    for a, b in zip(seq, seq[1:]):
        if b["d"] - a["d"] > 1e-3 and a["o"] - b["o"] > ORDER_TOL:
            out.append({"a": a["line"], "b": b["line"], "back": round(a["o"] - b["o"], 3)})
    return out


def crop_stats(rows: list[dict]) -> dict:
    """The numbers of one crop's rows (``positions``): heads, missing (no head drawn), offset, mean / p90 / max of the error over all
    heads (``_main`` / ``_grace``: the main heads / the notas de adorno apart), ``order`` (columns out of order), ``span`` (drawn span /
    original span of the heads, None under 1 staff space), ``worst`` (the 3 heads of most error)."""
    ok = [r for r in rows if r["drawn"] is not None]
    st = {"heads": len(rows), "missing": len(rows) - len(ok)}
    if not ok:
        return {**st, "offset": None, **_agg("all", []), **_agg("main", []), **_agg("grace", []), "order": 0, "order_pairs": [], "span": None, "worst": []}
    off = statistics.median(r["drawn"] - r["orig"] for r in ok)
    errs = _errs(ok, off)
    main = [e for r, e in zip(ok, errs) if not r["grace"]]
    grace = [e for r, e in zip(ok, errs) if r["grace"]]
    pairs = column_order(ok)
    o_span = max(r["orig"] for r in ok) - min(r["orig"] for r in ok)
    d_span = max(r["drawn"] for r in ok) - min(r["drawn"] for r in ok)
    worst = sorted(zip(errs, range(len(ok))), reverse=True)[:3]
    return {
        **st, "offset": round(off, 4), **_agg("all", errs), **_agg("main", main), **_agg("grace", grace),
        "order": len(pairs), "order_pairs": pairs, "span": round(d_span / o_span, 4) if o_span >= 1.0 else None,
        "worst": [{"line": ok[i]["line"], "part": ok[i]["part"], "unit": ok[i]["unit"], "head": ok[i]["head"], "name": ok[i]["name"], "grace": ok[i]["grace"], "err": round(e, 3), "orig": round(ok[i]["orig"], 3), "drawn": round(ok[i]["drawn"], 3)} for e, i in worst],
    }


def overlap_count(ann_text: str, layout: dict | None = None, more: bool = False) -> int:
    """The ink overlaps (``aitu_ocr.drawing.overlaps``) of the engraving drawn with the same places and width as ``positions`` measures
    (``layout`` None: today's gaps, places ({}, {}, {})). ``more``: also puntillos and flags (``overlaps(eng, more=True)``)."""
    from aitu_backend.sheet.engrave import frames as E

    try:
        out, _, _ = draw_heads(ann_text, layout)
        eng = E.draw(E.plan(out.sheet, D._options(out.width, out.places)))
        return len(D.overlaps(eng, more=more))
    except Exception as e:  # noqa: BLE001
        raise DrawError(f"{type(e).__name__}: {e}") from e


def measure_crop(ann_text: str, boxes: dict, layout: dict) -> dict:
    """{mode: {"stats": ..., "seconds": ..., "overlaps": n} | {"error": ...}} for ``today`` and ``layout``."""
    out = {}
    for mode in MODES:
        t0 = time.time()
        try:
            lay = None if mode == "today" else layout
            rows = positions(ann_text, boxes, lay)
            t1 = time.time()
            out[mode] = {"stats": crop_stats(rows), "seconds": round(t1 - t0, 3), "overlaps": overlap_count(ann_text, lay), "overlaps_more": overlap_count(ann_text, lay, True)}
        except Exception as e:  # noqa: BLE001 - a crop whose drawing fails is counted
            out[mode] = {"error": f"{type(e).__name__}: {str(e)[:200]}", "seconds": round(time.time() - t0, 3)}
    return out


# ------------------------------------------------------------------ the summary

def _mode_summary(rows: list[dict], mode: str) -> dict:
    ok = [r for r in rows if "stats" in r[mode] and r[mode]["stats"]["mean_all"] is not None]
    st = [r[mode]["stats"] for r in ok]
    means = [s["mean_all"] for s in st]
    f = lambda key: [s[key] for s in st if s[key] is not None]
    spans = f("span")
    return {
        "crops": len(rows), "measured": len(ok), "errors": sum("error" in r[mode] for r in rows), "heads": sum(s["heads"] for s in st), "missing": sum(s["missing"] for s in st),
        "mean_of_means": statistics.fmean(means) if means else None, "median_mean": statistics.median(means) if means else None,
        "share_mean": sum(m <= 0.5 for m in means) / len(means) if means else None,
        "share_max": sum(s["max_all"] <= 1.0 for s in st) / len(st) if st else None,
        "mean_p90": statistics.fmean(f("p90_all")) if st else None, "mean_max": statistics.fmean(f("max_all")) if st else None, "median_max": statistics.median(f("max_all")) if st else None,
        "mean_main": statistics.fmean(f("mean_main")) if f("mean_main") else None, "mean_grace": statistics.fmean(f("mean_grace")) if f("mean_grace") else None,
        "grace_crops": len(f("mean_grace")),
        "order": sum(s["order"] for s in st), "order_crops": sum(s["order"] > 0 for s in st),
        "span_mean": statistics.fmean(spans) if spans else None, "span_median": statistics.median(spans) if spans else None,
        "seconds": statistics.fmean(r[mode]["seconds"] for r in rows) if rows else None,
        "overlaps": sum(r[mode].get("overlaps", 0) for r in ok), "overlap_crops": sum(r[mode].get("overlaps", 0) > 0 for r in ok),
        "overlaps_more": sum(r[mode].get("overlaps_more", 0) for r in ok), "overlap_more_crops": sum(r[mode].get("overlaps_more", 0) > 0 for r in ok),
    }


def summarize(rows: list[dict], name: str, subsets: dict[str, str] | None = None) -> str:
    S = {m: _mode_summary(rows, m) for m in MODES}
    fmt = lambda v, p=3: "-" if v is None else (f"{v:.{p}f}" if isinstance(v, float) else str(v))
    pct = lambda v: "-" if v is None else f"{100 * v:.1f}%"
    L = [f"# spacing measure: {name}", "", f"{len(rows)} crops. Error = |drawn x - original x - crop offset| of each head, in staff spaces (24 px).", "",
         "| | today | layout |", "|---|---|---|"]
    lines = [
        ("crops measured", "measured", str), ("crops with a drawing error", "errors", str), ("heads", "heads", str), ("heads not drawn", "missing", str),
        ("mean of the crop means", "mean_of_means", fmt), ("median crop mean", "median_mean", fmt), ("crops with mean <= 0.5", "share_mean", pct), ("crops with max <= 1.0", "share_max", pct),
        ("mean of the crop p90", "mean_p90", fmt), ("mean of the crop max", "mean_max", fmt), ("median crop max", "median_max", fmt),
        ("mean of the crop means, main heads", "mean_main", fmt), ("mean of the crop means, notas de adorno", "mean_grace", fmt), ("crops with notas de adorno", "grace_crops", str),
        ("columns out of order (total)", "order", str), ("crops with one", "order_crops", str),
        ("span ratio, mean", "span_mean", fmt), ("span ratio, median", "span_median", fmt), ("drawing seconds a crop", "seconds", fmt),
        ("ink overlaps (total)", "overlaps", str), ("crops with one", "overlap_crops", str),
        ("ink overlaps with puntillos and flags (total)", "overlaps_more", str), ("crops with one", "overlap_more_crops", str),
    ]
    for label, key, fn in lines:
        L.append(f"| {label} | {fn(S['today'][key])} | {fn(S['layout'][key])} |")
    if subsets:
        L += ["", "## by subset", "", "| subset | crops | mean of means today | mean of means layout | median today | median layout | mean <= 0.5 today | mean <= 0.5 layout | max <= 1.0 today | max <= 1.0 layout | overlaps today | overlaps layout | with puntillos today | with puntillos layout |", "|" + "---|" * 14]
        for sub in sorted(set(subsets.values())):
            part = [r for r in rows if subsets.get(r["crop"]) == sub]
            if not part:
                continue
            T, Lo = _mode_summary(part, "today"), _mode_summary(part, "layout")
            L.append(f"| {sub} | {len(part)} | {fmt(T['mean_of_means'])} | {fmt(Lo['mean_of_means'])} | {fmt(T['median_mean'])} | {fmt(Lo['median_mean'])} | {pct(T['share_mean'])} | {pct(Lo['share_mean'])} | {pct(T['share_max'])} | {pct(Lo['share_max'])} | {T['overlaps']} | {Lo['overlaps']} | {T['overlaps_more']} | {Lo['overlaps_more']} |")
    both = [r for r in rows if all("stats" in r[m] and r[m]["stats"]["mean_all"] is not None for m in MODES)]
    delta = [r["layout"]["stats"]["mean_all"] - r["today"]["stats"]["mean_all"] for r in both]
    L += ["", f"Of {len(both)} crops measured in both modes: layout better by more than 0.05 of mean in {sum(d < -0.05 for d in delta)}, worse by more than 0.05 in {sum(d > 0.05 for d in delta)}, within 0.05 in {sum(abs(d) <= 0.05 for d in delta)}."]
    for m in MODES:
        ok = sorted((r for r in rows if "stats" in r[m] and r[m]["stats"]["mean_all"] is not None), key=lambda r: -r[m]["stats"]["mean_all"])[:10]
        L += ["", f"## 10 worst crops, {m}", "", "| crop | heads | mean | p90 | max | out of order | span |", "|---|---|---|---|---|---|---|"]
        for r in ok:
            s = r[m]["stats"]
            L.append(f"| {r['crop']} | {s['heads']} | {s['mean_all']:.3f} | {s['p90_all']:.3f} | {s['max_all']:.3f} | {s['order']} | {fmt(s['span'])} |")
    errs = [(r["crop"], m, r[m]["error"]) for r in rows for m in MODES if "error" in r[m]]
    if errs:
        L += ["", "## drawing errors", ""] + [f"- {c} ({m}): {e}" for c, m, e in errs[:30]]
    return "\n".join(L) + "\n"


def load_subsets(csv_path: Path, column: str = "seen") -> dict[str, str]:
    """{crop: its value in ``column``} of a csv with a ``crop`` column (``seen-pages.csv``: seen yes / no -> "seen" / "unseen")."""
    import csv

    with open(csv_path, newline="") as f:
        rows = list(csv.DictReader(f))
    rename = {"yes": "seen", "no": "unseen"} if column == "seen" else {}
    return {r["crop"]: rename.get(r[column], r[column]) for r in rows}


def run(readings: Path, out: Path, name: str, crops_from: Path | None = None, subsets: dict[str, str] | None = None) -> list[dict]:
    names = sorted(p.name[: -len(".ann")] for p in (crops_from or readings).glob("*.ann"))
    dest = out / name
    (dest / "layouts").mkdir(parents=True, exist_ok=True)
    rows, absent = [], []
    with open(dest / "crops.jsonl", "w") as f:
        for i, crop in enumerate(names):
            ap, bp = readings / f"{crop}.ann", readings / f"{crop}.boxes.json"
            if not ap.is_file() or not bp.is_file():
                absent.append(crop)
                continue
            text, boxes = ap.read_text(encoding="utf-8"), json.loads(bp.read_text())
            try:
                lay = LY.build(text, boxes, None, crop)
            except Exception as e:  # noqa: BLE001
                row = {"crop": crop, **{m: {"error": f"layout: {type(e).__name__}: {str(e)[:150]}", "seconds": 0.0} for m in MODES}}
            else:
                (dest / "layouts" / f"{crop}.layout.json").write_text(json.dumps(lay, indent=0), encoding="utf-8")
                row = {"crop": crop, **measure_crop(text, boxes, lay)}
            rows.append(row)
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            if (i + 1) % 50 == 0:
                print(f"{i + 1}/{len(names)}", file=sys.stderr, flush=True)
    summary = summarize(rows, name, subsets)
    if absent:
        summary += f"\n{len(absent)} crops without a reading or boxes in {readings}: " + ", ".join(absent[:8]) + "\n"
    (dest / "summary.md").write_text(summary, encoding="utf-8")
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--readings", type=Path, required=True)
    ap.add_argument("--crops-from", type=Path, default=None, help="take the crop names from the .ann of this folder")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--subsets", type=Path, default=None, help="a csv with a crop column and a seen column (yes/no): a table per subset")
    ap.add_argument("--clef-place", action="store_true", help="draw the clef changes at their printed place (drawing.CLEF_PLACE, 3B.4.10)")
    ap.add_argument("--clef-share", type=float, default=None, help="drawing.CLEF_SHARE")
    a = ap.parse_args(argv)
    D.CLEF_PLACE = a.clef_place
    if a.clef_share is not None:
        D.CLEF_SHARE = a.clef_share
    run(a.readings, a.out, a.name, a.crops_from, load_subsets(a.subsets) if a.subsets else None)
    print((a.out / a.name / "summary.md").read_text())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
