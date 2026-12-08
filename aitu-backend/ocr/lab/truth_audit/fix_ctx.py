"""Apply a list of verified ctx decisions to `crops.jsonl` and to the truths (`.ann`) of the OCR dataset.

Run from ``aitu-backend``::

    PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= taskset -c 16-31 .venv/bin/python -m lab.truth_audit.fix_ctx \\
        decisions.tsv [--dry-run] [--verdicts truth,neither]

``decisions.tsv`` has a header line and the columns ``crop`` and ``right_ctx`` (more columns are ignored; with
``--verdicts`` the column ``verdict`` filters the rows). For each crop:

* `crops.jsonl`: the ``ctx`` field is set to the right one (one text replace on the line of the crop);
* the truth: when its ctx line differs from the right one, the ctx line is replaced and **the heads are renamed**: when
  the clef of a pentagrama changes, the printed places stay, so the names of the heads of that pentagrama change, from
  the start of the crop up to the first ``clef <that pentagrama>`` mark (after it, nothing changes). Signs, ``~`` and
  ``=`` stay on their head. When the ``key=`` changes and the crop is the first compás of its línea, the ``key <k>``
  mark after the clef marks at the start is added or fixed (``key=0``: no mark).

Only the intended lines change; comments and every other line stay byte-equal. Before the first write, `crops.jsonl`
and each changed truth are copied under ``<audit>/backup/``; every change is logged in ``<audit>/fixes.jsonl``.
"""

from __future__ import annotations

import argparse
import csv
import difflib
import json
import re
import shutil
import sys
from pathlib import Path

from aitu_ocr.annotation.model import CLEFS, LETTERS
from aitu_ocr.annotation.places import BOTTOM_LINE, ledger_lines

SAMPLES = Path("ocr/dataset/samples")
AUDIT = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase3.1/truth-audit")

_COMMENT = re.compile(r"(?:^|(?<=\s))#[ \t].*$|^\s*#\s*$")
_HEAD = re.compile(r"^(?P<pre>[~=]?)(?P<sign>bb|b|#|n|x)?(?P<letter>[A-G])(?P<octave>\d)$")
_PART = re.compile(r"^[A-Z]:$")
_TOKEN = re.compile(r"\S+")
_KEY = re.compile(r"^(?:0|[1-7][#b])$")
LEDGER_WARN = 3  # a renamed head on more ledger lines than this is listed as odd


class FixError(Exception):
    pass


# ------------------------------------------------------------------ the ctx line


def parse_ctx(ctx: str) -> tuple[dict[str, str], str]:
    """`ctx U=treble L=bass key=3b` -> ({"U": "treble", "L": "bass"}, "3b"); a `,small` stays in the value."""
    tokens = ctx.split()
    if not tokens or tokens[0] != "ctx":
        raise FixError(f"not a context line: {ctx!r}")
    staves: dict[str, str] = {}
    key = None
    for token in tokens[1:]:
        name, eq, value = token.partition("=")
        if not eq or not value:
            raise FixError(f"bad ctx field {token!r} in {ctx!r}")
        if name == "key":
            if not _KEY.match(value):
                raise FixError(f"bad key {value!r} in {ctx!r}")
            key = value
        else:
            if name in staves or value.split(",")[0] not in CLEFS:
                raise FixError(f"bad staff {token!r} in {ctx!r}")
            staves[name] = value
    if not staves or key is None:
        raise FixError(f"the ctx needs staves and key=: {ctx!r}")
    return staves, key


def _clef(value: str) -> str:
    return value.split(",")[0]


def code_of(line: str) -> str:
    return _COMMENT.sub("", line)


def find_ctx_line(lines: list[str]) -> int:
    """Index of the ctx line (the first line whose first token is `ctx`; line 2, or later after comments)."""
    for i, line in enumerate(lines):
        tokens = code_of(line).split()
        if tokens and tokens[0] == "ctx":
            return i
    raise FixError("no ctx line")


def replace_ctx_line(line: str, new_ctx: str) -> str:
    """Replace the ctx text of a line, keeping a trailing comment and the spaces before it."""
    code = code_of(line)
    tail = line[len(code):]
    stripped = code.rstrip()
    return new_ctx + code[len(stripped):] + tail


# ------------------------------------------------------------------ the rename


