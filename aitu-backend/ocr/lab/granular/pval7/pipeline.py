"""pval, the rest of the chain: reader -> choose -> (the checker: ``checker.py``) -> final stages -> measure (once) -> rules.

    cd aitu-backend && PYTHONPATH=ocr:src OMP_NUM_THREADS=4 taskset -c 18-21 .venv/bin/python -m lab.granular.pval7.pipeline read|choose|final|measure|rules

``read``     claims ``pval read`` (REASON) and reads the scene-7 scenes -> ``reader/`` (the truth is never opened).
``choose``   rule checks on the readings (no truth), ``final5.choose`` with ``--n 50 --max-calls 50`` -> ``choose/choose-50.{json,md}``; the calls it will make are written to ``choose/calls-planned.json``.
``final``    every stage of final5 for pval: reader, nochecker, checker (kinds but ``sign``, the place guard), checker+subgrupos, final-off, final-on, final -> ``final/<stage>/`` + ``final/stages.json`` (no truth).
             A crop with no stored answer (not chosen) goes reader -> same-head.
``measure``  claims ``pval measure`` (REASON) and measures once: the stages, 3B.3.5's reader / checker / final, with the bad crops left out; the bench; the corrections' effects.
``rules``    ``lab.granular.rules.run`` on the reader and the final readings (no truth).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from ..final5 import choose as CH
from ..final5.stages import _write, crop_texts
from ..final4.stages import SceneCache
from ..fix.crops.filter import bad_crops
from ..full import once, sets
from ..full import read as full_read
from ..checker import boxmap as BX
from ..checker.sets import ROOT as CK
from ..rules import run as R
from . import INPUTS_NAME, REASON, ROOT, RUN, SET, SPLIT, reader, scene7

OCR_DIR = Path("/mnt/ssd2/aimpromptu/ocr/granular/ocr")
FULL_PVAL = Path("/mnt/ssd2/aimpromptu/ocr/granular/full/pval")
STAGES = ("reader", "nochecker", "checker", "checker+subgrupos", "final-off", "final-on", "final")
FINAL = ROOT / "final"


def crops() -> list[str]:
    return list(sets.crops_of(SET))


def run_read(workers: int = 2) -> dict:
    once.claim(SET, "read", REASON)
    s = full_read.run(SET, crops(), reader(), scene7(), workers, SPLIT)
    return {k: v for k, v in s.items() if k != "missing_crops"} | {"missing": s["missing_crops"]}


def clef_place() -> None:
    from aitu_ocr import drawing as D

    D.CLEF_PLACE = True


def point_rules_at_pval() -> Path:
    """the rule modules find a línea's grey image by name under fixed roots of the tuning sets; add pval's scene-7 root to each (in this process only; no ``fix/*`` file is edited).
    Without it ``place-phantom-ledger`` answers "no image: not checked" for every crop and the other image rules skip them."""
    rb = ROOT / "rules-base"
    (rb / "pval").mkdir(parents=True, exist_ok=True)
    link = rb / "pval" / "scenes"
    if not link.is_symlink():
        link.symlink_to(scene7())
    glob_root = str(rb) + "/*/scenes/lineas-*/"
    from ..fix.grupos import rules as GR
    from ..fix.ornament import rules as OR
    from ..fix.pentagramas import rules as PR
    from ..fix.place import rules as PL
    from ..fix.subgrupos import rules as SR

    for m in (PL, OR, SR):
        if glob_root not in m.ROOTS:
            m.ROOTS = tuple(m.ROOTS) + (glob_root,)
    PR.ROOTS = list(PR.ROOTS) + [link] if link not in PR.ROOTS else PR.ROOTS
    GR.BASE = rb
    return rb


def run_rules_on(folder: Path, out: Path, cs: list[str] | None = None) -> dict:
    clef_place()
    point_rules_at_pval()
    mods, skipped = R.discover()
    res = R.run_rules(cs if cs is not None else crops(), SPLIT, scene7(), folder, mods, SET)
    R.write(res, out, {"set": SET, "readings": str(folder), "scenes": str(scene7()), "split": SPLIT, "families": sorted(mods), "skipped": skipped, "seconds": 0})
    return res


def run_choose(n: int = 50, max_calls: float = 50.0) -> dict:
    out = ROOT / "choose"
    out.mkdir(parents=True, exist_ok=True)
    clef_place()
    res = run_rules_on(reader(), out / "rules-reader")
    viol: dict = {}
    for v in res["violations"]:
        viol.setdefault(v["crop"], []).append(v)
    rows = CH.facts_of_set(SET, reader(), scene7(), violations=viol)
    chosen = CH.choose(rows, n, max_calls)
    CH.write(rows, chosen, out, n, SET, reader())
    rec = json.loads((out / f"choose-{n}.json").read_text())
    planned = {"chosen": len(chosen), "full_calls": len(chosen), "doubt_calls": rec["expected_calls"]["doubt"], "verify_calls_estimate": rec["expected_calls"]["verify (estimate)"],
               "expected_total": rec["expected_calls"]["total"], "hard_stop": 55, "crops_with_need": rec["crops_with_need"], "crops": rec["crops"],
               "bad_crops_left_out": sorted(set(crops()) & bad_crops())}
    (out / "calls-planned.json").write_text(json.dumps(planned, indent=1))
    return planned


def stored(crop: str, checker_root: Path = CK, variant: str = "v2") -> dict | None:
    """the checker's inputs and combined answer of a chosen crop (``checker/inputs/pval7/v2``, ``answers/pval7/best-v2``); None when the crop was not asked"""
    d = checker_root / "inputs" / INPUTS_NAME / variant / crop
    if not (d / "ids.json").is_file():
        return None
    ans = checker_root / "answers" / INPUTS_NAME / RUN / f"{crop}.json"
    return {"proposed": (d / "proposed.ann").read_text(), "ids": json.loads((d / "ids.json").read_text()), "boxes": json.loads((d / "boxes.json").read_text()),
            "answer": json.loads(ans.read_text()) if ans.is_file() else None}


def run_final(subgrupos: bool = True) -> dict:
    """the stages of every crop of pval from the readings and the stored answers (no truth). ``stages.json`` keeps the plan of each crop (corrections, kept ops, refusals)"""
    cache = SceneCache(scene7(), SPLIT)
    res = {"set": SET, "readings": str(reader()), "scenes": str(scene7()), "subgrupos_guard": subgrupos, "crops": 0, "stale": {}, "no_answer": [], "no_reading": [], "asked": [], "per_crop": {}}
    ocr_cache: dict = {}
    for crop in crops():
        ap, bp = reader() / f"{crop}.ann", reader() / f"{crop}.boxes.json"
        if not ap.is_file() or not bp.is_file():
            res["no_reading"].append(crop)
            continue
        text, boxes = ap.read_text(), json.loads(bp.read_text())
        st = stored(crop)
        scene, img = cache.get(crop)
        ct = crop_texts(text, boxes, st, scene, img, subgrupos=subgrupos)
        res["crops"] += 1
        if st is not None:
            res["asked"].append(crop)
        if ct["stale"] and st is not None:
            res["stale"][crop] = ct["stale"]
        if ct["no_answer"]:
            res["no_answer"].append(crop)
        plan = ct["plan"]
        rec = {"asked": st is not None, "stale": ct["stale"], "samehead_fixes": ct["samehead_fixes"],
               "plan": None if plan is None else {"corrections": plan["all"], "kept_ops": plan["kept_ops"], "place_refused": plan["place_refused"], "sub_refused": plan["sub_refused"]}}
        texts = {"reader": text, "nochecker": ct["nochecker"], "checker": ct["checker"], "checker+subgrupos": ct["checker+subgrupos"], "final-off": ct["final-off"], "final-on": ct["final-on"]}
        texts["final"] = texts["final-on"] if subgrupos else texts["final-off"]
        for stage in STAGES:
            t = texts[stage]
            if t == text:
                b = boxes
            else:
                ocr_cache.setdefault(crop, json.loads((OCR_DIR / f"{crop}.json").read_text()))
                b = BX.boxmap(t, ocr_cache[crop])
                b["crop"] = crop
            _write(FINAL / stage, crop, t, b)
        rec["changed"] = {s: texts[s] != text for s in STAGES[1:]}
        res["per_crop"][crop] = rec
        ocr_cache.pop(crop, None)
    FINAL.mkdir(parents=True, exist_ok=True)
    (FINAL / "stages.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
    return {k: (len(v) if isinstance(v, (list, dict)) else v) for k, v in res.items() if k != "per_crop"}


def bench_val(cmps: dict, keep_crops: list[str]) -> dict:
    """the bench's sums (one row a SAMPLE of the val split, ``lab.bench.run``'s ``aggregate``) of the comparisons of ``keep_crops``, no drawings (``base4.measure.bench_numbers`` for val)"""
    from aitu_ocr.dataset import load
    from aitu_ocr.metrics import ACCURACY, INTRA, NOTAS, aggregate

    ds = load(sets.SAMPLES, split="val", splits=sets.SPLITS_31)
    keep = set(keep_crops)
    used = [s for s in ds.samples if s.crop in keep and s.crop in cmps]
    rows = [(s.id, s.section, s.subsection, cmps[s.crop]) for s in used]
    g = {k: (round(v, 6) if isinstance(v, float) else v) for k, v in aggregate(rows)["global"].items()}
    return {ACCURACY: g[ACCURACY], INTRA: g[INTRA], NOTAS: g[NOTAS], "critical": g["critical"], "samples": len(rows), "crops": len({s.crop for s in used})}


def run_measure() -> dict:
    """the one measure of pval: claims ``pval measure``; per crop and bench of every stage, 3B.3.5's stages with the same crops, better / worse, the corrections' effects"""
    from aitu_ocr.metrics import ACCURACY, INTRA, NOTAS

    from ..base4 import measure as BM
    from ..checker import score as SC

    once.claim(SET, "measure", REASON)
    allc = crops()
    bad = sorted(set(allc) & bad_crops())
    keep = [c for c in allc if c not in set(bad)]
    folders = {f"3B.3.5 {k}": FULL_PVAL / k for k in ("reader", "checker", "final")}
    folders.update({k: FINAL / k for k in STAGES})
    out: dict = {"crops": len(allc), "bad_crops_left_out": bad, "measured_crops": len(keep), "gtest_overlap": sorted(set(allc) & set(sets.crops_of("gtest"))), "stages": {}}
    cmps_by: dict = {}
    for k, f in folders.items():
        cmps, missing = BM.comparisons(f, allc)
        cmps_by[k] = cmps
        s = BM.summarize(cmps, keep)
        s["missing_readings"] = missing
        s["bench"] = bench_val(cmps, keep)
        out["stages"][k] = s

    def versus(a: str, b: str) -> dict:
        pa, pb = out["stages"][a]["per_crop_critical"], out["stages"][b]["per_crop_critical"]
        better = sorted(c for c in pa if pb[c] < pa[c])
        worse = sorted(c for c in pa if pb[c] > pa[c])
        return {"better": [(c, pa[c], pb[c]) for c in better], "worse": [(c, pa[c], pb[c]) for c in worse]}

    out["versus"] = {"final vs 3B.3.5 final": versus("3B.3.5 final", "final"), "reader vs 3B.3.5 reader": versus("3B.3.5 reader", "reader"), "final vs reader": versus("reader", "final"),
                     "checker+subgrupos vs reader": versus("reader", "checker+subgrupos")}
    st = json.loads((FINAL / "stages.json").read_text())
    eff: dict = {}
    per_crop_eff: dict = {}
    for crop, rec in st["per_crop"].items():
        if not rec["plan"]:
            continue
        s_ = stored(crop)
        per = SC.score_crop((sets.ANN / f"{crop}.ann").read_text(), s_["proposed"], s_["ids"], rec["plan"]["corrections"])
        for p in per["corrections"]:
            i = p["index"]
            op = p["correction"].get("op")
            key = ("sign (dropped by the policy)" if op == "sign" else f"{op} (dropped)") if i not in rec["plan"]["kept_ops"] else ("refused by the place guard" if i in rec["plan"]["place_refused"] else (
                "refused by the subgrupos guard" if i in rec["plan"]["sub_refused"] else "applied"))
            eff.setdefault(key, {}).setdefault(op, {"fix": 0, "break": 0, "none": 0, "refused": 0})[p["effect"]] += 1
            per_crop_eff.setdefault(crop, []).append({"op": op, "class": key, "effect": p["effect"], "correction": p["correction"]})
    out["corrections"] = eff
    out["corrections_by_crop"] = per_crop_eff
    out["asked"] = st["asked"]
    out["stale"] = st["stale"]
    out["no_answer"] = st["no_answer"]
    (ROOT / "measure.json").write_text(json.dumps(out, indent=1, ensure_ascii=False, default=str))
    (ROOT / "measure.md").write_text(markdown(out))
    return out


def markdown(m: dict) -> str:
    from aitu_ocr.metrics import ACCURACY, INTRA, NOTAS

    L = [f"# pval with the chain of round 2: {m['measured_crops']} crops measured of {m['crops']} (left out: bad crops {m['bad_crops_left_out']}; granular test overlap {m['gtest_overlap']})", "",
         "Per crop (`aitu_ocr.metrics.aggregate`):", "", "| stage | accuracy | intra-muestra | notas | critical | crops right | with critical |", "|---|---|---|---|---|---|---|"]
    for k, s in m["stages"].items():
        g = s["global"]
        L.append(f"| {k} | {g[ACCURACY]:.4f} | {g[INTRA]:.4f} | {g[NOTAS]:.4f} | {s['critical']} | {s['crops_right']} | {s['crops_with_critical']} |")
    L += ["", "Bench (one row a sample):", "", "| stage | accuracy | intra-muestra | notas | critical | samples | crops |", "|---|---|---|---|---|---|---|"]
    for k, s in m["stages"].items():
        b = s["bench"]
        L.append(f"| {k} | {b[ACCURACY]:.4f} | {b[INTRA]:.4f} | {b[NOTAS]:.4f} | {b['critical']} | {b['samples']} | {b['crops']} |")
    groups = sorted({g for s in m["stages"].values() for g in s["critical_by_group"]})
    L += ["", "Critical rows by kind:", "", "| stage | " + " | ".join(groups) + " |", "|---|" + "---|" * len(groups)]
    for k, s in m["stages"].items():
        L.append(f"| {k} | " + " | ".join(str(s["critical_by_group"].get(g, 0)) for g in groups) + " |")
    L += ["", "Better / worse (critical rows per crop):", ""]
    for k, v in m["versus"].items():
        L.append(f"- {k}: better {len(v['better'])}, worse {len(v['worse'])}")
        for c, a, b in v["worse"]:
            L.append(f"  - worse `{c}` {a} -> {b}")
    L += ["", f"Crops asked: {len(m['asked'])}; stale: {len(m['stale'])}; no answer: {len(m['no_answer'])}.", "", "The checker's corrections, each alone against the truth:", "", "| class | op | fix | break | none | refused |", "|---|---|---|---|---|---|"]
    for key, ops in sorted(m["corrections"].items()):
        for op, e in sorted(ops.items()):
            L.append(f"| {key} | {op} | {e['fix']} | {e['break']} | {e['none']} | {e['refused']} |")
    return "\n".join(L) + "\n"


def run_rules() -> dict:
    from ..final4.rules import USER_RULES

    res = {k: run_rules_on(k_folder, ROOT / "rules" / k) for k, k_folder in (("reader", reader()), ("final", FINAL / "final"))}
    rows: dict = {}
    for k, r in res.items():
        for fam, rs in r["counts"].items():
            for rule, c in rs.items():
                rows.setdefault(rule, {"family": fam})[k] = c["violations"]
    bad = sorted(set(crops()) & bad_crops())
    L = [f"# pval: rule checks, scene-7 reader -> final", "", f"{res['final']['crops']} crops checked; crops of `bad_crops()` in pval: {len(bad)}.", "", "| family | rule | reader | final |", "|---|---|---|---|"]
    for rule in sorted(rows, key=lambda r: (rows[r]["family"], r)):
        L.append(f"| {rows[rule]['family']} | {rule} | {rows[rule].get('reader', 0)} | {rows[rule].get('final', 0)} |")
    L += ["", "## The user's rules (plan 7.1), violations on the final", "", "| # | rule | checks | count |", "|---|---|---|---|"]
    for n_, text_, names in USER_RULES:
        if n_ == "2":
            L.append(f"| 2 | {text_} | `bad_crops()` | {len(bad)} |")
        else:
            L.append(f"| {n_} | {text_} | " + ", ".join(f"`{r}`" for r in names) + f" | {sum(rows.get(r, {}).get('final', 0) for r in names)} |")
    L += ["", "## Violations left on the final", ""]
    L += [f"- `{x['crop']}` **{x['rule']}**: {x.get('detail', '')}" for x in res["final"]["violations"]] or ["none"]
    for k, r in res.items():
        for fam, c, tb in r["errors"]:
            L.append(f"\n{k} {fam} {c}: the check raised:\n```\n{tb[-300:]}\n```")
    (ROOT / "rules.md").write_text("\n".join(L) + "\n")
    return {"reader": len(res["reader"]["violations"]), "final": len(res["final"]["violations"])}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("what", choices=("read", "choose", "final", "measure", "rules"))
    ap.add_argument("--workers", type=int, default=2)
    a = ap.parse_args(argv)
    t0 = time.time()
    if a.what == "read":
        r = run_read(a.workers)
    elif a.what == "choose":
        r = run_choose()
    elif a.what == "final":
        r = run_final()
    elif a.what == "measure":
        run_measure()
        print((ROOT / "measure.md").read_text())
        r = {}
    else:
        r = run_rules()
    print(json.dumps(r, default=str), f"({time.time() - t0:.0f} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
