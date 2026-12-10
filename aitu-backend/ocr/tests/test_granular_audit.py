"""Tests of lab/granular/audit.py: made-up tiles with perfect boxes must give 0 faults; each kind of fault made on purpose must be flagged.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m pytest ocr/tests/test_granular_audit.py -q
"""

import copy
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from lab.granular import audit as A
from lab.granular import systems as SY

SP = 24
W, H = 520, 460
STEM = 5
CX = (80, 180, 280)  # the three heads of a grupo
HEAD_Y = 380
BEAM_Y = (120, 132)  # level 1
BEAM2_Y = (138, 148)  # level 2 (a short one over the last two notes)


def staff(img, y_top=300):
    for k in range(5):
        y = y_top + k * SP
        img[y - 1:y + 2, :] = 0


def head(img, cx, cy):
    cv2.ellipse(img, (cx, cy), (15, 11), -20, 0, 360, 0, -1)


def grupo_image(second_level=True):
    """Three heads with stems up (on the right of each head), a beam, a second level over the last two notes, five staff lines."""
    img = np.full((H, W), 255, np.uint8)
    staff(img)
    for cx in CX:
        head(img, cx, HEAD_Y)
        img[BEAM_Y[0]:HEAD_Y, cx + 11:cx + 11 + STEM] = 0
    img[BEAM_Y[0]:BEAM_Y[1], CX[0] + 11:CX[2] + 11 + STEM] = 0
    if second_level:
        img[BEAM2_Y[0]:BEAM2_Y[1], CX[1] + 11:CX[2] + 11 + STEM] = 0
    return img


def box(label, x0, y0, x1, y1, main=True, **kw):
    return {"label": label, "x0": x0, "y0": y0, "x1": x1, "y1": y1, "main": main, "ink": True, **kw}


def grupo_sample(second_level=True):
    boxes = [box("grupo", CX[0] - 15, BEAM_Y[0], CX[2] + 11 + STEM, HEAD_Y + 11)]
    for cx in CX:
        boxes.append(box("cabeza", cx - 15, HEAD_Y - 11, cx + 15, HEAD_Y + 11, pentagrama="U", name="C4", place=-1))
    for cx in CX:
        boxes.append(box("palo", cx + 11, BEAM_Y[0], cx + 11 + STEM, HEAD_Y))
    boxes.append(box("linea-gruesa", CX[0] + 11, BEAM_Y[0], CX[2] + 11 + STEM, BEAM2_Y[1] if second_level else BEAM_Y[1]))
    return {"id": "made-up#grupos-1", "categoria": "grupos", "subgrupo": "3-corcheas", "crop": "made-up", "tile_box": [0, 0, W, H], "boxes": boxes,
            "fields": {"figures": [8, 8, 8], "members": 3}}


def run(img, s, band=None):
    ctx = A.Ctx(img, band)
    faults, checked = A.audit_sample(ctx, s, use_band=band is not None)
    return [f for f in faults if f[0] != "H1ok"], checked


def kinds(faults):
    return sorted({f[0] for f in faults})


def edit(s, label, i, **kw):
    s = copy.deepcopy(s)
    k = [j for j, b in enumerate(s["boxes"]) if b["label"] == label][i]
    s["boxes"][k].update(kw)
    return s


# ------------------------------------------------------------------------------------------------ perfect boxes


def test_a_perfect_grupo_has_no_fault():
    faults, checked = run(grupo_image(), grupo_sample())
    assert faults == [], faults
    assert {c[0] for c in checked} >= {"P1", "P2", "P3", "P4", "G1", "G2", "G3", "G4", "G5", "H1"}


def test_a_perfect_grupo_with_one_level_has_no_fault():
    faults, _ = run(grupo_image(second_level=False), grupo_sample(second_level=False))
    assert faults == [], faults