def rename_head(token: str, old_clef: str, new_clef: str) -> tuple[str, int]:
    """The head token with the same place on the pentagrama, named with `new_clef`; and the new place."""
    m = _HEAD.match(token)
    if not m:
        raise FixError(f"not a head: {token!r}")
    ol, oo = BOTTOM_LINE[old_clef]
    nl, no = BOTTOM_LINE[new_clef]
    step = int(m["octave"]) * 7 + LETTERS.index(m["letter"])
    place = step - (oo * 7 + LETTERS.index(ol))
    new_step = no * 7 + LETTERS.index(nl) + place
    octave, li = divmod(new_step, 7)
    if not 0 <= octave <= 9:
        raise FixError(f"head {token!r} gets octave {octave} with {new_clef}: out of range")
    return f"{m['pre']}{m['sign'] or ''}{LETTERS[li]}{octave}", place


def rename_lines(
    lines: list[str], changes: dict[str, tuple[str, str]]
) -> tuple[list[str], int, list[dict]]:
    """Rename the heads of the pentagramas in `changes` ({staff: (old clef, new clef)}).

    Returns the new lines, the number of heads renamed and the odd heads (many ledger lines after the rename).
    """
    done: set[str] = set()  # staves whose clef mark has been met: nothing changes after it
    out: list[str] = []
    count = 0
    odd: list[dict] = []
    for index, line in enumerate(lines):
        code = code_of(line)
        tokens = code.split()
        if not tokens or tokens[0] == "ctx":
            out.append(line)
            continue
        if tokens[0] == "clef":
            if len(tokens) > 1:
                done.add(tokens[1])
            out.append(line)
            continue
        if not _PART.match(tokens[0]):
            out.append(line)
            continue
        state = {"staff": None}

        def sub(m: re.Match) -> str:
            nonlocal count
            token = m.group(0)
            if _PART.match(token):
                state["staff"] = token[0]
                return token
            staff = state["staff"]
            if staff not in changes or staff in done or ":" not in token or token.startswith("@"):
                return token
            heads, _, rest = token.rpartition(":")
            new_heads = []
            for head in heads.split(","):
                new, place = rename_head(head, *changes[staff])
                count += 1
                if ledger_lines(place) > LEDGER_WARN:
                    odd.append({"line": index + 1, "staff": staff, "head": head, "new": new,
                                "ledger_lines": ledger_lines(place)})
                new_heads.append(new)
            return ",".join(new_heads) + ":" + rest

        new_code = _TOKEN.sub(sub, code)
        out.append(new_code + line[len(code):])
    return out, count, odd


# ------------------------------------------------------------------ the key mark at the start


def set_start_key(lines: list[str], key: str) -> list[str]:
    """The `key <k>` mark after the clef marks at the start of the crop: add, fix or (key 0) drop it."""
    first = find_ctx_line(lines) + 1
    last_clef = None
    key_at = None
    for i in range(first, len(lines)):
        tokens = code_of(lines[i]).split()
        if not tokens:
            continue
        if tokens[0] == "clef":
            last_clef = i
        elif tokens[0] == "key":
            key_at = i
        else:
            break
    out = list(lines)
    if key_at is not None:
        if key == "0":
            del out[key_at]
        else:
            out[key_at] = replace_key_line(lines[key_at], key)
        return out
    if key == "0":
        return out
    at = (last_clef if last_clef is not None else find_ctx_line(lines)) + 1
    out.insert(at, f"key {key}")
    return out


def replace_key_line(line: str, key: str) -> str:
    code = code_of(line)
    stripped = code.rstrip()
    return f"key {key}" + code[len(stripped):] + line[len(code):]


# ------------------------------------------------------------------ one truth


def fix_truth_text(text: str, right_ctx: str, first_compas: bool) -> dict:
    """The new text of a truth for the right ctx. Returns a dict: text, changed, what, ..., or changed False."""
    lines = text.split("\n")
    ci = find_ctx_line(lines)
    old_ctx = code_of(lines[ci]).strip()
    if old_ctx == right_ctx:
        return {"changed": False, "old_ctx": old_ctx, "new_ctx": right_ctx}
    old_staves, old_key = parse_ctx(old_ctx)
    new_staves, new_key = parse_ctx(right_ctx)
    if list(old_staves) != list(new_staves):
        raise FixError(f"the staves differ ({list(old_staves)} -> {list(new_staves)}): not a clef or key fix")
    changes = {
        s: (_clef(old_staves[s]), _clef(new_staves[s]))
        for s in old_staves
        if _clef(old_staves[s]) != _clef(new_staves[s])
    }
    new_lines = list(lines)
    new_lines[ci] = replace_ctx_line(lines[ci], right_ctx)
    renamed, odd = 0, []
    if changes:
        new_lines, renamed, odd = rename_lines(new_lines, changes)
    key_changed = old_key != new_key
    if key_changed and first_compas:
        new_lines = set_start_key(new_lines, new_key)
    what = []
    if changes:
        what.append("clef")
    if old_staves != new_staves and not changes:
        what.append("small")
    if key_changed:
        what.append("key")
    return {
        "changed": True,
        "text": "\n".join(new_lines),
        "what": "+".join(what),
        "old_ctx": old_ctx,
        "new_ctx": right_ctx,
        "renamed": renamed,
        "odd": odd,
        "clef_changes": {s: list(v) for s, v in changes.items()},
    }


