"""The second pass over several crops in a row: the state that goes on, the context that wins, grupos and wavy
lines between crops, and the result as a whole (F1 round trip, `frames.check`, `note_of`, `notes.pmn`, the
examples of the format document and of the dataset)."""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from textwrap import dedent

import pytest

from aitu_backend.sheet.sheet import f1, frames

from aitu_ocr.annotation import parse, placed_heads
from aitu_ocr.second_pass import second_pass

REPO = Path(__file__).resolve().parents[3]
FORMAT = REPO / "context/implementations/08-ocr-best/08-annotation-format.md"
EXAMPLES = REPO / "aitu-backend/ocr/dataset/examples/ann"


def ann(body: str, ctx: str = "U=treble L=bass key=0") -> str:
    return f"ann 1\nctx {ctx}\n" + dedent(body).strip() + "\n"


def at(r, ai: int, ci: int, staff: str = "U", ui: int = 0, hi: int = 0):
    return r.note_of[(ai, ci, staff, ui, hi)]


def kinds(r) -> list[str]:
    return [p.kind for p in r.problems]


def test_a_grupo_between_two_crops_is_one_grupo():
    a = ann("""
        U: C5:8 up b1
        U: D5:8 up b1=1/1
        bar
    """)
    b = ann("""
        U: E5:8 up b7=1/1
        U: F5:8 up b7
        bar
    """)
    r = second_pass([a, b])
    notes = [at(r, 0, 0), at(r, 0, 1), at(r, 1, 0), at(r, 1, 1)]
    assert len({n.beam for n in notes}) == 1
    assert [n.beam_counts for n in notes] == [(0, 1), (1, 1), (1, 1), (1, 0)]
    assert [n.on_ms for n in notes] == [0, 250, 500, 750]
    assert kinds(r) == [] and frames.check(r.sheet) == []


def test_two_grupos_that_go_on_join_by_pentagrama():
    a = ann("""
        U: C5:8 up b1 L: C3:8 dn b2
        U: D5:8 up b1=1/1 L: D3:8 dn b2=1/1
        bar
    """)
    b = ann("""
        U: E5:8 up b4=1/1 L: E3:8 dn b3=1/1
        U: F5:8 up b4 L: F3:8 dn b3
        bar
    """)
    r = second_pass([a, b])
    assert at(r, 0, 0).beam == at(r, 1, 1).beam != at(r, 0, 0, "L").beam == at(r, 1, 1, "L").beam
    assert kinds(r) == []


def test_a_grupo_left_open_and_not_continued_is_listed():
    a = ann("U: C5:8 up b1\nU: D5:8 up b1=1/1\nbar")
    b = ann("U: E5:4\nbar")
    r = second_pass([a, b])
    assert kinds(r) == ["grupo-join"]
    assert r.problems[0].ann == 0


def test_the_state_goes_on_from_crop_to_crop():
    a = ann("""
        U: C5:4
        bar
        key 2b
        clef U bass
    """)
    b = ann(
        """
        U: B3:4
        bar
    """,
        "U=bass L=bass key=2b",
    )
    r = second_pass([a, b])
    assert kinds(r) == []
    assert (at(r, 1, 0).step, at(r, 1, 0).alter) == ("B", -1)
    f = at(r, 1, 0).frame
    assert (r.sheet.key_changes, r.sheet.clef_changes) == ([(f, -2)], [(f, 1, "F4")])


def test_a_context_that_differs_from_the_state_wins_and_is_listed():
    a = ann("U: C5:4\nbar\nkey 2b")
    b = ann("U: B4:4\nbar", "U=bass L=bass key=0")
    r = second_pass([a, b])
    assert kinds(r) == ["context-differs", "context-differs"]
    assert [(p.ann, p.line) for p in r.problems] == [(1, 2), (1, 2)]
    assert at(r, 1, 0).alter == 0
    f = at(r, 1, 0).frame
    assert r.sheet.key_changes == []  # the change to 2b and back at one column changes nothing
    assert r.sheet.clef_changes == [(f, 1, "F4")]


