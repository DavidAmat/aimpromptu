"""Tests of the reader `lab/granular/reader/read.py` (3B.3.2): small hand-built scenes, one test per rule of the README section 4, the
`boxes.json` line indices and a round trip on 5 train truths. No image, no model."""

from __future__ import annotations

from pathlib import Path

import pytest

from aitu_ocr.annotation import Mark, parse, resolve, validate, write
from aitu_ocr.metrics import compare
from lab.granular.reader.read import crop_bounds, ctx_of, read

CTX = "ctx U=treble L=bass key=0"
SP = 24
HW = 28  # head width
STAFF_GAP = 400


# ------------------------------------------------------------------------------------------------ a scene builder


class SB:
    """Builds a scene (the JSON of lab/granular/scene/README.md section 3) from a few heads and units; x is a head's centre."""

    def __init__(self, small=(), width=3000, n=2):
        self.sc = {"image": {"kind": "crop", "id": "t", "crop": "t", "size": [width, 1000], "space": 24, "shift": [0, 0]},
                   "staffs": [], "compases": [], "bars": [], "heads": [], "grupos": [], "figuras": [], "adornos": [], "orphans": [],
                   "silencios": [], "alteraciones": [], "puntillos": [], "numeros": [], "claves": [], "armaduras": [], "octavas": [],
                   "trinos": []}
        for k in range(n):
            top = self.top(k)
            self.sc["staffs"].append({"index": k, "role": "upper" if k == 0 else "lower", "small": k in small, "x0": 0, "x1": width,
                                      "lines": [[0] + [top + 24 * i for i in range(5)], [width] + [top + 24 * i for i in range(5)]]})
        self.n = {"h": 0, "g": 0, "f": 0, "a": 0, "s": 0, "al": 0}

    @staticmethod
    def top(pent):
        return 200 + STAFF_GAP * pent

    def y(self, pent, place):
        return self.top(pent) + 96 - 12 * place

    def _id(self, k):
        i = f"{k}{self.n[k]}"
        self.n[k] += 1
        return i

    def head(self, cx, place, pent=0, small=False, hollow=None, est=False):
        hid = self._id("h")
        w = 18 if small else HW
        yy = self.y(pent, place)
        self.sc["heads"].append({"id": hid, "box": [cx - w / 2, yy - w * 0.43, cx + w / 2, yy + w * 0.43], "pentagrama": pent, "place": place,
                                 "hollow": hollow, "small": small, "score": 0.99, "owner": "orphan", "of": None, "est": est})
        return hid

    def hbox(self, hid):
        return next(h for h in self.sc["heads"] if h["id"] == hid)["box"]

    def _own(self, ids, owner, of):
        for h in self.sc["heads"]:
            if h["id"] in ids and h["owner"] == "orphan":
                h["owner"], h["of"] = owner, of

    def palo(self, ids, up):
        bs = [self.hbox(i) for i in ids]
        x = max(b[2] for b in bs) - 2 if up else min(b[0] for b in bs) + 2
        y0, y1 = min(b[1] for b in bs), max(b[3] for b in bs)
        return [x - 1.5, y0 - 80, x + 1.5, y1] if up else [x - 1.5, y0, x + 1.5, y1 + 80]

    def fig(self, ids, figure, up=None, same_note=False):
        fid = self._id("f")
        self._own(ids, "figura", fid)
        palo = self.palo(ids, up) if up is not None else None
        self.sc["figuras"].append({"id": fid, "box": [0, 0, 1, 1], "heads": list(ids), "palo": palo, "up": up,
                                   "ganchos": {8: 1, 16: 2, 32: 3, 64: 4}.get(figure, 0), "figure": figure, "same_note": same_note,
                                   "pentagrama": 0, "score": 0.99})
        return fid

    def grupo(self, members):
        """members: [(ids, up, left, right)] left to right."""
        gid = self._id("g")
        ms = []
        for ids, up, left, right in members:
            self._own(ids, "grupo", gid)
            ms.append({"palo": self.palo(ids, up), "up": up, "heads": list(ids), "left": left, "right": right,
                       "figure": {1: 8, 2: 16, 3: 32, 4: 64}.get(max(left, right), 8)})
        xs = [self.hbox(i) for m in members for i in m[0]]
        self.sc["grupos"].append({"id": gid, "box": [min(b[0] for b in xs), min(b[1] for b in xs) - 80, max(b[2] for b in xs), max(b[3] for b in xs) + 80],
                                  "members": ms, "score": 0.99})
        return gid

    def adorno(self, kind, members, slash=False, in_time=False):
        """members: [(ids, up, figure)]."""
        aid = self._id("a")
        ms = []
        for ids, up, figure, *lr in members:
            self._own(ids, "adorno", aid)
            ms.append({"heads": list(ids), "palo": self.palo(ids, up), "up": up, "figure": figure,
                       "ganchos": {8: 1, 16: 2, 32: 3, 64: 4}.get(figure, 0)})
            if lr:
                ms[-1]["left"], ms[-1]["right"] = lr
        self.sc["adornos"].append({"id": aid, "box": [0, 0, 1, 1], "kind": kind, "slash": slash, "members": ms, "in_time": in_time, "score": 0.9})
        return aid

    def sign(self, kind, near, gap=6, head=True, place=None, pent=0, dy=0):
        b = self.hbox(near)
        h = next(h for h in self.sc["heads"] if h["id"] == near)
        self.sc["alteraciones"].append({"id": self._id("al"), "box": [b[0] - gap - 12, (b[1] + b[3]) / 2 - 24 + dy, b[0] - gap, (b[1] + b[3]) / 2 + 24 + dy],
                                        "kind": kind, "small": False, "parens": False, "pentagrama": h["pentagrama"],
                                        "place": h["place"] if place is None else place, "head": near if head else None, "score": 0.9})

    def dot(self, head, order=1, of="nota", silencio=None, box=None):
        b = self.hbox(head) if head else None
        box = box or [b[2] + 8, (b[1] + b[3]) / 2 - 3, b[2] + 14, (b[1] + b[3]) / 2 + 3]
        self.sc["puntillos"].append({"box": box, "of": of, "head": head if of == "nota" else None, "silencio": silencio, "order": order,
                                     "pentagrama": 0, "score": 0.9})

    def bar(self, x, kind="normal"):
        self.sc["bars"].append({"x": x, "kind": kind, "joined": True, "score": None})

    def clef(self, x, pent, kind):
        yy = self.top(pent) + 48
        self.sc["claves"].append({"id": self._id("s"), "box": [x - 20, yy - 60, x + 20, yy + 60], "kind": kind, "small": False, "pentagrama": pent, "score": 0.9})

    def key(self, x, pent, kind, count):
        yy = self.top(pent) + 48
        self.sc["armaduras"].append({"box": [x, yy - 40, x + 12 * max(count, 1), yy + 40], "kind": kind, "count": count, "signs": [], "pentagrama": pent, "score": 0.9})

    def octava(self, kind, x0, x1, pent=0, has_start=True, has_end=True):
        yy = self.top(pent) - 60
        self.sc["octavas"].append({"kind": kind, "numero": [x0, yy - 10, x0 + 30, yy + 10], "linea": [x0 + 30, yy, x1, yy + 2], "x0": x0, "x1": x1,
                                   "has_start": has_start, "has_end": has_end, "hook": has_end, "pentagrama": pent, "side": "above", "score": 0.9})

    def trino(self, head, kind="tr", wave_to=None, alt=None, pent=0):
        b = self.hbox(head)
        wave = [b[2], b[1] - 40, wave_to, b[1] - 20] if wave_to else None
        self.sc["trinos"].append({"box": [b[0], b[1] - 45, b[2], b[1] - 20] if not wave else [b[0], b[1] - 45, wave_to, b[1] - 20], "kind": kind, "wave": wave,
                                  "head": head, "alteracion": {"box": [0, 0, 1, 1], "kind": alt} if alt else None, "pentagrama": pent, "score": 0.9})

    def silencio(self, cx, kind, pent=0, y=None, hang=None, puntillo=False, w=24):
        top = self.top(pent)
        if kind == "redonda-o-blanca":
            box = [cx - 14, top + 24, cx + 14, top + 36] if hang else [cx - 14, top + 36, cx + 14, top + 48]  # hangs from line 2 / sits on line 3
        else:
            box = [cx - w / 2, top + 20, cx + w / 2, top + 76]
        self.sc["silencios"].append({"id": self._id("s"), "box": box, "kind": kind, "puntillo": [cx + 14, top + 50, cx + 20, top + 56] if puntillo else None,
                                     "pentagrama": pent, "score": 0.9})

    def numero(self, grupo, n):
        self.sc["numeros"].append({"box": [100, 50, 130, 80], "n": n, "bracket": None, "grupo": grupo, "pentagrama": 0, "score": 0.9})


