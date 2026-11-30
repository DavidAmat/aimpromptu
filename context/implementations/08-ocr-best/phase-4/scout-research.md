# Phase 4 scout: what the research repository already did (poc-aitu-research)

Read-only scout, 2026-11-30. Paths are relative to `/home/david/Documents/projects/music/poc-aitu-research` ("R:"). "RP" = `context/implementation-plans/02-reading-pdf-sheets/`.
Line numbers are those of the file read. Things I infer are marked (inference); things not written anywhere are marked "not found".
The earlier reader = implementation 07 = the research packages `aitu_omr` (R:`src/aitu_omr/`) = `aitu_research/omr` (the research copy). All of it is a rule-heavy pipeline around two small U-Nets, with no end-to-end model.

## 1. The earlier state of the art study (RP/research/01-state-of-the-art.md, 02-first-tries.md, 03-copisteria-errors.md; 2026-11-03)

Compared on 5 fixed items (2 synthetic: syn1 Verovio render of NIFC kern, syn2 made-up passage; 3 real Chopin scan pages: Nocturne p.9, Etude p.19, Mazurka p.107; 02-first-tries.md:9-15). Score = notes found in reading order against the truth (kern of another edition for the pages, so a lower bound; :21-26). Then a second, bigger baseline on 48 dev passages (R:`reports/02/phase-05.md`:19-60).

| tool (license) | syn1 / syn2 | Nocturne / Etude / Mazurka (recall) | beams, 8va | s per page | verdict (file:line) |
|---|---|---|---|---|---|
| copisteria 28m (Apache-2.0, detector 270 classes + 2M context transformer, 31 800 PDMX pages rendered) | 100 / 94 | 93 / 84 / 98 | beams yes, 8va in part | GPU 1.4, CPU 6 (2m model: CPU 1.7) | best open tool; user rejected it anyway: overrides the print with a learned context (tuplets, 8va extent, clef position, alterations) (03-copisteria-errors.md:8-14, 58-61) |
| homr 0.7.0 (AGPL, transformer per staff) | 98 / 86 | 74 / 73 / 97 | no beams, no 8va in its vocabulary | GPU 4-5.5, CPU 8-11 | onsets drift between hands (02-first-tries.md:55-59) |
| Audiveris 5.11 (AGPL, rules) | 98 / 54 | 11 / 23 / 91 | beams yes | CPU 9-12 | fails on mid-piece pages with no meter, clef misread (:60-63) |
| SMT full page (MIT, end-to-end) | 0 / 0 (system model repeats a token) | 62 / 69 / 62 | yes | GPU 55-95 | invalid kern (spines), too slow; its real-scan fine-tuned models are gated (:64-66, 102) |
| Transcoda 59M (AGPL code, CC BY weights, Verovio-synthetic only) | 100 / 66 | 65 / 45 / 50 | too many 8va | GPU 3-6 | perfect on clean Verovio, weak on scans: synthetic-only does not transfer (:67-68) |
| Zeus / OLiMPiC (MIT, TF 2.12) | 30 / not read | 54 / 20 / 63 | no | CPU 0.5 per system | LMX to MusicXML failed on 8 of 18 systems (:69-70) |
| oemer, Legato (Llama 11B, gated), Legato 2 (not released), Qwen-like VLMs, closed tools | not run | | | | oemer superseded by homr; Legato needs the whole GPU; VLMs 12-20 % of notes (01-state-of-the-art.md:115-122, 94-96) |

