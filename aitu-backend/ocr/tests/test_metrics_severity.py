"""The severity table (section 6 of `08-implementation-subphase-3.1.1.md`), one test per row, counted by hand."""

import pytest

from aitu_ocr.metrics import (
    accuracy,
    accuracy_intra,
    accuracy_notas,
    accuracy_strict,
    aggregate,
    agree,
    compare,
    diff_marks,
)

W = "ann 1\nctx U=treble L=bass key=0\n"
B = W + """U: E5:8 up b1 L: C3,G3:4
U: F5:8 up b1
U: G5:4 L: E3:4
bar
U: ~G5:8. dn b2 L: C3:2
U: A5:16 dn b2
U: #F5:4 L: D3:4
bar
"""
G = W + "U: B4:8 gr\nU: C5:4 L: C3:4\nU: D5:4 sm L: G2:4\nbar\n"  # 5 heads, a bar
Z = W + "U: E5:2 trzz# L: A2:8 up b1\nL: E3:8 up b1\nL: A3:8 up b1\nzzend U\nL: E3:8 up b1\nbar\n"
N = W + "U: C5:8 up b1 t1=3\nU: E5:8 up b1 t1=3\nU: G5:8 up b1 t1=3\nbar\n"


def sub(text: str, old: str, new: str) -> str:
    assert old in text, old
    return text.replace(old, new, 1)


def items(c, kind):
    return [(i.state, i.severity, i.reason) for i in c.items if i.kind == kind and i.state != "right"]


# ---------------------------------------------------------------- the column shift (minor)

SPLIT_T = W + "U: C5:4 L: C3:4\nU: D5:4\nbar\n"
SPLIT_R = W + "U: C5:4\nL: C3:4\nU: D5:4\nbar\n"  # C3 in a column of its own, to the right


def test_a_column_shift_is_one_minor_difference_not_a_missing_and_an_extra_head():
    c = compare(SPLIT_T, SPLIT_R)
    # strictly: a missing and an extra head, as before
    assert (c.heads_truth, c.heads_extra, c.heads_right_place) == (3, 1, 2)
    assert accuracy_strict(c) == 0
    # the new rule: the head has a partner, with a minor `column`
    # (which of the two heads of the split column is the shifted one is the alignment's tie: here C5 goes to read column 0)
    (moved,) = [h for h in c.heads if h.shift is not None]
    assert moved.state == "missing" and moved.partner is moved.shift
    assert (moved.critical, moved.minor, moved.severity) == ([], ["column"], "minor")
    assert (c.heads_right_notas, c.heads_critical_extra) == (3, 0)
    assert (accuracy(c), accuracy_intra(c), accuracy_notas(c)) == (1, 1.0, 1.0)
    assert (c.n_critical, c.n_minor) == (0, 1)
    assert not agree(SPLIT_T, SPLIT_R)  # the acceptance of a truth stays strict


def test_a_column_shift_with_a_critical_field_is_critical():
    c = compare(SPLIT_T, SPLIT_R.replace(":4", ":2", 1))  # the figure of the first head of the reading
    assert (c.n_critical, c.n_minor) == (1, 1)  # figure, column
    assert (c.heads_right_notas, c.heads_critical_extra) == (2, 0)
    assert accuracy(c) == 0 and accuracy_notas(c) == pytest.approx(2 / 3)


def test_a_head_too_far_away_is_a_missing_and_an_extra_head():
    t = W + "U: C5:4 L: C3:4\nU: D5:4\nU: E5:4\nbar\n"
    r = W + "U: C5:4\nU: D5:4\nU: E5:4\nL: C3:4\nbar\n"  # C3 after the column aligned with D5: the order changes
    c = compare(t, r)
    assert (c.heads_right_notas, c.heads_critical_extra) == (3, 1) and accuracy(c) == 0


def test_a_head_on_another_pentagrama_or_place_is_not_a_shift():
    c = compare(SPLIT_T, sub(SPLIT_R, "L: C3:4", "L: D3:4"))
    assert (c.heads_right_notas, c.heads_critical_extra) == (2, 1)


# ---------------------------------------------------------------- the size of a head


