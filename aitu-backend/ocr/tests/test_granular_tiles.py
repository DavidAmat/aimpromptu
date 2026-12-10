"""Tests of lab/granular/tiles.py: the box-on-ink functions on made-up arrays, the split assignment and the selection, a few real crops (train / dev).

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m pytest ocr/tests/test_granular_tiles.py -q
"""

import json
from collections import Counter
from pathlib import Path

import cv2
import numpy as np
import pytest

from lab.granular import tiles as T
from lab.granular.schema import validate_sample

SP = 24

REAL = "beethoven__piano-compositions-i__p0050__l5__c5"  # three grupos of 3 corcheas, a chord with a puntillo
needs_data = pytest.mark.skipif(not (T.GRAN / "match" / "units" / f"{REAL}.json").is_file(), reason="granular data not on this machine")


@pytest.fixture(scope="module", autouse=True)
def fresh_units(tmp_path_factory):
    """The units of the real crops as match.py makes them now (the live ``match/units`` may be of an older run)."""
    from lab.granular import match as M

    root = tmp_path_factory.mktemp("granular")
    (root / "match" / "units").mkdir(parents=True)
    for cid in (REAL, "mozart__klavierstucke__p0158__l6__c2"):
        if M.load_ocr(cid) is not None:
            (root / "match" / "units" / f"{cid}.json").write_text(json.dumps(M.match_units(cid)[0]))
    T.OUT_ROOT = root
    yield
    T.OUT_ROOT = None


def test_head_and_palo_have_to_touch():
    palo, head, far = {"label": "palo", "box": [50, 10, 54, 100]}, {"label": "cabeza", "box": [26, 88, 52, 110]}, {"label": "cabeza", "box": [26, 130, 52, 150]}
    other_side = {"label": "cabeza", "box": [60, 78, 88, 100]}  # beside the head that stands on the palo, on the other side
    assert T._loose_heads([palo, head]) is False
    assert T._loose_heads([palo, head, other_side]) is True  # 6 px from the palo and not touching the other head
    assert T._loose_heads([palo, head, dict(other_side, box=[53, 78, 80, 100])]) is False
    assert T._loose_heads([palo, head, far]) is True  # a head on no palo
    assert T._loose_heads([palo, far]) is True  # a palo with no head
    assert T._loose_heads([head]) is False  # a redonda: no palo at all


# ------------------------------------------------------------------------------------------------ made-up arrays


def ellipse(img, cx, cy, a, b):
    cv2.ellipse(img, (cx, cy), (a, b), -20, 0, 360, 1, -1)


def test_head_with_a_stem_is_cut_at_the_stem():
    nl = np.zeros((140, 120), np.uint8)
    ellipse(nl, 40, 100, 14, 10)  # head
    nl[10:100, 52:56] = 1  # stem at its right side, up
    nl = nl.astype(bool)
    box = T.head_on_ink(nl, [26, 88, 56, 112], (52, 56), lw=3)
    assert box is not None
    assert box[2] <= 56 and box[2] >= 53  # the head ends at the stem's outer edge, not beyond it
    assert box[0] <= 28 and box[0] >= 25
    assert 18 <= box[3] - box[1] <= 24  # no stem rows in the head's height
    assert box[1] >= 88 and box[3] <= 114


def staff_with_flat(cross_line=True):
    H, W = 140, 200
    ink = np.zeros((H, W), bool)
    ys = [40, 64, 88, 112, 136 - 20]  # five lines, 24 px apart
    ys = [30 + 24 * k for k in range(5)]
    cols = np.full((5, W), np.nan, np.float32)
    for k, y in enumerate(ys):
        ink[y - 1:y + 2, :] = True
        cols[k, :] = y
    # a flat: a stem and a bowl that hangs from it, the bowl is cut by the line at y = 78
    ink[40:92, 100:103] = True
    cv2.ellipse(ink.view(np.uint8), (108, 82), (8, 9), 0, 0, 360, 1, 4)
    return ink, [cols]


