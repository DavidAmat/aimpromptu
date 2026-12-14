# Copied from aitu-backend/ocr/lab/granular/reader/columns.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The columns of the reader from the stem side of each unit (3B.4.17, switch ``read.COLUMNS_STEM``, off by default).

The music rule (the user, gate G7): a chord's column is the place of its stem, the heads on the normal side of the stem; never a head that a
second moved to the other side of the stem, never the alteraciones before it (they take room before the chord, they do not move it).

``columns(reader)`` is ``read._Reader.columns`` with three changes, all through ``stem_heads``:
- the links of rule (b) (heads of two units that overlap sideways by more than half the narrower head) come in two tiers: the links of the
  stem-side heads of both units first (largest overlap first), then the links that need a displaced head (as before). A link of the second tier
  is refused like any other when it would join two members of one grupo or two units of one pentagrama that are not linked: so a displaced head
  places its chord only where the stem side found no partner (schubert sonatas p0132 l3 c3: the left hand stands under the displaced head of a
  down-stem chord; 26 of 196 down-stem and 16 of 185 up-stem chords with a second in scene-8's columns align by the displaced head);
- a nota colgando measures its distance from the stem-side centre of the grupo's members;
- the columns are ordered by the mean centre of their stem-side heads.
Rule (a) (two units of opposite stems a place apart that touch) and the forced links are unchanged. Two more (switches below, on with
``COLUMNS_STEM``): ``VOICES`` (two voices of one pentagrama printed shifted are one column) and ``SECOND_CHAIN`` (a unit linked to one head
of a second side by side is linked to the other). The scene's head boxes are the only input:
an alteración's box never enters (it did not before either).

``stem_heads(u)``: an up stem has its heads on its left and moves the upper head of a second to its right; a down stem has its heads on its right
and moves a head of a second to its left; no stem: as an up stem. A head is displaced when its centre stands more than ``DISPLACED_HEADS`` head
widths from that side AND a head of the same unit stands a place from it (only a second moves a head across the stem). A unit whose heads would
all be displaced keeps them all.
"""

from __future__ import annotations

from collections import defaultdict

from . import read as R

#: A head whose centre stands more than this many head widths from the stem side of its unit (and a place from another of its heads) is
#: printed on the other side of the stem.
DISPLACED_HEADS = 0.5
#: Two voices of one pentagrama (opposite stems) printed shifted against each other: one column when their stem-side heads overlap by more than
#: this share of the narrower head (instead of OVERLAP_HALF). Two notes of one pentagrama played one after the other never overlap; a voice that
#: the engraver moved aside to make room does (scene-8 pairs of gval + gtrain + pdev: one column in the truth at 0.24-0.43, two columns at most 0.12).
VOICES = True
VOICE_OVERLAP = 0.2
#: The heads of a second printed side by side are one column (format 4, test 1) whatever else stands there: a unit of the pentagrama linked to
#: one of them by an overlap (rule b; not a shared head) is linked to the other (a redonda beside a blanca that a dotted blanca of the other
#: voice overlaps; a head of a chord that the detector left as a unit of its own beside its chord).
SECOND_CHAIN = True


def stem_heads(u) -> list:
    """The heads of a unit (``read._U``) on the normal side of its stem."""
    hs = list(u.heads)
    if len(hs) < 2:
        return hs
    w = sorted(h.w for h in hs)[len(hs) // 2]
    side = max(h.cx for h in hs) if u.up is False else min(h.cx for h in hs)
    keep = []
    for h in hs:
        far = abs(h.cx - side) > DISPLACED_HEADS * w
        second = any(o is not h and abs(o.place - h.place) == 1 for o in hs)
        if not (far and second):
            keep.append(h)
    return keep or hs


def stem_cx(u) -> float:
    hs = stem_heads(u)
    return sum(h.cx for h in hs) / len(hs)


def col_x(col) -> float:
    """Where a column stands in the left to right order: the mean x of its stem-side heads."""
    hs = [h for u in col for h in stem_heads(u)]
    return sum(h.cx for h in hs) / len(hs)


def _best_overlap(ha: list, hb: list) -> float:
    """The largest sideways overlap of two heads (their boxes and the boxes of a dropped same-note head), as a share of the narrower one."""
    best = 0.0
    for a in ha:
        for b in hb:
            for ab in [a.box] + a.extra:
                for bb in [b.box] + b.extra:
                    ov = min(ab[2], bb[2]) - max(ab[0], bb[0])
                    narrow = max(min(ab[2] - ab[0], bb[2] - bb[0]), 1.0)
                    best = max(best, ov / narrow)
    return best


def columns(self) -> list[list]:
    """``read._Reader.columns`` with the stem-side heads (module doc). ``self`` is the ``_Reader``."""
    sp = self.sp
    us = self.units
    n = len(us)
    parent = list(range(n))
    side = [stem_heads(u) for u in us]

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    members: dict[int, list[int]] = {i: [i] for i in range(n)}
    direct: list[set[int]] = [set() for _ in range(n)]

    def link(i, j):
        direct[i].add(j)
        direct[j].add(i)

    sec: list[set[int]] = [set() for _ in range(n)]  # the links of rule (a): heads of a second side by side
    ovl: list[set[int]] = [set() for _ in range(n)]  # the links of rule (b): heads on one vertical line (not a shared head, not a stem)

    def linked(i, j):
        if j in direct[i]:
            return True
        common = direct[i] & direct[j]
        if any(us[c].pent != us[i].pent for c in common):
            return True
        return SECOND_CHAIN and any((c in sec[i] and c in ovl[j]) or (c in sec[j] and c in ovl[i]) for c in common)

    def can_merge(a, b):
        for i in members[a]:
            for j in members[b]:
                ui, uj = us[i], us[j]
                if ui.gkey and ui.gkey == uj.gkey and ui.member != uj.member:
                    return False
                if ui.pent == uj.pent and not linked(i, j):
                    return False
        return True

    def union(i, j, force=False):
        a, b = find(i), find(j)
        if a == b:
            return
        if not force and not can_merge(a, b):
            return
        parent[b] = a
        members[a] += members.pop(b)

    by_member: dict[tuple, list[int]] = defaultdict(list)
    by_head: dict[str, list[int]] = defaultdict(list)
    for i, u in enumerate(us):
        if u.member:
            by_member[u.member].append(i)
        for h in u.heads:
            by_head[h.id].append(i)
    for grp in list(by_member.values()) + list(by_head.values()):
        for j in grp[1:]:
            link(grp[0], j)
            union(grp[0], j, force=True)

    seconds, overlaps = [], []
    own_pairs: list[tuple[int, int]] = []
    for i in range(n):
        for j in range(i + 1, n):
            ui, uj = us[i], us[j]
            if ui.gkey and ui.gkey == uj.gkey and ui.member != uj.member:
                continue
            same_pent = ui.pent == uj.pent
            if same_pent and (ui.kind == "adorno") != (uj.kind == "adorno"):
                continue
            second = False
            stem_ov = _best_overlap(side[i], side[j])
            all_ov = stem_ov if len(side[i]) == len(ui.heads) and len(side[j]) == len(uj.heads) else _best_overlap(ui.heads, uj.heads)
            tier = 0 if stem_ov > R.OVERLAP_HALF else 1
            best_ov = stem_ov if tier == 0 else all_ov
            for a in ui.heads:  # rule (a): every head (a second between two voices is printed side by side)
                for b in uj.heads:
                    if same_pent and abs(a.place - b.place) == 1 and (ui.up is None or uj.up is None or ui.up != uj.up):
                        gap = max(a.box[0], b.box[0]) - min(a.box[2], b.box[2])
                        if gap <= R.TOUCH_SS * sp and abs(a.cx - b.cx) <= R.SECOND_DX_HEADS * max(a.w, b.w):
                            second = True
            if second:
                seconds.append((i, j))
                link(i, j)
                sec[i].add(j)
                sec[j].add(i)
            if VOICES and same_pent and not second and ui.up is not None and uj.up is not None and ui.up != uj.up and ui.kind != "adorno" and uj.kind != "adorno" \
                    and R.OVERLAP_HALF >= stem_ov > VOICE_OVERLAP:
                tier, best_ov = 0, R.OVERLAP_HALF + 1e-6 * stem_ov  # a shifted voice: linked as an overlap of the stem side, after the real ones
            if R.ADORNO_OWN_COLUMN and best_ov > R.OVERLAP_HALF and (ui.kind == "adorno") != (uj.kind == "adorno") and (uj if ui.kind == "adorno" else ui).figure < R.ADORNO_OWN_FIGURE:
                own_pairs.append((i, j) if ui.kind == "adorno" else (j, i))
                best_ov = 0.0
            if best_ov > R.OVERLAP_HALF and (R.ADORNO_JOINS_OTHER or not (ui.kind == "adorno" or uj.kind == "adorno")):
                overlaps.append((tier, -best_ov, i, j))
                link(i, j)
                if not {h.id for h in ui.heads} & {h.id for h in uj.heads}:
                    ovl[i].add(j)
                    ovl[j].add(i)
    for i, j in seconds:
        union(i, j)
    for _, _, i, j in sorted(overlaps):
        union(i, j)

    stems_of: dict[tuple, list[int]] = defaultdict(list)
    for i, u in enumerate(us):
        if u.kind == "grupo" and u.gkey:
            stems_of[(u.gkey, u.pent)].append(i)
    cx = [stem_cx(u) for u in us]
    for i, u in enumerate(us):
        if u.kind not in ("figura", "orphan") or len(members[find(i)]) > 1:
            continue
        best = None
        for (gk, pent), idxs in stems_of.items():
            if pent != u.pent:
                continue
            idxs = sorted(idxs, key=lambda k: cx[k])
            for a, b in zip(idxs, idxs[1:]):
                if cx[a] < cx[i] < cx[b]:
                    for k in (a, b):
                        d = abs(cx[i] - cx[k])
                        if best is None or d < best[0]:
                            best = (d, k)
        if best is not None and best[0] <= R.COLGANDO_HEADS * u.hw:
            link(i, best[1])
            union(i, best[1])

    cols = [[us[i] for i in sorted(m)] for m in members.values()]
    cols.sort(key=col_x)
    cols = R._grace_order(cols)
    if own_pairs:
        cols = self._own_after(cols, us, own_pairs)
    return cols