def test_a_wavy_line_goes_on_into_the_next_crop():
    a = ann("""
        U: C5:2 trzz L: C3:4
        L: D3:4
        bar
    """)
    b = ann("""
        L: E3:4
        zzend U
        L: F3:4
        bar
    """)
    r = second_pass([a, b])
    assert [(p.kind, p.message.split(":")[0]) for p in r.problems] == [
        ("annotation", "zzend-alone")
    ]  # crop b alone
    # L: f0, f13 | f25, f38: the line ends between the first two columns of the second crop
    assert at(r, 0, 0).trill_end == 31.5


def test_the_alteraciones_end_with_the_crop():
    r = second_pass([ann("U: #F4:4\nbar"), ann("U: F4:4\nbar")])
    assert at(r, 1, 0).alter == 0


def test_a_crop_with_no_bar_line_at_its_end_ends_its_compas():
    r = second_pass([ann("U: #F4:2"), ann("U: F4:4\nbar")])
    assert kinds(r) == ["no-bar"]
    assert (at(r, 1, 0).alter, at(r, 1, 0).on_ms) == (0, 1000)
    assert r.sheet.bar_lines == [(38, "normal")]


def test_an_annotation_that_does_not_parse_is_left_out_and_listed():
    r = second_pass(["ann 1\nctx U=treble L=bass key=0\nU: F#4:4\n", ann("U: C5:4\nbar")])
    assert [(p.kind, p.level, p.ann) for p in r.problems] == [("parse", "error", 0)]
    assert list(r.note_of) == [(1, 0, "U", 0, 0)]


def test_two_heads_of_one_hand_key_and_onset_are_one_stored_note():
    r = second_pass([ann("""
        U: C5:2 up C5:8 dn b1
        U: D5:8 dn b1
        bar
    """)])
    assert len(r.sounding) == 3 and len([n for n in r.sheet.notes if n.midi == 72]) == 2
    assert r.pmn["key"] == [72 - 21, 74 - 21] and r.pmn["lenMs"] == [1000, 250]
    assert r.pmn["format"] == "aimpromptu-pmn" and r.pmn["onMs"] == [0, 250]


MADE_UP = [
    ann("U: C5:4 L: C3:8 up b1\nL: D3:8 up b1\nU: D5:4 L: E3:8 up b2\nL: F3:8 up b2\nbar"),
    ann(
        "U: C5:8 up b1 t1=3 L: C3:8 dn b2\nU: D5:8 up b1 t1=3\nL: D3:8 dn b2\nU: E5:8 up b1 t1=3\nbar"
    ),
    ann(
        "U: E5:16 dn b1 =E5:8 up b2\nU: G5:16 dn b1\nU: C6:16 dn b1 =C6:8 up b2\nU: G5:16 dn b1\nbar double"
    ),
    ann(
        "U: E5:2 trzz# L: A2:8 up b1\nL: E3:8 up b1\nL: A3:8 up b1\nL: E3:8 up b1\nzzend U\nU: D5:16 up b2 gr\n"
        "U: E5:16 up b2 gr\nbar final"
    ),
    ann(
        "8va U start\nU: C6:4 L: C3:4 X: E3:4\nU: xF5:4 L: D3:4\n8va U end\nclef L treble\nU: E5:4 L: E4:4\nbar",
        "U=treble L=bass X=bass,small key=3#",
    ),
    ann(
        "U: C5:8. up b1 sm L: C3:8 dn b2\nL: D3:8 dn b2\nU: D5:16 up b1 sm\nkey 1b\nbar repeat-end\nU: B4:4\nbar"
    ),
]


@pytest.mark.parametrize("text", MADE_UP, ids=range(len(MADE_UP)))
def test_the_f1_text_reads_back_the_same_sheet_and_check_is_clean(text):
    r = second_pass([text])
    assert f1.read(r.f1_text) == r.sheet
    assert frames.check(r.sheet) == []
    assert r.errors == []


