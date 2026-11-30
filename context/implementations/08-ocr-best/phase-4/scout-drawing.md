# Phase 4 scout: what can draw an annotation as a training image

Scout of 2026-11-30. M = measured by me; R = read at the source; A = assumption. Paths are under `/home/david/Documents/projects/music/aimpromptu/`
(`aitu-backend/` = B). Pictures: `/mnt/ssd2/aimpromptu/ocr/runs/phase4/scout-drawing/`. No project file was changed (git status of `pyproject.toml` and
`uv.lock`: clean after the Verovio run).

## 1. The path from an annotation to a picture today

| Step | Where | Input -> output |
|---|---|---|
| `second_pass(anns)` | `B/ocr/aitu_ocr/second_pass/` (README) | list of `.ann` texts or `Annotation` -> `Result`: `.sheet` (app `Sheet`), `.note_of` (`(ann, column, staff, unit, head)` -> `Note`), `.problems` |
| `draw(annotations, width=None, colors=None)` | `B/ocr/aitu_ocr/drawing.py:53-69` | calls `second_pass` (line 64) then `render`; returns `Drawing(svg, problems, error, width, sheet)`; never raises |
| `render(sheet, width, colors)` | `drawing.py:72-100` | `frames.render_frames(sheet, Options(width, frame_numbers=False), px_per_space=10, note_ids=False)` (line 90); `width` = natural width of the content on one line + 2 spaces, max 400 (`natural_width` 43-50, `MAX_WIDTH` 29, `SLACK` 31) |
| `to_png(svg, scale=3)` | `drawing.py:152-162` | pymupdf (`pymupdf.open(stream, "svg")`), white background; patches `stroke="none"` and dashes. 1 SVG px = 1/10 staff space, so **24 px per space = `scale=2.4`** |
| `pair(crop_png, svg, height=None)` | `drawing.py:189-210` | crop above, drawing below, both at the crop's staff space (measured with `staff_space`, 165-186; 20 px when none found) |
| `diff_drawing.draw/diff` | `B/ocr/aitu_ocr/diff_drawing.py:45-86` | the same drawing with the wrong heads, stems and missing notes in red; it sets `Note.mark` / `Note.stem_mark` on the sheet and passes `colors` (lines 28-32); only uses classes, no ids |

Command line (R, `drawing.py:213-236`): `cd B && CUDA_VISIBLE_DEVICES= PYTHONPATH=ocr:src uv run python -m aitu_ocr.drawing a.ann [b.ann ...] [--svg F] [--png F] [--pair CROP.png OUT.png] [--width N]`.
Note: `--png` uses the default `scale=3` (30 px per space); only the Python call gives 24 px.

**Time (M, 5 annotations, 1 thread-ish, cores 16-31, CPU):**

| Annotation | `draw` (second pass + engine -> SVG) | `to_png` at 2.4 | `pair` (incl. its own `to_png`) |
|---|---|---|---|
| waltzes p0044 l5 c4 (7 lines) | 3 ms | 63 ms (first call) | 83 ms |
| fantasia p0034 l1 c2 (18 lines) | 7 ms | 24 ms | 105 ms |
| piano_concerto_1 p0046 l1 c1 (21 lines) | 6 ms | 18 ms | 73 ms |
| brahms works_2 p0033 l3 c1-2 (23 lines) | 8 ms | 23 ms | 110 ms |
| beethoven sonatas_32 p0236 l1 c2 (9 lines) | 3 ms | 11 ms | 35 ms |

So 15 to 100 ms per picture: 10 to 60 images per second per core; a generator is limited by augmentation and disk, not by drawing. All 5 drew with no
problem and no error. (First call of a process: about 0.1 s of imports and font loading.)

## 2. Labels: what the layout says about each drawn thing

**Where the data is.** `render_frames` returns only the SVG (`frames.py:1875-1916`). Before the SVG, `E.plan(sheet, E.Options(...))` (`frames.py:578`) then
`E.draw(lay, None)` (`frames.py:1847`) gives an `Engraving` (`layout.py:357`): `systems[i].prims` is a list of `Prim(kind, staff, data, cls, ref)`
(`layout.py:310-322`), `columns` (system, frame, x, ms), `beams` (empty in my runs) and `lay.beams` (dict beam id -> members, keys 1..8 on the test
sample). I called both from a script with no edit (M). The SVG is written from the same prims by `svg.py:60-220`.

