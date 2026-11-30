# 08 Phase 4: the generator of synthetic crops (specification)

Only AI agents read this file. Decided by the orchestrator of Phase 4 (2026-11-30) from [`scout-research.md`](scout-research.md) and
[`scout-drawing.md`](scout-drawing.md). Plan task 4.4. Every agent that works on the generator applies this text; a point that turns out wrong
goes back to the orchestrator in the report, it is not changed alone.

## 1. What it is for

The real ground truth is symbolic (annotations, no pixel coordinates). A network that finds symbols needs labels in pixels, and a network that
writes text needs many pairs. The generator takes an annotation (`.ann`, [`08-annotation-format.md`](../08-annotation-format.md)) and gives an
image that looks like a crop of a printed, scanned compás, the annotation of what was drawn, and the place in pixels of every drawn thing.

## 2. Decisions

1. **The unit is a crop, not a page**: one compás or a pack of 2 or 3, cut like the real crops (`aitu_ocr/segment/`, `crop()`): the same margin,
   so the image shows a piece of the compás before and after, and often a piece of the pentagramas of the línea above or below. The OCR reads crops.
2. **First engine: Verovio through MEI** (`uv run --with verovio==6.4.1`; never added to `pyproject.toml` or `uv.lock`; LGPL-3.0, a tool of the
   lab only, it never ships in the app). Reasons: five fonts (Leipzig, Bravura, Leland, Gootville, Petaluma, all SIL OFL), it draws the clutter
   that real pages hold and the OCR must ignore (rests, slurs, ties, dynamics, hairpins, fingering, text, pedal, arpeggio signs, fermatas, time
   signatures), and its SVG gives one group per element with its class and its MEI id, so every label has an owner. It needs a new converter
   `.ann` -> MEI. The research has an older converter and generator to read for code and ideas
   (`/home/david/Documents/projects/music/poc-aitu-research/src/aitu_research/omr/mei.py`, `.../omr/synth/`); copying code from it is allowed.
3. **Second engine, later: the app's engine** (`aitu_ocr/drawing.py`). It draws every field of an annotation today, but only noteheads carry an
   owner, it prints accidentals by the app's rule and it draws no clutter. It is not part of the first version.
4. **The truth of a synthetic image is what was drawn.** The annotation written beside the image must be equal to what the picture shows inside
   the bar lines of the crop, by the rules of the format (printed accidentals only, columns by the overlap of heads, the figure of a grupo). When
   the engine cannot draw something of the input annotation as the format means it, the generator either changes the annotation to what it drew
   or refuses the sample with a reason. It never writes a truth that the picture does not show.
5. **Columns.** Verovio aligns by time. The converter gives every column of the annotation its own onset and every part of one column the same
   onset, in the order of the annotation, with invisible spaces (`<space>`) or drawn rests where a pentagrama has no note. The automatic check of
   section 5 measures on the SVG that heads of one column overlap sideways and heads of different columns do not, by the rule of format section 4.
6. **The look comes from the real prints.** Staff line, stem and beam thickness, beam slant, head size, spacing and the scan damage are drawn at
   random from ranges measured on real crops of the PDFs that are not in the test split (`lab/synth/looks.json`), not from guesses.
7. **A synthetic set is a dataset** in the layout that `aitu_ocr.dataset.load` and `lab.bench` read (`crops.jsonl`, `samples.jsonl`,
   `ann/<id>.ann`, images in a folder, `synthetic: true`), plus `labels/<id>.json`. So any OCR can be measured on a synthetic set with the runner.
8. **Sources of annotations**, in this order of building: (a) the accepted ground truths of the dataset, train and val only, never a PDF of
   `dataset/test-pdfs.csv`; (b) valid mutations of them (moved on the pentagrama, another clef or armadura, signs added or removed, figures and
   puntillos changed, `gr` and `sm` switched); (c) a composer of made-up compases, one recipe per subsection of `dataset/ontology.yaml`.
   Public scores as a source (kern or MusicXML drawn by Verovio and read back into `.ann`) are a later experiment, not this version.

## 3. Files and owners

| Path | What | Owner |
|---|---|---|
| `aitu-backend/ocr/aitu_ocr/synth/mei.py` | annotation (+ context line, + neighbours, + clutter plan) -> MEI | agent G1 |
| `aitu-backend/ocr/aitu_ocr/synth/render.py` | MEI -> SVG (Verovio, font and look options) -> grey image at a given px per staff space; the crop cut | agent G1 |
| `aitu-backend/ocr/aitu_ocr/synth/labels.py`, `classes.py` | SVG -> the objects of section 4, each with its owner in the annotation | agent G1 |
| `aitu-backend/ocr/aitu_ocr/synth/check.py` | the automatic checks of section 5 | agent G1 |
| `aitu-backend/ocr/aitu_ocr/synth/noise.py` | the scan damage on image and labels | agent G2 |
| `aitu-backend/ocr/lab/synth/measure_looks.py`, `looks.json` | the look of the real prints, measured | agent G2 |
| `aitu-backend/ocr/aitu_ocr/synth/clutter.py`, `mutate.py`, `compose.py`; `lab/synth/make.py`, `gallery.py` | clutter, mutations, composer, the command that makes a set, a page to look at it | agent G3, after G1 |
| `aitu-backend/ocr/tests/test_synth_*.py` | tests; a test that needs Verovio starts with `pytest.importorskip("verovio")` | each agent, its own files |
| `/mnt/ssd2/aimpromptu/ocr/synth/<set>/` | the sets (images are not in git) | |

