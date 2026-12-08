"""Layer 1 hybrid 2 (3.1.4.5, `l1-h2`): the old reader's annotation (e00c + e04: its units, columns, grupos, figures, marks) with OUR heads, places and size.

The old reading is read from a run folder (``AITU_L1H_E00C``, e.g. ``<runs>/l1-base-e04-dev/dev/ann``); the 07 reader does not run. Our reading is the v4 assembly
of ``layer1`` with the calibrated head confidence of ``layer1_conf`` (``sure`` = ``head_sure(strict=True)``). The two are put together column by column (the
columns of the old reading are aligned to ours by the Jaccard of their (pentagrama, place) sets):

- ``add``: a sure head of ours that the old column lacks goes into the old unit that shares a head with our unit (else the old unit with the nearest place, else a new
  unit with our figure and stem); a column of ours with no old column is put in (only its sure heads);
- ``move``: an old head whose place we contradict (a sure head of ours within two places, in the same pentagrama and column, that the old column lacks) takes our place;
- ``drop``: an old head with no head of ours in its column is dropped when the net has no peak (score >= 0.05) near where it would stand;
- ``size``: the size of a unit (normal, ``gr``, ``sm``) is ours when the old unit shares a head with one of ours;
- pentagramas the old reading never writes (``X``, ``Y``): our units.

Options (environment ``AITU_L1H2``, comma list; default ``add,move,size,x``; also ``join`` (h2d: an added head joins the old unit of its column and pentagrama and takes its figure, grupo and puntillos; a new unit only when the old column has no unit there), ``nocol`` (no column of ours is added when the old reading has none), ``sizeadd`` = fill the size only where the old unit has none, ``sign`` = our printed sign on a matched head, ``drop``). Every output is validated; an invalid merge falls back to the old reading, and a crop the
old reader did not read falls back to ours.
"""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np

from aitu_ocr.annotation import Annotation, Column, Head, Mark, Unit, parse, validate, write
from aitu_ocr.annotation.places import BOTTOM_LINE, place
from lab.ocrs import layer1 as L
from lab.ocrs import layer1_asm as A
from lab.ocrs.layer1_hybrid import align
from lab.ocrs.layer1_staff import ys_of

OPTS = {k for k in os.environ.get("AITU_L1H2", "add,move,size,x").split(",") if k}
WEAK_DX, WEAK_DY = 20.0, 12.0


def columns(ann: Annotation):
    """[(line index, Column, {staff: [(unit, head, place)]})] with the clef in force."""
    clefs = {s.name: s.clef for s in ann.staves}
    out = []
    for i, ln in enumerate(ann.lines):
        if isinstance(ln, Mark):
            if ln.kind == "clef" and ln.staff and ln.value:
                clefs[ln.staff] = ln.value
            continue
        d = {}
        for staff, units in ln.parts.items():
            c = clefs.get(staff)
            for u in units:
                for h in u.heads:
                    if not h.again and c in BOTTOM_LINE:
                        d.setdefault(staff, []).append((u, h, place(h, c)))
        out.append((i, ln, d, dict(clefs)))
    return out


def ecol_units(col, staff):
    return [(u, None, None) for u in col.parts.get(staff, [])]


def name_of(pl: int, clef: str) -> tuple[str, int]:
    return A.head_name(pl, clef if clef in BOTTOM_LINE else "treble")


def y_of(geo, si: int, pl: int, x: float) -> float:
    ln = ys_of(geo.own[si], x)
    return ln[4] - pl * (ln[4] - ln[0]) / 8


def net_none(det, si: int, pl: int, x: float) -> bool:
    """The net has no head peak (even weak) near where a head at place ``pl`` would stand."""
    y = y_of(det.geo, si, pl, x)
    return not any(abs(px - x) <= WEAK_DX and abs(py - y) <= WEAK_DY for px, py, _ in det.extra.get("weak", []))


