"""Phase 3 trial: ONE LLM call per book reads the candidate starts in order and returns the structure of the book (implementation 09).

The splitter (``aitu_backend.skeleton``) shortlists the líneas where a work or a part may start and reads the text above each one
(Tesseract strips) and beside its staff. Here those candidates, in order, with the OCR lines (each with an id) and a few layout cues,
are written into ONE prompt; the model answers with works and parts whose printed fields are *references to OCR line ids*. Code checks
every id, turns ids into text and evidence boxes, and builds a skeleton file that ``evaluate.score_skeleton`` scores as any other.

    cd aitu-backend && AITU_TESSEROCR_PATH=... AITU_TESSDATA=... OMP_NUM_THREADS=1 PYTHONPATH=ocr:src \\
        taskset -c 16-31 .venv/bin/python -m lab.skeleton.llm_split COMMAND ...

    prepare [--workers 4]       signals + OCR of the 5 blind ("seen") books (the dev books have them cached)
    inputs [--books ...]        build the model input of each book (runs/llm/inputs/<id>.{json,prompt.txt}) and print its size
    run --book ID --model deepseek|haiku [--retry]    one call (and one retry when the answer is invalid), then the skeleton
    score --model M [--books ...]  score the skeletons of a model against the truth, with the decoder next to it

Calls to a model are counted in ``runs/llm/calls.jsonl`` (never more than ``CALL_CAP``). No API key route: the clients ``opencode``
(DeepSeek through OpenCode Go) and ``claude -p`` (Haiku, the subscription) only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from aitu_backend.skeleton.model import parse_file_hint
from aitu_backend.skeleton.structure import (CONTEXT_CANDS, FIELDS, HEADER_TOKENS, MAX_PROMPT_TOKENS, PART_KINDS, PROMPT_TASK, BookInput, Cand,  # noqa: F401
                                             Invalid, Line, Window, _fmt_cand, _page_ranges, build_prompt, est_tokens, make_windows, merge_windows,
                                             parse_json, validate, window_prompt)
from aitu_backend.skeleton.structure import build_input as src_build_input
from aitu_backend.skeleton.structure_fields import field_text, llm_fields  # noqa: F401
from aitu_backend.skeleton.structure_reader import CLEAN_CONFIG, ToolUse, tool_events  # noqa: F401

OCR_ROOT = Path(__file__).resolve().parents[2]
DATASET = OCR_ROOT / "dataset" / "skeleton"
SKEL = Path("/mnt/ssd2/aimpromptu/ocr/skeleton")
RUNS = SKEL / "runs"
LLM = RUNS / "llm"
CALL_CAP = 72  # raised from 60 by the coordinator: 9 clean DeepSeek reruns + at most 3 retries
MODELS = {
    "deepseek": ["opencode", "run", "--model", "opencode-go/deepseek-v4.1-flash", "--format", "json"],
    "haiku": ["claude", "-p", "--model", "haiku", "--tools", "", "--output-format", "json", "--no-session-persistence",
              "--strict-mcp-config", "--disable-slash-commands", "--setting-sources", "",
              "--system-prompt", "You are a careful reader of music score headings. You answer with one JSON object only."],
}

Pos = tuple[int, int]


# ------------------------------------------------------------------------------------------------------------ the books


def books_of(split: str | None = None) -> list[dict]:
    books = json.loads((DATASET / "books.json").read_text())["books"]
    return [b for b in books if split is None or (b["split"] == "blind" if split == "blind" else b["split"] != "blind")]


def is_blind(pdf_id: str) -> bool:
    return any(b["pdf_id"] == pdf_id and b["split"] == "blind" for b in books_of())


def signals_path(pdf_id: str) -> Path:
    return (LLM / "signals" / f"{pdf_id}.json") if is_blind(pdf_id) else (RUNS / "signals" / f"{pdf_id}.json")


def cache_path(pdf_id: str) -> Path:
    return (LLM / "ocr_cache" / f"{pdf_id}.json") if is_blind(pdf_id) else (RUNS / "ocr_cache" / f"{pdf_id}.json")


def load_book(pdf_id: str):
    """(BookSignals, CachedReader) of a book: the dev books from the 3.x caches, the seen books from ``runs/llm``."""
    from aitu_backend.skeleton.signals import BookSignals
    from aitu_backend.skeleton.text import CachedReader, load_cache

    book = BookSignals.from_json(json.loads(signals_path(pdf_id).read_text()))
    return book, CachedReader(load_cache(cache_path(pdf_id)))


class RecordingReader:
    """A reader that reads with Tesseract and remembers every read by its cache key (so the book can be run again from the cache)."""

    def __init__(self, inner):
        from aitu_backend.skeleton.text import ref_key

        self.inner, self.entries, self._key = inner, {}, ref_key
        self.min_conf, self.min_alnum = inner.min_conf, inner.min_alnum

    def read_boxes(self, boxes):
        out = self.inner.read_boxes(boxes)
        for b, r in zip(boxes, out):
            self.entries[self._key(b)] = list(r.lines)
        return out

    def read(self, boxes):
        return [r.text(self.min_conf, self.min_alnum) for r in self.read_boxes(boxes)]


def prepare_blind(workers: int = 4) -> None:
    """Signals (from the segment cache) and the OCR of what the splitter reads, for the 5 seen books."""
    from aitu_backend.skeleton.signals import book_signals
    from aitu_backend.skeleton.text import TesseractReader, save_cache

    (LLM / "signals").mkdir(parents=True, exist_ok=True)
    (LLM / "ocr_cache").mkdir(parents=True, exist_ok=True)
    for b in books_of("blind"):
        pid = b["pdf_id"]
        if cache_path(pid).exists() and signals_path(pid).exists():
            print("have", pid)
            continue
        t0 = time.perf_counter()
        book = book_signals(b["pdf"], workers=workers, seg_dir=SKEL / "segments" / pid)
        signals_path(pid).write_text(book.dumps())
        t1 = time.perf_counter()
        inner = TesseractReader(threads=workers)
        inner.set_path(pid, book.pdf)
        rec = RecordingReader(inner)
        shortlist(book, rec)  # reads the page boxes, the strips and the side boxes of the shortlist
        inner.close()
        save_cache(cache_path(pid), rec.entries)
        print(f"{pid}: signals {t1 - t0:.0f} s, ocr {time.perf_counter() - t1:.0f} s, {len(rec.entries)} reads", flush=True)


# ------------------------------------------------------------------------------------------------------------ candidates


def shortlist(book, reader, model=None):
    """The shortlisted candidates of a book as the splitter reads them: ``(kinds, cands, short_mask, strip lines, side lines)``."""
    import numpy as np
    from aitu_backend.skeleton.split import candidates_of, default_model, layout_features, page_kinds, read_sides, read_texts

    model = model or default_model()
    kinds = page_kinds(book, reader)
    cands = candidates_of(book, kinds)
    XL = np.array([layout_features(c.ps, c.ln, c.idx) for c in cands], dtype=float)
    pw, pp = model.layout["work"].prob(XL), model.layout["part"].prob(XL)
    sl = np.maximum(pw, pp) >= model.low
    sl[0] = True
    short = [c for c, s in zip(cands, sl) if s]
    _, lines = read_texts(book, short, reader)
    sides = read_sides(short, reader)
    return kinds, cands, sl, lines, sides


def build_input(pdf_id: str, pdf: str, book=None, reader=None) -> BookInput:
    """The input of a book from the cached signals and OCR: the decoder's own split result, then ``structure.build_input``."""
    from aitu_backend.skeleton.split import default_model, split_book

    if book is None:
        book, reader = load_book(pdf_id)
    res = split_book(book, reader, default_model(), hint=parse_file_hint(pdf))
    return src_build_input(book, res, str(Path(pdf)))