- Published numbers copied (not measured by the research): Audiveris OMR-NED 62.6 % Polish piano; homr 15.3 % (own scorer) / 48.3 % (musicdiff); copisteria 31.5 % Polish piano; SMT full-page SER 25.8 % after fine-tuning, 65.4 % zero-shot; Transcoda 64.0 % Polish; Legato 44.3 % IMSLP (01-state-of-the-art.md:9-24). Scorers are not comparable (:24-26).
- Baselines on 48 dev passages, F1 notes (phase-05.md:23-45): copisteria 28m 84.8, 2m 78.1, homr 75.4, Audiveris 55.3; beam groups exact 64.8 / 46.9 / 1.8 / 27.2; clef changes found 31.6 / 36.8 / 68.4 / 0; only "figure right" (97.4, copisteria) reached its 95 % target.
- Datasets listed (01-state-of-the-art.md:98-108): GrandStaff 53 882 systems (MIT), OLiMPiC ~1 400 real IMSLP systems (CC BY-SA), Polish Scores 112 real pages with kern, SMB 685 pages, DeepScoresV2 255 k rendered pages (CC BY 4.0, boxes), PDMX 250 k MuseScore scores (CC BY 4.0).
- Conclusion (03-copisteria-errors.md:8-14, 63-80; 02-first-tries.md:89-91): copisteria sees almost every head but a learned context and a per-voice rhythm decoder override the print. User decision 2026-11-03: **build our own reader**, with onsets from vertical alignment, tuplets only where a digit is printed, 8va/clef/alteration by position, hand = printed pentagrama. The three tools stayed as comparison columns.
- Not in the study: any 2026-11-30 look at newer work (the study is dated 2026-11-03). The PDF scans were 1-bit, 23 to 102 px per staff space (RP/research/00-inventory.md:9-12, 40-46).

## 2. Tried and dropped

| what | result | why dropped / replaced | file |
|---|---|---|---|
| Use copisteria as a part (detector, staves) or whole | best open tool, 84.8 F1 dev | user rejected its context overrides; "use parts of copisteria" closed | 02-first-tries.md:89-91; 03-copisteria-errors.md:8-14 |
| End-to-end models (SMT, Transcoda, Zeus, Legato) | 45-69 % recall on real pages; SMT 55-95 s per page | slow, invalid output, synthetic-only training does not transfer to scans; gated/unreleased weights | 02-first-tries.md:32-40, 102-104 |
| Rules instead of a network for heads | heads 86.98 % found, 445 false vs network 99.26 %, 5 false; level 70.05 % vs 96-97 % | network chosen for heads, signs, flags, rests, clefs; rules kept for octava lines only | reports/02/phase-07.md:58-71, 54, 113-122 |
| Network for octava lines | real "8" scores 0.04-0.5; line mask IoU 20.7 % | rules (rows of small marks): 240 of 243 real lines found with an 8, 9 of 9 dev extents; but only 22 of 29 on synthetic with 34 false | phase-07.md:95-104 |
| Network masks for arpeggio, tuplet bracket | IoU 0.63 % and 0 % | not delivered, not needed for notes | phase-07.md:121 |
| Tie vs slur by network | one `curve` mask IoU 78.98 %, tie-vs-slur IoU 0.37 % | one mask; ties decided later by head-end rules | phase-07.md:122 |
| Stretch crops in x (a3) | key signatures on real pages 13.6 % (no gain vs a2 12.7 %) | real labels used instead (a4: 93.6 %) | phase-07.md:24-31 |
| Size by head width | real small heads 36 of 38 vs network 33 of 38, but 204 big heads read small on test7 vs 0 | kept the network; width only a feature | phase-07.md:125 |
| Dropping narrow beam pieces against accents | level 97.69 % to 96.62 % | not applied | phase-07.md:126 |
| a5 / a6 fine-tuning for key-change naturals | a4 read 12 of 78 held naturals; a5/a6 read 78 but made judged real bars worse (a5: 25 changed (6 right bars), 7 passages worse) | kept a4 + a6's alteration maps only (`Pair`): 8 changed (3), 1 passage worse (P058) | reports/02/phase-09.md:84-103 |
| Short-pentagrama rule by seen share | real ones down to 0.47, false up to 0.59; 1 real staff lost (regression 99/100) | partner rule: 0 real lost | reports/02/phase-06.md:98, 108-123 |
| Text: network `text` mask; docTR; CRAFT; EAST; Surya (barred above USD 5 M) | the network mask has no margin (letters 0.12-0.23 vs real small head 0.119); PDF text layer empty (1 of 1 407 pages) | PP-OCRv6 small (Apache-2.0, ONNX 9.9 MB) plus 3 sieves | reports/02b/phase-05c.md:21-34, 132 |
| Reading each page twice to vote the bar length | 1.12 s per page | `prepare/finish` split, same numbers, 0.934 s | reports/02/phase-08.md:104 |
| Faster trill settings | not stated | dropped for no gain; speed left open | reports/02b/phase-05d.md:161-163 |
| Rule "as many signs a head as possible" | looks better on passages, worse on pages (stray peaks) | one-at-a-time assignment | reports/02b/phase-03.md:95 |
| Training in 02b | user chose no training (2026-11-11); 30 px prints keep 8-9 level errors per 99 samples | rules only | reports/02b/phase-02.md:105-113 |
| Archived as minor by the user (not worked on) | tuplets with no printed digit, ties from hairpins/slurs, state of the previous page | largest causes of time errors | RP/02b-plan.md:935-941; reports/02/phase-09.md:193 |