def test_a_flat_cut_by_a_staff_line_keeps_its_whole_box():
    ink, cols = staff_with_flat()
    nl = T.remove_lines(ink, cols, 3, [])
    assert not nl[70:73, 20:60].any()  # the staff line is gone away from the symbol
    box = T.blob_near(nl, 106, 70, [80, 30, 140, 110], 1.9 * SP, 3.8 * SP, min_area=20, seed_r=0.5 * SP)
    assert box is not None
    assert box[1] <= 41 and box[3] >= 90  # the stem and the whole bowl, not cut at the line
    assert box[0] <= 101 and box[2] >= 114


def test_dot_on_a_staff_line_is_found_by_the_opening():
    ink = np.zeros((80, 100), bool)
    ink[39:42, :] = True  # a staff line
    cv2.circle(ink.view(np.uint8), (50, 40), 6, 1, -1)  # a dot on the line
    nl = ink.copy()
    nl[38:43, :] = False  # what a hard line removal leaves: the dot's middle is gone
    b = T.dot_on_ink(ink, nl, 50, 40, lw=3)
    assert b is not None and 10 <= b[2] - b[0] <= 15 and 10 <= b[3] - b[1] <= 15


def test_the_bracket_and_the_number_are_no_labels():
    # the user, 2026-12-09: a tuplet number is text and the bracket is no box
    assert not hasattr(T, "bracket_near")
    labels = {l for c in T.categories()["categorias"].values() for l in c["labels"]}
    assert "numero" not in labels and "corchete" not in labels and "texto" in labels
    cats = T.categories()["categorias"]
    assert "puntillos-y-numeros" not in cats and list(cats["puntillos"]["subgrupos"]) == ["puntillo", "doble-puntillo", "picado"]
    assert "texto" in cats["otros"]["subgrupos"] and all("texto" in c["labels"] for c in cats.values())


def test_normalise_records_moves_the_numbers_out_of_puntillos():
    recs = [{"categoria": "puntillos-y-numeros", "subgrupo": "puntillo", "key": "a"},
            {"categoria": "puntillos-y-numeros", "subgrupo": "numero-de-tresillo", "key": "b"},
            {"categoria": "otros", "subgrupo": "texto", "key": "c"},
            {"categoria": "grupos", "subgrupo": "2-corcheas", "key": "d"}]
    out = T.normalise_records(recs)
    assert [(r["categoria"], r["key"]) for r in out] == [("puntillos", "a"), ("grupos", "d")]


def test_parentheses_need_two_arcs_bowing_outwards():
    nl = np.zeros((120, 120), bool)
    nl[30:90, 50:70] = True  # the sign
    ys = np.arange(30, 90)
    bow = (6 * (1 - ((ys - 60) / 30.0) ** 2)).astype(int)
    for y, b in zip(ys, bow):
        nl[y, 38 - b:38 - b + 5] = True  # "(" bows to the left
        nl[y, 82 + b - 5:82 + b] = True  # ")" bows to the right
    assert T.parentheses_around(nl, [50, 30, 70, 90], 3)
    nl2 = np.zeros((120, 120), bool)
    nl2[30:90, 50:70] = True
    nl2[30:90, 38:42] = True  # straight bars are no arcs
    nl2[30:90, 78:82] = True
    assert not T.parentheses_around(nl2, [50, 30, 70, 90], 3)


# ------------------------------------------------------------------------------------------------ splits and selection


def fake_counts(n_groups=80, seed=3):
    rng = np.random.default_rng(seed)
    subs = ["a/x", "a/y", "b/z", "b/w"]
    counts = {}
    for g in range(n_groups):
        counts[f"pdf{g // 8}:{g}"] = {s: int(rng.integers(1, 12)) for s in subs if rng.random() < 0.6}
    return {g: c for g, c in counts.items() if c}