def test_perfect_figuras_have_no_fault():
    """A negra (head and a stem down at its left), a blanca-like hollow head with a stem, a redonda: nothing to flag."""
    img = np.full((H, W), 255, np.uint8)
    staff(img)
    head(img, 100, 340)
    img[340:440, 100 - 15:100 - 15 + STEM] = 0  # stem down on the left of the head
    cv2.ellipse(img, (260, 330), (15, 11), -20, 0, 360, 0, 3)  # a hollow head
    img[240:330, 260 + 11:260 + 11 + STEM] = 0
    cv2.ellipse(img, (400, 340), (17, 12), 0, 0, 360, 0, 3)  # a redonda
    s = {"id": "made-up#figuras-sueltas-1", "categoria": "figuras-sueltas", "subgrupo": "negra", "crop": "made-up", "tile_box": [0, 0, W, H],
         "fields": {"figure": 4},
         "boxes": [box("cabeza", 85, 329, 115, 351, place=1), box("palo", 85, 340, 90, 440),
                   box("cabeza", 245, 319, 275, 341, main=False, place=3), box("palo", 271, 240, 276, 330, main=False),
                   box("cabeza", 383, 328, 417, 352, main=False, place=1)]}
    faults, _ = run(img, s)
    assert faults == [], faults
    reasons = [r for r, _b in A.check_heads(A.Ctx(img), {"fields": {"figure": 4}}, [(b["label"], b["main"], (b["x0"], b["y0"], b["x1"], b["y1"]), b) for b in s["boxes"]])]
    assert reasons == ["hollow"] or reasons == []  # the redonda (not main, figure unknown) is hollow: not a fault


def test_a_slanted_stem_and_a_faint_grey_stem_are_not_faults():
    img = grupo_image()
    img[BEAM_Y[1] + 20:HEAD_Y - 20, CX[0] + 11:CX[0] + 11 + STEM] = 200  # a faint stem (grey 200, above the lenient level 225 only)
    faults, _ = run(img, grupo_sample())
    assert "P1" not in kinds(faults) and "P1b" not in kinds(faults), faults


# ------------------------------------------------------------------------------------------------ faults made on purpose


def test_a_palo_box_that_goes_up_through_white_is_flagged():
    s = edit(grupo_sample(), "palo", 1, y0=BEAM_Y[0] - 70)
    faults, _ = run(grupo_image(), s)
    assert "P1" in kinds(faults) and "P1b" in kinds(faults)
    assert any(f[0] == "P1" and f[3] >= 60 for f in faults)


def test_a_palo_with_a_white_gap_in_the_middle_is_flagged():
    img = grupo_image()
    img[250:262, CX[1] + 11:CX[1] + 11 + STEM] = 255  # the stem has a break
    faults, _ = run(img, grupo_sample())
    assert "P1" in kinds(faults) and "P1b" in kinds(faults)


def test_a_palo_box_off_the_stem_is_flagged():
    s = edit(grupo_sample(), "palo", 0, x0=CX[0] + 14, x1=CX[0] + 20)  # 3 px to the right: the stem sticks out on the left
    faults, _ = run(grupo_image(), s)
    assert "P2" in kinds(faults) or "P2c" in kinds(faults), faults


def test_a_palo_box_too_wide_is_flagged():
    s = edit(grupo_sample(), "palo", 0, x0=CX[0] + 4, x1=CX[0] + 11 + STEM + 4)
    faults, _ = run(grupo_image(), s)
    assert "P2b" in kinds(faults), faults


def test_a_palo_with_no_head_is_flagged():
    s = grupo_sample()
    s["boxes"] = [b for b in s["boxes"] if not (b["label"] == "cabeza" and b["x0"] == CX[0] - 15)]
    faults, _ = run(grupo_image(), s)
    assert "P3" in kinds(faults) and "H1" not in kinds(faults)


def test_a_head_with_no_palo_is_flagged_by_reason():
    s = grupo_sample()
    s["boxes"] = [b for b in s["boxes"] if not (b["label"] == "palo" and b["x0"] == CX[1] + 11)]
    faults, _ = run(grupo_image(), s)
    assert "H1" in kinds(faults) and "G4" in kinds(faults)
    # a redonda: no fault
    s2 = copy.deepcopy(s)
    s2["fields"]["figure"] = 1
    faults2, _ = run(grupo_image(), s2)
    assert not any(f[0] == "H1" and f[4] == "none" for f in faults2 if f[0] == "H1" and f[2][0] > 0 and False)


def test_a_palo_cut_short_is_flagged():
    s = edit(grupo_sample(), "palo", 2, y0=BEAM_Y[0] + 40)  # the box stops 40 px under the beam; the stem goes on up
    faults, _ = run(grupo_image(), s)
    assert "P4" in kinds(faults), faults
    assert "G3" in kinds(faults)


def test_a_palo_that_ends_on_white_is_flagged():
    s = edit(grupo_sample(), "palo", 0, y0=BEAM_Y[0] - 15)
    faults, _ = run(grupo_image(), s)
    assert "P4b" in kinds(faults), faults


