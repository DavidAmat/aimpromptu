"""Task 3.1 of implementation 09: the checker, the diff and the merge of the truth files (rules: phase-3 notes, section 3).

    cd aitu-backend && PYTHONPATH=ocr:src .venv/bin/python -m lab.skeleton.truth check FILE        (or: check --all)
    ... -m lab.skeleton.truth diff A.json B.json [--out DIFF.json]
    ... -m lab.skeleton.truth merge A.json B.json --judge J.json [--out merged.json]

A truth file is ``ocr/dataset/skeleton/truth/<pdf_id>.json`` (shape in the notes). ``check`` needs the cached segmentation of the
book (``/mnt/ssd2/aimpromptu/ocr/skeleton/segments/<pdf_id>/pNNNN.json``); the functions take the líneas as a plain dict
``{page: number of líneas}`` so that they work on drawn examples with no PDF.

The judge file of ``merge``: ``{"judge": "name", "decisions": {"d001": "A" | "B" | "neither" | {"value": ...}, ...}}``, the ids
are those of ``diff``. A ``{"value": ...}`` is the new heading or group text (a heading may add ``"printed": {...}``), or for
a part the whole part dict ``{"start": ..., "kind": ..., "heading": ...}``.
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
import unicodedata
from pathlib import Path

OCR_ROOT = Path(__file__).resolve().parents[2]  # aitu-backend/ocr
TRUTH_DIR = OCR_ROOT / "dataset" / "skeleton" / "truth"
BOOKS = OCR_ROOT / "dataset" / "skeleton" / "books.json"
SEGMENTS = Path("/mnt/ssd2/aimpromptu/ocr/skeleton/segments")

PAGE_KINDS = ("music", "title", "text", "contents", "blank")
PART_KINDS = ("movement", "variation", "theme", "finale", "piece", "other")
PRINTED_FIELDS = ("title", "subtitle", "opus", "number", "key", "composer")

Pos = tuple[int, int]  # (page, linea)


def pos(d: dict) -> Pos:
    return int(d["page"]), int(d["linea"])


def norm(s: str | None) -> str:
    """The text of a heading for comparing two readers: no case, no spaces, no punctuation, no line-break marks."""
    s = unicodedata.normalize("NFKC", s or "").casefold().replace(" / ", " ")
    return "".join(ch for ch in s if ch.isalnum())


# -------------------------------------------------------------------------------------------------------------- lines

def lines_of(pdf_id: str, pages: int, root: Path = SEGMENTS) -> dict[int, int]:
    """``{page: number of líneas}`` from the cached segmentation; a missing page is left out (the checker says so)."""
    out = {}
    for p in range(1, pages + 1):
        f = root / pdf_id / f"p{p:04d}.json"
        if f.exists():
            out[p] = len(json.loads(f.read_text())["lineas"])
    return out


# -------------------------------------------------------------------------------------------------------------- check

def check(t: dict, lines: dict[int, int]) -> tuple[list[str], list[str]]:
    """(errors, warnings) of a truth file against the líneas of its book."""
    err: list[str] = []
    warn: list[str] = []
    for k in ("pdf", "pdf_id", "pages", "split", "page_kinds", "works", "labelers"):
        if k not in t:
            err.append(f"missing field {k!r}")
    if err:
        return err, warn
    n = int(t["pages"])
    if t["split"] not in ("dev", "heldout", "blind"):
        err.append(f"split {t['split']!r}")
    if not t["labelers"]:
        err.append("no labelers")
    kinds = {int(k): v for k, v in t["page_kinds"].items()}
    for p in range(1, n + 1):
        if p not in kinds:
            err.append(f"page_kinds: page {p} missing")
        elif kinds[p] not in PAGE_KINDS:
            err.append(f"page_kinds: page {p} is {kinds[p]!r}")
    for p in kinds:
        if not 1 <= p <= n:
            err.append(f"page_kinds: page {p} is outside 1..{n}")
    missing = [p for p in range(1, n + 1) if p not in lines]
    if missing:
        err.append(f"no cached segmentation for pages {missing[:10]}{'...' if len(missing) > 10 else ''}")
    all_lines = [(p, ln) for p in sorted(lines) for ln in range(1, lines[p] + 1)]
    music_lines = [(p, ln) for (p, ln) in all_lines if kinds.get(p) == "music"]
    works = t["works"]
    spans: list[tuple[Pos, Pos]] = []
    for i, w in enumerate(works, 1):
        tag = f"work {i}"
        try:
            s, e = pos(w["start"]), pos(w["end"])
        except (KeyError, TypeError, ValueError):
            err.append(f"{tag}: start/end missing or malformed")
            continue
        spans.append((s, e))
        for label, (p, ln) in (("start", s), ("end", e)):
            if p not in lines:
                err.append(f"{tag}: {label} page {p} has no segmentation")
            elif not 1 <= ln <= lines[p]:
                err.append(f"{tag}: {label} ({p}, {ln}) does not exist (page {p} has {lines[p]} líneas)")
        if e < s:
            err.append(f"{tag}: end {e} before start {s}")
        if kinds.get(s[0]) != "music":
            err.append(f"{tag}: starts on page {s[0]} of kind {kinds.get(s[0])!r}")
        if kinds.get(e[0]) != "music":
            err.append(f"{tag}: ends on page {e[0]} of kind {kinds.get(e[0])!r}")
        head = w.get("heading")
        if not isinstance(head, str):
            err.append(f"{tag}: heading is not a string")
            head = ""
        elif not head.strip():
            warn.append(f"{tag}: empty heading")
        pr = w.get("printed") or {}
        hn = " ".join(head.split())
        for f in PRINTED_FIELDS:
            v = pr.get(f)
            if v and " ".join(str(v).split()) not in hn:
                err.append(f"{tag}: printed.{f} {v!r} is not a substring of the heading")
        for v in pr.get("other") or []:
            if v and " ".join(str(v).split()) not in hn:
                err.append(f"{tag}: printed.other {v!r} is not a substring of the heading")
        if w.get("tempo") and w["tempo"] in head and w["tempo"].strip():
            warn.append(f"{tag}: the tempo word {w['tempo']!r} is inside the heading (not heading: write it apart)")
        if w.get("group") is not None and not isinstance(w["group"], str):
            err.append(f"{tag}: group is not a string or null")
        prev: Pos | None = None
        for j, part in enumerate(w.get("parts") or [], 1):
            try:
                ps = pos(part["start"])
            except (KeyError, TypeError, ValueError):
                err.append(f"{tag} part {j}: start missing or malformed")
                continue
            if not s <= ps <= e:
                err.append(f"{tag} part {j}: start {ps} is outside the work {s}-{e}")
            if prev is not None and ps <= prev:
                err.append(f"{tag} part {j}: parts not in order")
            if part.get("kind") not in PART_KINDS:
                err.append(f"{tag} part {j}: kind {part.get('kind')!r} (one of {PART_KINDS})")
            prev = ps
    for i in range(1, len(spans)):
        if spans[i][0] <= spans[i - 1][0]:
            err.append(f"work {i + 1}: start {spans[i][0]} is not after the start of work {i}")
        if spans[i][0] <= spans[i - 1][1]:
            err.append(f"work {i + 1}: starts at {spans[i][0]}, inside work {i} (ends {spans[i - 1][1]}): overlap")
    # every music línea in exactly one work; no línea of a non-music page in any
    for ln in music_lines:
        c = sum(1 for s, e in spans if s <= ln <= e)
        if c == 0:
            err.append(f"línea {ln} of a music page is in no work")
            if len([x for x in err if "is in no work" in x]) >= 10:
                err.append("... (more lines in no work)")
                break
        elif c > 1:
            err.append(f"línea {ln} is in {c} works")
    for ln in all_lines:
        if kinds.get(ln[0]) not in (None, "music") and any(s <= ln <= e for s, e in spans):
            err.append(f"línea {ln} of page {ln[0]} (kind {kinds[ln[0]]}) is inside a work")
            break
    for p in range(1, n + 1):
        if kinds.get(p) == "music" and p in lines and lines[p] == 0:
            warn.append(f"page {p} is of kind music but has no línea")
    return err, warn


def check_book_fields(t: dict, books: dict | None = None) -> list[str]:
    """Fields that must agree with books.json (pages, split, pdf)."""
    books = books if books is not None else json.loads(BOOKS.read_text())
    for b in books["books"]:
        if b["pdf_id"] == t.get("pdf_id"):
            out = []
            if b["pages"] != t.get("pages"):
                out.append(f"pages {t.get('pages')} but books.json says {b['pages']}")
            if b["split"] != t.get("split"):
                out.append(f"split {t.get('split')!r} but books.json says {b['split']!r}")
            if b["pdf"] != t.get("pdf"):
                out.append(f"pdf {t.get('pdf')!r} but books.json says {b['pdf']!r}")
            return out
    return [f"pdf_id {t.get('pdf_id')!r} is not in books.json"]


# --------------------------------------------------------------------------------------------------------------- diff

def _by_start(t: dict) -> dict[Pos, dict]:
    return {pos(w["start"]): w for w in t["works"]}


def diff(a: dict, b: dict) -> dict:
    """The disagreements of two readers of one book."""
    items: list[dict] = []

    def add(type_: str, **kw) -> None:
        items.append({"id": f"d{len(items) + 1:03d}", "type": type_, **kw})

    ka = {int(k): v for k, v in a["page_kinds"].items()}
    kb = {int(k): v for k, v in b["page_kinds"].items()}
    for p in sorted(set(ka) | set(kb)):
        if ka.get(p) != kb.get(p):
            add("page_kind", page=p, a=ka.get(p), b=kb.get(p))
    wa, wb = _by_start(a), _by_start(b)
    only_a = sorted(set(wa) - set(wb))
    only_b = sorted(set(wb) - set(wa))
    # a start at a different línea of the same page: one in each
    for sa in list(only_a):
        mates = [sb for sb in only_b if sb[0] == sa[0]]
        if mates:
            sb = mates[0]
            only_a.remove(sa)
            only_b.remove(sb)
            add("start_linea", page=sa[0], a={"linea": sa[1], "heading": wa[sa]["heading"]},
                b={"linea": sb[1], "heading": wb[sb]["heading"]})
    for s in only_a:
        add("start_only_a", page=s[0], linea=s[1], a={"heading": wa[s]["heading"]})
    for s in only_b:
        add("start_only_b", page=s[0], linea=s[1], b={"heading": wb[s]["heading"]})
    for s in sorted(set(wa) & set(wb)):
        x, y = wa[s], wb[s]
        where = {"page": s[0], "linea": s[1]}
        if norm(x["heading"]) != norm(y["heading"]):
            add("heading", **where, a=x["heading"], b=y["heading"])
        if norm(x.get("group")) != norm(y.get("group")):
            add("group", **where, a=x.get("group"), b=y.get("group"))
        pa = {pos(p["start"]): p for p in x.get("parts") or []}
        pb = {pos(p["start"]): p for p in y.get("parts") or []}
        oa, ob = sorted(set(pa) - set(pb)), sorted(set(pb) - set(pa))
        for q in oa:
            add("part_only_a", **where, part={"page": q[0], "linea": q[1]}, a=pa[q].get("heading"))
        for q in ob:
            add("part_only_b", **where, part={"page": q[0], "linea": q[1]}, b=pb[q].get("heading"))
        for q in sorted(set(pa) & set(pb)):
            if norm(pa[q].get("heading")) != norm(pb[q].get("heading")):
                add("part_heading", **where, part={"page": q[0], "linea": q[1]}, a=pa[q].get("heading"), b=pb[q].get("heading"))
    return {"pdf_id": a.get("pdf_id"), "labelers": [a.get("labelers"), b.get("labelers")], "works": [len(wa), len(wb)],
            "n": len(items), "items": items}


def diff_text(d: dict) -> str:
    out = [f"{d['pdf_id']}: {d['works'][0]} works (A) vs {d['works'][1]} (B), {d['n']} disagreements"]
    counts: dict[str, int] = {}
    for it in d["items"]:
        counts[it["type"]] = counts.get(it["type"], 0) + 1
    out.append("  " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    for it in d["items"]:
        loc = f"p{it['page']}" + (f" l{it['linea']}" if "linea" in it else "")
        if "part" in it:
            loc += f" part p{it['part']['page']} l{it['part']['linea']}"
        out.append(f"  {it['id']} {it['type']:13s} {loc:20s} A={json.dumps(it.get('a'), ensure_ascii=False)[:70]}  "
                   f"B={json.dumps(it.get('b'), ensure_ascii=False)[:70]}")
    return "\n".join(out)


# -------------------------------------------------------------------------------------------------------------- merge

def recompute_ends(works: list[dict], page_kinds: dict[int, str], lines: dict[int, int]) -> None:
    """The end of each work: the last música línea before the next start, the last of the book for the last work."""
    music = [(p, ln) for p in sorted(lines) for ln in range(1, lines[p] + 1) if page_kinds.get(p) == "music"]
    for i, w in enumerate(works):
        nxt = pos(works[i + 1]["start"]) if i + 1 < len(works) else None
        cand = [x for x in music if x >= pos(w["start"]) and (nxt is None or x < nxt)]
        if cand:
            w["end"] = {"page": cand[-1][0], "linea": cand[-1][1]}


def merge(a: dict, b: dict, judge: dict, lines: dict[int, int] | None = None) -> dict:
    """The merged truth of two readers: what they agree on, plus the judge's decision on every disagreement."""
    d = diff(a, b)
    dec = judge.get("decisions", {})
    undecided = [it["id"] for it in d["items"] if it["id"] not in dec]
    if undecided:
        raise ValueError(f"the judge decided nothing on {undecided}")
    kinds = {int(k): v for k, v in a["page_kinds"].items()}
    wa, wb = _by_start(a), _by_start(b)
    works: dict[Pos, dict] = {s: copy.deepcopy(w) for s, w in wa.items()}
    parts_add: dict[Pos, list[dict]] = {}
    parts_drop: dict[Pos, set[Pos]] = {}
    for it in d["items"]:
        c = dec[it["id"]]
        t = it["type"]
        if t == "page_kind":
            kinds[it["page"]] = it["a"] if c == "A" else it["b"] if c == "B" else (c["value"] if isinstance(c, dict) else kinds[it["page"]])
        elif t == "start_only_a":
            if c != "A":
                works.pop((it["page"], it["linea"]), None)
        elif t == "start_only_b":
            if c == "B":
                works[(it["page"], it["linea"])] = copy.deepcopy(wb[(it["page"], it["linea"])])
        elif t == "start_linea":
            sa, sb = (it["page"], it["a"]["linea"]), (it["page"], it["b"]["linea"])
            works.pop(sa, None)
            if c == "A":
                works[sa] = copy.deepcopy(wa[sa])
            elif c == "B":
                works[sb] = copy.deepcopy(wb[sb])
        elif t in ("heading", "group"):
            s = (it["page"], it["linea"])
            src = wa[s] if c == "A" else wb[s] if c == "B" else None
            if src is not None:
                works[s][t] = src.get(t)
                if t == "heading":
                    works[s]["printed"] = copy.deepcopy(src.get("printed", works[s].get("printed")))
            elif isinstance(c, dict):
                works[s][t] = c["value"]
                if t == "heading" and "printed" in c:  # a value decision may also give the printed fields that go with it
                    works[s]["printed"] = copy.deepcopy(c["printed"])
        elif t in ("part_only_a", "part_only_b", "part_heading"):
            s = (it["page"], it["linea"])
            q = (it["part"]["page"], it["part"]["linea"])
            pa = {pos(p["start"]): p for p in wa[s].get("parts") or []}
            pb = {pos(p["start"]): p for p in wb[s].get("parts") or []}
            if isinstance(c, dict) and t != "part_heading":  # a value decision: the part as the judge writes it
                parts_drop.setdefault(s, set()).add(q)
                parts_add.setdefault(s, []).append(copy.deepcopy(c["value"]))
            elif t == "part_only_a":
                if c != "A":
                    parts_drop.setdefault(s, set()).add(q)
            elif t == "part_only_b":
                if c == "B":
                    parts_add.setdefault(s, []).append(copy.deepcopy(pb[q]))
            else:
                parts_drop.setdefault(s, set()).add(q)
                part = copy.deepcopy(pa[q] if c == "A" or isinstance(c, dict) else pb[q])
                if isinstance(c, dict):  # the judge writes the heading text of the part
                    part["heading"] = c["value"]
                parts_add.setdefault(s, []).append(part)
    for s, w in works.items():
        ps = [p for p in w.get("parts") or [] if pos(p["start"]) not in parts_drop.get(s, set())] + parts_add.get(s, [])
        if ps or "parts" in w:
            w["parts"] = sorted(ps, key=lambda p: pos(p["start"]))
    out = copy.deepcopy(a)
    out["works"] = [works[s] for s in sorted(works)]
    out["page_kinds"] = {str(p): kinds[p] for p in sorted(kinds)}
    out["labelers"] = list(dict.fromkeys(list(a.get("labelers", [])) + list(b.get("labelers", [])) + [judge.get("judge", "judge")]))
    if lines:
        recompute_ends(out["works"], kinds, lines)
    return out


