"""The proof of the metrics (plan task 2.5): the truth against itself, and 32 mutations with counts written by hand.

The `CASES` counts are the STRICT ones (every difference counts: `accuracy_strict`, `accuracy_intra_strict`,
`accuracy_notas_place`). `CRITICAL` has, for each mutation, the counts of the metrics of Phase 3.1 (only the critical
differences count), computed by hand from the severity table (section 6 of `08-implementation-subphase-3.1.1.md`)."""

import re
from pathlib import Path

import pytest

from aitu_ocr.metrics import (
    accuracy,
    accuracy_intra,
    accuracy_intra_strict,
    accuracy_notas,
    accuracy_notas_place,
    accuracy_strict,
    agree,
    compare,
    diff_marks,
    metrics,
)

ONES = {
    "accuracy": 1.0,
    "accuracy (intra-muestra)": 1.0,
    "accuracy (notas)": 1.0,
    "accuracy (strict)": 1.0,
    "accuracy (intra-muestra, strict)": 1.0,
    "accuracy (notas, place)": 1.0,
}
ZEROS = {k: 0.0 for k in ONES}

DOC = (
    Path(__file__).resolve().parents[3]
    / "context/implementations/08-ocr-best/08-annotation-format.md"
)
W = "ann 1\nctx U=treble L=bass key=0\n"


def doc_blocks() -> list[str]:
    blocks = re.findall(r"```text\n(.*?)```", DOC.read_text(encoding="utf-8"), re.S)
    return [b if b.startswith("ann 1") else W + b for b in blocks]


@pytest.mark.parametrize("text", doc_blocks())
def test_every_example_against_itself_is_fully_right(text):
    c = compare(text, text)
    assert metrics(c) == ONES
    assert c.items_right == c.items_truth > 0 and c.items_extra == 0
    assert (c.n_critical, c.n_minor) == (0, 0)
    assert agree(text, text)


# Base B: 11 heads and 2 bar lines (13 items).
B = W + """U: E5:8 up b1 L: C3,G3:4
U: F5:8 up b1
U: G5:4 L: E3:4
bar
U: ~G5:8. dn b2 L: C3:2
U: A5:16 dn b2
U: #F5:4 L: D3:4
bar
"""
# Base G: a nota de adorno and a small note in time; 5 heads, 1 bar (6 items).
G = W + "U: B4:8 gr/\nU: C5:4 L: C3:4\nU: D5:4 sm L: G2:4\nbar\n"
# Base S: six semicorcheas 3 + 3 and two heads of L; 8 heads, 1 bar (9 items).
S = W + """U: C5:16 up b1 L: C3:4
U: D5:16 up b1
U: E5:16 up b1=2/1
U: F5:16 up b1=1/2 L: G2:4
U: G5:16 up b1
U: A5:16 up b1
bar
"""
# Base T: a semicorchea between two corcheas, its short línea gruesa on the left; 5 heads, 1 bar.
T = W + "U: C5:8 up b1 L: C3:4\nU: D5:16 up b1=2/1\nU: E5:8 up b1 L: G2:4\nbar\n"
# Base E: one head in an upper and a lower grupo (section 5.4); 4 heads, 1 bar.
E = (
    W
    + "U: E5:16 dn b1 =E5:8 up b2\nU: G5:16 dn b1\nU: C6:16 dn b1 =C6:8 up b2\nU: G5:16 dn b1\nbar\n"
)
# Base C: a clef change on L; 8 heads, a clef and a bar (10 items).
C = W + """U: E5:4 L: C3:4
U: F5:4 L: D3:4
clef L treble
U: G5:4 L: C4:4
U: A5:4 L: D4:4
bar
"""
K = W + "key 2b\nU: B4:4 L: C3:4\nbar\n"  # 2 heads, an armadura, a bar (4 items)
# Base O: an octava line over two columns; 6 heads, the line and a bar (8 items).
O = W + "8va U start\nU: C6:4 L: C3:4\nU: D6:4 L: D3:4\n8va U end\nU: E6:4 L: E3:4\nbar\n"
R_ = (
    W + "U: E5:2 tr L: A2:8 up b1\nL: E3:8 up b1\nU: D5:4 L: A3:4\nbar\n"
)  # 5 heads, a trino, a bar
Z = (
    W + "U: E5:2 trzz# L: A2:8 up b1\nL: E3:8 up b1\nL: A3:8 up b1\nzzend U\nL: E3:8 up b1\nbar\n"
)  # 5 heads, trino, bar
N = (
    W + "U: C5:8 up b1 t1=3\nU: E5:8 up b1 t1=3\nU: G5:8 up b1 t1=3\nbar\n"
)  # 3 heads, a number, a bar
# The brief's example: 10 heads, 7 of them in one grupo.
BRIEF = W + """U: C5:4 L: C3:4
U: D5:8 up b1
U: E5:8 up b1
U: F5:8 up b1
U: G5:8 up b1
U: A5:8 up b1
U: B5:8 up b1
U: C6:8 up b1 L: G2:4
"""