**What a prim carries (R + M):**
- `kind g`: glyph, `data = (name, x, y, scale, rot)` (staff spaces, y relative to the top line of its staff, `staff` 1, 2 or 3 = extra). The SMuFL name says what
  it is (`noteheadBlack`, `accidentalSharp`, `flag16thUp`, `gClef`, `augmentationDot`, `tuplet3`, `ornamentTrill`, `wiggleTrill`). The SVG shows it as
  `<use xlink:href="#name" transform="translate(x,y) scale(s/250)">` (`svg.py:92-105`).
- `kind l`: line `(x1, y1, x2, y2, width, dash)`; `kind p`: polygon points; `kind e`: filled circle (dots, repeat dots); `kind z`: brace (Bezier path).
- `cls`: only `nh`, `grace`, `rest` (bars engine only), `bar-line`, `ottava`, `ornament`, `ornament trill-line`, `beam`, and `stem`/`flag`/`beam` + a mark when
  the diff drawing colours them (`layout.py:1489, 1758, 1443, 1580, 1674, 1707`; `frames.py:844-848, 1515-1525, 1578`). Stems, ledger lines, staff
  lines, accidentals, flags, dots and clefs have **no class and no id**; the line kind is told apart by width and direction (M, `waltz`/`concerto_1`
  samples: staff line 0.072, stem 0.1, ledger 0.122, bar 0.15, ottava 0.1).
- `ref`: only on heads (`layout.py:1488, 1758`): `"<frame>:<midi>"` (`note_ref`, `layout.py:325-337`); in the SVG as `data-note` only when `note_ids=True`
  (`svg.py:102`; `drawing.render` passes False, so set it True). A merged unison lists several (`"29:82 31:82"`); a `stem2` entry has no ref.
- Mapping to the annotation (what `diff_drawing` does, `diff_drawing.py:72-78`): `second_pass(...).note_of[(ann, column, staff, unit, head)]` gives the
  sheet `Note`; its `frame` and `midi` are the ref. In my 4 samples the number of `nh`+`grace` prims with a ref equals the number of heads in `note_of`
  (42/42, 18/18, 53/53, 14/14, M). Two risks (R): the same `frame:midi` in two staves (use `Prim.staff`); a merged unison.
  `diff_drawing` does **not** colour parts by position: it sets `Note.mark` (head class) and `Note.stem_mark` (stem, flag, beam classes) on the `Note` and the
  engine writes the class; so a stem is traced to its note only through those marks.

**Box in pixels without image processing (a box = staff-space rectangle x `px_per_space`, plus `eng.margin` 3 on x, plus the system `top` and the staff offset
`off[p.staff]` of `svg.py:82-85`; glyph box = `glyphs.box(name)` of the font x `scale/250`, y up; line box = endpoints +- width/2; polygon = bbox of points):**

| Thing | Verdict |
|---|---|
| notehead (also hollow, whole, grace, small) | **yes**: `g` prim with `nh`/`grace`, name tells figure shape, `ref` gives the note |
| stem | **yes as a box**, no id: `l` vertical, width 0.1 (stem2 and graces too); owner by x equal to the head edge; with `stem_mark` a class is written |
| beam (each línea gruesa) | **yes**: one `p` polygon per línea gruesa segment, class `beam` (16 for 8 groups of 2 lines, M). No group id in the prim; `lay.beams[id].members` has the chords; order of the polygons follows the group draw order (A) |
| flag | **yes**: `g` `flag8thUp...flag64thDown` (`layout.py:1605, 1674`) |
| accidental | **yes**: `g` `accidental*`; its note = the head with the same y just right of it (A, no ref); the key signature signs are the same glyphs left of the first column |
| dot (puntillo) | **yes**: `e` circle r 0.2 or glyph `augmentationDot` (`layout.py:1507-1519`), no ref; picado dots are never drawn |
| clef (start and change) | **yes**: `gClef`, `fClef`, `gClefChange`, `fClefChange` (`frames.py:992-994, 1284-1294`) |
| key signature | **yes** as separate `accidentalSharp/Flat` glyphs (no group); the cancelling naturals of a change too (`frames.py:570`) |
| bar line | **yes**: `l` class `bar-line` (+ `e` dots for repeats) (`frames.py:844-848`); the thick/thin kind is by width |
| ledger line | **yes**: horizontal `l` width 0.122 (`layout.py:1464, 1653`) |
| octava line | **yes**: class `ottava`: glyph `8va...` plus dashed line plus end hook (`frames.py:1515-1525`) |
| trill sign | **yes**: `ornamentTrill` class `ornament`; zigzag `ornamentShortTrill`; wavy line = repeated `wiggleTrill` class `ornament trill-line` (`frames.py:1578`, `layout.py:2330-2395`) |
| tuplet number | **yes**: glyphs `tuplet3...` (`layout.py:1358`) no class; the bracket is 4 thin `l` of width 0.12 (`layout.py:2265-2268`) |

