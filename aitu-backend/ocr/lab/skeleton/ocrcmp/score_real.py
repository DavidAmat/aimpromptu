"""Score the text OCR runs on the real test set of ``testset.py`` (pure Python, no OCR import).

    cd aitu-backend && PYTHONPATH=ocr:src .venv/bin/python -m lab.skeleton.ocrcmp.score_real --groups $R/groups.jsonl \
        --runs $R/runs/*.jsonl [--combine tess-box:tess-strip ...] [--by-book] [--errors N] [--json out.json]

A run is a JSONL of ``run_<engine>.py`` (``{"id", "lines", "seconds"}``; ids ``<gid>#b<k>`` and ``<gid>#strip``); its name is the
file stem. ``--combine A:B`` makes a pseudo-run whose text of a group is the text of A then the text of B (boxes + strip fallback).
The text of a group is its crops' lines joined with " / " (boxes top to bottom).

Per run, per role:
* work: ``opus`` (the opus, or the catalogue number when the heading has no opus, as ``parse_heading`` gives it on the OCR text
  against ``parse_heading`` on the true heading), ``number``, ``key``, ``title`` (word recall of the printed title), ``CER``
  (the true heading against the best matching piece of the OCR text), ``ok10`` (share of headings with CER <= 10 %);
* part: ``label`` (the part label: "Var. N", Roman numeral, Thema, Finale, or the first movement word, found on one OCR line),
  CER;
* neg: ``empty`` (share of líneas that give no text), mean characters, ``cue`` (share where the text has an opus/number or a part
  label with a number or Thema: what could fool the splitter);
* seconds a crop and a group (the sum of its crops).
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
from collections import defaultdict
from pathlib import Path

from .heading import parse_heading, strip_accents
from .score import cer_in, title_recall, lev

_ROM = r"[ivxlc]+"


def _roman_val(s: str) -> int | None:
    from .heading import roman_to_int
    return roman_to_int(s)


def _fix_roman(tok: str) -> str:
    """OCR confuses the strokes of a Roman numeral: l, 1, | and ! for I."""
    return re.sub(r"[l1|!]", "i", tok.lower())


def part_label(line: str, fuzzy: bool = False) -> str | None:
    """A normalized label of a line that starts a part: ``var:4``, ``thema``, ``finale``, ``fuge``, ``mov:2`` (a Roman numeral
    at the start), or ``w:allegro`` (the first word) when ``fuzzy`` is false only for a line that is the first of a heading."""
    s = strip_accents(line).lower().strip(" \t*()[]")
    s = s.replace("-", " ")
    m = re.match(r"^(var(?:iation)?|th[eè]me|thema|tema|theme|finale|fuge|fuga|fugue)\b\.?\s*([ivxlc1l|!]{1,6}[a-z]?|\d{1,2}[a-z]?)?\b", s)
    if m:
        kind = {"variation": "var", "theme": "thema", "thème": "thema", "theme_": "thema", "tema": "thema", "fuga": "fuge",
                "fugue": "fuge"}.get(m.group(1), m.group(1))
        if kind in ("theme", "teme"):
            kind = "thema"
        if kind == "var" and m.group(2):
            n = m.group(2)
            r = _roman_val(_fix_roman(re.sub(r"[a-z]$", "", n) if len(n) > 1 and n[-1] in "abc" else n))
            return f"var:{r if r else n}" if not n.isdigit() else f"var:{int(n)}"
        return kind if kind != "var" else "var"
    m = re.match(r"^([ivxlc1l|!]{1,6})\b\.?(\s|$)", s)
    if m:
        r = _roman_val(_fix_roman(m.group(1)))
        if r:
            return f"mov:{r}"
    m = re.match(r"^([a-z]{4,})", s)
    if m and fuzzy:
        return "w:" + m.group(1)
    return None


def truth_label(heading: str) -> str | None:
    first = heading.split(" / ")[0]
    return part_label(first, fuzzy=True)


def label_found(truth: str | None, text_lines: list[str]) -> bool:
    if truth is None:
        return False
    for ln in text_lines:
        for chunk in (ln,) + tuple(c for c in re.split(r"\s{2,}|\s/\s", ln) if c):
            got = part_label(chunk, fuzzy=truth.startswith("w:"))
            if got == truth:
                return True
            if truth.startswith("w:") and got and got.startswith("w:"):
                a, b = truth[2:], got[2:]
                if a == b or (len(a) >= 5 and lev(a, b) <= 1) or a[:5] == b[:5]:
                    return True
    # a movement word may sit inside a longer line ("Allegro moderato")
    if truth.startswith("w:"):
        w = truth[2:]
        for ln in text_lines:
            for tok in re.findall(r"[a-z]{4,}", strip_accents(ln).lower()):
                if tok == w or (len(w) >= 5 and lev(tok, w) <= 1):
                    return True
    return False


def has_cue(text_lines: list[str]) -> bool:
    text = " / ".join(text_lines)
    p = parse_heading(text)
    if p["opus"] or p["number"] or p["catalogue"]:
        return True
    for ln in text_lines:
        for chunk in (ln,) + tuple(c for c in re.split(r"\s{2,}|\s/\s", ln) if c):
            lab = part_label(chunk)
            if lab and (lab.startswith(("var:", "mov:")) or lab == "thema"):
                return True
    return False


def load_jsonl(p) -> list[dict]:
    return [json.loads(ln) for ln in Path(p).read_text().splitlines() if ln.strip()]


def group_texts(recs: list[dict], min_conf: float = 0.0, min_alnum: int = 1) -> tuple[dict[str, list[str]], dict[str, float], dict[str, int]]:
    """gid -> lines (crops in order), gid -> seconds, gid -> crops. Lines under ``min_conf`` (engine confidence 0-1) or with fewer
    than ``min_alnum`` letters/digits are dropped (the staff and the notes of a strip give junk lines of low confidence)."""
    by: dict[str, list[tuple[int, list[str]]]] = defaultdict(list)
    sec: dict[str, float] = defaultdict(float)
    n: dict[str, int] = defaultdict(int)
    for r in recs:
        gid, _, tail = r["id"].partition("#")
        k = -1 if tail == "strip" else int(tail[1:])
        by[gid].append((k, [ln["text"] for ln in r.get("lines", []) if ln.get("conf", 1.0) >= min_conf
                            and sum(c.isalnum() for c in ln["text"]) >= min_alnum]))
        sec[gid] += r["seconds"]
        n[gid] += 1
    return {g: [t for _, ls in sorted(v) for t in ls] for g, v in by.items()}, dict(sec), dict(n)


def combine(a: tuple, b: tuple) -> tuple:
    ta, sa, na = a
    tb, sb, nb = b
    gids = set(ta) | set(tb)
    return ({g: ta.get(g, []) + tb.get(g, []) for g in gids}, {g: sa.get(g, 0) + sb.get(g, 0) for g in gids},
            {g: na.get(g, 0) + nb.get(g, 0) for g in gids})


def score(groups: list[dict], run: tuple) -> dict:
    texts, secs, ncrop = run
    acc: dict[str, dict[str, list]] = {r: defaultdict(list) for r in ("work", "part", "neg")}
    for g in groups:
        lines = texts.get(g["gid"], [])
        text = " / ".join(lines)
        a = acc[g["role"]]
        a["sec"].append(secs.get(g["gid"], 0.0))
        a["ncrop"].append(ncrop.get(g["gid"], 0))
        book = g["book"]
        if g["role"] == "work":
            gold = parse_heading(g["heading"])
            p = parse_heading(text)
            if gold["opus"]:
                a["opus"].append((book, p["opus"] == gold["opus"]))
            elif gold["catalogue"]:
                a["opus"].append((book, p["catalogue"] == gold["catalogue"]))
            if gold["number"]:
                a["number"].append((book, p["number"] == gold["number"]))
            if gold["key"]:
                a["key"].append((book, p["key"] == gold["key"]))
            r = title_recall((g.get("printed") or {}).get("title"), text)
            if r is not None:
                a["title"].append((book, r))
            if g["heading"]:
                c = cer_in(g["heading"], text)
                a["cer"].append((book, c))
                a["ok10"].append((book, c <= 0.10))
        elif g["role"] == "part":
            lab = truth_label(g["heading"])
            if lab:
                a["label"].append((book, label_found(lab, lines)))
            if g["heading"]:
                a["cer"].append((book, cer_in(g["heading"], text)))
        else:
            a["empty"].append((book, not text.strip()))
            a["chars"].append((book, len(text)))
            a["cue"].append((book, has_cue(lines)))
    return acc


def rate(items) -> str:
    if not items:
        return "-"
    return f"{100 * sum(1 for _, v in items if v) / len(items):.0f}% ({len(items)})"


def mean(items) -> str:
    return f"{100 * statistics.mean(v for _, v in items):.0f}%" if items else "-"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--groups", required=True)
    ap.add_argument("--runs", nargs="+", required=True)
    ap.add_argument("--combine", nargs="*", default=[], help="A:B pairs of run names")
    ap.add_argument("--by-book", action="store_true")
    ap.add_argument("--min-conf", type=float, default=0.0, help="drop OCR lines under this confidence (0-1)")
    ap.add_argument("--min-alnum", type=int, default=1, help="drop OCR lines with fewer letters or digits")
    ap.add_argument("--only-gids", default=None, help="a file with one gid per line: score only those groups")
    ap.add_argument("--json", default=None)
    a = ap.parse_args()
    groups = load_jsonl(a.groups)
    if a.only_gids:
        keep = set(Path(a.only_gids).read_text().split("\n"))
        groups = [g for g in groups if g["gid"] in keep]
    runs = {Path(r).stem: group_texts(load_jsonl(r), a.min_conf, a.min_alnum) for r in a.runs}
    for c in a.combine:
        x, y = c.split(":")
        runs[f"{x}+{y}"] = combine(runs[x], runs[y])
    dump = {}
    head = ["run", "w:n", "opus", "number", "key", "title", "CER", "ok10", "| part:n", "label", "CER", "| neg:n", "empty", "cue", "chars",
            "| s/crop", "s/group", "crops/g"]
    rows = []
    per_book: dict[str, dict] = {}
    for name, run in runs.items():
        acc = score(groups, run)
        w, p, n = acc["work"], acc["part"], acc["neg"]
        allsec = [s for r in acc.values() for s in r["sec"]]
        allcrop = [c for r in acc.values() for c in r["ncrop"]]
        spc = sum(allsec) / max(1, sum(allcrop))
        rows.append([name, str(len(w["sec"])), rate(w["opus"]), rate(w["number"]), rate(w["key"]), mean(w["title"]), mean(w["cer"]),
                     rate(w["ok10"]), "| " + str(len(p["sec"])), rate(p["label"]), mean(p["cer"]), "| " + str(len(n["sec"])), rate(n["empty"]),
                     rate(n["cue"]), f"{statistics.mean(v for _, v in n['chars']):.0f}" if n["chars"] else "-", f"| {spc:.3f}",
                     f"{statistics.mean(allsec):.2f}" if allsec else "-", f"{statistics.mean(allcrop):.1f}" if allcrop else "-"])
        dump[name] = {"work": {k: v for k, v in w.items()}, "part": dict(p), "neg": dict(n)}
        per_book[name] = acc
    wd = [max(len(head[i]), *(len(r[i]) for r in rows)) for i in range(len(head))]
    print("  ".join(h.ljust(wd[i]) for i, h in enumerate(head)))
    for r in rows:
        print("  ".join(c.ljust(wd[i]) for i, c in enumerate(r)))
    if a.by_book:
        books = sorted({g["book"] for g in groups})
        for name, acc in per_book.items():
            print(f"\n== {name} by book (works: opus / number / title / CER ; parts: label ; neg: cue)")
            for b in books:
                def sel(x):
                    return [(bk, v) for bk, v in x if bk == b]
                w, p, n = acc["work"], acc["part"], acc["neg"]
                print(f"{b[:40]:40s} w {rate(sel(w['opus'])):>10s} {rate(sel(w['number'])):>10s} {mean(sel(w['title'])):>5s} {mean(sel(w['cer'])):>5s}"
                      f" | p {rate(sel(p['label'])):>10s} | n {rate(sel(n['cue'])):>10s}")
    if a.json:
        Path(a.json).write_text(json.dumps(dump, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