def sub(text: str, old: str, new: str) -> str:
    assert old in text, old
    return text.replace(old, new, 1)


# (name, truth, reading, (heads_truth, heads_extra, heads_right_place, items_truth, items_extra, items_right))
CASES = [
    ("head moved one step", B, sub(B, "U: F5:8 up b1", "U: G5:8 up b1"), (11, 1, 10, 13, 1, 11)),
    ("chord head moved one step", B, sub(B, "L: C3,G3:4", "L: C3,A3:4"), (11, 1, 10, 13, 1, 12)),
    (
        "extra o in a new column",
        B,
        sub(B, "U: F5:8 up b1\n", "U: F5:8 up b1\nU: D4:4\n"),
        (11, 1, 11, 13, 1, 13),
    ),
    (
        "extra o in a column",
        B,
        sub(B, "U: G5:4 L: E3:4", "U: D4:4 G5:4 L: E3:4"),
        (11, 1, 11, 13, 1, 13),
    ),
    ("missing head", B, sub(B, "U: G5:4 L: E3:4", "U: G5:4"), (11, 0, 10, 13, 0, 12)),
    ("missing column", B, sub(B, "U: A5:16 dn b2\n", ""), (11, 0, 10, 13, 0, 11)),
    ("extra column first", B, sub(B, "U: E5:8", "L: A2:4\nU: E5:8"), (11, 1, 11, 13, 1, 13)),
    (
        "column on the other pentagrama",
        B,
        sub(B, "U: F5:8 up b1", "L: A3:8 up b1"),
        (11, 1, 10, 13, 1, 11),
    ),
    ("wrong sign", B, sub(B, "#F5", "bF5"), (11, 0, 11, 13, 0, 12)),
    ("sign added", B, sub(B, "U: G5:4", "U: #G5:4"), (11, 0, 11, 13, 0, 12)),
    ("wrong figure outside a grupo", B, sub(B, "U: G5:4", "U: G5:2"), (11, 0, 11, 13, 0, 12)),
    ("puntillo lost", B, sub(B, "~G5:8.", "~G5:8"), (11, 0, 11, 13, 0, 12)),
    ("gr/ read as normal", G, sub(G, "U: B4:8 gr/", "U: B4:8"), (5, 0, 5, 6, 0, 5)),
    ("sm read as gr", G, sub(G, "D5:4 sm", "D5:4 gr"), (5, 0, 5, 6, 0, 5)),
    ("lost tie", B, sub(B, "~G5", "G5"), (11, 0, 11, 13, 0, 13)),  # a ligadura is not compared (gate G7)
    ("sub-grupo broken", S, S.replace("b1=2/1", "b1").replace("b1=1/2", "b1"), (8, 0, 8, 9, 0, 3)),
    (
        "grupo split in two",
        S,
        S.replace("U: F5:16 up b1=1/2", "U: F5:16 up b2")
        .replace("G5:16 up b1", "G5:16 up b2")
        .replace("A5:16 up b1", "A5:16 up b2")
        .replace("E5:16 up b1=2/1", "E5:16 up b1"),
        (8, 0, 8, 9, 0, 3),
    ),
    ("short línea on the wrong side", T, sub(T, "b1=2/1", "b1=1/2"), (5, 0, 5, 6, 0, 3)),
    (
        "stem side wrong in a grupo",
        B,
        sub(B, "U: F5:8 up b1", "U: F5:8 dn b1"),
        (11, 0, 11, 13, 0, 11),
    ),
    ("stem side wrong outside a grupo", B, sub(B, "U: G5:4", "U: G5:4 dn"), (11, 0, 11, 13, 0, 13)),
    ("second stem lost", E, sub(E, " =C6:8 up b2", ""), (4, 0, 4, 5, 0, 3)),
    ("bar of another kind", B, sub(B, "bar\n", "bar double\n"), (11, 0, 11, 13, 0, 12)),
    ("bar missing", B, sub(B, "bar\n", ""), (11, 0, 11, 13, 0, 12)),
    (
        "clef moved one gap",
        C,
        sub(C, "clef L treble\nU: G5:4 L: C4:4\n", "U: G5:4 L: E2:4\nclef L treble\n"),
        (8, 0, 8, 10, 0, 9),
    ),
    (
        "clef missing",
        C,
        sub(
            C, "clef L treble\nU: G5:4 L: C4:4\nU: A5:4 L: D4:4", "U: G5:4 L: E2:4\nU: A5:4 L: F2:4"
        ),
        (8, 0, 8, 10, 0, 9),
    ),
    ("armadura with another count", K, sub(K, "key 2b", "key 3b"), (2, 0, 2, 4, 0, 3)),
    (
        "octava end moved one column",
        O,
        sub(O, "8va U end\nU: E6:4 L: E3:4\n", "U: E6:4 L: E3:4\n8va U end\n"),
        (6, 0, 6, 8, 0, 7),
    ),
    ("tr read as trzz", R_, sub(R_, "E5:2 tr ", "E5:2 trzz "), (5, 0, 5, 7, 0, 6)),
    (
        "zzend moved",
        Z,
        sub(Z, "zzend U\nL: E3:8 up b1\n", "L: E3:8 up b1\nzzend U\n"),
        (5, 0, 5, 7, 0, 6),
    ),
    ("number 3 read as 6", N, N.replace("t1=3", "t1=6"), (3, 0, 3, 5, 0, 4)),
    ("number covers one unit less", N, sub(N, "G5:8 up b1 t1=3", "G5:8 up b1"), (3, 0, 3, 5, 0, 4)),
    (
        "the brief: 7 of 10 heads in a grupo read wrong",
        BRIEF,
        BRIEF.replace("F5:8 up b1", "F5:8 up b2")
        .replace("G5:8 up b1", "G5:8 up b2")
        .replace("A5:8 up b1", "A5:8 up b2"),
        (10, 0, 10, 10, 0, 3),
    ),
]


