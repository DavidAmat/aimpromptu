# 08 Phase 4, task 4.2: the complete OMR tools and products (state of 2026-11-30)

Subagent report of the Phase 4 orchestrator (topic 4: tools and products). It updates the research repo's
`02-reading-pdf-sheets/research/01-state-of-the-art.md` and `02-first-tries.md` (2026-11-03) and does not repeat
their end-to-end models (SMT, Zeus, Transcoda, Legato): see there. Nothing was installed or run. "Read at the source"
means the documentation, code or release page itself; every other number is marked *unverified*.

## 1. Summary

- **No open tool reads our pages to our standard.** By the only test on our own Chopin scans (research repo,
  2026-11-03) copisteria found 84-98 % of notes, homr 73-97 %, Audiveris 11-91 %; the published benchmarks
  disagree with each other according to who wrote them (homr's puts homr first, copisteria's puts copisteria first).
- **Audiveris 5.11 (AGPL) is the only open tool with an explicit, readable rule for almost every one of our hard
  cases** (small heads, cue beams, stuck beams, hooks, ledgers, two staff sizes, multi-staff beam groups). Its code
  is for ideas only. Its octave lines are a stub (the dashed line is never searched).
- **copisteria (Apache 2.0, code and weights)** is the only open reader whose parts a commercial product may use.
  Two ideas fit our errors: a learned staff_position attribute per head that decides which staff owns it, and
  separate detector classes for the tuplet bracket, the tuplet number, the octave line and the trill.
- **homr 0.7.1 (AGPL code and weights)** still writes no beams. The unreleased main branch (November 2026) adds a
  primary beam, octave shifts and printed accidentals. Its secondary beams are still derived from the durations.
- **Commercial:** the best measured product is an LLM-based service (PlayableNotes, 97.7 % of bars exact, its own
  benchmark, November 2026, minutes per page), then Soundslice (89.4 %). Flat sells the only documented OMR API
  with batch jobs (about 30 s per page). None publishes its method. Their speeds are far from our 2 s per page.
- **Second baseline:** Audiveris on the whole línea (clef and key included), its `.omr` project file read and cut
  to the compás by x. It gives the most of our annotation (beams per stem side, hooks, small heads, printed
  accidentals, stem sides). The work is about 3-5 days, and the tool is already installed in the research repo.

## 2. The tools

