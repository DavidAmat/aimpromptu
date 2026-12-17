"""Rule 16 of implementation 09, Phase 3 (the user, 2026-12-15): a set of pieces that the print numbers ONLY with Roman numerals
under one set heading is ONE work; its pieces are the parts (kind ``piece``) of that work.

    cd aitu-backend && PYTHONPATH=ocr:src .venv/bin/python -m lab.skeleton.rule16 candidates
    ... -m lab.skeleton.rule16 apply [--dry-run]

``candidates`` lists every run of consecutive works that share one ``group`` (and every run of Roman-numbered works with no group) in the
21 truth files, with the decision of the rule and the reason, in
``/mnt/ssd2/aimpromptu/ocr/skeleton/labels/rule16-candidates.txt``.
``apply`` merges every run decided "set" in place (backup of each changed file in ``.../labels/pre-rule16/``, ``"rule16": true`` at the
top level of a changed file) and recomputes the ends; the 21 files are then checked.

A run is a set when every piece after the first has no number of its own (no Arabic number line, no opus with a No.; a plain catalogue number such as D 146 / 2 is allowed and stays in the part heading) and the
first piece's number is Roman or absent; the run has at least two pieces and a set heading (the group). Anything else stays works:
Arabic-numbered pieces (Préludes Op. 28, Moments musicaux, Papillons, Album für die Jugend), pieces with their own No./opus
number (Chopin Trois Écossaises Op. 72 No 3-5), and
Roman-numbered works with no set heading (Mozart "SONATA I.").
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path

from lab.skeleton.truth import TRUTH_DIR, lines_of, pos, recompute_ends

LABELS = Path("/mnt/ssd2/aimpromptu/ocr/skeleton/labels")
OUT = LABELS / "rule16-candidates.txt"
BACKUP = LABELS / "pre-rule16"

ROMAN = re.compile(r"^[IVXLC]+\.?(?: \*\))?$")
ARABIC = re.compile(r"^\d+\.?$")
# an opus with its own No. (Op. 72, No 4) is a number of the piece; a plain catalogue number (D 146 / 2) is not (decision 2026-12-15)
NUMBERED_OPUS = re.compile(r"(?:\bN[ro°º]\b|№)")
CATALOGUE = re.compile(r"^D \d+(?: [A-Z])?$")
SECTION_WORDS = {"Walzer", "Ländler", "Deutsche", "Ecossaisen", "Ecossaisen *)", "Galopp"}
# per book: the lines of the first piece that belong to the SET (everything else is the piece); default: the piece lines are the numeral
# and the section word
SET_LINE_BOOKS = {"liszt__consolations_liebestraum": re.compile(r"^(Edited and fingered by|Rafael Joseffy|Franz Liszt|1811-1886)$")}


def lines(text: str) -> list[str]:
    return [x.strip() for x in (text or "").split(" / ") if x.strip()]


def is_roman(n: str | None) -> bool:
    return bool(n) and bool(ROMAN.match(n.strip()))


def own_number(w: dict, first: bool) -> str | None:
    """Why a piece is numbered by itself (an Arabic number line, an own opus or catalogue number), else None."""
    pr = w.get("printed") or {}
    if not first:
        if pr.get("opus") and NUMBERED_OPUS.search(pr["opus"]):
            return f"own No./opus number {pr['opus']!r}"
        ls = lines(w["heading"])
        for k, ln in enumerate(ls):
            if ARABIC.match(ln) and not (k > 0 and CATALOGUE.match(ls[k - 1])):  # "D 146 / 2": the 2 belongs to the catalogue number
                return f"own Arabic number {ln!r}"
    n = pr.get("number")
    if n and not is_roman(n):
        return f"own number {n!r}"
    return None


def runs(works: list[dict]) -> list[tuple[str, list[int]]]:
    """Runs of consecutive works with the same group (kind 'group'), and of Roman-numbered works with no group (kind 'roman')."""
    out: list[tuple[str, list[int]]] = []
    i = 0
    while i < len(works):
        g = works[i].get("group")
        j = i
        if g:
            while j + 1 < len(works) and works[j + 1].get("group") == g:
                j += 1
            if j > i:
                out.append(("group", list(range(i, j + 1))))
        elif is_roman((works[i].get("printed") or {}).get("number")):
            while j + 1 < len(works) and not works[j + 1].get("group") and is_roman((works[j + 1].get("printed") or {}).get("number")):
                j += 1
            if j > i:
                out.append(("roman", list(range(i, j + 1))))
        i = j + 1
    return out


def decide(works: list[dict], kind: str, idx: list[int]) -> tuple[bool, str]:
    ws = [works[i] for i in idx]
    if kind == "roman":
        return False, "Roman-numbered works with no set heading (each is a sonata/piece of its own): stay works"
    why = [f"piece {k + 1} (p{pos(w['start'])[0]}): {own_number(w, k == 0)}" for k, w in enumerate(ws) if own_number(w, k == 0)]
    if why:
        return False, "; ".join(why[:3]) + (f" (+{len(why) - 3} more)" if len(why) > 3 else "") + ": stay works"
    return True, "a set heading and no number but the Roman numerals (or none for the first piece): one work"


# --------------------------------------------------------------------------------------------------------------------- merge

def split_first(pdf_id: str, w: dict, group: str) -> tuple[list[str], list[str]]:
    """(set lines, piece lines) of the first piece's heading."""
    ls = lines(w["heading"])
    set_re = SET_LINE_BOOKS.get(pdf_id)
    gl = set(lines(group))
    st: list[str] = []
    pc: list[str] = []
    gtext = " ".join(gl)
    for k, ln in enumerate(ls):
        if set_re is None and CATALOGUE.match(ln) and ln not in gtext:  # a piece's own catalogue number (D 366 / 6) stays in the piece
            pc.append(ln)
        elif set_re is None and ARABIC.match(ln) and k > 0 and ls[k - 1] in pc and CATALOGUE.match(ls[k - 1]):
            pc.append(ln)
        elif set_re is not None:
            (st if (set_re.match(ln) or ln in gl) else pc).append(ln)
        else:
            (pc if (ROMAN.match(ln) or ln in SECTION_WORDS) else st).append(ln)
    return st, pc


