"""The pages of the review: the index (sections -> subsections with counts) and one page per subsection (a card per
sample: the crop, the drawing of its ground truth, the annotation, and the verdict buttons)."""

from __future__ import annotations

import csv
import difflib
import html
import re
from dataclasses import dataclass, replace
from pathlib import Path
from urllib.parse import quote, urlencode

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from PIL import Image

from . import data
from .data import Dataset, Drawer, Reviews, Sample

STATIC = Path(__file__).parent / "static"
ERRORES_CSV = data.OCR / "dataset" / "review2.csv"
ERRORES_BEFORE = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2")  # <group>/before/<crop>.ann
PILOTO = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/pilot")  # crops.txt, read/<a|b>/<crop>.ann, verdicts.json
PILOTO_READ = {"truth": "Anotación actual del dataset", "a": "Lectura A (Sonnet 5.5, prompt nuevo)",
               "b": "Lectura B (Sonnet 5.5, prompt nuevo)"}
ERRORES_BEFORE_R3 = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase3/review3")  # the r3-<group>s of review round 3
ERRORES_BEFORE_RELABEL = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase3")  # relabel/before/<crop>.ann (Opus night run)
ERRORES_GROUPS = {
    "relabel": "Releídas por Opus 5.5 (noche): anotación cambiada",
    "render-espaciado": "Espaciado y notas de adorno (dibujo)",
    "render-colisiones": "Colisiones: alteraciones, palos, segundas (dibujo)",
    "adorno-tamano": "Notas pequeñas y notas de adorno",
    "armaduras": "Armaduras",
    "tres-pentagramas": "Líneas de tres pentagramas",
    "columnas": "Alineación vertical",
    "acordes": "Acordes y alturas",
    "figuras-y-alteraciones": "Figuras y alteraciones",
    "numeros": "Números de digitación leídos como tresillo u octava",
    "notas-duplicadas": "Dos cabezas de la misma nota",
    "quitar": "Muestras quitadas",
    "ronda-1": "Corregidas en la primera revisión",
    "armaduras-detectadas": "Armaduras corregidas en otros compases (no marcados por ti)",
    "r3-lectura": "Ronda 3: notas mal leídas (figura, altura, alteración, grupos)",
    "r3-numeros": "Ronda 3: número de grupo sobre figuras distintas",
    "r3-adorno-dos-manos": "Ronda 3: notas de adorno entre las dos manos",
    "r3-adorno-dibujo": "Ronda 3: dibujo de las notas de adorno (espacio, ledgers, palos)",
    "r3-alineacion": "Ronda 3: notas muy cerca pero no alineadas",
    "r3-silencios": "Ronda 3: silencios en las dos manos (más espacio)",
    "r3-lineas-gruesas": "Ronda 3: líneas gruesas que cortan notas",
    "r3-pentagrama-extra": "Ronda 3: el cuarto pentagrama",
    "r3-quitar": "Ronda 3: muestras quitadas",
}
STATUS_LABEL = {
    "sin-revisar": "sin revisar",
    "bien": "bien",
    "mal": "mal",
    "cambiado": "cambiado desde la revisión",
}
STATUS_FILTER = [("", "todas"), ("sin-revisar", "sin revisar"), ("bien", "bien"), ("mal", "mal"),
                 ("cambiado", "cambiadas")]
LEVEL = {"error": "error", "warning": "aviso", "info": "nota"}
SIGNS_LINE = (
    "El dibujo escribe la alteración de cada nota fuera de la armadura todas las veces: puede tener más o menos "
    "alteraciones que la partitura. Compara notas, lugares, figuras, grupos y marcas, no el número de alteraciones."
)
esc = html.escape


@dataclass
class Row:
    """A sample with its current state."""

    sample: Sample
    ds: Dataset
    crop: dict | None
    ann: str | None
    sha: str | None
    review: dict | None
    status: str
    split: str


class App:
    def __init__(self, datasets: list[Dataset], reviews: Path, cache: Path, backup: Path | None = None):
        self.datasets = datasets
        self.by_name = {d.name: d for d in datasets}
        self.reviews = Reviews(reviews, backup)
        self.drawer = Drawer(cache)
        self.sizes: dict[tuple[str, int], tuple[int, int]] = {}
        self.errores_csv = ERRORES_CSV
        self.errores_before = ERRORES_BEFORE
        self._errores: tuple[int, list[dict]] = (-1, [])

    # --- the data ---

    def errores(self) -> list[dict]:
        """The rows of review2.csv (crop, group, time, note), read again when the file changes."""
        key = data.mtime(self.errores_csv)
        if key != self._errores[0]:
            out: list[dict] = []
            if key:
                with self.errores_csv.open(encoding="utf-8", newline="") as f:
                    out = [r for r in csv.DictReader(f) if (r.get("crop") or "").strip() and r.get("group")]
            self._errores = (key, out)
        return self._errores[1]

    def rows(self, ds_name: str = "", split: str = "") -> tuple[list[Row], list[str]]:
        onto = data.ontology()
        latest = self.reviews.latest()
        rows, warnings = [], []
        if onto.error:
            warnings.append(f"ontology.yaml: {onto.error}")
        for ds in self.datasets:
            if ds_name and ds.name != ds_name:
                continue
            loaded = ds.load(onto.aliases)
            warnings += loaded.warnings
            for s in loaded.samples:
                ann = ds.ann(s.crop)
                sha = data.sha1(ann) if ann is not None else None
                review = latest.get((ds.name, s.id))
                row = Row(s, ds, loaded.crops.get(s.crop), ann, sha, review, data.status(review, sha),
                          ds.split(s.crop))
                if split and row.split != split:
                    continue
                rows.append(row)
        return rows, warnings

    def splits(self) -> list[str]:
        onto = data.ontology()
        out: set[str] = set()
        for ds in self.datasets:
            loaded = ds.load(onto.aliases)
            if loaded.splits is not None:
                out |= set(loaded.splits.values())
                if any(s.crop not in loaded.splits for s in loaded.samples):
                    out.add("sin split")
        return sorted(out)

    def order(self, rows: list[Row]) -> list[tuple[str, list[tuple[str, dict | None]]]]:
        """The sections and subsections in the ontology's order, then those of the samples not in it."""
        onto = data.ontology()
        sections: dict[str, dict[str, dict | None]] = {
            s: {k: v for k, v in subs.items()} for s, subs in onto.sections.items()
        }
        for r in rows:
            sections.setdefault(r.sample.section, {}).setdefault(r.sample.subsection, None)
        return [(s, list(subs.items())) for s, subs in sections.items()]

    def image_size(self, path: Path) -> tuple[int, int] | None:
        key = (str(path), data.mtime(path))
        if not key[1]:
            return None
        if key not in self.sizes:
            with Image.open(path) as im:
                self.sizes[key] = im.size
        return self.sizes[key]

    def image_path(self, ds: Dataset, name: str) -> Path:
        path = (ds.images / name).resolve()
        if ds.images.resolve() not in path.parents:
            raise HTTPException(404)
        return path


