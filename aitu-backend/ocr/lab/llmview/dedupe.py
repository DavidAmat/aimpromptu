"""Fold a head that a reader wrote twice in one column into the canonical form of the `.ann` format (task 3.1.3.1 follow-up).

    PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.llmview.dedupe <in_dir> <out_dir>

No LLM, code only. Within each column line and each pentagrama part, a head (same letter and octave) that is written plainly in two or
more units (`=` heads are not counted) is one head with two stems at most (format 08-annotation-format.md, sections 4, 4.1 and 5.4):

- both units are on a grupo (`b<id>`): the head is written once and again as `=<head>` in the later unit (section 5.4);
- exactly one unit is on a grupo: the head is a note of the grupo; the other stem is ignored, so the head is removed from the unit that is
  not on a grupo (the unit goes if it has no head left; its trino moves to the grupo unit when that has none) (section 4.1, figure table);
- no unit is on a grupo: the head is written once, in the unit with the shorter figure (the first one when the figures are equal);
  its puntillo is its own, the puntillo of the other stem is dropped with it (sections 4 and 4.1).

The printed sign and the `~` of either occurrence are kept on the head that stays plain (`=` carries neither). Nothing else is touched:
only the column lines that change are rewritten (by the writer of `aitu_ocr.annotation`, counts as they are in the model); every other
line of the text is kept byte for byte. A column is left as it was when its fold would add a validation error, when the two occurrences
have two different printed signs, when two of them are on the same grupo, or when an `=` of that head is already there; `Stats` counts them.
"""

from __future__ import annotations

import argparse
import copy
import shutil
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from aitu_ocr.annotation import Annotation, Column, Head, Unit, parse_all, validate
from aitu_ocr.annotation.write import unit_text


@dataclass
class Stats:
    columns: int = 0  # columns changed
    case_grupo_both: int = 0  # keys folded to `=`
    case_one_grupo: int = 0  # keys removed from the non-grupo unit
    case_none: int = 0  # keys kept once in the shorter figure
    units_dropped: int = 0
    skipped_conflict: int = 0  # columns left as they were: different printed signs, same grupo, or an `=` already there
    skipped_invalid: int = 0  # columns left as they were: the fold would make the annotation invalid
    unreadable: int = 0

    def add(self, other: "Stats") -> None:
        for f in self.__dataclass_fields__:
            setattr(self, f, getattr(self, f) + getattr(other, f))


def _key(head: Head) -> tuple[str, int]:
    return (head.letter, head.octave)


def _fold_part(units: list[Unit], stats: Stats) -> bool:
    """Fold the duplicate heads of one part in place. False (and `units` untouched) when a conflict forbids it."""
    work = copy.deepcopy(units)
    occ: dict[tuple[str, int], list[tuple[int, Head]]] = {}
    again: set[tuple[str, int]] = set()
    for ui, u in enumerate(work):
        seen_here: set[tuple[str, int]] = set()
        for h in u.heads:
            k = _key(h)
            if h.again:
                again.add(k)
            elif k in seen_here:
                again.add(k)  # a head twice inside one unit: not ours to fold
            else:
                seen_here.add(k)
                occ.setdefault(k, []).append((ui, h))
    delta = Stats()
    changed = False
    drop: set[int] = set()
    for k, found in occ.items():
        if len(found) < 2:
            continue
        if k in again:
            delta.skipped_conflict += 1
            return _leave(stats, delta)
        signs = {h.sign for _, h in found if h.sign is not None}
        if len(signs) > 1:
            delta.skipped_conflict += 1
            return _leave(stats, delta)
        sign = next(iter(signs), None)
        tie = any(h.tie for _, h in found)
        grupo = [(ui, h) for ui, h in found if work[ui].grupo is not None]
        plain = [(ui, h) for ui, h in found if work[ui].grupo is None]
        if grupo:
            ids = [work[ui].grupo for ui, _ in grupo]
            if len(set(ids)) != len(ids):
                delta.skipped_conflict += 1
                return _leave(stats, delta)
            keep_ui, keep_head = grupo[0]
            for ui, h in grupo[1:]:
                h.again, h.sign, h.tie = True, None, False
            for ui, h in plain:
                _remove(work, ui, h, keep_ui, drop)
            if plain:
                delta.case_one_grupo += 1
            else:
                delta.case_grupo_both += 1
        else:
            keep_ui, keep_head = min(found, key=lambda t: (-work[t[0]].figure, t[0]))
            for ui, h in found:
                if h is not keep_head:
                    _remove(work, ui, h, keep_ui, drop)
            delta.case_none += 1
        keep_head.sign, keep_head.tie = sign, tie
        changed = True
    if not changed:
        return True
    out = [u for i, u in enumerate(work) if i not in drop]
    delta.units_dropped += len(drop)
    units[:] = out
    stats.add(delta)
    return True


