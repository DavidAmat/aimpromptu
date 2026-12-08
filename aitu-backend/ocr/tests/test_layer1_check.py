"""The free check of the durations (lab/ocrs/layer1_check.py). Each annotation is made up; the expected answers are written by hand."""

from __future__ import annotations

from fractions import Fraction
from textwrap import dedent

from lab.ocrs.layer1_check import check, infer_metres, parse_crop_id, run_reading

CROP = "x__p0002__l2__c3"
FIRST = "x__p0001__l1__c1"


def ann(body: str, ctx: str = "U=treble L=bass key=0") -> str:
    return f"ann 1\nctx {ctx}\n" + dedent(body).strip() + "\n"


RIGHT_44 = ann(
    """
    U: C5:4 up L: C3:2 dn
    U: D5:4 up
    U: E5:4 up L: G3:2 dn
    U: F5:4 up
    bar
    """
)


def test_a_right_compas_passes():
    r = check(RIGHT_44, CROP)
    assert r.ok and not r.unknown and r.reasons == [] and r.weak == []
    r = check(RIGHT_44, CROP, Fraction(4))  # the metre agrees
    assert r.ok and not r.unknown


def test_a_wrong_puntillo_fails_with_its_column():
    # D5 is written 8. (a puntillo that is not printed): its grupo stem ends at 5/4 but the next column of the compás starts at 1
    wrong = ann(
        """
        U: C5:8 up b1 L: C3:8 dn b2
        U: D5:8. up b1 L: D3:8 dn b2
        U: E5:8 up b1 L: E3:8 dn b2
        U: F5:4 up L: F3:4 dn
        bar
        """
    )
    r = check(wrong, CROP)
    assert not r.ok and not r.unknown
    assert "overlap" in r.rules
    assert any(x.startswith("line 5") and "starts at 1 " in x for x in r.reasons)  # the column of E5/E3 is line 5


def test_a_wrong_figure_in_a_grupo_fails_by_the_validator():
    wrong = ann(
        """
        U: C5:8 up b1 L: C3:8 dn b2
        U: D5:4 up b1 L: D3:8 dn b2
        U: E5:8 up b1 L: E3:8 dn b2
        """
    )
    r = check(wrong, CROP)
    assert not r.ok and "annotation" in r.rules
    assert any(x.startswith("line 4") for x in r.reasons)


def test_a_printed_tuplet_passes_and_the_same_without_number_is_unknown():
    numbered = ann(
        """
        U: C5:16 up b1 t1=3 L: C3:2 dn
        U: D5:16 up b1 t1=3
        U: E5:16 up b1 t1=3
        U: F5:8 up
        U: G5:4 up
        bar
        """
    )
    r = check(numbered, CROP)
    assert r.ok and not r.unknown
    bare = numbered.replace(" t1=3", "")
    r = check(bare, CROP)
    assert r.ok and r.unknown and "grupo" in r.rules  # three semicorcheas in a beat: a tuplet with no number, or a silencio
    assert check(bare, CROP, weak_fails=True).ok is False


def test_two_voices_in_one_pentagrama():
    # the upper voice has two negras, the lower one four corcheas in a grupo: they are two voices of one pentagrama
    two = ann(
        """
        U: C5:4 up E4:8 dn b1 L: C3:2 dn
        U: F4:8 dn b1
        U: D5:4 up G4:8 dn b1
        U: A4:8 dn b1
        bar
        """
    )
    r = check(two, CROP, Fraction(2))
    assert r.ok and not r.unknown
    # the first negra of the upper voice is written with a puntillo: it is still sounding when the second one starts (line 5)
    wrong = two.replace("C5:4 up", "C5:4. up")
    r = check(wrong, CROP)
    assert not r.ok and "overlap" in r.rules
    assert any(x.startswith("line 5") for x in r.reasons)


def test_a_hand_that_rests_is_not_a_failure():
    # the mano izquierda has no note in the second half: silencios are optional, so this is fine
    rest = ann(
        """
        U: C5:4 up L: C3:2 dn
        U: D5:4 up
        U: E5:4 up
        U: F5:4 up
        bar
        """
    )
    r = check(rest, CROP)
    assert r.ok and not r.unknown


