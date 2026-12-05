# aitu_ocr.synth: synthetic crops drawn from annotations

Implementation 08, Phase 4, task 4.4 (specification: `context/implementations/08-ocr-best/phase-4/synth-spec.md`). An
annotation (`.ann`) goes in; an image that shows exactly that music (Verovio), the truth as drawn and the place in pixels
of every drawn thing with its owner in the annotation come out, with automatic checks that the picture equals the
annotation. Owner of the core (this README, `mei.py`, `render.py`, `labels.py`, `classes.py`, `check.py`,
`__init__.py`, `__main__.py`): agent G1. `noise.py` (scan damage): agent G2. Clutter, mutations, composer, set maker:
agent G3.

Verovio (LGPL-3.0, a tool of the lab, never shipped): `uv run --with verovio==6.4.1`; never in `pyproject.toml` or
`uv.lock`. Rasterised by pymupdf (already in the venv) after a small SVG patch.

## Use

```python
from aitu_ocr.synth import make
from aitu_ocr.synth.render import Look

s = make(ann_text, font="Leland", look=Look(beam=0.6, staff_line=0.15), px_per_space=24, seed=1)
s.image      # numpy uint8, white 255, cut like a real crop (1 staff space around the compases)
s.ann        # the truth as drawn (text; the `line` of every owner refers to this text)
s.labels     # spec section 4: staves (y of the five lines), objects (cls, box, c, small, ann, in_truth, ...)
s.problems   # failed checks (check.Problem); a sample with a problem is refused
s.changes    # where the truth differs from the input (today only: a `~` at the start of a línea is dropped)
s.fixes      # corrections of Verovio's drawing that keep the truth (short beam mirrored, redonda moved, wavy end)
```

`make` raises `mei.Unsupported(reason)` when the engine cannot draw the annotation as the format means it.

Command (from `aitu-backend/`):

```bash
PYTHONPATH=ocr taskset -c 16-31 uv run --with verovio==6.4.1 python -m aitu_ocr.synth a.ann --out DIR \
    [--font Leipzig|Bravura|Leland|Gootville|Petaluma] [--px 24] [--pair REAL_CROP.png]
```

Writes `DIR/<name>.png`, `.json` (labels), `.ann` (truth), `.overlay.png` (boxes by class at 2x; grey = not in truth;
beams as polygons; stem tips as circles), and with `--pair` `.pair.png` (the real crop above, the synthetic one below).
Exit code 1 when a check fails, 2 when refused.

Tests: `cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 uv run --with verovio==6.4.1 python -m pytest
ocr/tests/test_synth_mei.py ocr/tests/test_synth_labels.py ocr/tests/test_synth_check.py -q` (without Verovio they skip).

## How it works

