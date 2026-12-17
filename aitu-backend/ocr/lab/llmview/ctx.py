"""The ctx chain (subphase 3.1.3, spec section 2.3): the context in force at the right edge of a crop."""

from __future__ import annotations

from aitu_ocr.annotation import Staff, parse


def ctx_after(ann_text: str) -> str:
    """The ctx line (`ctx U=treble L=bass key=3b`) in force at the right edge of the crop of `ann_text`: its ctx with its `clef`
    and `key` marks applied in order. A small pentagrama keeps its name and its `,small`."""
    ann = parse(ann_text)
    clefs = {s.name: s.clef for s in ann.staves}
    key = ann.key
    for line in ann.lines:
        if hasattr(line, "kind"):
            if line.kind == "clef" and line.staff in clefs and line.value:
                clefs[line.staff] = line.value
            elif line.kind == "key" and line.value:
                key = line.value
    staves: list[Staff] = ann.staves
    fields = [f"{s.name}={clefs[s.name]}{',small' if s.small else ''}" for s in staves]
    return " ".join(["ctx", *fields, f"key={key}"])