# --- small pieces of HTML -----------------------------------------------------------------------------------------


def query(ds: str, estado: str, split: str, **change: str) -> str:
    params = {"ds": ds, "estado": estado, "split": split, **change}
    q = urlencode({k: v for k, v in params.items() if v})
    return f"?{q}" if q else ""


def page(title: str, body: str) -> HTMLResponse:
    return HTMLResponse(
        '<!doctype html><html lang="es"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{esc(title)}</title><link rel="stylesheet" href="/static/review.css"></head>'
        f'<body>{body}<div id="zoom" hidden></div><script src="/static/review.js"></script></body></html>'
    )


def segmented(label: str, name: str, options: list[tuple[str, str]], current: str, link) -> str:
    items = "".join(
        f'<a href="{esc(link(value))}"{" aria-current=true" if value == current else ""}>{esc(text)}</a>'
        for value, text in options
    )
    return f'<div class="seg" role="group" aria-label="{esc(label)}"><span>{esc(label)}</span>{items}</div>'


def filters(app: App, ds: str, estado: str, split: str, base: str) -> str:
    parts = []
    if len(app.datasets) > 1:
        opts = [("", "todos")] + [(d.name, d.name) for d in app.datasets]
        parts.append(segmented("Dataset", "ds", opts, ds, lambda v: base + query(v, estado, split)))
    parts.append(segmented("Estado", "estado", STATUS_FILTER, estado,
                           lambda v: base + query(ds, v, split)))
    splits = app.splits()
    if splits:
        opts = [("", "todos")] + [(s, s) for s in splits]
        parts.append(segmented("Split", "split", opts, split, lambda v: base + query(ds, estado, v)))
    return f'<nav class="filters">{"".join(parts)}</nav>'


def counts(rows: list[Row]) -> dict[str, int]:
    c = {"muestras": len(rows), "revisadas": 0, "mal": 0, "cambiado": 0}
    for r in rows:
        if r.status in ("bien", "mal"):
            c["revisadas"] += 1
        if r.status == "mal":
            c["mal"] += 1
        if r.status == "cambiado":
            c["cambiado"] += 1
    return c


def totals_line(c: dict[str, int]) -> str:
    parts = [f'{c["muestras"]} muestras', f'{c["revisadas"]} revisadas', f'{c["mal"]} mal']
    if c["cambiado"]:
        parts.append(f'{c["cambiado"]} cambiadas desde la revisión')
    return " · ".join(parts)


def page_count(rows: list[Row]) -> str:
    done = sum(r.status in ("bien", "mal", "cambiado") for r in rows)
    return f'<p class="pagecount" id="pagecount">En esta página: {done} revisados de {len(rows)}</p>'


def sub_url(section: str, sub: str) -> str:
    return f"/s/{quote(section, safe='')}/{quote(sub, safe='')}"


def warnings_html(warnings: list[str]) -> str:
    if not warnings:
        return ""
    items = "".join(f"<li>{esc(w)}</li>" for w in warnings[:20])
    more = f"<li>y {len(warnings) - 20} más</li>" if len(warnings) > 20 else ""
    return f'<details class="warnings"><summary>{len(warnings)} líneas del dataset con problemas</summary>' \
           f"<ul>{items}{more}</ul></details>"


PER_PAGE = 40


@dataclass
class CropGroup:
    """A crop with all its samples: one card, one verdict for all of them."""

    row: Row  # the first sample's row, with the state of the whole crop
    samples: list[Row]
    reason: str = ""


def crop_status(rows: list[Row]) -> str:
    """``sin-revisar`` if no sample has a verdict, ``mal`` if any is mal, ``cambiado`` if any is, else ``bien``."""
    sts = [r.status for r in rows if r.review is not None]
    if not sts:
        return "sin-revisar"
    for st in ("mal", "cambiado"):
        if st in sts:
            return st
    return "bien"