def rd(sb, ctx=CTX, lo=0.0, hi=2900.0):
    ann, boxes = read(sb.sc, ctx, lo, hi)
    assert not boxes.get("error"), boxes.get("error")
    assert [p for p in validate(ann) if p.level == "error"] == []
    return ann, boxes


def lines(sb, ctx=CTX, lo=0.0, hi=2900.0):
    ann, _ = rd(sb, ctx, lo, hi)
    return write(ann, counts="short").splitlines()[2:]


# ------------------------------------------------------------------------------------------------ 1-3. names, clefs, orphans


def test_names_by_clef_and_ctx():
    sb = SB()
    sb.head(300, 0)  # treble bottom line: E4
    sb.head(300, 0, pent=1)  # bass bottom line: G2
    sb.head(500, 8, pent=1)  # bass top line: A3
    assert lines(sb) == ["U: E4:4 L: G2:4", "L: A3:4"]
    # a ctx with two clefs of fa: names follow the ctx, not a computed pitch
    assert lines(sb, ctx="ctx U=bass L=bass key=0")[0] == "U: G2:4 L: G2:4"


def test_clef_change_in_the_crop_renames_the_following_heads():
    sb = SB()
    sb.head(300, 2)  # G4
    sb.clef(450, 0, "clave-de-fa")
    sb.head(600, 2)  # with the clef of fa: B2
    assert lines(sb) == ["U: G4:4", "clef U bass", "U: B2:4"]


def test_small_staffs_take_the_small_names():
    sb = SB(small=(1,))
    sb.head(300, 0)
    sb.head(300, 0, pent=1)
    ann, _ = rd(sb, ctx="ctx U=treble X=bass,small key=0")
    assert write(ann).splitlines()[2] == "U: E4:4 X: G2:4"  # no `sm` on the notes of a small pentagrama


def test_orphan_head_is_a_unit_hollow_one_filled_four():
    sb = SB()
    sb.head(300, 0, hollow=True)
    sb.head(500, 2, hollow=False)
    assert lines(sb) == ["U: E4:1", "U: G4:4"]


# ------------------------------------------------------------------------------------------------ 4. signs


def test_sign_with_its_own_head():
    sb = SB()
    h = sb.head(300, 6)
    sb.sign("sostenido", h)
    h2 = sb.head(500, 6)
    sb.sign("doble-bemol", h2)
    assert lines(sb) == ["U: #D5:4", "U: bbD5:4"]


@pytest.mark.parametrize("kind,text", [("sostenido", "#"), ("bemol", "b"), ("becuadro", "n"), ("doble-sostenido", "x"), ("doble-bemol", "bb")])
def test_sign_kinds(kind, text):
    sb = SB()
    sb.sign(kind, sb.head(300, 4))
    assert lines(sb) == [f"U: {text}B4:4"]


def test_staggered_chord_signs_with_no_head_go_to_their_place():
    sb = SB()
    hs = [sb.head(300, p) for p in (0, 4, 8)]  # E4, B4, F5 in one chord
    sb.fig(hs, 4, up=True)
    # signs stand at their own place, staggered left by 1.2, 2.4, 3.6 spaces
    for k, (place, kind) in enumerate([(0, "sostenido"), (8, "bemol"), (4, "becuadro")]):
        bx = sb.hbox(hs[{0: 0, 4: 1, 8: 2}[place]])
        sb.sc["alteraciones"].append({"id": f"x{k}", "box": [bx[0] - (k + 1) * 28 - 10, bx[1] - 6, bx[0] - (k + 1) * 28, bx[3] + 6], "kind": kind,
                                      "small": False, "parens": False, "pentagrama": 0, "place": place, "head": None, "score": 0.9})
    assert lines(sb) == ["U: #E4,nB4,bF5:4 up"]


def test_two_signs_on_one_head_keep_the_nearer_the_other_goes_on():
    sb = SB()
    h1 = sb.head(300, 4)
    h2 = sb.head(300, 6)
    sb.fig([h1, h2], 4, up=True)
    sb.sign("sostenido", h1, gap=4)
    sb.sign("bemol", h1, gap=40, head=True, dy=-24 - 13)  # the detector gave both signs the same head; the second stands at the height of the head above
    assert lines(sb) == ["U: #B4,bD5:4 up"]


def test_sign_too_far_or_without_head_is_skipped():
    sb = SB()
    sb.head(300, 4)
    sb.sc["alteraciones"].append({"id": "far", "box": [10, 0, 30, 40], "kind": "sostenido", "small": False, "parens": False, "pentagrama": 0,
                                  "place": 4, "head": None, "score": 0.9})
    ann, boxes = rd(sb)
    assert write(ann).splitlines()[2] == "U: B4:4"
    assert any(s["what"] == "alteracion" for s in boxes["skipped"])


# ------------------------------------------------------------------------------------------------ 5. dots


def test_dots_largest_order_of_the_heads():
    sb = SB()
    h1, h2 = sb.head(300, 2), sb.head(300, 4)
    sb.fig([h1, h2], 4, up=True)
    sb.dot(h1, 1)
    sb.dot(h2, 1)
    h3 = sb.head(500, 2)
    sb.fig([h3], 4, up=True)
    sb.dot(h3, 1)
    sb.dot(h3, 2)
    assert lines(sb) == ["U: G4,B4:4. up", "U: G4:4.. up"]


def test_puntillo_of_a_silencio_is_no_dot_of_a_note():
    sb = SB()
    h = sb.head(300, 2)
    sb.fig([h], 4, up=True)
    sb.dot(None, 1, of="silencio", box=[330, 150, 336, 156])
    assert lines(sb) == ["U: G4:4 up"]


def test_puntillo_with_no_head_goes_to_the_head_at_its_left():
    sb = SB()
    h = sb.head(300, 2)
    sb.fig([h], 4, up=True)
    b = sb.hbox(h)
    sb.sc["puntillos"].append({"box": [b[2] + 8, (b[1] + b[3]) / 2 - 3, b[2] + 14, (b[1] + b[3]) / 2 + 3], "of": "nota", "head": None, "order": 1, "pentagrama": 0, "score": 0.9})
    assert lines(sb) == ["U: G4:4. up"]


# ------------------------------------------------------------------------------------------------ 6. figures and counts


def test_figures_of_a_figura_and_tags():
    sb = SB()
    sb.fig([sb.head(200, 2)], 8, up=True)
    sb.fig([sb.head(350, 2)], 2, up=False)
    sb.fig([sb.head(500, 2, hollow=True)], 1)
    sb.fig([sb.head(650, 2)], 4, up=None)
    sb.fig([sb.head(800, 2)], 16, up=False)
    assert lines(sb) == ["U: G4:8 up", "U: G4:2 dn", "U: G4:1", "U: G4:4", "U: G4:16 dn"]


