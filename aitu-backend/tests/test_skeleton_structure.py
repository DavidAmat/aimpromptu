"""The LLM structure reader (09 phase 3, task 3.11): the frozen prompt, the answer checks, the no-tool client (a fake ``opencode``), the
refinement of a decoder skeleton, the failure path. No model is called; no PDF; no corpus file."""

import hashlib
import json
import re
import stat
import subprocess
import time
from pathlib import Path

import pytest

from aitu_backend.skeleton import build_skeleton, decoder_stage, refine_skeleton
from aitu_backend.skeleton import structure as S
from aitu_backend.skeleton import structure_fields as SF
from aitu_backend.skeleton import structure_reader as SR
from aitu_backend.skeleton.model import Skeleton
from aitu_backend.skeleton.split import TrainBook, fit_model
from tests.test_skeleton_split import StripStub, drawn_book

PROMPT_SHA1 = "6527b4e4239bc561cb4920b1e19bceb44893aac2"  # the frozen text of the trial (8099 characters)


def test_the_prompt_text_is_the_frozen_one():
    assert len(S.PROMPT_TASK) == 8099
    assert hashlib.sha1(S.PROMPT_TASK.encode()).hexdigest() == PROMPT_SHA1


def test_src_imports_nothing_of_the_lab():
    root = Path(S.__file__).parent
    for f in root.glob("*.py"):
        assert not re.search(r"^\s*(from|import)\s+lab\b", f.read_text(), re.M), f.name


# ------------------------------------------------------------------------------------------------------ a drawn book and its candidates

LINES = {(3, 1): ["NOCTURNE", "Op. 9 No. 2"], (6, 1): ["BALLADE", "Op. 23"], (8, 3): ["MAZURKA", "Op. 7 No. 1"]}


@pytest.fixture()
def stage(tmp_path, monkeypatch):
    from aitu_backend.skeleton import signals

    book = drawn_book()
    pdf = tmp_path / "ballade_op23.pdf"
    pdf.write_bytes(b"%PDF-1.4 stub")
    monkeypatch.setattr(signals, "resolve_pdf", lambda p: (str(pdf), "x__book"))
    monkeypatch.setattr(signals, "book_signals", lambda path, workers=4, seg_dir=None: book)
    reader = StripStub(LINES)
    model = fit_model([TrainBook(book, {(3, 1), (6, 1), (8, 3)}, set(), reader)], with_text=True)
    return decoder_stage(pdf, None, 2, reader, model), pdf, reader, model


def the_input(st):
    return S.build_input(st.book, st.res, st.rel)


def ids(inp, pos):
    return next(c.id for c in inp.cands if c.pos == pos)


def answer_for(inp, starts):
    """An answer text: a work at each (page, linea) with its first two lines as title and opus."""
    works = []
    for pos in starts:
        c = next(c for c in inp.cands if c.pos == pos)
        works.append({"start": c.id, "title_lines": [c.lines[0].id] if c.lines else [], "opus_lines": [c.lines[1].id] if len(c.lines) > 1 else [],
                      "parts": [], "sure": 0.9})
    return json.dumps({"works": works})


class Scripted:
    """A reader that answers from a list (an Exception in it is raised)."""

    model = "fake-model"

    def __init__(self, *answers):
        self.answers, self.prompts = list(answers), []

    def ask(self, prompt):
        self.prompts.append(prompt)
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a


def test_the_input_comes_from_the_split_result_with_no_second_read(stage):
    st = stage[0]
    inp = the_input(st)
    assert [c.pos for c in inp.cands] == sorted(st.res.short) and inp.cands[0].pos == (3, 1)
    c1 = inp.cands[0]
    assert [ln.text for ln in c1.lines] == [x["text"] for x in st.res.lines[(3, 1)]] and c1.lines[0].id == "1.1"
    assert inp.order == sorted(st.res.scores) and inp.hint == st.rel
    assert S.BookInput.from_json(json.loads(json.dumps(inp.to_json()))).to_json() == inp.to_json()
    prompt = S.build_prompt(inp)
    assert prompt.startswith(S.PROMPT_TASK) and "## Candidates" in prompt and "#1 p3.l1" in prompt


