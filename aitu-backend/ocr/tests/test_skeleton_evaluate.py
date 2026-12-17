"""The evaluation of skeleton files against truth files (09 task 3.4) on drawn examples: no PDF, no corpus."""

from lab.skeleton import evaluate as E

TRUTH = {
    "page_kinds": {"1": "title", "2": "music", "3": "music", "4": "contents", "5": "music"},
    "works": [
        {"start": {"page": 2, "linea": 1}, "end": {"page": 3, "linea": 4},
         "parts": [{"start": {"page": 2, "linea": 1}, "kind": "movement"}, {"start": {"page": 2, "linea": 4}, "kind": "movement"},
                   {"start": {"page": 3, "linea": 2}, "kind": "variation"}]},
        {"start": {"page": 5, "linea": 1}, "end": {"page": 5, "linea": 6}, "parts": []},
    ],
}


def test_match_is_one_to_one_and_nearest_first():
    assert E.match_starts([(2, 1), (2, 2)], [(2, 2)], 1) == [((2, 2), (2, 2))]
    assert E.match_starts([(2, 1)], [(2, 2)], 0) == []
    assert E.match_starts([(3, 1)], [(2, 1)], 1) == []  # a different page never matches


def test_a_perfect_split_scores_one():
    s = E.score_book("x", [(2, 1), (5, 1)], [(2, 4), (3, 2)], {1: "title", 2: "music", 3: "music", 4: "contents", 5: "music"}, TRUTH)
    assert s.prf() == (1.0, 1.0) and s.false_splits == [] and s.missed == []
    # the part at the work's own start (2, 1) is not counted: it is the work
    assert (s.part_truth, s.part_tp) == (2, 2)
    assert s.kinds_ok == s.kinds_total == 5


def test_false_split_missed_and_off_by_one():
    s = E.score_book("x", [(2, 1), (3, 3), (5, 2)], [], {1: "title", 2: "music", 3: "music", 4: "music", 5: "music"}, TRUTH)
    assert s.tp == 1 and s.tp1 == 2 and s.false_splits == [(3, 3), (5, 2)] and s.missed == [(5, 1)]
    assert s.kinds_ok == 4 and s.music_ok == 4  # the contents page taken as music is wrong
    t = E.total([s])
    assert abs(t["work_precision"] - 1 / 3) < 1e-9 and abs(t["work_recall"] - 0.5) < 1e-9
    assert t["work_precision_pm1"] == 2 / 3 and t["work_recall_pm1"] == 1.0


def test_one_work_rate():
    assert E.one_work_rate([1, 1, 2, 1]) == 0.75
    assert E.one_work_rate([]) == 1.0


def test_truth_text_reader_gives_the_heading_to_the_first_box_of_the_true_start_only():
    from aitu_backend.skeleton.split import BoxRef

    t = {"works": [{"start": {"page": 2, "linea": 1}, "heading": "NOCTURNE / Op. 9",
                    "parts": [{"start": {"page": 2, "linea": 4}, "heading": "II. Adagio"}]}]}
    r = E.TruthTextReader(t)
    boxes = [BoxRef("x", 2, 1, [0, 0, 1, 1], "gap"), BoxRef("x", 2, 1, [0, 2, 1, 3], "ink"), BoxRef("x", 2, 2, [0, 0, 1, 1], "gap"),
             BoxRef("x", 2, 4, [0, 0, 1, 1], "gap"), BoxRef("x", 2, 0, [0, 0, 1, 1], "page")]
    assert r.read(boxes) == ["NOCTURNE / Op. 9", "", "", "II. Adagio", ""]


def test_a_blind_book_is_refused_everywhere_unless_asked_by_name(tmp_path, monkeypatch):
    """No truth, no signals, no OCR, no listing of a blind book from the dev tools; only --split blind opens it."""
    import json

    import pytest

    books = {"books": [{"pdf_id": "a__dev", "pdf": "A/dev.pdf", "split": "dev"}, {"pdf_id": "b__old", "pdf": "B/old.pdf", "split": "heldout"},
                       {"pdf_id": "c__old2", "pdf": "C/old2.pdf", "split": "dev", "was_heldout": True},
                       {"pdf_id": "z__blind", "pdf": "Z/blind.pdf", "split": "blind"}]}
    (tmp_path / "books.json").write_text(json.dumps(books))
    monkeypatch.setattr(E, "DATASET", tmp_path)
    assert [b["pdf_id"] for b in E.dev_books()] == ["a__dev", "b__old", "c__old2"]  # the former held-out books are dev; blind never
    assert [b["pdf_id"] for b in E.all_books("heldout")] == ["b__old", "c__old2"]
    assert [b["pdf_id"] for b in E.all_books("blind")] == ["z__blind"]
    assert E.is_former_heldout("c__old2") and not E.is_former_heldout("a__dev")
    for split in ("dev", "heldout"):
        with pytest.raises(ValueError, match="blind"):
            E.load_truth("z__blind", split)
    with pytest.raises(ValueError, match="blind"):
        E.load_signals("z__blind")
    with pytest.raises(ValueError, match="blind"):
        E.ocr_reader("z__blind")
    E.refuse_blind("a__dev")  # a dev book passes


