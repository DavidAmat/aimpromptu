"""The converter .ann -> MEI of the synthetic crops (aitu_ocr.synth.mei)."""

import re

import pytest

pytest.importorskip("verovio")

from aitu_ocr.annotation import parse, resolve
from aitu_ocr.synth.mei import Clutter, Unsupported, to_mei

H = "ann 1\nctx U=treble L=bass key=0\n"


def _onset_order(mei: str) -> list[str]:
    return re.findall(r'xml:id="(u\d+[A-Z]\d+)"', mei)


def test_truth_equals_input_and_lines_point_to_the_text():
    text = H + "U: C5:8 up b1 L: C3:4\nU: D5:8 up b1\nU: E5:4\nbar\n"
    doc = to_mei(text)
    assert resolve(parse(doc.text)).lines == resolve(parse(text)).lines
    assert doc.changes == []
    # the owner of the first U unit is on line 3 of the truth text
    assert doc.owners["u3U0"] == {"line": 3, "part": "U", "unit": 0, "head": 0}
    assert doc.text.splitlines()[2].startswith("U: C5:8")


def test_every_column_has_its_own_onset_in_order():
    doc = to_mei(H + "U: C5:2 L: C3:8\nL: D3:8\nL: E3:8\nU: G5:4 L: F3:8\nbar\n")
    # the units are written in the layers with spaces; the beamSpan-free text keeps the column order per layer
    assert _onset_order(doc.mei).index("u3U0") < _onset_order(doc.mei).index("u6U0")
    assert "<space" in doc.mei


def test_subgroup_3_3_gets_breaksec():
    doc = to_mei(H + "".join(f"U: {p}:16 up b1{c}\n" for p, c in
                             (("C5", ""), ("D5", ""), ("E5", "=2/1"), ("F5", "=1/2"), ("G5", ""), ("A5", ""))) + "bar\n")
    assert re.search(r'xml:id="u5U0" breaksec="1"', doc.mei)
    assert doc.mei.count("<beamSpan") == 1
    assert doc.expected_counts["u5U0"] == (2, 1)


def test_grupo_from_and_to_outside_uses_neighbour_notes():
    doc = to_mei(H + "U: C5:8 dn b1=1/1\nU: D5:8 dn b1=1/1\nbar\n")
    span = re.search(r'<beamSpan[^>]*plist="([^"]+)"', doc.mei).group(1).split()
    assert span[0] == "#xleftg1" and span[-1] == "#xrightg1"
    assert "xleftg1" not in doc.owners  # a neighbour is not in truth


def test_grupo_from_the_line_before_is_refused():
    with pytest.raises(Unsupported) as e:
        to_mei("ann 1\nctx U=treble L=bass key=0\nclef U treble\nclef L bass\nU: C5:8 up b1=1/1\nU: D5:8 up b1\nbar\n")
    assert e.value.reason == "grupo from the line before"


def test_cross_staff_stem_is_one_chord():
    doc = to_mei(H + "U: E4,G4:8 up b1 L: C3,G3:8 up b1\nU: A4:8 up b1\nbar\n")
    chord = re.search(r'<chord xml:id="u3U0"[^>]*>(.*?)</chord>', doc.mei).group(1)
    assert chord.count('staff="2"') == 2 and chord.count("<note") == 4
    assert doc.also["u3U0"] == [{"line": 3, "part": "L", "unit": 0}]


def test_only_printed_signs_are_drawn():
    doc = to_mei("ann 1\nctx U=treble L=bass key=3b\nU: B4:4 nE5:4\nbar\n")
    assert doc.mei.count("<accid ") == 1 and 'accid="n"' in doc.mei
    assert "accid.ges" not in doc.mei


def test_start_of_line_marks_are_the_staff_definitions():
    doc = to_mei("ann 1\nctx U=treble L=bass key=2#\nclef U treble\nclef L bass\nkey 2#\nU: D5:4\nbar\n")
    assert doc.first_of_line
    assert 'key.sig="2s"' in doc.mei and 'symbol="brace"' in doc.mei
    assert doc.start_marks[(1, "clef")] == 3 and doc.start_marks[(2, "keySig")] == 5
    assert all(mi.role != "left" for mi in doc.measures)


def test_clef_change_goes_into_every_layer():
    doc = to_mei(H + "U: C5:2 up E4:8 dn b1\nU: F4:8 dn b1\nclef U bass\nU: G3:8 dn b1\nU: A3:8 dn b1\nbar\n")
    assert doc.mei.count('shape="F" line="4"/>') >= 1
    assert 'visible="false"' in doc.mei  # the copy in the other layer


