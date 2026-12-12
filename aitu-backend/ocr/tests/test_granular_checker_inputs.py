"""Phase 3B.3.4: the box file (boxmap) and the inputs of the checker (inputs). No network, no model."""

from __future__ import annotations

import json

import cv2
import numpy as np
import pytest
from aitu_ocr.annotation import parse

from lab.granular.checker import boxmap as bm
from lab.granular.checker import inputs as inp

# a treble pentagrama (U) with its bottom line at y=196 and 24 px per staff space; place p is at y = 196 - 12 p
STAFF = {"name": "U", "clef": "treble", "lines": [[0.0, 100.0 + 24 * k, 800.0, 100.0 + 24 * k] for k in range(5)]}
BASS = {"name": "L", "clef": "bass", "lines": [[0.0, 300.0 + 24 * k, 800.0, 300.0 + 24 * k] for k in range(5)]}


def head(i, x, place, staff="U", name="X"):
    y = (196.0 if staff == "U" else 396.0) - 12 * place
    return {"i": i, "x": float(x), "y": y, "w": 30.0, "h": 24.0, "staff": staff, "place": place, "name": name, "small": False, "score": 0.9}


def ocr_of(heads, bars=(), staffs=(STAFF,), W=800, H=450):
    return {"id": "t", "W": W, "H": H, "staffs": list(staffs), "heads": heads, "bars": [{"x": float(b), "kind": "normal"} for b in bars], "stems": []}


ANN = """ann 1
ctx U=treble L=bass key=0
U: E4:4 up
U: G4:4 up
U: B4,D5:4 dn
bar
U: F5:4 dn
"""


def by_name(d):
    return {(h["line"], h["name"]): h for h in d["heads"]}


def test_boxmap_exact():
    ocr = ocr_of([head(0, 100, 0), head(1, 200, 2), head(2, 300, 4), head(3, 300, 6), head(4, 500, 8)], bars=[400])
    st: list[str] = []
    d = bm.boxmap(ANN, ocr, st)
    assert st == ["exact"] * 5
    assert [h["id"] for h in d["heads"]] == [0, 1, 2, 3, 4]
    assert all(not h["est"] for h in d["heads"])
    h = by_name(d)[(2, "E4")]
    assert h["box"] == [85.0, 184.0, 115.0, 208.0]  # the OCR head x, y is the centre; 30 x 24
    assert [(h["part"], h["unit"], h["head"]) for h in d["heads"] if h["line"] == 4] == [("U", 0, 0), ("U", 0, 1)]
    # line numbers are 0-based: `ann 1` is line 0, the ctx line 1
    assert [h["line"] for h in d["heads"]] == [2, 3, 4, 4, 6]
    bar = [m for m in d["marks"] if m["kind"] == "bar"][0]
    assert bar["line"] == 5 and bar["box"] == [397.0, 100.0, 403.0, 196.0] and bar["id"] == 0


def test_boxmap_shifted_place_is_matched_within_two_steps():
    ocr = ocr_of([head(0, 100, 0), head(1, 200, 3), head(2, 300, 4), head(3, 300, 7), head(4, 500, 8)])
    st: list[str] = []
    d = bm.boxmap(ANN, ocr, st)
    assert st == ["exact", "near1", "exact", "near1", "exact"]
    assert all(not h["est"] for h in d["heads"])
    assert d["heads"][1]["id"] == 1  # G4 is matched to the OCR head one step off: its box is on the ink


def test_boxmap_missing_head_gets_an_estimated_box():
    ocr = ocr_of([head(0, 100, 0), head(1, 300, 4), head(2, 300, 6), head(3, 500, 8)])  # the G4 column is lost
    st: list[str] = []
    d = bm.boxmap(ANN, ocr, st)
    assert st == ["exact", "est", "exact", "exact", "exact"]
    g4 = d["heads"][1]
    assert g4["est"] and g4["id"] is None and g4["name"] == "G4"
    x0, y0, x1, y1 = g4["box"]
    assert x1 - x0 == 30 and y1 - y0 == 24
    assert 100 < (x0 + x1) / 2 < 300  # between its neighbour columns
    assert (y0 + y1) / 2 == pytest.approx(196 - 12 * 2)  # place 2 on its staff
    # a head lost inside a matched column: the column's own x
    ocr = ocr_of([head(0, 100, 0), head(1, 200, 2), head(2, 300, 4), head(3, 500, 8)])
    d = bm.boxmap(ANN, ocr)
    d5 = [h for h in d["heads"] if h["name"] == "D5"][0]
    assert d5["est"] and (d5["box"][0] + d5["box"][2]) / 2 == pytest.approx(300)


