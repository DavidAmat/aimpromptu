"""Tests of lab/granular/marks.py: real dev crops (never val or test) and small made-up ink arrays.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m pytest ocr/tests/test_granular_marks.py -q
"""

import numpy as np
import pytest

from lab.granular import marks as M

SP = 24

START_2 = "brahms__works_2__p0122__l1__c1"  # line start, key 3b, treble + bass
START_3 = "debussy__full_works__p0390__l1__c1"  # line start, three pentagramas, key 5#
CHANGES = "chopin__archive__preludes__p0041__l2__c1"  # clef changes, an 8va, 4b whose last flat is past the context zone
TOUCH = "debussy__full_works__p0129__l1__c1"  # a treble clef that touches its armadura, 6 flats in a blotchy print
KEYCHG = "beethoven__sonatas_32__p0363__l5__c4"  # key 1# after 2# (a becuadro first)
KEYMARK = "liszt__dances_for_piano_i__p0047__l4__c4-5"  # key 5b mark after a double bar
OUTSIDE = "chopin__archive__waltzes__p0080__l1__c1"  # starts its linea but the clefs are left of the crop
OCT = "rachmaninoff__piano_concerto_no3__p0008__l5__c4"  # an 8va whose number touches the line
RESTS = "beethoven__piano_compositions_ii__p0046__l5__c1"  # a few silencios, clef changes


@pytest.fixture(scope="module")
def run():
    cache = {}

    def f(cid):
        if cid not in cache:
            cache[cid] = M.match_marks(cid)
        return cache[cid]

    return f


def by_key(recs):
    return {r["key"]: r for r in recs}


def inside(a, b):
    return a[0] >= b[0] - 1 and a[1] >= b[1] - 1 and a[2] <= b[2] + 1 and a[3] <= b[3] + 1


# ------------------------------------------------------------------ real crops

def test_line_start_clefs_and_armadura(run):
    recs, fails = run(START_2)
    d = by_key(recs)
    assert not fails
    assert d["claves:U:ctx"]["subgrupo"] == "clave-de-sol" and d["claves:L:ctx"]["subgrupo"] == "clave-de-fa"
    assert d["claves:U:ctx"]["rasgos"] == ["inicio-de-linea"]
    for name in "UL":
        a = d[f"armadura:{name}:ctx"]
        assert a["subgrupo"] == "bemoles" and a["match"] == "full" and a["fields"]["key"] == "3b"
        signs = [p for p in a["parts"] if p["label"] == "signo-armadura"]
        assert len(signs) == 3
        whole = next(p for p in a["parts"] if p["label"] == "armadura")["box"]
        assert all(inside(s["box"], whole) for s in signs)
        clef = d[f"claves:{name}:ctx"]["parts"][0]["box"]
        assert whole[0] > clef[2] - 2  # the armadura stands right of its clef
        xs = [s["box"][0] for s in signs]
        assert xs == sorted(xs)
    # the treble clef is tall, the bass clef is not
    assert d["claves:U:ctx"]["fields"]["height_sp"] > 6 > 3.5 > d["claves:L:ctx"]["fields"]["height_sp"]


def test_three_pentagramas(run):
    recs, fails = run(START_3)
    d = by_key(recs)
    assert not [f for f in fails]
    for name in "ULX":
        assert d[f"claves:{name}:ctx"]["subgrupo"] in ("clave-de-sol", "clave-de-fa")
        a = d[f"armadura:{name}:ctx"]
        assert a["subgrupo"] == "sostenidos"
        assert sum(p["label"] == "signo-armadura" for p in a["parts"]) == 5
    # the pentagramas are in order top to bottom
    ys = [d[f"armadura:{n}:ctx"]["parts"][0]["box"][1] for n in "ULX"]
    assert ys == sorted(ys)


def test_clef_changes_octava_and_armadura_past_the_zone(run):
    recs, fails = run(CHANGES)
    d = by_key(recs)
    mid = [r for r in recs if r["categoria"] == "claves" and "medio-de-linea" in r["rasgos"]]
    assert [r["subgrupo"] for r in mid] == ["clave-de-fa", "clave-de-sol", "clave-de-fa"]
    assert all(r["staves"] == ["L"] for r in mid)
    assert "pequena" in mid[1]["rasgos"]  # the cue treble clef is under 5.5 spaces
    xs = [r["parts"][0]["box"][0] for r in mid]
    assert xs == sorted(xs)
    # the 8va: a number and a line, start and end both in the crop and short enough for one tile
    o = [r for r in recs if r["categoria"] == "octavas"]
    assert len(o) == 1 and o[0]["rasgos"] == ["linea-entera"] and o[0]["subgrupo"] == "8va"
    labels = [p["label"] for p in o[0]["parts"]]
    assert labels == ["octava-numero", "octava-linea"]
    num, line = (p["box"] for p in o[0]["parts"])
    assert num[2] <= line[0] + 1 and num[1] < 80 and line[2] - line[0] > 10 * SP
    # the 4th flat stands past the segmenter's context zone: the search goes on up to the first note
    assert not fails
    a = by_key(recs)["armadura:U:ctx"]
    assert a["subgrupo"] == "bemoles" and sum(p["label"] == "signo-armadura" for p in a["parts"]) == 4
    assert a["parts"][0]["box"][2] > 200  # the zone ends at x 188


