"""Tests of lab/granular/match.py (3B.1.3): the truth-to-OCR matcher of the elements attached to notes.

Ten dev crops, picked by reading their ``.ann``; the OCR JSON is the one on disk (granular/ocr, else the viewer's). The tests are skipped when
the OCR JSON of a crop is not there. Run:

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m pytest ocr/tests/test_granular_match.py -q
"""

from __future__ import annotations

import pytest

from aitu_ocr.annotation.model import Head, Unit
from lab.granular import match as M

M_CACHE: dict[str, tuple[list, list]] = {}


def run(cid: str):
    if cid not in M_CACHE:
        if M.load_ocr(cid) is None:
            pytest.skip(f"no OCR JSON for {cid}")
        M_CACHE[cid] = M.match_units(cid)
    return M_CACHE[cid]


def rec(cid: str, key: str) -> dict:
    recs, fails = run(cid)
    hit = [r for r in recs if r["key"] == key]
    assert len(hit) == 1, f"{key}: {len(hit)} records ({[r['key'] for r in recs]}, failures {[(f['key'], f['reason']) for f in fails]})"
    return hit[0]


def labels(r: dict) -> list[str]:
    return [p["label"] for p in r["parts"]]


def names(r: dict, label: str = "cabeza") -> list[str]:
    return [p["name"] for p in r["parts"] if p["label"] == label]


def u(figure: int, *names: str) -> Unit:
    return Unit(heads=[Head(n[0], int(n[1:])) for n in names] or [Head("C", 4)], figure=figure)


# ------------------------------------------------------------------------------------------------ subgrupo functions (made-up units)


@pytest.mark.parametrize(
    "figs, want",
    [
        ([8, 8], "2-corcheas"),
        ([8, 8, 8], "3-corcheas"),
        ([8, 8, 8, 8], "mas-de-3-corcheas"),
        ([8] * 7, "mas-de-3-corcheas"),
        ([16, 16], "2-semicorcheas"),
        ([16, 16, 16], "3-semicorcheas"),
        ([16] * 6, "mas-de-3-semicorcheas"),
        ([8, 16], "corchea-y-semicorchea"),
        ([16, 8], "corchea-y-semicorchea"),
        ([8, 16, 16], "corcheas-y-semicorcheas"),
        ([8, 8, 16, 16], "corcheas-y-semicorcheas"),
        ([32, 32, 32, 32], "fusas-y-semifusas"),
        ([16, 32, 64], "fusas-y-semifusas"),
        ([8, 32], "otros"),  # an 8 is longer than 16: the README says "nothing longer than 16"
        ([4, 8], "otros"),
        ([2, 8, 8], "otros"),
    ],
)
def test_grupo_subgrupo(figs, want):
    assert M.grupo_subgrupo([u(f, "C5") for f in figs]) == want


def test_a_chord_counts_once_in_a_grupo():
    # three members, one of them a chord: still 3-corcheas (members are units)
    assert M.grupo_subgrupo([u(8, "C5"), u(8, "C4", "E4", "G4"), u(8, "D5")]) == "3-corcheas"


@pytest.mark.parametrize(
    "unit, same, want",
    [
        (u(1, "C5"), False, "redonda"),
        (u(2, "C5"), False, "blanca"),
        (u(4, "C5"), False, "negra"),
        (u(8, "C5"), False, "corchea"),
        (u(16, "C5"), False, "semicorchea"),
        (u(32, "C5"), False, "fusa-o-semifusa"),
        (u(64, "C5"), False, "fusa-o-semifusa"),
        (u(4, "C4", "E4"), False, "acorde"),
        (u(1, "C4", "E4", "G4"), False, "acorde"),
        (u(4, "C5"), True, "misma-nota-dos-lados"),
        (u(4, "C4", "E4"), True, "misma-nota-dos-lados"),  # the same pitch twice wins over the chord
    ],
)
def test_figura_subgrupo(unit, same, want):
    assert M.figura_subgrupo(unit, same) == want