def _leave(stats: Stats, delta: Stats) -> bool:
    stats.skipped_conflict += delta.skipped_conflict
    return False


def _remove(work: list[Unit], ui: int, head: Head, keep_ui: int, drop: set[int]) -> None:
    unit = work[ui]
    unit.heads = [h for h in unit.heads if h is not head]
    if not unit.heads:
        drop.add(ui)
        if unit.trill and work[keep_ui].trill is None:
            work[keep_ui].trill = unit.trill


def _column_text(col: Column) -> str:
    tokens: list[str] = []
    for staff, units in col.parts.items():
        tokens.append(f"{staff}:")
        tokens.extend(unit_text(u, u.counts) for u in units)
    return " ".join(tokens)


def _error_codes(ann: Annotation) -> Counter:
    return Counter(p.code for p in validate(ann) if p.level == "error")


def dedupe_stats(ann_text: str) -> tuple[str, Stats]:
    """(the folded text, what was done). The text is returned unchanged when it does not parse or nothing changes."""
    stats = Stats()
    ann, errors = parse_all(ann_text)
    if ann is None or errors:
        stats.unreadable = 1
        return ann_text, stats
    base = _error_codes(ann)
    new_lines: dict[int, str] = {}
    for i, line in enumerate(ann.lines):
        if not isinstance(line, Column) or line.line is None:
            continue
        trial = Column(parts={s: list(us) for s, us in line.parts.items()}, line=line.line)
        trial_stats = Stats()
        # deep copies of the units are made inside _fold_part; the originals stay until the column is accepted
        done = {}
        ok = True
        for staff, units in trial.parts.items():
            copy_units = list(units)
            if not _fold_part(copy_units, trial_stats):
                ok = False
                break
            done[staff] = copy_units
        if not ok:
            stats.skipped_conflict += trial_stats.skipped_conflict
            continue
        if not trial_stats.columns and trial_stats.case_grupo_both + trial_stats.case_one_grupo + trial_stats.case_none == 0:
            continue
        trial.parts = done
        old = ann.lines[i]
        ann.lines[i] = trial
        if any(_error_codes(ann)[c] > base[c] for c in _error_codes(ann)):
            ann.lines[i] = old
            stats.skipped_invalid += 1
            continue
        trial_stats.columns = 1
        stats.add(trial_stats)
        new_lines[line.line] = _column_text(trial)
    if not new_lines:
        return ann_text, stats
    raw = ann_text.split("\n")
    for number, text in new_lines.items():
        raw[number - 1] = text
    return "\n".join(raw), stats


def dedupe(ann_text: str) -> str:
    """The text with every duplicated head folded; see the module docstring."""
    return dedupe_stats(ann_text)[0]


def dedupe_dir(in_dir: Path, out_dir: Path) -> tuple[Stats, list[str]]:
    """Every `<crop>.ann` of `in_dir` folded into `out_dir` (calls.jsonl copied). Returns the totals and the crops changed."""
    in_dir, out_dir = Path(in_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    total = Stats()
    changed: list[str] = []
    for p in sorted(in_dir.glob("*.ann")):
        text = p.read_text(encoding="utf-8")
        new, st = dedupe_stats(text)
        total.add(st)
        if new != text:
            changed.append(p.stem)
        (out_dir / p.name).write_text(new, encoding="utf-8")
    calls = in_dir / "calls.jsonl"
    if calls.is_file():
        shutil.copyfile(calls, out_dir / "calls.jsonl")
    return total, changed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m lab.llmview.dedupe", description=__doc__.split("\n")[0])
    ap.add_argument("in_dir", type=Path)
    ap.add_argument("out_dir", type=Path)
    args = ap.parse_args(argv)
    if args.in_dir.resolve() == args.out_dir.resolve():
        print("in_dir and out_dir are the same folder: refused", file=sys.stderr)
        return 2
    total, changed = dedupe_dir(args.in_dir, args.out_dir)
    print(f"{len(changed)} crops changed, {total}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