def test_splits_whole_groups_deterministic_and_balanced():
    counts = fake_counts()
    a = T.assign_splits(counts)
    b = T.assign_splits(dict(reversed(list(counts.items()))))
    assert a == b  # the order of the groups does not matter
    assert set(a) == set(counts) and set(a.values()) <= {"train", "val", "test"}
    for s in ("a/x", "a/y", "b/z", "b/w"):
        tot = sum(c.get(s, 0) for c in counts.values())
        got = Counter()
        for g, c in counts.items():
            got[a[g]] += c.get(s, 0)
        assert abs(got["train"] / tot - 0.70) < 0.12 and 0.05 < got["val"] / tot < 0.28 and 0.05 < got["test"] / tot < 0.28


def test_page_groups_merge_same_as():
    m = T.page_group_map()
    # chopin ballade pages are repeated in two PDFs: the two pages are one group
    g1 = T.group_of("chopin__ballades__ballade_op23", 1)
    g2 = T.group_of("chopin__archive__ballades", 7)
    assert g1 == g2


def fake_sample(i, sub, split, pdf, page, rasgos=()):
    return {"id": f"c{i}#cat-{i}", "categoria": "cat", "subgrupo": sub, "rasgos": list(rasgos), "split": split, "_meta": {"pdf": pdf, "page": page}}


def test_select_caps_keeps_rare_rasgos_and_spreads_pdfs():
    samples = []
    for i in range(600):
        samples.append(fake_sample(i, "s", "train", f"pdf{i % 6}", i % 40, ["palo-arriba"] if i % 2 else []))
    for i in range(600, 700):
        samples.append(fake_sample(i, "s", "val", f"pdf{i % 6}", i % 7))
    rare = [fake_sample(1000 + k, "s", "train", "pdfR", k) for k in range(5)]
    for r in rare:
        r["rasgos"] = ["muy-juntas"]
    samples += rare
    sel, info = T.select(samples)
    by = Counter(s["split"] for s in sel)
    assert by["train"] == 200 and by["val"] == 30 and by["test"] == 0
    ids = {s["id"] for s in sel}
    assert all(r["id"] in ids for r in rare)  # the rare rasgo (5 samples) is always kept
    pdfs = Counter(s["_meta"]["pdf"] for s in sel if s["split"] == "train")
    assert len(pdfs) >= 6  # spread over the PDFs
    sel2, _ = T.select(samples)
    assert [s["id"] for s in sel] == [s["id"] for s in sel2]  # deterministic


# ------------------------------------------------------------------------------------------------ real crops


@pytest.fixture(scope="module")
def real():
    return T.crop_candidates(REAL)


@needs_data
def test_real_crop_builds_valid_samples(real):
    assert real["error"] is None and real["samples"]
    for s in real["samples"]:
        s = dict(s)
        s.pop("_meta", None)
        s["split"] = "train"
        assert validate_sample(s) == [], s["id"]
        tb = s["tile_box"]
        assert 0 <= tb[0] < tb[2] and 0 <= tb[1] < tb[3]


@needs_data
def test_real_grupo_of_three_corcheas_has_beams_and_slope(real):
    g = [s for s in real["samples"] if s["id"].endswith("#grupos-1")][0]
    assert g["subgrupo"] == "3-corcheas"
    n = Counter(b["label"] for b in g["boxes"] if b["main"])
    assert n["cabeza"] == 3 and n["palo"] == 3 and n["linea-gruesa"] == 1 and n["grupo"] == 1  # ONE box for all the beams of the grupo
    lines = [b for b in g["boxes"] if b["label"] == "linea-gruesa" and b["main"]]
    assert all("level" not in b and b["ink"] for b in lines)
    # the bars are shapes (grupos.py): level 1 only, all inside the one box, and the grupo's slope
    lv = g["fields"]["beam_levels"]
    assert {x["level"] for x in lv} == {1} and all(x["slope"] < -0.15 for x in lv)
    box = lines[0]
    assert len(box["polys"]) == len(lv) and all(len(q["points"]) == 4 for q in box["polys"])
    assert all(box["x0"] - 1 <= x["x0"] and x["x1"] <= box["x1"] + 1 and box["y0"] - 1 <= x["y0"] and x["y1"] <= box["y1"] + 1 for x in lv)
    assert g["fields"]["slope"] < -0.15  # this beam rises to the right
    assert "inclinadas-arriba" in g["rasgos"] and "inclinadas-abajo" not in g["rasgos"]
    # the grupo box holds its members
    gb = [b for b in g["boxes"] if b["label"] == "grupo"][0]
    for b in g["boxes"]:
        if b["main"] and b["label"] in ("cabeza", "palo", "linea-gruesa"):
            assert b["x0"] >= gb["x0"] - 1 and b["x1"] <= gb["x1"] + 1 and b["y0"] >= gb["y0"] - 1 and b["y1"] <= gb["y1"] + 1


