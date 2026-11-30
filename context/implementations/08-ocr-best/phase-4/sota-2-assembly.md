# 08 Phase 4, task 4.2: state of the art, notation assembly

Only AI agents read this file. Research subagent of the Phase 4 orchestrator, 2026-11-30. Topic: once symbols are detected, how the best
systems of 2024-2026 assemble them (head-stem, beams and their counts on each side, accidentals and dots, chords and columns, two stems on a
head, cross-staff beams, grace/cue notes, staff of ledger notes, clef changes, octava lines). It updates, without repeating, the project's older
study `poc-aitu-research/.../research/01-state-of-the-art.md` (which maps the whole readers; this file looks only at assembly).
Labels: **[src]** read at the source (paper text or code), **[abs]** abstract only, **[snip]** search snippet only, **[unverified]** a number I
did not read at its source.

## 1. Summary

- Learned assembly (notation graph, MuNG) is still a handwritten-music line of work: pairwise CNN (Pacha 2019, edge F1 95.6 % on perfect
  detections, 92.3 % with a detector), pairwise MLP on boxes (Penarrubia 2023, F1 91.9 %), YOLOv8 + MLP (Yang 2024, Match+AUC 95.0). All on
  MUSCIMA++ (handwritten). **No learned-relation result on dense printed piano music was found.**
- The only 2026 learned second stage for piano (Starry / BeadSolver) learns the *order and rhythm* of events (voices, ticks), not the beam
  geometry; chords come from shared stems by rules; numbers only on LilyPond renders; code not released.
- The strongest open readers do **not read secondary beams from the image**: copisteria takes "levels from the note types", homr (unreleased
  branch) keeps only the primary beam state and derives secondary beams and hooks from durations. Neither can express a 3+3 sub-group that the
  durations do not imply. Audiveris reads beams geometrically, but splits a fused double beam only into two (a TODO for three) and its tracker
  has open 2026 issues on lost and fused beams.
- For us the evidence points to: rules for geometry and attachment (they are mature and cheap), **one small learned classifier per stem tip**
  for the beam counts left/right (plus flag/hook/bracket), **one per head** for its attributes (size, hollow/whole, dot), then a consistency
  decoder over each group. A pairwise or graph network is not worth it: it needs pixel-box relation labels we do not have.

## 2. The options

