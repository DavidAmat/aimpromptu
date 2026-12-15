"""The truth checker, diff and merge (09 task 3.1) on small drawn examples; no PDF and no segmentation cache."""

import copy

import pytest

from lab.skeleton import truth as T

# a 6-page book: 1 title, 2 contents, 3-5 music (3, 4 and 3 líneas), 6 blank
LINES = {1: 0, 2: 0, 3: 3, 4: 4, 5: 3, 6: 0}


def base():
    return {
        "pdf": "X/book.pdf", "pdf_id": "x__book", "pages": 6, "split": "dev",
        "page_kinds": {"1": "title", "2": "contents", "3": "music", "4": "music", "5": "music", "6": "blank"},
        "works": [
            {"start": {"page": 3, "linea": 1}, "end": {"page": 4, "linea": 1}, "heading": "NOCTURNE / Op. 9 No. 2 / F. CHOPIN",
             "tempo": "Andante", "printed": {"title": "NOCTURNE", "opus": "Op. 9", "number": "No. 2", "composer": "F. CHOPIN",
                                             "other": []}, "group": None, "parts": [], "uncertain": False, "note": ""},
            {"start": {"page": 4, "linea": 2}, "end": {"page": 5, "linea": 3}, "heading": "Sonatina",
             "printed": {"title": "Sonatina", "other": []}, "group": None,
             "parts": [{"start": {"page": 4, "linea": 4}, "kind": "movement", "heading": "II. Adagio"}],
             "uncertain": False, "note": ""},
        ],
        "labelers": ["readerA"],
    }


def errs(t, lines=LINES):
    return T.check(t, lines)[0]


def test_good_example_passes():
    e, w = T.check(base(), LINES)
    assert e == [] and w == []


def test_overlap():
    t = base()
    t["works"][1]["start"] = {"page": 4, "linea": 1}
    assert any("overlap" in x or "is in 2 works" in x for x in errs(t))


def test_gap_a_music_linea_in_no_work():
    t = base()
    t["works"][0]["end"] = {"page": 3, "linea": 3}  # (4, 1) is left out
    assert any("(4, 1) of a music page is in no work" in x for x in errs(t))


def test_last_linea_must_be_covered():
    t = base()
    t["works"][1]["end"] = {"page": 5, "linea": 2}
    assert any("(5, 3)" in x and "no work" in x for x in errs(t))


def test_starts_in_order():
    t = base()
    t["works"].reverse()
    assert any("not after the start" in x for x in errs(t))


def test_linea_must_exist():
    t = base()
    t["works"][1]["end"] = {"page": 5, "linea": 9}
    assert any("does not exist" in x for x in errs(t))
    t = base()
    t["works"][0]["start"] = {"page": 3, "linea": 0}
    assert any("does not exist" in x for x in errs(t))


def test_page_without_segmentation():
    assert any("no cached segmentation" in x for x in errs(base(), {1: 0, 3: 3, 4: 4, 5: 3}))


def test_printed_must_be_substring_of_heading():
    t = base()
    t["works"][0]["printed"]["opus"] = "Op. 10"
    assert any("printed.opus" in x for x in errs(t))
    t = base()
    t["works"][0]["printed"]["other"] = ["Dedicated to X"]
    assert any("printed.other" in x for x in errs(t))


def test_page_kinds_cover_every_page():
    t = base()
    del t["page_kinds"]["6"]
    assert any("page 6 missing" in x for x in errs(t))
    t = base()
    t["page_kinds"]["6"] = "cover"
    assert any("'cover'" in x for x in errs(t))


def test_non_music_page_holds_no_linea_of_a_work():
    t = base()
    t["page_kinds"]["4"] = "text"
    e = errs(t)
    assert any("kind 'text'" in x for x in e)
    lines = dict(LINES)
    lines[2] = 2  # a contents page with false staffs, inside nothing: fine
    assert errs(base(), lines) == []
    t = base()
    t["works"][0]["start"] = {"page": 2, "linea": 1}
    assert any("starts on page 2 of kind 'contents'" in x for x in errs(t, lines))


def test_part_rules():
    t = base()
    t["works"][1]["parts"][0]["start"] = {"page": 3, "linea": 1}
    assert any("outside the work" in x for x in errs(t))
    t = base()
    t["works"][1]["parts"][0]["kind"] = "section"
    assert any("kind 'section'" in x for x in errs(t))


def test_piece_part_kind_is_allowed():
    """Rule 16: the pieces of a set (Roman-numbered under one set heading) are parts of kind 'piece'."""
    t = base()
    t["works"][1]["parts"][0]["kind"] = "piece"
    assert errs(t) == []


