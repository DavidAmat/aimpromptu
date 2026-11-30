"""The generator of synthetic crops (08 Phase 4, task 4.4): an annotation in, an image that shows exactly that music, the
truth as drawn and the labels in pixels out. See README.md in this folder and `phase-4/synth-spec.md`.

    from aitu_ocr.synth import make
    s = make(ann_text, font="Leland", px_per_space=24)
    s.image (numpy uint8, white 255), s.ann (the truth as drawn), s.labels (dict), s.problems (the failed checks)

Verovio is needed (`uv run --with verovio==6.4.1`); `noise.py` (agent G2) does not need it.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

import numpy as np

MARGIN = 1.0  # staff spaces around the compases, as aitu_ocr.segment.crop


@dataclass
class Sample:
    image: np.ndarray
    ann: str  # the truth as drawn
    labels: dict
    problems: list = field(default_factory=list)  # check.Problem
    svg: str = ""  # the patched SVG of the whole system (for debugging)
    changes: list[str] = field(default_factory=list)  # where the truth differs from the input
    fixes: list[str] = field(default_factory=list)  # corrections of Verovio's drawing (the truth is unchanged)
    seconds: float = 0.0

    @property
    def ok(self) -> bool:
        return not self.problems


def make(
    ann_text,
    *,
    font: str = "Leipzig",
    look=None,
    px_per_space: float = 24.0,
    seed: int = 0,
    margin: float = MARGIN,
    left=None,
    right=None,
    clutter=None,
    variants=None,
    sample_id: str = "",
    run_check: bool = True,
) -> Sample:
    """Draw one annotation (text or `Annotation`). Raises `mei.Unsupported` when the engine cannot draw it."""
    from aitu_ocr.annotation import parse

    from . import labels as L
    from . import render as R
    from .check import check
    from .mei import to_mei

    t0 = time.perf_counter()
    look = look or R.Look()
    doc = to_mei(ann_text, left=left, right=right, clutter=clutter, variants=variants)
    raw = R.svg(doc.mei, font, look)
    geo = L.Geometry(raw, font)
    moved = L.align_whole_notes(geo, doc)
    moved += L.fix_wavy(geo, doc)
    if moved:
        geo = L.Geometry(geo.text(), font)
    space = geo.space
    head_y = _head_y(geo)
    stem_list = L.stems(geo, head_y)
    if abs(look.beam - 0.5) > 1e-6:
        L.set_beam_thickness(geo, look.beam, stem_list)
    changes = list(doc.changes)  # where the truth differs from the input
    fixes = moved + L.fix_partials(geo, doc.expected_counts, stem_list)  # drawing corrections, truth unchanged
    zoom = px_per_space / (space * R.PX_PER_UNIT)
    x0, x1 = _crop_x(doc, geo, margin * space)
    patched = R.patch(geo.text())
    _, page_h = R.page_size(raw)
    X0, X1 = int(math.floor(x0 * R.PX_PER_UNIT * zoom)), int(math.ceil(x1 * R.PX_PER_UNIT * zoom))
    full = R.raster(patched, zoom, (X0, 0, X1, int(math.ceil(page_h * zoom))))
    rows = np.where((full < 160).any(axis=1))[0]
    m_px = int(round(margin * px_per_space))
    Y0 = max(0, int(rows[0]) - m_px) if len(rows) else 0
    Y1 = min(full.shape[0], int(rows[-1]) + 1 + m_px) if len(rows) else full.shape[0]
    image = full[Y0:Y1].copy()
    crop = L.Crop(X0, Y0, X1, Y1, zoom)
    body = L.build(doc, geo, crop, stem_list=stem_list)
    labels = {
        "id": sample_id,
        "engine": "verovio",
        "font": font,
        "px_per_space": float(px_per_space),
        "size": [int(image.shape[1]), int(image.shape[0])],
        "look": look.to_dict(),
        "noise": None,
        "seed": seed,
        **body,
    }
    if changes:
        labels["changes"] = changes
    if fixes:
        labels["fixes"] = fixes
    problems = check(parse(doc.text), labels) if run_check else []
    return Sample(image=image, ann=doc.text, labels=labels, problems=problems, svg=patched, changes=changes, fixes=fixes,
                  seconds=time.perf_counter() - t0)


def _head_y(geo) -> dict[str, list[float]]:
    out: dict[str, list[float]] = {}
    for p in geo.prims:
        if p.kind == "use" and p.find("notehead"):
            eid = p.owner_id("chord") or p.owner_id("note")
            out.setdefault(eid, []).append(p.cy)
    return out


def _crop_x(doc, geo, margin: float) -> tuple[float, float]:
    """Page units: from the left bar line of the first compás (or the start of the línea) to the right bar line of the
    last one (or the end of its staff lines), grown by `margin`."""
    target = [mi for mi in doc.measures if mi.role == "target"]
    left = next((mi for mi in doc.measures if mi.role == "left"), None)
    if left is not None:
        bars = geo.barlines(left.id)
        if not bars:
            raise RuntimeError("the left neighbour has no bar line")
        b = bars[-1]
        x0 = (min(p.box[0] for p in b) + max(p.box[2] for p in b)) / 2
        _check_start_hidden(geo, left.id, x0 - margin)
    else:
        span = geo.measure_span(target[0].id)
        x0 = span[0]
    last = target[-1]
    if last.right != "invis":
        bars = geo.barlines(last.id)
        b = bars[-1]
        x1 = (min(p.box[0] for p in b) + max(p.box[2] for p in b)) / 2
    else:
        x1 = geo.measure_span(last.id)[1]
    return x0 - margin, x1 + margin


def _check_start_hidden(geo, mid: str, x0: float) -> None:
    """The clef and armadura that Verovio draws at the start of the system must stay left of the crop."""
    for p in geo.prims:
        if p.owner_id("measure") == mid and (p.find("clef") or p.find("keySig")) and p.box[2] > x0:
            raise RuntimeError("the start of the system reaches into the crop: widen the left neighbour")