def test_grupo_short_form_and_figure_from_the_counts():
    sb = SB()
    hs = [sb.head(200 + 100 * k, 2 + k) for k in range(3)]
    sb.grupo([([hs[0]], True, 0, 2), ([hs[1]], True, 2, 2), ([hs[2]], True, 2, 0)])
    assert lines(sb) == ["U: G4:16 up b1", "U: A4:16 up b1", "U: B4:16 up b1"]


def test_grupo_long_counts_subgrupo_short_line_and_cut_grupos():
    sb = SB()
    hs = [sb.head(200 + 100 * k, 2) for k in range(4)]
    sb.grupo([([hs[0]], True, 0, 2), ([hs[1]], True, 2, 1), ([hs[2]], True, 1, 2), ([hs[3]], True, 2, 0)])
    out = lines(sb)
    assert out[1].endswith("b1=2/1") and out[2].endswith("b1=1/2")
    # a grupo that goes on outside the crop: the first unit has a left count, the last a right count
    sb = SB()
    hs = [sb.head(200 + 100 * k, 2) for k in range(2)]
    sb.grupo([([hs[0]], True, 1, 1), ([hs[1]], True, 1, 1)])
    assert lines(sb) == ["U: G4:8 up b1=1/1", "U: G4:8 up b1=1/1"]


def test_a_grupo_cut_by_the_crop_keeps_the_members_inside():
    sb = SB()
    hs = [sb.head(200 + 100 * k, 2) for k in range(4)]
    sb.grupo([([hs[0]], True, 0, 1), ([hs[1]], True, 1, 1), ([hs[2]], True, 1, 1), ([hs[3]], True, 1, 0)])
    out = lines(sb, lo=250.0, hi=2900.0)  # the first member is outside
    assert out == ["U: G4:8 up b1=1/1", "U: G4:8 up b1", "U: G4:8 up b1"]


def test_a_grupo_with_one_stem_in_the_crop_and_no_counts_is_a_figura():
    sb = SB()
    h = sb.head(300, 2)
    sb.grupo([([h], True, 0, 0)])
    assert lines(sb) == ["U: G4:8 up"]


def test_chord_unit_heads_low_to_high():
    sb = SB()
    hs = [sb.head(300, p) for p in (8, 0, 4)]
    sb.fig(hs, 4, up=True)
    assert lines(sb) == ["U: E4,B4,F5:4 up"]


def test_head_in_two_grupos_is_written_with_equals_in_the_second_unit():
    sb = SB()
    c5 = sb.head(300, 5)  # one head, two stems: one dn to the lower grupo, one up to the upper grupo
    low = sb.head(450, 3)
    high = sb.head(600, 9)
    sb.grupo([([c5], False, 0, 2), ([low], False, 2, 0)])
    sb.grupo([([c5], True, 0, 1), ([high], True, 1, 0)])
    out = lines(sb)
    # the unit with the lowest head first, then the stem up; the second unit writes the head with `=`
    assert out == ["U: C5:8 up b1 =C5:16 dn b2", "U: A4:16 dn b2", "U: G5:8 up b1"]


def test_head_in_a_grupo_and_in_a_figura_is_written_once_in_the_grupo():
    sb = SB()
    h = sb.head(300, 2)
    h2 = sb.head(450, 2)
    sb.grupo([([h], False, 0, 1), ([h2], False, 1, 0)])
    sb.fig([h], 4, up=True)  # a held note under the grupo: same head, plain stem
    assert lines(sb) == ["U: G4:8 dn b1", "U: G4:8 dn b1"]


def test_same_note_printed_twice_is_written_once_with_the_shorter_figure():
    sb = SB()
    a = sb.head(300, 2, hollow=True)
    b = sb.head(300 + 28, 2)
    sb.fig([a], 2, up=True, same_note=True)
    sb.fig([b], 8, up=False, same_note=True)
    sb.dot(a, 1)  # the dot of the longer one is dropped
    sb.head(300, 0, pent=1)  # a head of the other hand under either head is in that column
    assert lines(sb) == ["U: G4:8 dn L: G2:4"]


# ------------------------------------------------------------------------------------------------ 7. columns


def test_columns_across_hands_overlap_more_or_less_than_half():
    sb = SB()
    sb.head(300, 4)
    sb.head(300 + 10, 4, pent=1)  # overlaps 18 of 28: one column
    sb.head(500, 4)
    sb.head(500 + 14, 4, pent=1)  # overlaps exactly 14 of 28: half is not more than half: two columns
    assert lines(sb) == ["U: B4:4 L: D3:4", "U: B4:4", "L: D3:4"]


def test_a_head_with_a_gap_to_every_head_of_the_other_pentagrama_is_a_column_of_its_own():
    sb = SB()
    sb.head(300, 4)
    sb.head(300 + 40, 4, pent=1)
    assert lines(sb) == ["U: B4:4", "L: D3:4"]


def test_seconds_that_touch_are_one_column_two_voices():
    sb = SB()
    a = sb.head(300, 12)
    b = sb.head(300 + 28, 11)  # a second apart, side by side, touching, x centres 28 apart (overlap 0)
    sb.fig([a], 8, up=True)
    sb.fig([b], 16, up=False)
    assert lines(sb) == ["U: B5:16 dn C6:8 up"]


def test_two_voices_in_one_column_lowest_head_first_then_stem_up():
    sb = SB()
    a = sb.head(300, 8)
    b = sb.head(300, 2)
    sb.fig([a], 4, up=True)
    sb.fig([b], 2, up=False)
    assert lines(sb) == ["U: G4:2 dn F5:4 up"]


def test_heads_of_the_same_hand_in_different_places_far_apart_are_two_columns():
    sb = SB()
    sb.head(300, 4)
    sb.head(340, 5)  # centres 40 apart, gap 12: not touching
    assert lines(sb) == ["U: B4:4", "U: C5:4"]


def test_nota_colgando_goes_to_the_nearer_column_of_the_grupo():
    sb = SB()
    a, b, c = sb.head(300, 6), sb.head(420, 6), sb.head(540, 6)
    sb.grupo([([a], True, 0, 1), ([b], True, 1, 1), ([c], True, 1, 0)])
    near = sb.head(420 + 24, 10)  # between the 2nd and 3rd stem, 24 px from the 2nd (at most one head width): its column
    sb.fig([near], 4, up=True)
    far = sb.head(300 + 60, 12)  # 60 px from the 1st and from the 2nd: both farther than a head width: a column of its own
    sb.fig([far], 4, up=True)
    assert lines(sb) == ["U: D5:8 up b1", "U: C6:4 up", "U: D5:8 up b1 A5:4 up", "U: D5:8 up b1"]


def test_adorno_has_a_column_of_its_own_also_over_a_note_of_its_pentagrama():
    sb = SB()
    g = sb.head(300 + 3, 8, small=True)
    sb.adorno("figura", [([g], True, 8)])
    n = sb.head(300, 4)
    sb.fig([n], 4, up=True)
    assert lines(sb) == ["U: F5:8 up gr", "U: B4:4 up"] or lines(sb) == ["U: B4:4 up", "U: F5:8 up gr"]
    assert len(lines(sb)) == 2


def test_adorno_over_a_head_of_another_pentagrama_is_in_its_column():
    sb = SB()
    g = sb.head(300, 8, small=True)
    sb.adorno("figura", [([g], True, 16)], slash=False)
    sb.fig([sb.head(300 + 2, 4, pent=1)], 4, up=True)
    assert lines(sb) == ["U: F5:16 up gr L: D3:4 up"]


