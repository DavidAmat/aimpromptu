# 08 Phase 4, task 4.2 / 4.4: training data when the real labels are symbolic (state of the art, 2026-11-30)

Written by an Opus 5.5 research subagent of the Phase 4 orchestrator. It updates the older study
`poc-aitu-research/.../research/01-state-of-the-art.md` (sections 6 and 8 there: DeepScoresV2, GrandStaff, OLiMPiC, PDMX) and does not
repeat its model map. "Read" means the page or PDF was read at the source; every number not read there is marked *(unverified)*.

## 1. Summary

- Every published synthetic OMR set loses a lot on real scans, and **the scan-like augmentation is the single biggest lever**, larger than
  domain adaptation: OLiMPiC (Zeus) goes from SER 59.9 % to 17.7 % on IMSLP scans with augmentation alone (11.3 % on its own renders);
  a DeepScoresV2 detector goes from 36.0 % to 56.5 % AP on real pages with augmentation (73.7 % with a full-page stage), while adversarial
  domain adaptation reaches only 48.9 %. Transcoda loses 11 points of OMR-NED on real scans when its visual degradations are removed.
- Mixing in even a little real in-domain data beats synthetic only (SMT++: Polish scans SER 65.4 % zero-shot, 25.8 % fine-tuned; Smashcima
  2026: mix 33.2 vs synthetic-only 51.4-58.5 SER). No paper places note-level boxes on real scans automatically from a symbolic truth
  (OSSQ-OMR 2026 re-edited MuseScore files by hand for 100+ hours); measure-level alignment is solved (99.5 %), note level is our own work.
- **Recommendation:** render OUR OWN annotations (`.ann` -> MEI) with **Verovio** (LGPL, scriptable, SVG with ids, ossia since 6.0) in 6-8
  OFL fonts, cut crops at 24 px per staff space, label from the SVG (boxes, masks, stem lines, beam polygons), degrade with a 1-bit
  "blur + random threshold" pipeline plus real blank-paper compositing; LilyPond with the OFL Beethoven/Haydn/Emmentaler/Gonville fonts second.
  Place labels on the 3 000 real crops by a monotone column alignment (DP) with y fixed by the staff place, keep only crops whose re-reading
  equals the truth, and iterate (self-training). First test: a head-map net trained on synthetic only, plugged into the baseline.

## 2. Tables

### 2.1 Synthetic (and semi-real) OMR datasets: how they were made and what they lost on real scans