# ------------------------------------------------------------------------------------------------------------ the prompt

def save_input(inp: BookInput) -> Path:
    d = LLM / "inputs"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{inp.pdf_id}.prompt.txt").write_text(build_prompt(inp))
    (d / f"{inp.pdf_id}.json").write_text(json.dumps(inp.to_json(), ensure_ascii=False))
    return d / f"{inp.pdf_id}.prompt.txt"


def load_input(pdf_id: str) -> BookInput:
    return BookInput.from_json(json.loads((LLM / "inputs" / f"{pdf_id}.json").read_text()))


# ------------------------------------------------------------------------------------------------------------ the skeleton of the trial


def to_skeleton(inp: BookInput, ans: dict, meta: dict | None = None) -> dict:
    """The skeleton file (``model.Skeleton`` JSON) of a clean answer: spans from the work starts and the order of every música línea."""
    from aitu_backend.skeleton.model import Skeleton, Work, Part, Pos, Printed, Evidence

    by = inp.cand_by_id()
    order = inp.order
    works = []
    ws = ans["works"]
    for i, o in enumerate(ws):
        c = by[o["start"]]
        nxt = by[ws[i + 1]["start"]] if i + 1 < len(ws) else None
        end = order[order.index((nxt.page, nxt.linea)) - 1] if nxt else order[-1]
        printed, ev, group = llm_fields(o, inp)
        parts = []
        for k, p in enumerate(o["parts"]):
            pc = by[p["start"]]
            lns = [inp.lines()[x] for x in p["heading"]]
            parts.append(Part(k + 1, Pos(pc.page, pc.linea), p["kind"], " / ".join(x.text.strip() for x in lns) or None,
                              [Evidence("heading", x.page, x.box, x.text.strip(), "ocr", x.conf) for x in lns]))
        sure = o.get("sure")
        sure = float(sure) if isinstance(sure, (int, float)) and not isinstance(sure, bool) else 0.5
        works.append(Work(i + 1, Pos(c.page, c.linea), Pos(*end), Printed(**printed), group,
                          [Evidence(e["field"], e["page"], e["box"], e["text"], e["source"], e["conf"]) for e in ev], ["llm"], sure,
                          sure < 0.75, parts, {}))
    sk = Skeleton(inp.pdf, inp.pdf_id, "", inp.n_pages, dict(inp.page_kinds), works, None, dict(meta or {}))
    return sk.to_json()