# ------------------------------------------------------------------------------------------------ 8. tags: gr, gr/, sm


def test_gr_gr_slash_and_grupo_of_adornos():
    sb = SB()
    sb.adorno("figura", [([sb.head(200, 8, small=True)], True, 8)])
    sb.adorno("figura", [([sb.head(400, 8, small=True)], True, 8)], slash=True)
    a, b = sb.head(600, 8, small=True), sb.head(650, 6, small=True)
    sb.adorno("grupo", [([a], True, 16), ([b], True, 16)])
    assert lines(sb) == ["U: F5:8 up gr", "U: F5:8 up gr/", "U: F5:16 up b1 gr", "U: D5:16 up b1 gr"]


def test_sm_small_heads_in_time_and_in_a_small_pentagrama():
    sb = SB()
    sb.fig([sb.head(300, 4, small=True)], 4, up=True)
    sb.adorno("figura", [([sb.head(500, 4, small=True)], True, 8)], in_time=True)
    assert lines(sb) == ["U: B4:4 up sm", "U: B4:8 up sm"]


# ------------------------------------------------------------------------------------------------ 9. marks


def test_bars_kinds_and_the_left_edge_bar_is_not_written():
    sb = SB()
    sb.bar(100)  # left edge
    sb.head(300, 4)
    sb.bar(500, "double")
    sb.head(700, 4)
    sb.bar(900, "repeat-end")
    sb.head(1100, 4)
    sb.bar(1300, "final")
    sb.head(1500, 4)
    sb.bar(1700)
    assert lines(sb, lo=100, hi=1700) == ["U: B4:4", "bar double", "U: B4:4", "bar repeat-end", "U: B4:4", "bar final", "U: B4:4", "bar"]


def test_a_repeat_start_after_the_clefs_is_written_and_start_and_none_are_not():
    sb = SB()
    sb.bar(100, "start")
    sb.clef(150, 0, "clave-de-sol")
    sb.clef(150, 1, "clave-de-fa")
    sb.bar(230, "repeat-start")
    sb.head(300, 4)
    sb.bar(500, "none")
    assert lines(sb, lo=100, hi=500) == ["clef U treble", "clef L bass", "bar repeat-start", "U: B4:4"]


def test_clef_marks_come_in_x_order_and_a_clef_before_a_bar_stays_before_it():
    sb = SB()
    sb.head(300, 4)
    sb.clef(450, 0, "clave-de-fa")
    sb.bar(500)
    sb.head(700, 4)
    assert lines(sb, lo=100, hi=500 + 300) == ["U: B4:4", "clef U bass", "bar", "U: D3:4"]


def test_key_mark_once_for_both_hands_the_larger_count_wins():
    sb = SB()
    sb.clef(150, 0, "clave-de-sol")
    sb.clef(150, 1, "clave-de-fa")
    sb.key(190, 0, "bemoles", 3)
    sb.key(190, 1, "bemoles", 3)
    sb.head(400, 4)
    out = lines(sb, lo=100)
    assert out[:3] == ["clef U treble", "clef L bass", "key 3b"]
    sb = SB()
    sb.key(190, 0, "sostenidos", 2)
    sb.key(190, 1, "sostenidos", 3)
    sb.head(400, 4)
    ann, boxes = rd(sb, lo=100)
    assert write(ann).splitlines()[2] == "key 3#" and boxes["notes"]


def test_key_change_cancellation_and_key_zero_and_courtesy_key():
    sb = SB()
    sb.head(300, 4)
    sb.bar(450, "double")
    sb.key(480, 0, "becuadros", 3)  # the cancellation, then the new armadura
    sb.key(480 + 40, 0, "sostenidos", 2)
    sb.key(480, 1, "becuadros", 3)
    sb.key(480 + 40, 1, "sostenidos", 2)
    sb.head(800, 4)
    sb.bar(1000)
    assert lines(sb, ctx="ctx U=treble L=bass key=3b", lo=100, hi=1000) == ["U: B4:4", "bar double", "key 2#", "U: B4:4", "bar"]
    sb = SB()
    sb.head(300, 4)
    sb.bar(450)
    sb.key(480, 0, "becuadros", 3)
    sb.head(800, 4)
    assert lines(sb, ctx="ctx U=treble L=bass key=3b", lo=100, hi=1000) == ["U: B4:4", "bar", "key 0", "U: B4:4"]
    # a courtesy armadura after the last column and the last bar of the crop is not written
    sb = SB()
    sb.head(300, 4)
    sb.bar(450)
    sb.key(480, 0, "bemoles", 1)
    assert lines(sb, lo=100, hi=600) == ["U: B4:4", "bar"]


def test_octava_start_and_end_before_the_first_and_after_the_last_column_of_the_pentagrama():
    sb = SB()
    sb.head(300, 8)
    sb.head(500, 8)
    sb.head(700, 8)
    sb.head(900, 8)
    sb.octava("8va", 500 - 14, 700 + 14)
    assert lines(sb) == ["U: F5:4", "8va U start", "U: F5:4", "U: F5:4", "8va U end", "U: F5:4"]
    # a line that starts or ends outside the crop has only the other mark
    sb = SB()
    sb.head(300, 8)
    sb.head(500, 8)
    sb.octava("8vb", 100, 300 + 14, has_start=False)
    assert lines(sb) == ["U: F5:4", "8vb U end", "U: F5:4"]
    sb = SB()
    sb.head(300, 8)
    sb.head(500, 8)
    sb.octava("15ma", 500 - 14, 2000, has_end=False)
    assert lines(sb) == ["U: F5:4", "15ma U start", "U: F5:4"]


def test_octava_of_the_lower_pentagrama_uses_its_own_columns():
    sb = SB()
    sb.head(300, 8, pent=1)
    sb.head(400, 8)
    sb.head(500, 8, pent=1)
    sb.octava("8vb", 300 - 14, 500 + 14, pent=1)
    assert lines(sb) == ["8vb L start", "L: A3:4", "U: F5:4", "L: A3:4", "8vb L end"]


def test_zzend_after_the_last_column_the_wave_passes():
    sb = SB()
    t = sb.head(300, 4, hollow=True)
    sb.fig([t], 2, up=False)
    sb.trino(t, "tr-zigzag", wave_to=720, alt="becuadro")
    sb.head(500, 0, pent=1)
    sb.head(650, 0, pent=1)
    sb.head(900, 0, pent=1)
    assert lines(sb) == ["U: B4:2 dn trzzn", "L: G2:4", "L: G2:4", "zzend U", "L: G2:4"]
    # a wave that does not pass the next column needs no zzend; a wave that leaves the crop has none
    sb = SB()
    t = sb.head(300, 4, hollow=True)
    sb.fig([t], 2, up=False)
    sb.trino(t, "zigzag", wave_to=340)
    sb.head(500, 0, pent=1)
    assert lines(sb) == ["U: B4:2 dn zz", "L: G2:4"]
    sb = SB()
    t = sb.head(300, 4, hollow=True)
    sb.fig([t], 2, up=False)
    sb.trino(t, "tr-zigzag", wave_to=2000)
    sb.head(500, 0, pent=1)
    assert lines(sb, lo=0, hi=1000) == ["U: B4:2 dn trzz", "L: G2:4"]


def test_rest_columns():
    sb = SB()
    sb.head(300, 4)
    sb.silencio(500, "corchea")
    sb.silencio(500, "semicorchea", pent=1)  # two pentagramas on one vertical line: one line, the shorter figure
    sb.head(700, 4)
    assert lines(sb) == ["U: B4:4", "rest 16", "U: B4:4"]