| set (year) | source / renderer / fonts | labels | distortions | rendered -> real (measured) | license |
|---|---|---|---|---|---|
| DeepScores v1 (2018) | MuseScore-site MusicXML -> LilyPond SVG backend patched to tag each path; "five different music fonts" (not named); 400 dpi | boxes from XML, pixel masks from colour PNGs | none ("perfect image quality") | "generalize to high quality scans, lower quality remains a challenge" (no number) | - |
| DeepScoresV2 (2020) | MusicXML -> LilyPond annotated SVG; 255 385 pages, 135 classes, 151 M symbols; dense subset 1 714 | orthogonal + oriented boxes, masks | none | S2A-Net: 87.6 % AP own test, 36.0 % on 12-14 real IMSLP pages (RealScores, 61 of 136 classes) | CC BY 4.0 |
| ScoreAug on DSv2 (Tuggener, TISMIR 2024) | DSv2 composited with 51 real scanned blank pages ("keep the darker pixel") | DSv2 boxes moved with the image | flips of the blank page, rotation (p 0.6), contrast, brightness, blur (p 0.1), salt-pepper (0 in final) | 36.0 -> 56.5 % AP; + 200 epochs on full pages ("Finalise") 73.7 % (abstract 73.3 %); UDA 48.9 % | code: raember/s2anet |
| GrandStaff / Camera GrandStaff (2023) | KernScores piano, 3-6 measure chunks -> Verovio JPEG; 53 882 systems | bekern | Camera: "resemble low quality photocopies" (operations not verified) | SMT system level ~5-6 % SER on synthetic (old study) | MIT on HF (old study) |
| FP-GrandStaff (SMT++, IJCV 2026) | GrandStaff kern, musically mutated (transposition, rhythm), 2-5 systems merged, Verovio, 61 paper textures, random titles, varied spacing/size | bekern | textures only (fonts not stated) | SER 6.9 synth; Mozarteum 38.9 zero-shot / 14.1 fine-tuned; Polish 65.4 / 25.8 | MIT |
| OLiMPiC (ICDAR 2024) | OpenScore Lieder -> MuseScore 3.6.2 PNG + SVG (SVG used to find brace and staff lines), 17 945 systems; scanned dev/test 1 438 / 1 493 IMSLP systems, boxes drawn by hand on 200 scores | LMX per system | training aug: shift 8/4 px, rotate 1 deg, dilate/erode, negate, contrast, brightness | Zeus SER 11.3 synth -> 59.9 scanned; with aug 12.0 -> **17.7** | CC BY-SA |
| homr training (2026) | Lieder + PDMX in MuseScore; half of single staves and a tenth of grand staves in Verovio "with a random font and size"; Lieder pasted on real phone photos (UVDoc) | tokens; staff pairs labelled from SVG | degraded and warped sets (not detailed) | no number published | AGPL code |
| DoReMi (2021) | Dorico test set, ~6 432 images, 94 classes, mostly one system per page (font not stated) | boxes + Dorico event ids, MEI, MusicXML | none found | 64 % mAP on half the data; no real-scan test | not verified |
| Legato PDMX-Synth (2025) | PDMX -> MuseScore 3.6.2 and abcm2ps; 214 k-238 k images | ABC | resolution, margins, grey background 192-255; no scan degradation | Lieder TEDn 26.8 clean -> 42.0 camera | MIT + Llama |
| Transcoda (2026) | PDMX, GrandStaff, MuseTrainer, OpenScore Lieder/Quartets -> Verovio 6.0.1, font random of Leipzig/Bravura/Gootville/Leland/Petaluma, scale 52-84, random widths and spacing; 310 554 samples | kern | affine/perspective/stretch, paper textures, Augraphy ink bleed, mottling, scanner noise, JPEG; injected dynamics/text | OMR-NED 18.5 synth -> 64.0 Polish; without degradation 77.0 (greedy ref 65.8) | AGPL code |
| Smashcima (ICDAR 2026, manuscripts) | glyphs cut from MuNG annotations composited on paper | MuNG, boxes | handwriting synthesis | real piano manuscripts SER: synthetic-only 51.4-58.5 after fine-tuning; OLiMPiC + synthetic mix 33.2 vs 41.3 real-only pretraining | - |
| OSSQ-OMR (2026, quartets) | OpenScore quartets -> MuseScore 3.6.2 A4 300 dpi; 93 IMSLP scans matched by **re-editing the MuseScore files by hand (100+ h)** | LMXE, kern, ABC | none stated | Zeus +3.6 pp, SMT +6.7 pp OMR-NED synth -> scanned | CC BY 4.0 |
| copisteria (2026, old study) | 31 800 pages rendered from PDMX, renderer not released | 270 classes, boxes | not known | Polish OMR-NED 31.5 % | Apache 2.0 weights |

### 2.2 Renderers scriptable on Linux without a screen

