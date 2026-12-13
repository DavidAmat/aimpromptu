"""Measure a folder of readings (``<crop>.ann``) of a set of the base: the reader's measure per crop, the critical rows by kind, and for ``pdev`` the bench's measure per sample.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-17 .venv/bin/python -m lab.granular.base4.measure --set gval|gtrain|pdev [--readings DIR] [--out DIR]

Nothing here is guarded: ``gval``, ``gtrain`` and ``pdev`` are tuning sets (``pval``, ``gtest`` and their truths are never opened; ``full/once.py`` still guards them). The measures:

- **per crop** (``aitu_ocr.metrics.aggregate`` over one row a crop; the number of 3B.3.x): accuracy / accuracy (intra-muestra) / accuracy (notas), the critical differences, the crops right and the
  crops with a critical difference; a crop with no reading reads as an empty text (and is listed);
- **critical rows by kind**: the rows of ``reader.measure.diff_rows`` of severity critical, by kind (``head:figure``, ``head:extra``...) and by group (``kind_group``);
- **bench** (``pdev`` only; ``lab.bench`` on the ``dev`` split with ``--splits splits-3.1.csv``, one row a SAMPLE): ``bench_numbers`` does the same sums as ``lab.bench.run`` without the drawings (checked equal to the real
  ``lab.bench`` run ``base4-pdev-reader`` on the first 150-crop version of the base; the real ``lab.bench`` on ``dev`` would count the 17 left-out gtest crops as empty readings, so it is no longer run); ``seen`` / ``unseen``:
  both numbers again on the crops of pages in / not in granular train (``seen.py``). ``pdev`` = 133 crops: the 17 pasajes dev crops that are granular test crops are left out (``full.sets.gtest_in_pdev``).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from aitu_ocr.metrics import ACCURACY, INTRA, NOTAS, aggregate, compare
from aitu_ocr.metrics.compare import CRITICAL

from ..full import sets as full_sets
from ..reader import measure as RM
from . import ROOT, SETS, crops_of, reader_dir, set_dir

MAIN = (ACCURACY, INTRA, NOTAS)
ANN = full_sets.ANN
SAMPLES = full_sets.SAMPLES
SPLITS_31 = full_sets.SPLITS_31
RUNS = Path("/mnt/ssd2/aimpromptu/ocr/runs")

GROUPS = {"head:missing": "missing note", "head:extra": "extra note", "head:figure": "figure", "head:puntillos": "puntillo", "head:sign": "sign", "head:size": "size", "head:tie": "tie", "head:grupo": "grupo"}


def kind_group(kind: str) -> str:
    """the coarse kind of a critical row: ``head:figure`` -> figure, ``bar:missing`` -> bar, ``key:extra`` -> armadura ..."""
    if kind in GROUPS:
        return GROUPS[kind]
    head = kind.split(":")[0]
    return {"key": "armadura", "ctx": "ctx"}.get(head, head)


def comparisons(folder: Path, crops: list[str], ann_dir: Path = ANN) -> tuple[dict, list[str]]:
    """({crop: Comparison}, crops with no reading file); a crop with no file reads as an empty text, as the bench does"""
    folder = Path(folder)
    out, missing = {}, []
    for c in crops:
        p = folder / f"{c}.ann"
        if not p.is_file():
            missing.append(c)
        out[c] = compare((ann_dir / f"{c}.ann").read_text(), p.read_text() if p.is_file() else "")
    return out, missing


def _rounded(g: dict) -> dict:
    return {k: (round(v, 6) if isinstance(v, float) else v) for k, v in g.items()}


def summarize(cmps: dict, crops: list[str] | None = None) -> dict:
    """the per-crop measure of ``cmps`` ({crop: Comparison}), restricted to ``crops``: global scores, critical by kind and by group, per-crop critical counts"""
    crops = [c for c in (crops if crops is not None else cmps) if c in cmps]
    g = _rounded(aggregate([(c, "all", "all", cmps[c]) for c in crops])["global"]) if crops else {}
    per = {c: cmps[c].n_critical for c in crops}
    by_kind: dict = {}
    for c in crops:
        for r in RM.diff_rows(cmps[c], c, None):
            if r["severity"] == CRITICAL:
                by_kind[r["kind"]] = by_kind.get(r["kind"], 0) + 1
    by_group: dict = {}
    for k, n in by_kind.items():
        by_group[kind_group(k)] = by_group.get(kind_group(k), 0) + n
    return {"crops": len(crops), "global": g, "critical": g.get("critical", 0), "crops_right": sum(1 for v in per.values() if v == 0), "crops_with_critical": sum(1 for v in per.values() if v),
            "critical_by_kind": dict(sorted(by_kind.items(), key=lambda kv: -kv[1])), "critical_by_group": dict(sorted(by_group.items(), key=lambda kv: -kv[1])), "per_crop_critical": per}


def bench_numbers(cmps: dict, crops: list[str] | None = None) -> dict:
    """the bench's measure (one row a SAMPLE of ``dataset/samples/samples.jsonl``) of the comparisons of the ``dev`` crops, restricted to ``crops`` (None: all the dev crops with a truth).
    The same sums as ``lab.bench.run`` (``aggregate`` over ``(sample, section, subsection, comparison)``), no drawings."""
    from aitu_ocr.dataset import load

    ds = load(SAMPLES, split="dev", splits=SPLITS_31)
    keep = set(crops) if crops is not None else set(crops_of("pdev"))  # the 17 gtest crops of the dev split are never counted
    used = [s for s in ds.samples if s.crop in keep and s.crop in cmps]
    rows = [(s.id, s.section, s.subsection, cmps[s.crop]) for s in used]
    g = _rounded(aggregate(rows)["global"]) if rows else {}
    return {**{k: g.get(k) for k in MAIN}, "critical": g.get("critical"), "samples": len(rows), "crops": len({s.crop for s in used})}


def measure_set(set_name: str, folder: Path, ann_dir: Path = ANN) -> dict:
    """everything measured for the readings in ``folder`` of ``set_name``: ``{"set", "folder", "missing_readings", "all": summarize, "bench": ..., "unseen": {...}}`` (``bench`` and ``unseen`` for pdev)"""
    crops = crops_of(set_name)
    cmps, missing = comparisons(Path(folder), crops, ann_dir)
    out = {"set": set_name, "folder": str(folder), "missing_readings": missing, "all": summarize(cmps)}
    if set_name == "pdev":
        from . import seen

        un = seen.unseen_crops(crops)
        sn = [c for c in crops if c not in set(un)]
        out["bench"] = {"all": bench_numbers(cmps), "unseen": bench_numbers(cmps, un), "seen": bench_numbers(cmps, sn)}
        out["unseen"] = summarize(cmps, un)
        out["seen"] = summarize(cmps, sn)
    out["_cmps"] = cmps  # not written: for ``compare_with``
    return out


def compare_with(base: dict, new: dict) -> dict:
    """crops better / worse (by the number of critical differences) between two ``measure_set`` results of the same set"""
    a, b = base["all"]["per_crop_critical"], new["all"]["per_crop_critical"]
    better = sorted(c for c in a if b.get(c, 0) < a[c])
    worse = sorted(c for c in a if b.get(c, 0) > a[c])
    newly_wrong = [c for c in worse if a[c] == 0]
    fixed = [c for c in better if b.get(c, 0) == 0]
    return {"better": better, "worse": worse, "crops_broken": newly_wrong, "crops_fixed": fixed, "critical_base": base["all"]["critical"], "critical_new": new["all"]["critical"],
            "d_critical_by_group": {k: new["all"]["critical_by_group"].get(k, 0) - base["all"]["critical_by_group"].get(k, 0) for k in sorted(set(base["all"]["critical_by_group"]) | set(new["all"]["critical_by_group"]))}}


def clean(res: dict) -> dict:
    return {k: v for k, v in res.items() if not k.startswith("_")}


def _row(label: str, g: dict, n_right=None, n_with=None) -> str:
    extra = "" if n_right is None else f" {n_right} | {n_with} |"
    return f"| {label} | {g[ACCURACY]:.4f} | {g[INTRA]:.4f} | {g[NOTAS]:.4f} | {g['critical']} |{extra}"


def markdown(res: dict, title: str = "") -> str:
    a = res["all"]
    L = [f"# {title or res['set']}: {a['crops']} crops, readings in `{res['folder']}`", "", "Per crop (one row a crop; `aitu_ocr.metrics.aggregate`):", "",
         "| crops | accuracy | intra-muestra | notas | critical | crops right | crops with critical |", "|---|---|---|---|---|---|---|"]
    L.append(f"| all {a['crops']} | {a['global'][ACCURACY]:.4f} | {a['global'][INTRA]:.4f} | {a['global'][NOTAS]:.4f} | {a['critical']} | {a['crops_right']} | {a['crops_with_critical']} |")
    for k in ("seen", "unseen"):
        if k in res:
            s = res[k]
            L.append(f"| {k} {s['crops']} | {s['global'][ACCURACY]:.4f} | {s['global'][INTRA]:.4f} | {s['global'][NOTAS]:.4f} | {s['critical']} | {s['crops_right']} | {s['crops_with_critical']} |")
    if res.get("missing_readings"):
        L += ["", f"Crops with no reading ({len(res['missing_readings'])}, read as empty): " + ", ".join(res["missing_readings"][:10])]
    if "bench" in res:
        L += ["", "The bench (`lab.bench --ocr folder --split dev --splits splits-3.1.csv`; one row a SAMPLE):", "", "| crops | accuracy | intra-muestra | notas | critical | samples | crops |", "|---|---|---|---|---|---|---|"]
        for k, b in res["bench"].items():
            L.append(f"| {k} | {b[ACCURACY]:.4f} | {b[INTRA]:.4f} | {b[NOTAS]:.4f} | {b['critical']} | {b['samples']} | {b['crops']} |")
    L += ["", "Critical differences by group (all crops): " + ", ".join(f"{k} {v}" for k, v in a["critical_by_group"].items()), "",
          "Critical differences by kind (all crops): " + ", ".join(f"`{k}` {v}" for k, v in a["critical_by_kind"].items())]
    if "unseen" in res:
        L += ["", "Critical differences by group (unseen crops): " + ", ".join(f"{k} {v}" for k, v in res["unseen"]["critical_by_group"].items())]
    return "\n".join(L) + "\n"


EXPECT_GVAL = (0.8789, 0.9910, 0.9860)  # the 3B.3.5 ``scene-5`` reading on granular val, measured with the rules of gate G7 (it was 0.8684 / 0.9900 / 0.9848, the trial number of ledger-val, before G7)


def write_base(out: Path = ROOT) -> dict:
    """the base's own measure of the three sets -> ``<out>/measure.json`` and ``measure.md`` (+ ``<out>/<set>/measure.{json,md}``)"""
    out = Path(out)
    res = {}
    for s in SETS:
        r = measure_set(s, reader_dir(s, out))
        r["folder"] = str(reader_dir(s, out))
        (set_dir(s, out)).mkdir(parents=True, exist_ok=True)
        (set_dir(s, out) / "measure.json").write_text(json.dumps(clean(r), indent=1))
        (set_dir(s, out) / "measure.md").write_text(markdown(r))
        res[s] = r
    g = res["gval"]["all"]["global"]
    got = (round(g[ACCURACY], 4), round(g[INTRA], 4), round(g[NOTAS], 4))
    res["gval_check"] = {"expected": EXPECT_GVAL, "got": got, "equal": got == EXPECT_GVAL}
    (out / "measure.json").write_text(json.dumps({k: (clean(v) if k in SETS else v) for k, v in res.items()}, indent=1))
    L = ["# base4: the reader (no LLM checker) on scene-5, per set", "", "| set | crops | accuracy | intra-muestra | notas | critical | crops right | with critical |", "|---|---|---|---|---|---|---|---|"]
    for s in SETS:
        for label, r in (("all", res[s]["all"]), ("seen", res[s].get("seen")), ("unseen", res[s].get("unseen"))):
            if r:
                gg = r["global"]
                L.append(f"| {s} {label if s == 'pdev' else ''} | {r['crops']} | {gg[ACCURACY]:.4f} | {gg[INTRA]:.4f} | {gg[NOTAS]:.4f} | {r['critical']} | {r['crops_right']} | {r['crops_with_critical']} |")
    L += ["", "pdev, the bench (`lab.bench` on the `dev` split, `--splits splits-3.1.csv`, one row a sample):", "", "| crops | accuracy | intra-muestra | notas | critical | samples | crops |", "|---|---|---|---|---|---|---|"]
    for k, b in res["pdev"]["bench"].items():
        L.append(f"| {k} | {b[ACCURACY]:.4f} | {b[INTRA]:.4f} | {b[NOTAS]:.4f} | {b['critical']} | {b['samples']} | {b['crops']} |")
    L += ["", f"gval check: expected {EXPECT_GVAL}, got {got}: {'equal' if res['gval_check']['equal'] else 'DIFFERENT'}.", ""]
    for s in SETS:
        L.append(f"- {s}, critical by group: " + ", ".join(f"{k} {v}" for k, v in res[s]["all"]["critical_by_group"].items()))
    (out / "measure.md").write_text("\n".join(L) + "\n")
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", choices=SETS, dest="set_name")
    ap.add_argument("--base", action="store_true", help="measure the three sets of the base and write base4/measure.{md,json}")
    ap.add_argument("--readings", default=None, help="folder of <crop>.ann (default: base4/<set>/reader/)")
    ap.add_argument("--out", default=None, help="writes measure.json and measure.md here (default: only print)")
    a = ap.parse_args(argv)
    if a.base:
        write_base()
        print((ROOT / "measure.md").read_text())
        return 0
    if not a.set_name:
        ap.error("--set or --base")
    folder = Path(a.readings) if a.readings else reader_dir(a.set_name)
    res = measure_set(a.set_name, folder)
    md = markdown(res)
    if a.out:
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "measure.json").write_text(json.dumps(clean(res), indent=1))
        (out / "measure.md").write_text(md)
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