| tool (version, date) | pipeline in one line | accuracy on piano scans (evidence) | license code / weights | speed per page | URL | what we can take |
|---|---|---|---|---|---|---|
| **Audiveris 5.11.0** (2026-07-11) | binarize → scale histograms → staff grid → stem seeds → beams (morphology) → ledgers → heads (template distance matching) → stems → SIG reduction → cue beams → texts (Tesseract) → symbols (shallow NN on glyph moments) → links → rhythm | OMR-NED 62.6 % Polish scans (copisteria README); TEDn 45.1 % on 60 OLiMPiC systems (PlayableNotes benchmark); SER 94.9 % Polish, version unstated (SMT paper); ours: 11-91 % of notes | AGPL-3.0 / AGPL (classifier zip trained on about 15 000 samples, *unverified* count) | CPU only, 9-12 s (research repo, this machine); systems run in parallel since 5.9 | github.com/Audiveris/audiveris | ideas: cue beams near small heads, stuck-beam split, hook search next to beams, ledger chain rules, two scale populations, erasing known symbols before classifying |
| **oemer 0.1.8** (2024-11-16; last push 2025-04) | 2 U-Nets (staff lines; heads, clefs, accidentals, stems, rests) → dewarp → staff rows by projection → heads split by unit size → SVM symbols → beams and flags counted around each group → measures | CER 68.0 / SER 75.2 % Polish (SMT paper); the README itself points to homr | MIT / not stated (trained on CvcMuscima-Distortions and DeepScores-extended, their licenses *unverified*) | 3-5 min on GPU (README) | github.com/BreezeWhite/oemer | nothing: superseded |
| **homr 0.7.1** (2026-11-10; main has unreleased work) | U-Net segmentation (from oemer) → staff anchors, unit size per staff, staff-relation CNNs merge grand staves → each staff dewarped → TrOMR-style transformer (encoder 12, decoder 8) → MusicXML | OMR-NED 14.0 % Polish (own parser) / 21.8 % (musicdiff), own benchmark; 48.3 % Polish (copisteria README); ours: 73-97 % | AGPL-3.0 / AGPL (weights; data CC BY 4.0, CC0, MIT) | GPU 4-5.5 s, CPU 8-11 s for 0.7.0 (research repo) | github.com/liebharc/homr | ideas: Verovio plus MuseScore rendering with random fonts; photos of printed templates as backgrounds; staff relation classifier |
| **copisteria 1.3.4** (2026-10-10) | CenterNet detector (270 classes, head attributes: staff position, stem, dots, grace, voice) at 10.6 px per staff space → geometric front end (staves, systems, bars, staff assignment) → 2 M evidence transformer → Viterbi rhythm writer | OMR-NED 31.5 % Polish scans (24.7 % notes and rests only), own README; 20.8 % in homr's benchmark; ours: 84-98 %, but it overrides the print (03-copisteria-errors) | **Apache-2.0 / Apache-2.0** (weights on HF; keep NOTICE) | 28m: GPU about 1.4 s, CPU about 6 s; 2m: CPU about 1.7 s (research repo); card: 15 s / 5 s on a desktop CPU | github.com/kobimusic/copisteria | code and weights may be used: detector architecture (`detector/small/models.py`), staff-position assignment (`front._assign`), taxonomy; NOT the evidence model |
| Cecilia-OMR (arXiv 2611.27465, 2026-11-20) | MusicXML-derived compact tokens, measure-bounded segments | beats Legato 2 on OpenScore sets (abstract) | code and weights not found | - | arxiv.org/abs/2611.27465 | nothing yet |
| **Soundslice** scanner (beta label) | custom ML, off-the-shelf architectures fine-tuned, thousands of hand-labelled scores; a separate model for "notes that sound together"; asks the user when unsure | 89.4 % of bars exact on 17 piano uploads (PlayableNotes benchmark); SER 54.9 % Polish (SMT paper); best on Eroica (Scoring Notes 2024) | closed | about 1 min (own page); 10-30 s (Scoring Notes) | soundslice.com/sheet-music-scanner | idea: confidence → review prompts |
| **PlayableNotes** (Ozni Apps) | music read by AI providers (its terms name OpenAI) | 97.7 % of bars exact, own benchmark (blind first run 82.3 %) | closed | 1-2 min per reading | playablenotes.com | evidence that LLM readers lead the market |
| Flat OMR (Tutteo) | "in-house deep-learning model", GPU containers | no numbers | closed; **REST API with batch jobs** (50 pages per job) | about 30 s | flat.io/developers/docs/api/omr-import | - |
| Klangio Scan2Notes | not described | 71.7 % (PlayableNotes benchmark); "unparalleled accuracy" (claim) | closed; an API per a competitor (*unverified*) | - | klang.io | - |
| PlayScore 2 | not described | 37.5 % (PlayableNotes benchmark); fastest (Scoring Notes) | closed | seconds (*unverified*) | - | - |
| SmartScore 64 Pro NE (Musitek) | "Prodigy Engine", "AI-assisted recognition" (claims) | "up to 99+ %" (claim); good cross-staff beams, no triplet inference (Scoring Notes) | closed | - | musitek.com | - |
| ScanScore 3, PhotoScore & NotateMe, Newzik LiveScore, Songscription, Halbestunde, neumascan, Sheet Music Scanner, capella-scan 10 | not described (Newzik: "Maestria" AI, "nearly 100 %" claim) | Songscription 78.7 %, Halbestunde 73.0 %, Sheet Music Scanner 17.7 % (PlayableNotes benchmark); others qualitative only | closed | Newzik: minutes | - | - |
| MuseScore "Import PDF" | musescore.com/import runs an old, fixed Audiveris (forum) | as Audiveris or worse | - | - | musescore.org forum | - |