| Name | Year | What it does | Measured results (on what) | License | URL | What we can take |
|---|---|---|---|---|---|---|
| MungLinker (Pacha, Calvo-Zaragoza, Hajič) | 2019 | CNN on a 3-channel 512×256 patch per candidate pair (pairs closer than 200 px) → edge yes/no | P 95.2 / R 96.0 / F1 95.6 % perfect detection; 92.3 % with detector; head→stem 99.5, head→beam 98.7, head→ledger 98.1, head→sharp 97.5, head→dot 96.7 (MUSCIMA++, handwritten) [src] | code MIT | github.com/OMR-Research/MungLinker | The MuNG idea that each beam is its own object linked to heads: per-side counts fall out of it. Not the per-pair CNN (slow). |
| Efficient notation assembly (Penarrubia et al.) | 2023 | MLP on box coordinates + class embedding of two nodes; asymmetric-kernel variant | MLP F1 91.9 % vs CNN 93.0 % (perfect detection); 176 ms vs > 1.5·10⁶ ms per page (~25 min) on CPU; MLP beats the CNN when IoU 0.75-0.85 (MUSCIMA++) [src] | paper CC BY 4.0; code not stated | archives.ismir.net/ismir2023/paper/000020.pdf | Box-only pair features are almost as good as image patches: geometry carries most of the relation signal. |
| Toward a more complete OMR (Yang et al.) | 2024 | YOLOv8 detector, MLP assembler trained on detector output ("pipelined"), soft class labels | detection mAP 84.79 (163 cl.); Match+AUC 95.00 (73 cl.), 87.10 (163 cl.) (MUSCIMA++ v2) [src] | repo has no license file | github.com/guang-yng/completeOMR | Train the assembler on the detector's own (noisy) output, not on ground truth boxes. |
| Musigraph (Baró, Riba, Fornés) | 2022 | Detector + GNN, notehead as root, rhythm/pitch modifiers as leaves | not read [snip] | unknown | doi 10.1007/978-3-031-21648-0_12 | Head-centred star graph = our "unit" view. |
| DETR assembly (Braae, Rusbjerg, MSc thesis) | 2021 | DETR detecting symbols and relations jointly, handwritten | numbers not in abstract [abs] | unknown | projekter.aau.dk (thesis page) | Nothing usable. |
| Starry / BeadSolver (Xu, Li, Hou) | 2026 | Stage 1: heatmaps, chords by shared stem (rules), events with soft hints (division, dots, beam Open/Continue/Close, stem, grace). Stage 2: 3.24 M transformer (BeadPicker) + guided search orders events into voices and ticks | LilyPond test (107 scores, Bach/Chopin/Czerny): perfect measure 83.04 % (rules 56.72 %), beam error 1.03 %, broken beam 2.13 %; no real-scan numbers [src] | code "will be released"; HF space card says `bsd` (weights not stated) | arxiv.org/abs/2604.20522, github.com/FindLab-org/starry | Per-event attribute heads + a constrained search; procedural training data with exact geometry (Lotus: SVG → glyph boxes). |
| copisteria (KobiMusic) | 2026 | Detector (270 classes) with per-note attribute distributions: staff position, stem direction, dots, grace, voice slot; 2 M evidence transformer; beams attached by position, levels from note types | OMR-NED 31.5 % Polish piano scans, 24.7 % notes and rests only [src, README] | Apache-2.0 code and weights | github.com/kobimusic/copisteria | Per-head attribute heads on the detector work at scale; its detector could propose heads/stems. Its beam levels are not read from ink. |
| homr (unreleased branch) | 2026 | Staff transformer; adds beams as the primary beam state only | not measured for beams | AGPL-3.0 (ideas only) | github.com/liebharc/homr (Vocabulary.md) | Shows the limit: secondary beams and hooks "follow from the durations". |
| oemer | 2023 (last push 2025-04) | U-Nets + rules; per stem, scans vertical lines near the tip and counts beam runs (`ceil(width / 0.9 space)`), takes a robust mode | no assembly metric | MIT | github.com/BreezeWhite/oemer | The per-stem scan; also how it fails on fused beams. |
| Audiveris 5.11 | 2026 | Rule engine with a Symbol Interpretation Graph: candidates + support/exclusion relations, graded and reduced | no assembly metric; OMR-NED 62.6 % Polish scans (copisteria's run) [src, README] | AGPL-3.0 (ideas only) | github.com/Audiveris/audiveris | Thresholds in staff spaces (section 3.4), beam-and-hook double candidates, at most two stems per head, the issue list as a test list. |
| LMX (OLiMPiC) | 2024 | Linearized MusicXML: `beam:begin/end/forward-hook/backward-hook`, repeated per beam level | n/a | MIT | github.com/ufal/olimpic-icdar24 | An end-to-end token set that *can* express sub-groups, unlike homr's. |
| DoReMi (Shatri, Fazekas) | 2021 | ~6 400 Dorico-rendered printed pages with MuNG-like relations [abs] | n/a | no license file on GitHub | github.com/steinbergmedia/DoReMi | Printed relations exist, but no license: not for the product. |

## 3. Answers

### 3.1 The notation graph line of work (Q1)

- MuNG (MUSCIMA++): every primitive is a node (notehead, stem, each beam, flag, ledger line, accidental, dot); edges go from the notehead to its
  modifiers. A beam is one object per beam line, so "two beams on the left, one on the right" is read off the beam objects linked to a head and
  their horizontal extents. This is the cleanest representation for our `b<id>=L/R` [src: Pacha 2019 table of pairs].
- Results: Pacha 2019 F1 95.6 % (perfect detection) and 92.3 % (with its detector) [src]; Penarrubia 2023: MLP on boxes 91.9 % vs CNN 93.0 %, the
  CNN costs ~25 min per page [src]; Yang 2024: assembler trained on YOLOv8 output, Match+AUC 95.00 / 87.10 [src]. Musigraph (GNN) and a DETR
  thesis exist but I could not read their numbers [snip/abs]. 2026 MuNG work (Mayer et al., ICDAR 2026; MusiCorpus) is about handwritten
  manuscripts and synthetic data (Smashcima) [abs].
- Do they hold on dense printed piano? **Unknown: none was evaluated on it.** MUSCIMA++ has 140 handwritten pages; the head→beam F1 98.7 % is
  per pair, with perfect boxes. The printed relation set (DoReMi) has no license. A per-pair error of 1-2 % still breaks many full compases
  (our `accuracy` needs every item right).

### 3.2 Rule-based assembly in open tools (Q2)

**Audiveris** (code read, `org.audiveris.omr.sheet.{beam,stem,ledger}`, `sig.*`):
- Beams: on the no-staff image, runs thinner than a stem are removed, median + gaussian blur, morphological closing with a disk "slightly
  smaller than the typical beam height", global threshold, spots. A spot is fitted with top/bottom border lines (max slope tan 1.0, border
  slopes within 0.15). `BeamStructure.splitLines`: when the mean thickness is about twice the typical beam height it splits it into two lines;
  "TODO: what if … targetCount = 3 or more?". Widths between 1.0 and 2.0 staff spaces get **both** a beam and a hook candidate; hooks are 0.7-2.0
  spaces wide and searched only just above/below a full beam. Beams are extended to a stem seed within 1.0 space, merged with aligned beams
  within 1.0 space in x and 0.25 in y. Cue beams: height ratio 0.6, cue notes gathered in aggregates assuming one stem direction.