def test_adorno_against_a_note_in_time_is_minor_too():
    """Section 16: a nota de adorno against a normal or small head is not an error of the music the user cares about."""
    gr_to_normal = compare(G, sub(G, "B4:8 gr", "B4:8"))
    assert gr_to_normal.heads[0].critical == [] and gr_to_normal.heads[0].minor == ["adorno"]
    assert accuracy(gr_to_normal) == 1 and accuracy_strict(gr_to_normal) == 0
    gr_to_sm = compare(G, sub(G, "B4:8 gr", "B4:8 sm"))
    assert gr_to_sm.heads[0].minor == ["adorno"] and accuracy(gr_to_sm) == 1
    sm_to_gr = compare(G, sub(G, "D5:4 sm", "D5:4 gr"))
    assert sm_to_gr.heads[3].minor == ["adorno"] and accuracy(sm_to_gr) == 1


def test_a_figure_or_puntillo_between_two_notas_de_adorno_is_minor():
    c = compare(G, sub(G, "B4:8 gr", "B4:16 gr"))
    assert (c.heads[0].critical, c.heads[0].minor) == ([], ["adorno-figure"])
    assert accuracy(c) == 1 and accuracy_strict(c) == 0
    c = compare(G, sub(G, "B4:8 gr", "B4:8. gr/"))  # puntillos and gr against gr/
    assert c.heads[0].critical == [] and set(c.heads[0].minor) == {"adorno-figure", "size"}
    assert accuracy(c) == 1
    # one side a normal head: the figure stays critical
    assert compare(G, sub(G, "C5:4 L", "C5:2 L")).heads[1].critical == ["figure"]
    c = compare(G, sub(G, "B4:8 gr", "B4:16"))
    assert c.heads[0].critical == ["figure"] and c.heads[0].minor == ["adorno"]


def test_gr_against_gr_slash_and_sm_against_normal_are_minor():
    both = compare(G, sub(G, "B4:8 gr", "B4:8 gr/"))
    assert both.heads[0].critical == [] and both.heads[0].minor == ["size"]
    assert accuracy(both) == 1 and accuracy_strict(both) == 0 and both.n_minor == 1
    sm = compare(G, sub(G, "D5:4 sm", "D5:4"))
    assert sm.heads[3].critical == [] and sm.heads[3].minor == ["size"]
    assert (accuracy(sm), accuracy_notas(sm), accuracy_intra(sm)) == (1, 1.0, 1.0)


def test_a_ligadura_is_never_a_difference():
    # the user, gate G7 (2026-12-13): ligaduras are forgotten completely, not even a minor difference
    c = compare(B, sub(B, "~G5", "G5"))
    assert [h for h in c.heads if h.minor or h.critical or h.fields] == []
    assert accuracy(c) == 1 and accuracy_strict(c) == 1 and c.n_minor == 0


def test_a_puntillo_is_minor():
    # the user, gate G7: a puntillo that is not read is not critical
    c = compare(B, sub(B, "~G5:8.", "~G5:8"))
    assert [(h.critical, h.minor) for h in c.heads if h.minor or h.critical] == [([], ["puntillos"])]
    assert accuracy(c) == 1


def test_a_hollow_head_inside_a_grupo_is_the_grupo_figure():
    # the user, gate G7: a hollow head inside a grupo of corcheas is written filled, with the grupo's figure
    t = W + "U: C4:16 up b1\nU: D4:16 up b1\nbar\n"
    c = compare(t, W + "U: C4:2 up b1\nU: D4:16 up b1\nbar\n")
    assert c.heads[0].critical == [] and accuracy(c) == 1
    two = compare(t, W + "U: C4:16 up b1 =C4:2 dn\nU: D4:16 up b1\nbar\n")  # a second, hollow stem
    assert two.heads[0].critical == [] and accuracy(two) == 1
    alone = compare(W + "U: C4:2\nbar\n", W + "U: C4:16 up b1\nbar\n")  # a blanca with no grupo stays a figure
    assert alone.heads[0].critical == ["figure"]


# ---------------------------------------------------------------- the grupo: minor, once per unit


def test_a_grupo_error_is_minor_and_counted_once_per_unit_not_per_head():
    t = W + "U: C5,E5:8 up b1\nU: D5:8 up b1\nbar\n"
    r = W + "U: C5,E5:8 up b1\nU: D5:8 up b2\nbar\n"  # the grupo is split: 3 heads have a wrong grupo, in 2 units
    c = compare(t, r)
    assert sum("grupo" in h.fields for h in c.heads) == 3
    assert c.grupo_units == [(0, "U", 0), (1, "U", 0)]
    assert (c.n_critical, c.n_minor) == (0, 2)
    assert (accuracy(c), accuracy_intra(c), accuracy_notas(c)) == (1, 1.0, 1.0)
    assert accuracy_strict(c) == 0