## 3. Answers

### Q1. The open tools, step by step

**Audiveris 5.11** (handbook, step pages, source). The input is binarized. SCALE builds black and white run
histograms: staff line thickness, interline ("not too far from 20 pixels", or the sheet is invalid), beam
thickness, an optional **second interline population (small staves)** and a **second beam thickness** (`Scale.java`).
GRID finds the staff lines and HEADERS reads clef, key and time. STEM_SEEDS finds vertical filaments. BEAMS
removes the staff lines and the thin runs, then filters (median, then Gaussian) and closes with a disk the size of
the beam thickness. It checks each glyph's width, thickness and slope, and splits stuck beams. Every result is a
candidate in a SIG (symbol interpretation graph). LEDGERS works on the no-staff image. HEADS runs a Chamfer distance
transform with staff lines, ledgers, bar lines and seeds erased, then about 25 head templates per music font (weights
6 foreground, 4 inner background, 1 outer ring). Pass 1 looks only next to stem seeds, pass 2 over the whole x
range. It scans every staff line, ledger and the spaces between them. STEMS and REDUCTION resolve the exclusions.
CUE_BEAMS follows. TEXTS uses Tesseract. SYMBOLS erases the good inters (`SymbolsFilter`) and classifies the rest
with `BasicClassifier`, "a home-built shallow network" (one hidden layer as wide as the output) on glyph moment
features. The 6.x plan (ResNet page and patch classifiers) is still a wiki idea with no date. LINKS, RHYTHMS (time
slots, voices) and PAGE come last. It is rule-based; only the glyph classifier is trained, on user-validated
samples. Headless: `Audiveris -batch -export -output DIR -- img.png`, and `-save` writes the `.omr` file. Java 25,
bundled in the installers. Active: releases 5.9 (2025-12), 5.10 (2026-03), 5.11 (2026-07).

**oemer 0.1.8**: as in the table. U-Net 1 (staff lines) was trained on CvcMuscima-Distortions, U-Net 2 and the 3
SVMs on DeepScores-extended. It runs on ONNX Runtime (or TF) with `oemer img.png -o out/` or pip. Dormant since
2025-04, and the README recommends homr.

**homr 0.7.1**: as in the table. The vocabulary has 6 branches: rhythm, written pitch, printed "lift", articulation,
slur/beam state, position `upper/lower/upper2/lower2`. Chords are joined by `&`. Training (Training.md): the
segnet takes about 1 hour. The transformer takes 2-4 days on an RTX 3090-class GPU, about 30 epochs, on GrandStaff,
Lieder, PDMX and phone-photo composites, rendered by MuseScore and, since run 566, also by Verovio with random
fonts and sizes. Headless: `uvx --from 'homr[cuda]' homr img.png` (Python 3.11-3.15). It writes rough
`<!-- imgpos: x, y -->` comments per note. 0.7.1 adds PDF input, multiple voices, restored unmarked triplets.
**Unreleased main:** beams, 8va/8vb, printed accidentals in the MusicXML, a model retrained without PrIMuS.

**copisteria 1.3.4**: as in the table. The detector (`detector/small/models.py`) is anchor-free, CenterNet style:
a residual and depthwise encoder P2-P5 (optional axial row/column attention), an FPN at stride 4, a class heatmap,
size/offset regression and a dilated attribute head (staff_position, stem_dir, dots, grace, voice_slot). Training
data: the detector "trained on 87K pages" (renderer not named); the evidence model on 31 800 pages rendered from
28 000 PDMX scores with scan effects (the renderer is not released). Headless:
`python -m copisteria.pipeline page.png --out out [--detector 2m]`; it writes `reading.json` with every symbol, its
box and its evidence.

