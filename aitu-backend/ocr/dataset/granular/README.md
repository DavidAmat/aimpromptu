# granular: the rules of a sample (Phase 3B.1)

Plan: `context/implementations/08-ocr-best/08-plan-phase-3B.md` (sections 2.3 to 2.5). This file holds the orchestrator's decisions that every
script of `lab/granular/` applies. Change it only through the orchestrator.

## 1. Where things are

| What | Where |
|---|---|
| Code | `aitu-backend/ocr/lab/granular/` (`schema.py`, `run_ocr.py`, `match.py`, `marks.py`, `tiles.py`, `review.py`) |
| Small data in git | `aitu-backend/ocr/dataset/granular/` (`categories.yaml`, `samples.jsonl`, `splits.csv`, `reviews.jsonl`) |
| The OCR of today per crop | `/mnt/ssd2/aimpromptu/ocr/granular/ocr/<crop>.json` (the format of `lab/ocrview/build.py::one`) |
| D3L maps of the train crops | `/mnt/ssd2/aimpromptu/ocr/granular/maps/<crop>.npz` (dev and val: `runs/l1-cache/D3L/`) |
| Matcher output | `/mnt/ssd2/aimpromptu/ocr/granular/match/units/<crop>.json`, `.../match/marks/<crop>.json`, `.../match/failures.jsonl` |
| Text and trinos (section 8) | `.../match/texto-raw/` (RapidOCR raw, truth-todo / truth-done, trino-todo / trino-done, octava-todo / octava-done), `.../match/texto/<crop>.json`, `.../match/trino/<crop>.json` |
| Tiles | `/mnt/ssd2/aimpromptu/ocr/granular/tiles/<sample id>.png` |
| Haiku inputs and answers | `/mnt/ssd2/aimpromptu/ocr/granular/haiku/` |

Crops: `dataset/samples/crops.jsonl`, images in `/mnt/ssd2/aimpromptu/ocr/crops/dataset/`, truth `dataset/samples/ann/<crop>.ann`, splits
`dataset/samples/splits-3.1.csv`. Only `train` and `dev` crops with a `.ann` enter granular. Crop images are 24 px per staff space.

## 2. Slugs and label sets

| categoria (slug) | subgrupos (slugs) | box labels of its detector |
|---|---|---|
| `figuras-sueltas` | `redonda`, `blanca`, `negra`, `corchea`, `semicorchea`, `fusa-o-semifusa`, `acorde`, `misma-nota-dos-lados` | `cabeza`, `palo`, `gancho`, `puntillo`, `texto` |
| `grupos` | `2-corcheas`, `3-corcheas`, `mas-de-3-corcheas`, `2-semicorcheas`, `3-semicorcheas`, `mas-de-3-semicorcheas`, `corchea-y-semicorchea`, `corcheas-y-semicorcheas`, `fusas-y-semifusas`, `otros` | `grupo`, `cabeza`, `palo`, `linea-gruesa`, `texto` |
| `silencios` | `redonda-o-blanca`, `negra`, `corchea`, `semicorchea`, `fusa-o-mas-corta` | `silencio`, `puntillo`, `ligadura`, `texto` |
| `alteraciones` | `sostenido`, `bemol`, `becuadro`, `doble-sostenido`, `doble-bemol` | `alteracion`, `texto` |
| `puntillos` | `puntillo`, `doble-puntillo`, `picado` | `puntillo`, `picado`, `texto` |
| `claves` | `clave-de-sol`, `clave-de-fa` | `clave`, `texto` |
| `armadura` | `sostenidos`, `bemoles`, `cambio-con-becuadros` | `armadura`, `signo-armadura`, `texto` |
| `notas-de-adorno` | `figuras`, `grupos` | `cabeza`, `palo`, `gancho`, `linea-gruesa`, `grupo`, `alteracion`, `texto` |
| `octavas` | `8va`, `8vb`, `15ma-o-15mb` | `octava-numero`, `octava-linea`, `texto` |
| `otros` | `trino-tr`, `trino-zigzag`, `ligadura`, `texto`, `otros` | `trino`, `ligadura`, `texto` |

`texto` (the user, 2026-12-09; section 8) is the label of any text: fingering digits, tuplet numbers (with or without their bracket), dynamics,
tempo words, bar numbers, pedal marks. The label `numero` and the label `corchete` no longer exist: a number is `texto`, a bracket is no box.