@needs_data
def test_real_chord_with_stem_and_dots(real):
    f = [s for s in real["samples"] if s["categoria"] == "figuras-sueltas"][0]
    assert f["subgrupo"] == "acorde" and "con-puntillo" in f["rasgos"]
    labels = Counter(b["label"] for b in f["boxes"] if b["main"])
    assert labels["cabeza"] == 2 and labels["palo"] == 1 and labels["puntillo"] == 2
    stem = [b for b in f["boxes"] if b["label"] == "palo" and b["main"]][0]
    assert stem["x1"] - stem["x0"] <= 10 and stem["y1"] - stem["y0"] > 4 * SP
    # the boxes are in tile pixels and the tile file exists after writing
    tb = f["tile_box"]
    for b in f["boxes"]:
        assert 0 <= b["x0"] < b["x1"] <= tb[2] - tb[0] and 0 <= b["y0"] < b["y1"] <= tb[3] - tb[1]


RESTS = "beethoven__piano_compositions_ii__p0046__l5__c1"


@pytest.mark.skipif(not (T.GRAN / "match" / "marks" / f"{RESTS}.json").is_file(), reason="granular data not on this machine")
def test_silencio_records_from_haiku_keep_their_source_and_status():
    recs = json.loads((T.GRAN / "match" / "marks" / f"{RESTS}.json").read_text())
    cand = [r for r in recs if r["categoria"] == "silencios"]
    assert cand and all(r["match"] == "candidate" for r in cand)
    plain = T.crop_candidates(RESTS)  # the labels file turns the labelled candidates into samples; a candidate with no label is none
    labelled = T.silencio_labels().get(RESTS, {})
    got = [s for s in plain["samples"] if s["categoria"] == "silencios"]
    assert len(got) <= len([k for k, v in labelled.items() if v["que"] == "silencio"]) and all(s["source"] == "haiku" for s in got)
    for r in cand[:3]:
        r.update({"match": "full", "subgrupo": "negra", "source": "haiku", "status": "auto"})
    res = T.crop_candidates(RESTS, recs=cand[:3])
    assert res["error"] is None
    sil = [s for s in res["samples"] if s["categoria"] == "silencios"]
    assert len(sil) == 3 and all(s["source"] == "haiku" for s in sil)
    for s in sil:
        d = dict(s)
        d.pop("_meta")
        d["split"] = "train"
        assert validate_sample(d) == []


# ------------------------------------------------------------------------------------------------ one beam box with its stubs


@needs_data
def test_real_grupo_with_a_stub_has_one_beam_box_that_holds_it():
    res = T.crop_candidates("mozart__klavierstucke__p0158__l6__c2")  # a corchea and a semicorchea: the second bar hangs from the second stem
    g = [s for s in res["samples"] if s["subgrupo"] == "corchea-y-semicorchea"][0]
    boxes = [b for b in g["boxes"] if b["label"] == "linea-gruesa" and b["main"]]
    assert len(boxes) == 1 and "level" not in boxes[0]
    assert g["fields"]["beam_stubs"] == {"expected": 1, "seen": 1}
    stubs = [x for x in g["fields"]["beam_levels"] if x.get("stub")]
    assert len(stubs) == 1
    b, x = boxes[0], stubs[0]
    assert b["x0"] - 1 <= x["x0"] and x["x1"] <= b["x1"] + 1 and b["y0"] - 1 <= x["y0"] and x["y1"] <= b["y1"] + 1
    assert x["y1"] > max(l["y1"] for l in g["fields"]["beam_levels"] if not l.get("stub")) - 1  # the stub is below the long beam (stems up)


