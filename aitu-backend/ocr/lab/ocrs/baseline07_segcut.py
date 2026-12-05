"""The 07 reader (as ``baseline07``, same page cache) cut by the SEGMENTER's box and bar lines instead of the reader's own.

The page reading, the units, the clefs, the key and every other mark are those of ``baseline07_ann``; only the region of the crop changes:
the x range runs from the segmenter's left bar line of the first compás of the crop to its right bar line of the last compás (from
``dataset/segments/<pdf_id>/p<page>.json``, PDF points, times ``pt_px`` onto the reader's page), and the ``bar`` marks written are the
segmenter's bar lines inside it (the left edge is not written, the closing one is). When the JSON does not give the compases (page or
compás missing), the range is the crop ``box`` minus its margin (1 staff space) and the reader's bar lines inside it are kept.

**The kind of each bar line** (``bar_kinds``, or ``AITU_SEGCUT_BAR_KINDS``; on by default): each ``bar`` mark taken from the segmenter
carries the ``kind`` of its right bar line (``double``, ``final``, ``repeat-start``, ``repeat-end``, ``repeat-both``); ``normal`` (or no
bar drawn, ``none``) stays a plain ``bar``. With it off the output is exactly that of the segmenter cut with plain bars.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from aitu_ocr.annotation import Mark, write
from aitu_ocr.annotation.model import BAR_KINDS
from aitu_ocr.dataset import Crop
from lab.ocrs import baseline07, baseline07_ann

SEGMENTS = Path(__file__).resolve().parents[2] / "dataset" / "segments"
CROPS = Path(__file__).resolve().parents[2] / "dataset" / "samples" / "crops.jsonl"
MARGIN_SS = 1.0  # the margin of a crop box, in staff spaces

_extra: dict[str, dict] | None = None


def _crop_rows() -> dict[str, dict]:
    global _extra
    if _extra is None:
        _extra = {}
        for line in CROPS.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                _extra[r["id"]] = r
    return _extra


_pages: dict[tuple[str, int], dict | None] = {}


def _seg_page(pdf_id: str, page: int) -> dict | None:
    key = (pdf_id, page)
    if key not in _pages:
        f = SEGMENTS / pdf_id / f"p{page:04d}.json"
        _pages[key] = json.loads(f.read_text()) if f.is_file() else None
    return _pages[key]


def seg_range(crop: Crop) -> tuple[float, list[float], list[str | None]] | None:
    """(left x, [bar x ...], [bar kind ...]) of the crop in PDF points, from the segmenter: the left bar line of the first compás and the
    right bar lines of all its compases, with the kind of each right bar line (``normal``, ``double``, ``final``, ``repeat-end``,
    ``repeat-start``, ``repeat-both``, or ``none`` when the compás draws no bar line), one kind per x, in the same order. None when the
    JSON does not hold them."""
    row = _crop_rows().get(crop.id, {})
    seg = _seg_page(row.get("pdf_id", crop.pdf), crop.page)
    if not seg:
        return None
    ln = next((l for l in seg.get("lineas", []) if l["index"] == crop.linea), None)
    if ln is None:
        return None
    cs = {c["index"]: c for c in ln["compases"]}
    if not crop.compases or any(i not in cs for i in range(min(crop.compases), max(crop.compases) + 1)):
        return None
    mine = [cs[i] for i in range(min(crop.compases), max(crop.compases) + 1)]
    return (
        mine[0]["left"]["x"],
        [c["right"]["x"] for c in mine],
        [c["right"].get("kind") for c in mine],
    )


def flag(value, default: bool) -> bool:
    """A yes/no option: None (or "") takes ``default``, a string says so as an environment variable does (``0`` and ``false`` are no)."""
    if value is None or value == "":
        return default
    if isinstance(value, str):
        return value.strip().lower() not in ("0", "false", "no", "off")
    return bool(value)


def _region_fn(crop: Crop):
    """A ``crop_region`` for ``baseline07_ann.annotate``: the reader's choice of system and pentagramas, the segmenter's x range and bars.

    It also fills ``region["bar_kinds"]``: the kind of each of its ``region["bars"]`` (None for the reader's own bar lines), and keeps it
    in ``region.bar_kinds`` of the function, so that the caller gives the kinds to the ``bar`` marks made from those bars."""
    original = baseline07_ann.crop_region
    seg = seg_range(crop)
    row = _crop_rows().get(crop.id, {})
    kinds: list[str | None] = []

    def region(record, box, dpi, ctx_staves):
        r = original(record, box, dpi, ctx_staves)
        if r is None:
            return None
        f, pt = r["f"], record["pt_px"]
        sys_ = record["systems"][r["system"]]
        sp = record["space"]
        if seg is not None:
            lo, bars = seg[0] * pt, [b * pt for b in seg[1]]
            hi = bars[-1]
            r["lo"], r["hi"], r["bars"] = lo, hi, bars
            r["source"] = "seg"
            kinds[:] = seg[2]
        else:
            m = MARGIN_SS * sp
            lo, hi = box[0] * f + m, box[2] * f - m
            r["lo"], r["hi"] = lo, hi
            r["bars"] = [b for b in sys_["bars"] if lo < b <= hi + 0.5]
            r["source"] = "box"
            kinds[:] = [None] * len(r["bars"])
        r["bar_kinds"] = list(kinds)
        region.last = r
        return r

    region.last = None
    region.bar_kinds = kinds
    return region


def _give_bar_kinds(ann, kinds: list[str | None]) -> bool:
    """Give each ``bar`` mark of ``ann`` the kind of its bar line: the marks are made from ``kinds`` in order (one per x). ``normal`` and
    ``none`` stay a plain ``bar``. False when the counts do not line up (the marks are left plain)."""
    bars = [line for line in ann.lines if isinstance(line, Mark) and line.kind == "bar"]
    if len(bars) != len(kinds):
        return False
    for mark, kind in zip(bars, kinds):
        if kind in BAR_KINDS:
            mark.value = kind
    return True


def _annotate_sized(record: dict, crop: Crop, use_levels: bool, pdf: str, page: int):
    """``baseline07_ann.annotate`` with the size of each unit judged by the head widths of its línea (``lab.ocrs._size``). The region (set by
    the caller in ``baseline07_ann.crop_region``) tells the system; each ``Unit`` made is marked with the reader's unit it comes from."""
    import sys as _sys

    from lab.ocrs import _size

    made = baseline07_ann.Unit

    def unit(*a, **k):
        un = made(*a, **k)
        un._src = _sys._getframe(1).f_locals.get("u")
        return un

    baseline07_ann.Unit = unit
    try:
        ann = baseline07_ann.annotate(record, crop, use_levels)
    finally:
        baseline07_ann.Unit = made
    if ann is None:
        return None
    region = baseline07_ann.crop_region.last
    state = _size.decide(record, pdf, page, region["system"])
    small = {s.name for s in ann.staves if s.small}
    _size.apply(ann, small, state)
    return ann


def read(crops: list[Crop], images_root: Path, **options) -> dict[str, str]:
    device = options.get("device")
    env = os.environ.get
    device = device or env("AITU_B07_DEVICE", "cpu")
    threads = int(options.get("threads") or env("AITU_B07_THREADS", "4"))
    cache = Path(options.get("cache") or env("AITU_B07_CACHE", str(baseline07.CACHE)))
    use_levels = options.get("use_levels")
    if use_levels is None:
        use_levels = env("AITU_B07_LEVELS", "1") != "0"
    bar_kinds = options.get("bar_kinds")
    if bar_kinds is None:
        bar_kinds = env("AITU_SEGCUT_BAR_KINDS")
    bar_kinds = flag(bar_kinds, True)
    ties = options.get("ties")
    if ties is None:
        ties = env("AITU_SEGCUT_TIES")
    ties = flag(ties, False)
    size = options.get("size")
    if size is None:
        size = env("AITU_SEGCUT_SIZE")
    size = flag(size, False)
    nets = baseline07._Models(Path(options.get("models") or env("AITU_OMR_MODELS", str(baseline07.MODELS))), device, threads)
    log = lambda m: print(m, file=sys.stderr, flush=True)  # noqa: E731
    by_page: dict[tuple[str, int], list[Crop]] = {}
    for c in crops:
        by_page.setdefault((c.pdf, c.page), []).append(c)
    out: dict[str, str] = {}
    original = baseline07_ann.crop_region
    for (pdf, page), cs in by_page.items():
        try:
            record = baseline07.page_record(pdf, page, nets, cache, log)
        except Exception as exc:
            log(f"baseline07_segcut: {pdf} p{page} failed: {exc!r}")
            continue
        for c in cs:
            try:
                region_fn = _region_fn(c)
                baseline07_ann.crop_region = region_fn
                if size:
                    ann = _annotate_sized(record, c, use_levels, pdf, page)
                    if ann is not None and bar_kinds and not _give_bar_kinds(ann, region_fn.bar_kinds):
                        log(f"baseline07_segcut: crop {c.id}: the bar lines do not line up: plain bars")
                    text = None if ann is None else write(ann, counts="short")
                elif bar_kinds or ties:
                    if ties:
                        from lab.ocrs import _ties

                        ann = _ties.annotate_with_ties(record, c, use_levels, region_fn, images_root)
                    else:
                        ann = baseline07_ann.annotate(record, c, use_levels)
                    if ann is not None and bar_kinds and not _give_bar_kinds(ann, region_fn.bar_kinds):
                        log(f"baseline07_segcut: crop {c.id}: the bar lines do not line up: plain bars")
                    text = None if ann is None else write(ann, counts="short")
                else:
                    text = baseline07_ann.annotation_text(record, c, use_levels)
            except Exception as exc:
                log(f"baseline07_segcut: crop {c.id} failed: {exc!r}")
                continue
            finally:
                baseline07_ann.crop_region = original
            if text is not None:
                out[c.id] = text
    return out