def test_misma_nota_from_a_made_up_truth():
    t = M.truth_from_text("ann 1\nctx U=treble L=bass key=0\nU: C5:2 up C5:4 dn E4:4 up\n")
    c5a, c5b, e4 = t.units
    assert M._same_pitch(c5a, t.units) and M._same_pitch(c5b, t.units)
    assert not M._same_pitch(e4, t.units)


def test_grupo_crossing_a_bar_from_a_made_up_truth():
    # no dev crop has a grupo across a bar line: checked on a made-up annotation
    t = M.truth_from_text(
        "ann 1\nctx U=treble L=bass key=0\nU: C5:8 up b1\nU: D5:8 up b1\nbar\nU: E5:8 up b1\nU: F5:8 up b1\nU: G5:8 up b2\nU: A5:8 up b2\nbar\n"
    )
    assert t.bars == [2, 6]
    b1 = [tu for tu in t.units if tu.unit.grupo == 1]
    b2 = [tu for tu in t.units if tu.unit.grupo == 2]
    assert M.crosses_bar(t, b1) is True
    assert M.crosses_bar(t, b2) is False


def test_rasgos_are_filtered_by_the_categories():
    assert M._rasgos("figuras-sueltas", ["con-puntillo", "pequena", "palo-arriba"]) == ["con-puntillo", "palo-arriba"]
    assert M._rasgos("alteraciones", ["pequena", "en-acorde", "pequena"]) == ["pequena", "en-acorde"]


# ------------------------------------------------------------------------------------------------ real dev crops


def test_plain_grupo_and_a_figura_in_one_column():
    cid = "mozart__klavierstucke__p0157__l6__c6"  # U: F4:8 up L: F3:8 up b1 / L: F2:8 up b1 / bar repeat-end
    g = rec(cid, "grupos:L:b1")
    assert g["categoria"] == "grupos" and g["subgrupo"] == "2-corcheas" and g["match"] == "full"
    assert names(g) == ["F3", "F2"]
    assert labels(g).count("palo") == 2 and labels(g).count("linea-gruesa") == 1 and labels(g)[0] == "grupo"
    assert g["fields"]["figures"] == [8, 8] and g["fields"]["counts"] == ["0/1", "1/0"]
    assert g["staves"] == ["L"] and g["rasgos"] == []
    assert g["truth"] == ["L: F3:8 up b1", "L: F2:8 up b1"]
    f = rec(cid, "figuras-sueltas:U:c0u0")  # the corchea above it has no grupo: a figura with a gancho
    assert f["subgrupo"] == "corchea" and f["rasgos"] == ["palo-arriba"]
    assert labels(f) == ["cabeza", "palo", "gancho"] and names(f) == ["F4"]


def test_grupo_between_the_two_pentagramas_and_a_tresillo_number():
    cid = "debussy__full_works__p0236__l5__c1"  # b1: L C2, L G2, U C3 (clef U bass); t1=3 on the same three; grace #D6; chords con puntillo
    g = rec(cid, "grupos:UL:b1")
    assert g["subgrupo"] == "3-semicorcheas" and g["staves"] == ["U", "L"]
    assert {"entre-manos", "palos-arriba-y-abajo", "varias-paralelas"} <= set(g["rasgos"])
    assert names(g) == ["C2", "G2", "C3"]  # C3 is read with the clef bass that the truth puts before it
    assert [p["staff"] for p in g["parts"] if p["label"] == "cabeza"] == ["L", "L", "U"]
    n = rec(cid, "otros:UL:t1")  # a tuplet number is text (the user, 2026-12-09): otros / texto, label texto
    assert n["categoria"] == "otros" and n["subgrupo"] == "texto" and n["fields"]["n"] == 3 and n["fields"]["members"] == 3
    assert labels(n) == ["texto"] and n["fields"]["located"] == "ocr-digit"
    # the "3" sits between the two pentagramas, not on the clef or on a head (checked on the drawing)
    x0, y0, x1, y1 = n["parts"][0]["box"]
    assert 360 < x0 < x1 < 430 and 370 < y0 < y1 < 430


