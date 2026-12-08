"""The benchmark runner of implementation 08 (plan task 2.6): one OCR on one split of a dataset -> the metrics.

Run from ``aitu-backend``::

    PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.bench --ocr truth --split all \\
        --dataset ocr/dataset/examples --images /mnt/ssd2/aimpromptu/ocr/crops/phase2-examples

It writes into ``<runs>/<run>/<split>/`` (``--runs``, default ``/mnt/ssd2/aimpromptu/ocr/runs``):

* ``ann/<crop id>.ann``: the readings, as the OCR gave them;
* ``metrics.json``: the six metrics global, by section and by subsection (the three main ones count only the critical
  differences, the three strict ones every difference: `aitu_ocr.metrics.scores`), the summed counts of critical and
  minor differences, and the counts (samples, crops, readings
  missing, unreadable, invalid (they parse but `validate` finds errors; they are compared all the same), skipped crops
  and samples of the dataset) and the time per crop;
* ``samples.csv``: one row per sample with its six metrics and counts;
* ``report.html``: the page for the user (in Spanish), worst subsection first (the three main metrics, the strict ones
  in a smaller line; each wrong item with its severity, critical first), served through
  ``context/implementations/08-ocr-best/gallery/runs`` as ``http://192.168.0.112:8099/08/runs/<run>/<split>/report.html``.

The OCRs are the modules of ``lab/ocrs/`` (``--ocr <name>``).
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
    ALL_METRICS,
    CRITICAL,
    INTRA,
    METRICS,
    METRICS_STRICT,
    MINOR,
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
    # the severity view (critical differences only): the numerators and denominators of the main metrics
    "heads_right_notas",
    "heads_critical_extra",
    "items_critical_truth",
    "items_critical_extra",
    "n_critical",
    "n_minor",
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
    splits: Path | None = None,
) -> dict:
    """Run one OCR on one split; write the files; return the content of metrics.json."""
    ds = load(dataset, split=split, splits=splits)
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
            ["sample", "crop", "section", "subsection", *ALL_METRICS, *COUNTS, "unreadable", "invalid"]
        )
        for s in samples:
            r = results[s.crop]
            m = metrics(r.comparison)
            w.writerow(
                [s.id, s.crop, s.section, s.subsection]
                + [round(m[k], 6) for k in ALL_METRICS]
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


def _line_strict(sc: dict) -> str:
    return (
        "strict: "
        + "  ".join(f"{k} {sc[k]:.3f}" for k in METRICS_STRICT)
        + f"  (critical {sc['critical']}, minor {sc['minor']})"
    )


# ---------------------------------------------------------------- the page (Spanish)

FIELDS_ES = {
    "adorno": "nota de adorno o no (tamaño gr, gr/)",
    "column": "columna (un hueco al lado)",
    "adorno-figure": "figura o puntillo de una nota de adorno",
    "stems": "plicas de una nota en dos grupos",
    "tremolo": "trémolo (figura hueca o con grupo de 3 barras)",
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
pre span.minor { background: #fe9; }
.strict { color: #666; font-size: 11px; }
.crit { color: #d00; font-weight: 600; }
.min { color: #c70; font-weight: 600; }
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


SEVERITY_ES = {CRITICAL: "crítico", MINOR: "menor"}


def _items_es(c: Comparison) -> list[tuple[str, str]]:
    """(severity, text) of every wrong thing, critical first. `critical` changes what is played; `minor` only the
    drawing (a `~`, a size that takes time, a column shift, a grupo, a bar kind, a trino kind or zzend)."""
    out: list[tuple[str, str]] = []
    for h in c.heads:
        t = h.truth
        if h.partner is None:
            out.append((CRITICAL, f"falta la nota {t.text} ({t.staff}, línea {t.line} de la anotación correcta)"))
            continue
        if h.critical:
            what = ", ".join(FIELDS_ES.get(f, f) for f in h.critical)
            out.append((CRITICAL, f"la nota {t.text} ({t.staff}, línea {t.line}) tiene mal: {what}"))
        if h.minor:
            what = ", ".join(FIELDS_ES.get(f, f) for f in h.minor)
            out.append((MINOR, f"la nota {t.text} ({t.staff}, línea {t.line}) tiene mal: {what}"))
    for e in c.extra_heads_critical:
        out.append((CRITICAL, f"sobra la nota {e.text} ({e.staff}, línea {e.line} de la lectura)"))
    for key in c.grupo_units:
        col = c.truth.columns[key[0]]
        out.append(
            (MINOR, f"el grupo de la unidad {key[1]} de la línea {col.line} de la anotación correcta tiene mal")
        )
    for i in c.items:
        kind = KINDS_ES.get(i.kind, i.kind)
        sev = i.severity if i.severity in SEVERITY_ES else MINOR
        if i.state == "missing" and i.truth:
            out.append(
                (sev, f"falta {kind} `{i.truth.text}` (línea {_lines(i.truth.lines)} de la anotación correcta)")
            )
        elif i.state == "extra" and i.read:
            out.append((sev, f"sobra {kind} `{i.read.text}` (línea {_lines(i.read.lines)} de la lectura)"))
        elif i.state == "wrong" and i.truth:
            out.append((sev, f"{kind} `{i.truth.text}` está mal: {_reason_es(i.reason)}"))
    if c.context_clef_differs:
        out.append((CRITICAL, "la clave de la línea ctx no es la del pasaje"))
    if c.context_key_differs:
        out.append((CRITICAL, "la armadura de la línea ctx no es la del pasaje"))
    out.sort(key=lambda x: x[0] != CRITICAL)  # critical first (stable)
    return out


def _lines(lines: tuple) -> str:
    return ", ".join(str(x) for x in lines if x is not None) or "?"


def _bad_lines(c: Comparison) -> tuple[set[int], set[int], set[int], set[int]]:
    """The source lines to mark: (truth critical, read critical, truth minor, read minor)."""
    truth: set[int] = set()
    read: set[int] = set()
    truth_minor: set[int] = set()
    read_minor: set[int] = set()
    for h in c.heads:
        if h.severity == CRITICAL:
            if h.truth.line is not None:
                truth.add(h.truth.line)
            if h.partner is not None and h.critical and h.partner.line is not None:
                read.add(h.partner.line)
        elif h.severity == MINOR or "grupo" in h.fields:
            if h.truth.line is not None:
                truth_minor.add(h.truth.line)
            if h.partner is not None and h.partner.line is not None:
                read_minor.add(h.partner.line)
    for e in c.extra_heads_critical:
        if e.line is not None:
            read.add(e.line)
    for i in c.items:
        crit, t_set, r_set = i.severity == CRITICAL, (truth, truth_minor), (read, read_minor)
        t_target, r_target = (t_set[0], r_set[0]) if crit else (t_set[1], r_set[1])
        if i.state in ("wrong", "missing") and i.truth:
            t_target.update(x for x in i.truth.lines if x is not None)
        if i.state in ("wrong", "extra") and i.read:
            r_target.update(x for x in i.read.lines if x is not None)
    return truth, read, truth_minor - truth, read_minor - read


def _pre(text: str, bad: set[int], minor: set[int] = frozenset()) -> str:  # type: ignore[assignment]
    lines = text.splitlines()
    out = []
    for n, line in enumerate(lines, start=1):
        esc = html.escape(f"{n:>3}  {line}")
        if n in bad:
            out.append(f'<span class="bad">{esc}</span>')
        elif n in minor:
            out.append(f'<span class="minor">{esc}</span>')
        else:
            out.append(esc)
    return "<pre>" + "\n".join(out) + "</pre>"


def _scores_row(name: str, sc: dict, href: str | None = None) -> str:
    cell = f'<a href="{href}">{html.escape(name)}</a>' if href else html.escape(name)
    nums = "".join(
        f'<td>{_fmt(sc[k])}<br><span class="strict">estricta {_fmt(sc[s])}</span></td>'
        for k, s in zip(METRICS, METRICS_STRICT)
    )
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
        '<p class="note">Las tres cifras grandes cuentan solo lo que cambia lo que suena (diferencias críticas); '
        "la línea pequeña de debajo, todas las diferencias (estricta; en notas, solo el sitio). "
        f"Diferencias críticas {summary['global']['critical']}, menores {summary['global']['minor']}. "
        "En el texto, rojo es crítico y amarillo menor.</p>",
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
    bad_t, bad_r, minor_t, minor_r = _bad_lines(c)
    nums = ", ".join(f"{k} {_fmt(m[k])}" for k in METRICS)
    strict = ", ".join(f"{k} {_fmt(m[k])}" for k in METRICS_STRICT)
    parts = [
        '<div class="sample">',
        f"<h3>muestra {e(s.id)}</h3>",
        f'<p class="note">pasaje {e(r.crop.id)} ({e(r.crop.pdf)}, página {r.crop.page}, compases '
        f"{e(', '.join(str(x) for x in r.crop.compases))}){': ' + e(s.shows) if s.shows else ''}. {nums}.<br>"
        f'<span class="strict">{strict}</span></p>',
        f'<p><img class="crop" src="{e(img)}" alt="pasaje {e(r.crop.id)}"></p>',
    ]
    if r.drawing:
        parts.append(f'<div class="drawing">{r.drawing}</div>')
    elif r.drawing_error:
        parts.append(f'<p class="note">el dibujo falló: {e(r.drawing_error)}</p>')
    if r.read_text is None:
        read_html = '<p class="note">el OCR no dio lectura</p>'
    else:
        read_html = _pre(r.read_text, bad_r, minor_r)
    parts.append('<div class="texts">')
    parts.append(f"<div><h4>anotación correcta</h4>{_pre(r.truth_text, bad_t, minor_t)}</div>")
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
        parts.append(
            '<ul class="items">'
            + "".join(
                f'<li><span class="{"crit" if sev == CRITICAL else "min"}">[{SEVERITY_ES[sev]}]</span> {e(x)}</li>'
                for sev, x in items
            )
            + "</ul>"
        )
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
        "--splits",
        type=Path,
        default=None,
        help="the file of the splits (default: $AITU_SPLITS, else <dataset>/splits.csv; Phase 3.1: splits-3.1.csv)",
    )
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
        splits=args.splits,
    )
    for w in summary["warnings"]:
        print("warning:", w, file=sys.stderr)
    print(_line("global", summary["global"]))
    print("  " + _line_strict(summary["global"]))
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
