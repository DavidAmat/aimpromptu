"""The anatomy tool (lab/truth_audit/anatomy.py): the truth against itself, the column shift, a few kinds."""

import pytest

from lab.truth_audit.anatomy import analyse, crop_class, val_crops, SAMPLES

W = "ann 1\nctx U=treble L=bass key=0\n"


def rows(truth: str, read: str):
    r, stats, _ = analyse("t", W + truth, W + read)
    return r, stats


def test_every_val_truth_against_itself_has_no_rows():
    for crop in val_crops():
        text = (SAMPLES / "ann" / f"{crop}.ann").read_text(encoding="utf-8")
        r, _, info = analyse(crop, text, text)
        assert r == [] and info["strict"] == 1 and crop_class(r) == "right", crop


def test_chord_split_into_two_neighbour_columns_is_one_column_row():
    r, stats = rows("U: C5,E5,G5:4\nU: D5:4\nbar\n", "U: C5,E5:4\nU: G5:4\nU: D5:4\nbar\n")
    kinds = [(x.kind, x.subkind, x.severity) for x in r]
    assert kinds == [("column", "split-or-merge", "minor")], kinds
    assert stats.column_pairs == 1
    assert crop_class(r) == "minor-only"


def test_column_shift_still_reports_the_field_differences():
    r, _ = rows("U: C5,E5,G5:4\nU: D5:4\nbar\n", "U: C5,E5:4\nU: G5:8\nU: D5:4\nbar\n")
    kinds = sorted((x.kind, x.subkind, x.severity) for x in r)
    assert kinds == [("column", "split-or-merge", "minor"), ("figure", "", "critical")], kinds


def test_head_moved_across_another_column_stays_missing_and_extra():
    r, stats = rows("U: C5:4\nU: D5:4\nU: E5:4\nbar\n", "U: D5:4\nU: E5:4\nU: C5:4\nbar\n")
    kinds = sorted((x.kind, x.severity) for x in r)
    assert kinds == [("head-extra", "critical"), ("head-missing", "critical")], kinds
    assert stats.column_pairs == 0


def test_a_different_place_is_never_a_column_shift():
    r, _ = rows("U: C5,E5,G5:4\nU: D5:4\nbar\n", "U: C5,E5:4\nU: A5:4\nU: D5:4\nbar\n")
    assert sorted(x.kind for x in r) == ["head-extra", "head-missing"]


def test_size_subkinds_and_tie_and_bar():
    r, _ = rows("U: C5:8 gr\nU: D5:4 sm\nU: E5:4\nbar double\n", "U: C5:8\nU: D5:4\nU: E5:4 sm\nbar\n")
    got = sorted((x.kind, x.subkind, x.severity) for x in r)
    assert got == [
        ("bar", "bar-kind", "minor"),
        ("size", "adorno-vs-normal", "critical"),
        ("size", "sm-vs-normal", "minor"),
        ("size", "sm-vs-normal", "minor"),
    ], got


def test_grupo_figure_wrong_and_cascade_subkinds():
    truth = "U: C5:8 up b1 L: C3:4\nU: D5:16 up b1=2/1\nU: E5:8 up b1 L: G2:4\nbar\n"
    read = "U: C5:8 up b1 L: C3:4\nU: D5:16 up b1=1/1\nU: E5:8 up b1 L: G2:4\nbar\n"
    r, stats = rows(truth, read)
    subs = sorted((x.kind, x.subkind, x.severity) for x in r)
    # D5 has its own counts wrong; C5 and E5 are wrong only because of it
    assert ("grupo", "own-counts", "minor") in subs and ("grupo", "cascade", "minor") in subs, subs
    assert all(s[2] == "minor" for s in subs)
    assert stats.only_grupo == 3


def test_unreadable_reading_is_one_critical_row():
    r, _, _ = analyse("t", W + "U: C5:4\nbar\n", "this is not an annotation")
    assert [(x.kind, x.severity) for x in r] == [("unreadable", "critical")]