def test_boxmap_again_head_has_the_box_of_the_earlier_head():
    ann = "ann 1\nctx U=treble L=bass key=0\nU: E5:16 dn b1 =E5:8 up b2\nU: G5:16 dn b1\n"
    ocr = ocr_of([head(0, 100, 7), head(1, 200, 9)])
    st: list[str] = []
    d = bm.boxmap(ann, ocr, st)
    assert st == ["exact", "again", "exact"]
    a, b = d["heads"][0], d["heads"][1]
    assert b["name"] == "E5" and b["box"] == a["box"] and b["id"] == a["id"] and b["unit"] == 1 and not b["est"]


def test_boxmap_aligns_by_order_not_by_position_when_a_column_is_missing():
    ann = "ann 1\nctx U=treble L=bass key=0\nU: E4:8\nU: E4:8\nU: E4:8\nU: G4:8\n"
    ocr = ocr_of([head(0, 100, 0), head(1, 300, 0), head(2, 400, 2)])  # the third E4 is lost
    d = bm.boxmap(ann, ocr)
    assert [h["est"] for h in d["heads"]] == [False, False, True, False]
    assert d["heads"][3]["id"] == 2


def test_boxmap_second_on_both_sides_of_a_stem_is_one_column():
    ann = "ann 1\nctx U=treble L=bass key=0\nU: E4,F4:4 up\nU: G4:4 up\n"
    ocr = ocr_of([head(0, 100, 0), head(1, 128, 1), head(2, 300, 2)])
    st: list[str] = []
    bm.boxmap(ann, ocr, st)
    assert st == ["exact"] * 3


# ---------------------------------------------------------------------------------------------------------------- inputs


ANN2 = """ann 1
ctx U=treble L=bass key=3b
clef L bass
U: #A5:8 up b1 gr L: C2,C3:2.
U: bB4,D5:8 dn b1 L: E3:4
bar
8va U start
U: C5:4. up
"""


def test_ids_order_and_listing_text():
    ann = parse(ANN2)
    lines, ids = inp.listing(ann, {"h1": 2, "h2": 3})
    assert list(ids) == ["h1", "h2", "h3", "h4", "h5", "h6", "h7"]
    # column 0: the pentagramas top to bottom (U, then L), heads lowest first
    assert [ids[h]["pentagrama"] for h in ("h1", "h2", "h3")] == ["U", "L", "L"]
    assert ids["h1"] == {"column": 0, "pentagrama": "U", "unit": 0, "head": 0, "line": 3}
    assert ids["h4"] == {"column": 1, "pentagrama": "U", "unit": 0, "head": 0, "line": 4}
    assert ids["h5"]["head"] == 1 and ids["h6"]["pentagrama"] == "L"
    assert lines[0] == "-- clef L bass"
    assert lines[1] == "h1  bar 1  U  A5  sign: #  figure: 8, in beam group 1, grace note  dots: 0  [image 2]"
    assert lines[2] == "h2  bar 1  L  C2  sign: none  figure: 2  dots: 1  [image 3]"
    assert lines[3].startswith("h3  bar 1  L  C3")
    assert lines[4] == "h4  bar 1  U  B4  sign: b  figure: 8, in beam group 1  dots: 0  [image 1]"
    assert lines[7:] == ["-- bar line", "-- 8va U start", "h7  bar 2  U  C5  sign: none  figure: 4  dots: 1  [image 1]"]


def test_again_head_has_no_id():
    ann = parse("ann 1\nctx U=treble L=bass key=0\nU: E5:16 dn b1 =E5:8 up b2\nU: G5:16 dn b1\n")
    lines, ids = inp.listing(ann)
    assert len(ids) == 2 and len(lines) == 2