# ------------------------------------------------------------------------------------------------ the silencio labels merged in


def _cand(key="silencios:L:c1", box=(100.0, 50.0, 124.0, 110.0)):
    return {"crop": "c", "key": key, "categoria": "silencios", "subgrupo": None, "rasgos": [], "match": "candidate", "staves": ["L"],
            "parts": [{"label": "silencio", "box": list(box), "ocr": None, "staff": "L"}], "fields": {"kind_guess": "negra"}, "truth": []}


def _row(key, que, label, status="auto", puntillo=False):
    return {"crop": "c", "key": key, "box": [100, 50, 124, 110], "kind_guess": "negra", "que": que,
            "sol": {"silencio": que == "silencio", "kind": label, "puntillo": puntillo, "unsure": ""}, "label": label, "status": status}


def test_silencio_labels_become_silencio_and_ligadura_records_and_otro_is_dropped():
    recs = [_cand("silencios:L:c1"), _cand("silencios:L:c2"), _cand("silencios:L:c3"), _cand("silencios:L:c4"), _cand("silencios:L:c5")]
    labels = {"c": {"silencios:L:c1": _row("silencios:L:c1", "silencio", "negra"),
                    "silencios:L:c2": _row("silencios:L:c2", "silencio", "corchea", "to-review", puntillo=True),
                    "silencios:L:c3": _row("silencios:L:c3", "ligadura", "ligadura"),
                    "silencios:L:c4": _row("silencios:L:c4", "otro", None, "rejected")}}  # c5 has no label: stays a candidate (no sample)
    out = {r["key"]: r for r in T.apply_silencio_labels("c", recs, labels)}
    assert set(out) == {"silencios:L:c1", "silencios:L:c2", "silencios:L:c3"}
    a = out["silencios:L:c1"]
    assert (a["categoria"], a["subgrupo"], a["match"], a["status"], a["source"]) == ("silencios", "negra", "full", "auto", "haiku")
    assert a["fields"]["labelled_by"] == "gpt-6.2-sol low" and a["fields"]["kind_guess"] == "negra" and a["rasgos"] == []
    b = out["silencios:L:c2"]
    assert b["subgrupo"] == "corchea" and b["status"] == "to-review" and b["rasgos"] == ["con-puntillo"] and [p["label"] for p in b["parts"]] == ["silencio", "puntillo"]
    c = out["silencios:L:c3"]
    assert (c["categoria"], c["subgrupo"], c["status"]) == ("otros", "ligadura", "auto") and [p["label"] for p in c["parts"]] == ["ligadura"]
    assert _cand()["categoria"] == "silencios"  # the input is not changed


def test_rest_cut_by_a_staff_line_is_one_box():
    nl = np.zeros((200, 200), bool)
    nl[60:80, 100:120] = True  # the upper half of a rest
    nl[84:110, 102:118] = True  # the lower half, a staff line (4 px) taken out between them
    nl[60:110, 150:152] = True  # something else beside it, outside the candidate
    m = T.Measurer.__new__(T.Measurer)
    m.cr = type("C", (), {"nls": nl})()
    box = m._rest({"box": [100.0, 60.0, 120.0, 110.0]})
    assert box == [100, 60, 120, 110]


def test_silencio_in_a_grupo_gives_con_silencio_and_outside_it_does_not():
    rec = {"staves": ["U"], "parts": [{"label": "linea-gruesa", "segments": [{"a": {"x": 100.0, "tip": 50.0, "up": True, "ocr": 1}, "b": {"x": 300.0, "tip": 50.0, "up": True, "ocr": 2}}]}]}
    parts = [{"label": "palo", "box": [99, 50, 102, 150]}, {"label": "palo", "box": [299, 50, 302, 150]}, {"label": "cabeza", "box": [80, 130, 100, 150]},
             {"label": "cabeza", "box": [280, 130, 300, 150]}]
    assert T.rests_in_grupo(rec, parts, [("U", [180, 80, 200, 120])])
    assert not T.rests_in_grupo(rec, parts, [("L", [180, 80, 200, 120])])  # another pentagrama
    assert not T.rests_in_grupo(rec, parts, [("U", [350, 80, 370, 120])])  # outside the x range
    assert not T.rests_in_grupo(rec, parts, [("U", [180, 160, 200, 200])])  # beyond the far side of the heads