## 3. How the two networks were trained (symnet-a4, symnet-a6)

- **Architecture** (R:`src/aitu_omr/symnet.py`:1-13, 24-34; phase-07.md:11): U-Net, width 24, 5 levels (widths 24, 48, 96, 192, 288), Conv3x3-BN-SiLU x2 per block, stride 16 (about 12 staff spaces of context), 3.5 M parameters, files 14 065 759 bytes. Fully convolutional, tiled at inference (tile 1536).
- **Input**: 2 channels at **20 px per staff space**: the grey page, and the page without staff lines/ledger lines (from the rule-based `staffs.py`). Page size normalised per PDF before (README.md:25-30).
- **Output, 26 centre maps** (Gaussian peaks sigma 1.6 px): `head_black, head_half, head_whole, head_black_small, head_half_small, dot, staccato, acc_sharp, acc_flat, acc_natural, acc_dsharp, acc_dflat, rest_long, rest_4, rest_8, rest_16, rest_32, clef_g, clef_f, flag_1, flag_2, flag_3, timesig, ottava_number, tuplet_number, finger`; **10 mask maps**: `head, stem, beam, flag, barline, curve (ties+slurs), ottava_line, tuplet_bracket, arpeggio, text`. Peaks are searched per family (head family, accidental family...) (symnet.py:24-34).
- **Training data**: purely synthetic, `train7` = 6 000 sample images with exact symbol boxes (plus `rests7` 800), tracked in R:`RP/dataset/synthetic/train7/` (542 MB: img 244, nl 226, boxes 65, samples.jsonl 8.6 MB). 50 % real Chopin kern passages (NIFC, 1-4 bars, pieces of the test works excluded), 50 % made-up (13 kinds); renderers bars 0.4 / Verovio 0.4 / frames 0.2; 5 fonts; 5 scan-like sizes (see section 4). One sample is a passage of 1-4 bars, not a full page (sets.py:36-45, 73-90; make.py kinds).
- **Real labels, only for a4 and a6 on alterations**: a4 = 780 real key-signature crops (the key of each work is known, signs found in the ink without a network, 2 of 3 works; third kept for measure), mixed 25 % of each batch, loss only on alteration maps inside the zone (phase-07.md:29-33). a6 = fine-tune of a4 with Verovio key signatures boxed (bug fix: 0 of 219 Verovio samples had key-signature labels, phase-08.md:100) and new real labels: key changes (90 pentagramas, 438 signs, 142 naturals; `real_changes.py`) and 57 chords / 64 naturals (`real_accs.py`) (phase-09.md:63-64). No pseudo-labels from a model, no hand-labelled boxes.
- **Loss and optimiser** (experiments/02-E07-symbols/train.py:57-66, 102-118; phase-07.md:29): CornerNet-style focal loss on centre maps (rarity weights 1/max(n,20)^0.75) + 10 x weighted BCE (pos_weight 3) on masks; AdamW lr 2e-3, wd 1e-4, OneCycle (5 % warm up), fp16 autocast, batch 12, random crops 448 px, 6 loader workers.
- **Runs** (phase-07.md:22-29): a1 train7 12 000 steps (27 min); a2 + rests7 + `split_dots`, from a1, 14 000; a3 x-stretch 0.7-1.15, 12 000 (no gain); a4 + real key signatures, 8 000. **About 1.7 h of GPU in all**, RTX 4090 24 GB (RP/02-plan.md:51); sets built in 12 min with 6 workers (README.md:35). a5: 8 000 steps lr 1e-3; a6: 4 000 steps lr 3e-4 from a4 (phase-09.md:90-91).
- **a4 vs a6**: same architecture and size. a6 = a4 fine-tuned on corrected Verovio key-sign boxes + real key-change/accidental labels. a4 misses the naturals of key changes and Verovio-style key signatures; a6 loses split double flats and adds weak signs. The reader uses a4 for everything and a6 only for alteration peaks a4 lacks (a4 sure at score >= 0.3 stays; a6 sign >= 0.4 added): `symnet.Pair`, `union_signs` (phase-09.md:96).
- **Weights**: R:`data/derived/omr/symnet-a4.pt`, `symnet-a6.pt` (14 MB each, git-ignored) and the text detector `ppocr-v6-det-small.onnx` (9.9 MB, Apache-2.0); fingerprints in `src/aitu_omr/models.json`.
- **Scripts**: R:`experiments/02-E07-symbols/` (`build_train.sh`, `prepare.py`, `train.py`, `real_keys.py`, `real_changes.py`, `real_accs.py`, `evaluate.py`, `measures.py`, `guarded.sh` for the machine heat).
- **Training-data findings that matter**: synthetic training did not transfer to key signatures (real flat scored 0.02, 0.53 after stretching); the network learned the context of its fonts (phase-07.md:31). Cost of mixing real labels: flat precision 99.61 to 97.87 % on test7 (:33). Verovio's key-signature labels were missing, probably a main cause (phase-08.md:100).
- Network quality (phase-07.md:35-54): test7 (400 samples, unseen works): heads 99.99 % found, 0 false, step 100 %, small-head size 99.79 %, level 96.39 %, notes-in-beam-group 94.09 %. 48 dev passages: heads 99.26 % (9 not found), beams/flags right 97.69 %, dots 95.83 %, alterations 95.12 %, clef changes 19 of 19. Time: network 0.171-0.26 s per page on the 4090; **CPU 11.06 s per page (network 9.75 s)** (phase-07.md:108; final.md:172-174).