def test_ctx_sentence_and_template_fill():
    assert inp.ctx_sentence(parse(ANN2)) == "Clefs at the left edge: U treble, L bass. Key signature: 3 flats."
    assert inp.ctx_sentence(parse("ann 1\nctx U=treble key=1#\nU: C5:4\n")).endswith("Key signature: 1 sharp.")
    assert inp.ctx_sentence(parse("ann 1\nctx U=treble key=0\nU: C5:4\n")).endswith("Key signature: none.")
    tpl = 'A {ctx}\nB {listing}\n{"corrections": [ ... ]}\n{"op": "place", "head": "h7"}'
    out = inp.fill_template(tpl, "CTX", "L1\nL2")
    assert out == 'A CTX\nB L1\nL2\n{"corrections": [ ... ]}\n{"op": "place", "head": "h7"}'
    real = (inp.HERE / "prompt_v1.md").read_text()
    filled = inp.fill_template(real, "CTX", "LST")
    assert "{ctx}" not in filled and "{listing}" not in filled and "CTX" in filled and "LST" in filled
    assert '{"corrections": [ ... ]}' in filled


def test_doubts_block():
    ids = {"h1": {"column": 0, "pentagrama": "U"}, "h2": {"column": 0, "pentagrama": "L"}, "h3": {"column": 0, "pentagrama": "U"}}
    s = inp.doubts_block([{"column": 0, "pentagrama": "U", "why": "beat sum"}], ids)
    assert "Doubts of a rule checker (they may be false alarms):" in s and "- h1, h3 (U): beat sum" in s
    assert inp.doubts_block(None, ids) == ""


def _boxes(n, x0=50.0, dx=100.0):
    return [{"id": f"h{k + 1}", "part": "U", "box": [x0 + dx * k, 150.0, x0 + dx * k + 30, 174.0]} for k in range(n)]


def test_patch_count_cap_merges_neighbour_compases():
    # 16 compases of one head each, two staffs: 32 patches before the cap
    heads = []
    for k in range(16):
        for s, y in (("U", 150.0), ("L", 350.0)):
            heads.append({"id": f"h{len(heads) + 1}", "part": s, "box": [50.0 + 100 * k, y, 80.0 + 100 * k, y + 24]})
    ocr = ocr_of([], bars=[100 * k for k in range(1, 16)], staffs=(STAFF, BASS), W=1600)
    p = inp.plan_patches(heads, ocr)
    assert len(p) <= inp.MAX_PATCHES == 12
    assert sorted(i for q in p for i in q["heads"]) == list(range(32))  # every head is in one patch
    # fewer compases: one patch per compás and pentagrama, compás by compás, top staff first
    p = inp.plan_patches(heads[:6], ocr_of([], bars=[100, 200], staffs=(STAFF, BASS), W=300))
    assert [(q["staff"], round(q["x"][0])) for q in p] == [("U", -4), ("L", -4), ("U", 96), ("L", 96), ("U", 196), ("L", 196)]
    # the patch holds the staff lines with 3 spaces of margin and every boxed head
    q = p[0]
    assert q["y"][0] <= 100 - 3 * 24 + 1 and q["y"][1] >= 196 + 3 * 24 - 1


def test_build_writes_prompt_images_and_ids(tmp_path, monkeypatch):
    monkeypatch.setattr(inp, "CROP_DIR", tmp_path)
    img = np.full((450, 800, 3), 255, np.uint8)
    for k in range(5):
        cv2.line(img, (0, 100 + 24 * k), (800, 100 + 24 * k), (0, 0, 0), 2)
    cv2.imwrite(str(tmp_path / "t.png"), img)
    ocr = ocr_of([head(0, 100, 0), head(1, 200, 2), head(2, 300, 4), head(3, 300, 6), head(4, 500, 8)], bars=[400])
    boxes = bm.boxmap(ANN, ocr)
    r = inp.build("t", ANN, boxes, tmp_path / "out", "v1", doubts=[{"column": 2, "pentagrama": "U", "why": "x"}], ocr=ocr)
    assert len(r["images"]) == 3  # the crop + 2 compases of the U staff
    first = cv2.imread(r["images"][0])
    assert first.shape[:2] == (300, 533)  # 16 px per staff space: 24 -> 16
    patch = cv2.imread(r["images"][1])
    assert patch.shape[0] == pytest.approx((96 + 6 * 24) * 40 / 24, abs=6)  # staff + 3 spaces above and below, 40 px per space
    assert (patch[..., 2] > 200).any() and ((patch[..., 0] < 50) & (patch[..., 2] > 200)).any()  # red boxes drawn
    assert json.load(open(tmp_path / "out" / "ids.json")) == r["ids"]
    assert json.load(open(tmp_path / "out" / "images.json")) == r["images"]
    assert (tmp_path / "out" / "prompt.txt").read_text() == r["prompt"]
    assert "[image 2]" in r["prompt"] and "[image 3]" in r["prompt"] and "Doubts of a rule checker" in r["prompt"]
    assert "{ctx}" not in r["prompt"] and "{listing}" not in r["prompt"]
    assert list(r["ids"]) == ["h1", "h2", "h3", "h4", "h5"]