def test_key_change_with_becuadro(run):
    recs, fails = run(KEYCHG)
    a = [r for r in recs if r["categoria"] == "armadura"]
    assert a and all(r["subgrupo"] == "cambio-con-becuadros" for r in a)
    r = by_key(recs)["armadura:U:m4"]
    assert r["fields"]["n_naturals"] == 1 and r["fields"]["n_signs"] == 1 and r["fields"]["line_start"] is False
    signs = [p for p in r["parts"] if p["label"] == "signo-armadura"]
    assert len(signs) == 2 and signs[0].get("natural") and not signs[1].get("natural")


def test_key_mark_after_double_bar(run):
    recs, fails = run(KEYMARK)
    r = by_key(recs)["armadura:U:m5"]
    assert r["subgrupo"] == "bemoles" and r["fields"]["old_key"] == "0"
    signs = [p for p in r["parts"] if p["label"] == "signo-armadura"]
    assert len(signs) == 5
    assert r["parts"][0]["box"][0] > 341.5 + 8  # right of the double bar line (the OCR's bar at x 341)


def test_context_outside_the_crop(run):
    recs, fails = run(OUTSIDE)
    assert {f["reason"] for f in fails} == {"ctx-outside-crop"}
    assert {f["categoria"] for f in fails} == {"claves", "armadura"}
    assert not [r for r in recs if r["categoria"] in ("claves", "armadura")]


def test_octava_number_touching_the_line(run):
    recs, fails = run(OCT)
    o = [r for r in recs if r["categoria"] == "octavas"]
    assert o and not [f for f in fails if f["categoria"] == "octavas"]
    for r in o:
        if "octava-numero" in [p["label"] for p in r["parts"]]:
            num = next(p["box"] for p in r["parts"] if p["label"] == "octava-numero")
            assert 0 < num[2] - num[0] < 2 * SP  # the number is cut where the dashes start


def test_an_octava_is_a_pack_of_number_and_line(run):
    # the user, 2026-12-09: the number AND the dashed line beside it; never a number alone or a line alone ("end only" records are gone)
    for crop in (CHANGES, OCT):
        recs, _ = run(crop)
        for r in (r for r in recs if r["categoria"] == "octavas"):
            assert [p["label"] for p in r["parts"]] == ["octava-numero", "octava-linea"]
            assert r["rasgos"] in (["linea-entera"], ["llega-al-borde"])
            num, line = (p["box"] for p in r["parts"])
            assert num[2] <= line[0] + 1


def test_silencio_candidates(run):
    recs, _ = run(RESTS)
    c = [r for r in recs if r["categoria"] == "silencios"]
    assert c and all(r["match"] == "candidate" and r["subgrupo"] is None and r["fields"]["truth_rest"] == [] for r in c)
    for r in c:
        b = r["parts"][0]["box"]
        assert 0.4 <= (b[3] - b[1]) / SP <= 4.5
    # the semicorchea silencio near the right bar of the upper pentagrama is a candidate
    assert any(abs(r["parts"][0]["box"][0] - 1272) < 8 and r["staves"] == ["U"] for r in c)
    # a candidate never overlaps a clef or an armadura found by this module
    known = [p["box"] for r in recs if r["categoria"] != "silencios" for p in r["parts"]]
    for r in c:
        b = r["parts"][0]["box"]
        assert not any(b[0] < k[2] and k[0] < b[2] and b[1] < k[3] and k[1] < b[3] for k in known)


def test_clef_touching_the_armadura(run):
    recs, fails = run(TOUCH)
    d = by_key(recs)
    for name in "UL":
        clef = d[f"claves:{name}:ctx"]
        assert clef["subgrupo"] == "clave-de-sol" and 2.0 <= (clef["parts"][0]["box"][2] - clef["parts"][0]["box"][0]) / SP <= 3.2
    assert not [f for f in fails if f["categoria"] == "claves"]