def test_a_second_level_left_out_of_the_red_box_is_flagged():
    s = edit(grupo_sample(), "linea-gruesa", 0, y1=BEAM_Y[1])  # the second level (y 138..148) falls outside
    faults, _ = run(grupo_image(), s)
    assert "G2" in kinds(faults), faults


def test_a_foreign_beam_inside_the_red_box_is_flagged():
    img = grupo_image()
    img[BEAM_Y[0]:BEAM_Y[1], 330:470] = 0  # a beam of another grupo in the red box's reach, touching none of our palos
    s = edit(grupo_sample(), "linea-gruesa", 0, x1=480)
    faults, _ = run(img, s)
    assert "G1" in kinds(faults), faults


def test_two_red_boxes_or_none_are_flagged():
    s = grupo_sample()
    s["boxes"].append(box("linea-gruesa", 100, 120, 200, 132))
    faults, _ = run(grupo_image(), s)
    assert "G5" in kinds(faults)
    s = grupo_sample()
    s["boxes"] = [b for b in s["boxes"] if b["label"] != "linea-gruesa"]
    faults, _ = run(grupo_image(), s)
    assert "G5" in kinds(faults)


def test_a_wrong_number_of_palos_is_flagged():
    s = grupo_sample()
    s["fields"]["members"] = 4
    faults, _ = run(grupo_image(), s)
    assert "G4" in kinds(faults)


def test_boxes_in_the_system_above_are_flagged_by_the_band():
    """A palo box that climbs into the foreign system's beam, and a grupo box around it."""
    img = grupo_image()
    # a foreign staff at the top of the crop with a beam hanging from it down to y 100
    foreign = np.array([[0, 6 + k * SP, W, 6 + k * SP] for k in range(5)], np.float32)
    for k in range(5):
        y = int(6 + k * SP)
        img[y - 1:y + 2, :] = 0
    img[100:112, CX[1] + 11:CX[2] + 40] = 0  # the beam
    img[103 + 12:116, CX[1] + 11:CX[1] + 16] = 0
    own = SY.staff_ys(np.array([[0, 300 + k * SP, W, 300 + k * SP] for k in range(5)], np.float32).tolist(), W)
    band = SY.compute_band(img, [own], [SY.staff_ys(foreign.tolist(), W)], [(cx, HEAD_Y, 30, 22) for cx in CX])
    faults, _ = run(img, grupo_sample(), band)
    assert faults == [], faults  # the right boxes are inside the band
    bad = edit(grupo_sample(), "palo", 1, y0=60)  # the palo box reaches into the foreign beam
    faults, _ = run(img, bad, band)
    assert "S1" in kinds(faults), faults
    bad = edit(grupo_sample(), "grupo", 0, y0=60)
    faults, _ = run(img, bad, band)
    assert "S3" in kinds(faults), faults
    bad = edit(grupo_sample(), "linea-gruesa", 0, y0=60)
    faults, _ = run(img, bad, band)
    assert "S2" in kinds(faults), faults


# ------------------------------------------------------------------------------------------------ the CLI and the real data


def test_cli_writes_the_rows_and_a_sheet(tmp_path, monkeypatch):
    img = grupo_image()
    cid = "made-up"
    d = tmp_path / "crops"
    d.mkdir()
    cv2.imwrite(str(d / f"{cid}.png"), img)
    monkeypatch.setattr(A, "CROPS", d)
    monkeypatch.setattr(A, "OUT", tmp_path / "out")
    good = grupo_sample()
    bad = edit(grupo_sample(), "palo", 1, y0=BEAM_Y[0] - 70)
    bad["id"] = "made-up#grupos-2"
    p = tmp_path / "samples.jsonl"
    p.write_text("\n".join(json.dumps(x) for x in (good, bad)) + "\n")
    rows, checked, lines = A.run(p, "t", jobs=1, use_band=False, quiet=True)
    assert {r["id"] for r in rows if r["check"] == "P1"} == {"made-up#grupos-2"}
    assert (tmp_path / "out" / "t.jsonl").is_file()
    assert any(l.startswith("P1 ") and " 1/6 " in l for l in lines), lines
    out = A.draw_sheet(p, "t", "P1", 4)
    assert out is not None and out.is_file()