Rasgo slugs (filters, not levels): `con-puntillo`, `palo-arriba`, `palo-abajo`, `en-lineas-adicionales`, `inclinadas-arriba`,
`inclinadas-abajo`, `varias-paralelas`, `muy-juntas`, `palos-arriba-y-abajo`, `entre-manos`, `con-alteracion`, `con-silencio`,
`cruza-la-barra`, `pequena`, `entre-parentesis`, `dentro-de-grupo`, `en-acorde`, `inicio-de-linea`, `medio-de-linea`,
`linea-entera`, `llega-al-borde`. A rasgo the code cannot decide is left out (never guessed).

`picado` is a box label added to the plan's list (section 2.4 of the plan has none for it).

`ligadura` (the user, 2026-12-09): a piece of a slur or tie that looks like a silencio. It is labelled so that it is ignored, never read as
a silencio: a sample of `otros/ligadura` when a silencio candidate is a slur piece, and a `ligadura` box (`main: false`) in silencio tiles.

## 3. Which element is one sample

The truth is the `.ann` of the crop (format: `context/implementations/08-ocr-best/08-annotation-format.md`, parser `aitu_ocr.annotation`).
A **unit** is one `Unit` of the parser (one stem with its heads, or one stemless head group) in one column part.

- **figuras-sueltas**: a unit with no grupo (`grupo is None`) and no `size` (`gr`, `gr/`). Subgrupo: `misma-nota-dos-lados` when the same
  pitch appears in two units of the same column and pentagrama (a head with `=`, or two units sharing a head name: one head with two stems, or
  two heads side by side, one per voice); else `acorde` when the unit has 2 heads or more; else by figure (1, 2, 4, 8, 16, 32/64). The
  figure is always kept as a field. Rasgos: `con-puntillo`, `palo-arriba` / `palo-abajo`, `en-lineas-adicionales` (a head at place < -1 or
  > 9).
- **grupos**: all units of one `b<id>` of the crop, notas de adorno excluded. Members = units (a chord is one member). Subgrupo by the figures
  of the members: all 8 -> 2 / 3 / more than 3 corcheas; all 16 -> 2 / 3 / more than 3 semicorcheas; exactly one 8 and one 16 ->
  `corchea-y-semicorchea`; only 8 and 16 otherwise -> `corcheas-y-semicorcheas`; any 32 or 64 and nothing longer than 16 -> `fusas-y-semifusas`;
  anything else (a 4 or 2 in the grupo, a tremolo) -> `otros`. A grupo that leaves the crop (a member outside the crop box) is not a sample.
  Rasgos: slope and gaps of the líneas gruesas (measured on the ink in `tiles.py`), `varias-paralelas` (a member with a count of 2 or more),
  `palos-arriba-y-abajo`, `entre-manos` (members in two pentagramas), `con-alteracion`, `cruza-la-barra` (a `bar` mark between two members),
  `con-silencio` (only when a silencio candidate inside the grupo's x range is confirmed).
- **silencios**: candidates on the ink (section 5), labelled by Haiku; the truth's `rest N` marks are a partial check (a column of silencios of
  that figure between two columns).
- **alteraciones**: a head with a printed sign (`Head.sign`), the sign of an armadura excluded. Subgrupo by the sign. Rasgos: `pequena` (the
  sign's ink height under 0.75 of the line's median sign height, or the OCR's small flag), `dentro-de-grupo`, `en-acorde`;
  `entre-parentesis` only when the ink shows the two arcs.
  The box (and that of every sign of an armadura or a nota de adorno) comes from `alteraciones.py` (a segmentation network): the whole sign, tight, nothing
  else; a sign it is not sure of is rejected. A neighbour sign at the border of an alteración's tile is whole in it (the tile grows).
- **puntillos**: a unit with `dots` 1 or 2 (one sample per unit, its puntillos); a `picado`: an OCR dot that is no puntillo of the truth,
  within 0.6 staff spaces of a matched head's x, above or below it on the side away from the stem. (The tuplet numbers `t<id>=n` left this
  categoría: they are `otros/texto`.)
- **claves**: a `clef` mark in the truth and the clefs of the context line when the crop starts its línea (in the context zone). Rasgos
  `inicio-de-linea` / `medio-de-linea`, `pequena` (ink height under 0.8 of the line's start clef of the same kind, or under 5.5 staff spaces
  for a sol and 2.6 for a fa).