def test_rest_with_a_head_on_its_vertical_line_is_not_written_and_neither_a_rest_inside_a_grupo():
    sb = SB()
    sb.head(300, 4)
    sb.silencio(300 + 5, "negra", pent=1)  # the other hand rests while the first plays
    a, b = sb.head(500, 4), sb.head(900, 6)
    sb.grupo([([a], True, 0, 1), ([b], True, 1, 0)])
    sb.silencio(700, "corchea")  # inside the x span of the grupo of its pentagrama
    sb.silencio(1100, "negra")
    sb.silencio(1100 + 200, "fusa-o-mas-corta", puntillo=True)
    assert lines(sb) == ["U: B4:4", "U: B4:8 up b1", "U: D5:8 up b1", "rest 4", "rest 32."]


def test_rest_in_a_grupo_of_another_pentagrama_is_written():
    sb = SB()
    a, b = sb.head(500, 4, pent=1), sb.head(900, 6, pent=1)
    sb.grupo([([a], True, 0, 1), ([b], True, 1, 0)])
    sb.silencio(700, "corchea", pent=0)
    assert lines(sb) == ["L: D3:8 up b1", "rest 8", "L: F3:8 up b1"]


def test_redonda_or_blanca_rest_by_how_it_stands_on_the_line():
    sb = SB()
    sb.silencio(300, "redonda-o-blanca", hang=True)
    sb.silencio(500, "redonda-o-blanca", hang=False)
    assert lines(sb) == ["rest 1", "rest 2"]


def test_rest_puntillo_by_the_puntillos_list_and_a_slur_piece_is_no_rest():
    sb = SB()
    sb.silencio(300, "corchea")
    sb.sc["silencios"][0]["id"] = "sx"
    sb.sc["puntillos"].append({"box": [330, 100, 336, 106], "of": "silencio", "head": None, "silencio": "sx", "order": 2, "pentagrama": 0, "score": 0.9})
    sb.sc["silencios"].append({"id": "lig", "box": [500, 100, 520, 140], "kind": "ligadura", "puntillo": None, "pentagrama": 0, "score": 0.5})
    assert lines(sb) == ["rest 8.."]


# ------------------------------------------------------------------------------------------------ 10. numbers and trinos


def test_numbers_only_on_a_grupo():
    sb = SB()
    hs = [sb.head(300 + 100 * k, 4) for k in range(3)]
    g = sb.grupo([([hs[0]], True, 0, 1), ([hs[1]], True, 1, 1), ([hs[2]], True, 1, 0)])
    sb.numero(g, 3)
    sb.numero(None, 3)  # a number over notes with no línea gruesa: not written
    f = sb.head(900, 4)
    sb.fig([f], 8, up=True)
    sb.numero(None, 5)
    assert lines(sb) == ["U: B4:8 up b1 t1=3", "U: B4:8 up b1 t1=3", "U: B4:8 up b1 t1=3", "U: B4:8 up"]


def test_trino_tags_and_signs():
    sb = SB()
    a = sb.head(300, 4)
    sb.fig([a], 4, up=True)
    sb.trino(a, "tr", alt="sostenido")
    b = sb.head(500, 4)
    sb.fig([b], 4, up=True)
    sb.trino(b, "zigzag")
    c = sb.head(700, 4, hollow=True)
    sb.fig([c], 2, up=True)
    sb.trino(c, "tr-zigzag", wave_to=730, alt="bemol")
    assert lines(sb) == ["U: B4:4 up tr#", "U: B4:4 up zz", "U: B4:2 up trzzb"]


def test_trino_on_a_unit_of_a_grupo():
    sb = SB()
    a, b = sb.head(300, 4), sb.head(400, 5)
    sb.grupo([([a], True, 0, 2), ([b], True, 2, 0)])
    sb.trino(a, "tr")
    assert lines(sb) == ["U: B4:16 up b1 tr", "U: C5:16 up b1"]


# ------------------------------------------------------------------------------------------------ 11. crop bounds and ctx_of


def test_crop_bounds_compases_half_inside():
    sc = {"compases": [{"x0": 0, "x1": 400}, {"x0": 400, "x1": 800}, {"x0": 800, "x1": 1200}, {"x0": 1200, "x1": 1600}]}
    assert crop_bounds(sc, [350, 0, 900, 100]) == (400, 800)  # 1/8 of the first compás and 1/4 of the third are inside: not half
    assert crop_bounds(sc, [390, 0, 1210, 50]) == (400, 1200)
    assert crop_bounds(sc, [100, 0, 1500, 50]) == (0, 1600)  # 3/4 of the first and of the last
    assert crop_bounds({"compases": []}, [10, 0, 20, 5]) == (10.0, 20.0)
    assert crop_bounds(sc, {"box": [0, 0, 380, 10]}) == (0, 400)


def test_ctx_of_clefs_and_key_in_force():
    sb = SB()
    sb.clef(100, 0, "clave-de-sol")
    sb.clef(100, 1, "clave-de-fa")
    sb.key(140, 0, "bemoles", 3)
    sb.key(140, 1, "bemoles", 3)
    sb.head(400, 4)
    sb.clef(600, 0, "clave-de-fa")
    sb.bar(800, "double")
    sb.key(830, 0, "sostenidos", 2)
    sb.key(830, 1, "sostenidos", 2)
    sb.head(1000, 4)
    names = ["U", "L"]
    assert ctx_of(sb.sc, 0, names) == "ctx U=treble L=bass key=3b"  # the start of the línea: the first clefs and armadura
    assert ctx_of(sb.sc, 500, names) == "ctx U=treble L=bass key=3b"
    assert ctx_of(sb.sc, 700, names) == "ctx U=bass L=bass key=3b"  # a clef change before x
    assert ctx_of(sb.sc, 900, names) == "ctx U=bass L=bass key=2#"
    sb.sc["staffs"][1]["small"] = True
    assert ctx_of(sb.sc, 700, ["U", ("X", True)]) == "ctx U=bass X=bass,small key=3b"
    assert ctx_of(sb.sc, 700) == "ctx U=bass X=bass,small key=3b"


def test_ctx_of_skips_a_footnote_staff():
    sb = SB(small=(2,), n=3)
    sb.clef(100, 0, "clave-de-sol")
    sb.clef(100, 1, "clave-de-fa")
    sb.clef(100, 2, "clave-de-sol")
    sb.head(400, 4)
    assert ctx_of(sb.sc, 500) == "ctx U=treble L=bass X=treble,small key=0"  # a small third staff is named X
    sb.sc["staffs"][2]["extra"] = "footnote"  # added by 3B.4.1: not a pentagrama of the ctx
    assert ctx_of(sb.sc, 500) == "ctx U=treble L=bass key=0"
    assert ctx_of(sb.sc, 500, ["U", "L"]) == "ctx U=treble L=bass key=0"
    sb.sc["staffs"][2]["extra"] = "ossia"  # any other extra staff is named as before
    assert ctx_of(sb.sc, 500) == "ctx U=treble L=bass X=treble,small key=0"


# ------------------------------------------------------------------------------------------------ 12. boxes.json