# ------------------------------------------------------------------------------------------------------------ the clients


def calls_file() -> Path:
    return LLM / "calls.jsonl"


def n_calls() -> int:
    f = calls_file()
    return sum(1 for ln in f.read_text().splitlines() if ln.strip()) if f.exists() else 0


def log_call(rec: dict) -> None:
    LLM.mkdir(parents=True, exist_ok=True)
    with open(calls_file(), "a") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


@dataclass
class CallResult:
    text: str
    in_tokens: int
    out_tokens: int
    seconds: float
    ok: bool = True
    error: str = ""
    tools: int = 0


def _parse_opencode(out: str) -> tuple[str, int, int, int, int]:
    """(text, input tokens summed over the steps, output+reasoning tokens, steps, input tokens of the first step)."""
    text, tin, tout, steps, first = [], 0, 0, 0, 0
    for ln in out.splitlines():
        try:
            e = json.loads(ln)
        except json.JSONDecodeError:
            continue
        if e.get("type") == "text":
            text.append(e.get("part", {}).get("text", ""))
        elif e.get("type") == "step_finish":
            t = e.get("part", {}).get("tokens", {})
            cur = int(t.get("input", 0)) + int(t.get("cache", {}).get("read", 0)) + int(t.get("cache", {}).get("write", 0))
            tin += cur
            first = first or cur
            steps += 1
            tout += int(t.get("output", 0)) + int(t.get("reasoning", 0))
    return "".join(text), tin, tout, steps, first