### Q2. Accuracy on scanned piano music (2023-2026)

| source (who) | pages | numbers |
|---|---|---|
| SMT paper, IJCV 2026 (academic, independent of the tools) | Polish Scores (historic piano scans), Mozarteum | SER: Soundslice 54.9 / 34.5 %, oemer 75.2 / 90.3 %, PhotoScore 83.3 / 70.3 %, Audiveris 94.9 / 94.6 % (versions not given) |
| copisteria README (author of copisteria) | Polish piano scans, efficient-musicdiff OMR-NED | copista-28m 31.5 %, copista-2m 34.3 %, homr 0.7 48.3 %, Transcoda 55.1 %, Audiveris 5.11 62.6 % |
| homr Benchmark.md (author of homr) | polish-scores 112 pages; SMB 685 pages | native parser: homr 14.0 %, copisteria 20.8 %; musicdiff: homr 21.8 %, copisteria 26.4 %; SMB: homr 12.7 %, copisteria 17.2 % |
| PlayableNotes benchmark, 2026-11-16/19 (a vendor; keys drafted by Claude Opus 5.5) | 17 uploads of printed piano, 9 US public-domain scans 1864-1919; 60 OLiMPiC systems | bars exact: PlayableNotes 97.7, Soundslice 89.4, Songscription 78.7, Halbestunde 73.0, Scan2Notes 71.7, PlayScore 2 37.5, Sheet Music Scanner 17.7 %; OLiMPiC TEDn: Audiveris 5.11.0 45.14 %, Sheetly 38.78 % |
| Scoring Notes, 2024-12-10 (independent reviewer) | Moonlight Sonata, Eroica part, Nutcracker score; not edition scans | no numbers; Soundslice most accurate on Eroica; SmartScore handled cross-staff beams; ScanScore and SmartScore inferred no triplets |
| research repo 02-first-tries, 2026-11-03 (us) | 3 Chopin Paderewski pages + 2 synthetic | note recall: copisteria 84-98 %, homr 73-97 %, Audiveris 11-91 % |

The two tool authors' benchmarks contradict each other for the same tool on the same pages: homr is 21.8 % on
musicdiff in its own runs and 48.3 % in copisteria's. Versions and scorer settings differ. **By the evidence, the
best open reader of dense 19th-century piano engravings is copisteria (copista-28m).** It leads on our own pages,
the only test independent of both authors, and it is close to homr on homr's own benchmark. homr is second.
Audiveris is far behind on scans, though good on clean pages. No benchmark scores our items (exact beams per stem,
small sizes, printed accidentals) on its own.

### Q3. Our hard cases