def _lab_rect(lab):
    return (lab[0], lab[1], lab[0] + lab[2], lab[1] + lab[3])


def test_label_is_centred_on_the_right_of_its_box_and_touches_it():
    rects = [[100.0, 100.0, 150.0, 140.0], [300.0, 100.0, 350.0, 140.0]]
    gray = np.full((300, 500), 255, np.uint8)
    labs = inp.place_labels(rects, ["h1", "h2"], gray, (500, 300))
    for r, lab in zip(rects, labs):
        assert not lab[4]
        assert lab[0] - r[2] <= 2 and lab[0] >= r[2]  # touching, on the right
        assert lab[1] + lab[3] / 2 == pytest.approx((r[1] + r[3]) / 2)  # centred on the box
        assert 16 <= lab[3] <= 18
    assert inp.label_failures(rects, labs) == []


def test_label_goes_left_when_the_right_is_blocked_and_leader_when_both_are():
    # a second: the neighbour box is right against the first one
    rects = [[100.0, 100.0, 150.0, 140.0], [152.0, 120.0, 202.0, 160.0]]
    gray = np.full((300, 500), 255, np.uint8)
    labs = inp.place_labels(rects, ["h1", "h2"], gray, (500, 300))
    assert labs[0][0] + labs[0][2] <= rects[0][0] and not labs[0][4]  # h1: left of its box, same y
    assert labs[0][1] + labs[0][3] / 2 == pytest.approx(120.0)
    assert labs[1][0] >= rects[1][2] and not labs[1][4]
    # boxes on both sides and no room: a leader line
    rects = [[100.0, 100.0, 150.0, 140.0], [152.0, 100.0, 202.0, 140.0], [48.0, 100.0, 98.0, 140.0]]
    labs = inp.place_labels(rects, ["h1", "h2", "h3"], gray, (500, 300))
    assert labs[0][4]
    assert all(_lab_rect(a) != _lab_rect(b) and inp._inter(_lab_rect(a), _lab_rect(b)) == 0 for i, a in enumerate(labs) for b in labs[i + 1 :])


def test_labels_do_not_overlap_each_other_or_other_boxes():
    rects = [[100.0 + 55 * k, 100.0, 140.0 + 55 * k, 124.0] for k in range(6)] + [[100.0, 130.0 + 20 * k, 140.0, 170.0 + 20 * k] for k in range(4)]
    gray = np.full((400, 600), 255, np.uint8)
    labs = inp.place_labels(rects, [f"h{k + 1}" for k in range(len(rects))], gray, (600, 400))
    for a in range(len(labs)):
        ra = _lab_rect(labs[a])
        for b in range(a + 1, len(labs)):
            assert inp._inter(ra, _lab_rect(labs[b])) == 0
        assert all(inp._inter(ra, r) == 0 for j, r in enumerate(rects) if j != a)


def test_wide_compas_is_split_at_the_widest_gap_near_the_middle_and_patches_stay_narrow():
    # one compás of 2000 crop px: heads every 100 px, a wider gap (200 px) near the middle
    xs = [50 + 100 * k for k in range(10)] + [1250 + 100 * k for k in range(9)]
    heads = [{"id": f"h{k + 1}", "part": "U", "box": [x, 150.0, x + 30, 174.0]} for k, x in enumerate(xs)]
    ocr = ocr_of([], staffs=(STAFF,), W=2200)
    p = inp.plan_patches(heads, ocr)
    assert len(p) >= 3
    assert sorted(i for q in p for i in q["heads"]) == list(range(19))
    for q in p:
        assert (q["x"][1] - q["x"][0]) * inp.PATCH_PPS / q["sp"] + 2 * inp.SIDE_PAD <= inp.MAX_WIDTH
    # the first cut falls in the widest gap (between x=950..1250 boxes), not inside a run of heads
    cuts = sorted(q["x"][1] for q in p[:-1])
    assert any(1000 < c < 1260 for c in cuts)