def test_silencio_kinds(run):
    recs, _ = run(RESTS)
    c = [r for r in recs if r["categoria"] == "silencios"]
    kinds = {r["fields"]["kind_guess"] for r in c}
    assert kinds <= {"redonda-o-blanca", "negra", "corchea", "semicorchea", "fusa-o-mas-corta", None}
    # the silencios of this crop: a semicorchea silencio (two balls, a long stem) and two others at x 422 (L) and 597
    by_x = {round(r["parts"][0]["box"][0]): r for r in c}
    near = [r for x, r in by_x.items() if abs(x - 1272) < 8]
    assert near and near[0]["fields"]["kind_guess"] == "semicorchea"
    # digits, slur pieces and accents are gone: every candidate is tall or a wide block
    for r in c:
        w, h = r["fields"]["width_sp"], r["fields"]["height_sp"]
        assert h >= 1.7 or (w >= 0.9 and h <= 1.15)


def test_record_format(run):
    for cid in (START_2, CHANGES):
        recs, _ = run(cid)
        for r in recs:
            assert set(r) == {"crop", "key", "categoria", "subgrupo", "rasgos", "match", "staves", "parts", "fields", "truth"}
            assert r["crop"] == cid and r["match"] in ("full", "candidate")
            for p in r["parts"]:
                assert p["box"][0] < p["box"][2] and p["box"][1] < p["box"][3]
        keys = [r["key"] for r in recs]
        assert len(keys) == len(set(keys))


# ------------------------------------------------------------------ made-up arrays

def staff_ink(W=300, H=200, y0=40, sp=SP, thick=3):
    ink = np.zeros((H, W), bool)
    ys = [y0 + k * sp for k in range(5)]
    for y in ys:
        ink[y - 1:y - 1 + thick, :] = True
    cols = np.full((5, W), np.nan, np.float32)
    for k, y in enumerate(ys):
        cols[k] = y
    return ink, cols, ys


def test_line_thickness_and_removal():
    ink, cols, ys = staff_ink()
    assert M.line_thickness(ink, [cols]) == 3
    # a half rest: a block on the third line; a stem across the lines
    ink[ys[2] - 12:ys[2] - 1, 100:128] = True
    ink[10:150, 200:203] = True
    nl = M.remove_lines(ink, [cols])
    assert not nl[ys[0], 20] and not nl[ys[4], 250]  # bare lines are gone
    assert nl[ys[2] - 8, 110]  # the block stays
    assert nl[60, 201] and nl[ys[1], 201]  # the stem stays whole
    bs = M.blobs_of(nl, (0, 0, 300, 200))
    assert len(bs) == 2  # the rest and the stem, nothing else
    rest = [b for b in bs if b["x0"] < 150][0]
    assert 26 <= rest["x1"] - rest["x0"] <= 30


def test_remove_lines_keeps_a_symbol_hanging_from_a_line():
    ink, cols, ys = staff_ink()
    # a flat: a stem and a bowl joined only through the line row
    ink[ys[1] - 30:ys[1] + 20, 60:63] = False
    ink[ys[1] - 30:ys[1], 60:63] = True
    ink[ys[1] + 2:ys[1] + 18, 61:75] = True
    nl = M.remove_lines(ink, [cols])
    bs = M.blobs_of(nl, (40, 0, 120, 200))
    assert len(bs) == 1


class FakeCrop:
    def __init__(self, H=200, W=400, y0=40):
        self.H, self.W, self.y0 = H, W, y0

    def band(self, si, x, pad=0.0):
        return float(self.y0 - pad * SP), float(self.y0 + 4 * SP + pad * SP)

    def sp_at(self, si, x=None):
        return float(SP)


def bars_mask(xs, H=200, y0=50, y1=105, w=3, W=400):
    m = np.zeros((H, W), bool)
    for x in xs:
        m[y0:y1, x:x + w] = True
    return m


def test_stem_clusters_and_bar_exclusion():
    m = bars_mask([50, 90, 130])
    m[:, 200:204] = True  # a bar line, taller than any sign
    m[60:70, 250:253] = True  # too short to be a stroke
    cs = M.stem_clusters(FakeCrop(), 0, m, 10, 400, SP)
    assert cs == [(50, 53), (90, 93), (130, 133)]