def test_chord_of_redondas():
    cid = "chopin__archive__preludes__p0045__l3__c5"  # U: C4,E4,G4,C5:1 L: C3,G3:1
    a = rec(cid, "figuras-sueltas:U:c0u0")
    assert a["subgrupo"] == "acorde" and names(a) == ["C4", "E4", "G4", "C5"] and "en-lineas-adicionales" in a["rasgos"]
    assert labels(a) == ["cabeza"] * 4  # a redonda has no stem
    b = rec(cid, "figuras-sueltas:L:c0u0")
    assert b["subgrupo"] == "acorde" and names(b) == ["C3", "G3"] and b["rasgos"] == []


def test_unison_two_stems_on_one_head_in_two_grupos():
    cid = "rachmaninoff__nocturnes__p0009__l1__c1"  # U: A4:8 dn b2 =A4:16 up b1=0/2 ...
    up, dn = rec(cid, "grupos:U:b1"), rec(cid, "grupos:U:b2")
    assert up["subgrupo"] == "mas-de-3-semicorcheas" and dn["subgrupo"] == "3-corcheas"
    assert up["fields"]["counts"][0] == "0/2"  # the written counts of the `=` unit
    head_a4 = lambda r: [p["ocr"] for p in r["parts"] if p["label"] == "cabeza" and p["name"] == "A4"]  # noqa: E731
    assert head_a4(up) and head_a4(up) == head_a4(dn)  # the same OCR head, two stems
    stems_up = {tuple(p["box"]) for p in up["parts"] if p["label"] == "palo"}
    stems_dn = {tuple(p["box"]) for p in dn["parts"] if p["label"] == "palo"}
    assert not stems_up & stems_dn and len(stems_dn) == 3


def test_puntillo_and_trino_zigzag():
    cid = "chopin__archive__waltzes__p0056__l6__c6"  # U: ~A4:2. up trzz
    f = rec(cid, "figuras-sueltas:U:c0u0")
    assert f["subgrupo"] == "blanca" and f["rasgos"] == ["con-puntillo", "palo-arriba"]
    assert labels(f) == ["cabeza", "palo", "puntillo"]
    p = rec(cid, "puntillos:U:c0u0:dots")
    assert p["subgrupo"] == "puntillo" and labels(p) == ["puntillo"]
    dot, head = p["parts"][0]["box"], f["parts"][0]["box"]
    assert dot[0] > head[2] - 4 and abs((dot[1] + dot[3]) / 2 - (head[1] + head[3]) / 2) < 24  # right of the head
    t = rec(cid, "otros:U:c0u0:trzz")
    assert t["subgrupo"] == "trino-zigzag" and t["fields"]["trill"] == "trzz" and labels(t) == ["trino"]
    assert t["fields"]["located"] == "r07" and t["parts"][0]["box"][2] - t["parts"][0]["box"][0] > 100  # the wavy line, found by the 07 reader


def test_grace_notes_and_a_failure_with_its_reason():
    cid = "mozart__piano_concerto_no9__p0001__l4__c5"  # U: C3,C4:4 up ... G3:8 gr/ / G4:8 dn b1 / C4:8 gr/ ...
    for col, name in ((1, "G3"), (3, "C4"), (5, "E4")):
        r = rec(cid, f"notas-de-adorno:U:c{col}u0")
        assert r["categoria"] == "notas-de-adorno" and r["subgrupo"] == "figuras"
        assert labels(r) == ["cabeza", "palo", "gancho"] and names(r) == [name]
    g = rec(cid, "grupos:U:b1")  # a grace note is never in a grupo
    assert g["subgrupo"] == "3-corcheas" and names(g) == ["G4", "C5", "E5"]
    recs, fails = run(cid)
    assert not any(r["categoria"] == "figuras-sueltas" and r["key"].endswith(":U:c1u0") for r in recs)
    f = [x for x in fails if x["key"] == "figuras-sueltas:U:c0u0"]
    assert len(f) == 1 and f[0]["reason"] == "head-missing" and "C3" in f[0]["detail"]  # a C3 written in the upper pentagrama: no detection there


