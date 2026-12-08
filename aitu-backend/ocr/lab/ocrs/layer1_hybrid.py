"""Layer 1 hybrid (3.1.4.5, task 4): OUR annotation (heads, places, units, grupos, numbers) with the marks of the old reader's annotation (e00c + e04) put in.

What the dense net has no class for is taken from the old reader's reading of the same crop: clef changes (a ``clef`` mark not at the start of a
línea), key changes, octava lines (``8va`` ... ``15mb``), the ends of wavy lines (``zzend``) and the trino tags of the units. Each one goes where the old
reading has it, moved to our columns by an alignment of the two column sequences (monotone, maximising the Jaccard of their (pentagrama, place)
sets). Environment: ``AITU_L1H_E00C`` = the folder of the old reader's ``<crop id>.ann`` (e.g. ``<runs>/l1-base-e04-dev/dev/ann``).
Not a layer 1 without the 07 reader: a measure of what its marks are worth.
"""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np

from aitu_ocr.annotation import Annotation, Column, Mark, parse, validate, write
from aitu_ocr.annotation.places import BOTTOM_LINE, place
from lab.ocrs import layer1
from lab.ocrs.layer1_asm import head_name

MARKS = ("8va", "8vb", "15ma", "15mb", "zzend")


def _places(ann: Annotation) -> list[tuple[int, set]]:
    """[(line index, {(staff, place)})] of the columns, with the clef in force."""
    clefs = {s.name: s.clef for s in ann.staves}
    out = []
    for i, ln in enumerate(ann.lines):
        if isinstance(ln, Mark):
            if ln.kind == "clef" and ln.staff and ln.value:
                clefs[ln.staff] = ln.value
            continue
        ps = set()
        for staff, units in ln.parts.items():
            c = clefs.get(staff)
            if c not in BOTTOM_LINE:
                continue
            for u in units:
                for h in u.heads:
                    if not h.again:
                        ps.add((staff, place(h, c)))
        out.append((i, ps))
    return out


def align(a: list[set], b: list[set]) -> dict[int, int]:
    """Monotone matching of the columns of b to those of a (index -> index), maximising the sum of Jaccard."""
    n, m = len(a), len(b)
    S = np.zeros((n + 1, m + 1))
    B = np.zeros((n + 1, m + 1), int)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            x, y = a[i - 1], b[j - 1]
            jac = len(x & y) / max(len(x | y), 1)
            c = [S[i - 1, j], S[i, j - 1], S[i - 1, j - 1] + (jac if jac > 0 else -1)]
            B[i, j] = int(np.argmax(c))
            S[i, j] = c[B[i, j]]
    mp, i, j = {}, n, m
    while i > 0 and j > 0:
        if B[i, j] == 2:
            if a[i - 1] & b[j - 1]:
                mp[j - 1] = i - 1
            i, j = i - 1, j - 1
        elif B[i, j] == 0:
            i -= 1
        else:
            j -= 1
    return mp


def merge(ours: Annotation, theirs: Annotation, first: bool) -> Annotation:
    """Put the marks and trino tags of ``theirs`` into ``ours``."""
    ocols = _places(ours)
    tcols = _places(theirs)
    mp = align([p for _, p in ocols], [p for _, p in tcols])  # their column index -> our column index
    # their lines: for every wanted mark, the index of the last of their columns before it and how many bars lie between
    wanted: list[tuple[int, int, Mark]] = []
    last_col, bars = -1, 0
    seen_col = False
    for ln in theirs.lines:
        if isinstance(ln, Column):
            last_col += 1
            seen_col, bars = True, 0
            continue
        if ln.kind == "bar":
            bars += 1
            continue
        keep = ln.kind in MARKS or (ln.kind in ("clef", "key") and (seen_col or not first))
        if keep:
            wanted.append((last_col, bars, ln))
    lines = list(ours.lines)
    col_line = [i for i, _ in ocols]  # line index of our columns
    inserts: list[tuple[int, int, Mark]] = []  # (position after line index, order, mark)
    for k, (lc, nb, mk) in enumerate(wanted):
        prev = [j for j in mp if j <= lc]
        if lc < 0 or not prev:
            pos = -1
            if lc >= 0 and not prev:
                continue
        else:
            pos = col_line[mp[max(prev)]]
            # skip the bars that their reading also has between that column and the mark
            skipped = 0
            while skipped < nb and pos + 1 < len(lines) and isinstance(lines[pos + 1], Mark) and lines[pos + 1].kind == "bar":
                pos += 1
                skipped += 1
        # a mark at the very start: after the clef/key marks of a first compás
        if pos == -1 and first:
            pos = max([i for i, ln in enumerate(lines) if isinstance(ln, Mark) and ln.kind in ("clef", "key")] + [-1])
        inserts.append((pos, k, mk))
    # trino tags
    for tj, (ti, _) in enumerate(tcols):
        if tj not in mp:
            continue
        oi = col_line[mp[tj]]
        tcol, ocol = theirs.lines[ti], lines[oi]
        clef_t = {s.name: s.clef for s in theirs.staves}
        for staff, units in tcol.parts.items():
            for u in units:
                if u.trill is None:
                    continue
                want = {place(h, clef_t.get(staff, "treble")) for h in u.heads if not h.again}
                clefs_o = {s.name: s.clef for s in ours.staves}
                for ou in ocol.parts.get(staff, []):
                    if any(place(h, clefs_o.get(staff, "treble")) in want for h in ou.heads if not h.again):
                        ou.trill = u.trill
                        break
    # the places of our heads are what the net measured: after a clef change the same places are other letters
    places: dict[int, int] = {}
    cl = {s.name: s.clef for s in ours.staves}
    for ln in ours.lines:
        if isinstance(ln, Column):
            for staff, units in ln.parts.items():
                for u in units:
                    for h in u.heads:
                        if cl.get(staff) in BOTTOM_LINE:
                            places[id(h)] = place(h, cl[staff])
    for pos, _, mk in sorted(inserts, key=lambda t: (-t[0], -t[1])):
        lines.insert(pos + 1, Mark(mk.kind, mk.staff, mk.value))
    cl = {s.name: s.clef for s in ours.staves}
    for ln in lines:
        if isinstance(ln, Mark):
            if ln.kind == "clef" and ln.staff and ln.value:
                cl[ln.staff] = ln.value
            continue
        for staff, units in ln.parts.items():
            if cl.get(staff) not in BOTTOM_LINE:
                continue
            for u in units:
                for h in u.heads:
                    if id(h) in places:
                        h.letter, h.octave = head_name(places[id(h)], cl[staff])
    return Annotation(staves=ours.staves, key=ours.key, lines=lines)


def read(crops, images_root: Path, **options) -> dict[str, str]:
    base = layer1.read(crops, images_root, **options)
    folder = Path(os.environ.get("AITU_L1H_E00C", ""))
    out = {}
    for c in crops:
        text = base.get(c.id)
        if text is None:
            continue
        f = folder / f"{c.id}.ann"
        if not f.is_file():
            out[c.id] = text
            continue
        try:
            row = layer1.crop_row(c.id)
            first = layer1.seg_info(row, (1, 1))["first"]
            ann = merge(parse(text), parse(f.read_text()), first)
            t2 = write(ann, counts="short")
            bad = [p for p in validate(parse(t2)) if p.level == "error"]
            out[c.id] = text if bad else t2
        except Exception:  # noqa: BLE001
            out[c.id] = text
    return out