def piece_heading(pdf_id: str, w: dict, group: str, first: bool) -> str:
    if first:
        return " / ".join(split_first(pdf_id, w, group)[1])
    set_re = SET_LINE_BOOKS.get(pdf_id)
    gl = set(lines(group))
    ls = [ln for ln in lines(w["heading"]) if not (set_re and (set_re.match(ln) or ln in gl))]
    return " / ".join(ls)


def set_printed(first: dict, set_heading: str, group: str) -> dict:
    pr = copy.deepcopy(first["printed"])
    hn = " ".join(set_heading.split())
    gl = lines(group)
    pr["number"] = None
    pr["title"] = gl[0] if gl else pr.get("title")
    if not pr.get("subtitle") and len(gl) > 1 and not re.search(r"\d", gl[1]):
        pr["subtitle"] = gl[1]
    for f in ("subtitle", "opus", "key", "composer"):
        if pr.get(f) and " ".join(str(pr[f]).split()) not in hn:
            pr[f] = None
    pr["other"] = [o for o in pr.get("other") or [] if " ".join(o.split()) in hn and o != pr["title"]]
    return pr


KEEP_NOTE = re.compile(r"rule 13|rule case|alternative|labeled as|labeled as its own")


def merge_run(pdf_id: str, works: list[dict]) -> dict:
    first = works[0]
    group = first["group"]
    st, _ = split_first(pdf_id, first, group)
    set_heading = " / ".join(st)
    parts: list[dict] = []
    notes: list[str] = []
    uncertain = False
    for k, w in enumerate(works):
        p = {"start": copy.deepcopy(w["start"]), "kind": "piece", "heading": piece_heading(pdf_id, w, group, k == 0)}
        if w.get("tempo"):
            p["tempo"] = w["tempo"]
        parts.append(p)
        for q in w.get("parts") or []:
            parts.append(copy.deepcopy(q))
        for seg in (w.get("note") or "").split("; "):
            if seg and not KEEP_NOTE.search(seg) and seg not in notes:
                notes.append(seg)
        uncertain = uncertain or bool(w.get("uncertain"))
    parts.sort(key=lambda p: pos(p["start"]))
    new = {
        "start": copy.deepcopy(first["start"]),
        "end": copy.deepcopy(works[-1]["end"]),
        "heading": set_heading,
        "tempo": first.get("tempo"),
        "printed": set_printed(first, set_heading, group),
        "group": group,
        "parts": parts,
        "uncertain": uncertain,
        "note": "; ".join([f"rule 16: one work of {len(works)} pieces (was {len(works)} works with this group)"] + notes),
    }
    return new


