"""The LLM split trial (09 phase 3): input building, id checks, windows, merge, skeleton. No LLM call, no PDF."""

import json

import pytest

from lab.skeleton import llm_split as L


def mk_input(n_cands: int = 6) -> L.BookInput:
    cands = []
    for i in range(1, n_cands + 1):
        c = L.Cand(i, 1 + i // 3, 1 + i % 3, {"bar": "final" if i % 3 == 1 else "none", "gap": 1.5, "indent": 7.0, "time": i == 1, "key": False,
                                                "first": i % 3 == 1, "skipped": 0})
        c.lines.append(L.Line(f"{i}.1", "SONATA" if i == 1 else f"Allegro {i}", [10.0, 20.0, 100.0, 40.0], 0.9, c.page, 3.0, "center"))
        if i == 1:
            c.lines.append(L.Line("1.2", "Op. 9 No. 2", [10.0, 45.0, 90.0, 55.0], 0.95, c.page, 1.5, "center"))
            c.lines.append(L.Line("1.s1", "I.", [2.0, 60.0, 8.0, 70.0], 0.6, c.page, 1.0, "left", True))
        cands.append(c)
    order = [(c.page, c.linea) for c in cands]
    return L.BookInput("x__book", "X/book.pdf", 9, {1: "title"}, 2, 4, cands, order, {1: "title", 2: "music"}, "X/book.pdf", n_cands)


def test_candidate_format_is_compact_and_has_ids():
    inp = mk_input()
    s = L.build_prompt(inp)
    assert "#1 p1.l2 | bar:final gap:1.5 ind:+7 ts first" in s
    assert '  1.1 "SONATA" h=3 center' in s
    assert '  1.s1 "I." h=1 left' in s
    assert "p1 title" in s and "File: X/book.pdf" in s
    assert "bar:none" not in s  # no bar is left out


def test_no_text_candidate_is_one_line():
    c = L.Cand(5, 3, 2, {"bar": "none", "gap": None, "indent": None, "time": False, "key": False, "first": False, "skipped": 0})
    assert L._fmt_cand(c) == "#5 p3.l2 |  | (no text)"


def test_parse_json_strips_fences_and_rejects_text():
    assert L.parse_json('```json\n{"works": [1]}\n```') == {"works": [1]}
    assert L.parse_json('Sure! {"works": []} done')["works"] == []
    with pytest.raises(L.Invalid):
        L.parse_json("no object here")
    with pytest.raises(L.Invalid):
        L.parse_json("{broken")


def base_answer():
    return {"works": [
        {"start": 1, "title_lines": ["1.1"], "opus_lines": ["1.2"], "number_lines": ["1.2"], "parts": [
            {"start": 2, "kind": "movement", "heading_lines": ["2.1"]}, {"start": 3, "kind": "finale", "heading_lines": ["3.1"]}], "sure": 0.9},
        {"start": 4, "title_lines": ["4.1"], "group_lines": ["1.1"], "parts": [], "sure": 0.8}]}


def test_validate_ok_and_clean():
    inp = mk_input()
    clean, rep = L.validate(base_answer(), inp)
    assert rep == []
    assert [w["start"] for w in clean["works"]] == [1, 4]
    assert [p["start"] for p in clean["works"][0]["parts"]] == [2, 3]
    assert clean["works"][1]["group"] == ["1.1"]


@pytest.mark.parametrize("edit,msg", [
    (lambda a: a["works"][0].__setitem__("title_lines", ["9.9"]), "unknown ids"),
    (lambda a: a["works"][1].__setitem__("start", 99), "not a candidate"),
    (lambda a: a["works"][1].__setitem__("start", 1), "does not increase"),
    (lambda a: a["works"][0]["parts"][0].__setitem__("start", 5), "not between"),
    (lambda a: a["works"][0]["parts"][0].__setitem__("heading_lines", ["77.1"]), "unknown ids"),
    (lambda a: a.__setitem__("works", []), "missing or empty"),
])
def test_validate_rejects(edit, msg):
    a = base_answer()
    edit(a)
    with pytest.raises(L.Invalid) as e:
        L.validate(a, mk_input())
    assert msg in str(e.value)


def test_validate_repairs_first_start_part_at_own_start_and_kind():
    a = base_answer()
    a["works"][0]["start"] = 2
    a["works"][0]["parts"] = [{"start": 2, "kind": "Zonk", "heading_lines": []}, {"start": 3, "kind": "Zonk", "heading_lines": []}]
    a["works"][1]["start"] = 4
    clean, rep = L.validate(a, mk_input())
    assert clean["works"][0]["start"] == 1 and "work 1 added at candidate 1" in rep
    assert any("dropped" in r for r in rep)
    assert clean["works"][1]["parts"][0]["kind"] == "movement"


def test_part_may_not_start_a_work_start():
    a = base_answer()
    a["works"][0]["parts"][1]["start"] = 4
    with pytest.raises(L.Invalid):
        L.validate(a, mk_input())


