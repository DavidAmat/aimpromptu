"""G4 of Phase 3B.3.5: the page the user judges, the final result of the new OCR on a set of crops.

Run from ``aitu-backend``::

    PYTHONPATH=ocr python -m lab.granular.full.g4 --readings <dir of <crop>.ann> [--crops <file, one id per line>] \\
        --out /mnt/ssd2/aimpromptu/ocr/runs/<name>/g4 --title "<text>"

Static files into ``--out``: ``index.html``, ``svg/<crop>.svg`` (the diff drawing of the reading), ``data.json``
(the numbers and the differences of every crop). Served through the gallery as
``http://192.168.0.112:8099/08/runs/<name>/g4/index.html`` (the crop images are linked, not copied).

The grid: 3 columns, frames of one size, the crop and the diff drawing of its reading, one line with the critical
(red) and minor (orange) differences; crops with critical differences first (most first), then those with only minor
ones, then the right ones. A click opens a dialog with the línea, the crop, the drawing, the differences in words
(the helpers of ``lab.bench``) and the lines of the truth and the reading that differ.

Marking: served by ``lab.granular.full.g4_server`` (port 8104) the page shows, under each frame and in the dialog, the
buttons "mal" (red border: the reading has an error the page did not mark, or a red mark is not a real error) and
"comentario" (a text, saved on blur or Enter); every change is saved at once through ``POST mark``. The controls show
only when ``GET marks`` answers, so the static page on 8099 stays as it was. The crop images load from
``window.G4_IMAGES`` (set by the server) or else from the relative path of ``data.json``.

Spacing options (3B.4.6; both off by default: without them the three files are written byte for byte as before):

* ``--layout``: every reading is drawn at the original's relative x (``diff_drawing.diff(comparison, layout=...)``, the layout =
  ``lab.granular.fix.spacing.layout.load(<readings>/<crop>.ann)``, built from ``<crop>.boxes.json``; a crop with none is drawn as
  before and the card says so) and the line of numbers of the card adds the position error of the drawing (mean / max, staff
  spaces, ``fix.spacing.measure.positions`` + ``crop_stats``).
* ``--original-above`` (implies ``--layout``): the grid and the dialog show, in one pane, the crop image ABOVE the drawing at one
  scale (one staff space is as wide on screen in both: the image has 24 px a staff space, the SVG 10) and the image shifted
  sideways so that its first column of heads stands exactly over the first column of the drawing (``anchor``, ``svg_x``), with
  one faint vertical tick between the two at that x.

Tags (3B.4.7, off by default; without ``--tags`` the three files are written byte for byte as before): ``--tags FILE`` = ``{"intro": "<one line>", "labels": [["key", "label in Spanish"], ...],
"crops": {"<crop>": ["key", ...]}}``; every crop item gets ``tags`` (the keys), the header an intro line and one filter button per label (with the number of crops), every card and the dialog the labels as small chips.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import sys
from pathlib import Path

from aitu_ocr.diff_drawing import diff, draw, drawing_error
from aitu_ocr.drawing import PX_PER_SPACE
from aitu_ocr.metrics import ACCURACY, CRITICAL, INTRA, NOTAS, aggregate, compare
from lab.bench import SEVERITY_ES, _bad_lines, _items_es, _pre

OCR_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_TRUTHS = OCR_ROOT / "dataset" / "samples" / "ann"
DEFAULT_IMAGES = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")


#: The engine's margin (staff spaces) in front of its x: the SVG's x of an engine x is ``x + ENGINE_MARGIN``
#: (``aitu_backend.sheet.engrave.svg.to_svg`` adds ``eng.margin``, 3.0 in ``frames.draw``, to every x).
ENGINE_MARGIN = 3.0
#: Staff spaces between the image of the original and the drawing in the stacked view.
STACK_GAP = 2.5
CROP_SPACE = 24.0  # the crop images have 24 px a staff space (``layout["space"]``)


def svg_x(x_engine: float, margin: float = ENGINE_MARGIN) -> float:
    """The x (staff spaces from the left edge of the SVG) of an x of the engine's coordinates; on screen, ``PX_PER_SPACE`` px each."""
    return x_engine + margin