def test_boxes_json_line_indices_match_the_written_text():
    sb = SB()
    sb.bar(100)
    sb.clef(150, 0, "clave-de-sol")
    sb.key(190, 0, "bemoles", 2)
    a, b = sb.head(300, 0), sb.head(300 + 3, 4, pent=1)
    sb.sign("bemol", a)
    c = sb.head(500, 2)
    sb.bar(700)
    ann, boxes = rd(sb, lo=100, hi=700)
    text = write(ann, counts="short").splitlines()
    assert boxes["crop"] == "t"
    assert len(boxes["heads"]) == 3
    for e in boxes["heads"]:
        line = text[e["line"]]
        assert line.startswith(("U:", "L:")), line
        assert e["name"] in line
        assert e["part"] + ":" in line
        assert e["box"] == next(h["box"] for h in sb.sc["heads"] if h["id"] == e["id"])
    names = {e["id"]: e["name"] for e in boxes["heads"]}
    assert names[a] == "E4" and text[next(e["line"] for e in boxes["heads"] if e["id"] == a)].count("bE4") == 1
    kinds = {e["kind"]: text[e["line"]] for e in boxes["marks"]}
    assert kinds["clef"].startswith("clef U") and kinds["key"].startswith("key") and kinds["bar"] == "bar"
    assert text[0] != "" and text[1].startswith("ctx")  # the lines count from `ann 1` = 0
    # unit and head indices inside a part
    sb = SB()
    h1, h2, h3 = sb.head(300, 8), sb.head(300, 0), sb.head(300, 2)
    sb.fig([h1], 4, up=True)
    sb.fig([h2, h3], 2, up=False)
    ann, boxes = rd(sb)
    by = {e["id"]: e for e in boxes["heads"]}
    assert (by[h2]["unit"], by[h2]["head"]) == (0, 0) and (by[h3]["unit"], by[h3]["head"]) == (0, 1) and (by[h1]["unit"], by[h1]["head"]) == (1, 0)
    assert write(ann).splitlines()[2] == "U: E4,G4:2 dn F5:4 up"


def test_est_flag_and_skipped_are_reported():
    sb = SB()
    sb.head(300, 4, est=True)
    ann, boxes = rd(sb)
    assert boxes["heads"][0]["est"] is True and boxes["skipped"] == []


# ------------------------------------------------------------------------------------------------ 12b. what the perfect scenes taught


def test_keys_of_three_staggered_pentagramas_and_a_stray_one_are_one_mark():
    sb = SB(n=3)
    sb.bar(24)
    sb.clef(60, 0, "clave-de-sol")
    sb.key(130, 2, "sostenidos", 1)  # the clefs differ in width: the armaduras stand 60 px apart ...
    sb.key(191, 1, "sostenidos", 1)
    sb.key(250, 0, "sostenidos", 1)  # ... and the next one 110 px; no bar and no head between them: one printed armadura
    sb.head(500, 4)
    assert lines(sb, ctx="ctx U=treble L=treble X=bass key=1#", lo=24, hi=700) == ["clef U treble", "key 1#", "U: B4:4"]


def test_two_key_changes_with_a_head_between_are_two_marks():
    sb = SB()
    sb.head(300, 4)
    sb.key(400, 0, "sostenidos", 1)
    sb.head(600, 4)
    sb.key(700, 0, "sostenidos", 2)
    sb.head(900, 4)
    assert lines(sb, lo=100, hi=1000) == ["U: B4:4", "key 1#", "U: B4:4", "key 2#", "U: B4:4"]


def test_a_clef_and_a_key_left_of_every_bar_belong_to_the_first_compas():
    sb = SB()
    sb.clef(30, 0, "clave-de-sol")  # the segmenter's first bar stands after the clef
    sb.clef(10, 1, "clave-de-fa")
    sb.key(45, 0, "bemoles", 1)
    sb.bar(56)
    sb.head(300, 4)
    assert lines(sb, ctx="ctx U=treble L=bass key=1b", lo=56, hi=500) == ["clef L bass", "clef U treble", "key 1b", "U: B4:4"]
    # with a bar line left of the clef (a courtesy clef at the end of the previous compás) it is not in the crop
    sb = SB()
    sb.bar(10)
    sb.clef(30, 0, "clave-de-fa")  # the clef and the armadura of the línea start are not those of a crop that starts at the second bar
    sb.key(60, 0, "bemoles", 1)
    sb.bar(200)
    sb.head(400, 4)
    assert lines(sb, ctx="ctx U=bass L=bass key=0", lo=200, hi=500) == ["U: D3:4"]


def test_octava_start_just_left_of_lo_and_before_a_grupo_of_adornos():
    sb = SB()
    sb.head(300, 8)
    sb.head(500, 8)
    sb.octava("8vb", 90, 560)  # its number starts 10 px left of the crop's first bar
    assert lines(sb, lo=100, hi=900) == ["8vb U start", "U: F5:4", "U: F5:4", "8vb U end"]
    sb = SB()
    a, b, c = sb.head(300, 8, small=True), sb.head(340, 9, small=True), sb.head(380, 10, small=True)
    sb.adorno("grupo", [([a], True, 16), ([b], True, 16), ([c], True, 16)])
    sb.head(500, 4)
    sb.octava("8va", 335, 560)  # the number stands over the 2nd small note: the line starts before the first of them
    assert lines(sb) == ["8va U start", "U: F5:16 up b1 gr", "U: G5:16 up b1 gr", "U: A5:16 up b1 gr", "U: B4:4", "8va U end"]


def test_octava_end_leaves_out_a_head_that_the_line_does_not_cover():
    sb = SB()
    sb.head(300, 8)
    sb.head(500, 8)
    sb.head(700, 8)
    sb.octava("8va", 280, 700 + 14 - 8)  # the line ends before the right edge of the last head
    assert lines(sb) == ["8va U start", "U: F5:4", "U: F5:4", "8va U end", "U: F5:4"]


def test_number_over_part_of_a_grupo_covers_the_window_of_n_stems_and_two_numbers_over_one_grupo():
    sb = SB()
    hs = [sb.head(200 + 100 * k, 4) for k in range(6)]
    g = sb.grupo([([h], True, 0 if k == 0 else 1, 0 if k == 5 else 1) for k, h in enumerate(hs)])
    sb.sc["numeros"].append({"box": [150, 50, 180, 80], "n": 3, "bracket": None, "grupo": g, "pentagrama": 0, "score": 0.9})  # over stems 1-3 (x 200-400)
    sb.sc["numeros"].append({"box": [500, 50, 530, 80], "n": 3, "bracket": None, "grupo": g, "pentagrama": 0, "score": 0.9})  # over stems 4-6 (x 500-700)
    out = lines(sb)
    assert [x.split()[-1] for x in out] == ["t1=3", "t1=3", "t1=3", "t2=3", "t2=3", "t2=3"]
    # a bracket says which stems
    sb = SB()
    hs = [sb.head(200 + 100 * k, 4) for k in range(4)]
    g = sb.grupo([([h], True, 0 if k == 0 else 1, 0 if k == 3 else 1) for k, h in enumerate(hs)])
    sb.sc["numeros"].append({"box": [380, 50, 410, 80], "n": 3, "bracket": [190, 60, 420, 90], "grupo": g, "pentagrama": 0, "score": 0.9})
    assert [x.split()[-1] for x in lines(sb)] == ["t1=3", "t1=3", "t1=3", "b1"]


def test_seconds_that_touch_by_a_few_px_are_one_column_but_two_notes_with_the_same_stem_are_not():
    sb = SB()
    a = sb.head(300, 12)
    b = sb.head(300 + 28 + 3, 11)  # the boxes stand 3 px apart
    sb.fig([a], 4, up=True)
    sb.fig([b], 4, up=False)
    assert lines(sb) == ["U: B5:4 dn C6:4 up"]
    sb = SB()
    a = sb.head(300, 12)
    b = sb.head(300 + 28 + 3, 11)
    sb.fig([a], 4, up=True)
    sb.fig([b], 4, up=True)
    assert lines(sb) == ["U: C6:4 up", "U: B5:4 up"]  # two columns, left to right


def test_two_adornos_one_on_the_other_share_a_column():
    sb = SB()
    a, b = sb.head(300, 8, small=True), sb.head(302, 2, small=True)
    sb.adorno("figura", [([a], True, 8)], slash=True)
    sb.adorno("figura", [([b], False, 8)], slash=True)
    assert lines(sb) == ["U: G4:8 dn gr/ F5:8 up gr/"]


