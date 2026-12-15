"""Score the printed-fields logic (``aitu_backend.skeleton.fields``) on the dev truth with a stand-in reader (09 Phase 3).

The stand-in reader is the truth heading split on " / " into lines (no boxes): it measures the logic, not the OCR. Per field the
exact match against ``printed`` / ``group`` of the truth, and a normalized match (case, accents, trailing dots and the digits of
an opus / number only).

    cd aitu-backend && PYTHONPATH=ocr:src .venv/bin/python -m lab.skeleton.fieldseval [--book ID] [--show N]
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from aitu_backend.skeleton.fields import analyze_heading, group_of
from aitu_backend.skeleton.heading import parse_heading, strip_accents

DATA = Path(__file__).resolve().parents[2] / "dataset" / "skeleton"
FIELDS = ("title", "subtitle", "opus", "number", "key", "composer")


def _norm(v):
    if v is None:
        return None
    s = strip_accents(str(v)).casefold().replace("\u2013", "-").replace("\u2014", "-").replace("\u00b7", " ").replace("\u201c", '"').replace("\u201d", '"')
    return re.sub(r"[\s.,;:·•*]+", " ", s).strip() or None


def _norm_num(v):
    if v is None:
        return None
    r = parse_heading(f"No. {v}") if not re.search(r"\d", str(v)) is None or True else {}
    m = re.search(r"\d+", str(v))
    if m:
        return str(int(m.group()))
    return r.get("number") or _norm(v)


def _norm_opus(v):
    if v is None:
        return None
    m = re.search(r"\d+[a-c]?", str(v))
    if re.match(r"\s*(?:k[öo]chel|kv|k\.|bwv)", str(v), re.I):
        return "K" + (m.group() if m else "")
    return m.group().lower() if m else _norm(v)


def dev_books() -> list[dict]:
    books = {b["pdf_id"]: b for b in json.loads((DATA / "books.json").read_text())["books"]}
    out = []
    for f in sorted((DATA / "truth").glob("*.json")):
        d = json.loads(f.read_text())
        if books.get(d["pdf_id"], {}).get("split") in ("dev", "heldout"):  # the former held-out books are dev now; never a blind one
            out.append(d)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--book")
    ap.add_argument("--show", type=int, default=0, help="print N mismatches per field")
    a = ap.parse_args(argv)
    tot = Counter()
    exact: Counter = Counter()
    norm: Counter = Counter()
    bad: dict = defaultdict(list)
    gtot = gex = 0
    gbad = []
    for d in dev_books():
        if a.book and d["pdf_id"] != a.book:
            continue
        an = [analyze_heading(w["heading"].split(" / ")) for w in d["works"]]
        groups = group_of(an)
        for k, (w, x, g) in enumerate(zip(d["works"], an, groups)):
            for f in FIELDS:
                t, p = w["printed"].get(f), x.printed[f]
                tot[f] += 1
                nt, np_ = (_norm_opus(t), _norm_opus(p)) if f == "opus" else (_norm_num(t), _norm_num(p)) if f == "number" else (_norm(t), _norm(p))
                exact[f] += t == p
                norm[f] += nt == np_
                if nt != np_:
                    bad[f].append((d["pdf_id"], k, t, p, w["heading"]))
            tot["other"] += 1
            exact["other"] += w["printed"].get("other") == x.printed["other"]
            norm["other"] += [_norm(o) for o in w["printed"].get("other", [])] == [_norm(o) for o in x.printed["other"]]
            if w["printed"].get("other") != x.printed["other"]:
                bad["other"].append((d["pdf_id"], k, w["printed"].get("other"), x.printed["other"], w["heading"]))
            gtot += 1
            ok = w["group"] == g["group"]
            gex += ok
            if not ok:
                gbad.append((d["pdf_id"], k, w["group"], g["group"], w["heading"]))
    print(f"{'field':10s} {'n':>4s} {'exact':>7s} {'normalized':>10s}")
    for f in FIELDS + ("other",):
        print(f"{f:10s} {tot[f]:4d} {exact[f] / tot[f]:7.3f} {norm[f] / tot[f]:10.3f}")
    print(f"{'group':10s} {gtot:4d} {gex / gtot:7.3f}")
    if a.show:
        for f in FIELDS + ("other",):
            print(f"\n== {f}: {len(bad[f])} mismatches")
            for r in bad[f][: a.show]:
                print("  ", r)
        print(f"\n== group: {len(gbad)} mismatches")
        for r in gbad[: a.show]:
            print("  ", r)


if __name__ == "__main__":
    main()