def fresh_group(grp: "CropGroup", since: str) -> "CropGroup":
    """The crop's group with only the verdicts given at or after ``since`` (a review round that starts again, e.g.
    the audit of Phase 3.1: earlier "bien" verdicts of the same crops are not shown as this round's)."""
    samples = []
    for r in grp.samples:
        rev = r.review if r.review and str(r.review.get("time", ""))[:16] >= since[:16] else None
        samples.append(replace(r, review=rev, status=data.status(rev, r.sha)))
    row = replace(grp.row, review=latest_review(samples), status=crop_status(samples))
    return CropGroup(row, samples, grp.reason)


def latest_review(rows: list[Row]) -> dict | None:
    reviews = [r.review for r in rows if r.review]
    return max(reviews, key=lambda o: str(o.get("time", "")), default=None)


def review_first(ds: Dataset) -> dict[str, str]:
    """``<dataset folder>/review-first.txt``: a crop id per line, optionally a tab and a short reason."""
    try:
        text = (ds.folder / "review-first.txt").read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    out: dict[str, str] = {}
    for line in text.splitlines():
        crop, _, reason = line.partition("\t")
        if crop.strip() and not crop.lstrip().startswith("#"):
            out.setdefault(crop.strip(), reason.strip())
    return out


def crop_groups(app: App, rows: list[Row]) -> list[CropGroup]:
    """The crops of the rows (by the state of the whole crop): those of review-first.txt first, in its order."""
    by_crop: dict[tuple[str, str], list[Row]] = {}
    for r in rows:
        by_crop.setdefault((r.ds.name, r.sample.crop), []).append(r)
    first = {d.name: list(review_first(d).items()) for d in app.datasets}
    position = {(name, crop): (i, reason) for name, items in first.items() for i, (crop, reason) in enumerate(items)}
    order = {d.name: n for n, d in enumerate(app.datasets)}
    keys = sorted(by_crop, key=lambda k: (0, order[k[0]], position[k][0]) if k in position else (1, 0, 0))
    groups = []
    for k in keys:
        rs = by_crop[k]
        row = Row(rs[0].sample, rs[0].ds, rs[0].crop, rs[0].ann, rs[0].sha, latest_review(rs), crop_status(rs),
                  rs[0].split)
        groups.append(CropGroup(row, rs, position[k][1] if k in position else ""))
    return groups


def sibling_html(rows: list[Row], row: Row) -> str:
    """On a sample's card: the verdict of the crop's other samples (the latest one)."""
    other = latest_review([r for r in rows if r.sample.id != row.sample.id])
    if not other:
        return ""
    note = f" — {esc(other['note'])}" if other.get("note") else ""
    return f'<p class="sibling">compás revisado: {esc(str(other.get("verdict", "")))}{note}</p>'


def subs_html(group: CropGroup, q: str) -> str:
    items = "".join(
        f'<li><a href="{esc(sub_url(r.sample.section, r.sample.subsection) + q + "#" + quote(f"{r.ds.name}:{r.sample.id}"))}">'
        f'{esc(r.sample.section)}/{esc(r.sample.subsection)}</a></li>'
        for r in group.samples
    )
    return f'<ul class="subs">{items}</ul>'


def verdict_html(row: Row) -> str:
    r, st = row.review, row.status
    when, hhmm = "", ""
    if r:
        t = str(r.get("time", ""))
        m = re.match(r"\d{4}-(\d\d)-(\d\d)T(\d\d:\d\d)", t)
        when = f"{m[2]}/{m[1]} {m[3]}" if m else t
        hhmm = m[3] if m else t
    if st == "sin-revisar":
        head = '<span class="chip">sin revisar</span>'
    elif st == "cambiado":
        was = r.get("verdict", "") if r else ""
        head = (f'<span class="chip cambiado">cambiado desde la revisión</span> '
                f'<span class="when">era {esc(was)}, {esc(when)}</span>')
    else:
        head = (f'<span class="chip {st}">{esc(st)}</span> '
                f'<span class="saved" title="{esc(when)}">Guardado ✓ {esc(hhmm)}</span>')
    note = r.get("note", "") if r else ""
    note_html = f'<p class="note">{esc(note)}</p>' if note else ""
    return f'<div class="verdict-state">{head}{note_html}</div>'


def compases_text(c) -> str:
    if not isinstance(c, list) or not c:
        return ""
    if len(c) == 1:
        return f"compás {c[0]}"
    return f"compases {c[0]}–{c[-1]}"


def ann_html(text: str | None) -> str:
    if text is None:
        return '<p class="error-text">No hay anotación.</p>'
    lines = "".join(f"<span>{esc(line)}</span>" for line in text.rstrip("\n").split("\n"))
    return f'<details class="ann"><summary>Anotación</summary><pre>{lines}</pre></details>'


def problems_html(problems: list[dict]) -> str:
    if not problems:
        return ""

    def item(p: dict) -> str:
        line = f" · línea {p['line']}" if p.get("line") is not None else ""
        lvl = p.get("level", "")
        return (f'<li class="{esc(lvl)}"><b>{esc(LEVEL.get(lvl, lvl))}</b> {esc(p.get("kind", ""))}{line}: '
                f'{esc(p.get("message", ""))}</li>')

    errors = [p for p in problems if p.get("level") == "error"]
    others = [p for p in problems if p.get("level") != "error"]
    out = ""
    if errors:
        out += f'<ul class="problems">{"".join(item(p) for p in errors)}</ul>'
    if others and len(others) <= 3:
        out += f'<ul class="problems">{"".join(item(p) for p in others)}</ul>'
    elif others:
        out += (f'<details class="problems"><summary>{len(others)} avisos del dibujo</summary>'
                f'<ul class="problems">{"".join(item(p) for p in others)}</ul></details>')
    return out


