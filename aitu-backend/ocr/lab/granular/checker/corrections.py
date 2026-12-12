"""The closed list of corrections of the checker (Phase 3B.3.4): README.md section 5.

What the LLM may answer is turned here into the edits of ``lab.granular.checks.edits`` (its README section 2) and applied
with ``edits.apply``. Code only: no image, no network. ``edits`` is imported lazily (``_load_edits``) so the validation and
the mapping work without it.

    apply(ann_text, ids, corrections) -> (new_ann_text, applied, refused)
    to_edits(ann_text, ids, correction) -> list[edit]        (raises CorrectionError)
    check(ann_text, ids, correction) -> (edits, None) | (None, reason)

``ids``: ``{"h1": {"column": c, "pentagrama": "U", "unit": k, "head": j, "line": i}, ...}``; ``column`` is the 0-based index
among the column lines only (the address of checks/README.md section 1).
``applied``: ``[{"index", "correction", "edits"}]``; ``refused``: ``[{"index", "correction", "reason"}]``, ``index`` being the
position in the list given (a correction that is not a dict is kept as it came).
"""

from __future__ import annotations

import re
from typing import Any

from aitu_ocr.annotation import AnnError, parse
from aitu_ocr.annotation.model import FIGURES, Column

OPS = ("place", "sign", "figure", "remove", "add")
WHERES = ("chord", "column", "after")
SIGNS_TO = ("#", "b", "n", "x", "bb")

_NOTE = re.compile(r"^(bb|b|n|#|x)?([A-G])(\d)$")
_PLACE = re.compile(r"^([A-G])(\d)$")
_FIGURE = re.compile(r"^(\d+)(\.{0,2})$")


class CorrectionError(ValueError):
    """A correction that is not on the closed list, or whose values are wrong: the message is the reason."""


def _load_edits():
    """The edits module of 3B.3.3 (imported when needed; tests may replace this function)."""
    from lab.granular.checks import edits

    return edits


# ---------------------------------------------------------------------------------------------------------------- values


def _note(value: Any, what: str = "note") -> str:
    """A note name with its printed sign (``#F4``, ``bbB3``, ``C5``), as a string."""
    if not isinstance(value, str) or not _NOTE.match(value.strip()):
        raise CorrectionError(f"{what} {value!r} is not a note name like '#F4', 'bB3' or 'C5'")
    return value.strip()


def _place_name(value: Any) -> str:
    if not isinstance(value, str) or not _PLACE.match(value.strip()):
        raise CorrectionError(f"'to' {value!r} is not a letter and an octave like 'D5'")
    return value.strip()


def _sign(value: Any) -> str | None:
    if value is None or value == "none":
        return None
    if not isinstance(value, str) or value.strip() not in SIGNS_TO:
        raise CorrectionError(f"'to' {value!r} is not one of # b n x bb none")
    return value.strip()


def _figure(value: Any, what: str = "figure") -> tuple[int, int]:
    """(figure, dots) of ``"8"``, ``"8."``, ``"4.."`` or an integer."""
    if isinstance(value, bool):
        raise CorrectionError(f"{what} {value!r} is not a figure")
    if isinstance(value, int):
        value = str(value)
    if not isinstance(value, str):
        raise CorrectionError(f"{what} {value!r} is not a figure like '8' or '8.'")
    m = _FIGURE.match(value.strip())
    if not m:
        raise CorrectionError(f"{what} {value!r} is not a figure like '8' or '8.'")
    fig, dots = int(m.group(1)), len(m.group(2))
    if fig not in FIGURES:
        raise CorrectionError(f"{what} {value!r}: the figure must be one of {', '.join(map(str, FIGURES))}")
    return fig, dots


def _text_figure(fig: int, dots: int) -> str:
    return f"{fig}{'.' * dots}"


# -------------------------------------------------------------------------------------------------------------- ids


def _address(ids: dict, key: Any, field: str) -> dict:
    if not isinstance(key, str) or not key.strip():
        raise CorrectionError(f"'{field}' is missing")
    key = key.strip()
    info = ids.get(key)
    if info is None and key.lower() in ids:
        info = ids[key.lower()]
    if info is None:
        raise CorrectionError(f"unknown id {key!r}")
    try:
        return {"column": int(info["column"]), "pentagrama": str(info["pentagrama"]), "unit": int(info["unit"]),
                "head": int(info["head"])}
    except (KeyError, TypeError, ValueError):
        raise CorrectionError(f"id {key!r} has no full address") from None


