"""Score the output of the engines (JSONL of ``run_<engine>.py``) against a truth JSONL (pure Python, no OCR).

    cd aitu-backend && PYTHONPATH=ocr:src .venv/bin/python -m lab.skeleton.ocrcmp.score --truth truth.jsonl \
        --runs runs/d200/*.jsonl [--label d200] [--errors] [--json out.json]

Truth: one JSON per line ``{"id", "heading", "opus", "number", "title"}`` (any field may be null: it is then not scored).
An output id ``X#page`` (a whole page) is scored against the truth of ``X`` and reported apart (kind ``page``).
Per engine and kind: the opus and the number match (exact, after ``parse_heading``; only the truth that has the field),
both together, the title-word recall (truth title words found, a 5-letter prefix counts), the character error rate (truth
``heading`` against the best matching piece of the OCR text, lowercase, ``cer_in``: extra text such as a tempo word does not
count; only truth that has a heading), seconds per crop
(mean, median, p90) and the load time of the ``.meta.json`` next to the run file.
"""

from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path

from .heading import norm_words, parse_heading, roman_to_int


def lev(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def cer(truth: str, hyp: str) -> float:
    t, h = " ".join(truth.lower().split()), " ".join(hyp.lower().split())
    return lev(t, h) / max(1, len(t))


def cer_in(truth: str, hyp: str) -> float:
    """Error rate of the truth heading against the best matching piece of the OCR text (the OCR text may hold more: a tempo
    word, a page number): the smallest edit distance between the truth and any substring of the text, over the truth length."""
    t, h = " ".join(truth.lower().split()), " ".join(hyp.lower().split())
    prev = [0] * (len(h) + 1)  # Sellers: the match may start anywhere in h
    for i, ct in enumerate(t, 1):
        cur = [i]
        for j, ch in enumerate(h, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ct != ch)))
        prev = cur
    return min(prev) / max(1, len(t))


def norm_opus(v) -> str | None:
    if v is None:
        return None
    s = str(v).strip().lower()
    return s


def norm_number(v) -> str | None:
    if v is None:
        return None
    s = str(v).strip()
    if s.isdigit():
        return str(int(s))
    r = roman_to_int(s)
    return str(r) if r else s


def title_recall(truth_title: str | None, hyp_text: str) -> float | None:
    tw = norm_words(truth_title or "")
    if not tw:
        return None
    hw = norm_words(hyp_text)
    hit = sum(1 for t in tw if any(w == t or (len(t) >= 5 and w[:5] == t[:5]) for w in hw))
    return hit / len(tw)


def text_of(rec: dict) -> str:
    return " / ".join(ln["text"] for ln in rec.get("lines", []))


def load_jsonl(p: str | Path) -> list[dict]:
    return [json.loads(ln) for ln in Path(p).read_text().splitlines() if ln.strip()]


def score_run(truth: dict[str, dict], recs: list[dict]) -> dict[str, dict]:
    """Per kind ('heading' | 'page'): counts and lists. Records without a truth are skipped."""
    out: dict[str, dict] = {}
    for rec in recs:
        kind = "page" if rec["id"].endswith("#page") else "heading"
        base = rec["id"].removesuffix("#page")
        t = truth.get(base)
        if t is None:
            continue
        o = out.setdefault(kind, {"n": 0, "opus": [0, 0], "number": [0, 0], "both": [0, 0], "title": [], "cer": [], "seconds": [],
                                  "errors": []})
        text = text_of(rec)
        p = parse_heading(text)
        o["n"] += 1
        o["seconds"].append(rec["seconds"])
        ok_o = ok_n = None
        if t.get("opus") is not None:
            ok_o = p["opus"] is not None and p["opus"].split()[0] == norm_opus(t["opus"])
            o["opus"][0] += ok_o
            o["opus"][1] += 1
        if t.get("number") is not None:
            ok_n = p["number"] == norm_number(t["number"])
            o["number"][0] += ok_n
            o["number"][1] += 1
        if ok_o is not None or ok_n is not None:
            both = all(x for x in (ok_o, ok_n) if x is not None)
            o["both"][0] += both
            o["both"][1] += 1
            if not both:
                o["errors"].append({"id": base, "truth": {"opus": t.get("opus"), "number": t.get("number")},
                                    "read": {"opus": p["opus"], "number": p["number"]}, "text": text[:160]})
        r = title_recall(t.get("title"), text)
        if r is not None:
            o["title"].append(r)
        if t.get("heading"):
            o["cer"].append(cer_in(t["heading"], text))
    return out


def fmt_rate(pair: list[int]) -> str:
    return f"{pair[0]}/{pair[1]} ({100 * pair[0] / pair[1]:.0f}%)" if pair[1] else "-"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--truth", required=True)
    ap.add_argument("--runs", nargs="+", required=True)
    ap.add_argument("--label", default="")
    ap.add_argument("--errors", action="store_true", help="print each crop where opus or number did not match")
    ap.add_argument("--json", default=None, help="write the numbers (and the errors) here")
    a = ap.parse_args()
    truth = {r["id"]: r for r in load_jsonl(a.truth)}
    rows, dump = [], {}
    for run in a.runs:
        recs = load_jsonl(run)
        meta_f = Path(run + ".meta.json")
        meta = json.loads(meta_f.read_text()) if meta_f.exists() else {}
        engine = recs[0]["engine"] if recs else Path(run).stem
        for kind, o in sorted(score_run(truth, recs).items()):
            sec = o["seconds"]
            rows.append([f"{a.label} {engine}".strip(), kind, str(o["n"]), fmt_rate(o["opus"]), fmt_rate(o["number"]), fmt_rate(o["both"]),
                         f"{100 * statistics.mean(o['title']):.0f}%" if o["title"] else "-",
                         f"{100 * statistics.mean(o['cer']):.0f}%" if o["cer"] else "-",
                         f"{statistics.mean(sec):.3f}", f"{statistics.median(sec):.3f}",
                         f"{sorted(sec)[int(0.9 * (len(sec) - 1))]:.3f}", f"{meta.get('load_seconds', '-')}"])
            dump[f"{a.label} {engine} {kind}"] = {k: v for k, v in o.items() if k != "seconds"} | {"seconds_mean": statistics.mean(sec),
                                                                                                    "meta": meta}
            if a.errors:
                for e in o["errors"]:
                    print(f"[{a.label} {engine} {kind}] {e['id']}: truth {e['truth']} read {e['read']}  text: {e['text']!r}")
    head = ["engine", "kind", "n", "opus", "number", "opus+number", "title", "CER", "s mean", "s med", "s p90", "load s"]
    w = [max(len(head[i]), *(len(r[i]) for r in rows)) for i in range(len(head))] if rows else [len(h) for h in head]
    print("  ".join(h.ljust(w[i]) for i, h in enumerate(head)))
    for r in rows:
        print("  ".join(c.ljust(w[i]) for i, c in enumerate(r)))
    if a.json:
        Path(a.json).write_text(json.dumps(dump, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