## 4. The synthetic page generator (R:`src/aitu_research/omr/synth/`, `mei.py`)

- **Not pages**: one sample = a passage of 1-4 bars (one or a few systems), 2 000 (`v1`), 6 000 (`train7`), etc. No full page layout, no multi-system page of the user's editions.
- **Music**: 50 % from real kern (NIFC Chopin, `real.py`:32-93, with held-out works), 50 % made up by 13 kind generators (ledger, figures, beams, chords, graces, clefs, alterations, keys, octava, tuplets, two voices, ties, repeats; `make.py`:211-477, plus rests). Casuistic tags 1-14 per sample (sets.py:107-115).
- **Engines** (draw.py:1-20, sets.py:45): (a) "bars" engine = the plan-01 own engraver (Verovio drawing rules, Leipzig glyphs) 40 %; (b) Verovio through MEI written by `mei.py` (5 fonts: Leipzig, Bravura, Leland, Petaluma, Gootville) 40 %; (c) "frames" engine = the app's own sheet engraver 20 %. Rasterised with `resvg_py` (draw.py:813-822). (a) and (c) are the research's own code (`aitu_notation`, `aitu_app_sheet`), not in aimpromptu's `ocr/`.
- **Labels** (draw.py:38-43, symnet.py:89-116): exact box per symbol in 41 classes (heads by kind and small, stem, beam, flag, ledger, dot, rest, accidentals, key-signature signs, clefs, timesig, barline, ottava number/line, tuplet number/bracket, grace slash, tie, slur, finger, dynamic, pedal, staccato, ornament, arpeggio, text, brace, staff line), plus the truth note key of each head and "of" for accidentals; symbolic truth = F1 bars text + ties. Pixel masks are made from the boxes and the ink, so stems/beams/curves lose the pixels of heads. Truth is onsets only; tied notes are drawn but not in the truth.
- **Distractors** (sets.py:57-68; draw.py:340-432, 473-545): fingering digits (70 % of the "distract" samples), 1-3 slurs, 1-2 dynamics, pedal marks, staccato dots (25 %), repeats (5 %, Verovio), arpeggio; no running text/words (`text` class exists for dynamics, pedal, braces). Fingering on made-up passages is random digits 1-5 on 40 % of notes. Mixed small/big heads on one beam (`mix_small` 15-40 % on 15 % of samples), dotted octava lines (50 %).
- **Print size variation**: head_scale 0.9-1.2, line_scale 1.8-3.0, stem_scale 1.0-1.8; drawn at 16/20/24/30/40 px per staff space with weights 0.10/0.15/0.25/0.25/0.25 (sets.py:44, 57-62), then reduced to 20 px.
- **Noise model** (degrade.py:1-62): blur sigma 0.3-1.1 x scale, rotation +/-0.35 deg (stress 0.6), bend 0-0.12 staff space, specks 0-30 per 100 000 px, holes 0-300 per 100 000 ink px, threshold 0.42-0.66, soften 0.25-0.6, "rough" grey noise (ragged old plates, 70 % of train7, 0.04-0.2). Calibrated on 34 real pages: line thickness 3.2 px real vs 2.9 synthetic, stem 3.0 vs 3.0, edge pixels 0.40 vs 0.20 (R:`experiments/02-E03-reading-model/README.md`:76-83). Real scans were 1-bit; no paper texture, no show-through, no photo perspective.
- **Speed**: not found as a per-sample figure. `train7` (6 000 samples: build, render, no-lines images) took about 12 minutes on 6 workers (experiments/02-E07-symbols/README.md:35) = roughly 0.1 s per sample per core at wall clock 0.12 s (inference from that line, includes `prepare.py`).
- **How it runs**: `uv run python -I -m aitu_research.omr.synth.sets build <set>` (writes tracked `samples.jsonl`: seed, style, degrade params, truth) then `... sets images <set> --workers 6` (img/, boxes/ ignored by git; deterministic from the seed), then `experiments/02-E07-symbols/prepare.py <set>` for the no-lines image (sets.py:9-10).
- **Installed engines**: Verovio **6.3.0** Python wheel in R:`.venv` (`verovio-6.3.0.dist-info`; pyproject.toml:7 asks `verovio>=4.3`; uv.lock:1356). Command: `uv run python -c "import verovio"` (there is no `getVersion` in the binding). Verovio 6.3's Humdrum export segfaults (R:`reports/02/phase-03.md`:60). **LilyPond: not installed** (`which lilypond` empty); never used. Licenses of Verovio (LGPL) and of the five fonts: not found in the research.
- **Gaps seen by the research**: no labels on Verovio key signatures for 40 % of samples (fixed phase 9); `v1-00060` image changed after a box rebuild, cause not found; Verovio gives one box to the dots of a chord (`split_dots`); no tuplet-bracket or arpeggio quality masks.

