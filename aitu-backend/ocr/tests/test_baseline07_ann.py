"""The baseline07 OCR without the reader: a made-up page record (the shape ``baseline07_page`` writes) -> the annotation of a crop.

The record has one system of two pentagramas (U at y 100-180, L at y 300-380), bar lines at x 400, 700 and 1000, and a page scale of
1 reader pixel per crop pixel (``pt_px`` 1 at 72 dpi), so the crop box is in the record's own pixels.
"""

from types import SimpleNamespace

from aitu_ocr.annotation import parse, place, validate
from lab.ocrs import baseline07_ann as ba

CTX = "ctx U=treble L=bass key=2b"
BOX = [390, 80, 710, 400]  # the compás 400-700 and a margin of 10 px on each side


def unit(x, pent, places, *, stem=None, up=None, figure=4, dots=0, beam=None, levels=None, grace=None, head=None, signs=None, time="0"):
    heads = [
        {"head": (head if head is not None else int(x) * 10 + k), "place": p, "x": x, "y": 0.0, "sign": (signs or {}).get(p)}
        for k, p in enumerate(places)
    ]
    return {"system": 0, "pentagrama": pent, "x": x, "stem": stem, "up": up, "figure": figure, "dots": dots, "beam": beam, "levels": levels,
            "number": None, "tgroup": None, "grace": grace, "small": False, "trill": None, "time": time, "heads": heads}


def record() -> dict:
    return {
        "version": 1, "pdf": "made-up.pdf", "page": 1, "pt_px": 1.0, "space": 20.0, "shape": [1000, 1100], "seconds": {},
        "pentagramas": [{"top": 100.0, "bottom": 180.0, "x0": 50.0, "x1": 1000.0, "small": False},
                        {"top": 300.0, "bottom": 380.0, "x0": 50.0, "x1": 1000.0, "small": False}],
        "systems": [{"staffs": [0, 1], "x0": 50.0, "x1": 1000.0, "bars": [400.0, 700.0, 1000.0],
                     "clefs": [[0, 60.0, "treble"], [1, 60.0, "bass"], [1, 580.0, "treble"]], "key": -2, "key_x": 90.0, "key_changes": []}],
        "units": [
            unit(300, 0, [2], stem=0, up=True),  # the compás before: left out
            unit(450, 0, [4], stem=1, up=True, figure=8, beam=7, levels=[0, 1], signs={4: -1}),  # a printed flat
            unit(452, 1, [2, 4], stem=2, up=False),
            unit(500, 0, [5], stem=3, up=True, figure=8, beam=7, levels=[1, 0]),
            unit(550, 0, [6], stem=4, up=True, figure=8, grace="acc"),
            unit(600, 0, [5], stem=5, up=True, dots=1),
            unit(600, 1, [0], stem=6, up=True),  # after the clef change of L to treble
            unit(650, 0, [3], stem=7, up=False, figure=16, beam=9, head=30),  # a grupo that goes on past the crop
            unit(650, 0, [3], stem=8, up=True, head=30),  # a plain second stem on the head of a grupo: the head is written once
            unit(720, 0, [3], stem=9, up=False, figure=16, beam=9),  # the compás after: left out
        ],
        "octavas": [], "trills": [],
    }


def crop(ctx=CTX, box=BOX):
    return SimpleNamespace(ctx=ctx, box=box, dpi=72)


EXPECTED = f"""ann 1
{CTX}
U: bB4:8 up b1 L: B2,D3:4 dn
U: C5:8 up b1
U: D5:8 up gr/
clef L treble
U: C5:4. up L: E4:4 up
U: A4:16 dn b2=0/2
bar
"""


def test_conversion_gives_the_expected_text():
    text = ba.annotation_text(record(), crop())
    assert text == EXPECTED
    assert [p for p in validate(parse(text)) if p.level == "error"] == []