def svg_size(svg: str) -> tuple[float, float] | None:
    head = svg[: svg.find(">") + 1]
    w = re.search(r'\bwidth="([\d.]+)"', head)
    h = re.search(r'\bheight="([\d.]+)"', head)
    return (float(w[1]), float(h[1])) if w and h else None


# --- the page of the errors of the review (/errores) --------------------------------------------------------------


def errores_state(app: App, item: dict, group: CropGroup | None) -> tuple[str, str]:
    """The badge of a crop of review2.csv: (class, text), plus the verdict given after the csv's time."""
    crop = item["crop"]
    hist = [o for o in app.reviews.history() if o.get("crop") == crop]
    mal = max((o for o in hist if o.get("verdict") == "mal"), key=lambda o: str(o.get("time", "")), default=None)
    sha = group.row.sha if group else None
    if group is None or sha is None or all(r.sample.extra.get("status") == "rejected" for r in group.samples):
        state = ("quitado", "quitado")
    elif mal is None:
        state = ("", "sin veredicto previo")
    elif mal.get("ann_sha1") != sha:
        state = ("corregido", "corregido")
    else:
        state = ("sin-cambios", "sin cambios")
    last = max(hist, key=lambda o: str(o.get("time", "")), default=None)
    again = ""
    # the csv's time is the verdict's own, cut to the minute (or just a date): compare by minutes
    since = (item.get("time", "") + "T00:00")[:16] if len(item.get("time", "")) == 10 else item.get("time", "")[:16]
    if last and str(last.get("time", ""))[:16] > since:
        again = f' <span class="chip {esc(last["verdict"])}">revisado de nuevo: {esc(last["verdict"])}</span>'
    return state[0], f'<span class="chip {state[0]}">{esc(state[1])}</span>{again}'


AUDIT_SVG = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase3.1/user-check2")


def audit_reading_html(crop: str) -> str:
    """The reading of the mixed reader with its differences from the truth (red critical, orange minor), when the truth
    audit of Phase 3.1 made one (``lab.truth_audit.directed_review``)."""
    if not (AUDIT_SVG / f"{crop}.svg").is_file():
        return ""
    return ('<div class="audit-reading"><h3>Lectura del lector (try 2): en rojo lo que no coincide con el truth, '
            'en naranja diferencias que no cambian lo que se toca</h3>'
            f'<img class="drawing zoomable" src="/audit-svg/{quote(crop)}.svg" alt="Lectura del lector" style="max-width:100%"></div>')


def before_html(app: App, group: str, crop: str, now: str | None) -> str:
    """A collapsed unified diff between the .ann before the fix (``<group>/before/<crop>.ann``) and the current one."""
    root = (ERRORES_BEFORE_R3 if group.startswith("r3-") else
            ERRORES_BEFORE_RELABEL if group == "relabel" else app.errores_before)
    path = root / group / "before" / f"{crop}.ann"
    try:
        old = path.read_text(encoding="utf-8")
    except (FileNotFoundError, NotADirectoryError):
        return ""
    diff = list(difflib.unified_diff(old.splitlines(), (now or "").splitlines(), "antes", "ahora", lineterm="", n=2))
    if not diff:
        body = "<p>Sin diferencias con la anotación actual.</p>"
    else:
        kind = {"+": "add", "-": "del", "@": "hunk"}
        body = "<pre>" + "".join(
            f'<span class="diff-{kind.get(line[:1], "ctx")}">{esc(line)}</span>' for line in diff) + "</pre>"
    return f'<details class="ann before"><summary>Anotación anterior</summary>{body}</details>'


# --- the app ------------------------------------------------------------------------------------------------------