## 5. The reader's errors by step (final measure on 33 held-out passages, 975 notes, R:`reports/02b/final.md`; plus phase reports)

Overall: notes found 98.0 % (test 92.4 before 02b), time between onsets 96.8 %, figure right 99.5 %, exact beam groups 89.3 %, 17 of 33 passages without error, 16 passages with 23 errors (final.md:61-82, 113-122). On 33 pages the reader is **1.49 s per page on the GPU** (final.md:172-174).

| step | measured | cause given |
|---|---|---|
| Staff lines | 2 000 of 2 000 pentagramas and systems right on v1, line error mean 0.0105 staff space; stacked pages 332 of 333 (phase-06.md:66-73, 123); 3 real traps (3 ledger lines read as a pentagrama 3 lines too high, small staffs, broken dashes) (phase-06.md:90-103) | rules (line tracking); no held-out error listed |
| Heads | held-out 1 005 heads: 1 lost, 3 invented, 8 wrong size (= the small run of H016 read as decoration) (final.md:98); dev 0/0/0. Lost: a whole note with no stem beside a chord (H025) | new kind; heads never invented from text (0 on 33 pages, 271 sieve heads checked, final.md:146-149) |
| Head size / grace | the 8 wrong sizes are one run of small print in time (H016); decoration precision 60 % (9 of 15) on held-out; P058 (small and big notes on one stem, 4-18 notes) | F1 has no mark for small-in-time; rule `_pins` added (final.md:125-129, 195-198, 223-244; phase-09.md:264) |
| Stems | stems found 98.75 %, right 98.91 %; head-to-stem link 99.62 % (test7, phase-07.md:37); two heads of a chord on two stems given to one stem (H008) | geometry rule |
| Beams, groups | 18 notes in 4 passages differ; exact groups 89.3 % (target 90); on test7 notes-in-group 94.09 %; level 96.39 % (phase-07.md:37); 30 px prints 8-9 level errors per 99 samples (02b/phase-02.md:112) | thin white gaps in a beam, a bracket hook under the beam read as a second beam (H010), a beam over a key change (H001), a pentagrama line under beams (Impromptus p.23) |
| Flags | 4 figure errors in 2 passages (970 head pairs): fingering at a stem tip counted as a flag (H005), two flags across staff lines read as one (final.md:129-131); flags 99.86-100 % P on test7 | rule + network |
| Accidentals | 3 real held-out errors: two small signs that touch a head (scores 0.10, 0.15, floor 0.2; the cause of P058) and a fingering "3" with a bracket read as a double sharp (score 0.39) (final.md:132-133); a4 had read only 12 of 78 held key-change naturals; double flats seen as 2 flats; 5 of 8 sharps lost in a Universal Edition key sign | network misses; small accidentals touching a head are not seen by either network |
| Clefs | clef changes 100 % (6 of 6 held-out, 19 of 19 dev) | works |
| Text | 0 heads in text on 33 pages; before 5c: "o" of "poco rall." became a blanca C7, 3 heads in text on 136 pages | fixed by the text detector (02b/phase-05c.md:9-14, 192) |
| Octava | extents 4 of 5 held-out (one line starts one note late); 9 of 9 dev; 22 of 29 on synthetic with 34 false | rule on dashes pitch (`OCT_PITCH_SS`); sloped Universal Edition lines only partly followed |
| Ties | 13 kept, 4 missed, 1 invented on held-out (76.5 %); curve map holds only 7.7 of ~50 staff spaces on long ties; steep arcs from a flag fail slope test | network curve mask is weak; user accepts small errors in ties |
| Trills | 30 of 32 signs right; 1 "tr" missed (H009); closing small notes at a line end kept (H023); 3 accidentals above signs not read | template + rules |
| Rhythm / order | 143 print-order disagreements in 56 bars (about 2.2 per page); tuplet with printed digit not read (H011); beams printed with loose spacing follow vertical lines (H007); whole notes beside a stem chord get their own time (H025, H028); tuplets with no digit archived: largest cause of time errors | rules: order from vertical lines, no rhythm model |