# ------------------------------------------------------------------------------------------------------ the answer checks


def mk_input(n=6):
    cands = []
    for i in range(1, n + 1):
        cues = {"bar": "final" if i % 3 == 1 else "none", "gap": 1.5, "indent": 7.0, "time": i == 1, "key": False, "first": i % 3 == 1, "skipped": 0}
        c = S.Cand(i, 1 + i // 3, 1 + i % 3, cues)
        c.lines.append(S.Line(f"{i}.1", "SONATA" if i == 1 else f"Allegro {i}", [10.0, 20.0, 100.0, 40.0], 0.9, c.page, 3.0, "center"))
        if i == 1:
            c.lines.append(S.Line("1.2", "Op. 9 No. 2", [10.0, 45.0, 90.0, 55.0], 0.95, c.page, 1.5, "center"))
            c.lines.append(S.Line("1.s1", "I.", [2.0, 60.0, 8.0, 70.0], 0.6, c.page, 1.0, "left", True))
        cands.append(c)
    return S.BookInput("x__book", "X/book.pdf", 9, {1: "title"}, 2, 4, cands, [(c.page, c.linea) for c in cands], {1: "title", 2: "music"}, "X/book.pdf", n)


def base_answer():
    return {"works": [
        {"start": 1, "title_lines": ["1.1"], "opus_lines": ["1.2"], "number_lines": ["1.2"], "parts": [
            {"start": 2, "kind": "movement", "heading_lines": ["2.1"]}, {"start": 3, "kind": "finale", "heading_lines": ["3.1"]}], "sure": 0.9},
        {"start": 4, "title_lines": ["4.1"], "group_lines": ["1.1"], "parts": [], "sure": 0.8}]}


def test_parse_json_strips_fences_and_rejects_text():
    assert S.parse_json('```json\n{"works": [1]}\n```') == {"works": [1]}
    with pytest.raises(S.Invalid):
        S.parse_json("no object here")
    with pytest.raises(S.Invalid):
        S.parse_json("{broken")


def test_validate_ok_and_clean():
    clean, rep = S.validate(base_answer(), mk_input())
    assert rep == [] and [w["start"] for w in clean["works"]] == [1, 4]
    assert [p["start"] for p in clean["works"][0]["parts"]] == [2, 3] and clean["works"][1]["group"] == ["1.1"]


@pytest.mark.parametrize("edit,msg", [
    (lambda a: a["works"][0].__setitem__("title_lines", ["9.9"]), "unknown ids"),
    (lambda a: a["works"][1].__setitem__("start", 99), "not a candidate"),
    (lambda a: a["works"][1].__setitem__("start", 1), "does not increase"),
    (lambda a: a["works"][0]["parts"][0].__setitem__("start", 5), "not between"),
    (lambda a: a.__setitem__("works", []), "missing or empty"),
])
def test_validate_rejects(edit, msg):
    a = base_answer()
    edit(a)
    with pytest.raises(S.Invalid) as e:
        S.validate(a, mk_input())
    assert msg in str(e.value)


def test_validate_repairs_the_first_start():
    a = base_answer()
    a["works"][0]["start"] = 2
    a["works"][0]["parts"] = []
    clean, rep = S.validate(a, mk_input())
    assert clean["works"][0]["start"] == 1 and "work 1 added at candidate 1" in rep


def test_windows_cover_the_book_and_the_second_prompt_names_the_open_work():
    cands = []
    for i in range(1, 801):
        cues = {"bar": "final" if i % 8 == 1 else "none", "gap": 1.0, "indent": 0.0, "time": False, "key": False, "first": i % 4 == 0, "skipped": 0}
        c = S.Cand(i, 1 + i // 4, 1 + i % 4, cues)
        for k in range(1, 5):
            c.lines.append(S.Line(f"{i}.{k}", "Andante con moto sostenuto" * 2, [0, 0, 1, 1], 0.9, c.page, 1.5, "left"))
        cands.append(c)
    inp = S.BookInput("x", "X/x.pdf", 300, {}, 1, 300, cands, [(c.page, c.linea) for c in cands], {}, "X/x.pdf", 800)
    ws = S.make_windows(inp, 20_000)
    assert len(ws) >= 2 and ws[0].lo == 1 and ws[-1].hi == 800 and all(a.hi + 1 == b.lo for a, b in zip(ws, ws[1:]))
    assert all(S.est_tokens(S.window_prompt(inp, w)) < 26_000 for w in ws)
    p2 = S.window_prompt(inp, ws[1], {"start": 10, "title": "SONATA"})
    assert "section 2" in p2 and "CONTEXT" in p2 and '"start": 10' in p2
    assert len(S.make_windows(mk_input())) == 1


def test_merge_adds_the_parts_of_a_continuation_to_the_open_work():
    inp = mk_input(8)
    a1, _ = S.validate({"works": [{"start": 1, "title_lines": ["1.1"], "parts": [{"start": 3, "kind": "movement", "heading_lines": []}]}]},
                       inp, S.Window(1, 2, 1, 4))
    a2, _ = S.validate({"works": [{"start": 1, "parts": [{"start": 5, "kind": "movement", "heading_lines": ["5.1"]}]},
                                  {"start": 7, "title_lines": ["7.1"], "parts": []}]}, inp, S.Window(2, 2, 5, 8), open_start=1)
    m = S.merge_windows([a1, a2])
    assert [w["start"] for w in m["works"]] == [1, 7] and [p["start"] for p in m["works"][0]["parts"]] == [3, 5]


# ------------------------------------------------------------------------------------------------------ fields from line ids


@pytest.mark.parametrize("text,title,number", [("1. Fantasie in c", "Fantasie in c", "1."), ("SONATA XIV.", "SONATA", "XIV."),
                                               ("VALSE OUBLIEE No.2", "VALSE OUBLIEE", "No.2")])
def test_a_line_that_holds_two_fields_is_cut(text, title, number):
    ln = S.Line("1.1", text, [0, 0, 1, 1], 0.9, 1, 1.0, "center")
    assert SF.field_text("title", ln, {"title", "number"}) == title and SF.field_text("number", ln, {"title", "number"}) == number
    assert SF.field_text("title", ln, {"title"}) == text  # a line claimed by one field is used whole


def test_every_llm_field_has_an_evidence_entry_with_a_box():
    inp = mk_input()
    clean, _ = S.validate(base_answer(), inp)
    printed, ev, group = SF.llm_fields(clean["works"][0], inp)
    assert printed["title"] == "SONATA" and printed["opus"].startswith("Op. 9")
    for f in ("title", "opus", "number"):
        assert any(e["field"] == f and len(e["box"]) == 4 for e in ev)
    assert SF.llm_fields(clean["works"][1], inp)[2] == "SONATA"


def test_the_field_source_is_frozen_for_every_field_and_valid():
    assert set(SF.FIELD_SOURCE) == set(SF.FIELD_ORDER) and set(SF.FIELD_SOURCE.values()) <= set(SF.SOURCES)
    assert SF._pick("parser_or_llm", "x", "", lambda v: not v) == "llm" and SF._pick("parser_or_llm", "x", "y", lambda v: not v) == "parser"
    assert SF._pick("llm_or_parser", "", "y", lambda v: not v) == "parser" and SF._pick("llm", "", "y", lambda v: not v) == "llm"


def test_disagreement_flags_the_starts_only_one_reader_has():
    assert SF.disagreement([(1, 1), (5, 1)], [(1, 1), (5, 1)]) == set()
    assert SF.disagreement([(1, 1), (5, 1), (8, 2)], [(1, 1), (5, 1)]) == {(8, 2)}  # an LLM-only start
    assert SF.disagreement([(1, 1), (5, 1)], [(1, 1), (3, 2), (5, 1)]) == {(1, 1)}  # a decoder-only start: the LLM work that holds it


# ------------------------------------------------------------------------------------------------------ the client (a fake opencode)


def fake_opencode(tmp_path, monkeypatch, events: str, exit_code: int = 0, sleep: float = 0.0):
    log, ev = tmp_path / "fake.log", tmp_path / "fake.events"
    ev.write_text(events)
    exe = tmp_path / "opencode"
    exe.write_text(f'#!/bin/bash\nsleep {sleep}\npwd > "$FAKE_LOG"\ncat opencode.json >> "$FAKE_LOG"\necho "$@" >> "$FAKE_LOG"\ncat "$FAKE_EVENTS"\nexit {exit_code}\n')
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.setenv("FAKE_EVENTS", str(ev))
    return str(exe), log


CLEAN = "\n".join([json.dumps({"type": "step_start"}), json.dumps({"type": "text", "part": {"text": '{"works": []}'}}),
                   json.dumps({"type": "step_finish", "part": {"tokens": {"input": 120, "output": 8, "reasoning": 2, "cache": {"read": 0, "write": 0}}}})])


def test_the_client_runs_in_a_fresh_folder_with_every_tool_off(tmp_path, monkeypatch):
    exe, log = fake_opencode(tmp_path, monkeypatch, CLEAN)
    rd = SR.OpenCodeReader("m-x", 30, exe, events_dir=tmp_path / "ev")
    assert rd.ask("PROMPT TEXT") == '{"works": []}'
    text = log.read_text()
    folder = text.splitlines()[0]
    assert not Path(folder).exists() and "ocode_clean_" in folder  # the temporary folder is deleted afterwards
    cfg = json.loads(text[text.index("{"):text.rindex("}") + 1])
    assert cfg["permission"]["*"] == "deny" and not any(cfg["tools"].values()) and cfg["agent"]["reader"]["tools"] == {"*": False}
    args = text.splitlines()[-1]
    assert "--standalone" in args and "--agent reader" in args and "--model m-x" in args and "PROMPT TEXT" in args and "--file" not in args
    assert (rd.calls, rd.in_tokens, rd.out_tokens, rd.tool_events) == (1, 120, 10, 0)
    assert len(list((tmp_path / "ev").glob("*.events.jsonl"))) == 1  # the events are always kept


def test_a_tool_event_rejects_the_answer(tmp_path, monkeypatch):
    used = CLEAN + "\n" + json.dumps({"type": "tool_use", "part": {"type": "tool", "tool": "websearch"}})
    exe, _ = fake_opencode(tmp_path, monkeypatch, used)
    rd = SR.OpenCodeReader(binary=exe)
    with pytest.raises(SR.ToolUse) as e:
        rd.ask("x")
    assert e.value.tools == ["websearch"] and rd.tool_events == 1
    assert SR.tool_events(CLEAN) == [] and SR.tool_events("junk\n[1]\n") == []


def test_the_client_fails_cleanly(tmp_path, monkeypatch):
    with pytest.raises(SR.ReaderError, match="not installed"):
        SR.OpenCodeReader(binary="/nonexistent/opencode-xyz").ask("x")
    exe, _ = fake_opencode(tmp_path, monkeypatch, "", exit_code=1)
    with pytest.raises(SR.ReaderError, match="failed"):
        SR.OpenCodeReader(binary=exe).ask("x")
    exe, _ = fake_opencode(tmp_path, monkeypatch, CLEAN, sleep=5)
    with pytest.raises(SR.ReaderError, match="timeout"):
        SR.OpenCodeReader(timeout=0.3, binary=exe).ask("x")


NOT_LOGGED_IN = json.dumps({"type": "error", "timestamp": 1, "sessionID": "ses_x",
                            "error": {"type": "provider.no-route", "message": "Model unavailable: opencode-go/deepseek-v4.1-flash"}})
SECRETS = {"OPENAI_API_KEY": "sk-x", "ANTHROPIC_API_KEY": "sk-y", "HF_TOKEN": "hf-z", "SOME_SECRET": "s", "AITU_MASTER_PASSWORD": "p",
           "opencode_api_key": "low"}
KEPT = {"HOME": "/home/x", "PATH": "/usr/bin", "OPENCODE_DISABLE_AUTOUPDATE": "true", "API_KEY_FILE": "/f", "TOKENIZERS_PARALLELISM": "false"}


def test_child_env_drops_every_key_token_secret_and_password():
    assert SR.child_env({**SECRETS, **KEPT}) == KEPT


def test_the_client_never_passes_a_key_to_opencode(tmp_path, monkeypatch):
    exe, _ = fake_opencode(tmp_path, monkeypatch, CLEAN)
    Path(exe).write_text('#!/bin/bash\nenv > "$FAKE_ENVOUT"\ncat "$FAKE_EVENTS"\n')  # the fake prints the environment it got
    monkeypatch.setenv("FAKE_ENVOUT", str(tmp_path / "env.out"))
    for k, v in {**SECRETS, **KEPT, "PATH": "/usr/bin:/bin"}.items():
        monkeypatch.setenv(k, v)
    assert SR.OpenCodeReader(binary=exe).ask("x") == '{"works": []}'
    got = dict(ln.split("=", 1) for ln in (tmp_path / "env.out").read_text().splitlines() if "=" in ln)
    assert not [k for k in got if k.upper().endswith(SR.SECRET_SUFFIXES)]  # no key, token, secret or password reaches the client
    assert got["HOME"] == "/home/x" and got["OPENCODE_DISABLE_AUTOUPDATE"] == "true"  # the rest of the environment does


def test_not_logged_in_fails_fast_with_the_reason_and_never_waits_for_input(tmp_path, monkeypatch, stage):
    exe, _ = fake_opencode(tmp_path, monkeypatch, NOT_LOGGED_IN, exit_code=1)
    seen = {}
    real = subprocess.run

    def spy(*a, **k):
        seen.update(k)
        return real(*a, **k)

    monkeypatch.setattr(SR.subprocess, "run", spy)
    t0 = time.perf_counter()
    with pytest.raises(SR.ReaderError, match=r"provider\.no-route.*Model unavailable") as e:
        SR.OpenCodeReader(binary=exe).ask("x")  # the default timeout is 30 minutes
    assert time.perf_counter() - t0 < 5 and seen["stdin"] == subprocess.DEVNULL and seen["timeout"] == SR.DEFAULT_TIMEOUT
    assert "not logged in" in str(e.value) and "opencode auth login" in str(e.value)
    with pytest.raises(SR.StructureFailed, match="not logged in"):  # the reason that goes into the skeleton file
        SR.read_structure(the_input(stage[0]), SR.OpenCodeReader(binary=exe))
    assert SR.error_events(NOT_LOGGED_IN + "\njunk") == ["provider.no-route: Model unavailable: opencode-go/deepseek-v4.1-flash"]
    assert SR.error_events(CLEAN) == []


# ------------------------------------------------------------------------------------------------------ the whole book


def test_one_retry_for_an_invalid_answer_then_it_works(stage):
    inp = the_input(stage[0])
    rd = Scripted("not json", answer_for(inp, [(3, 1)]))
    run = SR.read_structure(inp, rd)
    assert run.retries == 1 and run.calls == 2 and [w["start"] for w in run.answer["works"]] == [1]
    assert "INVALID" in rd.prompts[1] and rd.prompts[1].startswith(rd.prompts[0])


def test_invalid_twice_or_a_reader_error_is_a_failure(stage):
    inp = the_input(stage[0])
    with pytest.raises(SR.StructureFailed, match="invalid answer twice"):
        SR.read_structure(inp, Scripted("no", "no"))
    rd = Scripted(SR.ReaderError("timeout after 5 s"), "unused")
    with pytest.raises(SR.StructureFailed, match="timeout"):
        SR.read_structure(inp, rd)
    assert len(rd.prompts) == 1  # no retry for a client failure
    with pytest.raises(SR.StructureFailed, match="tool events"):
        SR.read_structure(inp, Scripted(SR.ToolUse(["read"])))


def test_with_a_reader_the_llm_starts_make_the_skeleton_and_the_decoder_disagreement_is_flagged(stage):
    st, pdf, reader, model = stage
    inp = the_input(st)
    dec = [(w.start.page, w.start.linea) for w in st.skeleton.works]
    starts = [(3, 1), (6, 1)] if (8, 3) in dec else [(3, 1), (6, 1), (8, 3)]
    sk = refine_skeleton(st, Scripted(answer_for(inp, starts)))
    assert sk.splitter == "llm" and sk.structure["model"] == "fake-model" and "failure" not in sk.structure
    assert [(w.start.page, w.start.linea) for w in sk.works] == starts
    assert sk.works[0].printed.title == "NOCTURNE" and sk.works[0].printed.opus == "Op. 9"
    assert all(e.box and e.page for w in sk.works for e in w.evidence)
    assert sk.timing_s["structure"] >= 0 and sk.pdf_id == st.skeleton.pdf_id and sk.page_kinds == st.skeleton.page_kinds
    flagged = {(w.start.page, w.start.linea) for w in sk.works if "decoder_disagrees" in w.signals}
    assert flagged == SF.disagreement(starts, dec) and all(w.review for w in sk.works if "decoder_disagrees" in w.signals)
    again = Skeleton.from_json(json.loads(json.dumps(sk.to_json())))
    assert again.splitter == "llm" and again.to_json() == sk.to_json()


@pytest.mark.parametrize("failure", [SR.ReaderError("opencode is not installed (not on the PATH)"), SR.ReaderError("timeout after 1800 s"),
                                     SR.ToolUse(["shell"]), "not json", "{}"])
def test_any_failure_gives_the_decoder_skeleton_and_says_so(stage, failure):
    st = stage[0]
    answers = [failure] * (2 if isinstance(failure, str) else 1)
    sk = refine_skeleton(st, Scripted(*answers))
    assert sk.splitter == "decoder" and sk.structure["failure"]
    d, base = sk.to_json(), st.skeleton.to_json()
    d.pop("splitter"), d.pop("structure"), d.pop("timing_s"), base.pop("timing_s")
    assert d == base  # the decoder's skeleton, untouched
    assert Skeleton.from_json(sk.to_json()).structure["failure"] == sk.structure["failure"]


def test_without_a_structure_reader_the_output_is_what_it_was(stage):
    st, pdf, reader, model = stage
    sk = build_skeleton(pdf, None, 2, reader, model)
    j = sk.to_json()
    assert "splitter" not in j and "structure" not in j and set(j) == {
        "version", "pdf", "pdf_id", "sha1", "pages", "page_kinds", "works", "file_hint", "timing_s"}
    a, b = dict(j), st.skeleton.to_json()
    a.pop("timing_s"), b.pop("timing_s")
    assert a == b
    old = Skeleton.from_json(j)  # a file written before the change still loads, as a decoder skeleton
    assert old.splitter == "decoder" and old.structure is None and old.to_json() == sk.to_json()


def test_the_decoder_stage_can_be_refined_later_with_no_second_read(stage, monkeypatch):
    st, pdf, reader, model = stage
    from aitu_backend.skeleton import signals

    monkeypatch.setattr(signals, "book_signals", lambda *a, **k: pytest.fail("a second segmentation"))
    monkeypatch.setattr(StripStub, "read_boxes", lambda self, boxes: pytest.fail("a second OCR"))
    inp = the_input(st)
    sk = refine_skeleton(st, Scripted(answer_for(inp, [(3, 1)])))
    assert sk.splitter == "llm" and len(sk.works) == 1 and sk.works[0].end == st.skeleton.works[-1].end


def test_no_text_means_the_decoder_skeleton(tmp_path, monkeypatch):
    from aitu_backend.skeleton import signals

    book = drawn_book()
    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(b"%PDF-1.4 stub")
    monkeypatch.setattr(signals, "resolve_pdf", lambda p: (str(pdf), "x__book"))
    monkeypatch.setattr(signals, "book_signals", lambda path, workers=4, seg_dir=None: book)
    st = decoder_stage(pdf, None, 2, None, None)
    sk = refine_skeleton(st, Scripted())
    assert sk.splitter == "decoder" and "no OCR text" in sk.structure["failure"]