def test_the_cut_to_the_box():
    region = ba.crop_region(record(), BOX, 72, [("U", False), ("L", False)])
    assert (region["lo"], region["hi"], region["bars"]) == (400.0, 700.0, [700.0])
    assert region["staff_of"] == {0: "U", 1: "L"}
    # a box over the first two compases: the clefs and the armadura of the start of the línea are printed in it
    text = ba.annotation_text(record(), crop(box=[40, 80, 705, 400]))
    assert text.splitlines()[2:6] == ["clef U treble", "clef L bass", "key 2b", "U: G4:4 up"]
    assert text.count("bar") == 2
    # a box of another línea holds none of the reader's pentagramas
    assert ba.annotation_text(record(), crop(box=[0, 500, 1000, 700])) is None


def test_the_grupo_cut_by_the_crop_keeps_the_counts_of_the_page():
    rec = record()
    counts = ba.page_counts(rec)
    by_stem = {u["stem"]: counts.get(id(u)) for u in rec["units"]}
    assert by_stem[7] == (0, 2) and by_stem[9] == (2, 0)  # the short form on the whole grupo of the page
    assert by_stem[1] == (0, 1) and by_stem[8] is None
    # measured counts that disagree with the figure are not used: the short form stays
    rec["units"][7]["levels"] = [1, 1]
    assert ba.page_counts(rec)[id(rec["units"][7])] == (0, 2)
    # a sub-grupo the reader measured (3 + 3 semicorcheas: the second línea gruesa breaks) is kept
    rec["units"][7]["levels"] = [1, 2]
    assert ba.page_counts(rec)[id(rec["units"][7])] == (1, 2)


def test_a_head_on_two_grupos_is_written_again_with_equals():
    rec = record()
    rec["units"][8].update(figure=8, beam=11, levels=[0, 1])  # the stem up ends on a grupo too (one that goes on outside the crop)
    text = ba.annotation_text(rec, crop())
    assert "U: A4:8 up b2=0/1 =A4:16 dn b3=0/2" in text.splitlines()
    assert [p for p in validate(parse(text)) if p.level == "error"] == []


def test_heads_are_named_from_the_place_with_the_clef_of_the_annotation():
    # the context says bass for U where the reader read a treble clef: the heads keep the places the reader saw
    rec = record()
    rec["systems"][0]["clefs"] = [c for c in rec["systems"][0]["clefs"] if c[1] > 100]
    text = ba.annotation_text(rec, crop(ctx="ctx U=bass L=bass key=2b"))
    ann = parse(text)
    first = ann.columns[0].parts["U"][0].heads[0]
    assert (first.letter, first.octave, first.sign) == ("D", 3, "b")
    assert place(first, "bass") == 4
    # the clef mark written in the crop changes the names after it, never the places
    l_unit = ann.columns[3].parts["L"][0].heads[0]
    assert l_unit.name == "E4" and place(l_unit, "treble") == 0


def test_head_name():
    assert ba.head_name(0, "treble") == ("E", 4)
    assert ba.head_name(-2, "treble") == ("C", 4)
    assert ba.head_name(8, "bass") == ("A", 3)
    assert ba.head_name(-1, "bass") == ("F", 2)


def test_find_pdf_resolves_an_inventory_id():
    import csv
    from pathlib import Path

    import pytest

    from lab.ocrs.baseline07 import find_pdf

    if not Path("/mnt/ssd2/aimpromptu/ocr/partituras").is_dir():
        pytest.skip("the PDFs folder is missing")
    inv = Path(__file__).resolve().parents[1] / "dataset" / "inventory" / "pdfs.csv"
    row = next(csv.DictReader(open(inv, newline="")))
    assert find_pdf(row["pdf_id"]).is_file()


def test_find_pdf_unknown_name_raises():
    import pytest

    from lab.ocrs.baseline07 import find_pdf

    with pytest.raises(FileNotFoundError, match="inventory"):
        find_pdf("no-such-pdf-anywhere")
