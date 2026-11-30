"""One page read by the reader of implementation 07 (``aitu_backend.omr``), kept as a *page record*: a JSON object with what the
reader found and where (in the pixels of its own page image, 20 px per staff space). ``baseline07_ann`` turns a record into the
annotation of a crop; this module is the only one that needs the networks.

The reader is called as it is (``reader.read_pdf`` on one page, ``ties=False``, the staff size of the whole PDF): nothing of
``aitu_backend.omr`` is edited. Three methods of its ``assembly._System`` are wrapped while it runs, only to *keep* values the reading
drops: the system object itself (its symbols, bar lines, clef marks and the sign it gave each head, ``sign_of``), the key signature at
its start (``start_key``) and the key changes (``key_changes``). The wrappers return what the originals return.

The record (version 1)::

    {"version": 1, "pdf": name, "page": n, "pt_px": reader px per PDF point, "space": px per staff space, "shape": [h, w],
     "seconds": {...}, "pentagramas": [{"top", "bottom", "x0", "x1", "small"}],
     "systems": [{"staffs": [pentagrama...], "x0", "x1", "bars": [x...], "clefs": [[pentagrama, x, clef]...],
                  "key": k, "key_x": x | null, "key_changes": [[x, k]...]}],
     "units": [{"system", "pentagrama", "x", "stem": i | null, "up": bool | null, "figure", "dots", "beam": id | null,
                "levels": [left, right] | null, "number": n | null, "tgroup": id | null, "grace": "acc" | "unacc" | null,
                "small": bool, "trill": [kind, alter | null] | null, "time": "bar:time",
                "heads": [{"head": i, "place": p, "x", "y", "sign": alter | null}]}],
     "octavas": [{"pentagrama", "x0", "x1", "above", "octaves", "hook", "start", "end"}],
     "trills": [{"kind": "tr" | "short", "x0", "x1": end of its wavy line | null, "goes_on": bool, "heads": [i...]}]}

``place`` is the place of the head on its pentagrama (0 the bottom line, +1 per line or space up), as the reader saw it, before any clef.
``sign`` is the alteración the reader found printed before the head (1, -1, 0, 2, -2). ``levels`` are the líneas gruesas the reader measured
on the left and the right of the stem tip (``symbols.Stem.levels``). ``number`` is the first number of the reader's tuplet text when a printed
tuplet number stands on the group (the reader does not read the digit: it says how many notes the group holds).
"""

from __future__ import annotations

import contextlib
import json
import time
from pathlib import Path

RECORD_VERSION = 1
CLEF = {"G2": "treble", "F4": "bass", "clef_g": "treble", "clef_f": "bass"}


def _r(x: float) -> float:
    return round(float(x), 1)


@contextlib.contextmanager
def _captured():
    """While it is open, every system the reader builds is kept (with its start key and its key changes) in the list it gives."""
    from aitu_backend.omr import assembly

    kept: list = []
    cls = assembly._System
    finish, start_key, key_changes = cls.finish, cls.start_key, cls.key_changes

    def finish_kept(self):
        out = finish(self)
        kept.append((self, out))
        return out

    def start_key_kept(self, *a, **k):
        key, used = start_key(self, *a, **k)
        self._b07_key = (key, [m.x for m in used])
        return key, used

    def key_changes_kept(self, *a, **k):
        changes, taken = key_changes(self, *a, **k)
        self._b07_changes = list(changes)
        return changes, taken

    cls.finish, cls.start_key, cls.key_changes = finish_kept, start_key_kept, key_changes_kept
    try:
        yield kept
    finally:
        cls.finish, cls.start_key, cls.key_changes = finish, start_key, key_changes


def pdf_space(pdf: Path, cache: Path) -> float:
    """The staff size of the whole PDF in its own pixels (``pages.pdf_space``, the reader's default), kept in ``cache/space.json``."""
    from aitu_backend.omr import pages

    path = cache / "space.json"
    if path.is_file():
        return float(json.loads(path.read_text())["space"])
    t0 = time.perf_counter()
    space = pages.pdf_space(pages.open_pdf(pdf))
    cache.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"space": space, "seconds": round(time.perf_counter() - t0, 2)}) + "\n")
    return space