| hard case | tool | how it solves it | where |
|---|---|---|---|
| small (cue, grace) heads vs normal | Audiveris | separate small templates (`NOTEHEAD_BLACK_SMALL`, `NOTEHEAD_VOID_SMALL`, `WHOLE_NOTE_SMALL`) in the same matching pass; a "Small heads" book option; two head and beam populations (since 5.3) | `NoteHeadsBuilder.buildHeads`, `Shape.java`, updates page 5.3 |
| | copisteria | a `grace` attribute (acc / unacc) on each note detection; no cue class | `yolo_v7_taxonomy.json`, `models.py` attr head |
| | Soundslice | cue notes are NOT supported (read as full size) | supported-notations page |
| cue beams | Audiveris | CUE_BEAMS step: looks for small beams only around groups of at least 2 good small black heads with stems; cue beam height = a ratio of the normal beam | `CueBeamsStep`, `BeamsBuilder.getCueAggregates`, `buildCueBeams`, `getCueBeamRatio` |
| faint or short ledger lines | Audiveris | sticks on the no-staff image, checked outward one interline at a time; each needs the ledgers between it and the staff; min length 1.0-1.5 interline (1.4-2.0 after a wide ledger), thickness up to 3 staff lines, convex ends; then a mean/std pass. Heads are searched ONLY on lines and ledgers, so a lost ledger loses the head | `LedgersBuilder` (constants `minLedgerLength*`), ledgers step page |
| | copisteria / homr | no ledger symbol: the network reads the staff position from context | taxonomy (no ledger class); homr vocabulary |
| head on ledgers between the staves; which staff owns it | copisteria | the detector predicts `staff_position` per head; `_assign` picks the staff whose implied position matches it, and an unsure reading (p < 0.5 or abs(pos) ≥ 20) falls back to the nearest band | `front.py` `_assign` |
| | Audiveris | ledgers and heads are built per staff, so both staves may propose the head; SIG exclusions keep one; a chord may span at most two staves | `AbstractChordInter`, `NoteHeadsBuilder` |
| | homr | position token `upper` / `lower` read by the transformer | Vocabulary.md |
| beam sub-groups, hooks, merged beams | Audiveris | stuck beams: a glyph whose mean thickness rounds to 2× the typical beam is split into two lines (3 or more is a TODO); hooks are searched only above and below a full beam, with min/max hook width; a short item is kept both as beam and as hook, with an exclusion; within a group, overlapping beams must share a stem | `BeamStructure.splitLines`, `BeamsBuilder.browseHooks`, `checkHookGlyph`, `BeamGroupInter` |
| | homr (unreleased) | primary beam start/continue/stop only; secondary beams and hooks derived from durations: 3+3 sub-groups cannot be read | IDEAS_FOR_CONTRIBUTORS.md, Vocabulary.md |
| | copisteria | one `beam` class; levels come from the note-type classes (note_16th ...) | ARCHITECTURE.md (writer) |
| beams across the two staves | Audiveris | `BeamGroupInter` carries a `multi-staff` flag when its chords span several staves; beam spots between two systems go to both | `BeamGroupInter.checkMultiStaff`, beams step page |
| | Soundslice | notes go to the right staff, cross-staff beams not detected | supported-notations page |
| tuplet bracket or slur taken for a beam | copisteria | separate `tupletBracket`, `tupletNum`, `tuplet_2..12` and `curve` classes, so the network learns to tell them apart | taxonomy |
| | Audiveris | beam filters: straightness of both borders, slope, thickness, black core ratio, white "belt" around; tuplets only `3` and `6` signs linked to chords | `BeamsBuilder` constants, `Shape.TUPLET_THREE/SIX`, `TupletsBuilder` |
| small accidental touching a head | Audiveris | SYMBOLS runs on an image with the good heads, stems and beams erased, so the accidental's remaining pixels are classified alone; `AlterHeadRelation` links it | `SymbolsFilter` |
| | copisteria | an accidental attaches to the nearest head at its height; a flat is anchored on its bowl | ARCHITECTURE.md (writer) |
| text and fingering taken for notes ("o", "0") | Audiveris | fingering digits 0-5 are classifier shapes (`DIGIT_0..5`, `FingeringInter`); text by Tesseract. Whether a letter "o" can still match a hollow head template: not found | `Shape.java`, `FingeringInter` |
| | copisteria | no text or fingering class; trained on renders that contain them, so they are background (*inferred*) | taxonomy |
| whole note beside a chord | Audiveris | stem-less shapes are matched in pass 2 over the whole x range; 5.10 fixed "whole-note chord grouping" | `NoteHeadsBuilder` pass 2, releases 5.10.0 |
| | oemer | hollow vs filled by the coverage of the head region | README |
| ossia (smaller staff), three-staff systems | Audiveris | SCALE detects a second interline population (`small-interline`) and a small beam thickness; staves join into parts by braces | `Scale.java`, scale step page |
| | copisteria / homr | systems from ink across the gap or a learned link model (copisteria); staff relation CNNs (homr); one page scale (10.6 px) in copisteria | `front._systems`, Training.md |
| clef change inside a bar | Audiveris | small clef shapes `G_CLEF_SMALL`, `F_CLEF_SMALL` | `Shape.java` |
| | copisteria | "a clef inside a bar takes over from its x on"; yet our study saw it ignored twice (E03, E04) | ARCHITECTURE.md; 03-copisteria-errors |
| octave lines and their exact ends | copisteria | the detector box of `octave_8a/8b/15a/15b` covers the whole line; notes whose centre is within the box ±1 staff space are shifted | `write.py` (OCTAVE) |
| | Audiveris | the "8" glyph only; `create()` is "a VERY PRELIMINARY implementation", the dashed line is not searched, a default length is used; the user drags the ends | `OctaveShiftInter.create` |
| | homr (unreleased) | `octaveShift_8va` before the first note, `octaveShiftStop` after the last | Vocabulary.md |
| trill signs and wavy lines | Audiveris / copisteria / homr / Soundslice | `tr` only (Audiveris `TR` ornament; copisteria `trill`; homr ornaments; Soundslice "tr"). No tool has a wavy-line extent class | `Shape.java`, taxonomy, supported-notations page |

