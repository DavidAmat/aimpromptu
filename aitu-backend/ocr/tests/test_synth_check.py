"""The checker of the synthetic crops (aitu_ocr.synth.check): it must catch a label set that does not show the
annotation. Each test breaks one thing of a good sample and expects the check that measures it to fail."""

import copy

import pytest

pytest.importorskip("verovio")

from aitu_ocr.annotation import parse
from aitu_ocr.synth import make
from aitu_ocr.synth.check import check

H = "ann 1\nctx U=treble L=bass key=0\n"
TEXT = (H + "U: #C5:8 up b1 L: C3:4.\nU: D5:16 up b1\nU: E5:16 up b1\nU: F5:16 up b1=2/1\nU: G5:16 up b1=1/2\n"
        "U: A5:16 up b1\nU: B5:16 up b1\nU: C6:4 dn tr L: E3:8\nU: G4:8. dn L: G2:2\nU: A4:16 dn\nbar\n")


@pytest.fixture(scope="module")
def good():
    s = make(TEXT)
    assert s.problems == [], [str(p) for p in s.problems]
    return parse(s.ann), s.labels


def _objs(labels, cls, line=None):
    return [o for o in labels["objects"] if o["cls"] == cls and o["in_truth"]
            and (line is None or (o["ann"] or {}).get("line") == line)]


def _checks(ann, labels) -> set[str]:
    return {p.check for p in check(ann, labels)}


def _shift(o, dx=0.0, dy=0.0):
    o["box"] = [o["box"][0] + dx, o["box"][1] + dy, o["box"][2] + dx, o["box"][3] + dy]
    o["c"] = [o["c"][0] + dx, o["c"][1] + dy]


def test_good_sample_passes(good):
    ann, labels = good
    assert check(ann, labels) == []


def test_head_moved_one_place(good):
    ann, labels = copy.deepcopy(good)
    _shift(_objs(labels, "head_filled", line=4)[0], dy=-12)  # half a staff space: the next line or space
    assert "heads" in _checks(ann, labels)


def test_head_moved_a_tenth_of_a_space_is_still_right(good):
    ann, labels = copy.deepcopy(good)
    _shift(_objs(labels, "head_filled", line=4)[0], dy=2.4)
    assert check(ann, labels) == []


def test_head_missing_or_extra(good):
    ann, labels = copy.deepcopy(good)
    labels["objects"].remove(_objs(labels, "head_filled", line=5)[0])
    assert "heads" in _checks(ann, labels)
    ann, labels = copy.deepcopy(good)
    extra = copy.deepcopy(_objs(labels, "head_filled", line=5)[0])
    _shift(extra, dx=60)
    labels["objects"].append(extra)
    assert "heads" in _checks(ann, labels)


def test_beam_piece_removed(good):
    ann, labels = copy.deepcopy(good)
    beams = _objs(labels, "beam")
    short = min(beams, key=lambda b: b["box"][2] - b["box"][0])  # a secondary piece
    labels["objects"].remove(short)
    assert "grupos" in _checks(ann, labels)


def test_secondary_beam_made_continuous(good):
    """The sub-grupo 3+3 drawn as one continuous secondary línea gruesa must fail."""
    ann, labels = copy.deepcopy(good)
    beams = sorted(_objs(labels, "beam"), key=lambda b: b["box"][1])
    second = [b for b in beams if len(b["units"]) < 7]
    assert len(second) == 2
    a, b = sorted(second, key=lambda b: b["box"][0])
    xs = [p[0] for p in a["poly"]]
    right = max(xs)
    target = max(p[0] for p in b["poly"])
    a["poly"] = [[target if p[0] == right else p[0], p[1]] for p in a["poly"]]
    labels["objects"].remove(b)
    assert "grupos" in _checks(ann, labels)


def test_column_merged(good):
    ann, labels = copy.deepcopy(good)
    # move the heads of line 5 onto the column of line 4
    h4 = _objs(labels, "head_filled", line=4)[0]
    for h in _objs(labels, "head_filled", line=5):
        _shift(h, dx=h4["box"][0] - h["box"][0])
    assert "columns" in _checks(ann, labels)


def test_columns_swapped(good):
    ann, labels = copy.deepcopy(good)
    a = _objs(labels, "head_filled", line=6)[0]
    b = _objs(labels, "head_filled", line=7)[0]
    dx = b["box"][0] - a["box"][0]
    _shift(a, dx=dx)
    _shift(b, dx=-dx)
    assert "columns" in _checks(ann, labels)


def test_accidental_removed_or_changed(good):
    ann, labels = copy.deepcopy(good)
    labels["objects"].remove(_objs(labels, "accid_sharp")[0])
    assert "signs" in _checks(ann, labels)
    ann, labels = copy.deepcopy(good)
    _objs(labels, "accid_sharp")[0]["cls"] = "accid_flat"
    assert "signs" in _checks(ann, labels)


def test_puntillo_removed(good):
    ann, labels = copy.deepcopy(good)
    labels["objects"].remove(_objs(labels, "dot", line=11)[0])
    assert "signs" in _checks(ann, labels)


def test_flag_count_wrong(good):
    ann, labels = copy.deepcopy(good)
    f = _objs(labels, "flag", line=12)[0]
    f["count"] = 1
    assert "signs" in _checks(ann, labels)


def test_stem_side_wrong(good):
    ann, labels = copy.deepcopy(good)
    ann.columns[0].parts["U"][0].stem = "dn"
    assert "grupos" in _checks(ann, labels)


def test_bar_line_kind_and_trill(good):
    ann, labels = copy.deepcopy(good)
    for o in _objs(labels, "barline"):
        o["kind"] = "double"
    assert "signs" in _checks(ann, labels)
    ann, labels = copy.deepcopy(good)
    labels["objects"].remove(_objs(labels, "trill_tr")[0])
    assert "signs" in _checks(ann, labels)