def test_adornos_that_close_a_trino_come_after_the_note_they_overlap():
    sb = SB()
    c5 = sb.head(723, 5)  # a semicorchea (normal head 708-738)
    g5, a5 = sb.head(722, 9, small=True), sb.head(743, 10, small=True)  # the small notes start right of its left edge (712, 733)
    sb.fig([c5], 16, up=False)
    sb.adorno("grupo", [([g5], True, 32), ([a5], True, 32)])
    assert lines(sb) == ["U: C5:16 dn", "U: G5:32 up b1 gr", "U: A5:32 up b1 gr"]
    # a small note that starts left of the normal head comes before it
    sb = SB()
    c5 = sb.head(723, 5)
    g5 = sb.head(715, 9, small=True)
    sb.fig([c5], 16, up=False)
    sb.adorno("figura", [([g5], True, 32)])
    assert lines(sb) == ["U: G5:32 up gr", "U: C5:16 dn"]


def test_adorno_members_left_right_counts_make_a_subgrupo():
    sb = SB()
    hs = [sb.head(200 + 60 * k, 8, small=True) for k in range(4)]
    sb.adorno("grupo", [([hs[0]], True, 16, 0, 2), ([hs[1]], True, 16, 2, 1), ([hs[2]], True, 16, 1, 2), ([hs[3]], True, 16, 2, 0)])
    out = lines(sb)
    assert out[1].endswith("b1=2/1 gr") and out[2].endswith("b1=1/2 gr") and out[0].endswith("b1 gr")
    sb = SB()
    sb.adorno("figura", [([sb.head(300, 8, small=True)], True, 8, 0, 0)])  # a figura: 0 / 0
    assert lines(sb) == ["U: F5:8 up gr"]


def test_number_with_heads_or_members_marks_exactly_those_units():
    sb = SB()
    hs = [sb.head(200 + 100 * k, 4) for k in range(5)]
    g = sb.grupo([([h], True, 0 if k == 0 else 1, 0 if k == 4 else 1) for k, h in enumerate(hs)])
    # `heads` wins over the window guess (the number stands over stems 1-3 but says stems 2-4)
    sb.sc["numeros"].append({"box": [150, 50, 180, 80], "n": 3, "bracket": None, "grupo": g, "heads": hs[1:4], "pentagrama": 0, "score": 0.9})
    assert [x.split()[-1] for x in lines(sb)] == ["b1", "t1=3", "t1=3", "t1=3", "b1"]
    sb.sc["numeros"] = [{"box": [150, 50, 180, 80], "n": 3, "bracket": None, "grupo": g, "members": [0, 1, 2], "pentagrama": 0, "score": 0.9}]
    assert [x.split()[-1] for x in lines(sb)] == ["t1=3", "t1=3", "t1=3", "b1", "b1"]
    # heads of notes in no grupo: nothing is written
    sb = SB()
    f = sb.head(300, 4)
    sb.fig([f], 8, up=True)
    sb.sc["numeros"].append({"box": [150, 50, 180, 80], "n": 3, "bracket": None, "grupo": None, "heads": [f], "pentagrama": 0, "score": 0.9})
    assert lines(sb) == ["U: B4:8 up"]


def test_signs_follow_the_height_when_the_scene_gives_the_neighbour_head():
    # a bass chord G2 Bb2 C#3 E3 with its signs staggered left; the detector's `head` of both signs is wrong (the nearest head in pixels)
    sb = SB()
    hs = {p: sb.head(1250 + (25 if p == 3 else 0), p, pent=1) for p in (0, 2, 3, 5)}
    sb.fig(list(hs.values()), 4, up=True)
    y = lambda p: sb.y(1, p)  # noqa: E731
    sb.sc["alteraciones"] += [
        {"id": "f", "box": [1174, y(2) - 33 - 13, 1197, y(2) + 33 - 13], "kind": "bemol", "small": False, "parens": False, "pentagrama": 1, "place": 2, "head": hs[5], "score": 0.9},
        {"id": "s", "box": [1199, y(3) - 31, 1221, y(3) + 31], "kind": "sostenido", "small": False, "parens": False, "pentagrama": 1, "place": 2, "head": hs[2], "score": 0.9}]
    assert lines(sb) == ["L: G2,bB2,#C3,E3:4 up"]


def test_a_crop_in_the_middle_of_a_linea_does_not_write_the_clefs_and_key_of_the_linea_start():
    sb = SB()
    sb.bar(24, "start")
    sb.clef(60, 0, "clave-de-sol")
    sb.clef(60, 1, "clave-de-fa")
    sb.key(120, 0, "bemoles", 2)
    sb.bar(400)
    sb.head(500, 4)
    sb.bar(800)
    ctx = "ctx U=treble L=bass key=2b"
    assert lines(sb, ctx=ctx, lo=400, hi=800) == ["U: B4:4", "bar"]
    assert lines(sb, ctx=ctx, lo=24, hi=800) == ["clef U treble", "clef L bass", "key 2b", "bar", "U: B4:4", "bar"] or lines(sb, ctx=ctx, lo=24, hi=800)[:3] == ["clef U treble", "clef L bass", "key 2b"]


# ------------------------------------------------------------------------------------------------ 13. robustness


@pytest.mark.parametrize("scene", [{}, {"image": {}}, {"staffs": [{"index": 0}], "heads": [{"id": "h", "box": None}]},
                                   {"staffs": [{"index": 0, "x0": 0, "x1": 100, "lines": []}], "heads": [{"id": "h", "box": [0, 0, 10, 10], "pentagrama": 0, "place": "x"}]}])
def test_strange_scenes_never_raise(scene):
    ann, boxes = read(scene, CTX, 0, 100)
    assert [p for p in validate(ann) if p.level == "error"] == []
    assert isinstance(boxes, dict)


def test_strange_units_pass_the_validator():
    sb = SB()
    a, b = sb.head(300, 2), sb.head(300, 2)  # two heads at one place in one unit
    sb.fig([a, b], 4, up=True)
    c, d = sb.head(500, 2), sb.head(600, 3)
    sb.sc["grupos"].append({"id": "gx", "box": [0, 0, 1, 1], "score": 0.9, "members": [
        {"palo": None, "up": None, "heads": [c], "left": 0, "right": 9, "figure": 5}, {"palo": None, "up": None, "heads": [d], "left": 0, "right": 0, "figure": 8}]})
    sb.fig([sb.head(800, 2)], 7, up=True)
    ann, boxes = rd(sb)
    assert len(ann.columns) >= 3


# ------------------------------------------------------------------------------------------------ 14. round trip on train truths

ROOT = Path(__file__).resolve().parents[1]
TRUTHS = [
    "beethoven__piano-compositions-i__p0096__l2__c1",
    "beethoven__sonatas_32__p0361__l1__c1",
    "beethoven__piano_compositions_ii__p0239__l2__c5",
    "brahms__works_2__p0063__l1__c4",
    "beethoven__piano_compositions_ii__p0146__l3__c2",
]