### Q4. The commercial readers

What they say (claims): Soundslice says it is "custom-built", "trained on a wide diversity of real-world scores"
and "thousands of hand-labeled scores". Holovaty (2022) adds off-the-shelf architectures fine-tuned on the domain,
low-level objects (stems, bar lines, staff lines, noteheads), confidence-driven review and a bespoke labelling
tool. Later posts add a model that decides which notes sound together, which replaced hand-written rules. Musitek
claims "up to 99+ %" and "AI-assisted recognition (Prodigy Engine)". Newzik claims "nearly 100 %". Klangio claims
"unparalleled accuracy". PlayableNotes runs the music through AI providers (OpenAI). Flat names "Tutteo's own
in-house deep-learning model". None publishes an architecture or a number on a named public set, except
PlayableNotes, whose benchmark repository includes its answer keys, the raw exports and its scorer.

Measured level of the best (PlayableNotes benchmark, a vendor): 89-98 % of bars exact on clean public-domain piano
scans, at 1-2 min (PlayableNotes) or 10-60 s (Soundslice) per page. Our target (every head right, 2 s per page)
is beyond the speed of all of them.

API or batch: **Flat** has a documented REST OMR API (interactive jobs, 50 pages per job, about 30 s per page,
one credit per page). The **Soundslice** data API has no scanning endpoint (snippet). Klangio's API is reported by a
competitor (*unverified*). PlayScore, SmartScore, ScanScore, PhotoScore and Newzik document no API (Newzik: one
page at a time). Not for run time, by our rule; Flat could at most be one paid comparison column.

### Q5. A second baseline on our crops

The tools need a clef and a key, and a one-compás crop from mid-línea has neither. Audiveris also needs staves
long enough for its grid (a minimum is not documented: *unverified*). Recommended for all three: run on the whole
línea image (or page) of the sample's source, never a test-split PDF, then keep the symbols whose x falls in the
compás box. All three are already installed in the research repo (`poc-aitu-research/data/raw/tools/`), with
copisteria. Using AGPL tools as measuring instruments, without shipping them, does not put the product under
the AGPL. That is a reading, not legal advice.

| | Audiveris 5.11 | homr 0.7.1 | oemer |
|---|---|---|---|
| install | `.deb` unpacked, bundled JRE (done) | `uv pip install homr`, onnxruntime-gpu (done) | pip; not done |
| reads a crop of one bar | not alone (no header); the línea yes | not alone; the línea or page yes | page |
| output | MusicXML plus the `.omr` (zipped XML of every Inter: heads with shape and staff, stems, BeamInter / BeamHookInter, relations) | MusicXML with rough imgpos comments | MusicXML |
| beams per side of each stem | **yes** from `.omr` beam-stem relations and hooks; MusicXML `<beam>` levels with forward/backward hook (*not checked* that Audiveris writes the hooks) | no (0.7.1); primary only (main) | no |
| printed accidentals | yes (AlterInter linked to head) | main only | partly |
| small sizes | yes (small head shapes, cue beams) | grace yes, cue no | no |
| stem sides | yes | no | no |
| column alignment | from x of chords / time slots | approximate (imgpos) | no |
| work to convert | 3-5 days (.omr parser, x window, mapping to `.ann`, wrapper in `ocr/lab/ocrs/`) | 1-2 days via MusicXML, few items scorable | not worth it |