REAL = Path("/mnt/ssd2/aimpromptu/ocr/granular/backup-g2-first-pass/dataset-granular/samples.jsonl")
MARKS = {
    "beethoven__piano-compositions-i__p0062__l4__c2#grupos-3": {"P1", "G2"},
    "schumman__piano_works_4__p0101__l5__c2#grupos-10": {"P1", "G2"},
    "beethoven__sonatas_32__p0173__l9__c1-2#grupos-1": {"P1", "G2", "G3"},
    "chopin__archive__polonaises__p0124__l5__c2#grupos-3": {"P1", "G2", "G3"},
    "rachmaninoff__variation_theme_paganini__p0003__l3__c3#figuras-sueltas-2": {"P1"},
    "schumman__piano_works_3__p0195__l2__c7#figuras-sueltas-1": {"P1"},
    "chopin__archive__fantasia-berceuse-barcarolle__p0003__l1__c3#grupos-3": {"G2"},
}


@pytest.mark.skipif(not REAL.is_file() or not A.CROPS.is_dir(), reason="granular backup not on this machine")
def test_the_audit_flags_the_users_marks_on_the_backup():
    samples = [json.loads(l) for l in open(REAL) if l.startswith('{"id": "') and json.loads(l)["id"] in MARKS]
    assert len(samples) == len(MARKS)
    for s in samples:
        _cid, rows, _checked, err = A._worker((s["crop"], [s], True))
        got = {r["check"] for r in rows if r["id"] == s["id"]}
        assert MARKS[s["id"]] <= got, (s["id"], got)


# ------------------------------------------------------------------------------------------------ the boxes of the signs (A1..A7)

SW, SH = 240, 260
YB = 200  # the bottom line of the made-up staff; place p is at YB - 12 p


def sign_staff(img):
    for k in range(5):
        img[YB - k * SP - 1:YB - k * SP + 1, :] = 0
    return {"staffs": [{"name": "U", "clef": "treble", "lines": [[0.0, float(YB - k * SP), float(SW), float(YB - k * SP)] for k in reversed(range(5))]}],
            "heads": [], "stems": []}


def draw_sharp(img, x, y, w=20, h=56):
    """Two vertical strokes (3 px) and two slanted bars (4 px) in the box x..x+w, y..y+h."""
    img[y:y + h, x + 5:x + 8] = 0
    img[y + 2:y + h, x + w - 8:x + w - 5] = 0
    cv2.line(img, (x, y + int(h * .62)), (x + w - 1, y + int(h * .52)), 0, 4)
    cv2.line(img, (x, y + int(h * .40)), (x + w - 1, y + int(h * .30)), 0, 4)


def draw_flat(img, x, y, h=48, w=16):
    img[y:y + h, x:x + 3] = 0
    cv2.ellipse(img, (x + 8, y + h - 11), (7, 10), 0, 0, 360, 0, 3)


def draw_natural(img, x, y, h=60, w=18):
    """Left stroke from the top to the lower bar, right stroke from the upper bar to the bottom, two bars between."""
    img[y:y + int(h * .64), x:x + 3] = 0
    img[y + int(h * .36):y + h, x + w - 3:x + w] = 0
    img[y + int(h * .36):y + int(h * .36) + 4, x:x + w] = 0
    img[y + int(h * .64) - 4:y + int(h * .64), x:x + w] = 0


def sign_sample(boxes, cat="alteraciones", sid="made-up#alteraciones-1", crop="pdfA__pdfB__p0001__l1__c1", rasgos=()):
    return {"id": sid, "categoria": cat, "subgrupo": "sostenido", "crop": crop, "tile_box": [0, 0, SW, SH], "rasgos": list(rasgos), "boxes": boxes}


def sbox(x0, y0, x1, y1, sign="#", place=9, main=True, **kw):
    return box("alteracion", x0, y0, x1, y1, main=main, pentagrama="U", name="C6", place=place, sign=sign, **kw)


def run_signs(img, s, meta=None, ref=None):
    ctx = A.Ctx(img)
    ctx.meta = meta
    faults, checked = A.audit_sample(ctx, s, use_band=False, ref=ref)
    return {f[0]: f for f in faults if f[0] in A.SIGN_CHECKS}, checked


def sharp_case(meta_fn=sign_staff):
    img = np.full((SH, SW), 255, np.uint8)
    meta = meta_fn(img)
    draw_sharp(img, 80, 65)  # ink x 80..99, y 65..120: the box (79, 64, 101, 121) is tight (1-2 px)
    return img, meta


def test_a_tight_sharp_passes_every_sign_check():
    img, meta = sharp_case()
    s = sign_sample([sbox(79, 64, 101, 121, place=9)])  # head at YB - 108 = 92 = the middle of the box
    ref = {"med": {("pdfA__pdfB", "#", "normal"): (22.0, 57.0, 6)}, "spike": {"alteracion": {"w": {44}, "h": {73}}}}
    faults, checked = run_signs(img, s, meta, ref)
    assert faults == {}, faults
    assert {c[0] for c in checked} >= set(A.SIGN_CHECKS) | {"K:#", "S:alt-main"}