1. **`mei.py`: annotation -> MEI.** The context gives the staves (`X`/`Y` extra staves, `small` at 70 %). Bar marks
   split the annotation into measures. The crop is drawn as one system: a **left neighbour measure** (its right bar line
   is the left edge of the crop; the notes a grupo, a `~` or an octava line come from), the target measures, a **right
   neighbour measure** (where a grupo or an octava line goes on; none after `bar final` or when the last compás has no
   bar line). When the annotation starts with a clef for every staff it is the first compás of a línea: no left
   neighbour, the clefs and the armadura are Verovio's start of the system (the brace too).
   - **Columns and figures.** Every column gets its own onset in its measure; all units of a column start there. Units
     are written with their printed figure and puntillos (`dur`, `dots`), so heads, stems, flags and dots are the
     printed ones and never come from a time computation. The time from one column to the next is the shortest figure
     that starts in it, at most a negra (more before a grace column and after a chord with a second, whose displaced
     head Verovio does not see from the other staff); a unit that still sounds in its layer pushes the next onset of
     that layer later. Gaps are invisible `<space>`. Units go to layers by stem side (one layer per voice; more when two
     units of one side share a column). Durations are therefore not musically true (a measure is as long as it needs),
     which Verovio accepts with no meter; what is kept exactly is the printed figure and the column order.
   - **Grupos** are `<beamSpan>` over the stems (they cross layers, staves and bar lines; spaces inside are fine), with
     `breaksec` where the annotation's counts join fewer líneas gruesas than the figures (sub-grupos 3+3). Units of one
     grupo in one column of two staves are one cross-staff chord (`@staff` on the notes). A grupo that comes from or goes
     on outside the crop gets a note in the neighbour measure. **Printed numbers** are `<tupletSpan num=n numbase=n>`
     (no time change; bracket only when the units are not exactly one grupo).
   - Signs: only the printed ones (`<accid>`; never `accid.ges`), also against the armadura. Graces: `gr` =
     `grace="acc"`, `gr/` = `grace="unacc"` (slashed); a grace column is an onset with only spaces, the graces stand
     just before it. `sm` = `cue="true"`. `=`: a second element at the same pitch in another layer (Verovio draws one
     head). Clef changes: a `<clef>` in a free layer of the staff and an invisible copy in every other layer (Verovio
     applies a layer clef to its own layer only). Armadura: start of a línea in the staff definitions; after a bar line a
     `<scoreDef>` (cancel naturals off; `key 0` shows them); inside a compás a `<keySig>` in a free layer. A `key 0`
     inside a compás is a `<keySig>` of `<keyAccid accid="n">` at the places of the armadura it cancels (Verovio ignores
     `cancelaccid` there; places per clef in `_KEY_OCT`); `key 0` with no armadura in force is `Unsupported`. Bar kinds:
     `@right`/`@left` of the measure. Octava: `<octave>` from the first unit after `start` to the last before `end`
     (a missing end or start goes into the neighbour). Trinos: `tr` `<trill>`, `zz` `<mordent form="upper">`, `trzz`
     `<trill extender>` to the column after `zzend` (or the end of the compás; on the last column the line runs to at least
     1.65 beats after the trill's onset, else Verovio draws no wiggle on a short note, and `fix_wavy` cuts it); signs as
     `accidupper`. `~`: `<tie>` from
     the head at the same height in the compás before (in the crop, or a neighbour note).
   - Hooks for G3: `to_mei(ann, left=, right=, clutter=, variants=)` (and the same keywords of `make`). `left`/`right`:
     the annotation of the compás before/after, drawn in the neighbour measure (its columns only; not in truth).
     `clutter`: `Clutter(kind, xml, ...)`: `control` events (slur, dynam, hairpin, fing, pedal, arpeg, fermata, dir) in a
     measure (`0..n-1`, `"left"`, `"right"`), `note` elements (a rest) put in a free layer at the onset of a column,
     `attr` attributes on a unit (`artic="stacc"`); `{unit:<line>:<part>:<index>}` in the xml is replaced by the MEI id
     of that unit. Clutter gets ids `z<i>` and is never in truth. `variants={"hollow": {(line, part, unit)}}` draws a
     unit of a grupo with a hollow head (the truth keeps the grupo figure, as the format says).
   - MEI ids carry the owner: unit `u<line><part><index>`, head `h<line><part><index>_<head>`, marks `k`, `y`, `o`, `r`,
     `t`, `ti`, beams `bm<grupo>`; neighbours start with `x`, clutter with `z`.
2. **`render.py`: MEI -> SVG -> image.** `Look` (staff line, stem, ledger, bar thickness, beam thickness, beam slope,
   spacing, grace size). Verovio's options where it has one; the beam thickness is set on the polygons (the edge away from
   the heads stays; Verovio draws 0.5). **Units:** `beam` is in staff spaces; `staff_line`, `stem`, `ledger`, `bar` and
   `ledger_extension` are Verovio's own values in MEI units, and one MEI unit is **half a staff space** (`staff_line=0.15`
   draws 0.075 staff spaces; measured on the SVG). Each is clipped to Verovio's range, so Verovio **caps** a staff line at 0.3
   (= 0.15 staff spaces), a stem at 0.5 (0.25 spaces), a ledger line at 0.5 and a bar line at 0.8 (`thick_bar` at 2; its unit
   was not measured); a value outside is clipped silently. The defaults and the units did not change (`lab/synth/make.py` maps
   to them). Verovio 6.4.1 has **no option** for the distance between the líneas gruesas of a grupo nor for the size of a head
   (`scale` zooms the whole page): neither is a field of `Look`, and the image is not post-processed to fake them.
   The SVG patch for pymupdf: the nested `<svg>` becomes `<g transform="scale(0.1)">`, `currentColor` black, strokes on
   paths, polygons, polylines (tuplet brackets) and ellipses, the hidden placeholder removed.