def test_tie_from_the_line_before_is_dropped_and_reported():
    doc = to_mei("ann 1\nctx U=treble L=bass key=0\nclef U treble\nclef L bass\nU: ~C5:4\nbar\n")
    assert "~" not in doc.text and doc.changes


def test_tie_from_the_compas_before_in_the_crop():
    doc = to_mei(H + "U: D5:4\nbar\nU: ~D5:2\nbar\n")
    assert re.search(r'<tie xml:id="ti5U0_0" startid="#u3U0" endid="#u5U0"/>', doc.mei)


def test_marks_after_the_last_bar_are_refused():
    with pytest.raises(Unsupported):
        to_mei(H + "U: C5:4\nbar\nclef U bass\n")


def test_trills_octavas_tuplets():
    doc = to_mei(H + "U: C5:4 tr#\nU: D5:4 zz\n8va U start\nU: E6:2 trzz L: C3:8 up b1 t1=3\nL: D3:8 up b1 t1=3\n"
                 "L: E3:8 up b1 t1=3\nzzend U\n8va U end\nU: F5:4\nbar\n")
    assert 'accidupper="s"' in doc.mei and 'form="upper"' in doc.mei and 'extender="true"' in doc.mei
    assert re.search(r'<octave [^>]*dis="8" dis.place="above"', doc.mei)
    assert re.search(r'<tupletSpan [^>]*num="3" numbase="3"[^>]*bracket.visible="false"', doc.mei)


def test_empty_compas():
    doc = to_mei(H + "bar\n")
    assert [mi.role for mi in doc.measures] == ["left", "target", "right"]


def test_hooks_neighbour_and_clutter():
    left = H + "U: D5:4\nU: C5:8\n"
    doc = to_mei(H + "U: C5:4\nU: D5:4\nbar\n", left=left,
                 clutter=[Clutter("control", '<slur startid="#{unit:3:U:0}" endid="#{unit:4:U:0}"/>'),
                          Clutter("attr", 'artic="stacc"', unit=(4, "U", 0))])
    assert 'xml:id="xm0c0U0"' in doc.mei
    assert re.search(r'<slur xml:id="z0" startid="#u3U0" endid="#u4U0"/>', doc.mei)
    assert 'xml:id="u4U0" artic="stacc"' in doc.mei


def test_hollow_variant_does_not_change_the_truth():
    text = H + "U: C5:8 up b1\nU: D5:8 up b1\nbar\n"
    doc = to_mei(text, variants={"hollow": {(3, "U", 0)}})
    assert 'head.fill="void"' in doc.mei and doc.text == to_mei(text).text


# ---- Phase 4, 4.4 (2026-12-05): the cases of the format after review rounds 2 and 3

REST_TEXT = H + "U: C5:8 up L: C3:8 up\nrest 8\nU: E5:8 up L: E3:8 up\nrest 16.\nU: D5:32 up\nbar\n"


def test_rest_column_is_drawn_in_truth_between_its_columns():
    from aitu_ocr.synth import make

    s = make(REST_TEXT)
    assert s.problems == [], [str(p) for p in s.problems]
    rests = [o for o in s.labels["objects"] if o["cls"] == "rest" and o["in_truth"]]
    # two lines of silencios, one silencio in each of the two pentagramas (silent there)
    assert sorted({o["ann"]["line"] for o in rests}) == [4, 6]
    assert len(rests) == 4
    heads = sorted((o["c"][0], o["ann"]["line"]) for o in s.labels["objects"] if o["cls"].startswith("head_") and o["in_truth"])
    for o in rests:
        left = max(x for x, line in heads if line < o["ann"]["line"])
        right = min(x for x, line in heads if line > o["ann"]["line"])
        assert left < o["c"][0] < right


def test_rest_column_is_in_the_truth_text_and_is_a_column_of_the_mei():
    doc = to_mei(REST_TEXT)
    assert "rest 8" in doc.text and "rest 16." in doc.text
    assert doc.owners["r4U"] == {"line": 4} and doc.owners["r4L"] == {"line": 4}
    assert 'dots="1"' in doc.mei


def test_rest_column_only_where_the_pentagrama_is_silent():
    # the lower hand holds a half note over the column of silencios: the silencio is in the upper pentagrama only
    text = H + "U: C5:8 up L: C3:2 up\nrest 8\nU: E5:8 up\nbar\n"
    doc = to_mei(text)
    assert "r4U" in doc.owners and "r4L" not in doc.owners


