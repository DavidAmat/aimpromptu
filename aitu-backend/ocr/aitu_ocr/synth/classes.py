"""The fixed list of object classes of a synthetic crop's labels (spec `synth-spec.md` section 4).

The index of a class in `CLASSES` is stable: append new classes at the end, never reorder.
"""

from __future__ import annotations

HEADS = ("head_filled", "head_hollow", "head_whole")
ACCIDS = ("accid_sharp", "accid_flat", "accid_natural", "accid_dsharp", "accid_dflat")
CLEFS = ("clef_treble", "clef_bass", "clef_alto")
# Things of the annotation (an object of one of these classes can be in truth).
MUSIC = (
    *HEADS,
    "stem",
    "beam",
    "flag",
    *ACCIDS,
    "dot",
    *CLEFS,
    "barline",
    "ledger",
    "tuplet_num",
    "trill_tr",
    "trill_wavy",
    "octava_text",
    "octava_line",
)
# Things the OCR must ignore: never in truth. `tie` is clutter too, except the tie that comes into a `~` head
# (role "in"), which is the drawing of an item of the annotation.
CLUTTER = (
    "rest",
    "slur",
    "tie",
    "dynamic",
    "hairpin",
    "staccato",
    "accent",
    "fingering",
    "text",
    "pedal",
    "arpeggio",
    "fermata",
    "timesig",
    "tuplet_bracket",
    "brace",
    "paren",  # parentheses or square brackets around a printed sign (one object per glyph)
)
CLASSES = MUSIC + CLUTTER
INDEX = {name: i for i, name in enumerate(CLASSES)}

# SMuFL code points (the same in the five fonts of Verovio) -> class.
HEAD_GLYPHS = {
    "E0A4": "head_filled",  # noteheadBlack
    "E0A3": "head_hollow",  # noteheadHalf
    "E0A2": "head_whole",  # noteheadWhole
    "E0A0": "head_whole",  # noteheadDoubleWhole
}
ACCID_GLYPHS = {
    "E262": "accid_sharp",
    "E260": "accid_flat",
    "E261": "accid_natural",
    "E263": "accid_dsharp",
    "E264": "accid_dflat",
}
CLEF_GLYPHS = {
    "E050": "clef_treble",
    "E07A": "clef_treble",  # gClefChange
    "E062": "clef_bass",
    "E07C": "clef_bass",  # fClefChange
    "E05C": "clef_alto",
    "E07B": "clef_alto",  # cClefChange
}
CLEF_CHANGE_GLYPHS = {"E07A", "E07B", "E07C"}
# flag8thUp E240, flag8thDown E241, flag16thUp E242 ... -> the count of ganchos
FLAG_GLYPHS = {f"E2{0x40 + i:02X}": 1 + i // 2 for i in range(10)}
PAREN_GLYPHS = {"E26A", "E26B", "E26C", "E26D"}  # accidentalParensLeft/Right, accidentalBracketLeft/Right
TRILL_GLYPH = "E566"  # ornamentTrill
MORDENT_GLYPHS = {"E56C", "E56D"}  # ornamentShortTrill (zigzag), ornamentMordent
# tuplet digits E880..E889
TUPLET_DIGITS = {f"E88{i}": str(i) for i in range(10)}


def is_clutter(cls: str) -> bool:
    return cls in CLUTTER
