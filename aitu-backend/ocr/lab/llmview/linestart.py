"""The marks that open a línea, added when the reader forgot them (task 3.1.3, second fix).

    from lab.llmview.linestart import add_line_start, starts_line

Format rule (08-annotation-format.md, section 7): the first compás of a línea shows the clefs and the armadura, written as marks, top pentagrama first, then
the armadura (`clef U treble`, `clef L bass`, `key 3b`); the `key` mark equals the `key=` of the context line, and with no armadura (`key=0`) there is no `key` mark.
The truths agree (435 of the 439 truths of a crop that starts a línea; the other 4 have a pentagrama X or Y without a clef mark), so the rule is applied to the
pentagramas U and L only (a clef mark of X or Y that the reader wrote is kept, in the order of the ctx). No LLM, code only.

A crop starts a línea when its id ends with `__c1` or `__c1-<n>`. For such a crop, the missing `clef U <clef of U in the ctx>`, `clef L <clef of L in the ctx>` and
`key <k>` (k != 0) are written right after the ctx line, before any column, in that order. A mark the reader wrote before the first column is kept as the reader
wrote it (never duplicated; its value is not judged); when the first mark of that kind (the clef of that pentagrama, or `key`) written after the first column
and before the second one has the value of the ctx, the reader put the opening mark in the wrong place and the item is not added (a later mark with another value is a change in the
middle of the línea and does not stop it). Nothing changes when nothing is missing, when the text does not parse, or when the crop does not start a línea.
"""

from __future__ import annotations

import re

from aitu_ocr.annotation import Column, Mark, parse_all

_START = re.compile(r"__c1(?:-\d+)?$")


def starts_line(crop_id: str) -> bool:
    """True when the crop id is that of a crop that starts a línea (`...__c1` or `...__c1-<n>`)."""
    cid = crop_id[:-4] if crop_id.endswith(".ann") else crop_id
    return bool(_START.search(cid))


def add_line_start(ann_text: str, crop_id: str) -> str:
    """The reading with the clef and key marks of the start of a línea added where they are missing; see the module docstring."""
    if not starts_line(crop_id):
        return ann_text
    ann, errors = parse_all(ann_text)
    if ann is None or errors:
        return ann_text
    raw = ann_text.split("\n")
    ctx_at = next((i for i, l in enumerate(raw) if l.strip().startswith("ctx ") or l.strip() == "ctx"), None)
    if ctx_at is None:
        return ann_text
    first_col = next((l.line for l in ann.lines if isinstance(l, Column) and l.line is not None), None)
    cols = [l.line for l in ann.lines if isinstance(l, Column) and l.line is not None]
    second_col = cols[1] if len(cols) > 1 else None
    marks = [m for m in ann.lines if isinstance(m, Mark) and m.line is not None]

    def find(kind: str, staff: str | None, before: bool) -> Mark | None:
        for m in marks:
            if m.kind != kind or m.staff != staff:
                continue
            if before == (first_col is None or m.line < first_col):
                return m
        return None

    def misplaced(kind: str, staff: str | None, value: str) -> bool:
        """The first mark of that kind after the first column, when it comes before the second column and says the value of the left edge: the reader put the
        opening mark in the wrong place (a mark with another value, or one further on, is a change or a warning mark in the middle of the línea: the edge still
        needs its own mark before)."""
        if first_col is None:
            return False
        later = [m for m in marks if m.kind == kind and m.staff == staff and m.line > first_col]
        return bool(later) and later[0].value == value and (second_col is None or later[0].line < second_col)

    wanted: list[tuple[str, str | None, str, str]] = []  # (kind, staff, value of the ctx, the line to write when missing)
    for s in ann.staves:
        # X and Y (extra or small pentagramas) are never added, but the clef mark the reader wrote for them keeps its place in the ctx order (as the truths do)
        wanted.append(("clef", s.name, s.clef, f"clef {s.name} {s.clef}" if s.name in ("U", "L") else ""))
    if ann.key != "0":
        wanted.append(("key", None, ann.key, f"key {ann.key}"))
    header: list[str] = []
    taken: set[int] = set()  # 0-based raw indexes of reader marks that move into the header
    added = False
    for kind, staff, value, text in wanted:
        have = find(kind, staff, before=True)
        if have is not None:
            header.append(raw[have.line - 1])
            taken.add(have.line - 1)
        elif text and not misplaced(kind, staff, value):
            header.append(text)
            added = True
    if not added:
        return ann_text
    rest = [l for i, l in enumerate(raw) if i > ctx_at and i not in taken]
    return "\n".join(raw[: ctx_at + 1] + header + rest)
