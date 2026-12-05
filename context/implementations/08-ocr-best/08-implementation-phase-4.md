# 08. Phase 4: The OCR and the feedback loop (implementation notes)

Only AI agents read this file. Plan: [`08-plan.md`](08-plan.md), section 7. Wake-ups: [`08-handoffs.md`](08-handoffs.md), section 2b.
Orchestrator: Fable 5.2 (session `Fase 4`). Woken by W4a on 2026-11-30 (message of `Fase 3`; State `ready` checked in the file).

## 1. State

| Task | State | Who |
|---|---|---|
| 4.2 state of the art | done as W4a asks: five reports in [`phase-4/`](phase-4/), ranked in section 3 | 5 x Opus 5.5 with web search |
| 4.3 design | first draft, section 4. Final only after the error map on val (W4b) | orchestrator |
| 4.4 generator of synthetic crops | built and measured, section 6. Not yet done of 4.4: the pixel labels on real crops (the alignment, experiment e02) and the choice of a public set (DeepScoresV2), both after W4b | Opus 5.5 (G1, G3a, G3b), Sonnet 5.5 (G2, fixes, set maker) |
| first error map of the baseline on the pilot samples | done, section 5 | Sonnet 5.5 (run), 3 x Opus 5.5 (reading) |
| 4.1, 4.5 to 4.8 | wait for W4b | |

Files of the phase: `aitu-backend/ocr/aitu_ocr/synth/`, `aitu-backend/ocr/lab/synth/`, `aitu-backend/ocr/lab/experiments/`,
`aitu-backend/ocr/tests/test_synth_*.py`, `context/implementations/08-ocr-best/phase-4/`, this file. Run outputs:
`/mnt/ssd2/aimpromptu/ocr/runs/phase4/`, sets `/mnt/ssd2/aimpromptu/ocr/synth/`.

## 2. Decisions

1. **Every brief of the phase starts from one context file**, [`phase-4/brief-context.md`](phase-4/brief-context.md) (what we build, the measure,
   the baseline, the limits, the rules of a subagent), so that every subagent reads the same text.
2. **The baseline on the dataset of Phase 3 through the phase's own script.** `lab/ocrs/baseline07.py` read a crop's `pdf` as a file name and
   the dataset writes a `pdf_id` there: 60 of 60 crops unreadable. Request to Phase 2 in `08-handoffs.md` section 3 (2026-11-30); Phase 4 does
   not wait: `lab/experiments/e00_baseline_pilot/run.py` maps the ids through the inventory and measures with `--ocr folder`.
3. **A frozen copy of the pilot**: `/mnt/ssd2/aimpromptu/ocr/runs/phase4/pilot-snapshot/` (60 crops, 224 samples, 36 PDFs, 49 pages, no test
   PDF), because Phase 3 adds rows to `dataset/samples/` all the time. `--ocr truth` on it gives 1.000 on the three metrics (the proof of the tool).
4. **The generator** (all of [`phase-4/synth-spec.md`](phase-4/synth-spec.md)): the unit is a crop; first engine Verovio 6.4.1 through a new
   `.ann` -> MEI converter, run with `uv run --with verovio==6.4.1` (never in `pyproject.toml`; LGPL-3.0, a lab tool that never ships); the truth
   of an image is what was drawn; columns are onsets; the look and the damage come from numbers measured on the real crops of the PDFs outside
   test; a synthetic set is a dataset that `lab.bench` reads; pixel labels with the owner of each object in the annotation; automatic checks
   that are computed from the labels alone. The app's own engine is a second engine for later (only heads carry an owner today, signs by the
   app's rule, no clutter: `phase-4/scout-drawing.md`).
5. **No watcher loops.** A background shell loop that waited for the `DONE` file of the baseline was refused by the permission classifier; the
   orchestrator reads the state of a long job once, each time a subagent reports.

## 3. Task 4.2: the state of the art, ranked for our errors

Reports (each with its sources marked `read at the source`, `abstract only` or `search snippet only`): detectors
[`sota-1-detectors.md`](phase-4/sota-1-detectors.md), assembly [`sota-2-assembly.md`](phase-4/sota-2-assembly.md), end-to-end
[`sota-3-end-to-end.md`](phase-4/sota-3-end-to-end.md), tools and products [`sota-4-tools.md`](phase-4/sota-4-tools.md), training data
[`sota-5-training-data.md`](phase-4/sota-5-training-data.md); what the research already tried: [`scout-research.md`](phase-4/scout-research.md).
The numbers below are the agents' reading of the sources; none was measured here.