- **armadura**: a non-zero `key=` at the start of a línea (in the context zone of a first-compás crop), and every `key` mark inside the crop.
  One sample per pentagrama. Subgrupo `sostenidos` / `bemoles`, `cambio-con-becuadros` when becuadros stand before the new signs. The signs
  are counted on the ink and must equal the key count, else the sample is a failure.
- **notas-de-adorno**: units with `size` `gr` or `gr/`. `figuras` = such a unit with no grupo; `grupos` = all units of one grace grupo.
  Rasgo `con-alteracion`. A grace unit is never in figuras-sueltas or grupos.
- **octavas**: an octava is a PACK: the number box (8, 8va, 8vb, 15, 15ma) AND the dashed-line box beside it, both found on the ink and the
  number read as an octava number by the recogniser (section 8). One sample per pack; the tile runs from the number to the end of the line (its
  hook) or to the crop's edge. A number alone or a line alone (the end of a line whose number is in another crop) is no octava and no
  sample. Rasgos `linea-entera` (the line ends inside the crop) and `llega-al-borde` (it reaches the crop's edge).
- **otros**: the `tr`, `zz`, `trzz` tags of the units (trino-tr = `tr`; trino-zigzag = `zz` and `trzz`), located on the ink above the unit's
  head: the box holds the WHOLE sign (both letters of the `tr`, plus the wavy line of a `trzz`); `texto`: every text box of section 8.

## 4. Matching the truth to the OCR (full / partial)

- Heads: truth heads per pentagrama in column order against the OCR heads of that pentagrama (place equal, x order kept), the method of
  `lab/train/align/align.py`. Every head of the element must match.
- Stem: the OCR stem that holds the matched heads. A grupo: the stems of its members (one stem per member).
- Signs, puntillos, numbers: the OCR's detection beside the matched head or grupo (sign left of the head within 3 staff spaces, dot right of it
  within 2, number above or below the grupo); when the OCR has no detection, an ink blob in the expected place may stand in (say so in the
  record).
- Full match -> a record with `match: "full"`. Anything else -> `failures.jsonl` with the reason (`head-missing`, `stem-missing`,
  `stem-shared`, `sign-missing`, `out-of-crop`, ...). Grupos that fail go to Haiku in 3B.1.5; other failures are only counted.
- The label (figure, sign, clef, number) always comes from the truth; the OCR gives only where.

## 5. Silencio candidates

A connected ink blob, staff lines removed, whose centre is inside a pentagrama's band (top line - 1 space to bottom line + 1 space), with a
height of 0.4 to 4.5 staff spaces, and that overlaps no OCR head, stem, beam mask, sign, clef, dot, digit, bar line or context zone, and
lies between the crop's first note and its last bar line. Text (letters of dynamics) is not removed by code: Haiku says `no es silencio`.

## 6. The element record (output of `match.py` and `marks.py`)

One JSON list per crop. Each record:

```json
{"crop": "...", "key": "grupos:U:b3", "categoria": "grupos", "subgrupo": "3-corcheas", "rasgos": ["palo-abajo"],
 "match": "full", "staves": ["U"],
 "parts": [{"label": "cabeza", "box": [x0, y0, x1, y1], "ocr": ["heads", 12], "name": "E5", "place": 5, "staff": "U"},
           {"label": "palo", "box": [...], "ocr": ["stems", 4]}],
 "fields": {"figures": [8, 8, 8], "counts": ["0/1", "1/1", "1/0"]},
 "truth": ["U: E5:8 dn b3", "..."]}
```

Boxes are in crop pixels, as the OCR gives them (approximate); `tiles.py` measures the final boxes on the ink.

## 7. The tile and the boxes of a sample

- Tile = the box of the element's parts plus 1.5 staff spaces on every side, widened in y to hold the five staff lines of every pentagrama of
  the element (plus 0.5 space), clipped to the crop.
- A box is measured on the ink: the connected ink of the symbol with the staff lines removed, inside a search window around the OCR's box.
  **One `linea-gruesa` box per grupo** (the user, 2026-12-09): the union of every línea gruesa of the grupo, all levels and the short
  stubs of a semicorchea or fusa included; no `level`, no box per segment. The levels and the slope stay in `fields`.
- **`polys` of a `linea-gruesa` box**: the box holds `polys`, one parallelogram per beam or stub (4 points in tile pixels, with its `level`); the
  rectangle (`x0`..`y1`) is their bounding box, so a red box with white space between its beams is an error.