def test_the_grupo_cascade_of_one_wrong_unit_costs_nothing_critical():
    # a head missing in a grupo of 4 units: the other 3 units' grupo is wrong (cascade); only the missing head is critical
    t = W + "U: C5:8 up b1\nU: D5:8 up b1\nU: E5:8 up b1\nU: F5:8 up b1\nbar\n"
    r = sub(t, "U: E5:8 up b1\n", "")
    c = compare(t, r)
    assert (c.heads_right_notas, c.heads_critical_extra, c.heads_truth) == (3, 0, 4)
    assert accuracy_notas(c) == pytest.approx(3 / 4)  # strict (grupo as a field of the head) would give 0 right of 4
    assert (c.n_critical, c.n_minor) == (1, 3)


# ---------------------------------------------------------------- the marks


def test_a_bar_of_another_kind_is_minor_a_moved_bar_is_critical():
    kind = compare(B, sub(B, "bar\n", "bar double\n"))
    assert items(kind, "bar") == [("wrong", "minor", "`bar double` instead of `bar`")]
    assert accuracy(kind) == 1
    moved = compare(B, sub(B, "bar\nU: ~G5:8. dn b2 L: C3:2\n", "U: ~G5:8. dn b2 L: C3:2\nbar\n"))
    assert items(moved, "bar") == [("wrong", "critical", "moved to another gap")]
    assert accuracy(moved) == 0
    assert items(compare(B, sub(B, "bar\n", "")), "bar") == [("missing", "critical", None)]
    assert items(compare(B, B + "bar\n"), "bar") == [("extra", "critical", None)]


def test_every_trino_difference_is_minor():
    kind = compare(Z, sub(Z, "trzz#", "zz#"))
    assert [i[1] for i in items(kind, "trino")] == ["minor"] and accuracy(kind) == 1
    zz = compare(Z, sub(Z, "zzend U\nL: E3:8 up b1\n", "L: E3:8 up b1\nzzend U\n"))
    assert [i[1] for i in items(zz, "trino")] == ["minor"] and accuracy(zz) == 1
    sign = compare(Z, sub(Z, "trzz#", "trzz"))
    assert [i[1] for i in items(sign, "trino")] == ["minor"] and accuracy(sign) == 1
    lost = compare(Z, sub(sub(Z, "trzz# ", ""), "zzend U\n", ""))
    assert [(i[0], i[1]) for i in items(lost, "trino")] == [("missing", "minor")]
    assert accuracy(lost) == 1
    extra = compare(sub(sub(Z, "trzz# ", ""), "zzend U\n", ""), Z)
    assert [(i[0], i[1]) for i in items(extra, "trino")] == [("extra", "minor")] and accuracy(extra) == 1


def test_an_orphan_zzend_is_minor():
    t = W + "U: C5:4\nzzend U\nU: D5:4\nbar\n"
    c = compare(t, sub(t, "zzend U\n", ""))
    assert [(i.kind, i.state, i.severity) for i in c.items if i.state != "right"] == [
        ("zzend", "missing", "minor")
    ]
    assert accuracy(c) == 1 and accuracy_strict(c) == 0


def test_a_clef_or_key_difference_is_critical():
    k = W + "key 2b\nU: B4:4\nbar\n"
    assert accuracy(compare(k, sub(k, "key 2b", "key 3b"))) == 0
    assert accuracy(compare(k, sub(k, "key 2b\n", ""))) == 0


def test_an_octava_line_moved_is_minor_missing_extra_or_another_kind_is_critical():
    o = W + "8va U start\nU: C6:4\n8va U end\nU: D6:4\nbar\n"
    moved = compare(o, sub(o, "8va U end\nU: D6:4\n", "U: D6:4\n8va U end\n"))
    assert [(i.kind, i.severity) for i in moved.items if i.state != "right"] == [("octava", "minor")]
    assert accuracy(moved) == 1 and accuracy_strict(moved) == 0
    assert accuracy(compare(o, sub(o, "8va U start\n", ""))) == 0  # a start with no line: the pitch
    assert accuracy(compare(o, sub(o, "8va U start\n", "8vb U start\n").replace("8va U end", "8vb U end"))) == 0