def test_field_text_cuts_a_shared_line():
    ln = L.Line("1.2", "NOCTURNE Op. 9 No. 2", [0, 0, 1, 1], 0.9, 1, 1.0, "center")
    claims = {"title", "opus", "number"}
    assert L.field_text("opus", ln, claims) == "Op. 9"
    assert L.field_text("number", ln, claims).lower().startswith("no")
    assert L.field_text("title", ln, claims) == "NOCTURNE"
    assert L.field_text("title", ln, {"title"}) == "NOCTURNE Op. 9 No. 2"  # a line claimed by one field is used whole


def test_every_printed_field_has_evidence_with_a_box():
    inp = mk_input()
    clean, _ = L.validate(base_answer(), inp)
    sk = L.to_skeleton(inp, clean)
    w0 = sk["works"][0]
    assert w0["printed"]["title"] == "SONATA" and w0["printed"]["opus"].startswith("Op. 9")
    fields = {e["field"] for e in w0["evidence"] if e["box"]}
    assert {"title", "opus", "number"} <= fields
    for w in sk["works"]:
        for f in ("title", "opus", "number"):
            if w["printed"][f]:
                assert any(e["field"] == f and len(e["box"]) == 4 for e in w["evidence"])
    assert sk["works"][1]["group"] == "SONATA"
    assert any(e["field"] == "group" for e in sk["works"][1]["evidence"])


def test_skeleton_spans_and_parts():
    inp = mk_input()
    clean, _ = L.validate(base_answer(), inp)
    sk = L.to_skeleton(inp, clean)
    ws = sk["works"]
    assert ws[0]["start"] == {"page": inp.cands[0].page, "linea": inp.cands[0].linea}
    assert ws[0]["end"] == {"page": inp.cands[2].page, "linea": inp.cands[2].linea}  # the música línea before the next work start
    assert ws[1]["end"] == {"page": inp.cands[-1].page, "linea": inp.cands[-1].linea}
    assert [p["kind"] for p in ws[0]["parts"]] == ["movement", "finale"]
    json.dumps(sk)  # serialisable


def test_windows_cover_the_book_without_gap_and_split_at_safe_places():
    cands = []
    for i in range(1, 801):
        c = L.Cand(i, 1 + i // 4, 1 + i % 4, {"bar": "final" if i % 8 == 1 else "none", "gap": 1.0, "indent": 0.0, "time": False, "key": False,
                                                "first": i % 4 == 0, "skipped": 0})
        for k in range(1, 5):
            c.lines.append(L.Line(f"{i}.{k}", "Andante con moto sostenuto" * 2, [0, 0, 1, 1], 0.9, c.page, 1.5, "left"))
        cands.append(c)
    inp = L.BookInput("x", "X/x.pdf", 300, {}, 1, 300, cands, [(c.page, c.linea) for c in cands], {}, "X/x.pdf", 800)
    ws = L.make_windows(inp, 20_000)
    assert len(ws) >= 2
    assert ws[0].lo == 1 and ws[-1].hi == 800
    assert all(a.hi + 1 == b.lo for a, b in zip(ws, ws[1:]))
    assert all(L.est_tokens(L.window_prompt(inp, w)) < 26_000 for w in ws)
    for w in ws[1:]:
        assert inp.cands[w.lo - 1].cues["bar"] == "final"  # a boundary sits after a final bar
    # one window for a small book
    assert len(L.make_windows(mk_input())) == 1
    p2 = L.window_prompt(inp, ws[1], {"start": 10, "title": "SONATA"})
    assert "section 2" in p2 and "CONTEXT" in p2 and '"start": 10' in p2
    assert f"#{ws[1].lo} " in p2


def test_merge_windows_adds_the_parts_of_a_continuation_to_the_open_work():
    inp = mk_input(8)
    w1 = L.Window(1, 2, 1, 4)
    w2 = L.Window(2, 2, 5, 8)
    a1, _ = L.validate({"works": [{"start": 1, "title_lines": ["1.1"], "parts": [{"start": 3, "kind": "movement", "heading_lines": []}]}]}, inp, w1)
    a2, _ = L.validate({"works": [
        {"start": 1, "parts": [{"start": 5, "kind": "movement", "heading_lines": ["5.1"]}]},
        {"start": 7, "title_lines": ["7.1"], "parts": []}]}, inp, w2, open_start=1)
    assert a2["works"][0]["cont"] is True
    m = L.merge_windows([a1, a2])
    assert [w["start"] for w in m["works"]] == [1, 7]
    assert [p["start"] for p in m["works"][0]["parts"]] == [3, 5]


def test_second_window_rejects_a_start_outside_its_range():
    inp = mk_input(8)
    w2 = L.Window(2, 2, 5, 8)
    with pytest.raises(L.Invalid):
        L.validate({"works": [{"start": 3, "title_lines": []}]}, inp, w2, open_start=1)


def test_call_cap_is_enforced(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "LLM", tmp_path)
    (tmp_path / "calls.jsonl").write_text("{}\n" * L.CALL_CAP)
    with pytest.raises(RuntimeError):
        L.call_model("haiku", "x", "t")