def merge2(E: Annotation, O: Annotation, det, opts=OPTS) -> Annotation:
    names = [s.name for s in E.staves]
    ec = columns(E)
    oc = columns(O)
    written = {s for _, _, d, _ in ec for s in d}  # pentagramas the old reading wrote
    if "x" not in opts:
        written = set(names)
    key = lambda d: {(s, p) for s, v in d.items() if s in written for _, _, p in v}  # noqa: E731
    mp = align([key(d) for _, _, d, _ in oc], [key(d) for _, _, d, _ in ec])  # old column index -> our column index
    inv = {i: j for j, i in mp.items()}  # our column -> old column
    new_after: list[tuple[int, int, Column]] = []  # (old line index after which, order, column)

    def sure(hd):
        h = det.heads[hd._hi]
        return bool(getattr(h, "sure", False))

    for oi, (oline, ocol, od, oclefs) in enumerate(oc):
        if oi not in inv:
            # a column of ours with no old column: its sure heads (and the pentagramas the old reading never writes)
            parts = {}
            for staff, us in ocol.parts.items():
                keep_all = staff not in written and "x" in opts
                if not keep_all and ("add" not in opts or "nocol" in opts):
                    continue
                nu = []
                for u in us:
                    hs = [h for h in u.heads if keep_all or sure(h)]
                    if hs:
                        v = Unit(heads=[Head(h.letter, h.octave, h.sign) for h in hs], figure=u.figure, dots=u.dots, stem=u.stem if u.figure > 1 else None, size=u.size)
                        nu.append(v)
                if nu:
                    parts[staff] = nu
            if parts:
                before = [k for k in sorted(mp, key=lambda k: mp[k]) if mp[k] < oi]
                pos = ec[before[-1]][0] if before else -1
                # skip the bars that lie between the previous matched column and this one in OUR reading
                nb = sum(1 for ln in O.lines[(oc[mp[before[-1]]][0] if before else -1) + 1:oline] if isinstance(ln, Mark) and ln.kind == "bar")
                skipped = 0
                lines = E.lines
                while skipped < nb and pos + 1 < len(lines) and isinstance(lines[pos + 1], Mark) and lines[pos + 1].kind == "bar":
                    pos += 1
                    skipped += 1
                col = Column(parts={s: parts[s] for s in names if s in parts})
                new_after.append((pos, oi, col))
            continue
        ej = inv[oi]
        eline, ecol, ed, eclefs = ec[ej]
        for staff in names:
            ev = ed.get(staff, [])
            ov = od.get(staff, [])
            if staff not in written:
                if "x" in opts and ov:  # a pentagrama the old reading never writes: our units
                    ecol.parts[staff] = [Unit(heads=[Head(h.letter, h.octave, h.sign) for h in u.heads], figure=u.figure, dots=u.dots, stem=u.stem if u.figure > 1 else None, size=u.size)
                                         for u in ocol.parts.get(staff, [])]
                continue
            clef = eclefs.get(staff, "treble")
            # multiset match of places
            e_left = list(range(len(ev)))
            o_left = list(range(len(ov)))
            for a in list(e_left):
                for b in list(o_left):
                    if ev[a][2] == ov[b][2]:
                        e_left.remove(a)
                        o_left.remove(b)
                        # size: ours
                        osz, esz = ov[b][0].size, ev[a][0].size
                        if "size" in opts:
                            ev[a][0].size = None if osz is None else (esz if esz in ("gr", "gr/", "sm") else osz)
                        elif "sizeadd" in opts and esz is None:
                            ev[a][0].size = osz
                        if "sign" in opts and ov[b][1].sign is not None:
                            ev[a][1].sign = ov[b][1].sign
                        break
            # move: an old head we contradict
            if "move" in opts:
                for a in list(e_left):
                    cand = [b for b in o_left if sure(ov[b][1]) and abs(ov[b][2] - ev[a][2]) <= 2]
                    if cand:
                        b = min(cand, key=lambda b: abs(ov[b][2] - ev[a][2]))
                        hd = ev[a][1]
                        nl, no = name_of(ov[b][2], clef)
                        if not 0 <= no <= 9:
                            continue
                        hd.letter, hd.octave = nl, no
                        e_left.remove(a)
                        o_left.remove(b)
            # add: a sure head of ours the old column lacks
            if "add" in opts:
                for b in list(o_left):
                    ou, oh, opl = ov[b]
                    if not sure(oh):
                        continue
                    mates = [pl for u, _, pl in ov if u is ou and pl != opl]
                    target = None
                    for u, _, pl in ev:
                        if pl in mates:
                            target = u
                            break
                    if target is None and "join" in opts:
                        # h2d: the head joins the old unit of its column and pentagrama (same stem side if two), and takes its figure, puntillos and grupo
                        us = []
                        for u, _, _ in ev:
                            if u not in us:
                                us.append(u)
                        for u, _, _ in ecol_units(ecol, staff):
                            if u not in us:
                                us.append(u)
                        if us:
                            side = [u for u in us if u.stem == ou.stem and ou.stem is not None]
                            pool = side or us
                            target = min(pool, key=lambda u: min([abs(pl - opl) for u2, _, pl in ev if u2 is u] or [99]))
                    if target is None and "join" not in opts:
                        # a unit with the same stem side and the nearest place, when we think a chord
                        near = [(min(abs(pl - opl) for u2, _, pl in ev if u2 is u), k) for k, (u, _, _) in enumerate(ev)]
                        if near and len(ou.heads) > 1:
                            target = ev[min(near)[1]][0]
                    letter, octave = name_of(opl, clef)
                    if not 0 <= octave <= 9:
                        continue
                    nh = Head(letter, octave, oh.sign)
                    if target is not None:
                        if any(h.letter == nh.letter and h.octave == nh.octave for h in target.heads):
                            o_left.remove(b)
                            continue
                        target.heads.append(nh)
                        target.heads.sort(key=lambda h: h.step)
                    else:
                        nu = Unit(heads=[nh], figure=ou.figure, dots=ou.dots, stem=ou.stem if ou.figure > 1 else None, size=ou.size)
                        ecol.parts.setdefault(staff, []).append(nu)
                    o_left.remove(b)
            # drop: an old head with no head of ours, when the net sees nothing there
            if "drop" in opts:
                x = getattr(ocol, "x", None)
                si = names.index(staff)
                for a in e_left:
                    if x is not None and net_none(det, si, ev[a][2], x):
                        u, h, _ = ev[a]
                        if len(u.heads) > 1 and h in u.heads:
                            u.heads.remove(h)
                        elif len(u.heads) == 1 and u.grupo is None and u in ecol.parts.get(staff, []):
                            ecol.parts[staff].remove(u)
        # keep the parts in the order of the context
        ecol.parts = {s: ecol.parts[s] for s in names if s in ecol.parts and ecol.parts[s]}
    lines = list(E.lines)
    for pos, _, col in sorted(new_after, key=lambda t: (-t[0], -t[1])):
        lines.insert(pos + 1, col)
    return Annotation(staves=E.staves, key=E.key, lines=lines)


