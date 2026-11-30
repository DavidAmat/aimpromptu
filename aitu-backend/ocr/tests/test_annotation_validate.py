"""The validator of the annotation format: one test per error and per warning, and the command line."""

import pytest

from aitu_ocr.annotation import Annotation, Column, Head, Staff, Unit, parse, validate
from aitu_ocr.annotation.__main__ import main

WRAP = "ann 1\nctx U=treble L=bass key=0\n"


def problems(body: str) -> list[tuple[int | None, str, str]]:
    return [(p.line, p.level, p.code) for p in validate(parse(WRAP + body.strip("\n") + "\n"))]


CLEAN = """
clef U treble
clef L bass
key 2b
U: ~bE5:8 up b1 L: G2:8 dn b2
U: D5:16 up b1 L: G2:8 dn b2 =G2:8 up b4
U: C5:16 up b1 t1=3 L: A2:8 up b4
8va U start
U: C6,E6:8 dn b3 t1=3 trzz
U: B5:8 dn b3 t1=3
zzend U
8va U end
bar
U: C5:4 sm L: C3:4
U: D5:8 gr/
"""


def test_a_clean_annotation_has_no_problem():
    assert problems(CLEAN) == []


ERRORS = [
    # (body, line of the problem, code)
    ("U: C4:4 X: C3:4", 3, "unknown-staff"),
    ("clef X bass", 3, "unknown-staff"),
    ("L: C3:4 U: C4:4", 3, "part-order"),
    ("U: C5:8 up =E5:8 dn", 3, "again-no-head"),
    ("U: E5:8 up\nU: =E5:8 dn", 4, "again-no-head"),  # the head is in another column
    ("U: A4:8 up b1 =A4:4 dn\nU: B4:8 up b1", 3, "again-no-grupo"),  # the second stem is plain
    ("U: A4:4 up =A4:8 dn b1\nU: B4:8 dn b1", 3, "again-no-grupo"),  # the first stem is plain
    ("U: C5:8 b1\nU: D5:8 up b1", 3, "grupo-stem"),
    ("U: C5:8 up b1=0/2\nU: D5:8 up b1", 3, "grupo-counts"),
    ("U: C5:16 up b1\nU: D5:16 up b1=0/1", 4, "grupo-counts"),
    ("U: C5:4 up b1\nU: D5:8 up b1", 3, "grupo-figure"),
    ("U: C5:8 up b1\nU: D5:16 up b1\nU: E5:8 up b1", 4, "grupo-short-middle"),
    ("U: C5:8 up b1\nU: D5:8 up b2\nU: E5:8 up b2", 3, "grupo-single"),
    ("U: C5:8 up b1=0/0\nU: D5:8 up", 3, "grupo-single"),
    ("U: C5:8 up b1 E5:8 up b1\nU: D5:8 up b1", 3, "grupo-column"),  # two units of one part
    ("U: C5:8 dn b1 L: G3:8 up b1\nU: D5:8 dn b1", 3, "grupo-column"),  # not one stem
    ("U: C5:8 up b1 t1=3\nU: D5:8 up b1 t1=5", 4, "number-mixed"),
    ("8va U start\nU: C6:4\n15ma U start\nU: C6:4", 5, "octava-twice"),
    ("8va U start\nU: C6:4\n8vb U end", 5, "octava-kind"),
    ("U: C6:4\n8va U end\nU: C6:4\n8va U end", 6, "octava-end-twice"),
]


@pytest.mark.parametrize(
    "body, line, code", ERRORS, ids=[f"{c}-{i}" for i, (_, _, c) in enumerate(ERRORS)]
)
def test_errors(body, line, code):
    got = problems(body)
    assert (line, "error", code) in got, got


def test_gr_together_with_sm_in_a_model_built_in_code():
    ann = Annotation(
        staves=[Staff("U", "treble")],
        key="0",
        lines=[Column({"U": [Unit([Head("C", 5)], 8, size="gr sm")]})],
    )
    got = validate(ann)
    assert [(p.level, p.code) for p in got] == [("error", "bad-value")]
    assert "`gr` together with `sm`" in got[0].message


def test_values_of_a_model_built_in_code_never_raise():
    ann = Annotation(
        staves=[Staff("U", "sol")],
        key="9#",
        lines=[Column({"U": [Unit([Head("H", 12, "##")], 3, stem="left", counts=(1, 1))]})],
    )
    codes = {p.code for p in validate(ann)}
    assert "bad-value" in codes
    broken = Annotation(staves=[Staff("U", "treble")], key="0", lines=[Column({"U": [None]})])  # type: ignore[list-item]
    assert any(p.code == "internal" for p in validate(broken))


