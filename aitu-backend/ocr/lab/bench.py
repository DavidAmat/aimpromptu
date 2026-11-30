"""The benchmark runner of implementation 08 (plan task 2.6): one OCR on one split of a dataset -> the three metrics.

Run from ``aitu-backend``::

    PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.bench --ocr truth --split all \\
        --dataset ocr/dataset/examples --images /mnt/ssd2/aimpromptu/ocr/crops/phase2-examples

It writes into ``<runs>/<run>/<split>/`` (``--runs``, default ``/mnt/ssd2/aimpromptu/ocr/runs``):

* ``ann/<crop id>.ann``: the readings, as the OCR gave them;
* ``metrics.json``: the three metrics global, by section and by subsection, and the counts (samples, crops, readings
  missing, unreadable, invalid (they parse but `validate` finds errors; they are compared all the same), skipped crops
  and samples of the dataset) and the time per crop;
* ``samples.csv``: one row per sample with its three metrics and counts;
* ``report.html``: the page for the user (in Spanish), worst subsection first, served through
  ``context/implementations/08-ocr-best/gallery/runs`` as ``http://192.168.0.112:8099/08/runs/<run>/<split>/report.html``.

The OCRs are the modules of ``lab/ocrs/`` (``--ocr <name>``). Only the three metrics of plan section 2.6 are reported.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import os
import re
import shutil
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from aitu_ocr.annotation import parse, validate
from aitu_ocr.dataset import Crop, Dataset, Sample, load
from aitu_ocr.diff_drawing import draw, drawing_error as diff_error
from aitu_ocr.metrics import (
    ACCURACY,
    INTRA,
    METRICS,
    NOTAS,
    Comparison,
    aggregate,
    compare,
    metrics,
)
from lab import ocrs

DEFAULT_DATASET = Path("ocr/dataset")
DEFAULT_IMAGES = Path("/mnt/ssd2/aimpromptu/ocr/crops")
DEFAULT_RUNS = Path("/mnt/ssd2/aimpromptu/ocr/runs")
COUNTS = (
    "heads_truth",
    "heads_extra",
    "heads_right_place",
    "items_truth",
    "items_extra",
    "items_right",
)


@dataclass
class CropResult:
    crop: Crop
    truth_text: str
    read_text: str | None  # None: the OCR gave nothing
    comparison: Comparison
    problems: list[str]  # the errors of `validate` on the reading
    drawing: str | None
    drawing_error: str | None = None

    @property
    def unreadable(self) -> bool:
        return self.comparison.unreadable


def run(
    ocr: str,
    split: str,
    dataset: Path = DEFAULT_DATASET,
    images: Path = DEFAULT_IMAGES,
    runs: Path = DEFAULT_RUNS,
    run_name: str | None = None,
    ann_dir: Path | None = None,
    limit: int | None = None,
    max_per_subsection: int = 30,
) -> dict:
    """Run one OCR on one split; write the files; return the content of metrics.json."""
    ds = load(dataset, split=split)
    crops = list(ds.crops.values())
    if limit is not None:
        crops = crops[:limit]
    keep = {c.id for c in crops}
    samples = [s for s in ds.samples if s.crop in keep]
    module = ocrs.get(ocr)
    options = {"ann_dir": ann_dir} if ann_dir is not None else {}
    start = time.perf_counter()
    readings = module.read(crops, images, **options) if crops else {}
    seconds = time.perf_counter() - start

    out = runs / (run_name or ocr) / split
    ann_out = out / "ann"
    if ann_out.is_dir():
        shutil.rmtree(ann_out)
    ann_out.mkdir(parents=True)
    results: dict[str, CropResult] = {}
    for crop in crops:
        text = readings.get(crop.id)
        if text is not None:
            (ann_out / f"{crop.id}.ann").write_text(text, encoding="utf-8")
        truth_text = ds.truth(crop.id)
        c = compare(truth_text, text or "")
        problems: list[str] = []
        if not c.unreadable:
            problems = [str(p) for p in validate(parse(text or "")) if p.level == "error"]
        try:
            drawing = draw(c, crop)
            error = None if drawing is not None else diff_error()
        except Exception as exc:  # the drawing is another task's code: never stop the run for it
            drawing, error = None, repr(exc)
        results[crop.id] = CropResult(crop, truth_text, text, c, problems, drawing, error)

    rows = [(s.id, s.section, s.subsection, results[s.crop].comparison) for s in samples]
    agg = aggregate(rows)
    summary = {
        "ocr": ocr,
        "run": run_name or ocr,
        "split": split,
        "dataset": str(dataset),
        "date": datetime.now().isoformat(timespec="seconds"),
        **agg,
        "counts": {
            "samples": len(samples),
            "crops": len(crops),
            "readings_missing": sum(1 for r in results.values() if r.read_text is None),
            "unreadable": sum(1 for r in results.values() if r.unreadable),
            "invalid": sum(1 for r in results.values() if r.problems),
            "skipped_crops": ds.skipped_crops,
            "skipped_samples": ds.skipped_samples,
        },
        "seconds": round(seconds, 4),
        "seconds_per_crop": round(seconds / len(crops), 4) if crops else 0.0,
        "warnings": ds.warnings,
    }
    (out / "metrics.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    _write_csv(out / "samples.csv", samples, results)
    page = _report(summary, ds, samples, results, out, images, max_per_subsection)
    (out / "report.html").write_text(page, encoding="utf-8")
    return summary


def _write_csv(path: Path, samples: list[Sample], results: dict[str, CropResult]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            ["sample", "crop", "section", "subsection", *METRICS, *COUNTS, "unreadable", "invalid"]
        )
        for s in samples:
            r = results[s.crop]
            m = metrics(r.comparison)
            w.writerow(
                [s.id, s.crop, s.section, s.subsection]
                + [round(m[k], 6) for k in METRICS]
                + [getattr(r.comparison, k) for k in COUNTS]
                + [int(r.unreadable), int(bool(r.problems))]
            )


def _key(scores: dict) -> tuple:
    return (scores[INTRA], scores[NOTAS], scores[ACCURACY])


def worst_subsections(summary: dict) -> list[tuple[str, str, dict]]:
    subs = [(sec, sub, sc) for sec, d in summary["subsections"].items() for sub, sc in d.items()]
    return sorted(subs, key=lambda x: (_key(x[2]), x[0], x[1]))


def _line(name: str, sc: dict) -> str:
    return (
        f"{name}: "
        + "  ".join(f"{k} {sc[k]:.3f}" for k in METRICS)
        + f"  ({sc['samples']} samples)"
    )


# ---------------------------------------------------------------- the page (Spanish)

FIELDS_ES = {
    "sign": "alteración",
    "figure": "figura",
    "puntillos": "puntillo",
    "size": "tamaño (gr, gr/, sm)",
    "tie": "ligadura (~)",
    "grupo": "grupo",
}
KINDS_ES = {
    "bar": "la barra de compás",
    "clef": "la clave",
    "key": "la armadura",
    "octava": "la línea de octava",
    "trino": "el trino",
    "zzend": "el final de la línea ondulada",
    "number": "el número (tresillo)",
}
REASONS_ES = [
    (r"^moved to another gap$", "está en otro hueco"),
    (r"^the end moved$", "el final está en otro hueco"),
    (r"^the start moved$", "el inicio está en otro hueco"),
    (r"^the zzend is in another gap$", "el zzend está en otro hueco"),
    (r"^the zzend differs$", "el zzend no coincide"),
    (r"^it covers other units$", "cubre otras notas"),
    (r"^the number (\S+) instead of (\S+)$", r"el número \1 en lugar de \2"),
    (r"^the sign `(.*)` instead of `(.*)`$", r"la alteración `\1` en lugar de `\2`"),
    (r"^`(.*)` instead of `(.*)`$", r"`\1` en lugar de `\2`"),
]

CSS = """
body { font-family: system-ui, sans-serif; margin: 16px; color: #111; background: #fff; max-width: 1400px; }
table { border-collapse: collapse; margin: 8px 0 16px; }
th, td { border: 1px solid #ccc; padding: 3px 8px; text-align: right; }
th:first-child, td:first-child, td.name { text-align: left; }
.sample { border-top: 1px solid #999; padding: 8px 0 16px; }
.texts { display: flex; gap: 16px; flex-wrap: wrap; }
.texts > div { flex: 1 1 420px; min-width: 0; }
pre { background: #f6f6f6; padding: 6px; overflow-x: auto; font-size: 13px; line-height: 1.35; }
pre span.bad { background: #fdd; }
img.crop { max-width: 100%; border: 1px solid #ccc; }
ul.items li { margin: 1px 0; }
.note { color: #555; }
"""


def _fmt(x: float) -> str:
    return f"{x:.3f}"


def _reason_es(reason: str | None) -> str:
    if not reason:
        return ""
    parts = []
    for part in reason.split("; "):
        for pat, rep in REASONS_ES:
            if re.match(pat, part):
                part = re.sub(pat, rep, part)
                break
        parts.append(part)
    return "; ".join(parts)


def _items_es(c: Comparison) -> list[str]:
    out = []
    for h in c.heads:
        t = h.truth
        if h.state == "missing":
            out.append(
                f"falta la nota {t.text} ({t.staff}, línea {t.line} de la anotación correcta)"
            )
        elif h.state == "wrong":
            fields = ", ".join(FIELDS_ES[f] for f in h.fields)
            out.append(f"la nota {t.text} ({t.staff}, línea {t.line}) tiene mal: {fields}")
    for e in c.extra_heads:
        out.append(f"sobra la nota {e.text} ({e.staff}, línea {e.line} de la lectura)")
    for i in c.items:
        kind = KINDS_ES.get(i.kind, i.kind)
        if i.state == "missing" and i.truth:
            out.append(
                f"falta {kind} `{i.truth.text}` (línea {_lines(i.truth.lines)} de la anotación correcta)"
            )
        elif i.state == "extra" and i.read:
            out.append(f"sobra {kind} `{i.read.text}` (línea {_lines(i.read.lines)} de la lectura)")
        elif i.state == "wrong" and i.truth:
            out.append(f"{kind} `{i.truth.text}` está mal: {_reason_es(i.reason)}")
    return out


def _lines(lines: tuple) -> str:
    return ", ".join(str(x) for x in lines if x is not None) or "?"


def _bad_lines(c: Comparison) -> tuple[set[int], set[int]]:
    truth: set[int] = set()
    read: set[int] = set()
    for h in c.heads:
        if h.state != "right" and h.truth.line is not None:
            truth.add(h.truth.line)
        if h.state == "wrong" and h.read is not None and h.read.line is not None:
            read.add(h.read.line)
    for e in c.extra_heads:
        if e.line is not None:
            read.add(e.line)
    for i in c.items:
        if i.state in ("wrong", "missing") and i.truth:
            truth.update(x for x in i.truth.lines if x is not None)
        if i.state in ("wrong", "extra") and i.read:
            read.update(x for x in i.read.lines if x is not None)
    return truth, read


def _pre(text: str, bad: set[int]) -> str:
    lines = text.splitlines()
    out = []
    for n, line in enumerate(lines, start=1):
        esc = html.escape(f"{n:>3}  {line}")
        out.append(f'<span class="bad">{esc}</span>' if n in bad else esc)
    return "<pre>" + "\n".join(out) + "</pre>"


def _scores_row(name: str, sc: dict, href: str | None = None) -> str:
    cell = f'<a href="{href}">{html.escape(name)}</a>' if href else html.escape(name)
    nums = "".join(f"<td>{_fmt(sc[k])}</td>" for k in METRICS)
    return f'<tr><td class="name">{cell}</td><td>{sc["samples"]}</td>{nums}</tr>'


def _head(first: str) -> str:
    ths = "".join(f"<th>{k}</th>" for k in METRICS)
    return f"<tr><th>{first}</th><th>muestras</th>{ths}</tr>"


def _anchor(sec: str, sub: str) -> str:
    return "s-" + re.sub(r"[^A-Za-z0-9_-]+", "-", f"{sec}--{sub}")


def _report(
    summary: dict,
    ds: Dataset,
    samples: list[Sample],
    results: dict[str, CropResult],
    out: Path,
    images: Path,
    max_per: int,
) -> str:
    e = html.escape
    cnt = summary["counts"]
    parts = [
        "<!doctype html>",
        '<html lang="es"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>OCR {e(summary['run'])}: {e(summary['split'])}</title>",
        f"<style>{CSS}</style></head><body>",
        f"<h1>OCR {e(summary['ocr'])}: {e(summary['run'])} / {e(summary['split'])}</h1>",
        f'<p class="note">Dataset {e(summary["dataset"])}, {summary["date"]}. {cnt["samples"]} muestras, '
        f"{cnt['crops']} pasajes; lecturas que faltan {cnt['readings_missing']}, ilegibles {cnt['unreadable']}, "
        f"no validan {cnt['invalid']}; pasajes sin anotación correcta {cnt['skipped_crops']}; "
        f"{summary['seconds_per_crop']} s por pasaje.</p>",
        "<h2>Global</h2><table>",
        _head(""),
        _scores_row("todas", summary["global"]),
        "</table>",
        "<h2>Por sección</h2><table>",
        _head("sección"),
    ]
    for sec, sc in sorted(summary["sections"].items(), key=lambda x: (_key(x[1]), x[0])):
        parts.append(_scores_row(sec, sc))
    parts += ["</table>", "<h2>Por subsección</h2><table>", _head("sección / subsección")]
    worst = worst_subsections(summary)
    for sec, sub, sc in worst:
        parts.append(_scores_row(f"{sec} / {sub}", sc, "#" + _anchor(sec, sub)))
    parts.append("</table>")

    by_sub: dict[tuple[str, str], list[Sample]] = {}
    for s in samples:
        by_sub.setdefault((s.section, s.subsection), []).append(s)
    for sec, sub, sc in worst:
        group = sorted(
            by_sub[(sec, sub)],
            key=lambda s: (_key(metrics(results[s.crop].comparison)), s.id),
        )
        parts.append(f'<h2 id="{_anchor(sec, sub)}">sección {e(sec)} / subsección {e(sub)}</h2>')
        parts.append(
            f'<p class="note">{len(group)} muestras'
            + (f", se muestran {max_per}" if len(group) > max_per else "")
            + "</p>"
        )
        for s in group[:max_per]:
            parts.append(_sample_html(s, results[s.crop], out, images))
    parts.append("</body></html>")
    return "\n".join(parts) + "\n"


def _sample_html(s: Sample, r: CropResult, out: Path, images: Path) -> str:
    e = html.escape
    c = r.comparison
    m = metrics(c)
    img = os.path.relpath((images / r.crop.image).absolute(), out.absolute())
    bad_t, bad_r = _bad_lines(c)
    nums = ", ".join(f"{k} {_fmt(m[k])}" for k in METRICS)
    parts = [
        '<div class="sample">',
        f"<h3>muestra {e(s.id)}</h3>",
        f'<p class="note">pasaje {e(r.crop.id)} ({e(r.crop.pdf)}, página {r.crop.page}, compases '
        f"{e(', '.join(str(x) for x in r.crop.compases))}){': ' + e(s.shows) if s.shows else ''}. {nums}.</p>",
        f'<p><img class="crop" src="{e(img)}" alt="pasaje {e(r.crop.id)}"></p>',
    ]
    if r.drawing:
        parts.append(f'<div class="drawing">{r.drawing}</div>')
    elif r.drawing_error:
        parts.append(f'<p class="note">el dibujo falló: {e(r.drawing_error)}</p>')
    if r.read_text is None:
        read_html = '<p class="note">el OCR no dio lectura</p>'
    else:
        read_html = _pre(r.read_text, bad_r)
    parts.append('<div class="texts">')
    parts.append(f"<div><h4>anotación correcta</h4>{_pre(r.truth_text, bad_t)}</div>")
    parts.append(f"<div><h4>lectura del OCR</h4>{read_html}</div>")
    parts.append("</div>")
    if c.unreadable and r.read_text is not None:
        parts.append(f'<p class="note">lectura ilegible: {e(c.read_error or "")}</p>')
    if r.problems:
        parts.append('<p class="note">la lectura no valida:</p><ul class="items">')
        parts += [f"<li>{e(p)}</li>" for p in r.problems]
        parts.append("</ul>")
    items = _items_es(c)
    if items:
        parts.append('<ul class="items">' + "".join(f"<li>{e(x)}</li>" for x in items) + "</ul>")
    elif not c.unreadable:
        parts.append('<p class="note">todo correcto</p>')
    parts.append("</div>")
    return "\n".join(parts)


# ---------------------------------------------------------------- command line


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m lab.bench", description="Measure one OCR on one split of a dataset."
    )
    ap.add_argument("--ocr", required=True, help=f"one of {', '.join(ocrs.names())}")
    ap.add_argument("--split", required=True, help="a split of splits.csv, or `all`")
    ap.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    ap.add_argument(
        "--images", type=Path, default=DEFAULT_IMAGES, help="the folder of the crop images"
    )
    ap.add_argument("--runs", type=Path, default=DEFAULT_RUNS, help="the folder of all runs")
    ap.add_argument("--run", default=None, help="the run name (default: the OCR name)")
    ap.add_argument(
        "--ann-dir", type=Path, default=None, help="for --ocr folder: the readings <crop id>.ann"
    )
    ap.add_argument("--limit", type=int, default=None, help="only the first N crops")
    ap.add_argument("--max-per-subsection", type=int, default=30)
    args = ap.parse_args(argv)
    summary = run(
        args.ocr,
        args.split,
        dataset=args.dataset,
        images=args.images,
        runs=args.runs,
        run_name=args.run,
        ann_dir=args.ann_dir,
        limit=args.limit,
        max_per_subsection=args.max_per_subsection,
    )
    for w in summary["warnings"]:
        print("warning:", w, file=sys.stderr)
    print(_line("global", summary["global"]))
    for sec, sub, sc in worst_subsections(summary)[:5]:
        print("  " + _line(f"{sec} / {sub}", sc))
    cnt = summary["counts"]
    print(
        f"  crops {cnt['crops']}, unreadable {cnt['unreadable']}, invalid {cnt['invalid']}, skipped crops "
        f"{cnt['skipped_crops']}, {summary['seconds_per_crop']} s per crop"
    )
    print(f"  {args.runs / (args.run or args.ocr) / args.split / 'report.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