| renderer | input | symbol labels | fonts | hard cases (our list) | license / generated images |
|---|---|---|---|---|---|
| **Verovio** 6.4.1 (2026-11-03), C++ with Python wheel *(wheel not checked)* | MEI, Humdrum kern, MusicXML, ABC | SVG groups per element with id and class; `svgBoundingBoxes`, `svgHtml5` (data-id, data-class), `svgAdditionalAttribute`, `svgCss` (recolour by class for masks) | bundled in develop: Leipzig (default), Bravura; Leland and Petaluma were embedded in 3.2 / 2.1; others with `fontAddCustom` (zip made by `fonts/generate.py`) | cross-staff (multi-layer cross-staff since 3.1), beams across bar lines (`beamSpan`, 3.9), grace notes, cue-size notes in chords (3.4), ossia staves (6.0), octave lines and trill extenders (MEI `octave`, `trill`; not tested); sub-groups via MEI `@breaksec` and a head with two stems (unison of two layers) **not verified**; `graceFactor`, `stemWidth`, `staffLineWidth`, `beamMaxSlope`, `ledgerLineThickness`, `spacingLinear/NonLinear` give look variation | LGPL-3.0 (repo also holds GPL-3.0 text); fonts OFL; output images are ours |
| **LilyPond** 2.24 stable / 2.25-2.27 dev | `.ly` (Mutopia sources are native; MusicXML via musicxml2ly) | SVG backend; grob property `output-attributes` (id, class, data-*) wraps all stencils of a grob in one `<g>`; an engraver can set class = `grob::name` for every grob (lilypond-user, June 2021); DeepScores patched the backend the same way | Emmentaler (default, OFL 1.1), Gonville, any LilyPond-format font via `property-defaults.fonts.music` (2.25 syntax) | everything in our list is native: `\change Staff` cross-staff beams, manual `[ ]` across bar lines, `subdivideBeams`, grace / cue (`\cueDuring`, `\tiny`), ossia staves (documented), `\ottava`, `\startTrillSpan`, unison heads of two voices merged | GPL-3.0 tool; output not covered by the GPL (general GPL FAQ rule, *not read for LilyPond*) |
| **MuseScore** 3.6.2 / 4.x | mscz, MusicXML | `mscore -o out.svg file.mscz` works without the GUI (forum); SVG `class` = element type was a 2015 proposal, **current output not verified**; OLiMPiC and homr locate braces and staves from its SVG | Leland (default since 3.6), Bravura, Petaluma, Emmentaler, Gonville, MuseJazz | cross-staff, grace, small notes, ottava, trill lines; beams across barlines with known sub-beam bugs (forum); no true ossia in 4 | GPL-3.0; Qt, needs offscreen platform; slowest |

Most different looks: LilyPond (classic engraver spacing, OFL plate-style fonts) and Verovio (fast, many SMuFL fonts, many numeric style knobs).
Verovio is the only one where we write MEI directly from our `.ann`, which is what makes "render our own truth" cheap.

### 2.3 Fonts free for generated training images (OFL: images made with the font are not subject to the OFL, OFL FAQ 1.1 and 1.13)

| font | look | format | license |
|---|---|---|---|
| **Eugene** (Mikko Patama) | French plates 1890-1910, Fromont (Debussy) and Durand | SMuFL OTF + json + UFO | OFL 1.1 (README) |
| **Punzón** (Patama, 1.1, 2026-07-26) | early 20th c. Casa Dotesio / Unión Musical Española plates | SMuFL | OFL (forum post) |
| **Beethoven** (Abraham Lee, OpenLilyPondFonts) | "mimic the typeface used by G. Henle in the mid 1950s" | LilyPond (otf, svg) | OFL 1.1 (org listing) |
| **Haydn** (Lee) | not stated in the repo; its commercial successor MTF-Haydn "resembles Edition Peters" | LilyPond otf | OFL 1.1, reserved name |
| Profondo, Scorlatti (SCORE-like), LilyBoulez, Improviso (handwritten) (Lee) | Profondo not described; Scorlatti likely SCORE style | LilyPond | OFL 1.1 |
| Paganini (Lee) | remap of Parnassus (Bastiaensen) | LilyPond | OFL 1.1 |
| Cadence (Lee) | tweaked Emmentaler, "hand-engraving subtleties" (MTF text) | LilyPond | **GPL-2.0+** (avoid or ask) |
| **Emmentaler** (LilyPond) | modelled on hand-engraved plates (LilyPond essay, *not read*) | LilyPond, OTF | OFL 1.1 with reserved names (Debian copyright, FONTLOG) |
| Gonville (Simon Tatham) / Gootville (MuseScore) | rounder, lighter; Gootville = SMuFL derivative | LilyPond / SMuFL | Gootville OFL (snippet); **Gonville license not read** |
| **Bravura** (Steinberg) | bold, "19th / early 20th c. European engraving" (smufl.org) | SMuFL, Verovio built-in | OFL 1.1 |
| **Leipzig** (Pugin, Verovio default) | not described | SMuFL | OFL |
| **Leland** (MuseScore) | SCORE-like | SMuFL | OFL *(repo not read)* |
| **Sebastian** (Kretlow, Byram-Wigfield) | not described; some Bravura glyphs | SMuFL + UFO | OFL (snippets) |
| Petaluma, MuseJazz, LilyJAZZ | handwritten jazz | - | Petaluma OFL; do not use (our pages are engraved) |
| MTF Arnold, Beethoven, Haydn, Ross, Gutenberg 1939, Cadence, Scorlatti; Norfonts Vintage BH / Vintage Plate; November 2 | the closest imitations of old plates (MTF-Arnold "late 19th to mid 20th c. plate engraving") | SMuFL | **commercial**, need a purchase and a check of the EULA for ML use |

