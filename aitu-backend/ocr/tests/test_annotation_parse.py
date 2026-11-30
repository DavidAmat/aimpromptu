"""The parser and the writer of the annotation format: the examples of the document, the round trip, the errors."""

import re
from pathlib import Path

import pytest

from aitu_ocr.annotation import AnnError, Column, Head, Mark, parse, parse_all, validate, write

DOC = (
    Path(__file__).resolve().parents[3]
    / "context/implementations/08-ocr-best/08-annotation-format.md"
)
WRAP = "ann 1\nctx U=treble L=bass key=0\n"


def doc_blocks() -> list[str]:
    """Every ```text block of the document, wrapped when it holds only column and mark lines."""
    blocks = re.findall(r"```text\n(.*?)```", DOC.read_text(encoding="utf-8"), re.S)
    return [b if b.startswith("ann 1") else WRAP + b for b in blocks]


def wrap(body: str) -> str:
    return WRAP + body.strip("\n") + "\n"


def test_the_document_has_examples():
    assert len(doc_blocks()) >= 5


@pytest.mark.parametrize("text", doc_blocks())
def test_every_example_of_the_document_parses_with_no_error(text):
    ann = parse(text)
    errors = [p for p in validate(ann) if p.level == "error"]
    assert errors == []
    assert parse(write(ann)) == ann


def test_examples_in_the_writer_layout_come_back_unchanged():
    for text in doc_blocks():
        assert write(parse(text)) == text


RICH = """ann 1
ctx U=treble L=bass X=bass,small key=3b
clef U treble
clef L bass
key 3b
bar repeat-start
U: ~bE5,G5:4. up @x=412 L: #F2,A2:16 dn b7=1/2 t3=3 @y=1 @z
8va U start
U: C5:2 up E4:8 dn b1 L: G2:8 dn b7
U: E4:8 dn b1 X: C3:1
8va U end @w=2
U: E5:16 dn b2 =E5:8 up b3 trzz#
U: G5:16 dn b2 sm L: C3:32 gr/ trb
zzend U
U: C6:16 dn b2 =C6:8 up b3
clef L treble
L: bbB4:64.. up xF5:2 dn zz
key 0
bar final @k=v
"""


def test_a_rich_text_comes_back_unchanged():
    assert write(parse(RICH)) == RICH
    ann = parse(RICH)
    assert parse(write(ann)) == ann
    assert parse(write(ann, counts="explicit")) != ann  # the short-form units now carry counts...
    assert (
        write(parse(write(ann, counts="explicit"))) == RICH
    )  # ...that the short writer leaves out again
    assert parse(write(ann, counts="keep")) == ann


def test_the_model_of_a_unit():
    ann = parse(RICH)
    col = ann.columns[0]
    assert isinstance(col, Column) and col.line == 7
    u = col.parts["U"][0]
    assert u.heads == [Head("E", 5, "b", tie=True), Head("G", 5)]
    assert (u.figure, u.dots, u.stem, u.grupo, u.extra) == (4, 1, "up", None, ["x=412"])
    low = col.parts["L"][0]
    assert (low.grupo, low.counts, low.number, low.extra) == (7, (1, 2), (3, 3), ["y=1", "z"])
    e5 = ann.columns[3].parts["U"]
    assert e5[1].heads[0].again and e5[1].trill == ("trzz", "#")
    assert ann.columns[4].parts["U"][0].size == "sm"
    assert (
        ann.columns[4].parts["L"][0].trill == ("tr", "b")
        and ann.columns[4].parts["L"][0].size == "gr/"
    )
    marks = [x for x in ann.lines if isinstance(x, Mark)]
    assert marks[0] == Mark("clef", "U", "treble")
    assert Mark("8va", "U", "end", ["w=2"]) in marks
    assert marks[-1] == Mark("bar", None, "final", ["k=v"])
    assert [s.small for s in ann.staves] == [False, False, True]