3. **`labels.py`: SVG -> objects.** Every primitive with its box (glyph boxes from the font's bounding boxes in Verovio's
   data; Leipzig for a glyph the font lacks) and its chain of groups (class, MEI id). Before the image is drawn, three
   corrections that keep the truth: `fix_partials` mirrors a short línea gruesa about its stem when Verovio put it on
   the other side than the counts (Verovio chooses the side by its own rule); `align_whole_notes` moves a redonda that
   Verovio pushed beside the chord of its column back onto it (only when no head of its staff is a second away and it
   needs no ledger line); `fix_wavy` ends a wavy line past the heads of the last column it covers and before those of the
   next one (Verovio ends an extender at the left of its end element). Beams: Verovio draws a continuous secondary línea
   gruesa as one polygon per gap; touching pieces of one level are merged (one object per piece, with `poly`, `grupo`,
   `level`, `units`). Stems carry `tip`, `dir`, a `slash` box for `gr/`, `also` for a cross-staff stem.
4. **The crop.** x from the left bar line (the left neighbour's right bar line; the start of the staff lines at the start
   of a línea) to the right bar line of the last compás (the end of its staff lines when it has none), y the ink of the
   system, all grown by 1 staff space, as `aitu_ocr.segment.crop`. Verovio's start of the system (clef, armadura) stays
   left of the crop (checked; an error if not).
5. **`check.py`: the proof** (spec section 5, checks 1 to 5), from the labels and the annotation alone, measured on the
   geometry: heads on the staff/place from the staff lines and the ledger lines next to them (quarter space); columns
   grouped by the format's overlap rule only (more than half the narrower head; a second or unison side by side and
   touching on one stem or on stems of opposite sides) and compared with the annotation's sequence of (staff, place)
   sets; for each unit its stem found at its heads, its side, its tip on a beam, the beam pieces touching it on the left
   and on the right counted on the polygons against the resolved counts; accidentals left of their heads, puntillos
   right of them, flags and their count, `gr`/`gr/` slash, clefs/bars/armaduras between the right columns, bar kinds,
   octavas (side, extent), trinos (sign, accidental, wavy end), tuplet numbers over their units, the tie of a `~`; every
   object in truth must be used by an item; no clutter in truth. The tests break good label sets (a head moved one
   place, a beam piece removed, a sub-grupo joined, a column merged, two columns swapped, a sign removed or changed, a
   puntillo removed, a flag count, a stem side, a bar kind, an extra object, clutter in truth) and expect the check to
   fail.

## The format of 2026-12-05 (Phase 3 review rounds 2 and 3; task 4.4 again, W4b)

What the annotation gained after the first generator, and what is drawn now:

- **`rest 8` (a column of silencios, format section 7): drawn and in truth.** `mei._rest_column`: a column of its own (an onset;
  the room of a note of that figure, at most a negra; a longer silencio pushes the next onset of its layer, as a long note
  does) with one `<rest dur dots>` at the middle line (`ploc`/`oloc`, else Verovio moves a rest of a layer up or down) in
  every normal pentagrama that is silent there (no note sounds in any layer); the first pentagrama when none is silent. Labels:
  `cls: "rest"`, `in_truth: true`, `ann: {"line"}` of the `rest` line, `role: "column"`, `staff`; dots are part of the object.
  `check._rest_column`: at least one silencio in truth per `rest` line, on a pentagrama, between the column before and the
  column after it, on the vertical line of no head, no clutter silencio over it. A silencio that is not of a `rest` line
  stays clutter (`clutter` check: a `rest` in truth with no `role: "column"` fails). The clutter planner already leaves
  every silencio off a pentagrama where a note (or a column's silencio) sounds.
- **Three pentagramas of one size (`ctx U=.. L=.. X=..`, `X` not `small`): drawn**, all three played, grupos across them
  (`X` is a normal staff of the brace; bar lines on three staves). Where Verovio cannot draw the grupos (see below) a check fails
  and the sample is refused. The composer (`pentagramas-extra/linea-de-tres-pentagramas`) and the mutation `third_staff` write it.
- **A nota de adorno in the column of a note of the other pentagrama** (`U: #G5:16 up b2 gr L: C4:4 up`): drawn as a small
  note (`cue`) at the onset of the column (Verovio puts a grace note before the onset, never over a head of another
  pentagrama). `gr/` there (a slash a cue note has not) and a `gr` on a pentagrama that has a normal note in that column:
  `Unsupported("grace column", ...)`.
- **A change of armadura at the start of the crop** (ctx keeps the old `key=`, the first line is `key <new>`): drawn (the
  new `<scoreDef>` of the first measure; the old armadura is not drawn); the composer (`armaduras/cambio-de-armadura`) and the
  mutation `key_mark` write it. A `key` after the last bar line is still `Unsupported`.
- **Nota colgando to the nearer column, small heads measured, fingering is never a tuplet number, the same note printed
  twice is one note**: rules of the truth, not of the drawing. The generator draws one head where the truth has one
  (the print of a pair of heads is **not drawn**: the composer and the mutations never write the pair, and `=` still draws one
  head). A nota colgando is a unit in its own column as before (the engine puts every column at an onset).
- **Printed numbers only over líneas gruesas**: `compose` no longer writes a `t` tag over negras or corcheas with a gancho
  (`tresillos/numero-con-corchete` writes `@bracket` on the notes: `extras` draws the bracket and the number as clutter,
  `tupletSpan`, labelled `tuplet_bracket` and `tuplet_num` not in truth); the mutation `tuplet` writes only over a grupo.
- New mutations (`mutate.MUTATIONS`): `rest_column` (adds, removes or changes a `rest` line, never inside a grupo, never
  beside a nota de adorno, a `~` or a `zz` trill), `third_staff`, and `key_mark` at the start of the crop (25 % when the
  crop is not the start of a línea). New recipes: `ruido/silencios`, `pentagramas-extra/linea-de-tres-pentagramas`.

Measured 2026-12-05 on the train truths (2 fonts): 3 of 3 crops with a `rest` line pass; of 8 three-pentagrama crops 5 pass;
the others fail on beams (below); 18 truths hold a nota de adorno in a column with the other pentagrama, 13 of them
`gr` (the 10 drawn here pass), the `gr/` ones are refused. Not drawn: `gr/` over a note of another pentagrama; grupos
whose líneas gruesas run over two or three pentagramas in dense Debussy prints (b4/b5/b6 at once: "drawn 0/4,
annotated 0/3", a stem on the wrong side): the check fails and the sample is refused, as for every grupo Verovio cannot
draw; the pair of heads of one note.

## Labels (spec section 4), what each field means here

`objects[i]`: `cls` (classes.py), `box` and `c` in pixels of the image (clipped to it; `clipped: true` then), `small`
(grace, cue and small-staff things), `ann` (`{"line","part","unit","head"}` for heads, accidentals of a head, dots,
ties; `{"line","part","unit"}` for stems, flags, beams (first unit touched), trills; `{"line"}` for marks), `in_truth`.
Extra fields: stem `tip` `dir` `slash` `also`; beam `poly` `grupo` `level` `units`; flag `count`; accidental `role`
(`note`, `key`, `trill`); clef `change`; rest `role: "column"` and `staff` (a silencio of a `rest` line: the only `rest` in truth, `ann: {"line"}`); barline `kind` (`normal`, `double`, `final`, `repeat-*`, `system` for the system
line); tuplet_num `n` `units`; tie `role: "in"` (the tie into a `~` head is in truth; every other tie is clutter);
trill_wavy `zigzag`. Neighbour things and clutter: `ann: null`, `in_truth: false`. Exception, `ignored: true` (stem, flag): real ink of a
true unit that the format does not write, today only the second stem with a gancho that `compose.extras` puts on a head of a
grupo (`@gancho`; a clutter note drawn exactly on the true head). The labels hold ONE head there, the true one; the extra stem
(opposite side) and its flag carry `ann` = that unit (`{"line","part","unit"}`), `in_truth: false`, `ignored: true`.
`check._ignored` accepts exactly that (a `stem`/`flag`, not in truth, of a unit of a grupo, the stem on the side opposite
to the unit's own and touching one of its heads, the flag on such a stem) and reports anything else with `ignored`.
`paren` (clutter class, appended last in `classes.py`): one object per parenthesis or bracket glyph (E26A to E26D) around a
printed sign, `ann: null`. `noise` is `null` (G2 fills it).

## What is not supported (refused or failing a check), measured on 83 real annotations x 5 fonts

Coverage: `/mnt/ssd2/aimpromptu/ocr/runs/phase4/synth-g1/coverage.json` (script `coverage.py` beside it). 71 of 83
annotations pass with every check in at least 3 fonts (69 in all 5).

- `Unsupported("grupo from the line before")` (and `to the next line`): a grupo that crosses the start (or end) of the
  línea: one system has nothing to draw it from.
- Verovio cannot place a **mixed beam** (stems up and down on one grupo in little room, or a cross-staff grupo whose
  units stand close): it draws all stems on one side; the check refuses (3 annotations).
- **Two grupos whose beams meet** between the staves (stems of the right hand down, of the left hand up, crossing):
  Verovio lets the polygons cross; the counts are not readable; refused (4).
- A head Verovio moves out of its column: a dotted blanca a second from a negra of the other voice (placed left with its
  dot between), and dense chords with a second where the next column of the other staff comes too close (2).
- An `=` head whose second stem has other puntillos or another figure: Verovio draws two heads (1).
- Very dense chords of two voices: accidentals more than 7 spaces from their head (1, one font passes).
- `~` at the start of a línea: the tie is not drawn and the `~` is dropped from the truth (`changes`).
- `zz` with a `zzend`, a wavy line across a bar line, two units of one grupo in one part of one column, `bar` kinds
  before the first note other than a repeat start or a double bar, marks after the last bar line: `Unsupported`.
- Not drawn as in prints (truth unaffected): the octava line is Verovio's (number "8", solid or dashed line), spacing is
  Verovio's from the onsets above (even, wider than most prints), head shapes are those of the five fonts.

## Choices

- Columns by onsets with spaces and figures as printed, grupos and numbers as control events (`beamSpan`,
  `tupletSpan`): no container changes the time, so any annotation's column order can be kept whatever its rhythm
  (tuplets without numbers, held notes under a grupo, partial compases, errors of rhythm in the print).
- Verovio's quirks are corrected on the SVG only where the result is unambiguous (partial beam side, redonda in its
  column, wavy end); everything else that Verovio draws otherwise is refused by the checks, never relabelled.
- The truth text is `write(truth)` (short counts); owners' `line` numbers refer to it.
- Time per sample (CPU, one core, Verovio + SVG parse + raster + labels + checks): about 0.02 s on average after the first
  call (0.1 s for the first one of a process), 0.12 s at most on the 415 coverage samples.

## Clutter, mutations, composer (agent G3b)

Three modules that give the generator variety. All take a `numpy.random.Generator`; none needs Verovio except to draw.

```python
from aitu_ocr.synth import clutter, compose, make, mutate

plan = clutter.plan(ann_text, rng, density=0.5)          # list[mei.Clutter]; kinds={"fingering"} for one kind
text = mutate.mutate(ann_text, rng)                       # a valid, different annotation; ValueError if none applies
text = compose.compose("grupos/sub-grupos", rng)          # a made-up crop; compose.SUBSECTIONS lists the slugs
ex = compose.extras(text)                                 # {"variants": ..., "clutter": [...]} the composed subject needs
s = make(text, variants=ex["variants"], clutter=ex["clutter"] + clutter.plan(text, rng))
```

- **`clutter.py`**: `plan(ann_text, rng, density=0.5, kinds=None)`. Kinds (`clutter.KINDS`): `rests`, `slurs`, `ties`,
  `dynamics`, `hairpins`, `articulations` (picado, accent, tenuto, marcato; on dotted units more often), `fingering`,
  `text` (tempo words, words with "o", compás numbers with "0", "3" and "8" as compás numbers only), `pedal`,
  `arpeggio`, `fermata`, `timesig`, `tuplet_bracket`, `parens` (a printed sign in parentheses or brackets). Placed on
  the converter's time grid (`mei._Builder`): a rest only where its pentagrama is silent until the next column (a silent
  run gets few long rests), a tie only between equal heads of one compás, no arc from a compás into the first head at the
  same height after the bar line (that is a `~`), slurs and ties may leave the crop to the right, a time signature never
  before a `trzz` (it changes the beats of the wavy line's end). `density` scales both the chance of each kind
  (`WEIGHT`) and the count. Returns `[]` when the converter refuses the annotation.
  - `tuplet_bracket`: `render.patch` strokes SVG polylines, so the bracket has ink and is labelled `tuplet_bracket`
    (clutter, never in truth).
  - `parens` uses the one edit of `mei.py` by G3b: `Clutter("attr", ..., unit=(line, part, unit, head))` puts the
    attributes on the `<accid>` of that head. The parentheses glyphs (E26A/E26B, brackets E26C/E26D) are labelled `paren`
    (clutter class): never in truth.
- **`mutate.py`**: `mutations(ann_text) -> [name]`, `mutate(ann_text, rng, strength=1.0, only=None)`: 1 + Poisson(0.7
  strength) mutations (at most 4), by weight. Names (`mutate.MUTATIONS`): `shift_staff` (every head of a pentagrama by
  the same places, often onto 3-5 ledger lines outside the línea, at most hanging under the 3rd between the
  pentagramas), `nudge_heads`, `context_clef`, `clef_change` (both keep the places of the heads), `context_key`,
  `key_mark`, `signs` (all five), `figures` (outside grupos), `dots`, `regroup` (sub-grupos, a short línea gruesa, the
  grupo cut in two), `flip_stems`, `small` (`gr`/`gr/`, `sm` on whole grupos), `chord_head` (add, also a second, or
  remove), `barlines`, `octava`, `trill` (with its `zzend`), `tuplet`. An output is kept only when `validate` gives no
  error and no warning of a kind the input lacked.
- **`compose.py`**: one recipe per slug of `dataset/ontology.yaml` (65 of the 100; `compose.SUBSECTIONS`): one or two
  compases, the subject in a random hand, clef, armadura and register, the other hand with a few notes or none. Built on
  a time grid (`Crop`, `N`), written with `aitu_ocr.annotation.write`, validated. Subjects the format does not write are
  `@` hints: `@hollow` (hollow head on a grupo, a `variants` entry), `@stacc`/`@acc` (clutter), `@gancho` (a second
  stem with a gancho on a head of a grupo, a clutter note that Verovio draws on the same head: labelled as the true head alone
  plus a `stem` and a `flag` with `ignored: true`, see Labels).

Tests: `ocr/tests/test_synth_clutter.py`, `test_synth_mutate.py`, `test_synth_compose.py` (the drawing tests skip without
Verovio). Measured shares (Leipzig and Leland, `/mnt/ssd2/aimpromptu/ocr/runs/phase4/synth-g3b/`): every clutter kind
alone fails no check on the 71 real annotations the generator draws; mutations 86 % (`flip_stems`) to 100 %; recipes 90 %
(`grupos/grupo-entre-las-dos-manos`) to 100 %.

Not drawable, left out: a cross-staff grupo that starts in the lower pentagrama (Verovio draws its beam in part), an
alternating grupo of semicorcheas with stems up and down in one pentagrama (Verovio puts them on one side), a key
mark before a grace column. (Drawn since the fixes of 2026-11-30: `key 0` inside a compás, a `trzz` on the last column
of a compás, tuplet brackets, parentheses.)