### 2.4 Degradation libraries

| library | what it gives for our pages | license |
|---|---|---|
| **Augraphy** 8.2.x (Sparkfish) | InkBleed, BleedThrough, Letterpress, Dithering, BadPhotoCopy, LowInkPeriodic/RandomLines (pixel); InkShifter, Folding, PageBorder, Geometric, BookBinding (spatial, move masks and boxes) | MIT |
| **ocrodeg** (NVlabs) | `random_transform`, `distort_with_noise` (warp, ink spread), `noise_distort1d` (curl), `binary_blur`, multiscale and fibrous noise, `printlike_*`, blobs | not shown on the page (*Apache-2.0 unverified*) |
| DocCreator (LaBRI) | 7 models: ink degradation, bleed-through, 3D paper deformation, adaptive blur, holes; used for staff removal | LGPL-3.0 (snippet) |
| albumentations 2.0.8 (last MIT) / **AlbumentationsX** | geometric and photometric transforms with boxes | legacy MIT, no longer maintained; AlbumentationsX AGPL-3.0 or commercial: use the MIT one or none |
| OpenCV / scikit-image / own numpy | Kanungo-style "blur + random threshold", morphology, JBIG2-like cleanup | Apache-2.0 / BSD |

What was measured to matter for OMR: OLiMPiC (dilation/erosion, small shift/rotation, contrast: 59.9 -> 17.7 SER), ScoreAug (real blank-page
compositing, rotation, blur), Transcoda (ink bleed, mottling, scanner noise, geometry: 11 points), the ICDAR/GREC 2013 staff-removal set
(Kanungo noise, 3D distortion, line interruption, line y-variation; no OMR ablation read). Nobody published an ablation for 1-bit JBIG2 input.

### 2.5 Public symbolic corpora for rendering

| corpus | size / format | license | dense romantic piano? |
|---|---|---|---|
| **PDMX** (2024-25) | 254 k MusicXML from MuseScore (102 k deduplicated, 14 k rated); `no_license_conflict` subset 222 856 (Zenodo note) | paper says CC BY "fully commercially viable" and elsewhere CC0 / PD: check the Zenodo version | some, mixed quality arrangements; piano share not published; filter by parts and density |
| **OpenScore Lieder** | 1 200+ songs, MuseScore mscx (-> MusicXML) | **CC0** | 19th c. accompaniments (Schubert, Schumann, Brahms...), moderate density |
| OpenScore String Quartets | 116+ scores | CC0 | not piano |
| **Mutopia** | 2 124 pieces, LilyPond source, PDF, MIDI | PD or CC (mostly CC; BY or BY-SA per piece) | some piano (counts not stated); native for LilyPond |
| KernScores / humdrum-data | many piano sets (Beethoven, Chopin, Mozart, Scarlatti, Joplin) *(unverified list)* | per collection; MuseData files forbid commercial derivatives; others unknown | yes, but license unclear: ideas only |
| GrandStaff (from KernScores) | 53 882 kern systems | MIT on HF, but its source licenses are not clear | yes (Chopin, Beethoven...) |
| ASAP | 222-236 scores (MusicXML), 1 067 performances; Bach to Scriabin incl. Chopin, Liszt, Rachmaninoff | **CC BY-NC-SA 4.0** | yes, the densest set: evaluation / ideas only |
| MAESTRO | performances only (MIDI, audio), no scores | CC BY-NC-SA 4.0 *(not read)* | no score |
| MuseScore.com dumps | millions | copyright of each uploader | exclude |
| **our own `.ann` (Phase 3)** | ~3 300 crops planned, 60 today | the user's own | exactly our textures |