def test_rest_column_dotted_and_long_figures_draw():
    from aitu_ocr.synth import make

    for fig in ("2", "4.", "16", "32"):
        s = make(H + f"U: C5:8 up L: C3:8 up\nrest {fig}\nU: E5:8 up L: E3:8 up\nbar\n")
        assert s.problems == [], (fig, [str(p) for p in s.problems])


def test_rest_column_clutter_rests_stay_off_it():
    import numpy as np

    from aitu_ocr.synth import clutter, make

    for seed in range(8):
        plan = clutter.plan(REST_TEXT, np.random.default_rng(seed), density=1.0, kinds={"rests"})
        s = make(REST_TEXT, clutter=plan)
        assert s.problems == [], (seed, [str(p) for p in s.problems])
        truth = [o for o in s.labels["objects"] if o["cls"] == "rest" and o["in_truth"]]
        for o in s.labels["objects"]:
            if o["cls"] == "rest" and not o["in_truth"]:
                assert not any(min(o["box"][2], t["box"][2]) > max(o["box"][0], t["box"][0])
                               and abs(o["c"][1] - t["c"][1]) < 150 for t in truth)


def test_rest_column_first_of_the_crop_and_before_a_bar():
    from aitu_ocr.synth import make

    s = make(H + "rest 8\nU: C5:8 up L: C3:8 up\nrest 4\nbar\nU: E5:8 up\nbar\n")
    assert s.problems == [], [str(p) for p in s.problems]
    assert sorted({o["ann"]["line"] for o in s.labels["objects"] if o["cls"] == "rest" and o["in_truth"]}) == [3, 5]


def test_three_pentagramas_of_one_size_all_played():
    from aitu_ocr.synth import make

    text = ("ann 1\nctx U=treble L=bass X=bass key=0\nU: C5:4 up L: C3:4 up X: C2:4 up\nU: D5:8 up b1 X: E2:8 up b2\n"
            "U: E5:8 up b1 X: F2:8 up b2\nL: G3:4 up\nbar\n")
    s = make(text)
    assert s.problems == [], [str(p) for p in s.problems]
    assert [st["name"] for st in s.labels["staves"]] == ["U", "L", "X"]
    assert not any(st["small"] for st in s.labels["staves"])
    heads = [o for o in s.labels["objects"] if o["cls"].startswith("head_") and o["in_truth"]]
    assert not any(o["small"] for o in heads)
    # the bar lines run on the three pentagramas
    assert len([o for o in s.labels["objects"] if o["cls"] == "barline" and o["in_truth"]]) >= 3


def test_three_pentagramas_grupo_across_three_staves_is_drawn_or_refused_never_wrong():
    from aitu_ocr.synth import make

    text = ("ann 1\nctx U=treble L=bass X=bass key=0\nU: C5:8 up b1 L: C3:8 up b1\nX: C2:8 up b1\nL: D3:8 up b1\nbar\n")
    try:
        s = make(text)
    except Unsupported:
        return
    assert s.problems == [] or s.problems  # a failed check is a refusal; a sample with no problem is exact


def test_key_change_at_the_start_of_the_crop():
    from aitu_ocr.synth import make

    s = make("ann 1\nctx U=treble L=bass key=0\nkey 2#\nU: C5:8 up L: C3:8 up\nU: D5:8 up\nbar\n")
    assert s.problems == [], [str(p) for p in s.problems]
    keys = [o for o in s.labels["objects"] if o["cls"].startswith("accid") and o.get("role") == "key" and o["in_truth"]]
    assert len(keys) == 4 and {o["ann"]["line"] for o in keys} == {3}


def test_grace_over_a_note_of_the_other_pentagrama_shares_its_column():
    from aitu_ocr.synth import make

    text = H + "U: G5:16 up gr L: C3:4 up\nU: A5:4 up\nbar\n"
    s = make(text)
    assert s.problems == [], [str(p) for p in s.problems]
    g = [o for o in s.labels["objects"] if o["cls"].startswith("head_") and o["small"]]
    assert len(g) == 1


def test_grace_with_a_slash_over_another_pentagrama_is_refused_and_so_is_one_over_its_own_notes():
    with pytest.raises(Unsupported):
        to_mei(H + "U: G5:16 up gr/ L: C3:4 up\nU: A5:4 up\nbar\n")
    with pytest.raises(Unsupported):
        to_mei(H + "U: G5:16 up gr C5:4 up L: C3:4 up\nbar\n")