# The same mutations under the new rule: name -> (heads right for notas, critical extra heads, items right with no
# critical difference, critical extra items, accuracy, why the severity decides (or "same as strict")).
CRITICAL = {
    "head moved one step": (10, 1, 12, 1, 0, "F5 missing and G5 extra are critical; E5's grupo is minor"),
    "chord head moved one step": (10, 1, 12, 1, 0, "same as strict"),
    "extra o in a new column": (11, 1, 13, 1, 0, "same as strict"),
    "extra o in a column": (11, 1, 13, 1, 0, "same as strict"),
    "missing head": (10, 0, 12, 0, 0, "same as strict"),
    "missing column": (10, 0, 12, 0, 0, "A5 missing is critical; G5's grupo (now alone) is minor: 12 not 11"),
    "extra column first": (11, 1, 13, 1, 0, "same as strict"),
    "column on the other pentagrama": (10, 1, 12, 1, 0, "F5 missing and A3 extra; E5's grupo is minor"),
    "wrong sign": (10, 0, 12, 0, 0, "sign is critical; notas 10/11 (the old notas, by place, 11/11)"),
    "sign added": (10, 0, 12, 0, 0, "sign is critical"),
    "wrong figure outside a grupo": (10, 0, 12, 0, 0, "figure is critical"),
    "puntillo lost": (11, 0, 13, 0, 1, "puntillos is minor (the user, gate G7): the sample is right"),
    "gr/ read as normal": (5, 0, 6, 0, 1, "adorno against a normal head is minor (the user: not so picky)"),
    "sm read as gr": (5, 0, 6, 0, 1, "gr against sm is minor"),
    "lost tie": (11, 0, 13, 0, 1, "a ligadura is never a difference (the user, gate G7)"),
    "sub-grupo broken": (8, 0, 9, 0, 1, "grupo is minor: the sample is right"),
    "grupo split in two": (8, 0, 9, 0, 1, "grupo is minor"),
    "short línea on the wrong side": (5, 0, 6, 0, 1, "grupo (counts) is minor"),
    "stem side wrong in a grupo": (11, 0, 13, 0, 1, "grupo (stem side) is minor"),
    "stem side wrong outside a grupo": (11, 0, 13, 0, 1, "same as strict"),
    "second stem lost": (3, 0, 4, 0, 0, "C6 loses its 8 stem, the longer of its two (8 and 16): the sounding duration changes, critical"),
    "bar of another kind": (11, 0, 13, 0, 1, "bar kind only is minor"),
    "bar missing": (11, 0, 12, 0, 0, "a bar missing is critical"),
    "clef moved one gap": (8, 0, 9, 0, 0, "a clef moved is critical"),
    "clef missing": (8, 0, 9, 0, 0, "a clef missing is critical"),
    "armadura with another count": (2, 0, 3, 0, 0, "the armadura is critical"),
    "octava end moved one column": (6, 0, 8, 0, 1, "an octava line with its end moved is minor"),
    "tr read as trzz": (5, 0, 7, 0, 1, "every trino difference is minor"),
    "zzend moved": (5, 0, 7, 0, 1, "the zzend only is minor"),
    "number 3 read as 6": (3, 0, 5, 0, 1, "every tuplet-number difference is minor"),
    "number covers one unit less": (3, 0, 5, 0, 1, "a number covering other units is minor"),
    "the brief: 7 of 10 heads in a grupo read wrong": (10, 0, 10, 0, 1, "grupo is minor: 10/10, not 3/10"),
}


