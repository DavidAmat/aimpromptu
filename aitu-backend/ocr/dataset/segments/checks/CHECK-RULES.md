# Visual check of the segmenter: rules (task 1.4 of 08-plan)

Decided by the orchestrator of Phase 1. Every checker applies the same text.

## What you look at

For each page of your batch (`checks/<round>/batch-NN.csv`), in `/mnt/ssd2/aimpromptu/ocr/runs/segment-check-<round letter>/overlays/`:

- `<pdf_id>-p<NNNN>.png`: the whole page with the segments drawn on it;
- `<pdf_id>-p<NNNN>-lNN.png`: one strip per línea found, at a larger scale (each strip shows the boxes of its compases with their numbers in
  red, the bar lines coloured by kind, the context zone in yellow, the pentagrama lines, extra pentagramas in magenta);
- the JSON in `aitu-backend/ocr/dataset/segments/<pdf_id>/p<NNNN>.json` (spec: `aitu-backend/ocr/aitu_ocr/segment/README.md`).

Look at every strip, zoomed. When a strip is not clear, render the page yourself larger (`PYTHONPATH=ocr uv run python ocr/lab/overlay.py ...`
from `aitu-backend`, see `--help`) or a crop of the page with PyMuPDF, and look again. Never judge a page from the JSON alone.
Look at the whole page too: a línea that was **not found** at all shows only there.

## Words

- **línea**: one system of the piano: the pentagrama of the mano derecha (upper) and of the mano izquierda (lower), plus any pentagrama extra joined
  to them (an ossia, a small third pentagrama). In a two-piano score, each braced pair is its own línea. A voice pentagrama above the piano is
  an extra pentagrama of type other-instrument.
- **compás**: the part of a línea between two bar lines.

## When a línea is right

All of these:
1. every pentagrama of the printed system is in it, and no pentagrama of another system (an extra pentagrama is attached to the línea it belongs to);
2. the roles are right (upper above lower; extra pentagramas marked extra);
3. its staff-line box covers the five lines of every pentagrama from the start to the end of the system.

A printed system that the segmenter did not find counts as one wrong línea per missed línea. A línea found where no system is printed (text,
a title, an ornament) counts as one wrong línea and adds 1 to the total.

## When a compás is right

Count the **printed** compases of each línea yourself (bar lines that cross the línea; a final or repeat bar is one bar line). A printed compás
is right when one compás of the segmenter has the same two ends: its left and right bar lines are the printed ones (within about half a staff
space), with no false bar line inside it (a stem, a beam end, a line of text) and no printed bar line missed. The first compás of a línea
starts at the start of the línea (it holds the clefs). An open end (a línea that ends with no bar line) is right when the compás has
`cont_next` and the next línea's first compás has `cont_prev`.

- A missed bar line makes the two printed compases on its sides wrong.
- A false bar line inside a printed compás makes that printed compás wrong (once, also if it is cut in three).
- All the compases of a missed línea are wrong.
- `compases_total` is the number of **printed** compases on the page (in the líneas that exist in print).

These two counts set the thresholds (99.5 % líneas, 98 % compases). Two other things are counted apart and do not change them:

- **bar kind**: a bar line found at the right place but with the wrong kind (normal, double, final, repeat-start, repeat-end, repeat-both);
- **context zone**: the yellow zone does not hold exactly the clefs, the armadura and the time signature at the start of the línea (it stops
  before the last alteración, or takes in a note).

## A page with no music

When the batch row says `no-staff` or `unsure`: the page is right when the segmenter found no línea on a page with no pentagrama, or found the
líneas right on a page with music (then count it as a music page).

## Output

One JSON file `checks/<round>/batch-NN.json` (pretty, UTF-8):

```json
{"batch": "round-a-1/batch-01", "checker": "opus-5.5", "pages": [
  {"pdf_id": "...", "page": 12, "has_music": true,
   "lineas_total": 5, "lineas_wrong": [{"linea": 3, "error": "missed | merged | split | extra | wrong-role | box-short | ...", "note": "..."}],
   "compases_total": 31, "compases_wrong": [{"linea": 2, "compas": 4, "error": "missed-bar | false-bar | open-end | missed-linea | other", "note": "short reason, with where the stroke is"}],
   "bar_kind_wrong": [{"linea": 1, "compas": 6, "side": "right", "found": "final", "printed": "repeat-end"}],
   "context_wrong": [{"linea": 1, "error": "short | long | missing", "note": "..."}],
   "notes": "anything else (a strange print, an ossia, a dotted bar line)"}
]}
```

`compas` is the number of the segmenter's compás when it exists, else the printed position (1-based, from the left) with a note. Be exact and
short. When you are not sure whether a stroke is a bar line, say so in `note`, and count what the print shows (look closer first).

## Rulings after round-a-1 (the orchestrator, 2026-11-30)

These cases split the checkers of round-a-1. From round-a-2 on, every checker applies them:
- **Extra compás**: a compás of the segmenter that holds no printed compás (only a courtesy armadura or time signature after the last bar
  line, or empty line ends) is wrong, and adds 1 to `compases_total`. A false `cont_prev` that follows from it makes the next línea's first
  compás wrong too.
- **Footnote staff**: a small staff printed under a system as a footnote (an example, not joined to the system) must not be part of any línea.
  Attached to a línea, it makes that línea wrong (error `wrong-pentagrama`). A missing footnote staff is not an error.
- **Box ends**: the box must reach the system line at the left and the end of the staff lines at the right. Missing more than half a staff
  space at either end is `box-short`, also when that part holds no ink. A box that starts over the brace is right.
- **Start bar**: a system line at the start of a línea found with kind `none` is a bar-kind error (`printed: start`).
- **Thick + thick end bar**: counts as `final`.

## Rulings after round-b-1 (the orchestrator, 2026-11-30)

- **Repeat-start after the clefs**: when a repeat-start (or double) bar comes right after the clefs, armadura and time signature, with no
  note before it, compás 1 starts at that bar line, not at the system line. This is right (the part before it is the context zone).
- **System line kinds**: `start` is right only where a system line is printed. A cut scan with no system line printed has kind `none` at
  the left; `start` there is a bar-kind error. A system line found as `normal` is a bar-kind error (`printed: start`).
- **A page with no music and false líneas** (a title page, a frame): each false línea is one wrong línea; its false compases count as
  extra compases (wrong, +1 each to the total).
- **Index pages** (thematic incipits in columns): each incipit system is a línea; líneas are ordered by column; a `cont_prev` or
  `cont_next` between two different incipits is wrong.
- **Key values**: not counted in the thresholds; when `key` or `clefs` is wrong, add it to `context_wrong` with error `key` or `clef` (the
  zone itself may be right). Count these apart in your report.