def test_tempo_inside_heading_is_a_warning():
    t = base()
    t["works"][0]["heading"] += " / Andante"
    assert any("tempo" in x for x in T.check(t, LINES)[1])


def test_norm():
    assert T.norm("Op. 9 / No. 2") == T.norm("OP.9 No.2")
    assert T.norm("Étude") != T.norm("Etude")


def two_readers():
    a, b = base(), base()
    b["labelers"] = ["readerB"]
    return a, b


def test_diff_equal_files():
    a, b = two_readers()
    assert T.diff(a, b)["n"] == 0


def test_diff_heading_text_after_normalisation():
    a, b = two_readers()
    b["works"][0]["heading"] = "Nocturne / OP. 9 NO. 2 / F. Chopin"  # same text, other case and spacing: not a disagreement
    assert T.diff(a, b)["n"] == 0
    b["works"][0]["heading"] = "NOCTURNE / Op. 9 No. 3 / F. CHOPIN"
    d = T.diff(a, b)
    assert [i["type"] for i in d["items"]] == ["heading"]


def test_diff_start_in_one_only_and_different_linea():
    a, b = two_readers()
    b["works"].append({"start": {"page": 5, "linea": 2}, "end": {"page": 5, "linea": 3}, "heading": "Trio", "printed": {}, "parts": []})
    b["works"][1]["end"] = {"page": 5, "linea": 1}
    d = T.diff(a, b)
    assert [i["type"] for i in d["items"]] == ["start_only_b"]
    a, b = two_readers()
    b["works"][1]["start"] = {"page": 4, "linea": 3}
    d = T.diff(a, b)
    assert [i["type"] for i in d["items"]] == ["start_linea"]
    assert d["items"][0]["a"]["linea"] == 2 and d["items"][0]["b"]["linea"] == 3


def test_diff_parts_and_page_kinds():
    a, b = two_readers()
    b["works"][1]["parts"] = []
    b["page_kinds"]["2"] = "text"
    types = sorted(i["type"] for i in T.diff(a, b)["items"])
    assert types == ["page_kind", "part_only_a"]
    a, b = two_readers()
    b["works"][1]["parts"][0]["heading"] = "II. Allegro"
    assert [i["type"] for i in T.diff(a, b)["items"]] == ["part_heading"]


def test_diff_text_runs():
    a, b = two_readers()
    b["works"][0]["heading"] = "X"
    assert "heading" in T.diff_text(T.diff(a, b))


def test_merge_takes_the_judge_decision():
    a, b = two_readers()
    b["works"][1]["start"] = {"page": 4, "linea": 3}
    b["works"][0]["end"] = {"page": 4, "linea": 2}
    b["works"][1]["parts"] = []
    b["works"][0]["heading"] = "Nocturne Op. 9 No. 2"
    d = T.diff(a, b)
    # the part belongs to the work that B moved, so it is no disagreement of a matched work
    judge = {"judge": "J", "decisions": {i["id"]: ("B" if i["type"] == "start_linea" else "A") for i in d["items"]}}
    m = T.merge(a, b, judge, LINES)
    assert m["labelers"] == ["readerA", "readerB", "J"]
    assert [w["start"]["linea"] for w in m["works"]] == [1, 3]
    assert m["works"][0]["end"] == {"page": 4, "linea": 2}  # ends are rebuilt from the starts
    assert T.check(m, LINES)[0] == []


def test_merge_needs_every_decision():
    a, b = two_readers()
    b["page_kinds"]["6"] = "text"
    with pytest.raises(ValueError):
        T.merge(a, b, {"judge": "J", "decisions": {}}, LINES)


def test_merge_drops_a_start_the_judge_refuses():
    a, b = two_readers()
    b2 = copy.deepcopy(b)
    b2["works"].append({"start": {"page": 5, "linea": 2}, "end": {"page": 5, "linea": 3}, "heading": "Trio", "printed": {}, "parts": []})
    d = T.diff(a, b2)
    assert [i["type"] for i in d["items"]] == ["start_only_b"]
    m = T.merge(a, b2, {"judge": "J", "decisions": {d["items"][0]["id"]: "neither"}}, LINES)
    assert len(m["works"]) == 2
    m = T.merge(a, b2, {"judge": "J", "decisions": {d["items"][0]["id"]: "B"}}, LINES)
    assert len(m["works"]) == 3 and m["works"][1]["end"] == {"page": 5, "linea": 1}
    assert T.check(m, LINES)[0] == []