@pytest.mark.parametrize("name, truth, read, counts", CASES, ids=[c[0] for c in CASES])
def test_mutations_give_the_counts_written_by_hand(name, truth, read, counts):
    """The strict numbers: every difference counts."""
    assert truth != read
    c = compare(truth, read)
    got = (
        c.heads_truth,
        c.heads_extra,
        c.heads_right_place,
        c.items_truth,
        c.items_extra,
        c.items_right,
    )
    assert got == counts
    ht, he, hp, it, ie, ir = counts
    assert accuracy_strict(c) == int(ir == it and ie == 0)
    assert accuracy_intra_strict(c) == pytest.approx(ir / (it + ie))
    assert accuracy_notas_place(c) == pytest.approx(hp / (ht + he))
    m = metrics(c)
    assert m["accuracy (strict)"] == accuracy_strict(c)
    assert m["accuracy (notas, place)"] == pytest.approx(hp / (ht + he))
    assert agree(truth, read) == (
        accuracy_strict(c) == 1 and accuracy_strict(compare(read, truth)) == 1
    )
    if ir == it and ie == 0:
        assert name in ("stem side wrong outside a grupo", "lost tie")  # (a ligadura: not compared)


@pytest.mark.parametrize("name, truth, read, counts", CASES, ids=[c[0] for c in CASES])
def test_mutations_under_the_new_rule(name, truth, read, counts):
    """The main numbers: only the critical differences count (the reason is written in `CRITICAL`)."""
    c = compare(truth, read)
    ht, he, hp, it, ie, ir = counts
    notas, nextra, iright, iextra, acc, _why = CRITICAL[name]
    assert (c.heads_right_notas, c.heads_critical_extra) == (notas, nextra)
    assert (c.items_critical_truth, c.items_critical_extra) == (iright, iextra)
    assert accuracy(c) == acc
    assert accuracy_intra(c) == pytest.approx(iright / (it + iextra))
    assert accuracy_notas(c) == pytest.approx(notas / (ht + nextra))
    # the new numbers never count a difference that the strict ones forgive
    assert iright >= ir and acc >= accuracy_strict(c)


def test_every_mutation_has_its_new_counts():
    assert set(CRITICAL) == {c[0] for c in CASES}


def test_there_are_at_least_30_mutations():
    assert len(CASES) >= 30


def states(c):
    return [(h.truth.text, h.state, h.fields) for h in c.heads]