## 3. Questions 5 and 6: labels on real crops from a symbolic truth, and pseudo-labels

**Alignment at the level of measures and systems is solved; at the level of notes in a print it was not published as an automatic method.**
Waloschek, Hadjakos and Pacha (ISMIR 2019) detect measure boxes (78.7 % AP at IoU 0.5:0.95) and align measures across editions by DTW over
learned embeddings: 14 errors in 3 079 pairs (99.5 %). The bootleg-score work (Tanprasert et al., ISMIR 2019) aligns MIDI to IMSLP piano scans
through notehead blobs: a DeepScores-trained deep-watershed head detector, fine-tuned on about 2 200 heads from 30 hand-labelled real pages
(training mAP 0.42), then a DTW variant; fine-tuning lowered the alignment error at 1 s from 4.0 % to 2.7 %. OLiMPiC drew system boxes by hand
on 200 scores; OSSQ-OMR (2026) spent over 100 hours re-editing MuseScore sources so that each render matches its IMSLP scan, and then trusted
the alignment at system and part level. MusiCorpus (2026) and MUSCIMA++ annotated boxes by hand. No work was found that uses CTC or attention
alignments of a sequence model as a localiser for OMR; the CTC OMR papers note that CTC frame positions are not reliable symbol positions.
In scene-text OCR, transcription-only training (TTS 2022, WeCromCL 2024) is reported "competitive with fully supervised" (abstracts; no
numbers read): it works there because each word is a separable blob, which a beam group is not.