def test_every_tuplet_number_difference_is_minor():
    c = compare(N, sub(N, "G5:8 up b1 t1=3", "G5:8 up b1"))
    assert items(c, "number") == [("wrong", "minor", "it covers other units")]
    assert accuracy(c) == 1 and accuracy_strict(c) == 0
    assert [(i[0], i[1]) for i in items(compare(N, N.replace("t1=3", "t1=6")), "number")] == [("wrong", "minor")]
    assert items(compare(N, N.replace(" t1=3", "")), "number") == [("missing", "minor", None)]
    assert [(i[0], i[1]) for i in items(compare(N.replace(" t1=3", ""), N), "number")] == [("extra", "minor")]


def test_a_number_that_covers_a_missing_head_counts_on_the_head_only():
    c = compare(N, sub(N, "U: G5:8 up b1 t1=3\n", ""))
    assert items(c, "number") == [("wrong", "minor", "it covers other units")]
    assert (c.heads_right_notas, c.heads_truth) == (2, 3)
    assert (c.n_critical, c.n_minor) == (1, 1 + 2)  # G5 missing; the number (minor), the grupo of the 2 units
    assert accuracy_intra(c) == pytest.approx(4 / 5)  # 2 heads + the number + the bar of 5 items
    assert accuracy(c) == 0


# ---------------------------------------------------------------- the tremolo (section 16)

TREM_T = W + "U: C5,E5:2\nU: D5:4\nbar\n"


def test_a_hollow_unit_against_the_same_heads_in_a_grupo_of_three_beams_is_a_minor_tremolo():
    read = W + "U: C5,E5:32 up b1\nU: D5:4\nbar\n"
    c = compare(TREM_T, read)
    assert [(h.truth.text, h.critical, h.minor) for h in c.heads if h.minor or h.critical] == [
        ("C5", [], ["tremolo"]),
        ("E5", [], ["tremolo"]),
    ]
    assert accuracy(c) == 1 and accuracy_strict(c) == 0 and accuracy_notas(c) == 1.0
    # the reverse
    c = compare(read, TREM_T)
    assert accuracy(c) == 1 and {h.truth.text for h in c.heads if h.minor == ["tremolo"]} == {"C5", "E5"}


def test_a_tremolo_needs_the_same_heads_and_three_beams():
    two_beams = compare(TREM_T, W + "U: C5,E5:16 up b1\nU: D5:4\nbar\n")  # 16: two beams only
    assert two_beams.heads[0].critical == ["figure"]
    other_heads = compare(TREM_T, W + "U: C5:32 up b1\nL: E3:4\nU: D5:4\nbar\n")  # not the same heads in the unit
    assert accuracy(other_heads) == 0
    hollow_in_grupo = compare(TREM_T, W + "U: C5,E5:2 up b1\nU: D5:4\nbar\n")
    assert hollow_in_grupo.heads[0].critical == []  # nothing differs in the figure
    short = compare(W + "U: C5:8\nbar\n", W + "U: C5:32 up b1\nbar\n")  # a corchea is not hollow
    assert short.heads[0].critical == ["figure"]


# ---------------------------------------------------------------- the ctx line


def test_a_clef_or_an_armadura_of_the_ctx_line_that_differs_makes_the_sample_wrong():
    t = W + "U: C5:4\nbar\n"
    clef = t.replace("L=bass", "L=treble")
    c = compare(t, clef)
    assert c.context_differs and c.context_clef_differs and not c.context_key_differs
    assert accuracy_strict(c) == 1  # as before: the ctx is not an item
    assert (accuracy(c), accuracy_intra(c), accuracy_notas(c)) == (0, 1.0, 1.0)
    assert c.n_critical == 1
    key = t.replace("key=0", "key=1#")
    c = compare(t, key)
    assert c.context_key_differs and not c.context_clef_differs and accuracy(c) == 0
    assert accuracy(compare(t, t)) == 1


def test_the_extra_head_that_is_a_shift_partner_is_not_a_critical_extra():
    c = compare(SPLIT_T, SPLIT_R)
    assert len(c.extra_heads) == 1 and c.extra_heads_critical == []


# ---------------------------------------------------------------- the aggregate