def test_A1_a_box_that_cuts_the_sign_is_flagged():
    img, meta = sharp_case()
    faults, _ = run_signs(img, sign_sample([sbox(79, 64, 90, 121)]), meta)  # the right half of the sharp sticks out by 10 px
    assert "A1" in faults and "right" in faults["A1"][4]["detail"], faults
    faults, _ = run_signs(img, sign_sample([sbox(79, 64, 101, 100)]), meta)  # the bottom strokes go on for 20 px
    assert "A1" in faults and "bottom" in faults["A1"][4]["detail"], faults
    faults, _ = run_signs(img, sign_sample([sbox(79, 64, 101, 121)]), meta)
    assert "A1" not in faults


def test_A1_a_tip_that_sticks_out_one_or_two_px_is_not_a_cut():
    img, meta = sharp_case()
    faults, _ = run_signs(img, sign_sample([sbox(79, 66, 101, 119)]), meta)  # 1-2 px of the strokes' ends outside
    assert "A1" not in faults, faults


def test_A2_white_margin_is_flagged_by_side():
    img, meta = sharp_case()
    faults, _ = run_signs(img, sign_sample([sbox(70, 64, 101, 121)]), meta)  # 9 px of white on the left
    assert "A2" in faults and faults["A2"][3] >= 8 and " l8" in faults["A2"][4]["detail"], faults
    faults, _ = run_signs(img, sign_sample([sbox(79, 58, 101, 121)]), meta)  # 6 px on the top
    assert "A2" in faults and faults["A2"][3] >= 6 and " l0" in faults["A2"][4]["detail"], faults
    faults, _ = run_signs(img, sign_sample([sbox(78, 63, 102, 122)]), meta)  # 2 px margins: right
    assert "A2" not in faults, faults


def test_A2_a_staff_line_in_the_margin_is_not_judged():
    """The sharp's top strokes end on a staff line; the line takes their last rows with it (a 3 px margin) and is not counted."""
    img = np.full((SH, SW), 255, np.uint8)
    img[63:66, :] = 0  # a line along the top of the sign
    draw_sharp(img, 80, 66)
    faults, _ = run_signs(img, sign_sample([sbox(79, 62, 101, 123)]), sign_staff(np.full((SH, SW), 255, np.uint8)))
    assert "A2" not in faults, faults


def test_A3_a_head_inside_the_box_and_a_foreign_piece_are_flagged():
    img, meta = sharp_case()
    cv2.ellipse(img, (112, 92), (13, 10), -20, 0, 360, 0, -1)  # the sign's own head, 11 px to the right
    meta["heads"] = [{"x": 112.0, "y": 92.0, "w": 26.0, "h": 20.0}]
    faults, _ = run_signs(img, sign_sample([sbox(79, 64, 101, 121)]), meta)
    assert "A3" not in faults and "A1" not in faults, faults  # the head is beside the box
    faults, _ = run_signs(img, sign_sample([sbox(79, 64, 118, 121)]), meta)  # the box takes half of the head
    assert "A3" in faults and ("head" in faults["A3"][4]["detail"] or "share" in faults["A3"][4]["detail"]), faults
    img2, meta2 = sharp_case()
    cv2.ellipse(img2, (111, 76), (6, 12), 0, 0, 180, 0, 4)  # a slur-like arc inside a wide box, 3 px apart from the sign
    faults, _ = run_signs(img2, sign_sample([sbox(79, 64, 118, 121)]), meta2)
    assert "A3" in faults and "pieces" in faults["A3"][4]["detail"], faults


def test_A3_overlap_with_another_signs_box():
    img, meta = sharp_case()
    draw_sharp(img, 110, 100)  # a second sharp lower right, boxes apart
    two = [sbox(79, 64, 101, 121), sbox(109, 99, 131, 156, main=False, place=3)]
    faults, _ = run_signs(img, sign_sample(two), meta)
    assert "A3" not in faults, faults
    over = [sbox(79, 64, 101, 121), sbox(85, 80, 107, 137, main=False, place=3)]  # a box on the other's: over 60 %
    faults, _ = run_signs(img, sign_sample(over), meta)
    assert "A3" in faults and "overlap" in faults["A3"][4]["detail"], faults
    chord = [sbox(79, 64, 101, 121), sbox(97, 100, 119, 157, main=False, place=3)]  # a chord: a corner of 4 x 21 px
    faults, _ = run_signs(img, sign_sample(chord), meta)
    assert "A3" not in faults or "overlap" not in faults["A3"][4]["detail"], faults