So every item can be boxed from the prims. **Nothing is labelled with its kind except heads (ref) and the few classes above.** What is missing: a `role`
(stem, ledger, accidental, dot...) and an owner id on every prim except heads. Two ways to get them with no image processing (A, not tried): (a) a
classifier of prims by glyph name, line width and direction (reliable: the widths are constants); (b) a wrapper that patches `Pen.g/l/p/e` (`layout.py:1247-1262`)
to log the caller, or a change of the engine (99 call sites `pen.*` in `layout.py` and `frames.py`) to add `role` and `owner`. The engine is in `src/`, so
(b) belongs to the user's decision, not to a scout.

## 3. Fonts and look

- **Font in use (R):** Leipzig (Verovio's, SIL OFL 1.1), style `"verovio"` is the default (`layout.py:98-129`; `leipzig.json` holds 70 glyphs, `glyphs.py`
  docstring and `BUNDLE`). A glyph is an SVG `<path>` in font units (250 per staff space, y up, `UNITS`), written once in `<defs>` and drawn by `<use>`
  (`svg.py:204-205`). Boxes come from the font's `<font>.xml` of Verovio's data folder (`glyphs._font_boxes`, `path_d`).
- **Another font.** `glyphs.set_font(name)` accepts `FONTS = ("Bravura", "Leipzig", "Leland")` and reads the glyph and the metrics from
  `glyphs.FONT_DATA[0]()` = a folder of Verovio's `data` (only Leipzig is bundled). **M:** pointing `glyphs.FONT_DATA[0] = lambda: Path(<verovio>/data)` and
  calling `set_font("Bravura")` / `"Leland"` then `layout._metrics()` draws (head width 1.18 / 1.30 against Leipzig 1.256), no source edit. Petaluma and Gootville
  fail with `ValueError unknown font` (not in `FONTS`; appending to the tuple would be a runtime patch; their glyph names are SMuFL, A). Files:
  `/mnt/ssd2/.../engine_{Leipzig,Bravura,Leland}.png`. The data folder is in the uv cache of the Verovio wheel (`~/.cache/uv/archive-v0/.../verovio/data`);
  a copy in `/mnt/ssd2` would be a stable source (A). Verovio ships 5 fonts: Bravura, Gootville, Leipzig, Leland, Petaluma (M, `ls data`).
  Style `"op62"` (Leland, heads drawn from a measured first edition: pointed almond, 43 degrees) exists: `layout.set_style("op62")`.
- **Varying the look (M):** the thicknesses are module globals of `layout.py`, read when drawing. Patching `L.STAFF_LINE_W` 0.072 -> 0.25, `L.STEM_W` 0.1 -> 0.2,
  `L.LEDGER_W` 0.122 -> 0.3 changed the SVG widths as set (stems 24 lines at 0.2, staff 10 at 0.25). `vrv.BEAM_BLACK` (90 of 180 per space; 0.5) changes the beam
  thickness (the first polygon moved 21.83 -> 21.61 high); `vrv.STEM_W` alone does nothing (the stem width is `L.STEM_W`). Beam slant: `L.BEAM_MAX_SLOPE`
  and `vrv` slope code (R, not patched). Head size: the glyph `scale` of the head (`HEAD_W` from the font box), grace `GRACE_SCALE` 0.75; a different head size
  needs a patch of the head `scale` in `layout._draw_chord` (R, `layout.py:1478-1490`) or another font. Page-wide scale and a staff space of 24 px: free (`px_per_space`).
  These are process-wide globals: a generator would set them per image in one process (no threads) or one process per style.
- **Spacing is the engine's own, not the print's (R).** `frames.py` sets one column per onset in ms (from the second pass, 40 ms per frame) and gaps from
  `spacing_model.json` (`base` 2.0 spaces per 16th, power law 0.377, floor 0.72, `accidental` +0.296, `clearance` 0.3; `sheet-drawing.md:69-83`),
  justified to `width`. Pictures show it: the drawing is an even, wide spacing; the real crops are tighter and uneven, and grace notes and accidentals
  take other room. `Options(width=...)` stretches a line; no option copies printed x positions, `.ann` has none. Variation can only come from `width`,
  `SpacingModel` values (`Options.model`, `clearance`) and the style constants.