@pytest.mark.parametrize("text", MADE_UP, ids=range(len(MADE_UP)))
def test_note_of_covers_every_head(text):
    r = second_pass([text])
    heads = placed_heads(parse(text))
    want = set()
    for col, h in enumerate(heads):
        want.add((0, h.column, h.staff, h.unit_index, h.unit.heads.index(h.head)))
    assert set(r.note_of) == want
    assert all(n in r.sheet.notes for n in r.note_of.values())
    assert sorted(id(n) for n in r.note_of.values()) == sorted(id(n) for n in r.sheet.notes)


def format_blocks() -> list[str]:
    text = FORMAT.read_text(encoding="utf-8")
    out = []
    for block in re.findall(r"```text\n(.*?)```", text, flags=re.S):
        if not block.startswith("ann 1"):
            block = "ann 1\nctx U=treble L=bass key=0\n" + block
        out.append(block)
    return out


@pytest.mark.parametrize("text", format_blocks())
def test_every_example_of_the_format_document_runs_with_no_error(text):
    """No error of the second pass. The validator's own errors (kind `annotation`) are the annotation's: they are
    listed in `problems` and left out here. The columns of silencios (`rest`, `Sheet.rests`) are not in F1."""
    r = second_pass([text])
    assert f1.read(r.f1_text) == replace(r.sheet, rests=[])
    errors = [p for p in r.errors if p.kind != "annotation"]
    assert [str(p) for p in errors] == []


def test_the_format_document_examples_are_found():
    assert len(format_blocks()) >= 5


@pytest.mark.skipif(not EXAMPLES.is_dir(), reason="no example annotations")
@pytest.mark.parametrize(
    "path", sorted(EXAMPLES.glob("*.ann")) if EXAMPLES.is_dir() else [], ids=lambda p: p.name[:2]
)
def test_the_dataset_examples_run_and_read_back(path):
    text = path.read_text(encoding="utf-8")
    r = second_pass([text])
    assert not [p for p in r.problems if p.kind == "parse"]
    assert f1.read(r.f1_text) == r.sheet
    assert len(r.note_of) == len(placed_heads(parse(text)))


def test_a_second_pentagrama_extra_is_in_the_sheet_and_not_played():
    """Review 3 (Brahms works 1 p0174, a fourth pentagrama): Y is the sheet's second pentagrama extra, staff 4."""
    r = second_pass(
        [ann("U: C5:4 L: C3:4 X: E3:4 Y: G3:4\nbar", "U=treble L=bass X=bass Y=bass,small key=0")]
    )
    # X of normal size below L is the third pentagrama of the piano: played, so in notes.pmn (format section 3);
    # Y, small, is an ossia: drawn, not played
    assert [p.kind for p in r.problems] == ["extra-not-in-pmn"]
    assert len(r.pmn["key"]) == 3
    assert sorted(k[2] for k in r.note_of) == ["L", "U", "X", "Y"]
    assert r.sheet.extra_staff2 is not None and r.sheet.extra_staff2.small and r.sheet.extra_staff2.place == "below"
    assert [n.staff for n in r.sheet.notes if n.step == "G"] == [4]
    assert frames.check(r.sheet) == []
    assert f1.read(r.f1_text) == r.sheet


def test_an_unknown_pentagrama_is_still_left_out_and_listed():
    r = second_pass([ann("U: C5:4 L: C3:4 Z: G3:4\nbar", "U=treble L=bass Z=bass key=0")])
    assert "staff-dropped" in [p.kind for p in r.problems]


def test_a_grupo_across_the_pentagramas_with_one_stem_in_one_of_them():
    """3 + 1: the grupo starts with one stem on L and goes on with three on U; `frames.check` counts its stems over
    both staves on a printed sheet."""
    r = second_pass([ann("""
        L: C4:8 up b5
        U: D4:8 up b5
        U: F4:8 up b5
        U: A4:8 up b5
        bar
    """)])
    notes = [at(r, 0, 0, "L")] + [at(r, 0, i) for i in (1, 2, 3)]
    assert len({n.beam for n in notes}) == 1 and [n.staff for n in notes] == [2, 1, 1, 1]
    assert [n.beam_counts for n in notes] == [(0, 1), (1, 1), (1, 1), (1, 0)]
    assert r.problems == [] and frames.check(r.sheet) == []