- **A silencio box holds the whole symbol** (the user, 2026-12-09): every hook and the whole tail on the raw ink (a grey scan on the loose ink),
  nothing of another symbol; its height has to fit the labelled kind (corchea about 2 staff spaces, semicorchea 3, fusa 4, negra 3, redonda / blanca
  a block of 0.5), else it is measured again and, still not fitting, the sample is `to-review`. Its `puntillo` box is a round blob of 0.25 to
  0.75 staff spaces really on the ink, right of the symbol and in the space of the top hook; no such dot -> no `puntillo` box and no `con-puntillo`.
  No `puntillo` or `picado` box is ever empty.
- **Every head has a palo** (the user, 2026-12-09) unless it is a redonda, or it shares the palo of its chord (heads one step apart, set on
  the other side of the palo), or it is very far on ledger lines and the print left the palo out (rare). A palo may be short (heads far
  above or below the staff), on the right (up) or the left (down) of the head. The truth gives its direction; when the OCR has no stem the
  palo is searched on the ink; a head with no palo found is an error to count, never a silent omission.
- A tile holds the boxes of the main element (`"main": true`) and every other known box of the same label set inside the tile
  (`"main": false`). An object of those labels inside the tile that no record knows is counted in `unknown_inside` (the detector of 3B.2 can
  ignore its area).
- Sample id: `<crop>#<categoria>-<n>`, n from 1 in the order of the records of that crop.

## 8. Text, trinos and octavas (the user, 2026-12-09)

All text is found only as text, so that nothing else is taken for it, and then ignored: fingering digits, tuplet numbers (with or without
bracket), dynamics (`p`, `ff`, `cresc.`), tempo words, bar numbers, pedal marks. Signs that are an entity stay signs: `tr` and the trino zigzag.
An octava is its number AND the dashed line beside it; a number alone is not an octava.

- **Where `texto` is** (`lab/granular/texto.py`, cache `/mnt/ssd2/aimpromptu/ocr/granular/match/texto/<crop>.json` for the pasajes train and dev):
  the truth's tuplet numbers (located by the matcher) and RapidOCR (Apache 2.0; its own virtual environment
  `/mnt/ssd2/aimpromptu/ocr/tools/rapid-venv`, used only to label this dataset). A detection is kept only when it is text: it has a letter or a
  digit and no CJK glyph; it is not an octava number nor a `tr`; its box is tightened on the ink; it overlaps no head, stem, bar line, sign, clef,
  rest (confirmed or not), slur piece, armadura sign, octava or trino known to the OCR or the truth; inside a pentagrama it needs a confidence of
  0.9; a lone letter must be a dynamic (`p f m s z r`) read with 0.9. A tuplet number of the truth with no detection on it is kept only when the
  recogniser reads its digits on the ink. Better a text missed than a note, a silencio or an alteración called text.
- **Samples and boxes.** `otros/texto`: a tile whose element is one text box (label `texto`, `main: true`). In the tile of every other
  categoría, a known text inside the tile is a `texto` box with `main: false` (dropped when it covers more than 10 % of a box of the sample).
  The `unknown_inside` of a digit the OCR sees that no `texto` box explains is counted only for `otros` and `puntillos`.
- **Trinos** (`texto.py`, `match/trino/<crop>.json`): the box holds the whole sign. `tr`: the letters found on the ink above the note (pieces
  chained left to right, or the first 2.2 spaces of a component that also holds the wavy line), accepted only when the recogniser reads them as a
  `tr` (`tr`, `dr`, `r`, ... or the Chinese glyph it reads a curly `t` as) or a detection of the whole crop already read them so; `trzz` adds
  the wavy line; `zz` is the wavy line (at least three turns of the mean height). No box = no sample. A fingering digit, a dynamic or a slur
  piece never becomes a trino. The ones the eye saw wrong in the contact sheets are in `texto.TRINO_DROP`.
- **Octavas** (`marks.py`: `match_octavas`, `octava_chains`; `python -m lab.granular.marks --split train --octavas-only` rebuilds only them):
  the number is the blob nearest to the line's level with the blobs of the same word (a fingering digit above or below it is not part of it); the
  recogniser must read it as `8`, `15`, `22` (with `va`, `vb`, `ma`, `mb` when printed), and a bare `8` must be as narrow as an 8. Anything else
  is not a sample.