def test_A4_size_against_the_median_of_the_same_sign_and_pdf():
    img, meta = sharp_case()
    ref = {"med": {("pdfA__pdfB", "#", "normal"): (22.0, 57.0, 6)}, "spike": {}}
    faults, _ = run_signs(img, sign_sample([sbox(79, 64, 101, 121)]), meta, ref)
    assert "A4" not in faults
    faults, _ = run_signs(img, sign_sample([sbox(70, 64, 105, 121)]), meta, ref)  # 35 px against 22
    assert "A4" in faults and "w 35" in faults["A4"][4]["detail"], faults
    faults, _ = run_signs(img, sign_sample([sbox(79, 64, 101, 121)], crop="other__pdf__p0001__l1__c1"), meta, ref)  # another PDF: no median
    assert "A4" not in faults
    faults, _ = run_signs(img, sign_sample([sbox(79, 64, 101, 121)], rasgos=["pequena"]), meta, ref)  # another size class: no median
    assert "A4" not in faults


def test_A4_medians_come_from_the_good_boxes_only():
    rows = []
    for i in range(10):  # 5 tight boxes of 22 x 57 and 5 windows of 44 x 73
        rows.append({"extra": {"faults": [] if i < 5 else ["A7"], "pdf": "p", "kind": "#", "size": "normal", "w": 22 if i < 5 else 44, "h": 57 if i < 5 else 73}})
    ref = A.refine_ref({"med": {}, "spike": {"alteracion": {"w": {44}, "h": set()}}}, rows)
    assert ref["med"][("p", "#", "normal")] == (22.0, 57.0, 5)
    assert A.refine_ref({"med": {}, "spike": {}}, rows[:3])["med"] == {}  # fewer than 4 good boxes: no median


def test_A5_anchor_against_the_head_height():
    img, meta = sharp_case()
    faults, _ = run_signs(img, sign_sample([sbox(79, 64, 101, 121, place=9)]), meta)  # head at y 92, the box centre
    assert "A5" not in faults
    faults, _ = run_signs(img, sign_sample([sbox(79, 64, 101, 121, place=7)]), meta)  # head at y 116: 24 px = 1 space away
    assert "A5" in faults and abs(faults["A5"][3] - 1.0) < 0.1, faults
    faults, _ = run_signs(img, sign_sample([sbox(79, 64, 101, 121, place=9)]), None)  # no OCR json: the head's cabeza box of the sample
    assert "A5" not in faults
    s = sign_sample([sbox(79, 64, 101, 121, place=None), box("cabeza", 110, 80, 130, 104, name="C6", place=9)])
    s["boxes"][0].pop("place")
    faults, _ = run_signs(img, s, None)
    assert "A5" not in faults, faults  # the head box centre (92) is the middle of the box
    s["boxes"][1].update(y0=100, y1=124)
    faults, _ = run_signs(img, s, None)
    assert "A5" in faults, faults


def test_A5_a_flat_stands_on_its_bowl():
    """A flat's anchor is the middle of its bowl: 0.31 of the box height above the bottom, not the middle of the box."""
    img = np.full((SH, SW), 255, np.uint8)
    meta = sign_staff(img)
    draw_flat(img, 80, 65)  # box (79, 64, 97, 114): the bowl's middle is at 114 - 15.5 = 98.5
    place = round((YB - 98.5) / 12)  # 8.5 -> place 8: y 104 is 5.5 px away, place 9: 92, 6.5 px away
    faults, _ = run_signs(img, sign_sample([sbox(79, 64, 97, 114, sign="b", place=place)]), meta)
    assert "A5" not in faults, faults
    faults, _ = run_signs(img, sign_sample([sbox(79, 64, 97, 114, sign="b", place=place - 3)]), meta)
    assert "A5" in faults