def test_aggregate_has_six_metrics_and_the_counts_of_differences():
    rows = [
        ("s1", "a", "x", compare(B, B)),
        ("s2", "a", "x", compare(B, sub(B, "~G5:8.", "~G5:8"))),  # minor only (a puntillo)
        ("s3", "a", "y", compare(B, sub(B, "U: G5:4 L: E3:4", "U: G5:4"))),  # a head missing
    ]
    g = aggregate(rows)["global"]
    assert g["samples"] == 3
    assert g["accuracy"] == pytest.approx(2 / 3) and g["accuracy (strict)"] == pytest.approx(1 / 3)
    assert g["accuracy (notas)"] == pytest.approx((11 + 11 + 10) / 33)
    assert g["accuracy (notas, place)"] == pytest.approx((11 + 11 + 10) / 33)
    assert (g["critical"], g["minor"]) == (1, 1)
    sub_y = aggregate(rows)["subsections"]["a"]["y"]
    assert sub_y["accuracy"] == 0 and sub_y["critical"] == 1


# ---------------------------------------------------------------- a head in two grupos (section 5.4)

TWO = W + "U: C4:8 dn b2=0/1 =C4:16 up b1=0/2\nbar\n"


def test_the_two_stems_of_a_head_may_be_written_in_either_order():
    swapped = W + "U: C4:16 up b1 =C4:8 dn b2\nbar\n"
    c = compare(TWO, swapped)
    assert c.heads[0].fields == ["grupo"] or c.heads[0].fields == []  # only the grupo (counts) may differ
    assert "figure" not in c.heads[0].fields and "puntillos" not in c.heads[0].fields
    assert (c.heads[0].critical, c.n_critical) == ([], 0) and accuracy(c) == 1


def test_a_wrong_figure_in_one_of_the_two_stems_is_a_figure_difference():
    c = compare(TWO, W + "U: C4:16 up b1 =C4:16 dn b2\nbar\n")
    assert c.heads[0].critical == ["figure"] and accuracy(c) == 0
    c = compare(TWO, W + "U: C4:16 up b1 =C4:8. dn b2\nbar\n")  # the same figures, a puntillo: minor (gate G7)
    assert c.heads[0].critical == [] and "puntillos" in c.heads[0].minor


def test_a_head_with_one_stem_against_two_stems_differs():
    one = W + "U: C4:16 up b1\nbar\n"
    c = compare(one, W + "U: C4:16 up b1 =C4:8 dn b2\nbar\n")  # the read head is held longer (8 against 16)
    assert c.heads[0].critical == ["figure"] and "figure" in c.heads[0].fields


def test_a_key_is_held_for_its_longest_stem():
    # the shorter stem lost, added or changed: the sounding duration (the 8) is the same: minor `stems`
    lost = compare(TWO, W + "U: C4:8 dn b2\nbar\n")
    h = lost.heads[0]
    assert (h.critical, h.minor) == ([], ["stems"]) and "figure" in h.fields  # strict: still a figure difference
    assert accuracy(lost) == 1 and accuracy_strict(lost) == 0 and (lost.n_critical, lost.n_minor) == (0, 2)  # stems, and the grupo unit
    changed = compare(TWO, W + "U: C4:8 dn b2 =C4:32 up b1\nbar\n")
    assert (changed.heads[0].critical, changed.heads[0].minor) == ([], ["stems"])
    added = compare(W + "U: C4:8 dn b2\nbar\n", TWO.replace("b2=0/1 ", "b2 ").replace("b1=0/2", "b1"))
    assert (added.heads[0].critical, added.heads[0].minor) == ([], ["stems"])
    # the longer stem lost: the head sounds for another time: critical
    longer = compare(TWO, W + "U: C4:16 up b1\nbar\n")
    assert longer.heads[0].critical == ["figure"] and accuracy(longer) == 0


def test_the_longest_stem_with_a_puntillo():
    # 4 with a dot (3/8) against 2 (1/2) are different lengths; 4. and 8 + 4. : the longest stem decides
    t = W + "U: C4:4. dn b2 =C4:8 up b1\nbar\n"
    assert compare(t, W + "U: C4:8 up b1 =C4:4. dn b2\nbar\n").n_critical == 0  # order
    c = compare(t, W + "U: C4:4 dn b2 =C4:8 up b1\nbar\n")  # the longest loses its puntillo: minor (gate G7)
    assert c.heads[0].critical == [] and "puntillos" in c.heads[0].minor