# ----------------------------------------------------------------------------------------------------------------- CLI

def _load(f: str | Path) -> dict:
    return json.loads(Path(f).read_text())


def _check_file(f: Path, lines: dict[int, int] | None = None) -> int:
    t = _load(f)
    if lines is None:
        lines = lines_of(t["pdf_id"], int(t["pages"]))
    err, warn = check(t, lines)
    try:
        err += check_book_fields(t)
    except FileNotFoundError:
        pass
    print(f"{f.name}: {len(t['works'])} works, {sum(len(w.get('parts') or []) for w in t['works'])} parts, "
          f"{len(err)} errors, {len(warn)} warnings")
    for e in err:
        print("  ERROR  ", e)
    for w in warn:
        print("  warning", w)
    return 1 if err else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("file", nargs="?")
    c.add_argument("--all", action="store_true")
    d = sub.add_parser("diff")
    d.add_argument("a")
    d.add_argument("b")
    d.add_argument("--out")
    m = sub.add_parser("merge")
    m.add_argument("a")
    m.add_argument("b")
    m.add_argument("--judge", required=True)
    m.add_argument("--out")
    a = ap.parse_args()
    if a.cmd == "check":
        files = sorted(TRUTH_DIR.glob("*.json")) if a.all else [Path(a.file)] if a.file else []
        if not files:
            raise SystemExit("give a FILE or --all")
        return max(_check_file(f) for f in files)
    if a.cmd == "diff":
        ta, tb = _load(a.a), _load(a.b)
        if ta.get("pdf_id") != tb.get("pdf_id"):
            raise SystemExit("the two files are of different books")
        res = diff(ta, tb)
        print(diff_text(res))
        if a.out:
            Path(a.out).write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n")
        return 0
    ta, tb = _load(a.a), _load(a.b)
    out = merge(ta, tb, _load(a.judge), lines_of(ta["pdf_id"], int(ta["pages"])) or None)
    dest = Path(a.out) if a.out else TRUTH_DIR / f"{ta['pdf_id']}.json"
    dest.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(f"merged truth: {dest} ({len(out['works'])} works)")
    return _check_file(dest)


if __name__ == "__main__":
    sys.exit(main())
