# lab/granular/reader: the scene -> the annotation (Phase 3B.3.2)

Plan: `context/implementations/08-ocr-best/08-plan-phase-3B.md` section 6.2. Notes: `08-implementation-phase-3B.3.2.md`. The rules below are the
orchestrator's; change them only through it.

## 1. Files

| File | What |
|---|---|
| `scene.py` | The scene as the reader sees it (section 2): load, check, and the adapter from 3B.3.1's JSON (`lab/granular/scene/README.md` is the contract; until it exists, section 2 is the draft) |
| `perfect.py` | A pasajes crop -> its **perfect scene**: the truth `.ann` + the boxes of `granular/match/` + the staff lines and bars of `granular/ocr/` (section 3) |
| `read.py` | `read(scene, ctx, lo, hi) -> (Annotation, boxes)`: the reader (section 4) |
| `measure.py` | Run the reader on a set of crops, compare with the truth (`aitu_ocr.metrics`), counts by kind of difference, the crops behind each |

Outputs: `/mnt/ssd2/aimpromptu/ocr/granular/reader/perfect/<crop>.scene.json`, `<crop>.ann` (what the reader wrote), `<crop>.boxes.json`
(section 5); `.../reader/real/<crop>.*` later, from 3B.3.1's scenes; `.../reader/runs/<name>/` the summaries of `measure.py`.

Sets: granular `val` (190 crops, 169 líneas: tune and measure here) and granular `train` (642 crops: examples and unit tests, never a number in a
report). Granular `test` and pasajes `val` and `test` are never opened by this subphase. The crop of a set: `group_of(pdf, page)` of
`lab/granular/tiles.py` looked up in `dataset/granular/splits.csv`.

CPU only, `taskset -c 23-25`, at most 3 processes or threads. No network, no LLM.

## 2. The scene

**The contract is `lab/granular/scene/README.md` (3B.3.1), section 3; it wins over anything here.** What the reader relies on, beyond it:

- The reader reads the **línea** scene and cuts the compases of a crop itself (4.10), never the output of `crop_scene`: `crop_scene` drops a grupo
  that the crop's border cuts, with its heads, and the truth writes the units of that grupo inside the crop's compases. The crop's box in línea
  pixels = `image.shift` and the size of the crop scene file.
- A perfect scene is a crop scene (`image.kind` "crop", `shift` [0, 0]) in the contract's format: `staffs[].lines` sampled every 32 px from the
  OCR's refit lines, `compases` and `bars` from the OCR's bars and `xr`, ids `h0`, `g0`, `f0`, `a0`, `s0`, `al0`. Extra fields (`est`) are allowed.
- `in_time` small notes are grupos or figuras with `small: true` heads, never adornos.

The draft this subphase sent (kept for the field names that the contract shares):

    {"image": {"kind": "linea"|"crop", "id", "size": [w, h], "origin": [x0, y0], "space": 24},
     "xr": [x0, x1],                       # the music of the image (a crop: the x range of its compases, granular/ocr "xr")
     "staffs": [{"index", "lines": [[x0, y0, x1, y1] * 5, top to bottom], "small": false, "system": 0}],
     "bars": [{"x", "kind": null|"normal"|"double"|"final"|"repeat-start"|"repeat-end"|"repeat-both", "system", "score"}],
     "heads": [{"id", "box", "pentagrama", "place", "hollow", "small", "score", "owner": "grupo"|"figura"|"adorno"|"orphan"}],
     "grupos": [{"id", "box", "members": [{"palo", "up", "heads": [ids], "left", "right", "figure"}], "score"}],
     "figuras": [{"id", "heads": [ids], "palo": box|null, "up": bool|null, "ganchos", "figure", "palo_broken", "same_note", "score"}],
     "adornos": [{"id", "kind": "figura"|"grupo", "slash", "members": [{"heads": [ids], "palo", "up", "figure", "left", "right"}], "in_time", "score"}],
     "alteraciones": [{"box", "kind": "sostenido"|"bemol"|"becuadro"|"doble-sostenido"|"doble-bemol", "small", "parens", "pentagrama", "place", "score"}],
     "puntillos": [{"box", "head": id|null, "order": 1|2, "of": "nota"|"silencio", "pentagrama"}],
     "numeros": [{"box", "n", "grupo": id|null}],
     "claves": [{"box", "kind": "clave-de-sol"|"clave-de-fa", "small", "pentagrama"}],
     "armaduras": [{"box", "kind": "sostenidos"|"bemoles"|"becuadros", "count", "pentagrama"}],
     "octavas": [{"kind": "8va"|"8vb"|"15ma"|"15mb", "x0", "x1", "has_start", "has_end", "pentagrama"}],
     "trinos": [{"box", "kind": "tr"|"zigzag"|"tr-zigzag", "wave": box|null, "head": id|null, "alteracion": {"kind"}|null, "pentagrama"}],
     "silencios": [{"box", "kind": "redonda-o-blanca"|"negra"|"corchea"|"semicorchea"|"fusa-o-mas-corta", "puntillo": box|null, "pentagrama"}],
     "orphans": [ids]}