def read(crops, images_root: Path, **options) -> dict[str, str]:
    import cv2

    from lab.ocrs import layer1_net as N

    L.VERSION["conf"] = True
    cache = os.environ.get("AITU_L1_MAPS")
    folder = Path(os.environ.get("AITU_L1H_E00C", ""))
    net = None
    out = {}
    for c in crops:
        try:
            img = cv2.imread(str(L.find_image(c, images_root)), cv2.IMREAD_GRAYSCALE)
            row = L.crop_row(c.id)
            f = Path(cache) / f"{c.id}.npz" if cache else None
            if f is not None and f.is_file():
                maps = N.load_maps(f)
            else:
                if net is None:
                    net = N.load_net(os.environ.get("AITU_L1_NET") or N.D3L)
                maps = N.run_net(net, img)
            det = L.build_det(img, row, maps, c.ctx)
            O = A.assemble(det, c.ctx) if det is not None else None
            ours = write(O, counts="short") if O is not None else None
            ef = folder / f"{c.id}.ann"
            if det is None or not ef.is_file():
                if ours is not None:
                    out[c.id] = ours
                continue
            E = parse(ef.read_text())
            try:
                text = write(merge2(E, O, det), counts="short")
                bad = [p for p in validate(parse(text)) if p.level == "error"]
            except Exception:  # noqa: BLE001
                bad = True
            out[c.id] = ef.read_text() if bad else text
        except Exception as exc:  # noqa: BLE001
            print(f"layer1_hybrid2: {c.id} failed: {exc!r}")
    return out