def _unit_of(ann, addr: dict, key: Any):
    cols = ann.columns
    c, p, u, h = addr["column"], addr["pentagrama"], addr["unit"], addr["head"]
    if not 0 <= c < len(cols) or p not in cols[c].parts or not 0 <= u < len(cols[c].parts[p]):
        raise CorrectionError(f"id {key!r} is not in the text (column {c}, {p}, unit {u})")
    unit = cols[c].parts[p][u]
    if not 0 <= h < len(unit.heads):
        raise CorrectionError(f"id {key!r} is not in the text (head {h} of a unit of {len(unit.heads)})")
    return unit, unit.heads[h]


def head_key(correction: dict) -> str | None:
    """The id a correction is about as 'its head' (for the one-correction-per-head rule); None for an add."""
    if isinstance(correction, dict) and correction.get("op") in ("place", "sign", "figure", "remove"):
        k = correction.get("head")
        return k.strip().lower() if isinstance(k, str) else None
    return None


# --------------------------------------------------------------------------------------------------------- the mapping


def _to_edits(ann, ids: dict, corr: Any) -> list[dict]:
    if not isinstance(corr, dict):
        raise CorrectionError("a correction must be an object")
    op = corr.get("op")
    if op not in OPS:
        raise CorrectionError(f"unknown op {op!r}")

    if op == "add":
        return _add_edits(ann, ids, corr)

    key = corr.get("head")
    addr = _address(ids, key, "head")
    unit, head = _unit_of(ann, addr, key)
    where = {"column": addr["column"], "pentagrama": addr["pentagrama"], "unit": addr["unit"]}

    if op == "remove":
        return [{"op": "remove-head", **where, "head": addr["head"]}]

    if op == "place":
        to = _place_name(corr.get("to"))
        if to == head.name:
            raise CorrectionError(f"no change: {key} is already {to}")
        return [{"op": "place", **where, "head": addr["head"], "to": to}]

    if op == "sign":
        to = _sign(corr.get("to"))
        if to == head.sign:
            raise CorrectionError(f"no change: the sign of {key} is already {to or 'none'}")
        return [{"op": "sign", **where, "head": addr["head"], "to": to}]

    # figure: the figure and the puntillos of the whole unit
    fig, dots = _figure(corr.get("to"), "'to'")
    out = []
    if fig != unit.figure:
        out.append({"op": "figure", **where, "to": fig})
    if dots != unit.dots:
        out.append({"op": "dots", **where, "to": dots})
    if not out:
        raise CorrectionError(f"no change: the unit of {key} is already {_text_figure(fig, dots)}")
    return out


def _add_edits(ann, ids: dict, corr: dict) -> list[dict]:
    key = corr.get("beside")
    addr = _address(ids, key, "beside")
    _unit_of(ann, addr, key)
    note = _note(corr.get("note"))
    where = corr.get("where")
    if where not in WHERES:
        raise CorrectionError(f"'where' {where!r} is not one of chord, column, after")
    if where == "chord":
        return [{"op": "add-head", "column": addr["column"], "pentagrama": addr["pentagrama"], "unit": addr["unit"],
                 "head": note}]
    staff = corr.get("staff")
    names = [s.name for s in ann.staves]
    if staff not in names:
        raise CorrectionError(f"'staff' {staff!r} is not one of the staves of the context ({', '.join(names)})")
    fig, dots = _figure(corr.get("figure"), "'figure'")
    unit_text = f"{note}:{_text_figure(fig, dots)}"
    if where == "column":
        return [{"op": "add-unit", "column": addr["column"], "pentagrama": staff, "unit": unit_text}]
    # "after": the model sees one pentagrama per patch, so it cannot tell that the missed note stands on the vertical line of a note of
    # another pentagrama. When exactly one column lies between the column of `beside` and the next column with a head of `staff`, the note
    # is put in that column (a note on the vertical line of the other hand is one column, format section 4); otherwise a new column.
    cols = [ln for ln in ann.lines if isinstance(ln, Column)]
    start = addr["column"]
    nxt = next((j for j in range(start + 1, len(cols)) if staff in cols[j].parts), len(cols))
    between = list(range(start + 1, nxt))
    if len(between) == 1:
        return [{"op": "add-unit", "column": between[0], "pentagrama": staff, "unit": unit_text}]
    return [{"op": "add-column", "before": start + 1, "text": f"{staff}: {unit_text}"}]