- `place`: half spaces from the bottom line of its pentagrama (0 = bottom line, 8 = top line, negative below), as granular. Given by the scene.
- A head is in at most one owner, except a head on two stems of two grupos (the `=` of the format), which is in two members.
- `pentagrama` is the index in `staffs`. Names (`U`, `L`, `X`) come from the ctx line, not from the scene (section 4.1).
- An armadura's signs are never alteraciones (the scene took them away).

## 3. The perfect scene of a crop (`perfect.py`)

The purpose: the scene that perfect detectors would give, so that a difference between the reader's annotation and the truth is a fault of the
**reader**. It holds only what a detector gives (boxes, kinds, places, the heads of a palo), never what only the annotation knows (a column
index, a b-id, the order of the lines).

1. **From the truth, with real boxes.** Walk the truth `.ann` (the clef in force per pentagrama), every head (not the `=` ones), unit and mark.
   Its box comes from the records of `granular/match/` (`units/`, `marks/`, the failures of `failures-units.jsonl` and `failures-marks.jsonl` with
   their parts, `alteraciones/`, `trino/`), matched by the record's key (`c<col>u<unit>`, `b<id>`, `...h<head>`: check what the indices count
   against a few crops) and by the head's name and pentagrama.
2. **Estimated when no record has it**, flagged `"est": true`: a head at the x of the other heads of its column (else halfway between the
   neighbour columns), at the y of its place on the refit staff lines of `granular/ocr/<crop>.json`, 30 x 24 px (small: 20 x 16); a palo at
   the right edge of the heads (up) or the left edge (down), 3.5 spaces long from the farthest head; an alteración 1.2 spaces left of its head
   at its place; a puntillo 1 space right of its head; a clave or an armadura between the columns around its line; a bar from the OCR's `bars`
   nearest to the gap between its two columns (else in the middle of the gap); an octava from the column after its `start` to the column
   before its `end` (`has_start` / `has_end` false when the crop shows only the other mark); the wave of a `trzz` to the `zzend` (else to its
   own head's right edge); a silencio of a `rest` line in the middle of its gap, its kind from the figure (`1`, `2` -> redonda-o-blanca, placed
   hanging from the 4th line for `1` and sitting on the 3rd line for `2`; `4` negra; `8` corchea; `16` semicorchea; `32`, `64` fusa-o-mas-corta),
   in the first pentagrama of the ctx.
3. Every unit goes to one owner: a unit of a grupo (`b`) to a member of a `grupos` item (the units of one b-id, in x order; `left` / `right`
   from the truth's counts in long form, `figure` from the larger count); a unit with `gr` / `gr/` to an `adornos` item (a grupo of small units
   with a b-id is one adorno of kind `grupo`; `slash` from `gr/`); every other unit to `figuras` (`ganchos` from its figure: 8 -> 1 ... 64 -> 4;
   `hollow` heads for figures 1 and 2; `palo` null for figure 1). `sm` units are normal owners with `small: true` heads. A unit across two
   pentagramas (one stem, heads in both: the same figure and tags in two parts of one column) is ONE member with the heads of both.