def call_model(model: str, prompt: str, label: str, timeout: int = 1800) -> CallResult:
    """One call (counted in ``calls.jsonl`` even when it fails). DeepSeek: ``opencode run --file`` from an empty folder. Haiku:
    ``claude -p`` with no tools and no MCP, the prompt on stdin."""
    if n_calls() >= CALL_CAP:
        raise RuntimeError(f"the cap of {CALL_CAP} calls is reached")
    if model == "haiku" and not os.environ.get("LLM_ALLOW_HAIKU"):
        raise RuntimeError("no more Haiku calls (coordinator's order); set LLM_ALLOW_HAIKU=1 to override")
    scratch = LLM / "scratch"
    scratch.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    env = dict(os.environ)
    err, extra = "", {}
    try:
        if model == "deepseek":
            # no tools: a private server (--standalone), the agent "reader" of a fresh empty temp folder whose opencode.json denies
            # every permission and turns every tool off; the prompt goes in the message (no attachment, so no read tool)
            import shutil
            import tempfile

            work = Path(tempfile.mkdtemp(prefix="ocode_clean_"))
            try:
                (work / "opencode.json").write_text(json.dumps(CLEAN_CONFIG, indent=1))
                cmd = MODELS["deepseek"] + ["--standalone", "--agent", "reader", prompt]
                try:
                    p = subprocess.run(cmd, capture_output=True, text=True, cwd=work, timeout=timeout, env=env)
                except subprocess.TimeoutExpired as te:
                    (LLM / "calls").mkdir(exist_ok=True)
                    (LLM / "calls" / f"{label}.events.jsonl").write_text(te.stdout.decode() if isinstance(te.stdout, bytes) else (te.stdout or ""))
                    raise
            finally:
                shutil.rmtree(work, ignore_errors=True)
            text, tin, tout, steps, first = _parse_opencode(p.stdout)
            tools = tool_events(p.stdout)
            extra = {"steps": steps, "in_first_step": first, "tool_events": len(tools)}
            (LLM / "calls").mkdir(exist_ok=True)
            (LLM / "calls" / f"{label}.events.jsonl").write_text(p.stdout)
            err = p.stderr[-500:] if p.returncode else ""
            if tools:
                err = "TOOL USE: " + ", ".join(tools[:6])
        else:
            env["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] = "60000"
            p = subprocess.run(MODELS["haiku"], input=prompt, capture_output=True, text=True, cwd=scratch, timeout=timeout, env=env)
            text, tin, tout = "", 0, 0
            try:
                d = json.loads(p.stdout)
                (LLM / "calls").mkdir(exist_ok=True)
                (LLM / "calls" / f"{label}.events.jsonl").write_text(p.stdout)
                text = d.get("result") or ""
                u = d.get("usage") or {}
                mu = next(iter((d.get("modelUsage") or {}).values()), {})
                # the top-level usage is the main request; modelUsage can add the client's own side requests
                tin = int(u.get("input_tokens", 0)) + int(u.get("cache_read_input_tokens", 0)) + int(u.get("cache_creation_input_tokens", 0))
                tout = int(u.get("output_tokens", 0))
                extra = {"model_usage_in": int(mu.get("inputTokens", 0)) + int(mu.get("cacheReadInputTokens", 0)) + int(mu.get("cacheCreationInputTokens", 0)),
                         "model_usage_out": int(mu.get("outputTokens", 0)), "cost_usd": d.get("total_cost_usd"), "api_ms": d.get("duration_api_ms")}
                if d.get("is_error"):
                    err = str(d.get("result"))[:300]
            except json.JSONDecodeError:
                err = (p.stdout[-300:] + p.stderr[-300:])
        ok = bool(text.strip()) and not err
    except subprocess.TimeoutExpired:
        text, tin, tout, ok, err = "", 0, 0, False, f"timeout {timeout}s"
    sec = time.perf_counter() - t0
    log_call({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "model": model, "label": label, "seconds": round(sec, 1), "in": tin, "out": tout,
              "ok": ok, "error": err[:200], **extra})
    return CallResult(text, tin, tout, sec, ok, err, int(extra.get("tool_events", 0)))


# ------------------------------------------------------------------------------------------------------------ one book


def decoder_fallback(pdf_id: str) -> dict | None:
    """The decoder's skeleton (the seen run for the blind books); for a dev book only its starts (lobo39), no printed fields."""
    f = RUNS / "seen39" / f"{pdf_id}.skel.json"
    if f.exists():
        return json.loads(f.read_text())
    return None


def run_book(pdf_id: str, model: str, tag: str = "", replay: bool = False, out_name: str | None = None, reuse: bool = False) -> dict:
    """One book, one model. ``replay``: no call, the stored raw answers are read again (after a change of the assembler code only)."""
    inp = load_input(pdf_id)
    wins = make_windows(inp)
    d = LLM / "calls"
    d.mkdir(parents=True, exist_ok=True)
    stats = {"pdf_id": pdf_id, "model": model, "windows": len(wins), "calls": 0, "attempts": [], "in_tokens": 0, "out_tokens": 0, "seconds": 0.0,
             "repairs": [], "fallback": False, "errors": [], "cands": len(inp.cands)}
    answers, prev = [], None
    for w in wins:
        base = window_prompt(inp, w, prev)
        stats["prompt_tokens_est"] = stats.get("prompt_tokens_est", 0) + est_tokens(base)
        prompt, ans, errors = base, None, []
        for attempt in (1, 2):
            if attempt == 2:
                prompt = base + ("\n\n## Your previous answer was INVALID\nProblems found by the checker:\n- " + "\n- ".join(errors[:12]) +
                                 "\nAnswer again with the complete corrected JSON object only.\n")
            label = f"{pdf_id}.{model}{tag}.w{w.k}.a{attempt}"
            (d / f"{label}.prompt.txt").write_text(prompt)
            rf, ef = d / f"{label}.raw.txt", d / f"{label}.events.jsonl"
            if replay:
                if not rf.exists():
                    errors = ["no stored answer"]
                    break
                r = CallResult(rf.read_text(), 0, 0, 0.0, True)
            elif reuse and rf.exists() and ef.exists() and not tool_events(ef.read_text()):
                r = CallResult(rf.read_text(), 0, 0, 0.0, True)  # a clean stored answer: no new call
                stats.setdefault("reused", []).append(label)
            else:
                r = call_model(model, prompt, label)
                rf.write_text(r.text)
                if r.tools:
                    stats["tool_invalid"] = True
                    stats["errors"].append({"window": w.k, "attempt": attempt, "errors": [r.error]})
                    (LLM / "stats").mkdir(exist_ok=True)
                    (LLM / "stats" / f"{pdf_id}.{model}{tag}.INVALID.json").write_text(json.dumps(stats, indent=1))
                    raise ToolUse([r.error])
            stats["calls"] += 1
            stats["in_tokens"] += r.in_tokens
            stats["out_tokens"] += r.out_tokens
            stats["seconds"] += r.seconds
            try:
                if not r.ok and not r.text.strip():
                    raise Invalid([f"the call failed: {r.error}"])
                clean, repairs = validate(parse_json(r.text), inp, w, prev["start"] if prev else None)
                ans = clean
                stats["repairs"] += repairs
                stats["attempts"].append(attempt)
                break
            except Invalid as e:
                errors = e.errors
                stats["errors"].append({"window": w.k, "attempt": attempt, "errors": e.errors[:8]})
        if ans is None:
            stats["fallback"] = True
            break
        answers.append(ans)
        last = ans["works"][-1]
        lines = inp.lines()
        prev = {"start": last["start"] if not last["cont"] else (prev or {}).get("start"),
                "title": " / ".join(lines[x].text for x in last["title"]) if last["title"] else ""}
    out_dir = LLM / "skel" / (out_name or f"{model}{tag}")
    out_dir.mkdir(parents=True, exist_ok=True)
    if stats["fallback"]:
        fb = decoder_fallback(pdf_id)
        stats["fallback_source"] = "seen39 skeleton" if fb else "none (dev book: the decoder LOBO starts only)"
        if fb:
            (out_dir / f"{pdf_id}.skel.json").write_text(json.dumps(fb, ensure_ascii=False))
    else:
        secs = stats["seconds"]
        if replay and (LLM / "stats" / f"{pdf_id}.{model}{tag}.json").exists():
            secs = json.loads((LLM / "stats" / f"{pdf_id}.{model}{tag}.json").read_text())["seconds"]
        sk = to_skeleton(inp, merge_windows(answers), {"llm_seconds": round(secs, 1)})
        (out_dir / f"{pdf_id}.skel.json").write_text(json.dumps(sk, ensure_ascii=False))
    if not replay:
        (LLM / "stats").mkdir(exist_ok=True)
        (LLM / "stats" / f"{pdf_id}.{model}{tag}.json").write_text(json.dumps(stats, indent=1))
    return stats


# ------------------------------------------------------------------------------------------------------------ the one-work Chopin sample


def onework_sample(n: int = 20) -> list[dict]:
    """``n`` files of the test half of the one-work Chopin files, chosen by code (every k-th of the file list sorted by id)."""
    from lab.skeleton.evaluate import onework_split

    _, test = onework_split()
    test = sorted(test, key=lambda f: f["pdf_id"])
    step = max(len(test) // n, 1)
    return test[::step][:n]


def prepare_onework(files: list[dict]) -> None:
    for f in files:
        pid = f["pdf_id"]
        if (LLM / "inputs" / f"{pid}.json").exists():
            continue
        from aitu_backend.skeleton.signals import BookSignals
        from aitu_backend.skeleton.text import CachedReader, load_cache

        book = BookSignals.from_json(json.loads((RUNS / "signals" / f"{pid}.json").read_text()))
        reader = CachedReader(load_cache(RUNS / "ocr_cache" / f"{pid}.json"))
        save_input(build_input(pid, f["pdf"], book, reader))


# ------------------------------------------------------------------------------------------------------------ CLI


def main(argv: list[str] | None = None) -> None:
    from concurrent.futures import ThreadPoolExecutor

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("prepare")
    s.add_argument("--workers", type=int, default=4)
    s = sub.add_parser("inputs")
    s.add_argument("--books", nargs="*")
    s = sub.add_parser("run")
    s.add_argument("--model", required=True, choices=list(MODELS))
    s.add_argument("--books", nargs="+", required=True)
    s.add_argument("--jobs", type=int, default=3)
    s.add_argument("--tag", default="")
    s.add_argument("--replay", action="store_true", help="no call: read the stored raw answers again")
    s.add_argument("--out-name", default=None)
    s.add_argument("--reuse", action="store_true", help="a stored answer whose events log shows no tool is used again instead of a call")
    s = sub.add_parser("onework-inputs")
    s.add_argument("--n", type=int, default=20)
    a = ap.parse_args(argv)
    if a.cmd == "prepare":
        prepare_blind(a.workers)
    elif a.cmd == "inputs":
        for b in books_of():
            if a.books and b["pdf_id"] not in a.books:
                continue
            inp = build_input(b["pdf_id"], b["pdf"])
            save_input(inp)
            print(b["pdf_id"], len(inp.cands))
    elif a.cmd == "onework-inputs":
        files = onework_sample(a.n)
        prepare_onework(files)
        print("\n".join(f["pdf_id"] for f in files))
    elif a.cmd == "run":
        with ThreadPoolExecutor(a.jobs) as ex:
            futs = {b: ex.submit(run_book, b, a.model, a.tag, a.replay, a.out_name, a.reuse) for b in a.books}
            for b, fu in futs.items():
                try:
                    st = fu.result()
                    print(f"{b}: calls {st['calls']} attempts {st['attempts']} fallback {st['fallback']} in {st['in_tokens']} out {st['out_tokens']} "
                          f"{st['seconds']:.0f}s repairs {len(st['repairs'])}", flush=True)
                except Exception as e:  # noqa: BLE001
                    print(f"{b}: FAILED {e!r}", flush=True)


if __name__ == "__main__":
    main()


# ------------------------------------------------------------------------------------------------------------ scoring

FIELD_NAMES = ("title", "subtitle", "opus", "number", "key", "composer", "other", "group")


def row_of_skeleton(sk: dict, truth: dict) -> dict:
    from lab.skeleton.evaluate import score_skeleton

    r = score_skeleton(sk, truth)
    b = r["book"]
    return {"n_true": b.n_truth, "n_pred": b.n_pred, "tp": b.tp, "false": list(b.false_splits), "missed": list(b.missed),
            "p_true": r["pp_true"], "p_pred": r["pp_pred"], "p_tp": r["pp_tp"], "p_tp_parent": r["pp_tp_parent"],
            "found": r["n"], "e2e": r["e2e"], "ok": {f: r[f"ok_{f}"] for f in FIELD_NAMES}, "ev_fields": r["ev_fields"], "ev_with": r["ev_with"],
            "kinds": [b.kinds_ok, b.kinds_total], "review": r["review"], "bad": r["bad"]}


def row_of_lobo(r: dict) -> dict:
    s = r["score"]
    return {"n_true": s["n_truth"], "n_pred": s["n_pred"], "tp": s["tp"], "false": [tuple(x) for x in s["false_splits"]],
            "missed": [tuple(x) for x in s["missed"]], "p_true": r["parts"]["true"], "p_pred": r["parts"]["pred"], "p_tp": r["parts"]["tp"],
            "p_tp_parent": r["parts"]["tp_parent"], "found": r["n_exact"], "e2e": r["ok_title"],
            "ok": {f: r["fok"][f] for f in FIELD_NAMES}, "ev_fields": None, "ev_with": None, "kinds": [s["kinds_ok"], s["kinds_total"]],
            "review": r["review"], "bad": r["bad"]}


def decoder_rows(books: list[dict]) -> dict[str, dict]:
    """The decoder on the same books: dev = LOBO (runs/lobo39/final.json), seen = the shipped weights (runs/seen39)."""
    from lab.skeleton import evaluate as ev

    out = {}
    lobo = {r["hold"]: r for r in json.loads((RUNS / "lobo39" / "final.json").read_text()) if r["hold"] != "ALL"}
    for b in books:
        pid = b["pdf_id"]
        if b["split"] == "blind":
            f = RUNS / "seen39" / f"{pid}.skel.json"
            out[pid] = row_of_skeleton(json.loads(f.read_text()), ev.load_truth(pid, "blind"))
        elif pid in lobo:
            out[pid] = row_of_lobo(lobo[pid])
    return out


def model_rows(model_dir: str, books: list[dict]) -> dict[str, dict]:
    from lab.skeleton import evaluate as ev

    out = {}
    for b in books:
        f = LLM / "skel" / model_dir / f"{b['pdf_id']}.skel.json"
        if f.exists():
            out[b["pdf_id"]] = row_of_skeleton(json.loads(f.read_text()), ev.load_truth(b["pdf_id"], "blind" if b["split"] == "blind" else "dev"))
    return out


def _pr(tp, n_pred, n_true):
    return (tp / n_pred if n_pred else 1.0, tp / n_true if n_true else 1.0)


def summarize(rows: dict[str, dict]) -> dict:
    ids = list(rows)
    R = [rows[i] for i in ids]
    s = lambda k: sum(r[k] for r in R)  # noqa: E731
    P, Rc = _pr(s("tp"), s("n_pred"), s("n_true"))
    per = [_pr(r["tp"], r["n_pred"], r["n_true"]) for r in R]
    pp = [(r["p_tp"] / r["p_pred"] if r["p_pred"] else 1.0, r["p_tp"] / r["p_true"] if r["p_true"] else 1.0) for r in R]
    return {"P": P, "R": Rc, "P_avg": sum(p for p, _ in per) / len(per), "R_avg": sum(r_ for _, r_ in per) / len(per),
            "n_true": s("n_true"), "n_pred": s("n_pred"), "tp": s("tp"), "false": sum(len(r["false"]) for r in R),
            "missed": sum(len(r["missed"]) for r in R),
            "pP": s("p_tp") / max(s("p_pred"), 1), "pR": s("p_tp") / max(s("p_true"), 1), "pPar": s("p_tp_parent") / max(s("p_pred"), 1),
            "pRPar": s("p_tp_parent") / max(s("p_true"), 1), "pP_avg": sum(p for p, _ in pp) / len(pp), "pR_avg": sum(r_ for _, r_ in pp) / len(pp),
            "e2e": s("e2e"), "found": s("found"), "fields": {f: sum(r["ok"][f] for r in R) / max(s("found"), 1) for f in FIELD_NAMES},
            "ev": (sum(r["ev_with"] for r in R if r["ev_with"] is not None), sum(r["ev_fields"] for r in R if r["ev_fields"] is not None)),
            "kinds": sum(r["kinds"][0] for r in R) / max(sum(r["kinds"][1] for r in R), 1)}


def format_compare(books: list[dict], methods: dict[str, dict[str, dict]]) -> str:
    names = list(methods)
    lines = []
    w = 44
    lines.append("WORKS  P/R (tp / predicted / true)")
    lines.append(f"{'book':{w}s} " + " | ".join(f"{n:>22s}" for n in names))
    for b in books:
        pid = b["pdf_id"]
        cells = []
        for n in names:
            r = methods[n].get(pid)
            if r is None:
                cells.append(f"{'-':>22s}")
                continue
            p, rc = _pr(r["tp"], r["n_pred"], r["n_true"])
            cells.append(f"{p:5.3f}/{rc:5.3f} {r['tp']:3d}/{r['n_pred']:3d}/{r['n_true']:3d}")
        lines.append(f"{pid[:w]:{w}s} " + " | ".join(cells))
    lines.append("")
    lines.append("PARTS  P/R exact start (with the right parent in brackets: P/R)  [parts true]")
    for b in books:
        pid = b["pdf_id"]
        cells = []
        for n in names:
            r = methods[n].get(pid)
            if r is None:
                cells.append(f"{'-':>26s}")
                continue
            p = r["p_tp"] / r["p_pred"] if r["p_pred"] else 1.0
            rc = r["p_tp"] / r["p_true"] if r["p_true"] else 1.0
            pp = r["p_tp_parent"] / r["p_pred"] if r["p_pred"] else 1.0
            rp = r["p_tp_parent"] / r["p_true"] if r["p_true"] else 1.0
            cells.append(f"{p:4.2f}/{rc:4.2f} ({pp:4.2f}/{rp:4.2f}) [{r['p_true']:3d}]")
        lines.append(f"{pid[:w]:{w}s} " + " | ".join(cells))
    lines.append("")
    lines.append("END-TO-END (start and title right) / true works;  fields right at the works found exactly: title subtitle opus number key composer other group")
    for b in books:
        pid = b["pdf_id"]
        cells = []
        for n in names:
            r = methods[n].get(pid)
            if r is None:
                cells.append("-")
                continue
            cells.append(f"{r['e2e']:3d}/{r['n_true']:3d} " + " ".join(f"{r['ok'][f]:3d}" for f in FIELD_NAMES) + f" of {r['found']:3d}")
        lines.append(f"{pid[:w]:{w}s} " + " | ".join(cells))
    lines.append("")
    lines.append("POOLED and AVERAGE over books")
    for n in names:
        S = summarize({k: v for k, v in methods[n].items() if k in {b['pdf_id'] for b in books}})
        lines.append(f"{n:12s} works pooled P {S['P']:.3f} R {S['R']:.3f} (false {S['false']}, missed {S['missed']}, true {S['n_true']}) | average P {S['P_avg']:.3f} R {S['R_avg']:.3f} | "
                     f"parts P {S['pP']:.3f} R {S['pR']:.3f}; parent P {S['pPar']:.3f} R {S['pRPar']:.3f}; avg P {S['pP_avg']:.3f} R {S['pR_avg']:.3f} | "
                     f"e2e {S['e2e']}/{S['n_true']} = {S['e2e'] / max(S['n_true'], 1):.3f} | " +
                     " ".join(f"{f} {v:.2f}" for f, v in S["fields"].items()) +
                     (f" | evidence {S['ev'][0]}/{S['ev'][1]}" if S["ev"][1] else ""))
    return "\n".join(lines)


def cmd_score(models: list[str], which: str) -> str:
    books = [b for b in books_of() if which == "all" or (b["split"] == "blind") == (which == "seen")]
    methods = {m: model_rows(m, books) for m in models}
    methods["decoder"] = decoder_rows(books)
    return format_compare(books, methods)


# ------------------------------------------------------------------------------------------------------------ errors


def error_report(model_dir: str, which: str = "all") -> str:
    """Every wrong work start of a model: what it said, what the truth says, and what the input held at that place."""
    from lab.skeleton import evaluate as ev

    out = []
    for b in books_of():
        if which != "all" and (b["split"] == "blind") != (which == "seen"):
            continue
        pid = b["pdf_id"]
        f = LLM / "skel" / model_dir / f"{pid}.skel.json"
        if not f.exists():
            continue
        sk = json.loads(f.read_text())
        t = ev.load_truth(pid, "blind" if b["split"] == "blind" else "dev")
        inp = load_input(pid)
        byp = {(c.page, c.linea): c for c in inp.cands}
        tw = {ev._pos(w["start"]): w for w in t["works"]}
        tparts = {ev._pos(p["start"]): (ev._pos(w["start"]), p) for w in t["works"] for p in w.get("parts") or []}
        pw = {ev._pos(w["start"]): w for w in sk["works"]}
        ppart = {ev._pos(p["start"]): (ev._pos(w["start"]), p) for w in sk["works"] for p in w.get("parts") or []}

        def lines_of(pos):
            c = byp.get(pos)
            return " | ".join(ln.text for ln in c.lines)[:150] if c else "(not a candidate: the shortlist missed it)"

        errs = []
        for pos, w in sorted(pw.items()):
            if pos not in tw:
                tr = f"a part of the work at {tparts[pos][0]} ({str(tparts[pos][1].get('heading'))[:40]!r})" if pos in tparts else "no start"
                errs.append(f"  FALSE  p{pos[0]}.l{pos[1]}: said work {w['printed']['title']!r} sure {w['confidence']}; truth: {tr}; text: {lines_of(pos)}")
        for pos, w in sorted(tw.items()):
            if pos not in pw:
                said = f"part of work {ppart[pos][0]}" if pos in ppart else "nothing"
                errs.append(f"  MISSED p{pos[0]}.l{pos[1]}: truth {w['heading'][:70]!r} group {w.get('group')!r}; said: {said}; text: {lines_of(pos)}")
        out.append(f"== {pid}: {len(errs)} work-start errors")
        out += errs
    return "\n".join(out)


# ------------------------------------------------------------------------------------------------------------ audit of the inputs


def audit_inputs(pdf_ids: list[str]) -> dict:
    """Is anything in a prompt derived from its truth? Three code checks: (1) the stored input equals a fresh rebuild from the signals and
    the OCR cache alone (``build_input`` imports no truth, label or decoder code; checked on its source); (2) no heading, title, group
    or part heading of the truth of ANY of the 21 books (12+ characters, normalized) occurs in the static part of the prompt or in
    its header; (3) the prompt names no split, truth, label or decoder word. The layout model that shortlists the candidates is
    trained on the dev books: reported, not a text."""
    import inspect

    from lab import skeleton as _  # noqa: F401
    from lab.skeleton import evaluate as ev
    from lab.skeleton.fieldseval import _norm

    out: dict = {"rebuild_equal": {}, "static_hits": [], "word_hits": {}, "source_hits": []}
    src = inspect.getsource(src_build_input) + inspect.getsource(load_book)
    out["source_hits"] = [w for w in ("truth", "labels", "evaluate", "decoder", "dec.", "split_book", "lobo") if re.search(rf"\b{re.escape(w)}", src)]
    strings: set[str] = set()
    for b in books_of():
        t = ev.load_truth(b["pdf_id"], "blind" if b["split"] == "blind" else "dev")
        for w in t["works"]:
            for v in [w.get("heading"), w.get("group")] + [p.get("heading") for p in w.get("parts") or []]:
                for piece in (v or "").split(" / ") + [v or ""]:
                    n = _norm(piece)
                    if n and len(n) >= 12:
                        strings.add(n)
    out["n_truth_strings"] = len(strings)
    static = _norm(PROMPT_TASK) or ""
    out["static_hits"] = sorted(s for s in strings if s in static)[:10]
    books = {b["pdf_id"]: b for b in books_of()}
    for pid in pdf_ids:
        f = LLM / "inputs" / f"{pid}.json"
        stored = json.loads(f.read_text())
        pdf = stored["pdf"]
        if pid in books:
            fresh = build_input(pid, pdf)
        else:
            from aitu_backend.skeleton.signals import BookSignals
            from aitu_backend.skeleton.text import CachedReader, load_cache

            book = BookSignals.from_json(json.loads((RUNS / "signals" / f"{pid}.json").read_text()))
            fresh = build_input(pid, pdf, book, CachedReader(load_cache(RUNS / "ocr_cache" / f"{pid}.json")))
        tmp = LLM / "scratch" / "audit"
        tmp.mkdir(parents=True, exist_ok=True)
        meta = {"cands": [{"id": c.id, "page": c.page, "linea": c.linea, "cues": c.cues, "lines": [ln.__dict__ for ln in c.lines]} for c in fresh.cands]}
        out["rebuild_equal"][pid] = json.loads(json.dumps(meta["cands"])) == stored["cands"]
        prompt = (LLM / "inputs" / f"{pid}.prompt.txt").read_text()
        head = prompt[prompt.index("## The book"):prompt.index("## Candidates")]
        hits = [s for s in strings if s in (_norm(head) or "")]
        words = [w for w in ("truth", "label", "decoder", "blind", "heldout", "held-out", "dev ") if re.search(rf"\b{w}", head, re.I)]
        out["word_hits"][pid] = {"header_truth_hits": hits[:3], "words": words}
    return out


def clean_report(model: str = "deepseek", books: list[str] | None = None) -> dict:
    """For every answer a DeepSeek skeleton was built from: does its events log exist and hold no tool event? The answers used are the
    attempts of ``stats/<book>.<model>.json`` (the last attempt of each window)."""
    out = {}
    ids = books or [b["pdf_id"] for b in books_of()]
    for pid in ids:
        sf = LLM / "stats" / f"{pid}.{model}.json"
        if not sf.exists():
            out[pid] = "no stats"
            continue
        st = json.loads(sf.read_text())
        res = []
        for k in range(1, st["windows"] + 1):
            used = max((int(f.name.split(".a")[-1].split(".")[0]) for f in (LLM / "calls").glob(f"{pid}.{model}.w{k}.a*.raw.txt")), default=0)
            ef = LLM / "calls" / f"{pid}.{model}.w{k}.a{used}.events.jsonl"
            res.append("MISSING" if not ef.exists() else ("TOOLS:" + ",".join(tool_events(ef.read_text()))) if tool_events(ef.read_text()) else "clean")
        out[pid] = res
    return out