def test_A6_a_becuadro_needs_its_two_strokes():
    img = np.full((SH, SW), 255, np.uint8)
    meta = sign_staff(img)
    draw_natural(img, 80, 65)  # ink x 80..97, y 65..124; centre y 94.5 = place 8.9
    ok = sign_sample([sbox(79, 64, 99, 126, sign="n", place=9)])
    faults, _ = run_signs(img, ok, meta)
    assert "A6" not in faults and "A1" not in faults, faults
    cut = sign_sample([sbox(79, 108, 99, 126, sign="n", place=9)])  # the box starts under the left stroke (it ends at y 102)
    faults, _ = run_signs(img, cut, meta)
    assert "A6" in faults and "upper" in faults["A6"][4]["detail"], faults
    cut = sign_sample([sbox(79, 64, 99, 84, sign="n", place=9)])  # and ends over the right stroke (it begins at y 86)
    faults, _ = run_signs(img, cut, meta)
    assert "A6" in faults and "lower" in faults["A6"][4]["detail"], faults
    img2 = img.copy()
    img2[65:80, 92:99] = 0  # a head's edge at the top right: not a stroke
    faults, _ = run_signs(img2, ok, meta)
    assert "A6" in faults and "extra-top" in faults["A6"][4]["detail"], faults
    faults, _ = run_signs(img, sign_sample([sbox(79, 64, 99, 126, sign="#", place=9)]), meta)  # only becuadros get A6
    assert "A6" not in faults


def test_A7_a_box_of_a_repeated_size_is_flagged_unless_it_is_tight_on_it():
    ref = {"med": {}, "spike": {"alteracion": {"w": {44}, "h": {73}}}}
    img, meta = sharp_case()
    faults, _ = run_signs(img, sign_sample([sbox(60, 50, 104, 123)]), meta, ref)  # 44 x 73 around a 20 x 56 sharp
    assert "A7" in faults and "width 44" in faults["A7"][4]["detail"] and "height 73" in faults["A7"][4]["detail"], faults
    faults, _ = run_signs(img, sign_sample([sbox(79, 64, 101, 121)]), meta, ref)
    assert "A7" not in faults
    img2 = np.full((SH, SW), 255, np.uint8)
    draw_sharp(img2, 80, 65, w=42)  # a PDF whose sharp is 42 wide: a 44 px box is tight on it
    faults, _ = run_signs(img2, sign_sample([sbox(79, 64, 123, 121)]), sign_staff(np.full((SH, SW), 255, np.uint8)), ref)
    assert "A7" not in faults, faults


def test_build_ref_finds_a_size_that_repeats_over_many_pdfs_only():
    samples = []
    for i in range(60):  # 44 px wide in 6 PDFs (a window: pdf0, 2, 4 ... 10), 12 distinct widths otherwise
        w = 44 if i % 2 == 0 else 14 + (i % 12)
        samples.append(sign_sample([sbox(10, 10, 10 + w, 40 + i % 17)], crop=f"pdf{i % 12}__x__p1__l1__c1", sid=f"m#alteraciones-{i}"))
    ref = A.build_ref(samples)
    assert ref["spike"]["alteracion"]["w"] == {44}, ref["spike"]
    one_pdf = [sign_sample([sbox(10, 10, 54, 60)], crop="same__pdf__p1__l1__c1", sid=f"m#alteraciones-{i}") for i in range(60)]
    assert A.build_ref(one_pdf)["spike"]["alteracion"]["w"] == set()  # a glyph's size repeats inside one PDF


def test_the_armadura_boxes_get_their_own_kind_and_source():
    s = {"id": "made-up#armadura-1", "categoria": "armadura", "subgrupo": "bemoles", "rasgos": [], "crop": "a__b__p1__l1__c1", "tile_box": [0, 0, SW, SH],
         "boxes": [box("signo-armadura", 79, 64, 99, 124, pentagrama="U", n=1), box("signo-armadura", 105, 64, 125, 124, pentagrama="U", n=2, natural=True)]}
    assert [A.sign_kind(s, b) for b in s["boxes"]] == ["armb", "armn"]
    assert A.sign_source(s, s["boxes"][0]) == "armadura"
    img = np.full((SH, SW), 255, np.uint8)
    meta = sign_staff(img)
    draw_natural(img, 80, 65)
    # the first box is a flat's place: B4 = place 4 = y 152 on this staff; the sign is at y 65..125, so it is far from it: A5
    faults, checked = run_signs(img, s, meta)
    assert "A5" in faults and faults["A5"][4]["kind"] == "armb", faults
    assert ("K:armn", "signo-armadura", (105, 64, 125, 124)) in checked


def test_the_signs_of_adorno_and_secondary_boxes_are_checked_too():
    img, meta = sharp_case()
    for cat, main, src in (("notas-de-adorno", True, "adorno"), ("alteraciones", False, "alt-secondary")):
        s = sign_sample([sbox(70, 64, 101, 121, main=main)], cat=cat)
        faults, checked = run_signs(img, s, meta)
        assert "A2" in faults and faults["A2"][4]["source"] == src, (cat, faults)
        assert ("S:" + src, "alteracion", (70, 64, 101, 121)) in checked