def test_the_brief_example_is_3_of_10():
    c = compare(BRIEF, CASES[-1][2])
    assert accuracy_intra_strict(c) == pytest.approx(0.3) and accuracy_notas_place(c) == 1.0
    assert accuracy_strict(c) == 0
    assert (accuracy(c), accuracy_intra(c), accuracy_notas(c)) == (1, 1.0, 1.0)  # grupo is minor
    assert [s for s in states(c) if s[1] == "right"] == [
        ("C5", "right", []),
        ("C3", "right", []),
        ("G2", "right", []),
    ]


def test_the_fields_of_wrong_heads():
    assert ("#F5", "wrong", ["sign"]) in states(compare(B, sub(B, "#F5", "bF5")))
    assert ("G5", "wrong", ["figure"]) in states(compare(B, sub(B, "U: G5:4", "U: G5:2")))
    assert ("~G5", "wrong", ["puntillos"]) in states(compare(B, sub(B, "~G5:8.", "~G5:8")))
    assert ("~G5", "right", []) in states(compare(B, sub(B, "~G5", "G5")))  # ligaduras are not compared
    assert ("B4", "wrong", ["size"]) in states(compare(G, sub(G, "U: B4:8 gr/", "U: B4:8")))
    moved = states(compare(B, sub(B, "U: F5:8 up b1", "U: G5:8 up b1")))
    assert ("F5", "missing", []) in moved and ("E5", "wrong", ["grupo"]) in moved
    # a head in a grupo in only one of the two
    one = states(
        compare(
            B,
            sub(
                sub(B, "U: G5:4 L: E3:4", "U: G5:8 up b9 L: E3:4"), "U: F5:8 up b1", "U: F5:8 up b1"
            ),
        )
    )
    assert ("G5", "wrong", ["figure", "grupo"]) in one


def test_the_reasons_of_wrong_marks():
    def wrong(t, r):
        return [(i.kind, i.state, i.reason) for i in compare(t, r).items if i.state != "right"]

    assert wrong(B, sub(B, "bar\n", "bar double\n")) == [
        ("bar", "wrong", "`bar double` instead of `bar`")
    ]
    assert wrong(B, sub(B, "bar\n", "")) == [("bar", "missing", None)]
    assert wrong(CASES[23][1], CASES[23][2]) == [("clef", "wrong", "moved to another gap")]
    assert wrong(C, CASES[24][2]) == [("clef", "missing", None)]
    assert wrong(K, sub(K, "key 2b", "key 3b")) == [
        ("key", "wrong", "`key 3b` instead of `key 2b`")
    ]
    assert wrong(O, CASES[26][2]) == [("octava", "wrong", "the end moved")]
    assert wrong(R_, sub(R_, "E5:2 tr ", "E5:2 trzz ")) == [
        ("trino", "wrong", "`trzz` instead of `tr`")
    ]
    assert wrong(Z, CASES[28][2]) == [("trino", "wrong", "the zzend is in another gap")]
    assert wrong(N, N.replace("t1=3", "t1=6")) == [("number", "wrong", "the number 6 instead of 3")]
    assert wrong(N, CASES[30][2]) == [("number", "wrong", "it covers other units")]
    assert wrong(N, N.replace(" t1=3", "")) == [("number", "missing", None)]
    assert wrong(K, sub(K, "bar\n", "bar\nbar\n")) == [("bar", "extra", None)]


def test_a_clef_moved_across_a_column_with_no_note_of_its_pentagrama_is_right():
    t = W + "U: C5:4 L: C3:4\nclef L treble\nU: D5:4\nL: C4:4\n"
    r = W + "U: C5:4 L: C3:4\nU: D5:4\nclef L treble\nL: C4:4\n"
    assert accuracy_strict(compare(t, r)) == 1


def test_the_order_of_marks_in_one_gap_does_not_count():
    t = W + "clef U treble\nclef L bass\nkey 3b\nU: C5:4\nbar\n"
    r = W + "key 3b\nclef L bass\nclef U treble\nU: C5:4\nbar\n"
    assert agree(t, r)


def test_an_extra_column_does_not_shift_the_rest():
    c = compare(B, CASES[6][2])
    assert c.pairs == [(i, i + 1) for i in range(6)]
    assert all(h.state == "right" for h in c.heads)