def test_trino_tr_with_a_sign():
    cid = "chopin__archive__waltzes__p0016__l1__c6"  # U: C5:4 dn trn (ctx L=treble)
    t = rec(cid, "otros:U:c2u0:tr")
    assert t["subgrupo"] == "trino-tr" and t["fields"]["trill"] == "trn" and t["fields"]["heads"] == ["C5"]
    assert rec(cid, "figuras-sueltas:L:c0u0")["rasgos"] == ["con-puntillo", "palo-abajo", "en-lineas-adicionales"]  # A3 in a treble: place -2... on a ledger line


def test_alteraciones_in_a_chord():
    cid = "schumman__piano_works_2__p0168__l5__c6"  # U: nC4,E4,A4,nC5:2. up L: A2,E3,A3:2. dn
    a, b = rec(cid, "alteraciones:U:c0u0h0"), rec(cid, "alteraciones:U:c0u0h3")
    for r, head in ((a, "C4"), (b, "C5")):
        assert r["subgrupo"] == "becuadro" and r["rasgos"] == ["en-acorde"] and labels(r) == ["alteracion"]
        assert r["parts"][0]["name"] == head and r["fields"]["ocr_text"] == "n"
    assert a["parts"][0]["box"][3] > b["parts"][0]["box"][1]  # C4 is below C5 on the page
    recs, _ = run(cid)
    assert len([r for r in recs if r["categoria"] == "alteraciones"]) == 2  # only the two printed signs, not the heads without one
    ch = rec(cid, "figuras-sueltas:U:c0u0")
    assert ch["subgrupo"] == "acorde" and names(ch) == ["C4", "E4", "A4", "C5"] and "con-puntillo" in ch["rasgos"]


def test_grace_grupo_with_a_sign_and_a_grupo_that_the_ocr_did_not_join():
    c2 = "chopin__archive__piano_concerto_1__p0043__l4__c6"  # U: nD6:16 up b1 gr / U: E6:16 up b1 gr
    g = rec(c2, "notas-de-adorno:U:b1")
    assert g["categoria"] == "notas-de-adorno" and g["subgrupo"] == "grupos" and g["rasgos"] == ["con-alteracion"]
    assert names(g) == ["D6", "E6"] and labels(g).count("alteracion") == 1 and labels(g).count("linea-gruesa") == 1
    assert g["fields"]["ocr_grupo"] in ("joined", "split", "merged", "ink")  # kept as information: the record does not depend on the OCR's joins
    cid = "chopin__archive__sonatas__p0072__l5__c5"  # L: xG1:16 up b1 gr / L: A1:16 up b1 gr
    _, fails = run(cid)  # the palo of the A1 is broken in the print (white rows): no grupo
    assert [f["reason"] for f in fails if f["key"] == "notas-de-adorno:L:b1"] in (["palo-too-short"], ["palo-no-beam"], ["palo-broken"])
    a = rec(cid, "alteraciones:L:c3u0h0")
    assert a["subgrupo"] == "doble-sostenido" and a["rasgos"] == ["pequena", "dentro-de-grupo"]
    t = rec(cid, "otros:L:c1u0:trzz")
    assert t["subgrupo"] == "trino-zigzag" and t["fields"]["located"] in ("r07", "estimated")


def test_stems_the_ocr_missed_are_found_on_the_ink():
    cid = "beethoven__piano-compositions-i__p0095__l2__c3"  # four of five stems not detected by the OCR
    recs, fails = run(cid)
    assert fails == []  # they used to be stem-missing
    palos = [p for r in recs for p in r["parts"] if p["label"] == "palo"]
    assert sum(p["ocr_stem"] is None for p in palos) == 4 and all(p["box"][3] - p["box"][1] >= 1.4 * M.SP for p in palos)
    chord = rec(cid, "figuras-sueltas:U:c0u0")  # F4,F5:2 dn: one stem for the two heads
    assert labels(chord).count("cabeza") == 2 and labels(chord).count("palo") == 1