4. Signs: one `alteraciones` item per head with a sign (`head` = that head, as the contract's nearest head; kind and place from the head; `parens`, `small` from the match record when it has them).
   Puntillos: one per order per unit (`head` = the head of the unit that the match record gives, else its highest head). Numbers: one
   `numeros` item per `t<id>` with `grupo` = the grupo of those units (null when they are in no grupo, a box above them). Trinos: one per unit
   with a trill tag (`head` = its highest head; `tr` -> tr, `zz` -> zigzag, `trzz` -> tr-zigzag; the sign after the tag -> `alteracion`).
   Claves: one per `clef` mark; armaduras: one per pentagrama of the ctx per `key` mark (sostenidos / bemoles and the count from the value;
   `key 0` -> becuadros with the count of the old armadura).
5. Extra things a real scene has and the truth does not write, which the reader must learn to leave out: every silencio of
   `match/silencio-labels.jsonl` of that crop whose label is a kind (not `ligadura` nor null; the silencios beside heads and inside grupos are
   there too), and every bar of `granular/ocr/<crop>.json` (the left edge bar of the crop is in the scene; the reader does not write it).
   `~` (ties) has no detector: it is never in a scene, and its differences (minor) are listed apart.
6. The crop is **complete** when no box was estimated. `measure.py` gives every number twice: all crops, and complete crops only.

## 4. The reader (`read.py`)

`read(scene, ctx, lo, hi)`: the annotation of the music between `lo` and `hi` (a crop: its `xr`; a crop of a línea scene: its compases, section
4.9). The ctx is given (the measure's rule: the ctx line is not an item); `ctx_of(scene, x)` computes it from a línea for 3B.3.5.

1. **Pentagramas -> names.** The staffs inside the crop, top to bottom, take the ctx names in order, the small ones with the small ones.
2. **Units.** One unit per member, per figura, per adorno member, and per pentagrama of its heads (a member across two pentagramas is a unit
   in each part of one column, with the same figure and tags). An orphan head is a unit of its own (hollow -> 1, filled -> 4).
3. **Names of heads**: from `place` and the clef in force at the head's x in its pentagrama (the ctx, then the `claves` in x order). Never from a
   computed pitch.
4. **Signs** (changed after the real scenes, 2026-12-12): every alteración goes to one head of its pentagrama to its right (gap from the
   sign's right edge to the head's left edge -0.3 to 4 spaces), one to one, by the cheapest overall assignment on the HEIGHT in pixels (a flat's
   box stands 0.55 space above its head); the scene's `head` is only a small bonus (0.35 space), and its `place` is not used: on real scenes the
   detector's `head` is often the neighbour in a staggered chord and its place is less reliable than the pixels.
5. **Puntillos**: the dots of a unit = the largest `order` among the puntillos of its heads. A puntillo of a silencio is no dot of a note.
6. **Figure and tags**: a grupo member: the figure of max(left, right), `b<id>` (the short form when the counts equal it, else `=l/r`), `up` /
   `dn`; a figura: its figure, `up` / `dn` when it has a palo; an adorno: `gr` or `gr/`, its figure, its own `b<id>` for a grupo; `sm` when the
   unit's heads are small and its owner is not an adorno (or the adorno is `in_time`). A head in two grupo members: the second unit (in the
   format's order: the unit with the lowest head, then the stem up) writes it with `=`. A head in a grupo member and in a figura: written once,
   in the grupo. The same note twice (`same_note`): written once, the shorter figure.
7. **Columns** (format section 4, in this order): heads a second apart that touch in one pentagrama -> one column; heads that overlap sideways
   by more than half the narrower head width (box overlap, the heads only) -> one column; a nota colgando (a unit not in a grupo between two
   columns of a grupo of its pentagrama) -> the nearer column when the head centres are at most one head width apart; a nota de adorno -> a
   column of its own unless its head overlaps a head of another pentagrama by more than half. Two units of one pentagrama in one column are two
   voices: the unit with the lowest head first.
8. **Marks**, at their x among the columns: `bar` (kind; the bar at or left of `lo` is not written), `clef S kind` (only one printed in the
   crop: a change, or the línea-start ones when `lo` is the first bar of the scene: a crop in the middle of a línea never writes them), `key` (one mark for the armaduras at one x of all pentagramas: "both hands always carry the same
   armadura; when the counts differ, the larger count wins and the case is listed"), `8va S start` before the first column of S at or after
   `x0` (when `has_start`), `8va S end` after the last column of S at or before `x1` (when `has_end`), `zzend S` when the wave of a trino passes
   the next column (format section 8), `rest <figure>` for a vertical line of silencios with no head of any pentagrama on it and not inside the
   x span of a grupo of its pentagrama (silencios on one vertical line: one line, the shorter figure; redonda-o-blanca -> `1` when it hangs from
   a line, `2` when it sits on one; a silencio's puntillo adds a dot). The order at one x: clefs, the armadura, the rest; a clef change before
   a bar line stays before it.
9. **Numbers**: a `numeros` item with a grupo -> `t<id>=<n>` on every unit of that grupo; with no grupo -> nothing (the format writes numbers
   only on grupos). **Trinos**: the tag on the unit of its head (`tr`, `zz`, `trzz`, plus the sign of `alteracion`).
10. **A crop of a línea scene**: the compases of the crop are those of the línea's bars that are at least half inside the crop's box (as
   `lab/ocrs/baseline07_ann.py` `crop_region`); `lo`, `hi` = their first and last bar.

Every rule that needs a number names it as a constant at the top of `read.py`, with the reason.

## 5. `<crop>.boxes.json` (for 3B.3.4, the LLM checker)

    {"crop": "...", "heads": [{"line": i, "part": "U", "unit": k, "head": j, "name": "C5", "id": <scene head id>, "box": [x0, y0, x1, y1], "est": false}],
     "marks": [{"line": i, "kind": "bar"|"clef"|"key"|"8va"|"8vb"|"15ma"|"15mb"|"zzend"|"rest", "id": <index in its scene list> or null, "box": [...] or null, "est": false}]}

`line` = the 0-based index of the line in the `.ann` text as written (`ann 1` = 0); `unit` = the index of the unit in that pentagrama's part;
`head` = the index of the head in the unit, lowest first, as written. Boxes in crop pixels.
