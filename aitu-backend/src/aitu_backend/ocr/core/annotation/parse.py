# Copied from aitu-backend/ocr/aitu_ocr/annotation/parse.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The parser of an annotation: text -> `Annotation`. Syntax only; the meaning is checked by `validate`.

Every error is an `AnnError` with the line, the token and a message that says what is wrong and the right
form, so that a transcriber that wrote the line can fix it from the message alone.
"""

from __future__ import annotations

import re

from .model import (
    BAR_KINDS,
    CLEFS,
    FIGURES,
    MARK_KINDS,
    OCTAVA_ENDS,
    OCTAVA_KINDS,
    Annotation,
    Column,
    Head,
    Mark,
    Staff,
    Unit,
)

HEAD_FORM = (
    "a head is <sign><letter><octave>: `C4`, `#F4`, `bB3`, `nE4`, `xF4`, `bbB3`, `~bE5`, `=E5`"
)
FIGURE_FORM = "1 redonda, 2 blanca, 4 negra, 8 corchea, 16 semicorchea, 32 fusa, 64 semifusa"
TAG_FORM = (
    "the tags are `up` or `dn`, `b<id>` or `b<id>=<left>/<right>`, `t<id>=<n>`, `gr`, `gr/` or `sm`, "
    "`tr`, `zz` or `trzz` (with a sign: `tr#`), and `@<field>`"
)
KEY_FORM = "`0`, `1#` to `7#` or `1b` to `7b`"
LINE_FORM = (
    "a line is a column (`U: C4:4 L: C3:4`) or a mark (`bar`, `clef U bass`, `key 2#`, `8va U start`, "
    "`zzend U`, `rest 8`)"
)

_SIGN = r"(?:bb|b|#|n|x)"
_HEAD = re.compile(rf"^(?P<pre>[~=]?)(?P<sign>{_SIGN})?(?P<letter>[A-G])(?P<octave>\d)$")
_UNIT_FIG = re.compile(r"^(?P<figure>\d+)(?P<dots>\.*)$")
_PART = re.compile(r"^(?P<name>[A-Z]):$")
_STAFF = re.compile(r"^[A-Z]$")
_KEY = re.compile(r"^(?:0|[1-7][#b])$")
_GRUPO = re.compile(r"^b(?P<id>\d+)(?:=(?P<left>\d)/(?P<right>\d))?$")
_NUMBER = re.compile(r"^t(?P<id>\d+)=(?P<n>\d+)$")
_TRILL = re.compile(rf"^(?P<kind>trzz|tr|zz)(?P<sign>{_SIGN})?$")
_EXTRA = re.compile(r"^@\S+$")
# A comment is "# " (a "#" and a space) at the start of a line or after a space; a line that is only "#" is a
# comment too. A "#" followed by anything else belongs to a token (#F4).
_COMMENT = re.compile(r"(?:^|(?<=\s))#[ \t].*$|^\s*#\s*$")


class AnnError(ValueError):
    """A syntax error of an annotation: `line` (1-based), `token` (or None) and `message`."""

    def __init__(self, line: int, token: str | None, message: str):
        self.line = line
        self.token = token
        self.message = message
        where = f"line {line}: `{token}`: " if token is not None else f"line {line}: "
        super().__init__(where + message)


def parse(text: str) -> Annotation:
    """Parse the text of an annotation. Raises `AnnError` on the first syntax error."""
    ann, errors = parse_all(text)
    if errors:
        raise errors[0]
    assert ann is not None
    return ann


def parse_all(text: str) -> tuple[Annotation | None, list[AnnError]]:
    """Parse the text and collect every syntax error, in line order.

    A wrong column or mark line is left out of the annotation and the parse goes on. A wrong `ann 1` or
    context line gives that error and no annotation. The annotation is None when there is no context.
    """
    ann: Annotation | None = None
    errors: list[AnnError] = []
    seen_header = False
    last_line = 0
    for number, raw in enumerate(text.splitlines(), start=1):
        last_line = number
        tokens = _COMMENT.sub("", raw).split()
        if not tokens:
            continue
        first = tokens[0]
        try:
            if not seen_header:
                _parse_header(number, tokens)
                seen_header = True
                continue
            if ann is None:
                if first != "ctx":
                    raise AnnError(
                        number,
                        first,
                        "the line after `ann 1` is the context: `ctx U=treble L=bass key=0`",
                    )
                ann = _parse_context(number, tokens)
                continue
            if first == "ann":
                raise AnnError(number, first, "`ann 1` is only the first line")
            if first == "ctx":
                raise AnnError(number, first, "there is one context line, right after `ann 1`")
            if first in MARK_KINDS:
                ann.lines.append(_parse_mark(number, tokens))
            elif _PART.match(first):
                ann.lines.append(_parse_column(number, tokens))
            else:
                raise AnnError(number, first, _line_hint(first))
        except AnnError as exc:
            errors.append(exc)
            if ann is None:  # the header or the context is wrong: nothing to build on
                return None, errors
    if not seen_header:
        errors.append(
            AnnError(
                max(last_line, 1),
                None,
                "the annotation is empty: line 1 is `ann 1`, line 2 the context",
            )
        )
    elif ann is None:
        errors.append(
            AnnError(
                last_line,
                None,
                "the context line is missing after `ann 1`: `ctx U=treble L=bass key=0`",
            )
        )
    return ann, errors


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:]


def _line_hint(first: str) -> str:
    if re.match(r"^[a-z]:$", first):
        return f"the pentagrama is upper case: `{first.upper()}`. " + _sentence(LINE_FORM)
    if re.match(r"^[A-Z]:[^:]+:", first):
        name = first.split(":", 1)[0]
        return f"put a space after the pentagrama: `{name}: {first.split(':', 1)[1]}`"
    if ":" in first or re.match(rf"^[~=]?{_SIGN}?[A-Ga-g]\d", first):
        return "a column starts with its pentagrama: `U: C4:4`. " + _sentence(LINE_FORM)
    if first in ("barline", "|", "bars"):
        return "a bar line is `bar`"
    if first in ("8va-start", "8va-end", "ottava"):
        return "an octava line is `8va U start` and `8va U end`"
    return LINE_FORM


def _parse_header(number: int, tokens: list[str]) -> None:
    if tokens[0] != "ann":
        raise AnnError(number, tokens[0], "the first line is `ann 1` (the format and its version)")
    if len(tokens) != 2 or tokens[1] != "1":
        token = tokens[1] if len(tokens) > 1 else "ann"
        raise AnnError(number, token, "the first line is `ann 1`: this parser reads version 1")


def _parse_context(number: int, tokens: list[str]) -> Annotation:
    staves: list[Staff] = []
    key: str | None = None
    for token in tokens[1:]:
        name, eq, value = token.partition("=")
        if not eq or not value:
            raise AnnError(
                number,
                token,
                "the context is `ctx U=treble L=bass key=3b` (each field `<name>=<value>`)",
            )
        if name == "key":
            if key is not None:
                raise AnnError(number, token, "`key=` is written once")
            if not _KEY.match(value):
                raise AnnError(number, token, f"the armadura is {KEY_FORM}: `key=3b`")
            key = value
            continue
        if not _STAFF.match(name):
            hint = f"`{name.upper()}={value}`" if _STAFF.match(name.upper()) else "`U=treble`"
            raise AnnError(number, token, f"a pentagrama is an upper case name: {hint}")
        if name in (s.name for s in staves):
            raise AnnError(number, token, f"the pentagrama `{name}` is named twice")
        clef, comma, rest = value.partition(",")
        if clef not in CLEFS:
            raise AnnError(number, token, f"the clef is one of {', '.join(CLEFS)}: `{name}=treble`")
        if comma and rest != "small":
            raise AnnError(
                number, token, f"after the clef only `,small` may follow: `{name}={clef},small`"
            )
        staves.append(Staff(name=name, clef=clef, small=bool(comma)))
    if not staves:
        raise AnnError(
            number,
            "ctx",
            "the context names the pentagramas from top to bottom: `ctx U=treble L=bass key=0`",
        )
    if key is None:
        raise AnnError(number, "ctx", f"the context ends with the armadura: `key=0` ({KEY_FORM})")
    return Annotation(staves=staves, key=key)


def _split_extra(number: int, tokens: list[str], form: str) -> tuple[list[str], list[str]]:
    """The tokens before the first `@` field, and the `@` fields (all `@` fields go at the end)."""
    for i, token in enumerate(tokens):
        if token.startswith("@"):
            extra = tokens[i:]
            for e in extra:
                if not _EXTRA.match(e):
                    raise AnnError(
                        number, e, f"after the first `@` field only `@` fields may follow: {form}"
                    )
            return tokens[:i], [e[1:] for e in extra]
    return tokens, []


def _staff_token(number: int, token: str, form: str) -> str:
    if _STAFF.match(token):
        return token
    if _PART.match(token):
        raise AnnError(number, token, f"write the pentagrama without `:`: {form}")
    if _STAFF.match(token.upper()):
        raise AnnError(number, token, f"the pentagrama is upper case (`{token.upper()}`): {form}")
    raise AnnError(number, token, f"this is not a pentagrama: {form}")


def _parse_mark(number: int, tokens: list[str]) -> Mark:
    kind = tokens[0]
    if kind == "bar":
        form = "`bar`, or `bar` with one of " + ", ".join(BAR_KINDS)
    elif kind == "clef":
        form = "`clef U bass` (clefs: " + ", ".join(CLEFS) + ")"
    elif kind == "key":
        form = f"`key 2#` (an armadura: {KEY_FORM})"
    elif kind == "zzend":
        form = "`zzend U`"
    elif kind == "rest":
        form = "`rest 8` (a column of silencios: the figure of its shortest silencio, " + FIGURE_FORM + ", and its puntillos)"
    else:
        form = f"`{kind} U start` or `{kind} U end`"
    args, extra = _split_extra(number, tokens[1:], form)
    line = number
    if kind == "bar":
        if len(args) > 1:
            raise AnnError(number, args[1], f"a bar line is {form}")
        if args and args[0] not in BAR_KINDS:
            hint = (
                "a plain bar line is `bar`"
                if args[0] in ("single", "normal", "thin")
                else f"a bar line is {form}"
            )
            raise AnnError(number, args[0], hint)
        return Mark("bar", None, args[0] if args else None, extra, line)
    if kind == "key":
        if len(args) != 1:
            raise AnnError(number, kind, f"an armadura is {form}")
        if not _KEY.match(args[0]):
            raise AnnError(
                number,
                args[0],
                f"the armadura is {KEY_FORM}: `key 2#`; a change to no armadura is `key 0`",
            )
        return Mark("key", None, args[0], extra, line)
    if kind == "clef":
        if len(args) != 2:
            raise AnnError(number, kind, f"a clef is {form}: the pentagrama, then the clef")
        staff = _staff_token(number, args[0], form)
        if args[1] not in CLEFS:
            raise AnnError(number, args[1], f"the clef is one of {', '.join(CLEFS)}: {form}")
        return Mark("clef", staff, args[1], extra, line)
    if kind == "zzend":
        if len(args) != 1:
            raise AnnError(
                number, kind, f"the end of a wavy line is {form}: the pentagrama of the trino"
            )
        return Mark("zzend", _staff_token(number, args[0], form), None, extra, line)
    if kind == "rest":
        if len(args) != 1:
            raise AnnError(number, kind, f"a column of silencios is {form}, with no pentagrama")
        m = _UNIT_FIG.match(args[0])
        if not m or int(m.group("figure")) not in FIGURES:
            raise AnnError(number, args[0], f"a column of silencios is {form}")
        return Mark("rest", None, args[0], extra, line)
    assert kind in OCTAVA_KINDS
    if len(args) != 2:
        raise AnnError(number, kind, f"an octava line is {form}")
    staff = _staff_token(number, args[0], form)
    if args[1] not in OCTAVA_ENDS:
        raise AnnError(number, args[1], f"an octava line is {form}")
    return Mark(kind, staff, args[1], extra, line)


def _parse_column(number: int, tokens: list[str]) -> Column:
    parts: dict[str, list[Unit]] = {}
    staff: str | None = None
    unit: Unit | None = None
    seen: set[str] = set()  # the kinds of tags already on `unit`

    def close_part() -> None:
        if staff is not None and not parts[staff]:
            raise AnnError(
                number,
                f"{staff}:",
                f"the part `{staff}:` holds no unit: `{staff}: C4:4`, or leave it out",
            )

    for token in tokens:
        part = _PART.match(token)
        if part:
            close_part()
            staff = part.group("name")
            if staff in parts:
                raise AnnError(
                    number,
                    token,
                    f"the part `{staff}:` is written twice: write all its units in one part",
                )
            parts[staff] = []
            unit = None
            continue
        assert staff is not None  # the first token is a part (checked by the caller)
        if ":" in token:
            if re.match(r"^[A-Z]:[^:]+:", token):
                name, rest = token.split(":", 1)
                raise AnnError(number, token, f"put a space after the pentagrama: `{name}: {rest}`")
            if re.match(r"^[a-z]:$", token):
                raise AnnError(number, token, f"the pentagrama is upper case: `{token.upper()}`")
            unit = _parse_unit(number, token)
            parts[staff].append(unit)
            seen = set()
            continue
        if unit is None:
            hint = _tag_hint(token)
            if not hint.startswith("a unit"):
                hint = f"a tag goes after its unit: `{staff}: C4:8 up b1`"
            raise AnnError(number, token, hint)
        _parse_tag(number, token, unit, seen)
    close_part()
    return Column(parts=parts, line=number)


def _parse_unit(number: int, token: str) -> Unit:
    if token.count(":") > 1:
        raise AnnError(
            number, token, "a unit is <heads>:<figure><puntillos>, with one `:`: `#F4,A4:8.`"
        )
    heads_text, _, fig_text = token.partition(":")
    if not heads_text:
        raise AnnError(number, token, "the heads are missing before `:`: `C4:4`")
    if not fig_text and heads_text.isalpha() and len(heads_text) > 1:
        raise AnnError(
            number,
            token,
            "a pentagrama is one upper case letter of the context: `U:`, `L:`, `X:`, `Y:`",
        )
    if not fig_text:
        raise AnnError(
            number, token, f"the figure is missing after `:`: `{heads_text}:4` ({FIGURE_FORM})"
        )
    fig = _UNIT_FIG.match(fig_text)
    if not fig:
        lead = re.match(r"^\d+\.*", fig_text)
        if lead:
            raise AnnError(
                number,
                token,
                f"put a space between the figure and the tags: `{heads_text}:{lead.group(0)} ...`",
            )
        raise AnnError(
            number,
            token,
            f"the figure is a number and its puntillos (`4`, `8.`, `4..`): {FIGURE_FORM}",
        )
    figure = int(fig.group("figure"))
    if figure not in FIGURES:
        raise AnnError(number, token, f"`{figure}` is not a figure: {FIGURE_FORM}")
    heads = [_parse_head(number, token, h) for h in heads_text.split(",")]
    return Unit(heads=heads, figure=figure, dots=len(fig.group("dots")))


def _parse_head(number: int, token: str, text: str) -> Head:
    if not text:
        raise AnnError(
            number, token, "an empty head: the heads are separated by one comma, as `C4,E4,G4:4`"
        )
    m = _HEAD.match(text)
    if m:
        pre = m.group("pre")
        return Head(
            letter=m.group("letter"),
            octave=int(m.group("octave")),
            sign=m.group("sign"),
            tie=pre == "~",
            again=pre == "=",
        )
    raise AnnError(number, token, _head_hint(text))


def _head_hint(text: str) -> str:
    pre = ""
    body = text
    if re.match(r"^(~=|=~)", text):
        return f"`{text}`: a head takes `~` or `=`, not both. " + _sentence(HEAD_FORM)
    if text[:1] in "~=":
        pre, body = text[0], text[1:]
    m = re.match(rf"^({_SIGN})([~=])(.*)$", body)
    if m:
        return (
            f"`{text}`: `{m.group(2)}` goes before the sign: `{m.group(2)}{m.group(1)}{m.group(3)}`"
        )
    m = re.match(rf"^([A-G])({_SIGN})(\d)$", body)
    if m:
        right = f"{pre}{m.group(2)}{m.group(1)}{m.group(3)}"
        return (
            f"`{text}`: the sign goes before the letter: `{right}`. "
            "Write a sign only when it is printed before this head"
        )
    m = re.match(r"^##([A-G]\d)$", body)
    if m:
        return f"`{text}`: a doble sostenido is `x`: `{pre}x{m.group(1)}`"
    m = re.match(rf"^({_SIGN})?([a-g])(\d)$", body)
    if m:
        return f"`{text}`: the letter is upper case: `{pre}{m.group(1) or ''}{m.group(2).upper()}{m.group(3)}`"
    m = re.match(rf"^({_SIGN})?([A-G])$", body)
    if m:
        return f"`{text}`: the head has no octave: `{text}4` (C4 is the Do central). " + _sentence(
            HEAD_FORM
        )
    m = re.match(rf"^({_SIGN})?([A-G])(-?\d\d+|-\d)$", body)
    if m:
        return f"`{text}`: the octave is one digit, 0 to 9. " + _sentence(HEAD_FORM)
    m = re.match(rf"^({_SIGN})?([A-Za-z])(\d)$", body)
    if m:
        return f"`{text}`: the letter is one of C D E F G A B. " + _sentence(HEAD_FORM)
    return f"`{text}` is not a head: " + HEAD_FORM


def _parse_tag(number: int, token: str, unit: Unit, seen: set[str]) -> None:
    def once(kind: str, message: str) -> None:
        if kind in seen:
            raise AnnError(number, token, message)
        seen.add(kind)

    if token in ("up", "dn"):
        once("stem", "a unit has one stem side: `up` or `dn`")
        unit.stem = token
        return
    m = _GRUPO.match(token)
    if m:
        once(
            "grupo",
            "a unit is in one grupo; a head in two grupos is written twice, the second with `=` (`E5:16 dn b1 =E5:8 up b2`)",
        )
        unit.grupo = int(m.group("id"))
        if m.group("left") is not None:
            unit.counts = (int(m.group("left")), int(m.group("right")))
        return
    m = _NUMBER.match(token)
    if m:
        once("number", "a unit is under one printed number: one `t<id>=<n>`")
        unit.number = (int(m.group("id")), int(m.group("n")))
        return
    if token in ("gr", "gr/", "sm"):
        if "size" in seen:
            if {token, unit.size} & {"sm"} and {token, unit.size} & {"gr", "gr/"}:
                raise AnnError(
                    number,
                    token,
                    "`gr` and `sm` together: `gr` or `gr/` is a nota de adorno that takes no time, `sm` a small note "
                    "played in time. Choose one",
                )
            raise AnnError(number, token, "a unit has one of `gr`, `gr/` and `sm`")
        seen.add("size")
        unit.size = token
        return
    m = _TRILL.match(token)
    if m:
        once("trill", "a unit has one trino tag: `tr`, `zz` or `trzz`, with its sign (`tr#`)")
        unit.trill = (m.group("kind"), m.group("sign"))
        return
    if token.startswith("@"):
        if not _EXTRA.match(token):
            raise AnnError(number, token, "an extra field is `@<text>`, as `@x=412`")
        unit.extra.append(token[1:])
        return
    raise AnnError(number, token, _tag_hint(token))


def _tag_hint(token: str) -> str:
    if re.match(r"^b\d+=", token) or re.match(r"^b\d+[/:-]", token):
        return "the counts are `b<id>=<left>/<right>`, each 0 to 4: `b1=2/1`"
    if re.match(r"^t\d+$", token):
        return f"write the printed number: `{token}=3`"
    if re.match(r"^t\d+", token):
        return "a printed number is `t<id>=<n>`: `t1=3`"
    if token in ("grace", "grace/", "acc", "app", "g", "gr\\"):
        return "a nota de adorno is `gr`, or `gr/` when a small line crosses its stem"
    if token in ("small", "cue", "s"):
        return "a small note played in time is `sm`; a nota de adorno is `gr` or `gr/`"
    if token in ("down", "u", "d", "dw", "stem-up", "stem-down", "upper", "lower"):
        return "the stem side is `up` or `dn`"
    if re.match(r"^(tr|zz|trzz)", token):
        return "a trino is `tr`, `zz` or `trzz`, followed by the printed sign: `tr#`, `trb`, `trn`, `zzb`, `trzz#`"
    if token in ("~", "tie", "lig"):
        return "a ligadura across the bar line is `~` before the head (`~G3:4`); every other ligadura is not written"
    if token.startswith("#"):
        return "a comment is `# ` (a `#` and a space): `# my note`"
    if re.match(rf"^[~=]?{_SIGN}?[A-Ga-g]\d(,|$)", token):
        return f"a unit needs its figure: `{token}:4`. A unit is <heads>:<figure><puntillos>"
    if re.match(rf"^[~=]?{_SIGN}?[A-G]$", token):
        return "a unit is <heads>:<figure><puntillos>, as `C4:4`: the head has an octave and the unit a figure"
    return f"`{token}` is not a tag: " + TAG_FORM
