# aitu_ocr.annotation

The `.ann` format of implementation 08 (`context/implementations/08-ocr-best/08-annotation-format.md`): parse, write,
validate, normalise. Standard library only.

| Function | What it does |
|---|---|
| `parse(text) -> Annotation` | Syntax only. Raises `AnnError` (`.line`, `.token`, `.message`) with the right form |
| `parse_all(text) -> (Annotation or None, [AnnError])` | Every syntax error in line order; a wrong line is left out; no annotation when `ann 1` or the context is wrong. `parse` raises the first of them |
| `write(ann, counts="short") -> str` | `short`: `b<id>` when the counts are those of the short form; `explicit`: counts on every unit; `keep`: as in the model |
| `validate(ann) -> list[Problem]` | `Problem(line, level, code, message)`, level `error` or `warning`; never raises |
| `resolve(ann) -> Annotation` | A copy where every unit of a grupo has its counts (section 5.2) |
| `canonical(ann) -> Annotation` | The normal form: `write(canonical(a))` is equal for two writings of one content |
| `place(head, clef) -> int` | 0 is the bottom line, +1 per line or space up (treble E4 = 0, bass G2 = 0) |
| `placed_heads(ann) -> list[PlacedHead]` | Every head with its column, pentagrama, clef in force and place |

Model (`model.py`): `Annotation(staves, key, lines)`, `Staff`, `Column(parts: {staff: [Unit]})`, `Unit`, `Head`,
`Mark`. Columns and marks keep their source `line` (not compared).

Commands (from `aitu-backend/`, with `PYTHONPATH=ocr`):

```bash
uv run python -m aitu_ocr.annotation check a.ann b.ann   # every parse error, else the problems; exit code 1 on an error
uv run python -m aitu_ocr.annotation canon a.ann         # the canonical text
```

Tests: `PYTHONPATH=ocr taskset -c 16-31 uv run python -m pytest ocr/tests/test_annotation_*.py -q`.