def test_new_groups_join_the_splits_without_moving_the_old_ones():
    old = {"g1": Counter({"a/x": 5}), "g2": Counter({"a/x": 5}), "g3": Counter({"a/x": 5})}
    first = T.assign_splits(old)
    allc = {g: Counter(c) for g, c in old.items()}
    allc["g1"]["silencios/negra"] = 3
    allc["g4"] = Counter({"silencios/negra": 4})
    both = T.assign_splits(allc, fixed=first)
    assert all(both[g] == first[g] for g in first) and "g4" in both


# ------------------------------------------------------------------------------------------------ the silencio box holds the whole symbol; its dot is on the ink


class _Cr:
    """What ``rest_grow`` / ``rest_dot_on_ink`` read of a Crop: the masks, the line thickness, the bands of the staff lines."""

    def __init__(self, nl, ink=None, bands=(), lw=3):
        self.nl = self.nls = nl
        self.ink = nl if ink is None else ink
        self.img = np.where(self.ink, 0, 255).astype(np.uint8)
        self.thr_loose = 200
        self.lw = lw
        self._bands = list(bands)

    def bands_at(self, x):
        return self._bands


def test_rest_fits_its_kind_by_height():
    assert T.rest_fits([0, 0, 20, int(3.1 * SP)], "semicorchea")
    assert not T.rest_fits([0, 0, 20, int(2.1 * SP)], "semicorchea")  # a hook is missing
    assert T.rest_fits([0, 0, 20, int(2.1 * SP)], "corchea") and not T.rest_fits([0, 0, 20, int(3.1 * SP)], "corchea")
    assert T.rest_fits([0, 0, 30, int(0.5 * SP)], "redonda-o-blanca") and not T.rest_fits([0, 0, 30, int(2 * SP)], "redonda-o-blanca")
    assert T.rest_fits([0, 0, 30, 10], None)


def test_rest_grow_joins_the_hook_that_a_staff_line_cut_off_and_nothing_else():
    nl = np.zeros((240, 200), bool)
    nl[100:140, 100:120] = True  # the lower hook and the stem of a semicorchea rest
    nl[72:96, 102:118] = True  # the upper hook, 4 px above it: the band of a staff line (rows 96-100) was taken out between them
    nl[100:112, 134:146] = True  # a dot beside it: no part of the symbol
    nl[20:60, 100:120] = True  # another symbol far above (a gap of 12 px, no staff line there)
    nl[104:108, 60:94] = True  # a staff line's leftover beside it
    cr = _Cr(nl, bands=[(95, 101)])
    box = T.rest_grow(cr, nl, [100, 100, 120, 140], "semicorchea")
    assert box == [100, 72, 120, 140]
    assert box[3] - box[1] <= 3.7 * SP
    # the same box when the kind is a corchea (2 spaces at most 2.7): the hook would make it too tall, so it is not joined
    assert T.rest_grow(cr, nl, [100, 100, 120, 140], "corchea")[1] == 100


def test_rest_grow_takes_the_left_hook_a_window_cut_off():
    nl = np.zeros((200, 200), bool)
    nl[100:150, 110:122] = True  # stem and upper hook inside the candidate's window
    cv2.circle(nl.view(np.uint8), (104, 128), 7, 1, -1)  # the lower left hook, outside the window
    cr = _Cr(nl)
    box = T.rest_grow(cr, nl, [108, 100, 124, 150], "semicorchea", vertical=False)
    assert box[0] <= 100 and box[2] == 124  # the hook is in, the right side is as it was
    assert T.rest_grow(cr, nl, [108, 100, 124, 150], "negra", vertical=False)[0] == 108  # no left hook for a negra