def test_the_metre_is_unknown_or_given():
    long = ann(
        """
        U: C5:4 up L: C3:2 dn
        U: D5:4 up
        U: E5:4 up L: G3:2 dn
        U: F5:4 up
        U: G5:4 up
        bar
        """
    )
    assert check(long, CROP).ok  # no metre known: a longer compás is not a failure by itself
    r = check(long, CROP, Fraction(4))
    assert not r.ok and "metre-over" in r.rules
    assert any("5 negras, more than the 4" in x for x in r.reasons)


def test_a_short_compas_and_an_anacrusis_are_unknown_not_failures():
    short = ann(
        """
        U: C5:4 up L: C3:4 up
        bar
        """
    )
    r = check(short, CROP, Fraction(4))  # a compás of one negra in a metre of 4: could be a pickup or the end of a piece
    assert r.ok and r.unknown and "metre-short" in r.rules
    r = check(short, FIRST, Fraction(4))  # the first compás of a línea 1: an anacrusis, nothing to say
    assert r.ok and not r.unknown
    assert check(short, CROP).ok  # no metre known


def test_a_pentagrama_x_with_no_note_fails():
    t = ann(
        """
        U: C5:2 up L: C3:2 up
        U: D5:2 up L: D3:2 up
        bar
        """,
        ctx="U=treble L=bass X=bass key=0",
    )
    r = check(t, CROP)
    assert not r.ok and "empty-staff" in r.rules
    assert check(t.replace("X=bass", "X=bass,small"), CROP).ok is False  # a small pentagrama too: it is named and unread
    # a hand with no note in the crop (a compás of silencios) is not tested
    t2 = ann("U: C5:1\nbar", ctx="U=treble L=bass key=0")
    assert check(t2, CROP).ok


def test_a_broken_annotation_fails():
    r = check("ann 1\nctx U=treble L=bass key=0\nU: H5:4\n", CROP)
    assert not r.ok and r.rules == ["parse"]


def test_columns_of_silencios_fill_the_compas():
    t = ann(
        """
        U: C5:4 up L: C3:4 up
        rest 4
        rest 2
        bar
        """
    )
    assert check(t, CROP, Fraction(4)).ok and not check(t, CROP, Fraction(4)).unknown


def test_parse_crop_id():
    assert parse_crop_id("a__b__p0148__l4__c7") == ("a__b", 148, 4, [7])
    assert parse_crop_id("a__p0010__l1__c1-3") == ("a", 10, 1, [1, 2, 3])
    assert parse_crop_id("nothing") is None


def test_the_metre_by_vote():
    texts = {f"book__p00{p:02d}__l1__c{c}": RIGHT_44 for p, c in [(10, 1), (10, 2), (11, 3), (11, 4), (12, 1)]}
    texts["book__p0011__l2__c1"] = RIGHT_44
    other = {"other__p0010__l1__c1": ann("U: C5:2 up L: C3:2 up\nbar")}
    m = infer_metres({**texts, **other})
    assert m["book__p0011__l2__c1"] == Fraction(4)
    assert "other__p0010__l1__c1" not in m  # too few votes
    assert infer_metres({"solo__p0001__l1__c1": RIGHT_44}) == {}


def test_run_reading_on_a_folder(tmp_path):
    truth, read = tmp_path / "truth", tmp_path / "read"
    truth.mkdir(), read.mkdir()
    good = ann("U: C5:2 up L: C3:2 up\nU: D5:2 up L: D3:2 up\nbar")
    bad = ann("U: C5:2 up L: C3:2 up\nU: D5:2 up L: D3:2 up\nbar", ctx="U=treble L=bass X=bass key=0")
    (truth / "p__p0001__l1__c1.ann").write_text(good)
    (truth / "p__p0001__l1__c2.ann").write_text(good)
    (read / "p__p0001__l1__c1.ann").write_text(good)
    (read / "p__p0001__l1__c2.ann").write_text(bad)  # the X is named and has no note; the context also differs from the truth
    (tmp_path / "splits.csv").write_text("crop,split\np__p0001__l1__c1,dev\np__p0001__l1__c2,dev\n")
    rows = run_reading(read, "dev", truth, tmp_path / "splits.csv")
    by = {r["crop"]: r for r in rows}
    assert by["p__p0001__l1__c1"]["tier"] == "ok" and by["p__p0001__l1__c1"]["has_critical"] == 0
    assert by["p__p0001__l1__c2"]["tier"] == "fail" and by["p__p0001__l1__c2"]["has_critical"] == 1