def anchor(drawing, layout: dict) -> tuple[float, float] | None:
    """(x of the original's first column of heads in the crop image, x of the drawing's same column in the engine's coordinates),
    both in staff spaces; None when the layout has no column with an x or the drawing has no places.
    The first column = the first of ``layout["columns"]`` with an ``x`` (its centre, crop px / ``space``). Its frame in the drawing
    is the one whose place (``Drawing.places[0]``, the left edge of a head) lies at that x; the drawn x = the median of its heads
    (``Drawing.heads``) within half a staff space of where the place puts them (the engine adds one lead, the median over the frames of
    drawn x - place, to every place)."""
    from aitu_backend.sheet.engrave import layout as L

    cols = [c for c in layout.get("columns", []) if c.get("x") is not None]
    if not cols or drawing.places is None or not drawing.places[0]:
        return None
    x_orig = cols[0]["x"] / float(layout.get("space", CROP_SPACE))
    # the engine puts the places after its own lead (clef, signs): the drawn x of a place = the place + one offset
    by_frame: dict[int, list[float]] = {}
    for (f, _, _), v in (drawing.heads or {}).items():
        by_frame.setdefault(f, []).extend(v)
    med = lambda v: sorted(v)[len(v) // 2] if len(v) % 2 else (sorted(v)[len(v) // 2 - 1] + sorted(v)[len(v) // 2]) / 2
    centres = {f: v + L.HEAD_W / 2 for f, v in drawing.places[0].items()}
    offs = [med(by_frame[f]) - c for f, c in centres.items() if f in by_frame]
    off = med(offs) if offs else 0.0
    frame = min(centres, key=lambda f: (abs(centres[f] - x_orig), f))
    if abs(centres[frame] - x_orig) > 0.5:
        return None
    near = [x for x in by_frame.get(frame, []) if abs(x - centres[frame] - off) <= 0.5]
    return x_orig, med(near) if near else centres[frame] + off


def stack_box(svg_text: str, img_size: tuple[int, int], anch: tuple[float, float]) -> dict:
    """The stacked view of one crop, all in staff spaces: ``W``, ``H`` of the stage; ``img`` and ``svg`` = [left, top, width, height]
    (the image above, the drawing below, the image shifted so that ``anch`` coincide); ``tick`` = [x, top, height]."""
    import re

    m = re.match(r'<svg[^>]*\swidth="([-0-9.eE+]+)"[^>]*\sheight="([-0-9.eE+]+)"', svg_text)
    sw, sh = float(m.group(1)) / PX_PER_SPACE, float(m.group(2)) / PX_PER_SPACE
    iw, ih = img_size[0] / CROP_SPACE, img_size[1] / CROP_SPACE
    x_orig, x_draw = anch
    shift = svg_x(x_draw) - x_orig  # left edge of the image minus left edge of the drawing
    base = min(0.0, shift)
    il, sl = shift - base, 0.0 if base == 0 else -base
    top = ih + STACK_GAP
    r = lambda v: round(v, 4)
    return {
        "W": r(max(il + iw, sl + sw)), "H": r(top + sh),
        "img": [r(il), 0.0, r(iw), r(ih)], "svg": [r(sl), r(top), r(sw), r(sh)],
        "tick": [r(sl + svg_x(x_draw)), r(ih + 0.2), r(STACK_GAP - 0.4)],
    }


GRUPO_ROW = "el grupo de la unidad "
COLLAPSE_AT = 3  # minor rows of one kind from this count on are one line


def collapse_minor(items: list[list]) -> list[list]:
    """The user's gate G7: few minor rows. The minor rows of one kind (a note's minor field such as `tamaño`, or the
    grupo rows of the units) become one line when there are COLLAPSE_AT or more; the critical rows stay one a line,
    first. `items` is ``[[is_critical, text], ...]``."""
    crit = [it for it in items if it[0]]
    kinds: dict[str, list[str]] = {}
    order: list[str] = []
    for is_crit, text in items:
        if is_crit:
            continue
        if text.startswith(GRUPO_ROW):
            k = "grupo"
        elif " tiene mal: " in text and text.startswith("la nota "):
            k = "nota:" + text.split(" tiene mal: ", 1)[1]
        else:
            k = "otro:" + text
        if k not in kinds:
            kinds[k] = []
            order.append(k)
        kinds[k].append(text)
    out = list(crit)
    for k in order:
        rows = kinds[k]
        if len(rows) < COLLAPSE_AT or k.startswith("otro:"):
            out += [[False, t] for t in rows]
        elif k == "grupo":
            out.append([False, f"{len(rows)} unidades con otro grupo (otras barras o plicas; solo el dibujo)"])
        else:
            names = [t[len("la nota "):].split(" (", 1)[0] for t in rows]
            shown = ", ".join(names[:6]) + (" ..." if len(names) > 6 else "")
            out.append([False, f"{len(rows)} notas tienen mal: {k[5:]} ({shown})"])
    return out


def build(
    readings: Path,
    out: Path,
    title: str,
    crops: list[str] | None = None,
    truths: Path = DEFAULT_TRUTHS,
    images: Path = DEFAULT_IMAGES,
    layout: bool = False,
    original_above: bool = False,
    tags: dict | None = None,
) -> dict:
    """Write the page; return its data (``numbers``, ``counts``, ``crops``, ``warnings``). ``layout`` / ``original_above``:
    the spacing options of the module docstring (``original_above`` implies ``layout``); ``tags``: the tags of the module docstring (None: no tags)."""
    layout = layout or original_above
    ids = crops if crops is not None else sorted(p.stem for p in readings.glob("*.ann"))
    out.mkdir(parents=True, exist_ok=True)
    (out / "svg").mkdir(exist_ok=True)
    rel_images = os.path.relpath(images.absolute(), out.absolute())
    warnings: list[str] = []
    rows, items = [], []
    for cid in ids:
        tp = truths / f"{cid}.ann"
        if not tp.is_file():
            warnings.append(f"{cid}: no truth, skipped")
            continue
        truth = tp.read_text(encoding="utf-8")
        rp = readings / f"{cid}.ann"
        read = rp.read_text(encoding="utf-8") if rp.is_file() else None
        if read is None:
            warnings.append(f"{cid}: no reading (compared as unreadable)")
        c = compare(truth, read or "")
        rows.append((cid, "all", "all", c))
        extra_item: dict = {}
        if layout:
            svg, extra_item = _spaced(cid, c, readings, read, images, original_above, warnings)
            has_svg = svg is not None
            if has_svg:
                (out / "svg" / f"{cid}.svg").write_text(svg, encoding="utf-8")
        else:
            svg = draw(c)
            has_svg = svg is not None
            if has_svg:
                (out / "svg" / f"{cid}.svg").write_text(svg, encoding="utf-8")
            else:
                warnings.append(f"{cid}: the drawing failed: {drawing_error()}")
        bad_t, bad_r, min_t, min_r = _bad_lines(c)
        words = _items_es(c)
        extra = (
            f"lectura ilegible: {c.read_error}" if c.unreadable and read is not None else ""
        ) or ("no hay lectura" if read is None else "")
        items.append(
            {
                "id": cid,
                "critical": c.n_critical,
                "minor": c.n_minor,
                "svg": has_svg,
                "linea": (images / f"{cid}.linea.png").is_file(),
                "items": collapse_minor([[sev == CRITICAL, text] for sev, text in words]),
                "truth": _pre(truth, bad_t, min_t),
                "read": _pre(read, bad_r, min_r) if read is not None else "",
                "note": extra,
                **extra_item,
            }
        )
        if tags is not None:
            items[-1]["tags"] = list(tags.get("crops", {}).get(cid, []))
    g = aggregate(rows)["global"]
    items.sort(key=lambda d: (-d["critical"], -d["minor"], d["id"]))
    # right crops: no difference at all; with a critical error: the first group
    right = sum(1 for d in items if d["critical"] == 0 and d["minor"] == 0)
    data = {
        "title": title,
        "images": rel_images,
        "numbers": {"accuracy": g[ACCURACY], "intra": g[INTRA], "notas": g[NOTAS]},
        "counts": {
            "crops": len(items),
            "right": right,
            "with_critical": sum(1 for d in items if d["critical"] > 0),
            "critical": g["critical"],
            "minor": g["minor"],
        },
        "crops": items,
        "warnings": warnings,
    }
    if layout:
        data["options"] = {"layout": True, "original_above": original_above}
    if tags is not None:
        data["tags"] = [list(t) for t in tags.get("labels", [])]
        if tags.get("intro"):
            data["intro"] = tags["intro"]
    blob = json.dumps(data, ensure_ascii=False)
    (out / "data.json").write_text(blob + "\n", encoding="utf-8")
    page = PAGE.replace("__TITLE__", html.escape(title)).replace(
        "__DATA__", blob.replace("</", "<\\/")
    )
    if layout:
        page = page.replace("</style>", SPACING_CSS + "</style>", 1).replace("</script></body></html>", "</script><script>" + SPACING_JS + "</script></body></html>")
    if tags is not None:
        page = page.replace("</style>", TAGS_CSS + "</style>", 1).replace("</script></body></html>", "</script><script>" + TAGS_JS + "</script></body></html>")
    (out / "index.html").write_text(page, encoding="utf-8")
    return data


def _spaced(cid, c, readings: Path, read, images: Path, original_above: bool, warnings: list[str]):
    """(svg or None, extra fields of the crop's item) of the option ``--layout``: the drawing at the original's x, the position
    error (``pos``: {mean, max, heads, missing}), ``layout`` (False: no layout, drawn as before) and, with ``original_above``,
    ``stack`` (``stack_box``) when the image and the first column can be aligned."""
    from lab.granular.fix.spacing import layout as LY
    from lab.granular.fix.spacing import measure as MS

    rp = readings / f"{cid}.ann"
    lay = LY.load(rp) if rp.is_file() else None
    d = diff(c, layout=lay)
    if not d.svg:
        warnings.append(f"{cid}: the drawing failed: {d.error}")
    item: dict = {"layout": lay is not None, "pos": None, "stack": None}
    if lay is None:
        warnings.append(f"{cid}: no layout (no boxes file): drawn as before")
        return d.svg or None, item
    bx = readings / f"{cid}.boxes.json"
    try:
        st = MS.crop_stats(MS.positions(read, json.loads(bx.read_text()), lay))
        if st["mean_all"] is not None:
            item["pos"] = {"mean": st["mean_all"], "max": st["max_all"], "heads": st["heads"], "missing": st["missing"]}
    except Exception as e:  # noqa: BLE001 - the numbers are an extra: the page still shows the drawing
        warnings.append(f"{cid}: position error not measured: {type(e).__name__}: {str(e)[:120]}")
    if original_above and d.svg:
        png = images / f"{cid}.png"
        anch = anchor(d, lay)
        if not png.is_file():
            warnings.append(f"{cid}: no crop image: not stacked")
        elif anch is None:
            warnings.append(f"{cid}: no first column to align: not stacked")
        else:
            from PIL import Image

            with Image.open(png) as im:
                item["stack"] = stack_box(d.svg, im.size, anch)
    return d.svg or None, item


SPACING_CSS = r"""
.stage { position: relative; width: min(100cqw, calc(100cqh * var(--w) / var(--h))); aspect-ratio: var(--w) / var(--h); }
.stage > * { position: absolute; display: block; }
.stage img { max-width: none; max-height: none; object-fit: fill; border: 0; }
.stage .tick { width: 1px; background: rgba(0, 110, 200, .35); }
.pane.stack { container-type: size; }
.pos { color: #06c; } .nolay { color: #999; font-weight: 400; }
dialog .row > div.stk { flex-basis: 100%; }
dialog .stage { width: min(100%, calc(100vh * var(--w) / var(--h))); }
"""

SPACING_JS = r"""
// 3B.4.6: the position error on the line of numbers and the stacked view (the original above the drawing, one scale)
const posTxt = d => d.pos ? `<span class="pos">posición ${d.pos.mean.toFixed(2)} / máx ${d.pos.max.toFixed(2)}</span>`
  : (d.layout === false ? '<span class="nolay">sin layout</span>' : '');
function stage(d) {
  const k = d.stack, pc = (v, t) => (100 * v / t).toFixed(4) + '%', box = (b, W, H) =>
    `left:${pc(b[0], W)};top:${pc(b[1], H)};width:${pc(b[2], W)};height:${pc(b[3], H)}`;
  return `<div class="stage" style="--w:${k.W};--h:${k.H}">` +
    `<img loading="lazy" src="${IMG}/${d.id}.png" alt="" style="${box(k.img, k.W, k.H)}">` +
    `<img class="svg" loading="lazy" src="svg/${d.id}.svg" alt="" style="${box(k.svg, k.W, k.H)}">` +
    `<div class="tick" style="left:${pc(k.tick[0], k.W)};top:${pc(k.tick[1], k.H)};height:${pc(k.tick[2], k.H)}"></div></div>`;
}
D.crops.forEach((d, i) => {
  const el = grid.children[i], ln = el.querySelector('.line');
  const t = posTxt(d);
  if (t) ln.insertAdjacentHTML('afterbegin', t);
  if (d.stack && d.svg) {
    const panes = el.querySelectorAll('.pane');
    panes[1].remove();
    panes[0].className = 'pane stack';
    panes[0].innerHTML = stage(d);
  }
});
const showBase = show;
show = function (d) {
  showBase(d);
  const t = posTxt(d);
  if (t) $('dlgin').querySelector('.line2').insertAdjacentHTML('beforeend', t);
  if (d.stack && d.svg) {
    const rows = $('dlgin').querySelectorAll('.row'), r = rows[d.linea ? 1 : 0];
    r.innerHTML = `<div class="stk"><h4>el pasaje (arriba) y la lectura (abajo), a la misma escala y alineados en la primera columna</h4>${stage(d)}</div>`;
  }
};
"""

TAGS_CSS = r"""
.intro { margin: 0 0 8px; font-size: 14px; color: #333; max-width: 1400px; white-space: pre-line; }
.tags { flex: none; padding: 3px 10px; background: #fafafa; min-height: 0; }
.tags:empty { display: none; }
.tag { display: inline-block; font-size: 12px; padding: 1px 8px; margin: 1px 4px 1px 0; border-radius: 10px; background: #e8eefc; color: #234; border: 1px solid #b9c6ea; }
#tagbar button { font: inherit; padding: 3px 10px; border: 1px solid #888; background: #fff; border-radius: 4px; cursor: pointer; margin-right: 4px; }
#tagbar button.on { background: #234; color: #fff; border-color: #234; }
"""

TAGS_JS = r"""
// 3B.4.7: the tags of the user's kinds of faults (D.tags = [[key, label]], D.crops[i].tags = [key]): chips, filter buttons, an intro line
const TG = D.tags || [], TGL = Object.fromEntries(TG.map(t => [t[0], t[1]]));
const chips = d => (d.tags || []).map(k => `<span class="tag">${esc(TGL[k] || k)}</span>`).join('');
if (D.intro) { const p = document.createElement('p'); p.className = 'intro'; p.textContent = D.intro; document.querySelector('header h1').after(p); }
D.crops.forEach((d, i) => grid.children[i].querySelector('.line').insertAdjacentHTML('afterend', `<div class="tags">${chips(d)}</div>`));
const tagbar = document.createElement('div');
tagbar.id = 'tagbar'; tagbar.className = 'bar';
tagbar.innerHTML = '<span>Filtrar por lo que cambió:</span> ' + TG.map(([k, l]) => `<button data-f="tag:${esc(k)}">${esc(l)} (${D.crops.filter(d => (d.tags || []).includes(k)).length})</button>`).join('');
document.querySelector('header').appendChild(tagbar);
const baseSetFilter = setFilter;
setFilter = function (f) {
  const bs = tagbar.querySelectorAll('button');
  if (f.startsWith('tag:')) {
    curFilter = f;
    ['crit', 'all', 'marked'].forEach(k => $('f-' + k).classList.remove('on'));
    bs.forEach(b => b.classList.toggle('on', b.dataset.f === f));
    const k = f.slice(4);
    grid.querySelectorAll('.frame').forEach(e => e.style.display = (D.crops[+e.dataset.i].tags || []).includes(k) ? '' : 'none');
  } else {
    bs.forEach(b => b.classList.remove('on'));
    baseSetFilter(f);
  }
};
tagbar.querySelectorAll('button').forEach(b => b.onclick = () => setFilter(b.dataset.f));
const showTags = show;
show = function (d) {
  showTags(d);
  if ((d.tags || []).length) $('dlgin').querySelector('.line2').insertAdjacentHTML('beforeend', chips(d));
};
"""

PAGE = r"""<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
* { box-sizing: border-box; }
body { font-family: system-ui, sans-serif; margin: 0; color: #111; background: #f3f3f3; }
header { padding: 14px 20px 10px; background: #fff; border-bottom: 1px solid #ccc; position: sticky; top: 0; z-index: 5; }
h1 { font-size: 20px; margin: 0 0 8px; font-weight: 600; }
.nums { display: flex; gap: 28px; flex-wrap: wrap; align-items: baseline; }
.nums div { font-size: 13px; color: #555; }
.nums b { display: block; font-size: 26px; color: #111; font-weight: 600; line-height: 1.1; }
.bar { display: flex; gap: 20px; align-items: center; margin-top: 8px; font-size: 14px; color: #333; flex-wrap: wrap; }
.bar button { font: inherit; padding: 3px 12px; border: 1px solid #888; background: #fff; border-radius: 4px; cursor: pointer; }
.bar button.on { background: #222; color: #fff; border-color: #222; }
.crit { color: #d00; } .min { color: #e80; }
main { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; padding: 14px 20px 30px; }
.frame { background: #fff; border: 1px solid #ccc; border-radius: 4px; cursor: pointer; height: 560px;
  display: flex; flex-direction: column; overflow: hidden; }
.frame:hover { border-color: #222; }
.frame.mal { border: 3px solid #d00; }
.mk { display: none; margin-left: 10px; white-space: nowrap; }
body.marking .mk { display: inline; }
.mk button { font: inherit; font-size: 12px; padding: 1px 8px; margin-left: 4px; border: 1px solid #888; background: #fff;
  border-radius: 4px; cursor: pointer; }
.mk button.on { background: #d00; border-color: #d00; color: #fff; }
.mk button.has { border-color: #d00; color: #d00; }
.cmt { flex: none; color: #d00; font-size: 12px; padding: 3px 10px 5px; background: #fafafa; line-height: 1.3;
  max-height: 64px; overflow: auto; white-space: pre-wrap; }
.cmt:empty { display: none; }
.cin { width: 100%; font: inherit; font-size: 13px; padding: 3px 6px; border: 1px solid #d00; border-radius: 3px; }
dialog .cmt { background: #fff; padding: 4px 0; font-size: 14px; max-height: none; }
dialog .line2 { margin: 6px 0; font-size: 14px; }
dialog .line2 span { font-weight: 600; margin-right: 14px; }
dialog .hd { position: sticky; top: 0; background: #fff; z-index: 2; padding: 14px 0 4px; margin-top: -14px; border-bottom: 1px solid #eee; }
dialog .head .mk { margin: 0 auto 0 18px; }
.frame .pane { flex: 1 1 0; min-height: 0; display: flex; align-items: center; justify-content: center; padding: 4px;
  background: #fff; }
.frame .pane + .pane { border-top: 1px solid #ddd; }
.frame img { max-width: 100%; max-height: 100%; width: auto; height: auto; object-fit: contain; display: block; }
.frame .pane img.svg { width: 100%; height: 100%; }
.frame .line { flex: none; padding: 6px 10px; border-top: 1px solid #ddd; font-size: 14px; background: #fafafa; }
.frame .line span { font-weight: 600; margin-right: 14px; }
.zero { color: #999; }
.none { color: #999; font-size: 13px; }
dialog { border: 0; padding: 0; width: min(1500px, 96vw); max-height: 94vh; border-radius: 6px; }
dialog::backdrop { background: rgba(0,0,0,.55); }
dialog .in { padding: 14px 18px 20px; }
dialog .head { display: flex; justify-content: space-between; align-items: baseline; font-size: 13px; color: #555; }
dialog .head button { font: inherit; border: 1px solid #888; background: #fff; border-radius: 4px; cursor: pointer; padding: 2px 10px; }
dialog img { max-width: 100%; height: auto; display: block; border: 1px solid #ddd; }
dialog .row { display: flex; gap: 14px; flex-wrap: wrap; margin: 12px 0; align-items: flex-start; }
dialog .row > div { flex: 1 1 360px; min-width: 0; }
dialog h4 { margin: 0 0 4px; font-size: 13px; color: #555; font-weight: 600; }
dialog ul { margin: 4px 0; padding-left: 20px; font-size: 14px; }
dialog li { margin: 2px 0; }
pre { background: #f6f6f6; padding: 6px; overflow-x: auto; font-size: 12px; line-height: 1.35; margin: 0; }
pre span.bad { background: #fdd; } pre span.minor { background: #fe9; }
.note { color: #555; font-size: 13px; }
</style></head><body>
<header>
<h1>__TITLE__</h1>
<div class="nums" id="nums"></div>
<div class="bar"><span id="counts"></span>
<span>Mostrar: <button data-f="crit" id="f-crit">con errores críticos</button> <button data-f="all" id="f-all">todos</button>
<button data-f="marked" id="f-marked" class="mk">marcados</button></span>
<span class="mk" id="nmarked"></span></div>
</header>
<main id="grid"></main>
<dialog id="dlg"><div class="in" id="dlgin"></div></dialog>
<script id="data" type="application/json">__DATA__</script>
<script>
const D = JSON.parse(document.getElementById('data').textContent);
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const f3 = x => x.toFixed(3);
const IMG = window.G4_IMAGES || D.images;
const N = D.numbers, C = D.counts;
let M = {};   // crop -> {verdict, comment}: the marks of the user (only when the server answers)
let openId = null;
$('nums').innerHTML =
  `<div><b>${f3(N.accuracy)}</b>exactitud</div><div><b>${f3(N.intra)}</b>exactitud intra-muestra</div>` +
  `<div><b>${f3(N.notas)}</b>exactitud notas</div>`;
$('counts').innerHTML =
  `${C.crops} pasajes, ${C.right} sin diferencias, ${C.with_critical} con error crítico ` +
  `(<span class="crit">${C.critical} críticas</span>, <span class="min">${C.minor} menores</span>)`;
const line = d => `<span class="${d.critical ? 'crit' : 'zero'}">críticos ${d.critical}</span><span class="${d.minor ? 'min' : 'zero'}">menores ${d.minor}</span>`;
const grid = $('grid');
D.crops.forEach((d, i) => {
  const el = document.createElement('div');
  el.className = 'frame'; el.dataset.i = i; el.dataset.crit = d.critical > 0 ? 1 : 0;
  el.innerHTML =
    `<div class="pane"><img loading="lazy" src="${IMG}/${d.id}.png" alt=""></div>` +
    `<div class="pane">${d.svg ? `<img class="svg" loading="lazy" src="svg/${d.id}.svg" alt="">` : '<span class="none">sin dibujo</span>'}</div>` +
    `<div class="line">${line(d)}<span class="mk" data-crop="${esc(d.id)}">${ctl()}</span></div><div class="cmt"></div>`;
  grid.appendChild(el);
});
let curFilter = 'all';
function setFilter(f) {
  curFilter = f;
  ['crit', 'all', 'marked'].forEach(k => $('f-' + k).classList.toggle('on', f === k));
  grid.querySelectorAll('.frame').forEach(e => e.style.display =
    (f === 'all' || (f === 'crit' && e.dataset.crit === '1') || (f === 'marked' && isMarked(D.crops[+e.dataset.i].id))) ? '' : 'none');
}
const isMarked = id => !!(M[id] && (M[id].verdict || M[id].comment));
function ctl() { return '<button type="button" class="b-mal">mal</button><button type="button" class="b-cmt">comentario</button>'; }
// paint the controls and the comment of one crop in its frame and in the open dialog
function paint(id) {
  const m = M[id] || {}, bad = m.verdict === 'mal', c = m.comment || '';
  const ix = D.crops.findIndex(d => d.id === id), fr = grid.children[ix];
  const apply = root => {
    root.querySelectorAll('.mk[data-crop="' + id + '"] .b-mal').forEach(b => b.classList.toggle('on', bad));
    root.querySelectorAll('.mk[data-crop="' + id + '"] .b-cmt').forEach(b => b.classList.toggle('has', !!c));
  };
  fr.classList.toggle('mal', bad);
  fr.querySelector('.cmt').textContent = c;
  apply(fr);
  if (openId === id) { apply($('dlgin')); const dc = $('dlgin').querySelector('.cmt'); if (dc) dc.textContent = c; }
  $('nmarked').textContent = Object.keys(M).filter(isMarked).length + ' marcados';
}
async function save(id, verdict, comment) {
  M[id] = {verdict, comment};
  paint(id);
  try {
    const r = await fetch('mark', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({crop: id, verdict, comment})});
    if (!r.ok) throw new Error(r.status);
  } catch (e) { alert('No se pudo guardar la marca de ' + id + ' (' + e.message + ')'); }
}
// the comment box: opens in place of the text, saved on blur or Enter (Escape drops the change)
function editComment(id, host) {
  if (host.querySelector('.cin')) return;
  const inp = document.createElement('input');
  inp.type = 'text'; inp.className = 'cin'; inp.maxLength = 1000; inp.placeholder = 'comentario (Enter guarda)';
  inp.value = (M[id] && M[id].comment) || '';
  host.textContent = ''; host.appendChild(inp);
  let done = false;
  const finish = ok => {
    if (done) return; done = true;
    const old = M[id] || {verdict: '', comment: ''}, v = inp.value.trim();
    inp.remove();
    if (ok && v !== old.comment) save(id, old.verdict, v); else paint(id);
  };
  inp.onkeydown = e => { e.stopPropagation(); if (e.key === 'Enter') inp.blur(); if (e.key === 'Escape') { e.preventDefault(); finish(false); } };
  inp.onblur = () => finish(true);
  inp.focus();
}
document.addEventListener('click', e => {
  const b = e.target.closest('.mk button[data-f], .mk .b-mal, .mk .b-cmt');
  if (!b || b.dataset.f) return;
  e.stopPropagation();
  const id = b.closest('.mk').dataset.crop, old = M[id] || {verdict: '', comment: ''};
  if (b.classList.contains('b-mal')) save(id, old.verdict === 'mal' ? '' : 'mal', old.comment);
  else editComment(id, b.closest('.frame') ? b.closest('.frame').querySelector('.cmt') : $('dlgin').querySelector('.cmt'));
}, true);
// the controls show only when the server that saves the marks answers
fetch('marks', {cache: 'no-store'}).then(r => r.ok ? r.json() : null).then(m => {
  if (!m || typeof m !== 'object' || m.error) return;
  document.body.classList.add('marking');
  M = m; D.crops.forEach(d => paint(d.id));
}).catch(() => {});
document.querySelectorAll('.bar button[data-f]').forEach(b => b.onclick = () => setFilter(b.dataset.f));
setFilter('all');
const dlg = $('dlg');
function show(d) {
  const items = d.items.length
    ? '<ul>' + d.items.map(([c, t]) => `<li><span class="${c ? 'crit' : 'min'}">[${c ? 'crítico' : 'menor'}]</span> ${esc(t)}</li>`).join('') + '</ul>'
    : '<p class="note">todo correcto</p>';
  openId = d.id;
  $('dlgin').innerHTML =
    `<div class="hd"><div class="head"><span>${esc(d.id)}</span><span class="mk" data-crop="${esc(d.id)}">${ctl()}</span><button id="close">Cerrar</button></div><div class="cmt"></div></div>` +
    (d.linea ? `<div class="row"><div style="flex-basis:100%"><h4>la línea (el pasaje, en verde)</h4><img src="${IMG}/${d.id}.linea.png" alt=""></div></div>` : '') +
    `<div class="row"><div><h4>el pasaje</h4><img src="${IMG}/${d.id}.png" alt=""></div>` +
    `<div><h4>la lectura, con los errores marcados</h4>${d.svg ? `<img src="svg/${d.id}.svg" alt="">` : '<span class="none">sin dibujo</span>'}</div></div>` +
    `<div class="line2">${line(d)}</div>` +
    `<div>${d.note ? `<p class="note">${esc(d.note)}</p>` : ''}${items}</div>` +
    `<div class="row"><div><h4>anotación correcta</h4>${d.truth}</div><div><h4>lectura</h4>${d.read || '<p class="note">sin lectura</p>'}</div></div>`;
  $('close').onclick = () => dlg.close();
  paint(d.id);
  dlg.showModal(); dlg.scrollTop = 0;
}
grid.onclick = e => { const f = e.target.closest('.frame'); if (f && !e.target.closest('.mk, .cin, .cmt')) show(D.crops[+f.dataset.i]); };
dlg.addEventListener('close', () => { openId = null; });
dlg.addEventListener('click', e => { if (e.target === dlg) dlg.close(); });
</script></body></html>
"""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m lab.granular.full.g4", description=__doc__.split("\n")[0])
    ap.add_argument("--readings", type=Path, required=True, help="the folder of the readings <crop>.ann")
    ap.add_argument("--crops", type=Path, default=None, help="a file with one crop id per line (default: every .ann)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--title", default="Resultado del OCR")
    ap.add_argument("--truths", type=Path, default=DEFAULT_TRUTHS, help="the folder of the truths <crop>.ann")
    ap.add_argument("--images", type=Path, default=DEFAULT_IMAGES, help="the folder of the crop images")
    ap.add_argument("--layout", action="store_true", help="draw each reading at the original's x (its <crop>.boxes.json) and show the position error")
    ap.add_argument("--original-above", action="store_true", help="the crop image above the drawing, same scale, first column aligned (implies --layout)")
    ap.add_argument("--tags", type=Path, default=None, help="a JSON file with the intro line, the tag labels (Spanish) and the tags of each crop (see the module docstring)")
    a = ap.parse_args(argv)
    ids = None
    if a.crops is not None:
        ids = [x.strip() for x in a.crops.read_text().splitlines() if x.strip() and not x.startswith("#")]
    tags = json.loads(a.tags.read_text(encoding="utf-8")) if a.tags else None
    d = build(a.readings, a.out, a.title, ids, a.truths, a.images, a.layout, a.original_above, tags)
    n, c = d["numbers"], d["counts"]
    print(f"accuracy {n['accuracy']:.4f}  intra {n['intra']:.4f}  notas {n['notas']:.4f}")
    print(
        f"crops {c['crops']}, right {c['right']}, with critical {c['with_critical']}, "
        f"critical {c['critical']}, minor {c['minor']}"
    )
    for w in d["warnings"]:
        print("warning:", w, file=sys.stderr)
    print(a.out / "index.html")
    return 0


if __name__ == "__main__":
    sys.exit(main())