**Facts that decide the design.**

- Nobody reads the exact beam structure from the image. copisteria takes beam levels from the note types, homr (unreleased branch) keeps the main
  beam and derives the rest from durations, Audiveris splits a fused beam into two only and has open 2026 issues on lost and fused beams. No
  system reports beam counts on each side of a stem. Our format asks for exactly that, so this part is ours to build and nothing can be copied.
- All published learned assembly (notation graphs) is on handwritten music (MUSCIMA++); none on printed piano. The pairwise network is slow
  (about 25 minutes per page) and there is no licensed relation data for prints.
- End-to-end readers do not reach our level: no paper reports the share of fully right bars; from their error rates it would be about 35 to 55 %
  on synthetic pages and far less on real scans; SMT++ fine-tuned on about as much real data as our 3 000 crops still leaves 14 to 26 % symbol
  errors on real scans. The research measured the same (SMT 55 to 95 s per page with invalid kern, Zeus failed on 8 of 18 systems), and it
  dropped copisteria as a whole reader because a learned context overrides the print.
- Simple one-pass detectors stop at about 0.64 to 0.69 precision on real scans; a second yes or no decision per candidate against an explicit
  "nothing here" class reached 0.88 to 0.91 (copisteria's own search; on handwritten scans, so only a direction).
- Scan-like augmentation closes most of the gap between rendered and real pages: OLiMPiC 59.9 % -> 17.7 % symbol error on IMSLP scans; a
  DeepScoresV2 detector 36.0 -> 73.7 AP on real pages; blending real blank paper alone 36.0 -> 56.5, more than adversarial domain adaptation (48.9).
- The research's rules did not travel: 14 of its last 23 errors were kinds already fixed that came back in a new form, and synthetic-only
  training failed on key signatures until 780 real labels were added. So appearance must be learned, with real labels in the training.
- No dataset of real printed piano scans with symbol boxes exists (2024 to 2026), and no published method places note-level boxes on real scans
  automatically. DeepScoresV2 is CC BY 4.0 (rendered pages; whether each beam is its own object is not verified).
- Licenses: Ultralytics YOLO (and every model trained with it) is AGPL, DEIMv2 became non-commercial in 2026, ConvNeXt-V2 weights are CC BY-NC,
  Qwen2.5-VL-3B is non-commercial, homr's weights and Audiveris are AGPL. Permissive: RF-DETR and D-FINE (Apache), ConvNeXt v1 in timm (Apache),
  copisteria (Apache 2.0, code and weights; the user closed "use parts of copisteria" in research plan 02, so only its ideas are taken).
- The best product measured in November 2026 (PlayableNotes, 97.7 % of bars exact on 17 piano uploads, the vendor's own benchmark) reads through
  an LLM in 1 to 2 minutes; Soundslice 89.4 % on the same. So the level of a strong LLM is the level of the best product.

**Ranking of what to take.**

| # | Option | For which of our errors | Take |
|---|---|---|---|
| 1 | Our own dense detector of symbol centres with a second decision per candidate, distractors as trained classes (fingering digits, letters, rests, slurs, tuplet brackets, staccato, pedal) | fingering as a sign or a flag, "o" and "0" as heads, bracket as a beam, small signs that touch a head | build (idea of copisteria and of Audiveris's digit classes) |
| 2 | A classifier on the patch around each stem tip: líneas gruesas on the left 0-4, on the right 0-4, ganchos, "not a beam"; then a decoder per grupo that makes the counts agree along the beam | sub-grupos, short líneas gruesas, two beams that look like one, grupos exact (89 % in 07) | build; nothing to copy |
| 3 | A classifier per head: small or normal against the two head sizes of the page, filled / hollow / whole, puntillo, crossed stem; the staff place predicted by the detector | notas de adorno against normal notes, a redonda beside a chord, a note of one hand on the pentagrama of the other, ledger lines | build (ideas of Audiveris: two populations of head size, erase the sure heads before reading what touches them) |
| 4 | Training data: Verovio renders in several fonts, damage measured on the real prints, real blank paper, clutter drawn and labelled; pixel labels on the real crops by aligning the columns of the ground truth onto x (y is known from the staff place), kept only when the reading equals the truth; 2 or 3 rounds | every error that comes from a print the reader never saw | build (4.4) |
| 5 | Rules, in staff spaces, only where the format itself is a rule of geometry: columns by overlap, head to stem (at most two stems), sign and puntillo to head, clef and octava by x | columns, `=` heads | build |
| 6 | A small image-to-text reader of one compás (ConvNeXt v1 tiny + a 6 to 8 layer decoder, closed vocabulary of `.ann`, grammar-masked) as a second reader that scores the candidates of the pipeline | trinos, brackets, sub-grupos, a hand on the other pentagrama; not dense bars | later experiment of the loop, never the main reader |
| 7 | A general box detector (RF-DETR or D-FINE) fine-tuned on boxes per compás | the same as 1 | second choice if 1 fails |
| 8 | Audiveris as a second baseline (whole línea, cut by x, 3 to 5 days of work) | none; a reference number | not now |
| - | Not taken: an end-to-end reader of a línea or a page; kern or MusicXML as a target; a 2 to 8 B vision-language model; a notation graph network; beams from durations; any AGPL or non-commercial code or weights; an LLM at run time | | |

## 4. Task 4.3: first draft of the design

A draft: the error map of the baseline on val (task 4.1, after W4b) and the first experiments decide what stays. It keeps the lines of the
brief (pentagrama lines first; heads and their centres; the median size of the normal heads of the page; stems and their side; ledger lines; a
grupo detector that follows each línea gruesa; the centre of each alteración; compases in one batch on the GPU; the stitch) and changes one
thing against 07: what a symbol looks like is learned from many prints, and rules stay only where the format defines geometry.

1. **Input.** The crops of all the compases of a page at 24 px per staff space, with the staff lines of each pentagrama and the context line
   (clefs, armadura) from the segmenter. One batch per page.
2. **Network A, dense** (fully convolutional, a few million parameters, permissive parts only), on the crop at 12 to 16 px per staff space:
   centre maps at 4 px per cell for heads (filled, hollow, whole; normal, small), signs (five kinds; normal, small), puntillos, ganchos, clefs
   (also the small change clef), bar lines, tuplet digits, trino signs, octava text, and the distractor classes; masks for stems, líneas gruesas,
   ledger lines; at each head the offset of its centre and its place on the pentagrama.
3. **Network B, the second look** at 24 px per staff space, on a patch per candidate: head (yes or no, kind, small or normal given the two head
   sizes of the page, puntillo), stem tip (líneas gruesas left and right, ganchos, not a beam), sign (kind, yes or no).
4. **Assembly by rules** in staff spaces: head to stem (at most two stems per head), units, columns by the overlap rule of the format, the
   pentagrama of a head by its ledger lines and its predicted place, sign and puntillo to head, grupos by following the mask of each línea gruesa
   between stem tips, with the counts of network B made consistent along the grupo (joined = the smaller of right and next left).
5. **Marks**: clefs and clef changes by x, armadura, bar line kinds, octava lines with their ends, trinos and wavy lines, tuplet numbers.
6. **The writer** gives an annotation that the validator accepts, with `@x` on every unit (the metrics ignore it; the stitch and the drawing use it).
7. **Second reader** (option 6 of the ranking), only if the loop shows that the pipeline's errors are of the kinds it can see.

**After the first error map (section 5):** the first variant of network A is the pair of networks of 07 (`symnet-a4`, `symnet-a6`), read on the
crop instead of the page; networks B and the marks come first, because that is where the errors are. Experiment e00b measures the 07 maps cut
by the segmenter's boxes, which removes the cut error and gives the true starting point.

**Training.** Synthetic crops of the generator first; then the real crops of train with pixel labels placed by the alignment (ranking, option 4);
about half of each batch real once enough crops are accepted. The test split is never read.

**Speed.** Network A on 40 crops of about 400 x 470 px and network B on about 1 500 small patches are far inside 2 s on the GPU (an estimate, to
measure in 4.7); the CPU time decides the size of network A.

**First experiments of the loop** (each a folder of `lab/experiments/`, a line in `log.md`):

| # | Hypothesis | Measure |
|---|---|---|
| e00b | The 07 reader read on the segmenter's crop (or its page reading cut by the segmenter's box, not by its own bar lines) loses the cut errors | the three metrics on val against `baseline07` |
| e01 | A head-centre network trained on damaged synthetic crops finds the heads of real crops; clean synthetic crops do not | head recall and precision on the real train crops through the alignment; `accuracy (notas)` on val against the baseline |
| e02 | The alignment of the ground truth's columns onto x places labels on most real crops | the share of train crops accepted (reading equal to the truth); head centres checked by eye on 30 crops |
| e03 | The stem tip classifier reads sub-grupos and short líneas gruesas | the grupos sections of the benchmark on val |
| e04 | The head classifier separates small from normal heads on every print | section `adorno` on val |
| e05 | Distractor classes remove the false heads and signs | section `ruido` on val; extra items per sample |

## 5. The baseline on the pilot samples (first error map)

**Run** (done 2026-11-30 03:30): `lab/experiments/e00_baseline_pilot/run.py` on the frozen pilot, CPU, 4 threads, 49 pages in about 65 minutes
(a page costs 45 to 95 s, and the first page of each PDF 7 to 137 s more for the staff size of the whole PDF, `pdf_space`, cached per PDF).
Readings `/mnt/ssd2/aimpromptu/ocr/runs/phase4/baseline07-pilot/ann/`; benchmark `/mnt/ssd2/aimpromptu/ocr/runs/baseline07-pilot/all/`
(`metrics.json`, `report.html` with the diff drawings: `http://192.168.0.112:8099/08/runs/baseline07-pilot/all/report.html`).

**Numbers** (60 crops, 224 samples, 33 prints, 1 321 items; not a val split, a first look): accuracy 0.464, accuracy (intra-muestra) 0.874,
accuracy (notas) 0.968. 1 crop unreadable, 2 readings invalid. By the diff, 29 of 60 crops are fully right (Opus 5.5 with zoom: 50 of 60).
By section, the worst intra-muestra: pentagramas-extra 0.385 (1 sample), puntos 0.729, grupos 0.762 (37 samples, notas 0.905), manos 0.774,
tresillos 0.799, armaduras 0.840, trinos 0.847, lineas-adicionales 0.865, claves 0.869, compases 0.870; the best: ruido 0.953, alteraciones
0.949, adorno 0.936, figuras 0.925.

**The error map** (three Opus 5.5 readers, 20 crops each, the categories of [`phase-4/error-map-categories.md`](phase-4/error-map-categories.md);
rows `/mnt/ssd2/aimpromptu/ocr/runs/phase4/error-map/rows-part-0?.jsonl`, 57 rows, 211 wrong items):

| Step | Wrong items | Crops | What the print shows |
|---|---|---|---|
| the cut of the reading to the crop (`staffs / crop-cut`) | 63 (59 count for notas) | 3 | a bar line that runs through beamed grupos, or that a word crosses, is missed, so the reading holds the neighbour compases |
| líneas gruesas (`beams`: members 20, short-beam 14, count 4) | 38 | 6 | zigzag grupos of semifusas joined and split wrongly; a short línea gruesa half a head wide, or tight under the main one, missed; one invented where a ledger line crosses the stem; two on staff lines read as three |
| limits of the adapter (the `~`, the kind of a bar line, the pentagrama extra, the notas de adorno that close a trino) | 27 | 13 | fields the 07 reader never gives |
| one crop with no reading | 17 | 1 | faint bar lines |
| figures (`figure-other`) | 14 | 2 | a hollow head with puntillo whose stem is on a grupo kept as a blanca, which breaks the grupo |
| stems (second stem 6, unit merged 5) | 11 | 3 | two voices a second apart that touch; a false second stem |
| tuplet numbers missed | 6 | 5 | an italic number on a slur, on a staff line, with a faint bracket, between the pentagramas |
| ganchos (count 4, false 1) | 5 | 5 | two small ganchos of a nota de adorno read as a slash; a slur across the ganchos; a fingering beside a small stem |
| columns split | 4 | 1 | follows from a merged unit |
| the rest (signs 2, armadura 3, octava ends 2, bar lines 2, clef 1, extra head 1, text as head 1, `gr`/`sm` 1) | 13 | | a hooked stroke after a bemol read as a second bemol; an arpeggio sign read as a bar line; an italic "6" read as a hollow head |
| doubt on the ground truth | 2 | 1 | `liszt__dances_for_piano_i__p0006__l4__c1`: the sostenido is centred on the Fa space, the truth gives it to the Mi (sent to `Fase 3`) |

**What it means for the design** (to confirm on val in task 4.1; the pilot holds no PDF of test, so Op. 2 is not in it, and each crop is short):

1. On these 33 prints the 07 reader finds the heads (notas 0.968, and 0.99 outside the cut errors and the grupos): heads, their place and
   their signs are not where most errors are. The first reason of the plan ("many errors on a new print") is not confirmed for heads by the pilot.
2. Two thirds of the wrong items outside the adapter's limits are structure after the heads: which compás a note belongs to (63), líneas
   gruesas (38), figures on a grupo (14), stems of two voices (11), tuplet numbers (6), ganchos (5).
3. The cut error disappears by construction in the new OCR: it reads the crop that the segmenter cut, it never finds the compás itself. The
   adapter's limits (27 items, 13 crops) are new outputs to build: the `~`, the kind of a bar line, the pentagrama extra, the notas de adorno
   after a trino.
4. So the draft of section 4 gets an order: network B on stem tips (líneas gruesas left and right, ganchos, not a beam) and the tuplet number
   are first; and the first variant of network A to measure is the two networks of 07 as they are (the project's own weights, no license
   question), before a new dense detector is trained. A new network A must beat them on val to enter.

## 6. The generator of synthetic crops (task 4.4)

Specification [`phase-4/synth-spec.md`](phase-4/synth-spec.md). Code `aitu-backend/ocr/aitu_ocr/synth/` (README there) and
`aitu-backend/ocr/lab/synth/` (README there); about 9 900 lines with the tests. Run with
`cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 uv run --with verovio==6.4.1 python ...`; tests `python -m pytest ocr/tests/test_synth_*.py -q`
(8 files, all pass; without Verovio they skip).

| Part | What it does | Measured |
|---|---|---|
| `mei.py`, `render.py`, `labels.py`, `classes.py`, `check.py`, `make()` (G1) | annotation -> MEI -> Verovio SVG (5 fonts, a `Look`) -> grey image at 24 px per staff space, cut like a real crop; labels in pixels with the owner of each object in the annotation; checks computed from the labels alone (place of every head, columns by overlap, líneas gruesas left and right of every stem tip counted on the geometry, signs, marks) | 83 real annotations x 5 fonts: 70 to 72 pass every check (85.5 % pass with 3 fonts or more); the checker catches 16 kinds of broken labels in its own tests; 0.02 s per image |
| `noise.py`, `measure_looks.py`, `looks.json`, `paper_patches.py` (G2, then G3a) | the look of 33 real prints measured on 360 crops (line, stem and beam thickness, edge ramp, jitter, specks, holes, gaps, skew, grey levels); the damage copies the measures of one real crop of a print; 1 093 real blank paper patches | pooled medians real against synthetic: line .147 / .146, stem .151 / .156, beam .569 / .583, ramp .042 / .040 (staff spaces); a classifier on the measures tells real from synthetic with 0.82 (trees) or 0.67 (logistic), from 0.99 before the tuning |
| `clutter.py`, `mutate.py`, `compose.py` (G3b) | 13 kinds of ink the format ignores (silencios, ligaduras, dynamics, hairpins, picados and accents, fingering, text, pedal, arpegio, calderón, time signature, tuplet bracket, parentheses), each labelled as clutter; 17 mutations of an annotation; a composer of made-up compases for 65 subsections | each clutter kind alone: 0 failed checks and the truth unchanged; mutations drawn 86 to 100 %; 60 of 65 recipes drawn 100 % |
| `lab/synth/make.py`, `gallery.py` (G3a) | a set in the layout of the dataset (the runner reads it), with `labels/`, `stats.json`; a page to look at a set | `--ocr truth` on a set: 1.000; labels on the ink after the damage: heads 100 %, stems 99.9 % |

**Choices made while building** (the reports of the agents; details in the two READMEs):

- Columns: every column of the annotation is an onset of its own, filled with invisible spaces; grupos are `beamSpan` with `breaksec`, printed
  numbers `tupletSpan`, so no container changes the time and any annotation keeps its column order.
- The truth as drawn differs from the input in one case only: a `~` at the start of a línea is dropped (listed in `Sample.changes`).
- Not drawable, refused by the checks: two grupos whose beams cross between the pentagramas; mixed or crowded beams that Verovio puts on one
  side; a cross-pentagrama grupo that starts below; a `=` head whose second stem has other puntillos; a grupo from the line before; `zz` with
  `zzend`; signs of very dense two-voice chords. These are cases the OCR must learn from real crops only.
- `Look` thickness fields are Verovio MEI units (half a staff space); Verovio caps staff lines at 0.15 staff spaces, so thicker lines are
  drawn by the damage (`ink` step, from the labels' staves). Verovio has no option for the distance between líneas gruesas (beams capped at
  0.62 staff spaces, real ones reach 0.69) and none for the head size.
- G2's first damage was wrong to the eye (round specks of puntillo size, broken lines on clean prints, lines too thin): the orchestrator saw
  it on two enlarged pairs, and G3a rebuilt it against 99 pairs of a real crop and the same annotation drawn.
- Prints that still look synthetic: musicians-library-beethoven (soft grey), peters-schumann (too soft), unknown-14 (too clean), ue-chopin.

- The set maker (`lab/synth/make.py`): `--neighbours 0.7` draws a real compás of the dataset before and after the crop (never in truth; the
  cut margin is then 1.5 to 3.5 staff spaces, not measured against the real crops yet); `--fonts` weights the fonts (Petaluma, a jazz
  handwriting font, at 0.5 against 3). Refused samples (about 11 %) are never written; the main reasons are the cases Verovio cannot draw.
- Check 8 of the specification (eyes): the orchestrator compared 6 images of the sets item by item with their annotation (real, mutated and
  composed sources, with clutter and neighbours) and found no difference. The check of 30 images by an Opus agent was not run (the user's word
  on Opus fan-outs, 2026-11-30): run it once, with one agent, on the first set that trains a network.
- `gallery.py set` does not replace the images of an earlier page of the same set name: delete the page's folder before making it again.

**Sets** (`/mnt/ssd2/aimpromptu/ocr/synth/`): `clean-a0` (200, no damage, the proof), `set-a0` (1 000, real annotations only),
`set-a1` (3 000: real, mutated and composed annotations, clutter 0.5, damage of 33 prints; 3 000 made of 3 380 tried in 218 s with 4 workers; fonts Leipzig 803, Bravura 790, Leland 767, Gootville 498, Petaluma 142; a piece of the compás before in 1 197 crops and of the compás after in 1 956; 7 796 samples over 86 subsections; `--ocr truth` 1.000; labels on the ink: heads 99.98 %, stems 99.97 % of 300 images). Gallery:
`http://192.168.0.112:8099/08/runs/phase4/synth-gallery/set-a1/index.html`.

## 7. Open points

- The pilot holds no val split; every number on it is a first look, not the measure of task 4.1. Op. 2 and the other test PDFs are in none of it.
- The alignment that places pixel labels on real crops is an idea with no measure yet (experiment e02). Without it, 4.4 is not done.
- The generator: 4 of 33 prints still look synthetic; no piece of a neighbour línea above or below the crop is drawn yet; the fonts that copy
  old plates (Eugene, Punzón, Sebastian; OFL by the report, not verified) are not in Verovio's wheel, and LilyPond is not installed; the
  spacing of the notes is Verovio's, wider and more even than the prints.
- The sources of annotations today are the 60 pilot ground truths; when the dataset of Phase 3 is frozen, the set maker reads train and val
  only (it already leaves out every PDF of `dataset/test-pdfs.csv`).
- The first experiment that tells whether the synthetic crops transfer (e01) needs the GPU: claim it with kb-compute and write the holder in
  `08-handoffs.md` section 4.
- Usage (the user, 2026-11-30 10:00): the weekly limit ran out at the end of the night and cut the first fix pass of the generator; after
  the reset, no hard Opus fan-outs. W4a used about 3.9 M subagent tokens (Opus about 3.0 M in 12 agents, Sonnet about 0.9 M in 7).
- Nothing of Phase 4 edits `aitu-backend/src`; the 07 reader stays as it is until Phase 5.

## 8. What W4b starts with

W4b ready on 2026-12-05. The session of W4a held too much context, so the whole phase starts in a new session from
[`08-phase4-prompt.md`](08-phase4-prompt.md), which also lists what Phase 3 changed after W4a (the format, the dataset, the runner).


1. Read section 5 again against the baseline of task 3.7 on val, then run the error map of 4.1 with the same categories
   (`phase-4/error-map-categories.md`; one Sonnet or Opus agent per 20 crops, rows added by a script).
2. Experiments e00b, e01 and e02 of section 4 first: they decide whether network A is the pair of 07 or a new one, and whether real crops get
   pixel labels.
3. Then the stem tip classifier (e03), the tuplet number, the head classifier (e04), the distractors (e05), each a line of `lab/experiments/log.md`.