- Stems: seeds are vertical runs of minimum length with no gap; `BeamLinker` links each beam side and its stumps; `HeadLinker` looks at the four
  corners of each head (oval: stems at bottom-left and top-right). A head keeps **at most two stems** (bottom-left and top-right); a head with no
  stem link is discarded. Head-stem gap ≤ 0.15 space in x, ≤ 0.8 in y, with relaxed "profiles" tried in order.
- `BeamGroupInter`: beams roughly parallel, any two that overlap in x must share a concrete stem; groups are split later around an "alien" chord
  or at a gap with no stem; a group may be multi-staff. `ChordSplitter`: one stem shared by two chords (two voices) is split when the pieces are
  long enough, else kept shared.
- Accidental → head: x gap ≤ 2.0 spaces (3.0 relaxed), y gap ≤ 0.45; dot → head: x 0.25-2.0 spaces, y ≤ 0.8. Ledgers: processed line by line
  outwards from the staff, each accepted line the reference for the next.
- Failures on piano (open issues): #1072 beams never spotted (a short steep beam between close stems, a fused double beam whose grey profile
  still shows two bands) and their ink read as heads; #1021 a sloped, partly fused double beam missed while its twin is found; #1041 the outer
  beam linked only to the outer stems; #171 a beam linked into the second staff; #364 normal and small heads on one chord removed in reduction;
  #50 heads a second apart fused with the stem; #54 two voices on one head read as one symbol; #1095 mixed-value triplets read as plain notes.

**oemer**: groups heads by stem; per group, a vertical scan around the stem tip counts runs in the beam map, `ceil(width / (0.9 space))` per run,
then a robust mode over the scan columns. A two-head group with opposite stems is split into top and bottom. One total count per stem, no
left/right; fused beams are counted by width only.

**homr**: the unreleased branch adds `beamStart/Continue/Stop` for the primary beam; "secondary beams and hooks follow from the durations"; a
beam may cross a bar line or change staff (written in one voice). No beam geometry is read.