def changed_lines(old: str, new: str) -> list[dict]:
    """The old and new text of each changed line (a diff by lines, with the line number in the old text)."""
    a, b = old.split("\n"), new.split("\n")
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        if i2 - i1 == j2 - j1:  # a block of changed lines: one record per line
            out += [{"line": i1 + k + 1, "old": [a[i1 + k]], "new": [b[j1 + k]]} for k in range(i2 - i1)]
        else:
            out.append({"line": i1 + 1, "old": a[i1:i2], "new": b[j1:j2]})
    return out


# ------------------------------------------------------------------ the run


def check_text(text: str, name: str, scratch: Path) -> list[str]:
    """The lines of `gold.py check` for a text (written to a scratch file named like the truth)."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import gold  # noqa: PLC0415

    scratch.mkdir(parents=True, exist_ok=True)
    path = scratch / name
    path.write_text(text, encoding="utf-8")
    lines, _ = gold.check_lines([str(path)])
    return [x.replace(str(path), name) for x in lines]


def load_decisions(path: Path, verdicts: set[str] | None) -> list[tuple[str, str]]:
    out = []
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh, delimiter="\t"):
            if verdicts is not None and row.get("verdict") not in verdicts:
                continue
            out.append((row["crop"], row["right_ctx"].strip()))
    return out


def backup_once(src: Path, dst: Path) -> None:
    if not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def set_crops_ctx(raw: list[str], index: dict[str, int], crop: str, right_ctx: str) -> str | None:
    """Set the ctx of the crops.jsonl line of `crop` in `raw` (one text replace). Returns the old ctx, or None."""
    i = index[crop]
    obj = json.loads(raw[i])
    old = obj["ctx"]
    if old == right_ctx:
        return None
    needle = f'"ctx": {json.dumps(old, ensure_ascii=False)}'
    if raw[i].count(needle) != 1:
        raise FixError(f"{crop}: the ctx field is not in the usual form in crops.jsonl")
    raw[i] = raw[i].replace(needle, f'"ctx": {json.dumps(right_ctx, ensure_ascii=False)}')
    new = json.loads(raw[i])
    obj["ctx"] = right_ctx
    if new != obj:
        raise FixError(f"{crop}: the crops.jsonl line changed in more than the ctx")
    return old


def log_fix(audit: Path, record: dict) -> None:
    audit.mkdir(parents=True, exist_ok=True)
    with open(audit / "fixes.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def edit_line(crop: str, old: str, new: str, why: str, *, samples: Path = SAMPLES, audit: Path = AUDIT,
              dry_run: bool = False) -> None:
    """A hand edit of one line of a truth: `old` must be the whole text of a line (found once). Logged."""
    path = samples / "ann" / f"{crop}.ann"
    text = path.read_text(encoding="utf-8")
    lines = text.split("\n")
    hits = [i for i, x in enumerate(lines) if x == old]
    if len(hits) != 1:
        raise FixError(f"{crop}: the line {old!r} is found {len(hits)} times")
    lines[hits[0]] = new
    new_text = "\n".join(lines)
    print(f"{crop}: manual edit, line {hits[0] + 1}:\n  - {old}\n  + {new}")
    if dry_run:
        return
    backup_once(path, audit / "backup" / "ann" / f"{crop}.ann")
    path.write_text(new_text, encoding="utf-8")
    log_fix(audit, {"crop": crop, "what": "manual", "why": why,
                    "lines": [{"line": hits[0] + 1, "old": [old], "new": [new]}]})


def run(decisions: list[tuple[str, str]], *, samples: Path = SAMPLES, audit: Path = AUDIT,
        dry_run: bool = False) -> dict:
    crops_path = samples / "crops.jsonl"
    raw = crops_path.read_text(encoding="utf-8").split("\n")
    index: dict[str, int] = {}
    compases: dict[str, list[int]] = {}
    for i, line in enumerate(raw):
        if line.strip():
            obj = json.loads(line)
            index[obj["id"]] = i
            compases[obj["id"]] = obj["compases"]
    summary = {"crops_ctx": 0, "truth_clef": 0, "truth_key": 0, "truth_other": 0, "renamed": 0, "odd": [],
               "warnings": [], "validator": []}
    work = audit / "scratch-check"
    pending: list[tuple[Path, str, dict]] = []
    for crop, right in decisions:
        if crop not in index:
            raise FixError(f"{crop}: not in crops.jsonl")
        parse_ctx(right)
        old_crops = set_crops_ctx(raw, index, crop, right)
        if old_crops is not None:
            summary["crops_ctx"] += 1
        path = samples / "ann" / f"{crop}.ann"
        text = path.read_text(encoding="utf-8")
        first = compases[crop][0] == 1
        res = fix_truth_text(text, right, first)
        if not res["changed"]:
            # the truth already has the right ctx: report a missing start key mark only
            if first and parse_ctx(right)[1] != "0":
                marks = [code_of(x).split() for x in text.split("\n")]
                if not any(t[:1] == ["key"] for t in marks):
                    summary["warnings"].append(f"{crop}: first compás, key={parse_ctx(right)[1]}, no key mark")
            print(f"{crop}: crops.jsonl ctx {'set' if old_crops else 'already right'}; truth already right")
            continue
        what = res["what"]
        summary["renamed"] += res["renamed"]
        summary["truth_clef"] += "clef" in what
        summary["truth_key"] += "key" in what
        summary["truth_other"] += what == "small"
        summary["odd"] += [{"crop": crop, **o} for o in res["odd"]]
        diff = changed_lines(text, res["text"])
        before = check_text(text, f"{crop}.ann", work / "before")
        after = check_text(res["text"], f"{crop}.ann", work / "after")
        summary["validator"].append({"crop": crop, "before": before, "after": after})
        print(f"{crop}: truth {what}: {res['old_ctx']} -> {res['new_ctx']}; {res['renamed']} heads renamed; "
              f"check before: {'; '.join(before)} | after: {'; '.join(after)}")
        for d in diff:
            for o in d["old"]:
                print(f"  - {d['line']}: {o}")
            for n in d["new"]:
                print(f"  + {d['line']}: {n}")
        for o in res["odd"]:
            print(f"  ODD: {o}")
        pending.append((path, res["text"], {
            "crop": crop, "what": what, "old_ctx": res["old_ctx"], "new_ctx": res["new_ctx"],
            "crops_jsonl_old_ctx": old_crops, "heads_renamed": res["renamed"],
            "clef_changes": res["clef_changes"], "lines": diff, "odd": res["odd"],
            "check_before": before, "check_after": after,
        }))
    if dry_run:
        print("dry run: nothing written")
        return summary
    if summary["crops_ctx"] or pending:
        backup_once(crops_path, audit / "backup" / "crops.jsonl")
    for path, new_text, record in pending:
        backup_once(path, audit / "backup" / "ann" / path.name)
        path.write_text(new_text, encoding="utf-8")
        log_fix(audit, record)
    if summary["crops_ctx"]:
        crops_path.write_text("\n".join(raw), encoding="utf-8")
        log_fix(audit, {"crop": "*", "what": "crops.jsonl", "ctx_changed": summary["crops_ctx"]})
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m lab.truth_audit.fix_ctx", description=__doc__.split("\n")[0])
    ap.add_argument("decisions", type=Path, help="a TSV with the columns crop and right_ctx")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--verdicts", default=None, help="comma list of verdicts to keep (column `verdict`)")
    ap.add_argument("--samples", type=Path, default=SAMPLES)
    ap.add_argument("--audit", type=Path, default=AUDIT)
    args = ap.parse_args(argv)
    verdicts = set(args.verdicts.split(",")) if args.verdicts else None
    decisions = load_decisions(args.decisions, verdicts)
    summary = run(decisions, samples=args.samples, audit=args.audit, dry_run=args.dry_run)
    print(json.dumps({k: v for k, v in summary.items() if k != "validator"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
