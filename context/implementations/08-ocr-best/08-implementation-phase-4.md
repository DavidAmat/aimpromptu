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

## 9. W4b (from 2026-12-05, orchestrator Opus 5.5, session from `08-phase4-prompt.md`)

Rules of the user for W4b (2026-12-05): DeepSeek V4.1 Flash through Cursor for mechanical code, Sonnet 5.5 for harder code and narrow
readings, Haiku 5.5 for runs, Opus 5.5 only as a point auditor (one at a time); the user hears from the phase if the loop is blocked. Every
number of the phase is measured with the runner settings of the baseline: rejected samples of crops with a truth counted (41 in val),
`compare.SCORE_RESTS = False`.

### 9.1 Start

- `phase-4/brief-context.md` sections 2, 3, 5 updated (dataset frozen, baseline on val, the mixed reader as the one LLM experiment).
- `phase-4/error-map-categories.md`: `head-double`, `three-staff`, `rests` added (format of Phase 3, round 3).
- Task 4.1 started: 157 of the 243 val crops with a truth are not fully right; 8 Sonnet 5.5 readers, about 20 crops each
  (`/mnt/ssd2/aimpromptu/ocr/runs/phase4/error-map-val/crops-part-0?.jsonl`, brief `phase-4/brief-error-map-val.md`).
- e00b (plug-in `lab/ocrs/baseline07_segcut.py`, Sonnet 5.5) and the vision check of GPT-6.2 Sol low through Cursor (Sonnet 5.5, at most
  10 calls) started at the same time.

### 9.2 e00b: the 07 reader cut by the segmenter

