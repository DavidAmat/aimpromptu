"""Task 3.11: the structure reader of ``src`` replayed on the stored clean answers of the trial (no LLM call).

    cd aitu-backend && PYTHONPATH=ocr:src taskset -c 16-31 .venv/bin/python -m lab.skeleton.structure_eval COMMAND

    equal      the input and the prompt that ``src`` builds from the decoder's own split result are the stored ones (21 books)
    fields     the field sources on the 16 DEV books; the 5 seen books reported with the frozen choice
    flags      the review flags: LLM against the decoder starts

The answers come from ``runs/llm/calls/<book>.deepseek.w<k>.a<n>.raw.txt`` (the clean runs: ``tainted`` files are never read).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from aitu_backend.skeleton.model import Skeleton, derive_from_path, parse_file_hint
from aitu_backend.skeleton.split import default_model, split_book
from aitu_backend.skeleton.structure import build_input, make_windows, window_prompt
from aitu_backend.skeleton.structure_fields import FIELD_ORDER, FIELD_SOURCE, SOURCES, build_works
from aitu_backend.skeleton.structure_reader import read_structure
from lab.skeleton import evaluate as ev
from lab.skeleton import llm_split as L

CALLS = L.LLM / "calls"


class ReplayReader:
    """Gives the stored raw answers of a book in the order they were asked (window 1 attempt 1, ...)."""

    def __init__(self, pdf_id: str, model: str = "deepseek"):
        files = [f for f in CALLS.glob(f"{pdf_id}.{model}.w*.a*.raw.txt")]
        key = lambda f: tuple(int(x[1:]) for x in f.name.split(".")[-4:-2])  # noqa: E731  (w<k>, a<n>)
        self.files = sorted(files, key=key)
        self.i = 0
        self.prompt_mismatch = 0

    def ask(self, prompt: str) -> str:
        f = self.files[self.i]
        self.i += 1
        stored = f.with_name(f.name.replace(".raw.txt", ".prompt.txt"))
        if stored.exists() and stored.read_text() != prompt:
            self.prompt_mismatch += 1
        return f.read_text()


def load(pid: str, pdf: str):
    """(book signals, SplitResult of the decoder from the cached OCR, input) of a book."""
    book, reader = L.load_book(pid)
    hint = parse_file_hint(pdf)
    res = split_book(book, reader, default_model(), hint=hint)
    return book, res, build_input(book, res, str(Path(pdf)))


def decoder_starts(pid: str, blind: bool) -> list[tuple[int, int]]:
    if blind:
        sk = json.loads((L.RUNS / "seen39" / f"{pid}.skel.json").read_text())
        return [(w["start"]["page"], w["start"]["linea"]) for w in sk["works"]]
    rows = {r["hold"]: r for r in json.loads((L.RUNS / "lobo39" / "final.json").read_text()) if r["hold"] != "ALL"}
    return [tuple(s[0]) for s in rows[pid]["starts"] if s[1] == "work"]


def make_skeleton(pid: str, pdf: str, source: dict[str, str], cache: dict) -> Skeleton:
    if pid not in cache:
        book, res, inp = load(pid, pdf)
        rr = ReplayReader(pid)
        run = read_structure(inp, rr)
        if rr.prompt_mismatch:
            print(f"WARNING {pid}: {rr.prompt_mismatch} prompts differ from the ones that were sent", file=sys.stderr)
        cache[pid] = (book, res, inp, run.answer)
    book, res, inp, answer = cache[pid]
    rel = Path(pdf)
    works = build_works(inp, answer, res, book, parse_file_hint(pdf), str(rel.parent) if str(rel.parent) != "." else "", derive_from_path(rel),
                        decoder_starts(pid, L.is_blind(pid)), source)
    return Skeleton(pdf, pid, "", book.n_pages, dict(res.page_kinds), works, parse_file_hint(pdf))


def rows_for(books: list[dict], source: dict[str, str], cache: dict) -> dict[str, dict]:
    out = {}
    for b in books:
        sk = make_skeleton(b["pdf_id"], b["pdf"], source, cache).to_json()
        out[b["pdf_id"]] = L.row_of_skeleton(sk, ev.load_truth(b["pdf_id"], "blind" if b["split"] == "blind" else "dev"))
    return out


def cmd_equal() -> None:
    bad = 0
    for b in L.books_of():
        pid = b["pdf_id"]
        book, res, inp = load(pid, b["pdf"])
        stored = L.load_input(pid)
        same_c = json.dumps(inp.to_json()["cands"], sort_keys=True) == json.dumps(stored.to_json()["cands"], sort_keys=True)
        wins = make_windows(inp)
        same_w = [(w.lo, w.hi) for w in wins] == [(w.lo, w.hi) for w in make_windows(stored)]
        stored_prompt = (L.LLM / "inputs" / f"{pid}.prompt.txt").read_text()
        # one window: the whole prompt is the stored file; several: the first window's prompt is compared with the lab's own (same code)
        same_p = (window_prompt(inp, wins[0]) == stored_prompt) if len(wins) == 1 else (
            window_prompt(inp, wins[0]) == window_prompt(stored, make_windows(stored)[0]))
        ok = same_c and same_w and same_p
        bad += not ok
        print(f"{pid:46s} cands {len(inp.cands):4d} cands_equal {same_c} windows_equal {same_w} prompt_equal {same_p}")
    print("ALL EQUAL" if not bad else f"{bad} DIFFER")


def cmd_fields() -> None:
    books = L.books_of()
    dev = [b for b in books if b["split"] != "blind"]
    seen = [b for b in books if b["split"] == "blind"]
    cache: dict = {}
    variants = {s: rows_for(dev, {f: s for f in FIELD_ORDER}, cache) for s in SOURCES}
    print("DEV 16: works found exactly, fields right (sum over books) per source")
    best = {}
    for f in FIELD_ORDER:
        tot = {s: sum(r["ok"][f] for r in variants[s].values()) for s in SOURCES}
        n = sum(r["found"] for r in variants["llm"].values())
        # the choice: the best source on dev; a tie goes to the LLM (the source the trial measured)
        best[f] = max(SOURCES, key=lambda s: (tot[s], s == "llm"))
        print(f"  {f:9s} " + "  ".join(f"{s} {tot[s]}" for s in SOURCES) + f"  of {n}  -> {best[f]}")
    print("CHOSEN:", json.dumps(best))
    print("FROZEN in the code:", json.dumps(FIELD_SOURCE))
    src = best if "--chosen" in sys.argv else FIELD_SOURCE
    dec_dev = L.decoder_rows(dev)
    dec_seen = L.decoder_rows(seen)
    for name, bs, dec in (("DEV 16", dev, dec_dev), ("SEEN 5", seen, dec_seen)):
        ll = rows_for(bs, {f: "llm" for f in FIELD_ORDER}, cache)
        hy = rows_for(bs, src, cache)
        S = {"decoder": L.summarize(dec), "llm": L.summarize(ll), "hybrid": L.summarize(hy)}
        print(f"\n{name}: fields right at the works found exactly (fraction), works P/R, parts P/R, e2e")
        print(f"  {'':8s} " + " ".join(f"{f[:8]:>8s}" for f in FIELD_ORDER) + "   works P/R     parts P/R     e2e")
        for k, v in S.items():
            print(f"  {k:8s} " + " ".join(f"{v['fields'][f]:8.3f}" for f in FIELD_ORDER) +
                  f"   {v['P']:.3f}/{v['R']:.3f}  {v['pP']:.3f}/{v['pR']:.3f}  {v['e2e']}/{v['n_true']}")
        ev_ok = (sum(r["ev_with"] for r in hy.values()), sum(r["ev_fields"] for r in hy.values()))
        print(f"  hybrid evidence {ev_ok[0]}/{ev_ok[1]}")
    (L.LLM / "structure_fields_cache.json").write_text(json.dumps({"chosen": best}))


def cmd_flags() -> None:
    books = L.books_of()
    cache: dict = {}
    tot_w = tot_f = 0
    wrong = {"liszt__dances_for_piano_i": [(28, 1)], "mozart__sonatas": [(1, 1)], "schumman__piano_works_4": [(239, 1)]}
    caught = []
    for b in books:
        pid = b["pdf_id"]
        sk = make_skeleton(pid, b["pdf"], FIELD_SOURCE, cache)
        n = len(sk.works)
        f = [w for w in sk.works if "decoder_disagrees" in w.signals]
        tot_w += n
        tot_f += len(f)
        d = decoder_starts(pid, b["split"] == "blind")
        st = [(w.start.page, w.start.linea) for w in sk.works]
        extra = [p for p in st if p not in set(d)]
        miss = [p for p in d if p not in set(st)]
        for p in wrong.get(pid, []):
            by_start = {(w.start.page, w.start.linea): w for w in sk.works}
            if p in by_start:  # a false start: caught when its own work is flagged
                hit = "decoder_disagrees" in by_start[p].signals
            else:  # a missed start: caught when the decoder has it and so the LLM work that holds it is flagged
                hit = p in set(d) and any("decoder_disagrees" in w.signals and (w.start.page, w.start.linea) <= p <= (w.end.page, w.end.linea) for w in sk.works)
            caught.append((pid, p, hit))
        if extra or miss:
            print(f"{pid:44s} works {n:3d} flagged {len(f):2d}  LLM-only starts {extra[:5]}  decoder-only starts {miss[:5]}")
    print(f"flagged works {tot_f} of {tot_w}")
    print("the wrong LLM starts:", caught)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["equal", "fields", "flags"])
    ap.add_argument("--chosen", action="store_true")
    a, _ = ap.parse_known_args()
    {"equal": cmd_equal, "fields": cmd_fields, "flags": cmd_flags}[a.cmd]()


if __name__ == "__main__":
    main()