def test_a_unison_in_two_units_matches_one_to_one():
    t = W + "U: E4:8 dn E4:2 up\n"
    assert agree(t, W + "U: E4:2 up E4:8 dn\n")
    c = compare(t, W + "U: E4:2 up\n")
    assert (c.heads_truth, c.heads_right_place, c.heads_right) == (2, 1, 1)
    c = compare(t, W + "U: E4:2 up E4:8 dn E4:4 dn\n")
    assert (c.heads_right, c.heads_extra) == (2, 1)


def test_the_same_place_on_another_pentagrama_is_not_a_match():
    c = compare(
        W + "U: C5:4 L: E3:4\n", W + "U: C5:4 E5:4\n"
    )  # E3 in bass and E5 in treble: both place 5
    assert (c.heads_right_place, c.heads_extra) == (1, 1)


def test_empty_annotations():
    c = compare(W, W)
    assert metrics(c) == ONES
    c = compare(W, W + "U: C5:4\n")
    assert metrics(c) == ZEROS


def test_an_unreadable_reading_is_an_empty_reading():
    c = compare(B, W + "U: F#5:4\n")
    assert c.unreadable and "F#5" in c.read_error
    assert (c.heads_truth, c.heads_right_place, c.items_right, c.items_extra) == (11, 0, 0, 0)
    assert metrics(c)["accuracy (notas)"] == 0.0 and metrics(c)["accuracy (notas, place)"] == 0.0
    assert accuracy(c) == 0 and not c.context_differs
    assert not agree(B, W + "U: F#5:4\n")
    assert not compare(B, B).unreadable


def test_agree_needs_both_directions():
    assert not agree(B, CASES[2][2])  # an extra head
    assert not agree(CASES[2][2], B)  # a missing head
    assert agree(B, sub(B, "U: G5:4", "U: G5:4 dn"))  # stem side outside a grupo
    assert agree(B, B.replace("b1", "b7").replace("b2", "b1"))  # grupo ids are free
    assert agree(N, N.replace("t1", "t4") + "# a comment\n")
    assert agree(B, sub(B, "U: E5:8 up b1", "U: E5:8 up b1 @x=12"))  # @ fields
    other_key = B.replace("key=0", "key=1#")
    assert accuracy_strict(compare(B, other_key)) == 1  # the context is not an item...
    assert compare(B, other_key).context_differs and not agree(
        B, other_key
    )  # ...but two transcriptions copy it
    assert accuracy(compare(B, other_key)) == 0  # ...and a reader that changes it is critically wrong


def test_the_diff_marks_of_a_moved_head():
    c = compare(B, CASES[0][2])
    d = diff_marks(c)
    bad = [(h.ref.column, h.ref.text, h.state, h.fields) for h in d.heads if h.state != "right"]
    assert bad == [(0, "E5", "wrong-fields", ["grupo"]), (1, "G5", "wrong-place", [])]
    assert [(u.column, u.staff, u.unit) for u in d.units if u.stem_wrong] == [
        (0, "U", 0),
        (1, "U", 0),
    ]
    assert [(m.text, m.staff, m.truth.column, m.read_column, m.between) for m in d.missing] == [
        ("F5", "U", 1, None, (0, 2))
    ]
    assert d.marks == []


def test_the_diff_marks_of_missing_heads_and_marks():
    d = diff_marks(compare(B, sub(B, "U: G5:4 L: E3:4", "U: G5:4")))
    assert [(m.text, m.read_column, m.between, m.unit.figure) for m in d.missing] == [
        ("E3", 2, (None, None), 4)
    ]
    d = diff_marks(compare(B, sub(sub(B, "bar\n", ""), "#F5", "bF5")))
    assert [(m.kind, m.state, m.truth.lines) for m in d.marks] == [("bar", "missing", (6,))]
    assert [(h.ref.text, h.state, h.fields) for h in d.heads if h.state != "right"] == [
        ("bF5", "wrong-fields", ["sign"])
    ]
    assert not any(u.stem_wrong for u in d.units)
    d = diff_marks(compare(S, CASES[15][2]))
    assert sum(u.stem_wrong for u in d.units) == 6 and all(
        h.state != "wrong-place" for h in d.heads
    )
    d = diff_marks(compare(B, sub(B, "U: G5:4", "U: G5:2")))
    assert [(u.column, u.stem_wrong) for u in d.units if u.stem_wrong] == [(2, True)]