- The 23 held-out errors by kind: 14 are fixed kinds that return in a new form, 5 new kinds, 3 archived, 1 open (final.md:119-122, 186-188). Lesson stated: every fix was a true rule of print but each kind has more forms than the passages showed.
- Dev numbers lean high: tuned on those passages; the honest measure is test7/held-out (phase-09.md:235).

## 6. Ideas the research wrote down and did not do

- Training a network for small accidentals that touch a head or ledger line, on synthetic pages; it must pass every regression check because "a new network moves every map" (final.md:204-207).
- Synthetic pages with sloped beams of 3 and 4 levels on dark print, beams over pentagrama lines, flags touching a sign, tuplet brackets touching a stem tip; 0.25 GB per 5 000 samples (02b/phase-02.md:112-113).
- One network instead of two; more real double-flat labels (phase-09.md:281-282).
- Tie vs slur by testing the ends of a curve; a head-based level per group instead of per stem (phase-07.md:122, 136).
- Octava: end an extent at the last head or hook; `OCT_PITCH_SS` to ~1.8; count only heads within ~4 staff spaces (phase-07.md:100; phase-09.md:185-188). Seven proposals listed (phase-09.md:185-193).
- Tuplets with no digit, ties from hairpins/slurs, state from the previous page (archived minor, RP/02b-plan.md:935-941).
- Trill speed: fewer candidate windows (05d.md:163); gallery should keep the next note after small runs (final.md:218-221).
- A "regression set per print size" with sizes 16-40 px and a "level" fix for 30 px prints (phase-09.md:59-85).
- Fine-tuning the end-to-end models SMT, Transcoda, Zeus on our synthetic samples "if phase 5 or 9 needs it" (02-first-tries.md:102-104): never done.
- Giving the research code a held-out set of real pages beyond 33 passages; "a later fair measure needs new passages or pages" (phase-09.md:201).