## 4. What the engine cannot draw, and what it draws otherwise

Not drawn (R `sheet-drawing.md:10`, `frames.py` has no code for them; checked in the pictures, M): **rests** (the bars engine draws them, `layout.py:1443`;
the frames engine does not: "no rests, no voices, no compas lines, no meter, no bar numbers"), slurs and ties, dynamics (f, p), hairpins, staccato dots
and accents, fingering (the code `L._fingers` exists but the second pass sets no finger), all text, pedal marks, arpeggio sign (a glyph path
exists in the bars engine `layout.py:1530-1540`, not set by `.ann`), fermatas (`G` lists `fermataAbove` but no use), time signatures, grace-note slurs, the
1./2. endings, the text "8" of an octava line is a glyph. So every ignored thing of the brief (brief-context section 1) is absent: the generator must add them
as separate overlays (clutter) and keep them out of the labels. Fingering digits and the dotted/segmented look of a print's octava line are absent.

Drawn in another way than the print (R, plus the pictures):
1. **Accidentals by the app's rule**, not as printed: `printed_signs` + courtesy rule (`sheet-drawing.md` 5b, 5c; `08-implementation-phase-2.md` 2b item 5): a sign
   comes back at the first return in the same or the next compas, becuadro courtesy added. Items 22 more becuadros on the stored Op. 2 sheet (open point 5).
2. **Hollow heads on a beam** are drawn filled with the grupo figure (second pass writes the figure of the grupo; `08-annotation-format.md` 4.1). Prints keep a hollow head.
3. **Grace-note beams**: the sheet keeps no `beam` for grace notes, the engine joins them by its own rule, so the annotated counts are not drawn
   (Phase 2 open point 6, `08-implementation-phase-2.md:224`). Small notes `gr/` get a slash; an acciaccatura beam may differ.
4. Beam groups across the two hands and `=` (second stem) are drawn; a beam group of one stem is cut (`grupo-cut`).
5. Beam places and slopes are Verovio's (`vrv.py` port of Verovio 6.3); the prints slant more and thicker (beam 0.5 space against 0.55 to 0.71 measured on scans).
6. Always present, absent from a crop: the brace, the clef and the key signature at the line start (see the pictures), a bar line at both ends, a full staff
   of 5 lines to the right edge; the 8va line is dashed with a hook and the number "8", the print's is dotted with a "8" in italics `8va`.
7. A crop of 2 to 3 compases is drawn as ONE line; the line-start items must be cut away or `second_pass` fed a `.ann` with no `clef/key` marks (A).
8. No crop margin: no notes of the line above or below, no piece of the neighbour compas (the real crops have them); the generator must add them.

## 5. Verovio

- **Runs without touching the venv (M):** `uv run --with verovio python -c ...` printed `6.4.1-fbe8f46` (it downloaded an 8.2 MiB wheel to the uv cache; no
  change in `pyproject.toml` or `uv.lock`). LGPL-3.0 (R, the port header in `vrv.py:3-5`); using it as a program that makes training images is not a link into the app, but
  the user must decide on the license (A, not legal advice).
- **Fonts shipped (M):** Bravura, Gootville, Leipzig, Leland, Petaluma (`data/<Font>.xml`, folders; `font` option). All 5 rendered my bar in 3 ms each
  (`vrv_<Font>.svg`).
- **My test bar (M):** `/mnt/ssd2/.../bar.mei`: 2 staves, a beam of 4 semicorcheas with a sharp, a grace note (`grace="unacc"`), a chord of 3, a rest. Rendered with
  Leipzig, Bravura, Petaluma: `vrv_fonts.png` (all three look right; Petaluma handwritten).
- **What the SVG gives for labels (M):** one `<g>` per MEI element with its own `class`: `system staff measure layer clef keySig meterSig beam note notehead stem flag accid
  chord rest barLine ledgerLines grpSym`, and the `id` of the MEI (`id="n1"`; generated ids for stems/accid/flag). With the option `svgBoundingBoxes=True` every
  one of these (not `notehead`, not `ledgerLines`, not the dots) holds a `<g class="... bounding-box"><rect x y width height/>` in Verovio units (180 per space,
  page-margin 500): head 226 x 191 (1.26 x 1.06 spaces), stem 18 wide, beam one rect for the whole group, flags and accid with boxes. The beam `<polygon>`s
  (4 for the 16ths) are inside the beam group (each línea gruesa is a polygon: **a box per línea gruesa is computable from points**). So an owner is known: a stem
  or accid is a child `<g>` of its `note`, a beam group lists its `note`s. Dots: `class="dots"` group, ledger lines `ledgerLines above|below` paths: boxes from the path.
  Also in the API: `getElementAttr(id)`, `getElementsAtTime`, `getTimesForElement`. Options that vary the look (M, `getAvailableOptions`): `staffLineWidth` .1-.3 (0.15),
  `stemWidth` .1-.5 (0.2), `ledgerLineThickness`, `ledgerLineExtension`, `barLineWidth`, `beamMaxSlope` 0-20, `beamFrenchStyle`, `graceFactor` .5-1, `unit` 4.5-12,
  `spacingLinear`/`spacingNonLinear`/`spacingStaff`/`spacingSystem`, `scale`, `font`, `fontAddCustom`, `noJustification`, `breaks`.