def _sk(works, kinds=None):
    return {"pdf_id": "x", "page_kinds": kinds or {"1": "title", "2": "music", "3": "music", "4": "contents", "5": "music"},
            "works": works, "timing_s": {"total": 1.5}}


def _w(page, linea, printed=None, evidence=(), review=False, group=None, parts=()):
    pr = {"title": None, "subtitle": None, "opus": None, "number": None, "key": None, "composer": None, "other": []}
    pr.update(printed or {})
    return {"start": {"page": page, "linea": linea}, "printed": pr, "evidence": [dict(e) for e in evidence], "review": review,
            "group": group, "parts": [{"start": {"page": p, "linea": ln}} for p, ln in parts]}


STRUTH = {"pdf_id": "x", "page_kinds": TRUTH["page_kinds"], "works": [
    {**TRUTH["works"][0], "printed": {"title": "NOCTURNE", "opus": "Op. 9", "number": "No. 2", "other": []}, "group": None},
    {**TRUTH["works"][1], "printed": {"title": "Étude", "opus": "Op. 10", "number": "1", "other": ["A Liszt"]}, "group": "Études"}]}
BOX = {"box": [0, 0, 1, 1]}


def test_score_skeleton_fields_evidence_and_review():
    sk = _sk([_w(2, 1, {"title": "Nocturne.", "opus": "Op 9", "number": "2"},
                 [{"field": "title", **BOX}, {"field": "opus", **BOX}, {"field": "number", **BOX}], parts=[(2, 4), (3, 2)]),
              _w(5, 1, {"title": "ETUDE", "opus": "Op. 11", "number": "1", "other": ["A Liszt"]}, [{"field": "title", **BOX}],
                 review=True, group="ETUDES")])
    r = E.score_skeleton(sk, STRUTH)
    assert r["n"] == 2 and r["book"].prf() == (1.0, 1.0) and (r["book"].part_truth, r["book"].part_tp) == (2, 2)
    assert r["ok_title"] == 2 and r["ok_opus"] == 1 and r["ok_number"] == 2 and r["ok_other"] == 2 and r["ok_group"] == 2
    assert r["review"] == 1 and r["pred"] == 2
    # saved fields: work 1 title, opus, number (3, all with evidence); work 2 title, opus, number, other, group (5, title only)
    assert (r["ev_fields"], r["ev_with"]) == (8, 4)
    assert ("opus", (5, 1), "Op. 10", "Op. 11") in r["bad"]


def test_score_skeleton_false_split_title_mismatch_and_a_box_less_evidence():
    sk = _sk([_w(2, 1, {"title": "NOKTURNE"}, [{"field": "title", "box": None}]), _w(3, 3, {"title": "X"}, [{"field": "title", **BOX}])])
    r = E.score_skeleton(sk, STRUTH)
    assert r["book"].false_splits == [(3, 3)] and r["book"].missed == [(5, 1)]
    assert r["title_mismatch"] == [((2, 1), "NOCTURNE", "NOKTURNE")] and r["ok_title"] == 0
    assert (r["ev_fields"], r["ev_with"]) == (2, 1)  # the evidence without a box does not count; the false split's field is counted


def test_format_score_has_the_overall_line():
    sk = _sk([_w(2, 1, {"title": "NOCTURNE"}, [{"field": "title", **BOX}]), _w(5, 1)])
    txt = E.format_score([E.score_skeleton(sk, STRUTH)])
    assert "ALL" in txt and "1.000" in txt


def test_parts_with_the_right_parent_and_the_e2e_count():
    # truth: work (2,1) holds parts (2,4), (3,2); work (5,1) none. The skeleton finds (2,4) under the right work and (3,2) under a
    # wrong one (a false split at (3,1) takes it), and one invented part.
    sk = _sk([_w(2, 1, {"title": "NOCTURNE"}, parts=[(2, 4)]), _w(3, 1, parts=[(3, 2), (3, 5)]), _w(5, 1, {"title": "Etude"})])
    r = E.score_skeleton(sk, STRUTH)
    assert (r["pp_true"], r["pp_pred"], r["pp_tp"], r["pp_tp_parent"]) == (2, 3, 2, 1)
    assert r["e2e"] == 2 and r["book"].false_splits == [(3, 1)]


