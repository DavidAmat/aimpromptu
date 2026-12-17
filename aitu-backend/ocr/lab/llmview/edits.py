"""The edit form of the view (`edit 1`, subphase 3.1.3, spec section 2.2).

The prompt shows a base view as numbered lines (`number`); the answer is a list of edits (`apply`), one per line:

    ok              no change (the only line)
    <n> = <line>    replace base line n
    <n> -           delete base line n
    <n> + <line>    insert a new line after base line n (`0 + ...` at the start; several inserts after one n keep their order)

Line numbers always refer to the base listing (they never shift). Fences and blank lines of the answer are ignored.
A bad edit raises `EditError` (the message is for the repair call).
"""

from __future__ import annotations

import re

from aitu_ocr.annotation import parse_all


class EditError(ValueError):
    """A bad edit. `messages`: one string per problem."""

    def __init__(self, messages: list[str] | str):
        self.messages = [messages] if isinstance(messages, str) else list(messages)
        super().__init__("\n".join(self.messages))


_FENCE = re.compile(r"^`{3,}")
_REPLACE = re.compile(r"^(\d+)\s*=\s*(.*)$")
_DELETE = re.compile(r"^(\d+)\s*-\s*$")
_INSERT = re.compile(r"^(\d+)\s*\+\s*(.*)$")
FORM = "the edits are `ok`, `<n> = <line>`, `<n> - ` and `<n> + <line>`, with n a line number of the base listing"


def base_lines(view_text: str) -> list[str]:
    """The lines of a view that `number` numbers: every line that is not blank (stripped), in order."""
    return [s for s in (raw.strip() for raw in view_text.splitlines()) if s]


def number(view_text: str) -> str:
    """The numbered listing shown to the LLM: `<n> <line>`, n from 1."""
    return "\n".join(f"{i} {line}" for i, line in enumerate(base_lines(view_text), start=1)) + "\n"


def _check_line(text: str, where: str) -> None:
    """A syntax check of one new line (the staff names are checked later by `from_view`)."""
    _, errors = parse_all("ann 1\nctx U=treble key=0\n" + text + "\n")
    if errors:
        raise EditError([f"{where}: `{text}`: {e.message}" for e in errors])


def apply(base_view: str, answer: str) -> str:
    """The view after the edits of `answer`. Raises `EditError` on a number out of range, a repeated edit of one line, an empty
    line, a line that does not parse, or a line that is not an edit."""
    base = base_lines(base_view)
    edits = [s for s in (raw.strip() for raw in answer.splitlines()) if s and not _FENCE.match(s)]
    if not edits:
        raise EditError(f"the answer is empty: {FORM}")
    if any(e.lower() == "ok" for e in edits):
        if len(edits) > 1:
            raise EditError("`ok` is the only line of an answer with no change; it cannot go with other edits")
        return "\n".join(base) + ("\n" if base else "")
    replaced: dict[int, str] = {}
    deleted: set[int] = set()
    inserts: dict[int, list[str]] = {}
    errors: list[str] = []

    def in_range(n: int, edit: str, lo: int) -> bool:
        if lo <= n <= len(base):
            return True
        errors.append(f"`{edit}`: there is no line {n} in the base (lines {lo} to {len(base)})")
        return False

    for edit in edits:
        m = _REPLACE.match(edit)
        if m:
            n, text = int(m.group(1)), m.group(2).strip()
            if not text:
                errors.append(f"`{edit}`: a replacement needs its line; to delete line {n} write `{n} -`")
            elif in_range(n, edit, 1):
                if n in replaced or n in deleted:
                    errors.append(f"`{edit}`: line {n} is edited twice")
                else:
                    try:
                        _check_line(text, f"`{edit}`")
                    except EditError as exc:
                        errors.extend(exc.messages)
                    replaced[n] = text
            continue
        m = _DELETE.match(edit)
        if m:
            n = int(m.group(1))
            if in_range(n, edit, 1):
                if n in replaced or n in deleted:
                    errors.append(f"`{edit}`: line {n} is edited twice")
                deleted.add(n)
            continue
        m = _INSERT.match(edit)
        if m:
            n, text = int(m.group(1)), m.group(2).strip()
            if not text:
                errors.append(f"`{edit}`: an insert needs its line")
            elif in_range(n, edit, 0):
                try:
                    _check_line(text, f"`{edit}`")
                except EditError as exc:
                    errors.extend(exc.messages)
                inserts.setdefault(n, []).append(text)
            continue
        errors.append(f"`{edit}` is not an edit: {FORM}")
    if errors:
        raise EditError(errors)
    out = list(inserts.get(0, []))
    for i, line in enumerate(base, start=1):
        if i in replaced:
            out.append(replaced[i])
        elif i not in deleted:
            out.append(line)
        out.extend(inserts.get(i, []))
    return "\n".join(out) + ("\n" if out else "")