- **What it adds over the project's engine (R, from its feature set, A for the MEI):** slurs, ties, dynamics, hairpins, fermatas, staccato, arpeggio, rests,
  fingering, tuplet brackets, tremolos, pedal, text: all are MEI elements, so confusers can be encoded. The cost: **a converter `.ann` -> MEI** (heads, chords,
  beam, grace, key, clef, octava), which does not exist; the second pass already computes the notes, times and beams (to f1), and an MEI writer from the `Sheet` would reuse it (A).
- **SVG to PNG caveat (M):** pymupdf draws Verovio's SVG **blank** (nested `<svg class="definition-scale">` and CSS `path{stroke:currentColor}`). A patch works: replace the nested
  `<svg ...>` by `<g transform="scale(0.1)">`, replace `currentColor` by `#000`, put `stroke="#000"` on `<path>` and `<polygon>`; I got correct pictures at 6 to 9 ms. A
  regex of about 6 lines (in my script `w3.py` of the scratchpad, not in the repo).
- **Other tools (M, `which` and imports):** `lilypond`, `mscore`, `musescore`, `inkscape`, `rsvg-convert`, `resvg` not found; Python `cairosvg`, `resvg` not in the
  venv; `pymupdf`, `PIL`, `numpy` are in it. Nothing else turns SVG to PNG on the host.

## 6. The try: 3 pairs at 24 px per staff space (M)

Files: `<id>.pair.png` (crop above, drawing below), `<id>.draw.png` (drawing alone), `<id>.draw.svg`, for `chopin__archive__waltzes__p0044__l5__c4` (grace notes
`gr/`, chords), `chopin__archive__piano_concerto_1__p0046__l1__c1` (beam groups of 4 semicorcheas, clef change, key 4#, 8va, naturals) and
`chopin__archive__fantasia-berceuse-barcarolle__p0034__l1__c2` (beams across hands, grace notes, double sharp). None is in `test-pdfs.csv`.
Also `brahms__works_2__p0033__l3__c1-2` and `beethoven__sonatas_32__p0236__l1__c2` (timed only).

How the drawing differs from the scan (what I see):
1. Lines: staff lines are hair thin and perfectly black (0.07 space), the scans have thick grey-black lines; stems and bars are thin (0.1), scans thicker and noisy.
2. Font: Leipzig heads are round ovals of 1.26 x 1.0, the print's heads are heavier and slightly tilted, flags are the Leipzig kind, the scan's are fatter; beams are 0.5 thick, the scan's about 0.7 and more slanted.
3. Spacing: even and wide (columns by time) against the print's tight and uneven x; a grace note has its own gap and accidentals are far from the head.
4. Missing: slurs, fingering digits, pedal, dynamics, accents, text, the page number, the staves of the line above and below, the neighbour compas; the drawing adds a brace, the clefs and the key signature at the left that the crop (cut in the line) does not have.
5. Different: no ink noise or paper tone, 8va dashed with a hook against dotted, courtesy and reminder naturals by the app's rule, an extra sign where the print has none.

## 7. For the orchestrator (A: my reading of what it means)

- The project's engine is enough for a first generator: 5 to 30 ms per image, `Note` objects tied to heads by `ref`, all boxes computable from the prims. Heads
  have labels; everything else needs a classifier of prims (glyph name, line width, direction) or a small change in `src/` (a `role`/`owner` on each prim).
- Verovio is a second look (5 fonts, slurs, ties, dynamics, rests as clutter and a bounding-box label for every element) at the cost of an `.ann` -> MEI converter and an SVG patch for pymupdf; it
  can also be used only to draw clutter (not in the labels) over the engine's picture.
- Both give a clean vector picture with a spacing the print does not have: the training value will rest on augmentation (noise, thickness, slant, spacing jitter, clutter).