def test_key_units_flats_sharps_and_extras():
    sp = SP
    flats = [(50, 53), (74, 77), (98, 101), (122, 125)]
    u, extra = M.key_units(flats + [(160, 163)], 0, 4, "b", sp)
    assert [len(x) for x in u] == [1, 1, 1, 1] and extra == 1
    assert M.key_units(flats[:3], 0, 4, "b", sp) is None  # too few strokes
    # sharps: two bars each, one sharp printed thick (its bars merged into one cluster)
    sharps = [(50, 53), (60, 63), (80, 83), (90, 93), (110, 120)]
    u, _ = M.key_units(sharps, 0, 3, "#", sp)
    assert [len(x) for x in u] == [2, 2, 1]
    # becuadro first: two bars, then a sharp of two bars
    u, _ = M.key_units([(50, 53), (60, 63), (84, 87), (94, 97)], 1, 1, "#", sp)
    assert [len(x) for x in u] == [2, 2]
    assert M.key_units([(50, 53)], 0, 0, "#", sp) is None


def test_naturals_and_counts():
    assert M.naturals_expected("2#", "1#") == 1
    assert M.naturals_expected("2#", "4#") == 0
    assert M.naturals_expected("3b", "2#") == 3
    assert M.naturals_expected("0", "3b") == 0
    assert M.naturals_expected("5#", "0") == 5
    assert M.key_count("0") == 0 and M.key_count("7b") == 7 and M.key_type("3#") == "#"


def test_blobs_union_and_trim_number():
    m = np.zeros((60, 200), bool)
    m[10:40, 20:40] = True  # a digit, 30 px tall
    m[24:26, 40:140] = True  # the first dash line, touching it
    bs = M.blobs_of(m, (0, 0, 200, 60))
    assert len(bs) == 1
    t = M.trim_number(m, bs[0], SP)
    assert t["x1"] <= 42 and t["x0"] == 20
    assert M.union([{"x0": 1, "y0": 2, "x1": 5, "y1": 9}, {"x0": 0, "y0": 4, "x1": 3, "y1": 12}]) == [0.0, 2.0, 5.0, 12.0]
    assert M.blobs_of(m, (150, 0, 200, 60)) == []


def test_classify_rest_shapes():
    def ink(h, w, draw):
        m = np.zeros((int(h * SP), int(w * SP)), bool)
        draw(m)
        return m

    # a half rest: a solid block
    blk = ink(0.5, 1.2, lambda m: m.__setitem__((slice(None), slice(None)), True))
    keep, kind, _ = M.classify_rest(blk, 1.2, 0.5)
    assert keep and kind == "redonda-o-blanca"

    # a slur piece: a thin diagonal stroke 3 px thick, 2.5 spaces long
    def diag(m):
        for i in range(m.shape[0]):
            x = int(i * (m.shape[1] - 4) / m.shape[0])
            m[i, x:x + 3] = True

    thin = ink(2.0, 1.1, diag)
    assert not M.classify_rest(thin, 1.1, 2.0)[0]

    # a fingering digit: small and dense
    dig = ink(0.9, 0.6, lambda m: m.__setitem__((slice(None), slice(None)), True))
    assert not M.classify_rest(dig, 0.6, 0.9)[0]

    # a corchea silencio: a ball at the top left and a thin diagonal stem 2.1 spaces tall
    def corchea(m):
        m[0:9, 0:12] = True
        for i in range(m.shape[0]):
            x = 22 - int(i * 0.33)
            m[i, x:x + 3] = True
        m[0:6, 12:24] = True

    c = ink(2.1, 1.0, corchea)
    keep, kind, _ = M.classify_rest(c, 1.0, 2.1)
    assert keep and kind == "corchea"

    # a quarter rest: solid body with a hook in the bottom third (thick strokes)
    def quarter(m):
        h, w = m.shape
        m[:, 5:17] = True
        m[2 * h // 3:, 2:22] = True

    q = ink(2.9, 1.0, quarter)
    keep, kind, _ = M.classify_rest(q, 1.0, 2.9)
    assert keep and kind == "negra"
    # arpeggio sign: the same height but narrow
    arp = ink(3.2, 0.6, lambda m: m.__setitem__((slice(None), slice(2, 12)), True))
    assert not M.classify_rest(arp, 0.6, 3.2)[0]


def test_pick_silencios_is_varied():
    def rec(crop, kind, k):
        return {"crop": crop, "key": f"silencios:U:c{k}", "fields": {"kind_guess": kind}}

    cands = [rec("a__p1__l1__c1", "corchea", i) for i in range(30)] + [rec("b__p1__l1__c1", "corchea", 1), rec("c__p1__l1__c1", "negra", 1)]
    picked = M.pick_silencios(cands, 4)
    assert len(picked) == 4
    assert {r["fields"]["kind_guess"] for r in picked} == {"corchea", "negra"}
    assert {r["crop"] for r in picked} >= {"b__p1__l1__c1", "c__p1__l1__c1"}