WARNINGS = [
    ("U: C8:4", 3, "far-ledger"),
    ("L: C0:4", 3, "far-ledger"),
    ("U: C4:4\nU: ~C4:4", 4, "tie-not-first"),
    ("U: C5:8 up b1 gr\nU: D5:8 up b1", 3, "grupo-mixed-size"),
    ("U: C5:4\nzzend U", 4, "zzend-alone"),
    ("U: C5:4 trzz\nzzend U\nzzend U", 5, "zzend-alone"),
    ("U: C5:4 trzz\nzzend U\nU: D5:4", 4, "zzend-empty"),
    ("U: C5:4 zz L: C3:4\nbar\nzzend U", 5, "zzend-empty"),
    ("U: D5:16 gr b2\nU: E5:16 gr b2", 3, "grupo-stem-grace"),
    ("U: G4,E4:4", 3, "heads-order"),
    ("U: E4,E4:4", 3, "heads-twice"),
    ("U: E4:1 up", 3, "stem-whole"),
    ("U: C5:4 t1=3", 3, "number-single"),
]


@pytest.mark.parametrize(
    "body, line, code", WARNINGS, ids=[f"{c}-{i}" for i, (_, _, c) in enumerate(WARNINGS)]
)
def test_warnings(body, line, code):
    got = problems(body)
    assert (line, "warning", code) in got, got
    assert all(level == "warning" for _, level, _ in got), got


def test_no_false_alarms_near_the_rules():
    assert problems("U: A7:4 L: E0:4") == []  # 8 ledger lines are allowed
    assert problems("U: C4:4\nbar\nU: ~C4:4 L: ~C3:4") == []
    assert problems("U: C5:4 trzz L: C3:4\nL: D3:4\nzzend U") == []  # the line covers a column of L
    assert problems("zzend U\nU: C5:4") == [(3, "warning", "zzend-alone")]
    assert (
        problems("8va U end\n8va U start\nU: C6:4") == []
    )  # a line from before the crop, then a new one
    assert problems("U: C5:8 up b1=0/1") == []  # one unit, into the next compás
    assert problems("U: C5:8 up b1=1/0\nU: D5:8 up b2=0/1") == []
    assert problems("U: C5:8 up b1=2/1\nU: D5:16 up b1\nU: E5:16 up b1=2/1") == [
        (3, "error", "grupo-counts")  # a corchea cannot have 2 líneas gruesas
    ]


def test_problems_are_sorted_and_printable():
    got = validate(parse(WRAP + "U: E4,E4:4\nL: C3:4 U: C4:4\n"))
    assert [p.line for p in got] == sorted(p.line for p in got)
    assert str(got[0]).startswith("line 3: warning heads-twice: ")


def test_check_command(tmp_path, capsys):
    good = tmp_path / "good.ann"
    good.write_text(WRAP + "U: C4,E4:4\nbar\n")
    warn = tmp_path / "warn.ann"
    warn.write_text(WRAP + "U: C8:4\n")
    bad = tmp_path / "bad.ann"
    bad.write_text(WRAP + "L: C3:4 U: C4:4\n")
    broken = tmp_path / "broken.ann"
    broken.write_text(WRAP + "U: F#5:4\n")
    assert main(["check", str(good), str(warn)]) == 0
    assert "warning far-ledger" in capsys.readouterr().out
    assert main(["check", str(good), str(bad)]) == 1
    assert f"{bad}:3: error part-order" in capsys.readouterr().out
    assert main(["check", str(broken)]) == 1
    assert f"{broken}:3: error parse: line 3: `F#5:4`" in capsys.readouterr().out


def test_canon_command(tmp_path, capsys):
    f = tmp_path / "a.ann"
    f.write_text(WRAP + "L: C3:4 U: G4,E4:8 up b5\nU: F4:8 up b5=1/0\n")
    assert main(["canon", str(f)]) == 0
    assert capsys.readouterr().out == WRAP + "U: E4,G4:8 up b1 L: C3:4\nU: F4:8 up b1\n"


def test_a_head_with_two_grupos_and_a_number_on_every_unit_have_no_problem():
    assert problems("U: A4:8 up b1 =A4:8 dn b2\nU: B4:8 up b1\nU: C5:8 dn b2") == []
    assert problems("U: C5:8 up b1 t1=3\nU: D5:8 up b1 t1=3\nU: E5:8 up b1 t1=3") == []


def test_check_command_prints_every_parse_error(tmp_path, capsys):
    f = tmp_path / "many.ann"
    f.write_text(WRAP + "U: c4:4\nU: C4:4\nL: E3\n")
    assert main(["check", str(f)]) == 1
    out = capsys.readouterr().out
    assert f"{f}:3: error parse" in out and f"{f}:5: error parse" in out
    assert "fix the lines above first" in out
    assert "error part-order" not in out
    g = tmp_path / "header.ann"
    g.write_text("ann 2\nctx U=treble key=0\n")
    assert main(["check", str(g)]) == 1
    out = capsys.readouterr().out
    assert f"{g}:1: error parse" in out and "fix the lines" not in out