def read_page(pdf: Path, page: int, models, space: float, *, device: str = "cpu") -> tuple[dict, object]:
    """The record of one page (numbers from 1) and the reader's ``Reading`` of it."""
    from aitu_backend.omr import pages, reader, rhythm

    t0 = time.perf_counter()
    with _captured() as kept:
        out = reader.read_pdf(pdf, [page], models, device=device, space=space or "page", ties=False)
    seconds = time.perf_counter() - t0
    p = out.pages[0]
    doc = pages.open_pdf(pdf)
    pt_px = p.zoom * pages._native_zoom(doc[page - 1])
    sp = 20.0
    systems, units, octavas, trills = [], [], [], []
    ps = sym = None
    for k, (s, read) in enumerate(kept):
        ps, sym, sp = s.ps, s.sym, s.sp
        key, key_x = getattr(s, "_b07_key", (s.key, []))
        clefs = [[m.staff, _r(m.x), CLEF[m.cls]] for row in s.clef_rows.values() for m in row]
        systems.append({
            "staffs": list(s.staffs), "x0": _r(s.x0), "x1": _r(s.x1), "bars": [_r(x) for x in s.edges],
            "clefs": sorted(clefs, key=lambda c: c[1]), "key": key, "key_x": _r(min(key_x)) if key_x else None,
            "key_changes": [[_r(x), kk] for x, kk in getattr(s, "_b07_changes", [])],
        })
        # the beams that a printed tuplet number stands on, as the reader's rhythm module links a number to a beam
        numbered = {n.beam for n in rhythm._numbers(s.chord_list, s.tuplet_marks(), sp, sym.heads) if not n.free and n.beam is not None}
        by_unit: dict[tuple, dict] = {}
        for n in read.notes:
            h = sym.heads[n.head]
            key_u = (n.stem if n.stem is not None else ("head", n.head), str(n.time), n.grace or "", n.figure)
            u = by_unit.get(key_u)
            if u is None:
                st = sym.stems[n.stem] if n.stem is not None else None
                number = None
                if n.tuplet and n.tgroup is not None and (n.tgroup < 0 or n.tgroup in numbered):
                    number = int(n.tuplet.split("/")[0])
                trill = None
                if "trill" in n.ornaments or "shorttrill" in n.ornaments:
                    trill = ["short" if "shorttrill" in n.ornaments else "tr", n.trill_acc]
                u = {
                    "system": k, "pentagrama": h.staff, "x": None, "stem": n.stem, "up": n.up, "figure": n.figure, "dots": n.dots,
                    "beam": n.beam, "levels": list(st.levels) if st is not None else None, "number": number, "tgroup": n.tgroup,
                    "grace": n.grace, "small": bool(n.print_small and not n.grace), "trill": trill, "time": str(n.time), "heads": [],
                }
                by_unit[key_u] = u
                units.append(u)
            elif h.staff != u["pentagrama"]:  # a stem across the two pentagramas: one unit in each part
                key_u = key_u + (h.staff,)
                if key_u not in by_unit:
                    by_unit[key_u] = dict(u, pentagrama=h.staff, heads=[])
                    units.append(by_unit[key_u])
                u = by_unit[key_u]
            u["heads"].append({"head": n.head, "place": 8 - h.step, "x": _r(h.x), "y": _r(h.y), "sign": s.sign_of.get(n.head)})
    for u in units:
        u["heads"].sort(key=lambda h: h["place"])
        xs = [h["x"] for h in u["heads"]]
        u["x"] = _r(sorted(xs)[len(xs) // 2])
    if sym is not None:
        for o in sym.octavas:
            sys_x1 = max((s["x1"] for s in systems if o.staff in s["staffs"]), default=ps.shape[1])
            octavas.append({
                "pentagrama": o.staff, "x0": _r(o.number[0] if o.number else o.x0), "x1": _r(o.x1), "above": bool(o.above),
                "octaves": int(o.octaves), "hook": bool(o.hook), "start": o.number is not None, "end": bool(o.hook) or o.x1 < sys_x1 - 1.5 * sp,
            })
        for g in getattr(sym, "trills", []) or []:
            if not g.notes:
                continue
            sys_x1 = max((s["x1"] for s in systems), default=ps.shape[1])
            x1 = g.line[2] if g.line is not None else None
            trills.append({
                "kind": g.kind, "x0": _r(g.box[0]), "x1": _r(x1) if x1 is not None else None,
                "goes_on": x1 is not None and x1 >= sys_x1 - 1.5 * sp, "heads": sorted({n.head for n in g.notes}),
            })
    record = {
        "version": RECORD_VERSION, "pdf": Path(pdf).name, "page": page, "pt_px": round(pt_px, 6), "space": _r(sp if ps else 20.0),
        "shape": list(ps.shape) if ps is not None else [0, 0],
        "seconds": {"total": round(seconds, 2), **{k: round(getattr(p.times, k), 2) for k in ("render", "lines", "network", "symbols", "notes")}},
        "pentagramas": [{"top": _r(q.top), "bottom": _r(q.bottom), "x0": _r(q.x0), "x1": _r(q.x1), "small": bool(q.small)} for q in (ps.pentagramas if ps else [])],
        "systems": systems, "units": units, "octavas": octavas, "trills": trills,
    }
    return record, out.reading


def save(record: dict, reading, stem: Path) -> None:
    """``<stem>.json`` (the record) and, for a person who wants to look, ``<stem>.f1`` (the reader's reading in the F1 bars view)."""
    stem.parent.mkdir(parents=True, exist_ok=True)
    try:
        from aitu_backend.sheet.sheet import f1

        stem.with_suffix(".f1").write_text(f1.write(reading.sheet, mode="bars"))
    except Exception as exc:  # the F1 text is only for a look: never lose the record for it
        stem.with_suffix(".f1").write_text(f"# the F1 text failed: {exc!r}\n")
    stem.with_suffix(".json").write_text(json.dumps(record, ensure_ascii=False) + "\n")
