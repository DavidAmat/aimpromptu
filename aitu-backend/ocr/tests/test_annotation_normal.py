"""The counts of the short form, resolve, the canonical form and the places of the annotation format."""

import pytest

from aitu_ocr.annotation import Head, canonical, parse, place, placed_heads, resolve, write

WRAP = "ann 1\nctx U=treble L=bass key=0\n"


def ann(body: str):
    return parse(WRAP + body.strip("\n") + "\n")


def counts(a) -> list[tuple[int, int] | None]:
    return [
        u.counts
        for c in resolve(a).columns
        for us in c.parts.values()
        for u in us
        if u.grupo is not None
    ]


def test_a_corchea_with_puntillo_and_a_semicorchea():
    a = ann("U: E5:8. up b1\nU: F5:16 up b1")
    assert counts(a) == [(0, 1), (2, 0)]
    assert [u.counts for c in a.columns for u in c.parts["U"]] == [None, None]  # resolve copies


def test_six_semicorcheas_three_and_three():
    a = ann(
        "U: C5:16 up b1\nU: D5:16 up b1\nU: E5:16 up b1=2/1\nU: F5:16 up b1=1/2\nU: G5:16 up b1\nU: A5:16 up b1"
    )
    assert counts(a) == [(0, 2), (2, 2), (2, 1), (1, 2), (2, 2), (2, 0)]


def test_a_middle_unit_takes_the_smaller_count_of_its_neighbours():
    a = ann("U: C5:8 up b1\nU: D5:16 up b1\nU: E5:16 up b1\nU: F5:8 up b1")
    assert counts(a) == [(0, 1), (1, 2), (2, 1), (1, 0)]


def test_a_grupo_that_goes_on_outside_the_crop():
    a = ann("U: C5:8 up b1=1/1\nU: D5:8 up b1\nbar\nU: E5:8 up b1\nU: F5:8 up b1=1/1")
    assert counts(a) == [(1, 1), (1, 1), (1, 1), (1, 1)]
    assert write(a).splitlines()[2:] == [
        "U: C5:8 up b1=1/1",
        "U: D5:8 up b1",
        "bar",
        "U: E5:8 up b1",
        "U: F5:8 up b1=1/1",
    ]


def test_one_stem_across_two_pentagramas_is_one_place_of_the_grupo():
    a = ann("U: C5:8 dn b1 L: G3:8 dn b1\nU: D5:8 dn b1")
    assert counts(a) == [(0, 1), (0, 1), (1, 0)]


def test_short_and_explicit_writing():
    a = ann("U: C5:8 up b1=0/1\nU: D5:16 up b1=2/0")
    assert write(a).splitlines()[2:] == ["U: C5:8 up b1", "U: D5:16 up b1"]
    assert write(ann("U: C5:8 up b1\nU: D5:16 up b1"), counts="explicit").splitlines()[2:] == [
        "U: C5:8 up b1=0/1",
        "U: D5:16 up b1=2/0",
    ]


def test_two_writings_of_the_same_content_have_one_canonical_text():
    one = ann("""
U: C5:2 up G4,E4:8 dn b7 t4=3 L: C3:4
U: F4:8 dn b7=1/1 t4=3 @x=1
U: G4:8 dn b7 t4=3
U: E5:16 dn b2 =E5:8 up b9
U: G5:16 dn b2
U: C6:16 dn b2 =C6:8 up b9
bar
""")
    two = parse("""ann 1
# the same crop, written another way
ctx U=treble L=bass key=0
L: C3:4 U: E4,G4:8 b1=0/1 dn t1=3 C5:2 up
U: F4:8 t1=3 dn b1 @x=1
U: G4:8 dn b1=1/0 t1=3

U: =E5:8 up b3 E5:16 dn b2=0/2
U: G5:16 dn b2=2/2
U: C6:16 b2 dn =C6:8 b3 up
bar
""")
    assert write(one) != write(two)
    assert write(canonical(one)) == write(canonical(two))
    assert write(canonical(one)).splitlines()[2:] == [
        "U: E4,G4:8 dn b1 t1=3 C5:2 up L: C3:4",
        "U: F4:8 dn b1 t1=3 @x=1",
        "U: G4:8 dn b1 t1=3",
        "U: E5:16 dn b2 =E5:8 up b3",
        "U: G5:16 dn b2",
        "U: C6:16 dn b2 =C6:8 up b3",
        "bar",
    ]
    c = canonical(two)
    assert all(
        u.counts is not None
        for col in c.columns
        for us in col.parts.values()
        for u in us
        if u.grupo
    )
    assert canonical(c) == c


def test_canonical_keeps_a_different_content_different():
    assert write(canonical(ann("U: C5:8 up b1\nU: D5:8 up b1"))) != write(
        canonical(ann("U: C5:8 up b1\nU: D5:8 dn b1"))
    )


@pytest.mark.parametrize(
    "clef, note, expected",
    [
        ("treble", "E4", 0),
        ("treble", "F5", 8),
        ("treble", "C4", -2),
        ("treble", "G4", 2),
        ("bass", "G2", 0),
        ("bass", "A3", 8),
        ("bass", "C4", 10),
        ("bass", "E2", -2),
        ("alto", "C4", 4),
        ("alto", "F3", 0),
        ("tenor", "C4", 6),
        ("tenor", "D3", 0),
    ],
)
def test_places(clef, note, expected):
    assert place(Head(note[0], int(note[1])), clef) == expected


def test_placed_heads_follow_the_clef_marks():
    a = ann("U: C4:4 L: C4:4\nclef L treble\nL: =C4:4 C4:4\nU: #F5:4")
    got = [(p.staff, p.head.name, p.clef, p.place, p.column) for p in placed_heads(a)]
    assert got == [
        ("U", "C4", "treble", -2, 0),
        ("L", "C4", "bass", 10, 0),
        ("L", "C4", "treble", -2, 1),
        ("L", "C4", "treble", -2, 1),
        ("U", "F5", "treble", 8, 2),
    ]
    assert placed_heads(a)[2].head.again and placed_heads(a)[-1].line == 6