def create(app_data: App) -> FastAPI:
    api = FastAPI(title="Revisión del dataset", docs_url=None, redoc_url=None, openapi_url=None)

    @api.get("/", response_class=HTMLResponse)
    def index(ds: str = "", estado: str = "", split: str = "") -> HTMLResponse:
        rows, warnings = app_data.rows(ds, split)
        by_sub: dict[tuple[str, str], list[Row]] = {}
        for r in rows:
            by_sub.setdefault((r.sample.section, r.sample.subsection), []).append(r)
        sections_html = []
        for section, subs in app_data.order(rows):
            trs = []
            sec_rows = []
            for sub, info in subs:
                rs = by_sub.get((section, sub), [])
                sec_rows += rs
                c = counts(rs)
                definition = (info or {}).get("def", "") if info is not None else ""
                tags = ""
                if info is None:
                    tags = ' <span class="tag warn">no está en la ontología</span>'
                elif info.get("rare"):
                    tags = ' <span class="tag">rara</span>'
                if rs:
                    name = f'<a href="{esc(sub_url(section, sub) + query(ds, estado, split))}">{esc(sub)}</a>'
                else:
                    name = f'<span class="empty">{esc(sub)}</span>'
                dash = "—"
                trs.append(
                    f'<tr{"" if rs else " class=empty-row"}><td class="sub">{name}{tags}'
                    f'{f"<div class=def>{esc(definition)}</div>" if definition else ""}</td>'
                    f'<td class="n">{c["muestras"]}</td>'
                    f'<td class="n">{c["revisadas"] if rs else dash}</td>'
                    f'<td class="n{" bad" if c["mal"] else ""}">{c["mal"] if rs else dash}</td>'
                    f'<td class="n">{c["cambiado"] if c["cambiado"] else (dash if not rs else "0")}</td></tr>'
                )
            sc = counts(sec_rows)
            sections_html.append(
                f'<section class="section"><h2>{esc(section)} <span class="count">{totals_line(sc)}</span></h2>'
                '<table><thead><tr><th>Subsección</th><th class="n">Muestras</th><th class="n">Revisadas</th>'
                '<th class="n">Mal</th><th class="n">Cambiadas</th></tr></thead>'
                f'<tbody>{"".join(trs)}</tbody></table></section>'
            )
        body = (
            f'<header class="top"><nav class="crumbs"><a href="/compases{query(ds, estado, split)}">'
            f'Revisar por compás</a> · <a href="/errores">Errores de la revisión</a></nav><h1>Revisión del dataset</h1><p class="totals">{totals_line(counts(rows))}</p>'
            f'</header>{filters(app_data, ds, estado, split, "/")}{warnings_html(warnings)}'
            + "".join(sections_html)
        )
        return page("Revisión del dataset", body)

    @api.get("/s/{section}/{sub}", response_class=HTMLResponse)
    def subsection(section: str, sub: str, ds: str = "", estado: str = "", split: str = "") -> HTMLResponse:
        rows, warnings = app_data.rows(ds, split)
        here = [r for r in rows if (r.sample.section, r.sample.subsection) == (section, sub)]
        shown = [r for r in here if not estado or r.status == estado]
        onto = data.ontology()
        info = onto.sections.get(section, {}).get(sub)
        # previous and next subsections that have samples under the filters
        order = [(s, k) for s, subs in app_data.order(rows) for k, _ in subs]
        has = {(r.sample.section, r.sample.subsection) for r in rows if not estado or r.status == estado}
        pos = order.index((section, sub)) if (section, sub) in order else -1
        prev = next((o for o in reversed(order[:pos]) if o in has), None) if pos >= 0 else None
        nxt = next((o for o in order[pos + 1:] if o in has), None) if pos >= 0 else None
        q = query(ds, estado, split)

        def link(o, text):
            if o is None:
                return f'<span class="off">{text}</span>'
            return f'<a href="{esc(sub_url(*o) + q)}" title="{esc(o[0] + " / " + o[1])}">{text}</a>'

        version = data.engine_version()
        by_crop: dict[tuple[str, str], list[Row]] = {}
        for r in rows:
            by_crop.setdefault((r.ds.name, r.sample.crop), []).append(r)
        cards = "".join(card(app_data, r, version, siblings=by_crop[(r.ds.name, r.sample.crop)]) for r in shown)
        if not here:
            cards = '<p class="empty-state">Esta subsección no tiene muestras con estos filtros.</p>'
        elif not shown:
            cards = (f'<p class="empty-state">Ninguna muestra «{esc(STATUS_LABEL.get(estado, estado))}» aquí. '
                     f'<a href="{esc(sub_url(section, sub) + query(ds, "", split))}">Ver todas</a></p>')
        definition = (info or {}).get("def", "")
        tag = ' <span class="tag warn">no está en la ontología</span>' if info is None else (
            ' <span class="tag">rara</span>' if info.get("rare") else "")
        body = (
            f'<header class="top"><nav class="crumbs"><a href="/{q}">Índice</a> · {link(prev, "← anterior")} · '
            f'{link(nxt, "siguiente →")}</nav>'
            f'<h1>{esc(section)} / {esc(sub)}{tag}</h1>'
            f'{f"<p class=def>{esc(definition)}</p>" if definition else ""}'
            f'<p class="totals">{totals_line(counts(here))}</p></header>'
            f'{filters(app_data, ds, estado, split, sub_url(section, sub))}'
            f'{page_count(shown)}<p class="hint">{esc(SIGNS_LINE)}</p>{cards}'
            f'<nav class="crumbs bottom"><a href="/{q}">Índice</a> · {link(prev, "← anterior")} · '
            f'{link(nxt, "siguiente →")}</nav>'
        )
        return page(f"{sub} · revisión", body)

    @api.get("/compases", response_class=HTMLResponse)
    def compases(ds: str = "", estado: str = "", split: str = "", p: int = 1) -> HTMLResponse:
        rows, warnings = app_data.rows(ds, split)
        groups = crop_groups(app_data, rows)
        shown = [g for g in groups if not estado or g.row.status == estado]
        pages = max(1, -(-len(shown) // PER_PAGE))
        p = min(max(p, 1), pages)
        q = query(ds, estado, split)
        sub_q = query(ds, "", split)

        def nav(label: str) -> str:
            prev = f'<a href="{esc("/compases" + query(ds, estado, split, p=str(p - 1) if p > 2 else ""))}">← anterior</a>' \
                if p > 1 else '<span class="off">← anterior</span>'
            nxt = f'<a href="{esc("/compases" + query(ds, estado, split, p=str(p + 1)))}">siguiente →</a>' \
                if p < pages else '<span class="off">siguiente →</span>'
            return f'<nav class="crumbs{label}"><a href="/{q}">Índice</a> · {prev} · página {p} de {pages} · {nxt}</nav>'

        version = data.engine_version()
        page_groups = shown[(p - 1) * PER_PAGE: p * PER_PAGE]
        cards = "".join(card(app_data, g.row, version, group=g, sub_q=sub_q) for g in page_groups)
        rest_button = ('<p class="rest"><button type="button" id="bien-rest">'
                       'Marcar como bien los no revisados de esta página</button></p>')
        if not shown:
            cards = '<p class="empty-state">Ningún compás con estos filtros.</p>'
        c = {"n": len(groups), "rev": sum(g.row.status != "sin-revisar" for g in groups),
             "mal": sum(g.row.status == "mal" for g in groups)}
        body = (
            f'<header class="top">{nav("")}<h1>Revisar por compás</h1>'
            f'<p class="totals">{c["n"]} compases · {c["rev"]} revisados · {c["mal"]} mal</p></header>'
            f'{filters(app_data, ds, estado, split, "/compases")}{warnings_html(warnings)}'
            f'{page_count([g.row for g in page_groups])}<p class="hint">{esc(SIGNS_LINE)}</p>{cards}'
            f'{rest_button if page_groups else ""}{nav(" bottom")}'
        )
        return page("Revisar por compás", body)

    @api.get("/audit-svg/{name}")
    def audit_svg(name: str):
        path = AUDIT_SVG / name
        if not name.endswith(".svg") or "/" in name or not path.is_file():
            return Response("no hay dibujo", status_code=404, media_type="text/plain")
        return Response(path.read_text(encoding="utf-8"), media_type="image/svg+xml")

    @api.get("/errores", response_class=HTMLResponse)
    def errores(g: str = "") -> HTMLResponse:
        items = app_data.errores()
        rows, warnings = app_data.rows()
        groups = {(k.row.ds.name, k.row.sample.crop): k for k in crop_groups(app_data, rows)}
        by_crop = {k.row.sample.crop: k for k in groups.values()}
        names = [k for k in ERRORES_GROUPS if any(i["group"] == k for i in items)]
        names += sorted({i["group"] for i in items} - set(ERRORES_GROUPS))
        links = " · ".join(
            f'<a href="?g={esc(quote(n))}"{" aria-current=true" if n == g else ""}>'
            f'{esc(ERRORES_GROUPS.get(n, n))} ({sum(i["group"] == n for i in items)})</a>' for n in names)
        if g:
            links = f'<a href="/errores">todos</a> · {links}'
        version = data.engine_version()
        sections = []
        for n in names:
            if g and n != g:
                continue
            cards = []
            for item in (i for i in items if i["group"] == n):
                grp = by_crop.get(item["crop"])
                if grp is not None and len(item.get("time", "")) > 10:  # a full time: a new round, earlier verdicts hidden
                    grp = fresh_group(grp, item["time"])
                cls, badge = errores_state(app_data, item, grp)
                note = item.get("note") or ""
                head = (f'<div class="errhead"><p class="sid">{esc(item["crop"])}</p> {badge}'
                        f'<div class="note"><b>{"Qué mirar" if n.startswith("auditoria-") else "Tu nota"}</b><br>{esc(note) if note else "(sin nota)"}</div></div>')
                if grp is None:
                    cards.append(f'<div class="errcrop">{head}<p class="error-text">'
                                 'Este crop ya no está en el dataset.</p></div>')
                    continue
                before = before_html(app_data, n, item["crop"], grp.row.ann) + audit_reading_html(item["crop"])
                cards.append(f'<div class="errcrop" data-badge="{esc(cls)}">{head}'
                             f'{card(app_data, grp.row, version, group=grp)}{before}</div>')
            sections.append(f'<section class="errgroup" id="{esc(n)}"><h2>{esc(ERRORES_GROUPS.get(n, n))} '
                            f'<span class="count">{len(cards)} crops</span></h2>{"".join(cards)}</section>')
        body = (
            '<header class="top"><nav class="crumbs"><a href="/">Índice</a> · <a href="/compases">Revisar por compás</a>'
            f'</nav><h1>Errores de la revisión</h1><p class="totals">{len(items)} crops · {links}</p></header>'
            f'{warnings_html(warnings)}<p class="hint">{esc(SIGNS_LINE)}</p>'
            + ("".join(sections) or '<p class="empty-state">Ningún crop en review2.csv.</p>')
        )
        return page("Errores de la revisión", body)

    @api.get("/piloto", response_class=HTMLResponse)
    def piloto() -> HTMLResponse:
        import json as _json

        version = data.engine_version()
        try:
            verdicts = _json.loads((PILOTO / "verdicts.json").read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            verdicts = {}
        ds = app_data.by_name.get("dataset")
        cards = []
        lines = (PILOTO / "crops.txt").read_text(encoding="utf-8").splitlines() if (PILOTO / "crops.txt").exists() else []
        for line in lines:
            parts = line.split("\t")
            if len(parts) < 3:
                continue
            crop, label = parts[0], parts[2]
            v = verdicts.get(crop, {})
            img = app_data.image_path(ds, f"{crop}.png") if ds else None
            size = app_data.image_size(img) if img else None
            space = app_data.drawer.space(img, version) if size else None
            head = (f'<div class="errhead"><p class="sid">{esc(crop)}</p> <span class="chip">{esc(label)}</span>'
                    + (f'<div class="note"><b>Supervisor (Opus 5.5)</b><br>{esc(v.get("nota", ""))}</div>' if v.get("nota") else "")
                    + "</div>")
            body = ""
            if size:
                body += (f'<img class="crop zoomable" src="/img/dataset/{quote(crop)}.png" alt="Crop" '
                         f'width="{size[0]}" height="{size[1]}" style="max-width:100%">')
            for which, title in PILOTO_READ.items():
                ann = Path("ocr/dataset/samples/ann") / f"{crop}.ann" if which == "truth" else PILOTO / "read" / which / f"{crop}.ann"
                if not ann.exists():
                    body += f'<h3>{esc(title)}</h3><p class="error-text">Todavía no hay lectura.</p>'
                    continue
                text = ann.read_text(encoding="utf-8")
                drawn = app_data.drawer.draw(text, version)
                vv = v.get(which, {})
                chip = (f' <span class="chip {esc(vv.get("verdict", ""))}">{esc(vv.get("verdict", ""))}</span>'
                        if vv.get("verdict") else "")
                errs = "".join(f"<li>{esc(e)}</li>" for e in vv.get("errores", []))
                body += f'<h3>{esc(title)}{chip}</h3>' + (f"<ul>{errs}</ul>" if errs else "")
                if drawn and drawn.get("svg"):
                    svg = svg_size(drawn["svg"])
                    factor = (space or 20.0) / float(drawn.get("px_per_space") or 10.0)
                    w = svg[0] * factor if svg else 0
                    src = f"/piloto/draw/{quote(crop)}/{which}.svg?v={version}-{abs(hash(text)) % 10**8}"
                    body += (f'<img class="drawing zoomable" src="{esc(src)}" alt="Dibujo" width="{w:.0f}" '
                             f'height="{(svg[1] if svg else 0) * factor:.0f}" style="max-width:100%">')
                elif drawn and drawn.get("error"):
                    body += f'<p class="error-text">El dibujo falló: {esc(drawn["error"])}</p>'
                body += f'<details class="ann"><summary>Anotación</summary><pre>{esc(text)}</pre></details>'
            cards.append(f'<div class="errcrop">{head}{body}</div>')
        intro = esc(verdicts.get("_resumen", "Cinco compases no revisados, de alto riesgo. Cada uno con dos lecturas de "
                                 "Sonnet 5.5 con el prompt nuevo, comparadas con la partitura por Opus 5.5."))
        page_body = ('<header class="top"><nav class="crumbs"><a href="/">Índice</a> · <a href="/errores">Errores de la revisión</a>'
                     f'</nav><h1>Piloto: Sonnet 5.5 con el prompt nuevo</h1><p class="totals">{intro}</p></header>'
                     f'<p class="hint">{esc(SIGNS_LINE)}</p>' + "".join(cards))
        return page("Piloto Sonnet", page_body)

    @api.get("/piloto/draw/{crop}/{which}.svg")
    def piloto_drawing(crop: str, which: str) -> Response:
        if which not in PILOTO_READ or "/" in crop or ".." in crop:
            raise HTTPException(404)
        ann = Path("ocr/dataset/samples/ann") / f"{crop}.ann" if which == "truth" else PILOTO / "read" / which / f"{crop}.ann"
        if not ann.exists():
            raise HTTPException(404)
        drawn = app_data.drawer.draw(ann.read_text(encoding="utf-8"), data.engine_version())
        if not drawn or not drawn.get("svg"):
            raise HTTPException(404)
        return Response(drawn["svg"], media_type="image/svg+xml")

    @api.get("/img/{ds}/{name:path}")
    def image(ds: str, name: str) -> FileResponse:
        d = app_data.by_name.get(ds)
        if d is None:
            raise HTTPException(404)
        path = app_data.image_path(d, name)
        if not path.is_file():
            raise HTTPException(404)
        return FileResponse(path)

    @api.get("/draw/{ds}/{crop}.svg")
    def drawing(ds: str, crop: str) -> Response:
        d = app_data.by_name.get(ds)
        ann = d.ann(crop) if d else None
        if ann is None:
            raise HTTPException(404)
        ans = app_data.drawer.draw(ann)
        if not ans.get("svg"):
            raise HTTPException(404, ans.get("error") or "sin dibujo")
        return Response(ans["svg"], media_type="image/svg+xml",
                        headers={"Cache-Control": "public, max-age=31536000, immutable"})

    @api.post("/api/verdict")
    async def verdict(request: Request) -> JSONResponse:
        body = await request.json()
        ds_name, sample_id = str(body.get("dataset", "")), str(body.get("sample", ""))
        v, note = str(body.get("verdict", "")), str(body.get("note", "")).strip()
        if v not in ("bien", "mal"):
            raise HTTPException(400, "verdict: bien o mal")
        rows, _ = app_data.rows(ds_name)
        row = next((r for r in rows if r.ds.name == ds_name and r.sample.id == sample_id), None)
        if row is None:
            raise HTTPException(404, "no existe esa muestra")
        seen_sha = str(body.get("ann_sha1") or row.sha or "")
        review = app_data.reviews.add(ds_name, sample_id, row.sample.crop, seen_sha, v, note)
        row.review, row.status = review, data.status(review, row.sha)
        return JSONResponse({"status": row.status, "html": verdict_html(row)})

    @api.post("/api/verdict-crop")
    async def verdict_crop(request: Request) -> JSONResponse:
        body = await request.json()
        ds_name, crop = str(body.get("dataset", "")), str(body.get("crop", ""))
        v, note = str(body.get("verdict", "")), str(body.get("note", "")).strip()
        if v not in ("bien", "mal"):
            raise HTTPException(400, "verdict: bien o mal")
        rows, _ = app_data.rows(ds_name)
        mine = [r for r in rows if r.ds.name == ds_name and r.sample.crop == crop]
        if not mine:
            raise HTTPException(404, "no existe ese compás")
        seen_sha = str(body.get("ann_sha1") or mine[0].sha or "")
        for r in mine:
            r.review = app_data.reviews.add(ds_name, r.sample.id, crop, seen_sha, v, note)
            r.status = data.status(r.review, r.sha)
        row = Row(mine[0].sample, mine[0].ds, mine[0].crop, mine[0].ann, mine[0].sha, latest_review(mine),
                  crop_status(mine), mine[0].split)
        return JSONResponse({"status": row.status, "html": verdict_html(row)})

    @api.get("/api/reviews")
    def reviews_json(dataset: str = "") -> JSONResponse:
        out = [o for (d, _), o in app_data.reviews.latest().items() if not dataset or d == dataset]
        return JSONResponse(sorted(out, key=lambda o: str(o.get("time", ""))))

    @api.get("/static/{name}")
    def static(name: str) -> FileResponse:
        path = STATIC / name
        if path.parent != STATIC or not path.is_file():
            raise HTTPException(404)
        return FileResponse(path, headers={"Cache-Control": "no-cache"})

    return api


def card(app: App, row: Row, version: str, group: CropGroup | None = None, sub_q: str = "",
         siblings: list[Row] | None = None) -> str:
    s, ds, crop = row.sample, row.ds, row.crop or {}
    ident = f"{ds.name}:{s.crop if group else s.id}"
    # the crop and the drawing, at one staff space
    crop_img = ""
    crop_path = app.image_path(ds, str(crop.get("image", ""))) if crop.get("image") else None
    crop_size = app.image_size(crop_path) if crop_path else None
    drawn = app.drawer.draw(row.ann, version) if row.ann is not None else None
    drawing_html = ""
    if drawn is None:
        drawing_html = '<p class="error-text">Sin dibujo: no hay anotación.</p>'
    elif drawn.get("error"):
        drawing_html = f'<p class="error-text">El dibujo falló: {esc(drawn["error"])}</p>'
    svg = svg_size(drawn["svg"]) if drawn and drawn.get("svg") else None
    space = app.drawer.space(crop_path, version) if crop_path and crop_size else None
    factor = (space or 20.0) / float((drawn or {}).get("px_per_space") or 10.0)
    cw = crop_size[0] if crop_size else 0
    dw = svg[0] * factor if svg else 0
    full = max(cw, dw, 1)
    if crop_size:
        src = f"/img/{quote(ds.name)}/{quote(str(crop['image']))}"
        crop_img = (f'<img class="crop zoomable" src="{esc(src)}" alt="Crop {esc(s.crop)}" '
                    f'width="{crop_size[0]}" height="{crop_size[1]}" style="width:{cw / full * 100:.2f}%">')
    elif crop.get("image"):
        crop_img = f'<p class="error-text">No está la imagen {esc(str(crop["image"]))}.</p>'
    else:
        crop_img = f'<p class="error-text">No hay crop {esc(s.crop)} en crops.jsonl.</p>'
    if svg:
        src = f"/draw/{quote(ds.name)}/{quote(s.crop)}.svg?v={version}-{(row.sha or '')[:10]}"
        drawing_html = (f'<img class="drawing zoomable" src="{esc(src)}" alt="Dibujo de la anotación" '
                        f'width="{dw:.0f}" height="{svg[1] * factor:.0f}" style="width:{dw / full * 100:.2f}%">')
    problems = problems_html((drawn or {}).get("problems", []))
    # the context
    linea = ""
    if crop.get("linea_image"):
        src = f"/img/{quote(ds.name)}/{quote(str(crop['linea_image']))}"
        size = app.image_size(app.image_path(ds, str(crop["linea_image"])))
        if size:
            linea = (f'<img class="linea zoomable" src="{esc(src)}" alt="Línea completa" '
                     f'width="{size[0]}" height="{size[1]}">')
    meta = [esc(str(crop.get("pdf", "")))]
    if crop.get("page") is not None:
        meta.append(f"p. {esc(str(crop['page']))}")
    if crop.get("linea") is not None:
        meta.append(f"línea {esc(str(crop['linea']))}")
    if compases_text(crop.get("compases")):
        meta.append(compases_text(crop.get("compases")))
    tags = []
    if len(app.datasets) > 1:
        tags.append(f'<span class="tag">{esc(ds.name)}</span>')
    if row.split:
        tags.append(f'<span class="tag">{esc(row.split if row.split == "sin split" else "split " + row.split)}</span>')
    if crop.get("synthetic"):
        tags.append('<span class="tag">sintético</span>')
    if s.extra.get("status"):
        tags.append(f'<span class="tag">{esc(str(s.extra["status"]))}</span>')
    note = (row.review or {}).get("note", "")
    return (
        f'<article class="card" id="{esc(ident)}" data-ds="{esc(ds.name)}" data-sample="{esc("" if group else s.id)}" data-crop="{esc(s.crop if group else "")}" '
        f'data-sha="{esc(row.sha or "")}" data-status="{esc(row.status)}">'
        f'<div class="pair"{f' style="max-width:{full:.0f}px"' if full > 200 else ""}>'
        f'<div class="label">Partitura</div>{crop_img}'
        f'<div class="label">Dibujo de la anotación</div>{drawing_html}{problems}</div>'
        f'<aside class="side">'
        f'<div class="verdict">{verdict_html(row)}'
        f'<div class="buttons"><button type="button" class="bien"'
        f'{" aria-pressed=true" if row.status == "bien" else ""}>Bien</button>'
        f'<button type="button" class="mal"{" aria-pressed=true" if row.status == "mal" else ""}>Mal</button></div>'
        f'<form class="mal-form" hidden><label>Qué está mal<textarea rows="3">{esc(note)}</textarea></label>'
        f'<div class="buttons"><button type="submit" class="save">Guardar mal</button>'
        f'<button type="button" class="cancel">Cancelar</button></div></form>'
        f'<p class="msg" role="status"></p>{sibling_html(siblings, row) if siblings else ""}</div>'
        f'<p class="sid" title="{esc(s.crop if group else s.id)}">{esc(s.crop)}</p>'
        f'{f'<p class="reason">{esc(group.reason)}</p>' if group and group.reason else ""}'
        f'{subs_html(group, sub_q) if group else ""}'
        f'<p class="meta">{" · ".join(m for m in meta if m)} {"".join(tags)}</p>'
        f'<p class="shows">{esc(s.shows)}</p>'
        f'{linea}{ann_html(row.ann)}</aside></article>'
    )