**What this means for us (our reasoning, not a published result).** Our truth is far richer than a MIDI or a transcription: for each
notehead it gives the pentagrama and the staff place, so **y is known to within a fraction of a staff space** once the segmenter gives the
five lines; the columns are ordered left to right, and the beam counts per side of every stem are known. The only unknown is the x of each
column, which is a 1-D monotone alignment. The simplest method that works when the print spacing differs from any render is therefore not
image registration of a render but a **dynamic-programming alignment of the columns onto x**: score each candidate x for a column by the sum of
a head-likelihood map at (x, y(place)) for all its heads (the baseline's head map at first, a synthetic-trained one later), with a minimum gap
and order; then snap each head to its local peak, find the stem on the known side from vertical runs, and follow the beams between stems with
the known count (so "two beams that look like one" get two polygons), accidentals in the known left band. Accept the crop only when every head
scores above a threshold and the labels, read back by the rule assembly, reproduce the `.ann` exactly. Expected localisation: head centres
within about 0.25 staff space (6 px) on accepted crops *(assumption to measure)*; the risk is a systematic bias, so 50 accepted crops must be
checked zoomed (memory rule "check drawings zoomed").

**Pseudo-labels and self-training.** No OMR paper found that self-trains a detector on unlabelled real scans with a reported gain. The close
results: unsupervised synthetic-to-real adaptation by BatchNorm-statistics alignment on mensural staves (Luna-Barahona et al., ISMIR 2024)
cut SER by 14 % to 66 % relative per corpus (one corpus 77.6 % -> 0.9 %); Transcoda pre-trains a masked autoencoder on ~200 000 unlabelled
IMSLP pages; Tuggener's ensemble of 20 cycles gave 46.7 % vs 37.9 % AP single model on real pages; Smashcima shows replaying synthetic with real
gives the best result. Our case is easier than classic pseudo-labelling because the truth is known: a pseudo box is kept only if the reading it
produces equals the truth ("verified pseudo-labels"), so label noise comes only from localisation, not from content. Two models trained on
different renderers (Verovio vs LilyPond fonts) that agree on a box add a second filter. Noisy-student style rounds (teacher -> accepted
crops -> student with stronger noise) are standard; no published number for OMR was found.

## 4. Recommendation for our generator and data plan (question 8)

**Renderers.** First Verovio (MEI written from `.ann`, LGPL, fast, SVG ids, ossia). Second LilyPond for the old-plate fonts and its spacing,
added after the transfer test passes. Not MuseScore (GPL GUI program, SVG classes unverified, no gain over the two).

**Fonts.** Verovio: Leipzig, Bravura, Leland, Gootville, Sebastian, Eugene, Punzón (all OFL; check glyph coverage of Eugene/Punzón, Bravura as
fallback). LilyPond: Emmentaler, Beethoven, Haydn, Profondo, Scorlatti, Paganini (OFL); Gonville after its license is read. No handwritten
fonts, no GPL Cadence, no commercial MTF/Norfonts unless the user buys them and their EULA allows ML training.

**Content.** (1) Our own `.ann` rendered back, with mutations that keep it valid: transposition by staff steps, accidental swaps, figure and
dot swaps, regrouping of beams (6 = 3+3, 4+2, short one-note beams), moving a head to the other hand's staff, grace and cue variants, clef
changes inside groups, added ossia / octava / trill. (2) A procedural generator for the 100 subsections, weighted to the baseline's error map
(4.1). (3) PDMX `no_license_conflict` piano parts filtered for density, and OpenScore Lieder (CC0) accompaniments, cut to 1-3 compases.
(4) Distractors drawn but labelled as ignore classes: fingering digits, text with "o" and "0", dynamics, slurs, staccato, pedal, tuplet
brackets, rests. ASAP, KernScores, NIFC: evaluation and ideas only.

**Geometry and labels.** Render a whole línea, cut compases with the Phase 1 segmenter at 24 px per staff space (same framing and margins as
the real crops). Write per crop: the `.ann` (same format as the real truth, so `lab.bench` runs on synthetic too); head boxes and centres with
kind (black, half, whole, grace, cue), staff place and pentagrama; stems as segments with side; one polygon per beam line with grupo id and
level; accidentals with box and anchor (sharp box, flat bowl, natural box); ledger lines; clefs, key signatures, bar lines, tuplet numbers,
octava, trill; and class masks (recolour by class through `svgCss`, rasterise) so the baseline's two 3.5 M segmentation nets can be retrained
unchanged. Store as COCO JSON + PNG masks under `/mnt/ssd2/aimpromptu/ocr/`, never in git.

**Distortions (match our two sources).** 1-bit Google Books path: render grey at 2-4x, ink spread (Gaussian blur sigma 0.3-1.2 px at target
scale), threshold at a random level 0.35-0.65 so thin staff, ledger and stem lines break and hollow heads or flats fill, per-line thickness
jitter, rotation within +-0.5 deg, ocrodeg-style local warp and page curl, speckles and small blobs, bleed-through (a mirrored real or
synthetic page at low contrast before thresholding), then the same downscale as the real pipeline. Grey Paderewski path: no threshold, paper
texture from real blank margins of train-split pages composited with "keep the darker pixel" (ScoreAug), Augraphy InkBleed / Letterpress /
BadPhotoCopy / JPEG. Tune the parameters by matching simple statistics of real train crops (stroke-width histogram of staff lines and stems,
black-pixel ratio, connected components per staff space), not by eye.

**How many, how to mix.** Start with 20 000 synthetic crops (enough for the test below; OLiMPiC trained on 17 945 systems), grow to 100 000-
200 000 if the curve still rises (Transcoda 310 k, DeepScoresV2 255 k pages). Pretrain on synthetic, then fine-tune on synthetic + accepted
real crops with real oversampled to about half of each batch (OLiMPiC/Smashcima 1:1 replay; SMT++ decays the synthetic share 0.9 -> 0.2).

**Labels on the 3 000 real crops.** The column DP of section 3, run first with the baseline's head map, then with the synthetic-trained
model, keeping only verified crops; failures go to the LLM review queue (Phase 3 tools) or are left as symbolic-only samples for sequence
models. Repeat 2-3 rounds; the acceptance rate per subsection is itself a metric of transfer.

**Do not.** Do not generate full pages (we read crops). Do not use AGPL AlbumentationsX, GPL fonts, NC corpora or MuseScore.com dumps for
training. Do not start with unsupervised domain adaptation (36.0 -> 48.9 vs 56.5 for augmentation). Do not use CTC or attention maps as
boxes. Do not train on DeepScoresV2 as the main set (clean modern pages, page scale, classes that ignore our distinctions); it may pretrain.
Never render or align anything from the test PDFs.

**Order to build.** (1) `.ann` -> MEI -> Verovio -> crop, boxes, masks, `.ann` back; check on the 60 accepted crops that every render
re-reads to its own `.ann` with the baseline on clean images. (2) The degradation module with the statistics check. (3) The transfer test.
(4) The real-crop alignment with the baseline head map. (5) More fonts, mutations and the procedural generator. (6) LilyPond second renderer.
(7) PDMX / Lieder content. (8) Self-training rounds.

**The cheapest early test (2-3 days).** Train only the head-map net of the baseline (same 3.5 M architecture, same targets) on 10 000
synthetic crops in two variants, clean vs degraded, two fonts. Plug each into the baseline pipeline in place of its own head net and run
`lab.bench` on val: compare `accuracy (notas)` with the baseline's 0.930 and the share of real crops the column DP accepts. If the degraded
variant is within 2-3 points of the baseline's real-trained net, synthetic transfers; if clean and degraded are far apart, the degradation
module is where the work goes (as OLiMPiC and Transcoda found).

## 5. Risks and what could not be verified

- Spacing: Verovio and LilyPond space more evenly than 19th-century plates; the column DP absorbs this for labels, but a model trained only on
  renders may over-trust regular spacing. Mitigate with random `spacingLinear/NonLinear` and real fine-tuning.
- JBIG2 lossy compression can replace a glyph by a similar one (symbol substitution); it is not modelled by any library found.
- Verovio's handling of `@breaksec` sub-groups and of one head with two stems in two layers was not checked; nor which fonts the current
  Python wheel bundles (develop bundles only Leipzig and Bravura; Transcoda used five fonts with 6.0.1).
- Not read at the source: the license of Gonville, of ocrodeg, of Leland's repo; MuseScore SVG class names; the GrandStaff camera operations;
  the PDMX dataset license (paper inconsistent: CC BY vs CC0/PD); MAESTRO and KernScores licenses; the DeepScoresV2 font names.
- The OpenLilyPondFonts are LilyPond-format; using them in Verovio needs a SMuFL remap (not checked). Eugene/Punzón glyph coverage
  (Eugene 1.25: 574 glyphs) may miss rare symbols, which then fall back to Bravura and mix looks.
- The localisation accuracy of the column DP and the transfer numbers above are assumptions until the test of section 4 runs.

## 6. Sources

- DeepScores v1: https://ar5iv.labs.arxiv.org/html/1804.00525 (read at the source)
- DeepScoresV2: https://zenodo.org/record/4012193 (read at the source); ICPR PDF https://srv-clst-301-data66.zhaw.ch/bitstream/11475/20647/3/2020_Tuggener-etal_DeepScoresV2-dataset-and-benchmark_ICPR.pdf (search snippet only)
- Tuggener et al., Real World Music Object Recognition, TISMIR 2024: https://transactions.ismir.net/articles/10.5334/tismir.157 (read at the source); code https://github.com/raember/s2anet/tree/TISMIR_publication (search snippet only)
- OLiMPiC: https://arxiv.org/html/2403.13763 (read at the source)
- SMT++ full page: https://arxiv.org/html/2405.12105v4 (read at the source)
- GrandStaff: https://grfia.dlsi.ua.es/sheet-music-transformer/ (read at the source); https://link.springer.com/article/10.1007/s10032-023-00432-z (search snippet only)
- homr Training.md: https://github.com/liebharc/homr/blob/main/Training.md (read at the source)
- DoReMi: https://arxiv.org/pdf/2107.07786 (read at the source, PDF text)
- Legato: https://arxiv.org/html/2506.19065 (read at the source)
- Transcoda: https://arxiv.org/html/2605.10835 (read at the source)
- Smashcima for manuscripts: https://arxiv.org/html/2606.09479 (read at the source)
- MusiCorpus: https://arxiv.org/html/2605.18436 (read at the source, first 100 000 characters)
- OSSQ-OMR: https://arxiv.org/html/2608.10978 (read at the source)
- Verovio: https://github.com/rism-digital/verovio, CHANGELOG.md, fonts/ folder; https://book.verovio.org/advanced-topics/smufl.html; https://book.verovio.org/toolkit-reference/toolkit-options.html (read at the source)
- MEI beamSpan: https://music-encoding.org/guidelines/v5/elements/beamSpan.html (search snippet only); Verovio 6.0.0 ossia: https://zenodo.org/records/18403240 (search snippet only)
- LilyPond SVG output: https://lilypond.org/doc/v2.25/Documentation/notation/alternative-output-formats (read at the source); grob-name class engraver: https://lists.gnu.org/archive/html/lilypond-user/2021-06/msg00252.html (search snippet only); replacing the notation font: https://lilypond.org/doc/v2.25/Documentation/notation/replacing-the-notation-font (search snippet only)
- MuseScore: https://handbook.musescore.org/appendix/music-fonts (read at the source); SVG class proposal https://musescore.org/node/86686 (search snippet only); command line https://musescore.org/eu/node/329750 (search snippet only)
- SMuFL font list: https://www.smufl.org/fonts/ (read at the source)
- Eugene: https://github.com/mikkopatama/eugenefont (read at the source); Punzón: https://forums.steinberg.net/t/punzon-my-second-smufl-compliant-music-font-project/1037193 (read at the source)
- OpenLilyPondFonts: https://github.com/OpenLilyPondFonts, /beethoven/blob/master/FONTLOG.md, /haydn, /scorlatti, /profondo, /paganini, /cadence (read at the source)
- Bravura: https://github.com/steinbergmedia/bravura (read at the source); Sebastian: https://github.com/fkretlow/sebastian (search snippet only)
- Emmentaler license: https://metadata.ftp-master.debian.org/changelogs/main/l/lilypond/stable_copyright and https://tug.ctan.org/macros/unicodetex/latex/lilyglyphs/fonts/FONTLOG (search snippet only)
- Gonville: https://www.chiark.greenend.org.uk/~sgtatham/gonville (fetch failed); https://github.com/rvilarl/gonville (read, no license text); Gootville OFL: https://sources.debian.org/data/main/m/musescore/2.0.3%2Bdfsg1-2/fonts/gootville/readme.txt (search snippet only)
- OFL FAQ: https://openfontlicense.org/ofl-faq/ (read at the source)
- Augraphy: https://github.com/sparkfish/augraphy (read at the source); ocrodeg: https://github.com/NVlabs/ocrodeg (read at the source)
- DocCreator: https://www.labri.fr/en/valorisation/logiciels/doccreator (search snippet only)
- AlbumentationsX licensing: https://albumentations.ai/blog/2025/01-albumentationsx-dual-licensing/ and https://albumentations.ai/docs/faq (search snippet only)
- ICDAR/GREC 2013 staff removal: https://hal.archives-ouvertes.fr/hal-01006096 (search snippet only)
- Waloschek, Hadjakos, Pacha, ISMIR 2019: https://archives.ismir.net/ismir2019/paper/000014.pdf (read at the source, PDF text)
- Bootleg score, Tanprasert et al., ISMIR 2019: https://archives.ismir.net/ismir2019/paper/000008.pdf (read at the source, PDF text)
- Luna-Barahona et al., ISMIR 2024: https://ismir2024program.ismir.net/poster_45.html and https://zenodo.org/record/14877375/files/000050.pdf (read at the source)
- CTC localisation remark: https://www.mdpi.com/2076-3417/8/4/606 (search snippet only)
- TTS weakly supervised text spotting: https://arxiv.org/abs/2202.05508 (abstract only); WeCromCL: https://arxiv.org/abs/2407.19507 (search snippet only)
- PDMX: https://arxiv.org/html/2409.10831 (read at the source); Zenodo https://zenodo.org/records/15571083 (search snippet only)
- OpenScore Lieder: https://github.com/OpenScore/Lieder (read at the source)
- ASAP: https://github.com/fosfrancesco/asap-dataset (read at the source)
- Mutopia: https://www.mutopiaproject.org/ (read at the source)
- KernScores license: https://code.soundsoftware.ac.uk/hg/kernscores-utf8/file/tip/classical/bach/brandenburg/LICENSE (search snippet only); https://kern.humdrum.org/ (fetch failed, 503)