def test_review_flags_count_flagged_errors():
    sk = _sk([_w(2, 1, {"title": "WRONG"}, review=True), _w(3, 3, review=True), _w(4, 2, review=False)])
    r = E.score_skeleton(sk, STRUTH)
    # false splits (3,3) flagged, (4,2) not; the missed work (5,1) falls in the unflagged work (4,2); the wrong title is flagged
    assert (r["false_flagged"], r["missed_flagged"], r["title_flagged"]) == (1, 0, 1)
    sk = _sk([_w(2, 1, review=False), _w(4, 2, review=True)])
    assert E.score_skeleton(sk, STRUTH)["missed_flagged"] == 1  # the missed (5,1) lies inside the flagged work (4,2)


def test_collapse_groups_joins_consecutive_works_with_the_same_group():
    ws = [_w(1, 1, group="Walzer / D 365"), _w(1, 4, group="Walzer / D 365."), _w(2, 1, group="Ländler"), _w(2, 3), _w(3, 1),
          _w(3, 2, group="Ländler")]
    # equal normalized groups run together; no group stays alone (two in a row do not join); a repeated group after another is new
    assert E.collapse_groups(ws) == [(1, 1), (2, 1), (2, 3), (3, 1), (3, 2)]


def test_score_collapsed_forgives_a_different_split_inside_a_group():
    tw = {"pdf_id": "x", "page_kinds": {}, "works": [{**_w(2, 1, group="G"), "parts": []}, {**_w(2, 3, group="G"), "parts": []},
                                                      {**_w(5, 1), "parts": []}]}
    # the skeleton splits the group differently (one work at (2,2), none later) and keeps (5,1)
    sk = _sk([_w(2, 1, group="G"), _w(2, 2, group="G"), _w(5, 1)])
    s = E.score_collapsed(sk, tw)
    assert s.prf() == (1.0, 1.0) and (s.n_truth, s.n_pred) == (2, 2)
    # a skeleton that gives the group no group text finds (2,1) and (2,2) as two works: one false
    s = E.score_collapsed(_sk([_w(2, 1), _w(2, 2), _w(5, 1)]), tw)
    assert (s.tp, s.n_pred, s.n_truth) == (2, 3, 2) and s.false_splits == [(2, 2)]


def test_format_extra_and_collapsed_have_the_average_row():
    sk = _sk([_w(2, 1, {"title": "NOCTURNE"}, [{"field": "title", **BOX}]), _w(5, 1)])
    r = E.score_skeleton(sk, STRUTH)
    txt = E.format_extra([r])
    assert "POOLED" in txt and "AVERAGE across books" in txt
    assert "AVERAGE" in E.format_collapsed([E.score_collapsed(sk, STRUTH)]) and "AVERAGE" in E.format_field_table([r])


def test_collapse_by_truth_runs_ignores_the_group_text_of_the_skeleton():
    tw = {"pdf_id": "x", "page_kinds": {}, "works": [{**_w(2, 1, group="G"), "parts": []}, {**_w(2, 3, group="G"), "parts": []},
                                                      {**_w(5, 1), "parts": []}]}
    sk = _sk([_w(2, 1), _w(2, 2, group="other text"), _w(5, 1)])  # the skeleton's group text is wrong or missing
    assert E.truth_group_spans(tw["works"]) == [((2, 1), (5, 1))]
    assert E.collapse_by_truth(sk["works"], E.truth_group_spans(tw["works"])) == [(2, 1), (5, 1)]
    assert E.score_collapsed(sk, tw, oracle=True).prf() == (1.0, 1.0)
    assert E.score_collapsed(sk, tw).false_splits == [(2, 2)]  # by its own groups it is a false split


def test_oracle_collapse_does_not_forgive_a_false_split_inside_an_ungrouped_work():
    tw = {"pdf_id": "x", "page_kinds": {}, "works": [{**_w(2, 1), "parts": []}, {**_w(5, 1), "parts": []}]}
    sk = _sk([_w(2, 1), _w(3, 2), _w(5, 1)])
    s = E.score_collapsed(sk, tw, oracle=True)
    assert s.false_splits == [(3, 2)] and s.missed == []