def _parse(ann_text: str):
    try:
        return parse(ann_text)
    except AnnError as exc:
        raise CorrectionError(f"the proposed text does not parse: {exc}") from None


def to_edits(ann_text: str, ids: dict, correction: dict) -> list[dict]:
    """The edits (``lab.granular.checks.edits`` section 2) of one correction; raises ``CorrectionError`` with the reason.

    Only the edits that change something are given (a figure correction with the figure already there gives the ``dots``
    edit only). Values and addresses are validated here; ``edits.apply`` is not called."""
    return _to_edits(_parse(ann_text), ids, correction)


def check(ann_text: str, ids: dict, correction: dict) -> tuple[list[dict] | None, str | None]:
    """One correction alone: ``(edits, None)`` when it maps and ``edits.apply`` accepts it alone, else ``(None, reason)``."""
    try:
        ann = _parse(ann_text)
        edits = _to_edits(ann, ids, correction)
    except CorrectionError as exc:
        return None, str(exc)
    err = _try_apply(ann_text, edits)
    return (edits, None) if err is None else (None, err)


def _run(mod, ann_text: str, groups: list[list[dict]]) -> str:
    """``mod.apply`` of the edits of several corrections (``groups``: one edit list per correction), every address referring
    to ``ann_text``.

    ``edits.apply`` refuses two edits of one unit, so the ``figure`` + ``dots`` pair of one correction (``"8."``) cannot go in
    one call: its ``dots`` edits go first in a call of their own (nothing moves: only the puntillos change, so every address
    stays the same), then all the other edits in a second call."""
    first, rest = [], []
    for edits in groups:
        paired = any(e["op"] == "figure" for e in edits) and any(e["op"] == "dots" for e in edits)
        for e in edits:
            (first if paired and e["op"] == "dots" else rest).append(e)
    text = mod.apply(ann_text, first) if first else ann_text
    return mod.apply(text, rest) if rest or not first else text


def _try_apply(ann_text: str, edits: list[dict]) -> str | None:
    """None when ``edits.apply`` accepts the edits (of one correction), else the reason."""
    mod = _load_edits()
    try:
        _run(mod, ann_text, [edits])
    except mod.EditError as exc:
        return f"edit refused: {exc}"
    return None


# ----------------------------------------------------------------------------------------------------------- apply


def apply(ann_text: str, ids: dict, corrections: list) -> tuple[str, list[dict], list[dict]]:
    """Apply a list of corrections to a proposed annotation: ``(new_ann_text, applied, refused)``.

    1. Each correction is checked alone (``check``): unknown op or id, a bad value, a change that is none, an edit that
       ``edits.apply`` refuses alone.
    2. Two corrections on one head (same id): the first accepted wins, the later is refused.
    3. The accepted edits go to one ``edits.apply`` call (every address refers to ``ann_text``). If that is refused, the
       corrections are tried one by one in order, each kept only when the ones kept before and it still apply jointly;
       the others are refused with the reason of the failed joint apply.
    """
    corrections = list(corrections or [])
    applied: list[dict] = []
    refused: list[dict] = []

    def refuse(i, corr, reason):
        refused.append({"index": i, "correction": corr, "reason": reason})

    accepted: list[dict] = []
    seen: dict[str, int] = {}
    for i, corr in enumerate(corrections):
        edits, reason = check(ann_text, ids, corr)
        if edits is None:
            refuse(i, corr, reason)
            continue
        key = head_key(corr)
        if key is not None and key in seen:
            refuse(i, corr, f"{key} is already corrected by correction {seen[key]}")
            continue
        if key is not None:
            seen[key] = i
        accepted.append({"index": i, "correction": corr, "edits": edits})

    if not accepted:
        return ann_text, applied, refused

    mod = _load_edits()
    try:
        return _run(mod, ann_text, [a["edits"] for a in accepted]), applied + accepted, refused
    except mod.EditError:
        pass

    kept: list[dict] = []
    new_text = ann_text
    for a in accepted:
        try:
            new_text = _run(mod, ann_text, [k["edits"] for k in kept] + [a["edits"]])
            kept.append(a)
        except mod.EditError as exc:
            refuse(a["index"], a["correction"], f"does not apply together with the others: {exc}")
    refused.sort(key=lambda r: r["index"])
    return new_text, kept, refused