def test_comments_and_empty_lines_are_dropped():
    text = "# a crop\n\nann 1 # the version\nctx U=treble L=bass key=1#\n\nU: #F4:4 # a sostenido\n#\nbar\n"
    ann = parse(text)
    assert ann.key == "1#" and ann.columns[0].parts["U"][0].heads[0].sign == "#"
    assert write(ann) == "ann 1\nctx U=treble L=bass key=1#\nU: #F4:4\nbar\n"
    assert parse(text).columns[0].line == 6


@pytest.mark.parametrize(
    "line, token",
    [("U: C4:4 #todo", "#todo"), ("U: C4:4 #", "#"), ("U: C4:4#\tx", "C4:4#"), ("#bar", "#bar")],
)
def test_a_hash_not_followed_by_a_space_belongs_to_a_token(line, token):
    with pytest.raises(AnnError) as info:
        parse(wrap(line))
    assert info.value.token == token


def test_a_comment_is_a_hash_and_a_space():
    assert (
        parse(wrap("U: C4:4 #\tthe tab counts as a space\n  #  \n#"))
        .columns[0]
        .parts["U"][0]
        .figure
        == 4
    )


def test_tags_in_any_order_are_read_and_written_in_the_order_of_the_document():
    ann = parse(wrap("U: D5:16 gr b2 dn\nU: E5:16 @q tr dn gr b2"))
    assert write(ann).splitlines()[2:] == ["U: D5:16 dn b2 gr", "U: E5:16 dn b2 gr tr @q"]


@pytest.mark.parametrize(
    "line, token, words",
    [
        (
            "U: F#5:4",
            "F#5:4",
            "the sign goes before the letter: `#F5`. Write a sign only when it is printed before this head",
        ),
        ("U: Bb3:8", "Bb3:8", "`bB3`"),
        ("U: ##F4:4", "##F4:4", "`xF4`"),
        ("U: c4:4", "c4:4", "upper case: `C4`"),
        ("U: C:4", "C:4", "no octave"),
        ("U: C10:4", "C10:4", "one digit"),
        ("U: H4:4", "H4:4", "C D E F G A B"),
        ("U: ~=E5:4", "~=E5:4", "not both"),
        ("U: #~F4:4", "#~F4:4", "`~#F4`"),
        ("U: C4,,E4:4", "C4,,E4:4", "one comma"),
        ("U: C4", "C4", "needs its figure: `C4:4`"),
        ("U: C4:3", "C4:3", "not a figure"),
        ("U: C4:", "C4:", "figure is missing"),
        ("U: :4", ":4", "heads are missing"),
        ("U: C4:4.up", "C4:4.up", "a space between the figure and the tags"),
        ("U: C4:4 up dn", "dn", "one stem side"),
        ("U: C4:8 b1 b2", "b2", "`=`"),
        ("U: C4:8 b1=2-1", "b1=2-1", "`b1=2/1`"),
        ("U: C4:8 t1", "t1", "`t1=3`"),
        ("U: C4:8 gr sm", "sm", "Choose one"),
        ("U: C4:8 gr gr/", "gr/", "one of `gr`"),
        ("U: C4:8 tr zz", "zz", "one trino"),
        ("U: C4:8 tr##", "tr##", "`tr#`"),
        ("U: C4:8 grace", "grace", "`gr`"),
        ("U: C4:8 down", "down", "`up` or `dn`"),
        ("U: C4:8 #Fix", "#Fix", "a comment is"),
        ("U: #f4:4", "#f4:4", "upper case: `#F4`"),
        ("U: XY: C4:4", "XY:", "one upper case letter"),
        ("U: C4:8 wat", "wat", "not a tag"),
        ("U: up", "up", "a tag goes after its unit"),
        ("U: L: C3:4", "U:", "holds no unit"),
        ("U: C4:4 U: E4:4", "U:", "written twice"),
        ("U:C4:4", "U:C4:4", "space after the pentagrama"),
        ("u: C4:4", "u:", "upper case: `U:`"),
        ("C4:4", "C4:4", "starts with its pentagrama"),
        ("hello", "hello", "a line is a column"),
        ("bar single", "single", "a plain bar line is `bar`"),
        ("bar double final", "final", "a bar line is"),
        ("clef U: bass", "U:", "without `:`"),
        ("clef U sol", "sol", "treble, bass"),
        ("clef bass", "clef", "the pentagrama, then the clef"),
        ("key 3", "3", "`key 2#`"),
        ("8va U begin", "begin", "`8va U start`"),
        ("zzend", "zzend", "`zzend U`"),
        ("bar @x junk", "junk", "only `@` fields"),
        ("ann 1", "ann", "only the first line"),
        ("ctx U=treble key=0", "ctx", "one context line"),
    ],
)
def test_a_wrong_line_gives_its_line_its_token_and_the_right_form(line, token, words):
    with pytest.raises(AnnError) as info:
        parse(wrap(line))
    err = info.value
    assert (err.line, err.token) == (3, token)
    assert words in err.message
    assert str(err).startswith(f"line 3: `{token}`: ")