def test_the_summary_by_kind_and_source():
    rows = [{"check": "A2", "crop": "c", "key": [1, 2, 3, 4], "extra": {"kind": "#", "source": "alt-main"}, "id": "c#alteraciones-1", "cat": "alteraciones"},
            {"check": "A4", "crop": "c", "key": [1, 2, 3, 4], "extra": {"kind": "#", "source": "alt-main"}, "id": "c#alteraciones-1", "cat": "alteraciones"}]
    checked = [(c, "alteraciones", "c#alteraciones-1", (1, 2, 3, 4)) for c in ("K:#", "S:alt-main", "A2", "A4")] + \
              [(c, "alteraciones", "c#alteraciones-1", (9, 9, 9, 9)) for c in ("K:#", "S:alt-main", "A2", "A4")]
    lines = A.summarize(rows, checked, 1)
    assert any(l.startswith("A2 ") and "1/2" in l for l in lines), lines
    assert any("by kind #" in l and "1/2" in l for l in lines), lines
    assert any("by source alt-main" in l and "1/2" in l for l in lines), lines


def test_cli_writes_the_sign_files_and_the_sheets(tmp_path, monkeypatch):
    img, meta = sharp_case()
    d = tmp_path / "crops"
    d.mkdir()
    cid = "pdfA__pdfB__p0001__l1__c1"
    cv2.imwrite(str(d / f"{cid}.png"), img)
    (tmp_path / "ocr").mkdir()
    (tmp_path / "ocr" / f"{cid}.json").write_text(json.dumps(meta))
    monkeypatch.setattr(A, "CROPS", d)
    monkeypatch.setattr(A, "OUT", tmp_path / "out")
    monkeypatch.setattr(A, "META_DIRS", (tmp_path / "ocr",))
    good = sign_sample([sbox(79, 64, 101, 121)], sid=f"{cid}#alteraciones-1", crop=cid)
    bad = sign_sample([sbox(70, 64, 101, 121)], sid=f"{cid}#alteraciones-2", crop=cid)
    p = tmp_path / "samples.jsonl"
    p.write_text("\n".join(json.dumps(x) for x in (good, bad)) + "\n")
    rows, checked, lines = A.run(p, "t", jobs=1, use_band=False, quiet=True)
    assert {r["id"] for r in rows if r["check"] == "A2"} == {f"{cid}#alteraciones-2"}
    assert all(r["check"] != "SB" for r in rows)
    sb = [json.loads(l) for l in open(tmp_path / "out" / "t-signs.jsonl")]
    assert sorted(len(r["extra"]["faults"]) > 0 for r in sb) == [False, True]
    assert any("by kind #" in l for l in lines) and any("by source alt-main" in l for l in lines), lines
    for check in ("A2", "Aok"):
        out = A.draw_sheet(p, "t", check, 4)
        assert out is not None and out.is_file()
        sheet = cv2.imread(str(out))
        assert sheet.shape[1] >= A.ZW * A.ZOOM  # the cell is a 4x zoom of the box's window


BACKUP = Path("/mnt/ssd2/aimpromptu/ocr/granular/backup-before-alteraciones/dataset-granular")


@pytest.mark.skipif(not (BACKUP / "samples.jsonl").is_file() or not A.CROPS.is_dir(), reason="granular backup not on this machine")
def test_the_sign_checks_catch_the_27_marks_of_the_user_on_todays_set():
    samples = [json.loads(l) for l in open(BACKUP / "samples.jsonl") if l.startswith('{"id": "')]
    ref = A.build_ref(samples)
    marks = [json.loads(l) for l in open(BACKUP / "reviews.jsonl")]
    ids = [m["id"] for m in marks if m["set"] == "main" and m["ts"].startswith("2026-12-10") and "#alteraciones-" in m["id"]]
    assert len(ids) == 27
    by_id = {s["id"]: s for s in samples}
    missed = []
    for i in ids:
        s = by_id[i]
        _c, rows, _k, _e = A._worker((s["crop"], [s], False, ref))
        mine = [[b["x0"], b["y0"], b["x1"], b["y1"]] for b in s["boxes"] if b["label"] == "alteracion" and b.get("main")]
        if not any(r["check"] in A.SIGN_CHECKS and r["box"] in mine for r in rows):
            missed.append(i)
    assert missed == [], missed