def _synthetic_ctx(units, heads, img):
    """A Ctx of made-up units, heads and a grey image (no crop on disk). ``units``: [(staff, figure, stem, [head index], grupo)]."""
    from lab.granular import palos

    us = []
    for k, (staff, figure, stem, hs, grupo) in enumerate(units):
        unit = Unit(heads=[Head("C", 4) for _ in hs], figure=figure, stem=stem)
        unit.grupo = grupo
        tu = M.TU(0, staff, k, unit, "C4")
        for i, j in enumerate(hs):
            tu.heads.append(M.TH(len(us) * 10 + i, 0, staff, k, i, 4, f"C{j}", None, False, unit, ocr=j))
        us.append(tu)
    truth = M.Truth(None, ["U", "L"], {}, us, [h for tu in us for h in tu.heads], [], {}, 1)
    cx = M.Ctx("made-up", truth, {"heads": heads, "stems": [], "grupos": []})
    cx._palo_image = palos.PaloImage(img)
    return cx


def _head(x, y):
    return {"x": x, "y": y, "w": 30.0, "h": 24.0, "staff": "U", "place": 4}


def _paper(heads, stems):
    import cv2
    import numpy as np

    img = np.full((400, 300), 255, np.uint8)
    for x, y in heads:
        cv2.ellipse(img, (x, y), (15, 11), -20, 0, 360, 0, -1)
    for x0, y0, x1, y1 in stems:
        img[y0:y1, x0:x1] = 0
    return img


def test_a_unit_gets_its_palo_in_the_direction_of_the_truth():
    img = _paper([(100, 300)], [(112, 150, 115, 300)])  # stem up on the right edge of the head, 150 px
    cx = _synthetic_ctx([("U", 4, "up", [0], None)], [_head(100, 300)], img)
    si, why = cx.find_stem(cx.t.units[0])
    assert why == "" and cx.stems[si]["up"] and abs(cx.stems[si]["x"] - 113.5) <= 1 and abs(cx.stems[si]["tip"] - 150) <= 1
    part = cx.stem_part(si)
    assert part["ocr"] is None and part["stem"]["box"] == part["box"] and part["box"][0] in (112, 111) and part["box"][2] in (115, 116)
    cx = _synthetic_ctx([("U", 4, "dn", [0], None)], [_head(100, 300)], img)
    assert cx.find_stem(cx.t.units[0])[0] is None  # the truth says down: the stem that goes up is not its palo


def test_chord_with_heads_on_both_sides_has_one_palo_and_a_far_head_is_a_failure():
    img = _paper([(100, 300), (127, 288)], [(112, 150, 115, 300)])
    cx = _synthetic_ctx([("U", 2, "up", [0, 1], None)], [_head(100, 300), _head(127, 288)], img)
    assert cx.find_stem(cx.t.units[0])[1] == "" and len(cx.stems) == 1
    img = _paper([(100, 300), (220, 200)], [(112, 150, 115, 300)])
    cx = _synthetic_ctx([("U", 2, "up", [0, 1], None)], [_head(100, 300), _head(220, 200)], img)
    assert cx.find_stem(cx.t.units[0])[0] is None


def test_a_chord_of_the_two_hands_is_one_palo_and_two_units_of_one_hand_on_it_are_an_error():
    img = _paper([(100, 340), (100, 260)], [(112, 100, 115, 340)])
    heads = [_head(100, 340), _head(100, 260)]
    cx = _synthetic_ctx([("L", 4, "up", [0], None), ("U", 4, "up", [1], None)], heads, img)
    a, b = (cx.find_stem(tu) for tu in cx.t.units)
    assert a == b and a[1] == "" and cx.stems[a[0]]["box"][3] >= 340 - 1 and cx.stems[a[0]]["heads"] in ([0, 1], [1, 0])
    cx = _synthetic_ctx([("U", 4, "up", [0], None), ("U", 4, "up", [1], None)], heads, img)
    assert [cx.find_stem(tu) for tu in cx.t.units] == [(None, "stem-shared")] * 2


def test_records_are_json_and_boxes_are_inside_the_crop():
    import json

    cid = "debussy__full_works__p0236__l5__c1"
    recs, _ = run(cid)
    json.dumps(recs)
    ocr = M.load_ocr(cid)
    for r in recs:
        assert r["crop"] == cid and r["match"] == "full" and r["parts"] and "_col" not in r
        for p in r["parts"]:
            x0, y0, x1, y1 = p["box"]
            assert x0 < x1 and y0 < y1 and x1 > 0 and y1 > 0 and x0 < ocr["W"] and y0 < ocr["H"]