def test_the_example_message_of_the_task():
    with pytest.raises(AnnError) as info:
        parse("ann 1\nctx U=treble L=bass key=0\n\nU: F#5:4\n")
    assert str(info.value) == (
        "line 4: `F#5:4`: `F#5`: the sign goes before the letter: `#F5`. "
        "Write a sign only when it is printed before this head"
    )


@pytest.mark.parametrize(
    "text, words",
    [
        ("", "empty"),
        ("ctx U=treble key=0\n", "`ann 1`"),
        ("ann 2\nctx U=treble key=0\n", "version 1"),
        ("ann 1\n", "context line is missing"),
        ("ann 1\nU: C4:4\n", "the context"),
        ("ann 1\nctx U=treble L=bass\n", "`key=0`"),
        ("ann 1\nctx U=sol key=0\n", "treble"),
        ("ann 1\nctx U=treble key=8#\n", "`1#` to `7#`"),
        ("ann 1\nctx u=treble key=0\n", "`U=treble`"),
        ("ann 1\nctx U=treble U=bass key=0\n", "named twice"),
        ("ann 1\nctx U=treble,tiny key=0\n", "`,small`"),
        ("ann 1\nctx key=0\n", "names the pentagramas"),
        ("ann 1\nctx U treble key=0\n", "`<name>=<value>`"),
    ],
)
def test_a_wrong_header_or_context(text, words):
    with pytest.raises(AnnError) as info:
        parse(text)
    assert words in info.value.message


def test_writer_refuses_an_unknown_count_mode():
    with pytest.raises(ValueError):
        write(parse(WRAP), counts="long")


def test_parse_all_gives_every_error_in_line_order():
    text = wrap("U: C4:4\nU: c4:4\nU: D4:4\nL: E3\nbar kind\nU: F4:8 up")
    ann, errors = parse_all(text)
    assert [e.line for e in errors] == [4, 6, 7]
    assert ann is not None
    assert [c.line for c in ann.columns] == [3, 5, 8]  # the wrong lines are left out


def test_parse_all_and_parse_agree_on_the_first_error():
    text = wrap("U: C4:4\nU: c4:4\nL: E3")
    with pytest.raises(AnnError) as info:
        parse(text)
    assert str(info.value) == str(parse_all(text)[1][0])
    ann, errors = parse_all(wrap("U: C4:4"))
    assert errors == [] and ann == parse(wrap("U: C4:4"))


@pytest.mark.parametrize("text", ["", "ann 2\nctx U=treble key=0\n", "ann 1\nU: C4:4\n", "ann 1\n"])
def test_parse_all_stops_at_a_wrong_header_or_context(text):
    ann, errors = parse_all(text)
    assert ann is None
    assert len(errors) == 1
    with pytest.raises(AnnError) as info:
        parse(text)
    assert str(info.value) == str(errors[0])


def test_parse_all_with_a_wrong_context_gives_that_error_only():
    ann, errors = parse_all("ann 1\nctx U=treble\nU: c4:4\n")
    assert ann is None
    assert [e.line for e in errors] == [2]