The best second baseline is **Audiveris through `.omr`**: it scores the items where our baseline fails (beams,
small heads, accidentals), it is rule-based, so it is an independent check, and it runs on CPU. A cheaper
companion is copisteria's `reading.json`: boxes, classes and staff positions, Apache 2.0, about 2-3 days. It is
already a comparison column in plan 02.

## 4. What to take, ranked for our errors (section 3 of the context file)

1. **A detector with a learned per-head staff position and its own classes for look-alikes** (copisteria idea and,
   if the user agrees, its code). This would address notes of one hand on the other staff, faint ledgers and the
   whole note beside a chord. Separate tupletBracket / tupletNum / curve / octave / trill classes stop the bracket
   becoming a beam. License: Apache 2.0, code and weights usable with NOTICE. Plan 02 closed "use parts of copisteria"
   as a reader; reusing the detector (never its evidence model) needs the user's OK.
2. **Cue logic in two scales** (Audiveris idea): measure two head and beam populations per page, search small beams
   only around small heads, and treat a short beam as both a beam and a hook until the stems decide. This would
   address grace vs normal heads and short beams of one note. Idea only (AGPL).
3. **Stuck-beam split by thickness** (Audiveris idea): mean thickness ÷ typical beam thickness gives the beam count
   on each stem side. This would address two beams printed so close that they look like one, and sub-groups
   (6 = 3+3) when it is applied per stem. Idea only.
4. **Erase known symbols before classifying the rest** (Audiveris `SymbolsFilter` idea): this would address small
   accidentals that touch a head. Idea only.
5. **Explicit classes for fingering digits and text** (Audiveris shapes `DIGIT_0..5`; copisteria trains them as
   background). This would address "o", "0" and fingering read as double sharps or flags. Idea only, or copisteria.
6. **Rendering recipe** (homr Training.md): Verovio plus MuseScore with random fonts and sizes, and real
   backgrounds. This would address prints never seen (Chopin Op. 2). Idea only (AGPL code); PDMX `no_license_conflict`
   is CC BY 4.0.
7. **Octave line as one box covering 8 + dashes + hook** (copisteria). Not Audiveris: its octave is a stub.

**Do not take:** copisteria's evidence model and rhythm decoder (they override the print: 03-copisteria-errors).
homr's transformer: AGPL weights, no exact beams, onsets from decoding. Audiveris code (AGPL). oemer (dormant,
weights' license unknown). Any commercial API at run time. LLM readers at run time (PlayableNotes shows the
accuracy, and also the minutes).

## 5. Risks and what I could not verify

- All benchmark numbers come from parties with an interest (tool authors, a vendor), except the SMT paper (no
  versions) and our own first tries (5 items). The homr and copisteria benchmarks contradict each other.
- copisteria's detector training data ("87K pages") is not described: the license of the pages it saw is unknown,
  although the weights are Apache 2.0. homr's weights rest on mixed data; its FAQ calls this "an open legal
  question".
- Not verified: Audiveris on a one-bar crop; the minimum staff length; whether its MusicXML writes beam hooks and
  default-x; whether a letter "o" becomes a head; the Audiveris classifier sample count; oemer's weights license
  and the CvcMuscima terms; Klangio's API; PlayScore's speed; any method of SmartScore, ScanScore, PhotoScore or Newzik.