def test_rest_dot_is_a_round_blob_on_the_ink_and_not_a_piece_of_a_line_or_a_speck():
    ink = np.zeros((200, 240), bool)
    ink[160:163, :] = True  # a staff line
    box = [100, 60, 124, 132]  # a semicorchea rest, 3 spaces
    cv2.circle(ink.view(np.uint8), (140, 74), 6, 1, -1)  # the dot beside the top hook, 12 px wide
    nl = ink.copy()
    cr = _Cr(nl, ink)
    b = T.rest_dot_on_ink(cr, box, "semicorchea")
    assert b is not None and 10 <= b[2] - b[0] <= 15 and abs((b[0] + b[2]) / 2 - 140) <= 2 and abs((b[1] + b[3]) / 2 - 74) <= 2
    # no dot: the line under it, a speck of 4 px, a dot on the far side of the box, a dot too low
    ink2 = np.zeros((200, 240), bool)
    ink2[158:161, :] = True
    ink2[72:76, 140:144] = True
    cv2.circle(ink2.view(np.uint8), (60, 74), 6, 1, -1)
    cv2.circle(ink2.view(np.uint8), (140, 124), 6, 1, -1)  # 2 spaces under the place of the dot
    assert T.rest_dot_on_ink(_Cr(ink2.copy(), ink2), box, "semicorchea") is None


def test_dot_that_touches_a_staff_line_keeps_its_round_box():
    ink = np.zeros((200, 240), bool)
    ink[72:75, :] = True  # the dot sits on the staff line
    cv2.circle(ink.view(np.uint8), (140, 78), 6, 1, -1)
    nl = ink.copy()
    nl[70:77, :] = False
    cv2.circle(nl.view(np.uint8), (140, 78), 6, 1, -1)
    nl[70:77, :] &= False
    nl[77:85, 134:147] |= ink[77:85, 134:147]  # what is left of the dot below the band
    b = T.rest_dot_on_ink(_Cr(nl, ink), [100, 60, 124, 132], "semicorchea")
    assert b is not None and b[2] - b[0] <= 0.85 * SP


SIL_DATA = T.GRAN / "match" / "silencio-labels.jsonl"
needs_sil = pytest.mark.skipif(not SIL_DATA.is_file() or not (T.CROPS).is_dir(), reason="granular data not on this machine")


def _sil(cid, n):
    res = T.crop_candidates(cid)
    assert res["error"] is None
    return [s for s in res["samples"] if s["categoria"] == "silencios" and s["id"].endswith(f"#silencios-{n}")][0]


def _main(s, label):
    return [b for b in s["boxes"] if b["label"] == label and b["main"]]


@needs_sil
def test_real_semicorchea_rest_holds_both_hooks():
    s = _sil("schumman__piano_works_4__p0101__l5__c2", 13)  # the user: the box held only the lower hook
    b = _main(s, "silencio")[0]
    assert s["subgrupo"] == "semicorchea" and 2.6 * SP <= b["y1"] - b["y0"] <= 3.7 * SP


@needs_sil
def test_real_dotted_rest_has_its_dot_on_the_ink_beside_the_top_hook():
    s = _sil("debussy__full_works__p0410__l1__c1", 2)  # the user: the dot is higher
    b, d = _main(s, "silencio")[0], _main(s, "puntillo")
    assert "con-puntillo" in s["rasgos"] and len(d) == 1
    d = d[0]
    assert d["ink"] and 0.25 * SP <= d["x1"] - d["x0"] <= 0.85 * SP and d["x0"] >= b["x1"] - 0.2 * SP and d["y0"] <= b["y0"] + 1.2 * SP


@needs_sil
def test_real_rest_with_no_dot_on_the_ink_has_no_puntillo():
    s = _sil("mozart__sonatas__p0296__l6__c1", 3)  # a speck of 4 px was taken for a dot
    assert not _main(s, "puntillo") and "con-puntillo" not in s["rasgos"]
