# aitu_ocr.segment: the segmenter (implementation 08, task 1.3)

Cuts a page of a piano PDF into **líneas** (systems) and **compases**, with boxes and order numbers. Later phases read
the JSON below; keep it exact when the code changes (and raise `VERSION` in `model.py`).

## Use

```python
from aitu_ocr.segment import segment_page, load_page, crop, crop_box

seg = segment_page("chopin__archive__chopin_op2_variations", 9)  # PageSegments; never raises (status "error")
seg = load_page(pdf_id, 9)                    # the stored JSON when it exists, else segment_page
img = crop(seg, linea=2, compases=3)          # grey uint8 image, 1 staff space margin, 20 px per staff space
img = crop(seg, 2, (3, 4), margin=0.5)        # a pack of compases (both ends included)
img = crop(seg, 2, "all")                     # the whole línea (its ink box)
img = crop(seg, 2, "context")                 # its context zone
box = crop_box(seg, 2, 3)                     # the same box in PDF points
```

CLI (from `aitu-backend`): `ocr/lab/segment.py` (one page, a list, one PDF, every PDF; `--jobs`, `--overlays`) and
`ocr/lab/overlay.py` (draw a stored page). Running numbers (`number`, `before`) are filled only when the pages before
are known: `segment.py pdf` and `segment.py all` number every page.

## Method (one line per module; each module text says more)

1. `render`: the page drawn 1 500 px wide; when the staff space of that probe is outside 9.5 to 16 px the page is
   drawn again at 12 px per staff space. A page made of JPEG / JPEG 2000 images over the whole page (one image, or a
   background and a masked foreground) is decoded by Pillow at a reduced size, faster than MuPDF.
2. `staffs`: the pentagramas, from the 07 reader (comb over wide bands, chains, fine fit of the five lines), plus a
   second staff space when the runs show two (dense beams), small pentagramas, and pieces of one pentagrama joined.
   A skewed scan (more than 1.4 degrees, measured by matching the thin ink of strips 8 staff spaces apart) has its
   bands summed along the skew.
3. `strokes`: on the light ink (half way from the ink level to the paper: hair-thin bar lines are grey), the ends of
   each pentagrama moved to its system line and to its end bar line, also over faint or broken line ends; vertical
   strokes that cover a whole pentagrama, followed up and down, with the heads (or beams) that touch their ends;
   arpeggio signs (a zigzag, or a beaded line standing alone) are no strokes. Five "lines" with gaps in the light ink
   and no stroke over them are lines of text, not a pentagrama; broken "lines" that go on at the same gap over and
   under the five are the hatching of a title page or a frame. A full column at the start is no system line when the
   lines go on outside it (a clef at the cut edge of a scan) or when it touches the left edge of the image (the dark
   edge of a scan); with no system line the start moves out along the lines (through the clef).
4. `lineas`: joins of neighbour pentagramas (system line, brace, bars through the gap, dotted or aligned bar lines)
   -> systems -> líneas with roles (two braced pairs = two líneas of one system). A small pentagrama under the last
   system that nothing joins, or far from every system, is a footnote and is in no línea, and so is a lone short
   pentagrama (less than half their width) under the two-hand systems of a page. The hands of a línea take the same
   ends. Líneas whose x ranges do not overlap stand in columns (an index of incipits): they are read column by
   column.
5. `context`: in the ink at the start of each hand (lines taken out), the clef by its size and height, the armadura
   by the fixed places of its sharps or flats after the clef, counted at the same x in both hands (the armadura of
   the línea before on the page decides when the hands differ; an accidental of the first note is dropped), then a
   time signature (two digits that fill the staff, or a C) shown by both hands at the same x.
6. `bars`: bar lines (a stroke per hand at the same x, or one line through the gap, also with a short break in the
   gap where a dynamic or a word sits, or a line of one hand that crosses the gap to the other, faint there), groups
   and kinds (thin/thick strokes, repeat dots), compases; the end bar line can show in one hand only; a stroke well
   inside the context zone (a time signature) is no bar line; courtesy signs after the last bar line (no note head
   in them; after a double bar line up to 18 staff spaces) are no compás.
7. `page`: boxes in PDF points.

## JSON of a page

One file per page: `aitu-backend/ocr/dataset/segments/<pdf_id>/p<NNNN>.json` (page from 1, four digits), one line,
no spaces, numbers rounded to 0.1 (staff spaces to 0.01).

**Coordinates**: PDF points of the page as displayed (PyMuPDF `page.rect`, `/Rotate` applied, origin top left, y
down). A render at `z` pixels per point maps a point `(x, y)` to pixel `(x*z, y*z)`; `page.get_pixmap(clip=...)`
takes these coordinates as they are. Boxes are `[x0, y0, x1, y1]`.