## 7. What can be reused as it is for `aitu-backend/ocr/`

| item | path (R: unless stated) | size | notes |
|---|---|---|---|
| Trained weights a4 / a6 | `data/derived/omr/symnet-a4.pt`, `symnet-a6.pt` | 14 MB each | trained on Chopin-like synthetic + real key labels; the baseline's own networks; already in aimpromptu (`aitu_backend/omr`) |
| Text detector | `data/derived/omr/ppocr-v6-det-small.onnx` | 9.9 MB | Apache-2.0, from RapidOCR 3.10.0 |
| Architecture + target code | `src/aitu_omr/symnet.py` (380 lines: U-Net, `targets`, peaks, Pair) | | CENTRES/MASKS maps; classes differ from the new annotation (no pentagrama/pitch/beam-id output) |
| Synthetic generator | `src/aitu_research/omr/synth/` (draw 822, make 516, sets 272, degrade 182, real 120, tags 101) + `omr/mei.py` (258) | ~2 000 lines | depends on research packages `aitu_notation`, `aitu_app_sheet`, `aitu_research.engrave`, `Reading` and Verovio 6.3.0 (wheel) + resvg_py; draws passages, not pages or aimpromptu's edition style |
| Training script | `experiments/02-E07-symbols/train.py` (focal + BCE, crops 448, AdamW) | | reusable pattern; hyperparameters in section 3 |
| Synthetic data | `RP/dataset/synthetic/train7` 542 MB, `v1` 126 MB, `test7` 37 MB, `rests7` 72 MB, `dev9` 15 MB, `regression` 6.5 MB, 15 `size-p*-h*` sets about 3-4 MB each | images and boxes are git-ignored but present on disk; `samples.jsonl` tracked | boxes in 41 classes at 20 px per staff space; made from Chopin kern (license of NIFC kern not checked here) |
| Real labels | `experiments/02-E07-symbols/out/real_keys.pkl`, `real_changes`, `real_accs`; 90 curated passages `RP/dataset/gallery/` (images, F1 truth) and 33 held-out passages | small | labels on Chopin Paderewski-type scans only; truths written by Opus and reviewed by the user |
| Reader tools | staff lines `src/aitu_omr/staffs.py` (894 lines), `staff_space.py`, `pages.py`, `textboxes.py`, `symbols.py` (1 932), `assembly.py` (1 782), `rhythm.py` (1 311), `trills.py` | | rules tuned on Chopin Paderewski scans; staff-line finder and page normalisation (20 px per staff space, one size per PDF) are the most portable |
| Measures | `src/aitu_research/omr/metrics.py`, `experiments/02-E08-notes`, `02b-E06-final` | | pairing by onset groups; targets listed in final.md:68-80 |
| Real scans | `data/raw/chopin-scans` only 3.1 MB (probe) | | the scan PDFs themselves are outside the repository (inventory:`Chopin PDFs`) |

## What I could not find
- Time per synthetic sample (only the 12-minute total for 6 000 samples with 6 workers); the license of Verovio, of the 5 fonts and of NIFC kern; a CPU time per page after phase 7 (11 s then; the later 02c Phase 1 CPU figure is in aimpromptu, not read).
- Any lilypond use; any use of pseudo-labels from a model; any text/word distractors beyond dynamics, pedal marks and fingering.
- An error count per step that is complete: phase-07 says the causes of the 9 unfound dev heads were not looked at one by one (phase-07.md:72); five final-measure causes were not traced to a rule (final.md:216).