def test_opencode_events_are_parsed():
    ev = "\n".join([
        json.dumps({"type": "step_start"}),
        json.dumps({"type": "text", "part": {"text": '{"works": '}}),
        json.dumps({"type": "text", "part": {"text": "[]}"}}),
        json.dumps({"type": "step_finish", "part": {"tokens": {"input": 100, "output": 20, "reasoning": 5, "cache": {"read": 10, "write": 0}}}}),
        json.dumps({"type": "step_finish", "part": {"tokens": {"input": 50, "output": 1, "reasoning": 0, "cache": {"read": 0, "write": 0}}}}),
    ])
    text, tin, tout, steps, first = L._parse_opencode(ev)
    assert text == '{"works": []}' and (tin, tout, steps, first) == (160, 26, 2, 110)


@pytest.mark.parametrize("text,title,number", [("1. Fantasie in c", "Fantasie in c", "1."), ("SONATA XIV.", "SONATA", "XIV."),
                                               ("VALSE OUBLIEE No.2", "VALSE OUBLIEE", "No.2")])
def test_field_text_leading_and_trailing_numbers(text, title, number):
    ln = L.Line("1.1", text, [0, 0, 1, 1], 0.9, 1, 1.0, "center")
    assert L.field_text("title", ln, {"title", "number"}) == title
    assert L.field_text("number", ln, {"title", "number"}) == number


def test_tool_events_are_found_in_an_event_log():
    clean = "\n".join([json.dumps({"type": "step_start"}), json.dumps({"type": "text", "part": {"text": "{}"}}),
                       json.dumps({"type": "step_finish", "part": {"tokens": {}}})])
    assert L.tool_events(clean) == []
    used = clean + "\n" + json.dumps({"type": "tool_use", "part": {"type": "tool", "tool": "read", "state": {}}}) + "\n" + json.dumps(
        {"type": "tool_use", "part": {"tool": "websearch"}})
    assert L.tool_events(used) == ["read", "websearch"]
    assert L.tool_events("not json\n\n") == []


def test_a_run_with_a_tool_event_is_invalid_and_not_scored(tmp_path, monkeypatch):
    inp = mk_input()
    monkeypatch.setattr(L, "LLM", tmp_path)
    (tmp_path / "inputs").mkdir()
    L.save_input(inp)
    used = json.dumps({"type": "tool_use", "part": {"type": "tool", "tool": "shell"}})

    def fake_call(model, prompt, label, timeout=1800):
        (tmp_path / "calls").mkdir(exist_ok=True)
        (tmp_path / "calls" / f"{label}.events.jsonl").write_text(used)
        return L.CallResult('{"works": []}', 1, 1, 0.1, False, "TOOL USE: shell", 1)

    monkeypatch.setattr(L, "call_model", fake_call)
    with pytest.raises(L.ToolUse):
        L.run_book("x__book", "deepseek")
    assert not (tmp_path / "skel" / "deepseek" / "x__book.skel.json").exists()
    assert json.loads((tmp_path / "stats" / "x__book.deepseek.INVALID.json").read_text())["tool_invalid"] is True


def test_a_stored_answer_with_tools_in_its_events_is_not_reused(tmp_path, monkeypatch):
    inp = mk_input()
    monkeypatch.setattr(L, "LLM", tmp_path)
    (tmp_path / "inputs").mkdir()
    L.save_input(inp)
    (tmp_path / "calls").mkdir()
    lab = "x__book.deepseek.w1.a1"
    ans = json.dumps({"works": [{"start": 1, "title_lines": ["1.1"]}]})
    (tmp_path / "calls" / f"{lab}.raw.txt").write_text(ans)
    (tmp_path / "calls" / f"{lab}.events.jsonl").write_text(json.dumps({"type": "tool_use", "part": {"tool": "read"}}))
    called = []

    def fake_call(model, prompt, label, timeout=1800):
        called.append(label)
        return L.CallResult(ans, 1, 1, 0.1, True, "", 0)

    monkeypatch.setattr(L, "call_model", fake_call)
    L.run_book("x__book", "deepseek", reuse=True)
    assert called == [lab]  # the tainted stored answer was not used
    (tmp_path / "calls" / f"{lab}.events.jsonl").write_text(json.dumps({"type": "text", "part": {"text": "x"}}))
    called.clear()
    L.run_book("x__book", "deepseek", reuse=True)
    assert called == []  # a clean stored answer is reused, no call


def test_haiku_is_closed(monkeypatch, tmp_path):
    monkeypatch.setattr(L, "LLM", tmp_path)
    monkeypatch.delenv("LLM_ALLOW_HAIKU", raising=False)
    with pytest.raises(RuntimeError):
        L.call_model("haiku", "x", "t")


def test_clean_config_turns_every_tool_off():
    c = L.CLEAN_CONFIG
    assert c["permission"]["*"] == "deny" and not any(c["tools"].values())
    assert c["agent"]["reader"]["tools"] == {"*": False}