**copisteria**: beams are attached by position ("the notes whose stems a beam box reaches; a head under the beam has its stem at its right…; a
beam between the two staves joins notes of both; levels from the note types"); accidentals go to the nearest head at the anchor height to its
right, one-to-one; chord members attach to their nearest root.

### 3.3 Hybrid forms and per-head attributes (Q3)

- **Per-head attributes exist and work at scale**: copisteria's detector outputs per note staff position, stem direction, dots, grace, voice
  slot, and a context transformer corrects them (Apache-2.0, best open OMR-NED on Polish scans, 31.5 %) [src]. Starry's events carry division,
  dots, beam state, stem direction, grace (from geometry hints), and its learned picker beats its rule picker 83.04 % vs 56.72 % perfect
  measures on renders [src]. An ISMIR 2025 late-breaking quartet tool uses a CNN for the duration of isolated notes [abs].
- **Per-stem-tip beam counts (left/right) as a learned output: no paper or tool found.** Every system either measures them by geometry
  (Audiveris, oemer, our baseline) or derives them from durations (homr, copisteria). This is the open slot for us.
- A detector + sequence/graph model over detections: Starry (transformer over events), copisteria (transformer over symbol tokens with relation
  biases). Both work on durations/voices, not on our beam structure.

### 3.4 Geometry tricks that work, and their limits (Q4)

| Trick | Where | Works for | Limit |
|---|---|---|---|
| Beam = closing with a disk ≈ beam height, borders fitted as lines | Audiveris | clean scans, any slope | short steep beams vanish in the blur (#1072); fused double beams (#1021) |
| Count beams by thickness / typical beam height | Audiveris (split into 2 only), oemer (`width/0.9 space`) | two well-separated beams | 3-4 fused beams; thick print; beam + tuplet bracket overlap |
| Follow each beam to its ends, link ends to stems within ~1 space | Audiveris | sub-groups and hooks (a beam that stops is seen as stopping) | needs each beam line separated first |
| Beam and hook as competing candidates, resolved by stems | Audiveris | short beams of one note | needs a reliable stem tip |
| Stems as thin vertical runs; stems at head corners (bottom-left, top-right) | Audiveris, oemer, baseline | normal chords | heads a second apart (#50), two voices on one head (#54) |
| Ledger lines line by line outwards from the staff | Audiveris | staff of a note between staves | faint ledgers; ledger shared by two notes of two staves |
| Grey-level profile across a beam (two dark bands = two beams) | issue #1072 text | fused beams in scans | not implemented anywhere I found |
| Column grouping by head overlap | our format rule (overlap > half the narrower head) | our columns | none known; deterministic once heads are boxed |

### 3.5 Evaluation (Q5)

- Notation graph: edge precision/recall/F1 over pairs (Pacha 2019), Match+AUC for detector + assembler (Yang 2024). Handwritten only.
- Score level: TEDn on MusicXML (Hajič et al. 2016; used by OLiMPiC), SER on kern/bekern (SMT), OMR-NED (Sheet Music Benchmark 2025, musicdiff;
  breaks errors into note heads, beams, pitches, accidentals) [abs].
- Best numbers on printed polyphonic piano (score level, not assembly alone): copisteria OMR-NED 31.5 % on 112 Polish scans (24.7 % notes and rests
  only), homr 0.7 48.3 %, Audiveris 62.6 % (all run by KobiMusic with one scorer) [src, copisteria README]; Legato 2 34.2 % on IMSLP piano
  [unverified, from the older study]. Starry reports beam error 1.03 % per event on LilyPond renders [src]. **No system reports a beam-structure
  metric on real printed piano.** Our bench (`accuracy`, intra-muestra, notas) is stricter than all of them for beams, because `b<id>=L/R` is
  scored per unit.

### 3.6 Recommendation for our case (Q6)

**Design: rules for geometry, two small learned classifiers for the local attributes the rules miss, and a consistency decoder per grupo.**

1. **Rules stay (safe, cheap, already partly in the baseline):** head → stem by corners (stem down at the left from the lowest head up, stem up
   at the right), at most two stems per head (bottom-left, top-right) → our `=` case; accidental → head (nearest head at its height to its right,
   within ~2 spaces, one-to-one); dot → head (to the right, same space); columns by the format's overlap rule; staff of a ledger note by ledger
   continuity outwards from each staff; clef in force by x order; octava extent from the line's x span. All thresholds in staff spaces.
2. **Learned A, the stem-tip beam profile (build first):** a small CNN on a patch around each stem tip (about 4 spaces wide × 3 high, the grey
   image, rotated to the local beam slope) that predicts: beams on the left 0-4, beams on the right 0-4, flags 0-4, and "the thick line here is a
   tuplet bracket / slur / text, not a beam". Training: synthetic renders with exact counts (sub-groups 3+3, hooks on both sides, fused beams at
   many print weights, brackets near beams) plus real crops where the `.ann` gives `L/R` after aligning detected stems to annotation units by
   column order and staff place (the format gives the counts per unit, so no pixel boxes are needed).
   - sub-groups 6 = 3+3 and short beams of one note: these are exactly a left/right count at one tip; durations cannot give them (homr,
     copisteria), thickness alone cannot give the side.
   - two beams printed as one: the classifier sees the grey profile (two bands, or a band of double thickness) instead of a binarized width;
     Audiveris' split-into-two rule is the fallback feature.
   - tuplet bracket read as a beam: a bracket is thin, has bent ends, a number in it, and does not end on stem tips; the "not a beam" output plus
     the rule "a beam ends on a stem tip or is a hook beside one" removes it.
3. **Learned B, the head attributes (second):** from a patch around each detected head: small or normal (`gr`/`sm` vs normal, judged against
   the línea's head size), filled / hollow / whole (a wider hollow head with no stem of its own → its own unit `:1`), puntillo to the right, and
   a crossed stem (`gr/`). Targets: the whole note beside a chord and grace vs normal confusion. Same weak supervision from `.ann`.
4. **Consistency decoder per grupo (third):** take the per-tip probabilities and choose the counts that agree along the beam: the joining beams
   between two neighbours = min(right of the first, left of the second), figure = max count, no beam that touches no tip; a small exact search
   (groups are ≤ 16 units) or a Viterbi over the units of one grupo. Starry shows that a learned scorer plus search beats rules by far on
   renders; here the search space is tiny, so it costs nothing.
5. **Cross-staff (fourth):** notes of one hand on the other staff: decide the staff of each head by ledger continuity first, then by the
   stem/beam it hangs on; a grupo may span both staves (keep the grupo id, write each unit on its own pentagrama). This is a rule problem with a
   learned tie-break only if the bench still shows errors.

**What I would not do:** a pairwise or graph network over all symbols (MuNG style): it needs box-level relation labels on printed piano that
do not exist with a usable license (DoReMi has none), and its best reported edge F1 is on handwritten music with perfect boxes; the per-pair
CNN costs ~25 min per page. Not an end-to-end sequence model whose beams come from durations (homr, copisteria): it cannot write `b1=2/1`. Not
a voice/tick search (Starry): our second pass already does rhythm. Not Audiveris or homr code (AGPL).

## 4. Ranking for our errors

| Baseline error (context §3) | Best fix | Learned or rule | Evidence |
|---|---|---|---|
| Sub-groups inside a grupo (6 = 3+3) | stem-tip classifier, left/right counts + grupo decoder | learned + rule | no tool reads it; Audiveris follows beam ends; homr/copisteria cannot express it |
| Short beams of one note | same classifier (hook side) | learned | Audiveris keeps beam and hook as rivals until stems decide |
| Two beams that look like one | classifier on grey profile; thickness ratio as fallback | learned | Audiveris splits only into two; issues #1021, #1072 |
| Tuplet bracket read as a beam | "not a beam" output + "a beam ends on stem tips" rule | learned + rule | no tool handles it explicitly (Audiveris #1095 is a related tuplet failure) |
| Whole note beside a chord | head attribute (whole vs hollow with stem) + rule "a stem never holds a redonda" | learned + rule | Audiveris head-shape/stem compatibility |
| Notes of one hand on the other staff | ledger continuity + stem/beam connectivity | rule | Audiveris ledger lines outward; #171 beam into the wrong staff |
| Grace vs normal notes | head attribute size (relative to the línea) | learned | copisteria `grace` attribute; Audiveris #364 |

## 5. Risks and what I could not verify

- No source measures beam structure (`L/R` counts) on real printed piano; the gains above are argued, not measured. The bench must decide.
- The weak supervision from `.ann` needs a clean alignment of detected stems to annotation units; a wrong alignment teaches wrong counts.
  Synthetic renders remove that risk but bring a print gap (old scans, fused beams).
- Starry: code and weights not released; the HF space card says `bsd`, but I could not see a license for the models. Its numbers are on
  LilyPond renders only, and the paper's text and tables differ slightly (5.91 vs 5.57 any-field error).
- Not read: Musigraph (paywalled), the DETR thesis, the quartet tool (abstract only), Legato 2's piano number (from the older study).
- DoReMi and completeOMR have no license file (checked via the GitHub API); treat both as not usable in the product.
- Audiveris' docs for STEMS, REDUCTION and CUE_BEAMS say "Documentation not yet provided"; what is written above comes from the code
  (default branch, pushed 2026-11-29), so it may change.

## 6. Sources

- https://alexanderpacha.com/wp-content/uploads/2019/07/learning_notation_graph_construction-camera-ready.pdf — read at the source
- https://github.com/OMR-Research/MungLinker — read at the source (license via API)
- https://archives.ismir.net/ismir2023/paper/000020.pdf — read at the source
- https://arxiv.org/html/2409.00316v1 — read at the source
- https://github.com/guang-yng/completeOMR — read at the source (license via API only)
- https://arxiv.org/abs/2604.20522 and https://arxiv.org/html/2604.20522 — read at the source
- https://github.com/FindLab-org/starry — read at the source (README); https://huggingface.co/spaces/k-l-lambda/starry — card metadata only
- https://github.com/kobimusic/copisteria (README.md, docs/ARCHITECTURE.md) — read at the source
- https://github.com/liebharc/homr (Vocabulary.md, Changelog.md, IDEAS_FOR_CONTRIBUTORS.md) — read at the source
- https://github.com/BreezeWhite/oemer (oemer/rhythm_extraction.py) — read at the source
- https://github.com/Audiveris/audiveris (BeamsBuilder, BeamStructure, StemsRetriever, HeadLinker, ChordSplitter, BeamGroupInter,
  LedgersBuilder, HeadStemRelation, AlterHeadRelation, AugmentationRelation; issues #50, #54, #171, #364, #1021, #1041, #1072, #1095) — read at the source
- https://audiveris.github.io/audiveris/_pages/explanation/steps/beams — read at the source
- https://github.com/ufal/olimpic-icdar24 (docs/linearized-musicxml.md) — read at the source
- https://github.com/steinbergmedia/DoReMi — license via API only; https://arxiv.org/abs/2107.07786 — search snippet only
- https://arxiv.org/abs/2606.09479 — abstract only
- https://arxiv.org/abs/2605.18436 — abstract only
- https://arxiv.org/abs/2610.24530 — abstract only
- https://arxiv.org/abs/2506.10488 — abstract only
- https://projekter.aau.dk/detr-for-combined-object-detection-and-notation-assembly-in-optical-music-recognition-b7ea2144.html — abstract only
- https://ouci.dntb.gov.ua/en/works/45xe5Y37/ (Musigraph, ICFHR 2022) — search snippet only
- https://arxiv.org/abs/2607.05769 (Legato 2) — not read here; its number comes from the older study [unverified]
