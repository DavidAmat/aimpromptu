"""Pentagramas found / missed / extra per set against the truth counts, and the readings before / after on the crops of the changed líneas (3B.4.1).

    cd aitu-backend/ocr && PYTHONPATH=. OMP_NUM_THREADS=3 taskset -c 18-19 ../.venv/bin/python -m lab.granular.fix.pentagramas.measure --set gval|gtrain|pdev [--read]

Reads ``<OUT>/<set>/report.jsonl`` (``run.py``) and the base scenes; writes ``<OUT>/<set>/pentagramas.md`` and ``pentagramas.json``. The truth of a crop = the names of its ``ctx``
line (``dataset/samples/crops.jsonl``: ``U L X`` = 3 pentagramas; ``X=treble,small`` a small one). A staff counts for a crop when it overlaps the crop's box in x by more than 2 spaces.
A staff added as ``footnote`` is listed apart: the truth never writes a footnote, so it is neither found nor extra. ``--read`` reads the crops of the changed líneas again with the base scene
root and with the new one (``run.py --scene``) and scores both with ``full/measure.score_folder``.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from aitu_ocr.metrics import ACCURACY, INTRA, NOTAS

from ...full import sets
from ...full.measure import score_folder
from ...full.read import read_crop
from ...reader import perfect as P
from . import run as R

OVERLAP = 48.0


def truth_of(crop: str) -> dict:
    toks = [t for t in P._crops()[crop]["ctx"].split()[1:] if not t.startswith("key=")]
    return {"n": len(toks), "small": sum(1 for t in toks if ",small" in t), "names": [t.split("=")[0] for t in toks]}


def staffs_of(scene: dict, added: list[dict], box, extended: list[dict] | None = None) -> tuple[list, list]:
    """-> (before, after) lists of (x0, x1, small, kind) overlapping the crop's x range by more than OVERLAP px"""
    bx0, bx1 = box[0], box[2]

    def ov(x0, x1):
        return min(x1, bx1) - max(x0, bx0) > OVERLAP

    before = [(s["x0"], s["x1"], bool(s.get("small")), "given") for s in scene["staffs"] if ov(s["x0"], s["x1"])]
    new = [(a["x0"], a["x1"], bool(a["small"]), a["kind"]) for a in added if ov(a["x0"], a["x1"])]
    ex = {e["staff"]: e["new"] for e in extended or []}
    after = [(ex[i][0], ex[i][1], bool(s.get("small")), "given") if i in ex else (s["x0"], s["x1"], bool(s.get("small")), "given") for i, s in enumerate(scene["staffs"])]
    after = [t for t in after if ov(t[0], t[1])]
    return before, after + new


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", required=True, choices=list(R.SPLIT))
    ap.add_argument("--read", action="store_true")
    a = ap.parse_args()
    sp = R.SPLIT[a.set]
    root, note = R.scene_root(a.set)
    out = R.OUT / a.set
    rep = {json.loads(l)["linea"]: json.loads(l) for l in (out / "report.jsonl").read_text().splitlines()}
    ix = json.loads((root / f"index-{sp}.json").read_text())
    crops = [c for c in sets.crops_of(a.set) if c in ix["crops"] and ix["crops"][c]["linea"] in rep]
    rows, tot = [], {k: {"match": 0, "missed": 0, "extra": 0, "small_wrong": 0} for k in ("before", "after")}
    footnotes = []
    scenes: dict = {}
    for c in crops:
        e = ix["crops"][c]
        ln = e["linea"]
        if ln not in scenes:
            scenes[ln] = json.loads((root / f"lineas-{sp}" / f"{ln}.json").read_text())
        added = rep[ln]["added"]
        before, after = staffs_of(scenes[ln], added, e["box"], rep[ln].get("extended"))
        t = truth_of(c)
        row = {"crop": c, "linea": ln, "truth": t["n"], "truth_small": t["small"], "names": "".join(t["names"])}
        for tag, lst in (("before", before), ("after", after)):
            fn = [s for s in lst if s[3] == "footnote"]
            lst = [s for s in lst if s[3] != "footnote"]
            n, ns = len(lst), sum(1 for s in lst if s[2])
            row[tag] = n
            row[tag + "_small"] = ns
            tot[tag]["match"] += int(n == t["n"])
            tot[tag]["missed"] += max(0, t["n"] - n)
            tot[tag]["extra"] += max(0, n - t["n"])
            tot[tag]["small_wrong"] += int(ns != t["small"])
            if tag == "after" and fn:
                row["footnote"] = len(fn)
                footnotes.append(c)
        rows.append(row)
    bad = [r for r in rows if r["after"] != r["truth"] or r["after_small"] != r["truth_small"]]
    changed = sorted({r["linea"] for r in rows if r["after"] != r["before"] or r.get("footnote")} | {ln for ln, v in rep.items() if v["added"]})
    # the lineas with an added staff vs the crops that lie in them
    changed_lineas = {ln for ln, v in rep.items() if v["added"] or v.get("extended")}
    changed_crops = [c for c in crops if ix["crops"][c]["linea"] in changed_lineas]
    res = {"set": a.set, "scene_root": str(root), "note": note, "lineas": len(rep), "crops": len(crops), "totals": tot, "footnote_crops": footnotes, "changed_crops": changed_crops,
           "added": {k: sum(1 for v in rep.values() for x in v["added"] if x["kind"] == k) for k in ("ossia", "footnote", "third", "unknown")},
           "cut": sum(len(v["cut"]) for v in rep.values()), "extended": sum(len(v.get("extended", [])) for v in rep.values()), "unseen": sum(len(v["unseen"]) for v in rep.values()),
           "range": sum(len(v["range"]) for v in rep.values()), "conflict": sum(len(v["conflict"]) for v in rep.values()),
           "given": sum(v["given"] for v in rep.values()), "seconds_per_linea": round(sum(v["seconds"] for v in rep.values()) / max(1, len(rep)), 3),
           "wrong_after": bad, "reads": {}}
    if a.read and changed_crops:
        new_root = out / "scenes"
        for tag, r in (("base", root), ("new", new_root)):
            f = out / f"read-{tag}"
            for c in changed_crops:
                read_crop((c, sp, str(r), str(f)))
        per = {}
        for c in changed_crops:
            b = score_folder(out / "read-base", [c])
            n = score_folder(out / "read-new", [c])
            pick = lambda x: {"accuracy": x["global"][ACCURACY], "intra": x["global"][INTRA], "notas": x["global"][NOTAS], "critical": x["critical"]}  # noqa: E731
            per[c] = {"base": pick(b), "new": pick(n)}
        res["reads"] = {"per_crop": per, "base_all": {k: v for k, v in score_folder(out / "read-base", changed_crops)["global"].items() if isinstance(v, (int, float))}, "new_all": {k: v for k, v in score_folder(out / "read-new", changed_crops)["global"].items() if isinstance(v, (int, float))}}
    (out / "pentagramas.json").write_text(json.dumps(res, indent=1, default=str))
    L = [f"# Pentagramas, set {a.set} ({note})", "", f"{len(rep)} lineas, {len(crops)} crops with a truth. Finder {res['seconds_per_linea']} s a linea (1 CPU core group).", "",
         f"- given staffs {res['given']}; added {res['added']}; extended {res['extended']}; cut (never given to the scene) {res['cut']}; given staffs the finder did not see {res['unseen']}; given staffs whose x range differs by > 2 spaces {res['range']}; found staffs kept out as conflicts {res['conflict']}",
         f"- footnote staffs added (apart: the truth never writes them) in crops: {len(footnotes)}", "",
         "| | crops with the right count | staffs missed | staffs extra | crops with a wrong number of small ones |", "|---|---|---|---|---|"]
    for tag in ("before", "after"):
        v = tot[tag]
        L.append(f"| {tag} | {v['match']} / {len(crops)} | {v['missed']} | {v['extra']} | {v['small_wrong']} |")
    L += ["", "## Crops that do not match the truth after the step", ""]
    L += [f"- {r['crop']}: truth {r['names']} ({r['truth']}, small {r['truth_small']}); before {r['before']} (small {r['before_small']}), after {r['after']} (small {r['after_small']})" for r in bad] or ["(none)"]
    if res["reads"]:
        L += ["", "## Readings on the crops of the lineas with an added staff", "", "| crop | accuracy before | after | intra before | after | notas before | after | critical before | after |", "|---|---|---|---|---|---|---|---|---|"]
        for c, v in res["reads"]["per_crop"].items():
            b, n = v["base"], v["new"]
            L.append(f"| {c} | {b['accuracy']:.3f} | {n['accuracy']:.3f} | {b['intra']:.3f} | {n['intra']:.3f} | {b['notas']:.3f} | {n['notas']:.3f} | {b['critical']} | {n['critical']} |")
    (out / "pentagramas.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