`lab/ocrs/baseline07_segcut.py` (Sonnet 5.5): the page reading of 07 (same cache), with the x range and the `bar` marks of the crop taken from
the segmenter's JSON. Proof: 224 of the 239 crops read give text identical to `baseline07`. On val: **0.345 / 0.789 / 0.915** (baseline
0.329 / 0.786 / 0.910), 15 crops change, 3 become fully right (brahms works_2 p139 l4 c1-2 lost 17 neighbour lines), 1 becomes wrong: a
cancelling armadura at the right edge of the crop is now inside the range (the truth leaves it out; armaduras intra -0.6). So on val the cut
error is small (the pilot's 63 of 211 items came from 3 crops). e00b is the starting point of the loop (`lab/experiments/log.md`). The
runner needs `--dataset ocr/dataset/samples` when run from `aitu-backend`.

### 9.3 The vision check of GPT-6.2 Sol (mixed reader)

`gpt-6.2-sol-low` through the `cursor-agent` CLI **sees the pixels** (unlike DeepSeek and Grok in Phase 3): 9 of 9 pitches right on the first
3 upper columns of 3 val crops, clefs, key and beamed grupo right; one full annotation (beethoven piano_compositions_ii p0189 l6 c1, an easy
crop) agrees with the truth (checked by the orchestrator with `gold.py diff`). 12 to 18 s per call, about 330 to 480 output tokens, 30 000 to
95 000 cached input tokens (the CLI's own context). The stream-json log looks as in Phase 3 (a `dataBlobId`), so right pitches are the proof,
not the log. The Cursor SDK (`@cursor/sdk` 1.5.5, images as attachments) needs `CURSOR_API_KEY`, which is not set: not used; the CLI is
enough. Pool of the model: unknown. Note: `aitu-backend/ocr/lab/pilot/cursor-vision-gpt62.md`. 5 calls used.
First try of the mixed reader (20 random val crops, seed 20261205; hints from e00b, and a no-hint control): started, `lab/mixed/`.

### 9.4 Task 4.1: the error map of the baseline on val

8 Sonnet 5.5 readers (about 20 crops each, about 0.9 M subagent tokens in all), brief `phase-4/brief-error-map-val.md`; rows
`/mnt/ssd2/aimpromptu/ocr/runs/phase4/error-map-val/rows-part-0?.jsonl`, added by `lab/experiments/e41_error_map/aggregate.py`.
370 rows on 156 of the 157 val crops that are not fully right (schumman piano_works_3 p0106 l4 c1 got no row), 1 591 wrong items
(n_items are the readers' estimates; some big rows overlap), 168 rows `sure: false`.

| Step | Items | Crops | Main kinds (items / crops) |
|---|---|---|---|
| beams | 370 | 41 | count 156 / 19, members 96 / 15, cross 81 / 3, sub-grupo 26 / 3, short-beam 9 / 3 |
| size | 237 | 15 | normal-as-small 183 / 8 (a whole run of normal notes read `sm` or `gr`), gr-sm-mixed 51 / 7 |
| other (unreadable) | 187 | 4 | no reading for the crop |
| heads | 132 | 30 | head-missed 94 / 22, head-place 22 / 5, head-extra 14 / 7 |
| tuplets | 107 | 24 | number-extra 68 / 8 (fingering read as a number), number-missed 36 / 15 |
| adapter | 96 | 49 | the `~` and the kind of a bar line (never written by 07), the small `X`/`Y` of two Liszt crops |
| extra-staff | 89 | 8 | three-staff 89 / 8 (a pentagrama of a three-pentagrama línea lost or its grupos broken) |
| stems | 76 | 11 | unit-split 42 / 4, second-stem 27 / 5 |
| staffs | 66 | 4 | crop-cut 35 / 2, staff-missed 31 / 2 |
| signs | 43 | 19 | sign-missed 34 / 15 |
| columns | 41 | 14 | column-merged 26 / 8, column-split 12 / 5 |
| clefs | 27 | 23 | clef-missed 25 / 18 |
| dots, trinos, flags, head-kind, octavas, figures, keys, bars, rests, text | 106 | | |
| truth (doubt) | 12 | 10 | sent to the audit |

**Against the pilot** (section 5): the structure after the heads is still where most items are (beams, size of whole runs, tuplet numbers,
stems: about 790 of 1 400 items outside unreadable crops), but the full val is harder in three ways the pilot did not show: whole runs of
normal notes read as small (8 crops, 183 items), three-pentagrama líneas (8 crops, 89 items), and missed heads in dense chords (22 crops).
The cut error is small on val (2 crops; e00b, section 9.2). The adapter's limits (the `~`, the bar kinds) touch the most crops (49 of 157):
an OCR that writes them gains those crops' accuracy at once. The Opus audit of 20 rows and of the 11 truth doubts: below.

### 9.5 e00c: bar kinds from the segmenter

The error map shows 32 val crops (91 samples, 13 points of accuracy) wrong ONLY by the adapter's limits: the `~` (32 rows) and the kind of a
bar line (22 rows). The segmenter of Phase 1 already gives each bar line its kind (`bars.py`), so `baseline07_segcut` writes it (option
`bar_kinds`, DeepSeek V4.1 Flash through `cursor-agent`, one prompt; proof: off gives e00b to every byte). On val **0.381 / 0.794 / 0.915**;
compases intra 0.781 -> 0.842. Keep rule tool: `lab/experiments/compare_runs.py <before> <after>`. Next cheap gain: the `~` (tie in from the
compás before), which needs a detector of the arc that crosses the left bar line.

### 9.6 The mixed reader, first try (20 random val crops, seed 20261205)

`lab/mixed/` (Sonnet 5.5): `hints.py` draws the e00b findings on the crop at 2x (numbered head boxes by size and filled/hollow, a tick for
the stem side, a line joining the heads of a beam, bar lines) plus a hint text, `prompt.md`, `run.py` (one `cursor-agent` call per crop,
GPT-6.2 Sol low, 3 at once; `--no-hints` = clean crop and línea image only). The 07 page record has no boxes of stems, beams or signs, no
ties and no bar kinds, and a head it missed is not drawn. 41 calls, none failed; with hints 17.8 s and about 570 output tokens per call
(73 000 cached input), without hints 22.2 s.

| 20 crops, 60 samples | accuracy | intra-muestra | notas | crops fully right |
|---|---|---|---|---|
| e00b (bar kinds off) | 0.083 | 0.588 | 0.956 | 3 |
| mixed, hints | 0.383 | 0.778 | 0.969 | 9 |
| GPT-6.2 Sol, no hints | 0.250 | 0.405 | 0.313 | 7 (5 answers do not parse: a `tr` line alone) |

These 20 crops are harder than val on average (e00b 0.083 here, 0.345 on val). On the 15 crops where both answers parse, hints and no
hints are about equal (7 crops fully right each; hints better on 6, worse on 2): **most of the gain is the LLM reading the crop, not the
hints**. One crop got worse with hints (beethoven sonatas_32 p0148 l4 c7: the model followed the OCR's wrong reading). Next for this
reader: check every answer with the parser and send the error back once (the 5 unreadable answers); then a full val run, after the user
gives the Cursor percentage.

### 9.7 The audit of the error map (Opus 5.5, one agent) and 5 truths fixed

- **20 random rows** (`audit-rows.jsonl`, result `audit-result.jsonl` in the error-map folder): 20 of 20 real errors; step and kind right
  18 of 20 (an "o" of "poco a poco" read as a head was filed as a flag; notas de adorno closing a trino filed as a cut); cause right 9,
  partly 10, wrong 1; n_items right 19 of 20. So the Sonnet rows are good enough to **count by step and kind**; the cause is only a hint.
  They fail most on ink that is not a note (text, fingering) and on small details.
- **11 truth doubts**: 6 truths wrong by the auditor, 3 right, 2 cannot tell (schumman p0131 l1 c1: a bracket "4" over a beamed pair, a
  silencio and a corchea; schumman p0175 l3 c3-4: a normal head beside a small cue head of the same note, which the format does not
  settle). Fixed by the orchestrator (validator ok): liszt rhapsodies p0081 l1 c1 (6 sostenidos, not 5), chopin nocturnes p0023 l2 c2 (the
  "5" is fingering: no `t` tag), debussy p0354 l1 c1 (two heads of 57 % overlap are one column), liszt rhapsodies_ii p0057 l1 c1-2 (`X` is
  the small bass pentagrama: `ctx X=bass,small ...`), liszt rhapsodies p0078 l2 c1 (the number is 5, not 6; the validator warns 5 over 6
  units, kept as the print shows). Not fixed: debussy p0195 l3 c1 (the auditor's one-column fix puts two stems of one grupo in one column,
  which the validator refuses; the truth keeps two columns).
- All runs measured again with the fixed truths (experiment log, row `truths`): **the reference of the loop is now e00c-val-w4b,
  0.396 / 0.795 / 0.916**.

### 9.8 The generator in today's format (task 4.4, Sonnet 5.5)

Now drawn: columns of silencios (`rest`, labelled in truth, clutter rests kept off them, a new `rest` check), three pentagramas of one
size (a composer recipe and a `third_staff` mutation), a nota de adorno over a note of the other pentagrama (as a cue note; `gr/` there is
refused), a key change at the start of a crop, no `t` tag over notes with no línea gruesa (the bracket is clutter). Not drawn (truth only):
the same note printed twice, nota colgando, measured small heads. 591 synth and annotation tests pass (25 new). On 20 real train truths with
the new cases, 10 pass with 2 fonts, 8 fail a check (mostly dense Debussy beams, not the new cases), 2 refused (`gr/`). Check set
`/mnt/ssd2/aimpromptu/ocr/synth/set-a2-check/` (300 of 323): `--ocr truth` 1.000, also with `SCORE_RESTS = True`. Only 3 train truths hold a
`rest` line (truths read before round 3 have none).

### 9.9 e00d: the `~` by an image rule (dropped)

`lab/ocrs/_ties.py` (Sonnet 5.5): the first-column heads of each pentagrama, staff lines removed, bar lines bridged, a thin flat stroke
that ends near the head and comes from the left. The 07 page record keeps no curves (pages read with `ties=False`). On 27 train crops:
loose precision 0.59 / recall 0.58, strict 0.79 / 0.24. On val both lose against e00c (0.302 and 0.361 accuracy, against 0.396), because a
slur that ends on a head is drawn like a tie and the false `~` cost more than the right ones gain. Dropped; the option `ties` stays 0. The
`~` goes to a learned classifier (a patch at the left of each first-column head) or to the mixed reader.

### 9.10 e01: the head network on synthetic crops

`lab/train/heads/` (Sonnet 5.5): HeadNet, 2.58 M parameters, grey crop at 12 px per staff space, stride-4 heatmaps of 6 head classes
(filled, hollow, whole x normal, small) and a centre offset; own PyTorch code (no third-party weights). Sets from the train truths only
(new option `make.py --only-split train`) plus composed and mutated annotations: `set-e01-damaged` 12 000 (A), `set-e01-clean` 4 000 (B).
15 000 steps at batch 24, 12 min each on the GPU, 1.6 GB. Weights `/mnt/ssd2/aimpromptu/ocr/models/e01/{A,B}/last.pt`.

Measure on real val (243 crops, 5 405 truth heads): the multiset of (pentagrama, place) per crop against the truth, the place from the
segmenter's staff lines. A: P 0.954 R 0.962 F1 0.958, small 0.951, kind 0.998. B: F1 0.953. e00c (the 07 heads): P 0.995 R 0.925 F1 0.959.
Held-out synthetic: A P 0.994 R 1.000. So **synthetic crops transfer** to real scans for heads (recall above 07); the clean set is almost as
good, so the damage is not what makes it transfer here. A loses precision on heads of the neighbour línea or an ossia (no y filter yet),
and reads normal runs as small (264 against 11): real labels of size are needed (e02). GPU claimed 15:46 to 16:22 UTC and released.

### 9.11 e02 and e01b: pixel labels on real crops, and the head network fine-tuned on them

- **y filter** (`lab/train/heads/eval.py`): a head counts only inside its own pentagramas plus 6 staff spaces, stopping halfway to any
  other pentagrama of the page. A on val: P 0.967, R 0.968, **F1 0.968** (e00c 0.959).
- **e02** (`lab/train/align/`): A's heads grouped into columns by x overlap, aligned to the truth's columns by a DP on order that matches
  (pentagrama, place); a crop is accepted when every truth head has exactly one detection and none is left over. **Train: 785 of 1 020
  crops (77 %), 14 919 heads**; val 171 of 243 (70 %, not used for training). Failures: place 88, missing and extra 86, extra 35, missing
  25. The class and size of each label come from the truth (A disagreed on 473 sizes, all normal read as small). Boxes are estimated from
  the staff space (the network gives centres). Labels `/mnt/ssd2/aimpromptu/ocr/runs/phase4/e02/labels/`. 10 drawn crops checked by the
  agent and 1 by the orchestrator (mozart concerto 9 p0008 l5 c1-2): no wrong label. So **4.4 has its real labels for heads**; the same
  alignment can carry stems, beams and signs once a network finds them.
- **e01b** (B1: A fine-tuned 6 000 steps, half real, half synthetic, 3 min on the GPU): F1 0.968 (same), small acc 0.952 -> 0.962,
  normal-as-small 264 -> 166, small-as-normal 7 -> 47. The look of one head does not decide its size: the format judges it against the
  normal heads of the línea (0.75 of their width or less). Next for size: two populations of head width per línea (measured on the image
  at the detected centres), not a per-head class. GPU claimed 16:30 to 16:34 UTC and released.

### 9.12 The mixed reader on all of val (try 2)

Hints from e00c (with bar kinds), a parser check and one repair call (1 of 243 answers with hints needed it, 15 without), the stray `tr`
line named in the prompt. 502 GPT-6.2 Sol calls; no quota error (the user: the "Other models" pool was at 50 % before, use the rest).

| val, 695 samples | accuracy | intra-muestra | notas | crops fully right |
|---|---|---|---|---|
| e00c (OCR alone) | 0.396 | 0.795 | 0.916 | 98 |
| mixed, hints from e00c | **0.624** | **0.907** | **0.965** | 151 |
| GPT-6.2 Sol, no hints | 0.476 | 0.847 | 0.926 | 120 |

Every section goes up with hints (pentagramas-extra +20.5, densidad +20.0, octavas +18.2, tresillos +17.3 intra; manos +1.6 the least);
112 crops better and 17 worse than e00c. Hints beat no hints in every section (+15 points of accuracy): **the hints carry a real part of
the gain**, so better networks give a better mixed reader. 16 s and about 485 output tokens per call (62 000 to 71 000 cached input
tokens). Runs `mixed-try2-hints-val`, `mixed-try2-nohints-val`; answers `/mnt/ssd2/aimpromptu/ocr/runs/phase4/mixed/try2/`.

### 9.13 Task 4.3: the design (decided 2026-12-05 from 4.1, e00b to e02 and the mixed reader)

1. **Two layers.** Layer 1 is the programmatic OCR (networks + rules) that writes a full annotation and its findings in pixels. Layer 2
   is the mixed reader: the crop with layer 1's findings drawn on it, read by a vision LLM that writes the final annotation. Layer 1 alone is
   the reader when no LLM call is allowed (offline, or the user's choice), and the hints of layer 2.
2. **Layer 1 today** is e00c (the 07 reader cut by the segmenter, bar kinds from the segmenter). It is replaced part by part by networks
   trained on synthetic crops plus real labels from the alignment of e02, each part kept only when the benchmark says so: heads first
   (B1 already finds more heads than 07, F1 0.968 against 0.959), then size by the head widths of the línea (e04), the stem tips and
   líneas gruesas (the biggest error: 370 items in 41 crops), tuplet numbers against fingering, the third pentagrama. Each part also gives
   the drawing of the hints what the 07 record lacks (boxes of stems, beams and signs, ties).
3. **Layer 2** is measured like any OCR (`folder` plug-in over its answers). Its loop: the prompt, the drawing of the hints, a second
   reading where the two disagree.
4. Rules stay only where the format is geometry (columns, the cut by the segmenter, bar kinds).
5. Speed: layer 1 within 2 s per page on the GPU (task 4.7); layer 2 is about 16 s per call, so a page of about 20 crops is about 1.5 min
   with 3 calls at once. The user decided (2026-12-05): layer 2 may run in the app, with layer 1 as its fallback (plan section 3).

### 9.14 e04: size by the head widths of the línea (layer 1)

`lab/ocrs/_size.py`: each head's width measured on the page image (ink runs at least 0.35 staff spaces tall around the centre; hollow heads
filled first; seconds skipped), 2-means per system, the normal width = the median of the bigger group; ratio <= 0.75 small, >= 0.85
normal, between: the reader's choice. On val 0.396 / 0.796 / 0.916 (e00c 0.396 / 0.795 / 0.916): 8 crops change, their wrong size heads
go from 201 to 131, but no crop becomes fully right. Kept (option on for the best layer 1, `e04-size-val`), with a gain below 0.5 points.
The rest of the size error is in crops with other errors too (grupos, extra heads), so layer 1 alone does not show it in accuracy.

### 9.15 e05: the dense network (stems, beams, signs, digits)

`lab/train/dense/` (Sonnet 5.5): DenseNet 2.88 M parameters = the B1 trunk and heads + a 38-channel branch at stride 4 (stem, beam and
clutter masks; stem-tip heatmap with left and right beam counts 0-4 and gancho count 0-4; 10 sign heatmaps (5 kinds x normal, small);
puntillo; tuplet digit; fingering digit; offsets and sizes). Beam counts at a tip are taken from the synthetic beam polygons. 20 000 steps,
batch 16, 593 s on the GPU, 1.3 GB (claim 16:44 to 16:56 UTC, released). Weights `/mnt/ssd2/aimpromptu/ocr/models/e05/D1/last.pt`.

- Synthetic held-out (300): F1 0.99 on heads, stem tips, sostenido, bemol, becuadro, puntillo, digits; tip counts right 99.6 %.
- Real val: heads F1 0.968 (as B1). On the 180 crops the alignment accepts: 94.5 % of the truth's stem units get a tip; beam counts right
  on both sides for 0.867 of grupo units, every count right in 67 of 151 crops with a grupo; ganchos 0.962; a tuplet digit near each of
  the 22 tagged grupos, but also in 46 of 223 crops with no `t` (fingering still taken for a number).
- The orchestrator looked at chopin waltzes p0087 l3 c1 drawn: heads, stems, beam with 1|1 counts and signs right; the bar line on the
  right taken as a stem tip; one false small head on a chord.
- So the synthetic data teaches the objects well, and real crops lose about 10 points on beam counts. For now e05 feeds the hints of the
  mixed reader (boxes of stems, beams with counts, signs, puntillos, tuplet digits): the next round of layer 2.

### 9.16 Where the mixed reader still fails, and m3 (medium reasoning)

`lab/mixed/diff_kinds.py` over val: try 2 has 842 wrong items in 92 crops (e00c: 1 806 in 145). **65 % of them were wrong the same way in
the hints** (the model followed them), 35 % are the model's own, mostly extra heads (112 of its 291). Top kinds (try 2 / e00c): head in the
wrong grupo 244 / 763 (180 from the hints), size gr/sm 233 / 273 (170 from the hints), extra head 142 / 55 (112 new), missing head 81 /
263, figure 34 / 182, sign 26 / 50, tie 18 / 55. So better hints (grupos, size) are the first lever of layer 2.
m3 (`gpt-6.2-sol-medium`, the rest unchanged): 0.655 / 0.917 / 0.974, but claves -1.0 (60 samples) and pentagramas-extra -2.2 (8 samples):
dropped by the rule of task 4.5; 1.5x the time per call.

### 9.17 m4 (hints from e05, dropped), and the next two rounds

m4 (Sol low; hint text from e04, drawing from e05 with beam counts at the tips, a "check here" list where e04 and e05 disagree):
0.624 / 0.902 / 0.974, dropped (8 sections down; head in the wrong grupo 244 -> 342, figure 34 -> 85). e05's real beam counts (0.867)
are worse than 07's grupos, and the model follows them; fingering drawn as "tuplet" (liszt rhapsodies_ii p0048). Notas went up (0.974):
e05's heads help where 07 missed heads. Since try 2, two rounds in a row are dropped (m3, m4). Next, at the same time:
- **m5**: two readings (try 2 low, m3 medium, both on disk) and a Sol medium judge only where they disagree.
- **e05b**: D1 fine-tuned on real beam counts and real tuplet/fingering digits (truth units mapped to D1's tips through the e02
  alignment), so that the hints of a later round carry better counts.

### 9.18 m5 (two readings and a judge, dropped): the loop is near its stop

m5: try 2 and m3 agree on 194 crops (144 fully right, 74 %), 49 judged by Sol medium (23.6 s per call): 0.640 / 0.913 / 0.969, below m3
alone, and down in octavas (-2.5, 27 samples) and pentagramas-extra (-2.4, 8 samples): dropped. Since try 2, three rounds in a row (m3, m4,
m5) kept nothing, and layer 1's last round (e04) gained 0.1. By plan task 4.8 the loop is at its stop. The orchestrator checked whether the
rule is blocked only by tiny sections: with sections of fewer than 20 samples left out, m3 still drops (claves -1.0, 60 samples) and m5
still drops (octavas, 27): the rule stays as written. The user was told (the prompt's rule: tell the user when the metrics stop going up).

### 9.19 e05b: real beam counts and digits (D2), and the pause of 2026-12-05

D2 (D1 fine-tuned on 9 504 real tips with the truth's counts and 1 905 real digits; weights `/mnt/ssd2/aimpromptu/ocr/models/e05b/D2/last.pt`,
dets `/mnt/ssd2/aimpromptu/ocr/runs/phase4/e05b/dets-val/`): grupo counts right on both sides 0.867 -> 0.890, crops with every count right
67 -> 70, a false tuplet digit in 46 -> 9 of 223 crops without a `t`, heads F1 0.970. Weak points: more extra tips (312 -> 393, the tip
map has no real negatives) and the fingering class fires on most digit-like marks (its real labels came from D1's detections, false ones
included): do not draw D2's fingering class as a hint. GPU 17:54 to 18:15 UTC, released.

**Pause.** The user (2026-12-05, evening): the Cursor subscription is spent and will not be renewed; a ChatGPT subscription ($100) will
replace it; the Claude weekly limit is at 91 %. Checked: of 1 045 GPT-6.2 Sol calls of the loop, none failed on quota (1 failed and was
retried), so the loop stopped on the metrics, not on credits. Every round measured all 243 val crops; test is untouched.
What W4b needs to finish: (1) a programmatic route to a vision model through the ChatGPT subscription (the Codex CLI, `codex exec` with an
image, is installed: v0.118; `guideline-parallel-agents.md` forbids agents to run `codex` because in 2026-11 it could not start GPT-6
models: the user must lift that rule) and a pixel check like the one of 9.3; (2) one round with D2's hints (counts, tuplet digits; no
fingering class); (3) task 4.7 (speed) and the stop of 4.8: test read once with the final layer 1 and layer 2.