`aitu_ocr/synth/__init__.py` and `README.md` belong to G1. Nobody edits a file outside this table (the annotation package, the segmenter, the
drawing, the metrics, the runner and `aitu-backend/src` belong to other phases).

## 4. The labels of one image (`labels/<id>.json`)

```json
{"id": "...", "engine": "verovio", "font": "Leland", "px_per_space": 24.0, "size": [w, h],
 "look": {"staff_line": 0.11, "stem": 0.10, "...": 0}, "noise": {"...": 0}, "seed": 123,
 "staves": [{"name": "U", "small": false, "lines": [y1, y2, y3, y4, y5], "x0": 0, "x1": 640, "in_truth": true}],
 "objects": [{"cls": "head_filled", "box": [x0, y0, x1, y1], "c": [x, y], "small": false,
              "ann": {"line": 5, "part": "U", "unit": 0, "head": 1}, "in_truth": true}]}
```

- Pixels of the final image (after the cut and after the noise). `c` is the centre. `ann` says which item of the annotation the object belongs
  to: the number of the line in the `.ann` file, the pentagrama, the unit in that part, the head in that unit; a mark has only `line`.
  An object of a neighbour compás or of a neighbour línea, and every piece of clutter, has `"ann": null` and `"in_truth": false`.
- Classes (`classes.py`, one fixed list): `head_filled`, `head_hollow`, `head_whole`; `stem` (with `tip`: the end away from the heads, and `dir`);
  `beam` (one object per línea gruesa piece, with `poly`, `grupo`, `level`, and the units it touches); `flag` (with `count`); `accid_sharp`,
  `accid_flat`, `accid_natural`, `accid_dsharp`, `accid_dflat` (with `role`: `note`, `key`, `trill`); `dot`; `clef_treble`, `clef_bass`,
  `clef_alto` (with `change`: true for a small change clef); `barline` (with `kind`); `ledger`; `tuplet_num`; `trill_tr`, `trill_wavy`;
  `octava_text`, `octava_line`; and the clutter classes `rest`, `slur`, `tie`, `dynamic`, `hairpin`, `staccato`, `accent`, `fingering`, `text`,
  `pedal`, `arpeggio`, `fermata`, `timesig`, `tuplet_bracket`, `brace`. `small` is true for the heads, stems, flags, beams and signs of `gr`,
  `gr/` and `sm` notes and of a small pentagrama.

## 5. Checks (the proof of the tool)

Automatic, on every image, from the SVG and the labels (a failure refuses the sample and counts its reason):

1. The heads in truth are the heads of the annotation, one to one, each on the pentagrama and the place (line or space) that the annotation and
   the clef in force give (place computed from the staff lines of the labels, tolerance a quarter of a staff space).
2. Columns: heads of one column overlap sideways by more than half the width of the narrower head (heads a second apart on one stem count as
   one column); heads of two columns next to each other overlap by half or less. Left to right order as in the annotation.
3. Every unit on a grupo has a stem that ends on a beam object; at each stem the count of líneas gruesas on its left and on its right is the
   count of the annotation (short form resolved with `aitu_ocr.annotation`).
4. The printed signs, puntillos, flags, clefs, armaduras, bar lines and their kind, octava marks, trino signs and tuplet numbers of the
   annotation each have their object, and no object in truth is without an item.
5. No clutter object in truth; no head-like clutter (a letter "o", a "0") labelled as a head.

On the set: (6) the share of the dataset's accepted annotations that the generator draws and passes; the refused ones listed by reason.
(7) The runner on a clean synthetic set (no noise, no clutter) with `--ocr truth` gives 1.000 on the three metrics.
(8) Eyes: an Opus 5.5 agent compares 30 images with their annotation text, item by item, enlarged; and the orchestrator looks at 6 pairs of a
synthetic image beside a real crop of the same annotation.

## 6. Limits

CPU only, cores 16-31 (`taskset -c 16-31`), at most 4 threads per agent. No commit. No edit outside section 3. Nothing from the PDFs of
`aitu-backend/ocr/dataset/test-pdfs.csv`. The dataset folder `aitu-backend/ocr/dataset/samples/` is being written by Phase 3: read it, never
write it; for a stable input use the frozen copy `/mnt/ssd2/aimpromptu/ocr/runs/phase4/pilot-snapshot/` (60 crops with their ground truth).