def apply_book(t: dict, plan: list[tuple[str, list[int]]]) -> dict:
    out = copy.deepcopy(t)
    mark = {i: idx for _, idx in plan for i in idx}
    ws: list[dict] = []
    i = 0
    while i < len(t["works"]):
        if i in mark:
            idx = mark[i]
            ws.append(merge_run(t["pdf_id"], [t["works"][j] for j in idx]))
            i = idx[-1] + 1
        else:
            ws.append(copy.deepcopy(t["works"][i]))
            i += 1
    out["works"] = ws
    out["rule16"] = True
    kinds = {int(k): v for k, v in t["page_kinds"].items()}
    ln = lines_of(t["pdf_id"], int(t["pages"]))
    if ln:
        recompute_ends(out["works"], kinds, ln)
    return out


# ------------------------------------------------------------------------------------------------------------------------- CLI

def analyse() -> list[tuple[Path, dict, list[tuple[str, list[int], bool, str]]]]:
    res = []
    for f in sorted(TRUTH_DIR.glob("*.json")):
        t = json.loads(f.read_text())
        items = []
        for kind, idx in runs(t["works"]):
            ok, why = decide(t["works"], kind, idx)
            items.append((kind, idx, ok, why))
        res.append((f, t, items))
    return res


def candidates_text(res) -> str:
    out = []
    for f, t, items in res:
        out.append(f"== {t['pdf_id']} ({t['split']}): {len(t['works'])} works, {sum(len(w.get('parts') or []) for w in t['works'])} parts")
        if not items:
            out.append("   no candidate run")
        for kind, idx, ok, why in items:
            ws = [t["works"][i] for i in idx]
            s = pos(ws[0]["start"])
            nums = ",".join((w.get("printed") or {}).get("number") or "-" for w in ws)
            head = ws[0].get("group") or (lines(ws[0]["heading"]) or [""])[0]
            out.append(f"   [{'SET ' if ok else 'work'}] p{s[0]}l{s[1]}  {len(ws)} pieces  {kind}: {head!r}")
            out.append(f"          numbers: {nums}")
            out.append(f"          {why}")
    return "\n".join(out) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["candidates", "apply"])
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    res = analyse()
    if a.cmd == "candidates" or a.dry_run:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(candidates_text(res))
        print(f"candidates: {OUT}")
    if a.cmd == "candidates":
        return 0
    BACKUP.mkdir(parents=True, exist_ok=True)
    for f, t, items in res:
        plan = [(k, idx) for k, idx, ok, _ in items if ok]
        if not plan or t.get("rule16"):
            continue
        new = apply_book(t, plan)
        print(f"{t['pdf_id']}: {len(t['works'])} -> {len(new['works'])} works, "
              f"{sum(len(w.get('parts') or []) for w in t['works'])} -> {sum(len(w.get('parts') or []) for w in new['works'])} parts")
        if a.dry_run:
            continue
        (BACKUP / f.name).write_text(f.read_text())
        f.write_text(json.dumps(new, indent=1, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