```text
page
  pdf_id      str      the id of aitu_ocr.pdfs.pdf_id
  page        int      from 1
  size        [w, h]   page size, points
  space       float    median staff space of the hand pentagramas, points (0 when no staff)
  status      str      "ok" | "no-staff" (no pentagrama: titles, text) | "error" (then "message")
  message     str      only when not empty: the reason of no-staff / error
  version     str      segmenter version ("seg-5"; "seg-4" read many bass clefs as null or alto and some keys as 0; "seg-3" missed the pentagramas of skewed scans, took title page
                       hatching for pentagramas and gave "start" at the cut edge of scans; "seg-2" had no key,
                       clefs, time_sig; "seg-1" had no footnote rule and missed hair-thin bar lines)
  zoom        float    pixels per point of the image the segmenter worked on (information)
  seconds     float    render + segment time of the page (information)
  before      [l, c] | null   líneas and compases of the PDF before this page (null: earlier pages not numbered)
  lineas      [linea]  top to bottom (then left to right); a page in columns (an index): column by column

linea
  index       int      on the page, from 1
  number      int | null   running index in the PDF, from 1
  system      int      system on the page, from 1 (two líneas share one in a two-piano score)
  box         box      the staff lines of all its pentagramas: from the left end of the lines (the system line) to the
                       right end, from the top line of the highest to the bottom line of the lowest pentagrama
  ink         box      the box grown over the ink above and below (notes, dynamics, text), at most half way to the
                       neighbour línea (8 staff spaces for the first and the last of the page); x takes in a brace
                       and labels at the left
  context     box      the context zone: from the start of the hand pentagramas to the end of the clef, armadura and
                       time signature; y as the box
  key         int | null   the armadura: sharps > 0, flats < 0, 0 none; null when unknown (no clef nor sign found)
  clefs       [str | null]  one per pentagrama, top to bottom: "treble" | "bass" | "alto" | null (not found, or an
                       extra pentagrama: only the hands are read)
  time_sig    bool     a time signature (digits or C) in the context zone
  joined_by   str      how the system holds together: "brace", "system-line", "bars", "gap" (nothing joins it: by
                       the gaps of the page), "dotted" (a pentagrama joined by dotted or aligned bar lines), "single"
  flags       [str]    only when not empty: "no-bar-lines"; "context-error: <exception>" (the context zone failed:
                       it is 3 staff spaces wide, key null, clefs null, time_sig false)
  pentagramas [pentagrama]  top to bottom
  compases    [compas] left to right

pentagrama
  role        str      "upper" (mano derecha) | "lower" (mano izquierda) | "single" (a línea of one pentagrama) | "extra"
  extra       str      only for role "extra": "ossia" (partial width, or small above the hands) | "third" (below the
                       hands: Op. 2 pp. 9-11) | "other-instrument" (normal size above the hands: the voice of a song)
                       | "unknown"
  x           [x0, x1] left and right ends of the lines
  y_left      [5 floats]  y of the 5 lines (top to bottom) at x0
  y_right     [5 floats]  y of the 5 lines at x1
  space       float    its staff space, points
  small       true     only when printed smaller than the page's pentagramas
  curve       [[x, y_top, y_bottom], ...]  only when the lines bend more than 0.15 staff space from the straight line
                       between the ends: 9 points from x0 to x1 (the 5 lines are evenly spaced between top and bottom)

compas
  index       int      in the línea, from 1
  number      int | null   running index in the PDF, from 1
  box         box      x from the left bar line to the right one (their middles; the first compás starts at the
                       start of the línea, so it holds the context zone), y as the box of the línea
  left, right bar
  cont_prev   true     only when the compás began in the línea before (that one ended with no bar line)
  cont_next   true     only when the compás goes on in the next línea (this línea ends with no bar line)

bar
  x           float    middle of the bar line or of its group (double, final, repeat), at the middle of the línea
  kind        str      "start" (the system line at the start) | "none" (no line: an open start or end) | "normal" |
                       "double" (two thin, or thick + thin with no dots) | "final" (thin + thick, thick + thick, or
                       one thick) | "repeat-start" | "repeat-end" | "repeat-both"
  x0, x1      float    the left and right edges of the strokes of the group (dots are outside); not for "none"
  joined      true     only when drawn through the gap between the hands
```

Bar lines are shared: the right bar of compás `k` is the left bar of compás `k + 1`. A repeat-start bar line right
after the context zone (or with no note between the clef and it) is the left bar of compás 1: no compás holds only
the clef and armadura. The courtesy armadura, time signature or clef after the last bar line of a línea belongs to no
compás, and gives no `cont_next`.

Footnotes: a small pentagrama under the last system of the page that nothing joins to it (a written-out ornament,
"easier" versions), a small pentagrama far from every system, or a lone pentagrama under the two-hand systems that is
less than half as wide as they are, belongs to no línea and is not in the JSON.

Start and edges: the first bar is "start" only where a system line is printed. A scan cut at the left (no system
line, a dark band at the edge, a clef by the edge) gives "none", and the box starts where the lines start. On a page
in columns (an index of incipits) no compás has `cont_prev` or `cont_next`: each incipit stands alone.

## Limits (measured on the dev pages, `dataset/segments/dev-pages.csv`)

The numbers are in the report of task 1.3 to the orchestrator of plan 08. Known: dotted bar
lines inside a cadenza are not bar lines here; a pencil-annotated scan can lose bar lines; the context zone can stop
before the last alteración of a long armadura or before a time signature, and `key` is then short too; a clef
joined to a slur or notes in both hands, or cut by the edge of a scan, gives null clefs (the armadura can still be
read). `key`, `clefs` and `time_sig` were not yet measured on the check pages (the zone end was). Known in seg-4: a
pentagrama hidden under dense beams can stop short (Beethoven, sonatas p. 384 L1); a small two-hand incipit in an index
can be split; a bar line broken by a word in the gap with accidentals beside it is missed; the first or last five
lines of a hatched band can remain a línea; where the staff lines start left of the system line (an indented first
línea) the start is "none".