def test_object_in_truth_with_no_item(good):
    ann, labels = copy.deepcopy(good)
    extra = copy.deepcopy(_objs(labels, "accid_sharp")[0])
    _shift(extra, dx=200, dy=200)
    labels["objects"].append(extra)
    assert _checks(ann, labels) & {"signs", "extra"}


def test_clutter_in_truth(good):
    ann, labels = copy.deepcopy(good)
    labels["objects"].append({"cls": "dynamic", "box": [1, 1, 5, 5], "c": [3, 3], "small": False,
                              "ann": {"line": 3}, "in_truth": True})
    assert "clutter" in _checks(ann, labels)


def test_annotation_with_another_place_fails(good):
    """The same picture checked against an annotation with one head a step higher."""
    _, labels = good
    ann = parse(TEXT.replace("U: E5:16 up b1", "U: F5:16 up b1"))
    assert "heads" in _checks(ann, labels)


def test_head_on_no_staff_is_a_problem_not_a_crash():
    # every U head of example 04 moved far below the grand staff: heads lie on no pentagrama (once a TypeError)
    text = (H.replace("key=0", "key=1#") + "clef U treble\nclef L bass\nkey 1#\n"
            "U: C3:2. up sm E2:2 dn sm L: E2,E3:2. up sm\nU: E2:4 dn sm\nbar\n"
            "U: ~C3,F3:2. up sm ~E2:4 dn sm L: A2:2. up sm\nL: F3:4 up sm\nU: A2:4 dn sm\nbar\n")
    s = make(text)
    assert s.problems and {p.check for p in s.problems} >= {"heads", "columns"}
    assert any("None" in p.message or "pentagrama" in str(p) for p in s.problems)


@pytest.fixture(scope="module")
def gancho():
    from aitu_ocr.synth import compose
    text = (H + "U: F4:16 dn b1 L: G2,B2:2 up\nU: A4:16 dn b1\nU: B4:16 dn b1\nU: E5:16 dn b1\nbar\n")
    s = make(text, clutter=compose.extras(text.replace("F4:16 dn b1", "F4:16 dn b1 @gancho"))["clutter"])
    assert s.problems == [], [str(p) for p in s.problems]
    assert any(o.get("ignored") for o in s.labels["objects"])
    return parse(s.ann), s.labels


def test_ignored_second_stem_and_flag_are_accepted(gancho):
    ann, labels = gancho
    assert check(ann, labels) == []


def test_ignored_object_is_accepted_only_in_that_case(gancho):
    for mutate_ in ("in_truth", "wrong_class", "same_side", "no_stem", "no_unit"):
        ann, labels = copy.deepcopy(gancho)
        ig = [o for o in labels["objects"] if o.get("ignored")]
        st = next(o for o in ig if o["cls"] == "stem")
        fl = next(o for o in ig if o["cls"] == "flag")
        if mutate_ == "in_truth":
            st["in_truth"] = True
        elif mutate_ == "wrong_class":
            st["cls"] = "beam"
        elif mutate_ == "same_side":
            st["dir"] = "dn"
        elif mutate_ == "no_stem":
            labels["objects"].remove(st)
        else:
            st["ann"] = {"line": 99, "part": "U", "unit": 0}
        assert check(ann, labels), mutate_


# ---- the silencios of a column of silencios (`rest`, format section 7) are in truth and are checked

REST_TEXT = H + "U: C5:8 up L: C3:8 up\nrest 8\nU: E5:8 up L: E3:8 up\nbar\n"


@pytest.fixture(scope="module")
def good_rest():
    s = make(REST_TEXT)
    assert s.problems == [], [str(p) for p in s.problems]
    return parse(s.ann), s.labels


def test_rest_column_passes(good_rest):
    ann, labels = good_rest
    assert check(ann, labels) == []


def test_rest_column_without_its_silencio_fails(good_rest):
    ann, labels = copy.deepcopy(good_rest[0]), copy.deepcopy(good_rest[1])
    labels["objects"] = [o for o in labels["objects"] if not (o["cls"] == "rest" and o["in_truth"])]
    assert "signs" in _checks(ann, labels)


def test_rest_column_silencio_on_a_head_fails(good_rest):
    ann, labels = copy.deepcopy(good_rest[0]), copy.deepcopy(good_rest[1])
    head = _objs(labels, "head_filled", 3)[0]
    for o in _objs(labels, "rest", 4):
        _shift(o, dx=head["c"][0] - o["c"][0])
    assert "signs" in _checks(ann, labels)


def test_rest_column_silencio_after_the_next_column_fails(good_rest):
    ann, labels = copy.deepcopy(good_rest[0]), copy.deepcopy(good_rest[1])
    for o in _objs(labels, "rest", 4):
        _shift(o, dx=200)
    assert "signs" in _checks(ann, labels)


def test_a_silencio_not_of_a_rest_column_in_truth_is_clutter(good_rest):
    ann, labels = copy.deepcopy(good_rest[0]), copy.deepcopy(good_rest[1])
    o = copy.deepcopy(_objs(labels, "rest", 4)[0])
    o["ann"] = None
    o.pop("role", None)
    labels["objects"].append(o)  # in truth with no line, no role: clutter in truth
    assert "clutter" in _checks(ann, labels)


def test_clutter_silencio_over_a_rest_column_fails(good_rest):
    ann, labels = copy.deepcopy(good_rest[0]), copy.deepcopy(good_rest[1])
    o = copy.deepcopy(_objs(labels, "rest", 4)[0])
    o["ann"] = None
    o["in_truth"] = False
    labels["objects"].append(o)
    assert "signs" in _checks(ann, labels)