def scene_from_ann(ann):
    """A scene by hand-coded geometry from a truth: one x per column, signs left of their heads, dots right, marks between the columns."""
    from aitu_ocr.annotation.places import place as place_of  # noqa: PLC0415

    names = [s.name for s in ann.staves]
    nstaff = len(names)
    small = {i for i, s in enumerate(ann.staves) if s.small}
    sb = SB(small=small, width=20000, n=nstaff)
    pent = {n: i for i, n in enumerate(names)}
    clefs = {s.name: s.clef for s in ann.staves}
    x = 100.0
    sb.bar(x - 30)  # the left edge bar
    lo = x - 30
    key_count, key_kind = _key_of(ann.key)
    colx: list[tuple[float, dict]] = []
    trillopen: dict = {}
    octs: list = []
    members_by_col: list = []  # (col index, staff, unit, [head ids], x)
    ci = -1
    for line in ann.lines:
        if isinstance(line, Mark):
            if line.kind == "clef":
                clefs[line.staff] = line.value
                sb.clef(x + 20, pent[line.staff], "clave-de-sol" if line.value == "treble" else "clave-de-fa")
                x += 50
            elif line.kind == "key":
                for n in names:
                    if n in small:
                        continue
                    if line.value == "0":
                        sb.key(x, pent[n], "becuadros", key_count)
                    else:
                        c, k = _key_of(line.value)
                        sb.key(x, pent[n], k, c)
                key_count, key_kind = _key_of(line.value) if line.value != "0" else (key_count, key_kind)
                x += 90
            elif line.kind == "bar":
                x += 30
                sb.bar(x, line.value or "normal")
                x += 30
            elif line.kind == "rest":
                fig = int(line.value.rstrip("."))
                kind = {1: "redonda-o-blanca", 2: "redonda-o-blanca", 4: "negra", 8: "corchea", 16: "semicorchea", 32: "fusa-o-mas-corta", 64: "fusa-o-mas-corta"}[fig]
                sb.silencio(x + 40, kind, hang=(fig == 1), puntillo=line.value.endswith("."))
                x += 90
            elif line.kind in ("8va", "8vb", "15ma", "15mb"):
                octs.append((line.kind, line.staff, line.value, ci))
            elif line.kind == "zzend" and line.staff in trillopen:  # the wave reaches the right edge of the last column before the mark
                t = sb.sc["trinos"][trillopen.pop(line.staff)[0]]
                edge = max(h["box"][2] for h in sb.sc["heads"] if abs((h["box"][0] + h["box"][2]) / 2 - colx[ci][0]) < 1) + 5
                t["wave"][2] = t["box"][2] = edge
            continue
        ci += 1
        cx = x + 60
        colx.append((cx, line.parts))
        for staff, units in line.parts.items():
            made: dict = {}
            for u in units:
                ids = []
                for h in u.heads:
                    p = place_of(h, clefs[staff])
                    key = (h.letter, h.octave)
                    if h.again and key in made:
                        ids.append(made[key])
                        continue
                    hid = sb.head(cx, p, pent=pent[staff], small=(u.size in ("gr", "gr/", "sm")) and staff not in small, hollow=(u.figure in (1, 2) and not u.grupo))
                    made[key] = hid
                    ids.append(hid)
                    if h.sign:
                        sb.sign({"#": "sostenido", "b": "bemol", "n": "becuadro", "x": "doble-sostenido", "bb": "doble-bemol"}[h.sign], hid, pent=pent[staff])
                u_ids = ids
                members_by_col.append((ci, staff, u, u_ids, cx))
                if u.dots:
                    top = u_ids[-1]
                    for k in range(1, u.dots + 1):
                        sb.dot(top, k)
                if u.trill:
                    top = u_ids[-1]
                    kind = {"tr": "tr", "zz": "zigzag", "trzz": "tr-zigzag"}[u.trill[0]]
                    alt = {"#": "sostenido", "b": "bemol", "n": "becuadro", "x": "doble-sostenido", "bb": "doble-bemol", None: None}[u.trill[1]]
                    sb.trino(top, kind, wave_to=(sb.hbox(top)[2] + 14) if kind != "tr" else None, alt=alt, pent=pent[staff])
                    if kind != "tr":
                        trillopen[staff] = (len(sb.sc["trinos"]) - 1, ci)
        x += 100
    hi = x
    # owners: figuras, grupos, adornos
    byg: dict = {}
    for ci_, staff, u, ids, cx in members_by_col:
        if u.grupo is not None:
            byg.setdefault((u.grupo, u.size in ("gr", "gr/")), []).append((ci_, staff, u, ids, cx))
    res = resolve(ann)
    # the resolved units, in the same order as the originals
    res_units = [(c, st, u) for c, col in enumerate(res.columns) for st, us in col.parts.items() for u in us]
    orig_units = [(c, st, u) for c, col in enumerate(ann.columns) for st, us in col.parts.items() for u in us]
    resolved = {id(o[2]): r[2] for o, r in zip(orig_units, res_units)}
    owner_done = set()
    number_of: dict = {}
    for (gid, grace), items in byg.items():
        by_col: dict = {}
        for it in items:
            by_col.setdefault(it[0], []).append(it)
        members = []
        for c, its in sorted(by_col.items()):
            u0 = its[0][2]
            r = resolved[id(u0)]
            ids = [i for it in its for i in it[3]]
            if grace:
                members.append((ids, u0.stem == "up", u0.figure, *r.counts))
            else:
                left, right = r.counts
                members.append((ids, u0.stem == "up", left, right))
            for it in its:
                owner_done.add(id(it[2]))
        if grace:
            sb.adorno("grupo", members, slash=(items[0][2].size == "gr/"))
        else:
            g = sb.grupo(members)
            for it in items:
                if it[2].number:
                    number_of.setdefault(it[2].number, g)
    for ci_, staff, u, ids, cx in members_by_col:
        if id(u) in owner_done:
            continue
        if u.size in ("gr", "gr/"):
            sb.adorno("figura", [(ids, u.stem == "up", u.figure)], slash=(u.size == "gr/"))
        else:
            sb.fig(ids, u.figure, up=(u.stem == "up") if u.stem else None)
    for (nid_, n), g in number_of.items():
        sb.numero(g, n)
    # octavas
    open_: dict = {}
    for kind, staff, value, c in octs:
        if value == "start":
            open_[(kind, staff)] = c + 1
        else:
            start = open_.pop((kind, staff), None)
            cols_of = [i for i, (_, parts) in enumerate(colx) if staff in parts]
            first_i = next((i for i in cols_of if start is not None and i >= start), None) if start is not None else None
            x0 = colx[first_i][0] - HW / 2 if first_i is not None else lo + 5
            last_i = max((i for i in cols_of if i <= c), default=None)
            x1 = colx[last_i][0] + HW / 2 if last_i is not None else x0 + 10
            sb.octava(kind, x0, x1, pent=pent[staff], has_start=start is not None, has_end=True)
    for (kind, staff), start in open_.items():
        cols_of = [i for i, (_, parts) in enumerate(colx) if staff in parts and i >= start]
        x0 = colx[cols_of[0]][0] - HW / 2 if cols_of else hi
        sb.octava(kind, x0, hi, pent=pent[staff], has_start=True, has_end=False)
    return sb.sc, lo, hi


def _key_of(v):
    if v == "0":
        return 0, "becuadros"
    return int(v[0]), "sostenidos" if v[1] == "#" else "bemoles"


@pytest.mark.parametrize("crop", TRUTHS)
def test_round_trip_on_train_truths(crop):
    path = ROOT / "dataset" / "samples" / "ann" / f"{crop}.ann"
    if not path.exists():
        pytest.skip("truth not available")
    truth = parse(path.read_text())
    scene, lo, hi = scene_from_ann(truth)
    ctx = write(truth).splitlines()[1]
    ann, boxes = read(scene, ctx, lo, hi)
    assert not boxes.get("error"), boxes.get("error")
    assert [p for p in validate(ann) if p.level == "error"] == []
    c = compare(truth, ann)
    crit = [(h.fields if hasattr(h, "fields") else None) for h in getattr(c, "heads", []) if getattr(h, "severity", "none") == "critical"]
    assert c.n_critical == 0, (crit, write(truth), write(ann))