- homr's beams and 8va exist only on the unreleased main branch (pushed 2026-11-29); they may change.
- Audiveris handbook pages for STEMS to PAGE are "not yet documented". Their behaviour here was read in the code.

## 6. Sources

- https://github.com/Audiveris/audiveris/releases, https://audiveris.github.io/audiveris/_pages/reference/updates (read at the source)
- https://audiveris.github.io/audiveris/_pages/explanation/steps/README, /beams, /ledgers, /heads, /scale (read at the source)
- https://github.com/Audiveris/audiveris source, master, `app/src/main/java/org/audiveris/omr/`: `sheet/beam/BeamsBuilder.java`,
  `BeamStructure.java`, `CueBeamsStep.java`, `sheet/ledger/LedgersBuilder.java`, `sheet/note/NoteHeadsBuilder.java`, `sheet/Scale.java`,
  `sig/inter/OctaveShiftInter.java`, `BeamGroupInter.java`, `AbstractChordInter.java`, `FingeringInter.java`, `OrnamentInter.java`,
  `glyph/Shape.java`, `classifier/BasicClassifier.java`, `sheet/symbol/SymbolsFilter.java`, `sheet/rhythm/TupletsBuilder.java`, `LICENSE` (read at the source)
- https://github.com/Audiveris/audiveris/wiki/6x-Ideas-List (read at the source)
- https://audiveris.github.io/audiveris/_pages/guides/advanced/training and .../advanced/cli (search snippet only)
- https://github.com/BreezeWhite/oemer (read at the source); https://pypi.org/pypi/oemer/json (read at the source)
- https://github.com/liebharc/homr README, Changelog.md, LICENSE_FAQ.md, Benchmark.md, Training.md, IDEAS_FOR_CONTRIBUTORS.md, Vocabulary.md (read at the source)
- https://pypi.org/project/homr/ (read at the source)
- https://github.com/kobimusic/copisteria README, docs/ARCHITECTURE.md, CHANGELOG.md, models/README.md, models/yolo_v7_taxonomy.json,
  src/copisteria/detector/small/models.py, write.py, front.py (read at the source)
- https://huggingface.co/kobimusic/copista-28m, https://huggingface.co/kobimusic/copista-2m (read at the source)
- https://arxiv.org/html/2405.12105v4 (SMT, Table 6; read at the source)
- https://arxiv.org/abs/2611.27465 (Cecilia; abstract only)
- https://huggingface.co/guangyangmusic/legato (search snippet only)
- https://github.com/nmharmon8/sheet-music-scanner-benchmark (read at the source)
- https://playablenotes.com/sheet-music-ocr (read at the source)
- https://www.scoringnotes.com/reviews/scanning-the-current-omr-landscape/ (read at the source)
- https://www.soundslice.com/sheet-music-scanner/, https://www.soundslice.com/help/en/creating/pdf-import/294/supported-notations (read at the source)
- https://holovaty.com/writing/machine-learning-thoughts/, https://simonwillison.net/2024/Jun/20/music-scanning-by-soundslice (read at the source)
- https://soundslice.com/help/data-api (search snippet only)
- https://flat.io/developers/docs/api/omr-import (read at the source)
- https://neumascan.com/en/blog/best-sheet-music-scanner-apps (read at the source; a vendor's article)
- https://www.musitek.com/store/SSX2Pro.html (search snippet only)
- https://midi.org/midi-association-member-newzik-goes-beyond-sheet-music (search snippet only)
- https://klang.io/?p=31335 (Klangio help center; search snippet only); https://www.songscription.ai/blog/songscription-vs-klangio (search snippet only)
- https://www.soundonsound.com/reviews/playscore-2 (search snippet only)
- https://musescore.org/en/node/359667 and https://musescore.org/en/node/311161 (search snippet only)
- Local: `poc-aitu-research/context/implementation-plans/02-reading-pdf-sheets/research/01-state-of-the-art.md`,
  `02-first-tries.md`, `03-copisteria-errors.md` (read)
