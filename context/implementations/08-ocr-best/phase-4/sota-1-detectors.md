# 08 Phase 4, task 4.2: state of the art 1, detectors of music symbols

Only AI agents read this file. Research subagent of Phase 4, 2026-11-30. It updates section 6 of the older study
(`poc-aitu-research/.../research/01-state-of-the-art.md`, 2026-11-03) and does not repeat it. Tags: **[src]** read at the source
(paper text, code, model card, licence file); **[abs]** abstract or a summary page only; **[snip]** search snippet only;
**[est]** my own estimate, not measured. A number with no tag is [src].

## 1. Summary

- Printed-music detection in 2024-2026 is done with three families: box detectors (YOLOv8/v12, Faster R-CNN, S2A-Net with oriented
  boxes), dense **centre-heatmap** detectors (CenterNet style at stride 4, with per-note attributes: copisteria, Apache 2.0), and
  **U-Net segmentation + rules** (oemer, homr, our baseline). No 2024-2026 paper benchmarks the new real-time DETRs (RF-DETR,
  D-FINE, DEIM) on music.
- No public dataset has symbol boxes on **real printed piano scans** with a commercial licence. DeepScoresV2 (rendered, CC BY 4.0)
  is the only large one; it has small noteheads, small accidentals, fingering digits, tuplet numbers and brackets, trills,
  ottava brackets. Real-scan sets are handwritten and non-commercial (MUSCIMA++, MusiCorpus 2026) or tiny (RealScores, 12-14 pages).
- The gap rendered -> real is large: S2A-Net trained on DeepScoresV2 drops to 36.0 AP on real IMSLP pages; scan-like augmentation
  with real blank pages lifts it to 73.7 (TISMIR 2024). Copisteria's code notes that one-stage detectors hit a precision ceiling on
  real scans and that a **second decision per candidate against an explicit background class** adds about 20 points of precision.
- Licence trap: Ultralytics YOLO (v8, 11, 12, 13) is AGPL **including the trained models**; YOLOv9 is GPL; **DEIMv2 became
  non-commercial in 2026**. Permissive: RF-DETR N/S/M/L (Apache), D-FINE and DEIM v1 code (Apache), RT-DETR (Apache), YOLOX,
  mmdetection/RTMDet (Apache, dormant), copisteria (Apache, code and weights).
- Recommendation: our own small **stride-4 heatmap detector with attribute heads** (copisteria design, trained by us),
  heads as keypoints with size/fill/staff-position attributes, stems and beams as line segments with beam counts per stem side,
  explicit negative classes (fingering, text, rest, tuplet bracket, staccato), a cheap verifier stage, trained on renders with
  scan effects, then on pseudo-labels from our own crops that the LLM ground truth confirms.

## 2. The options

| name (year) | what it does | measured results, on what | licence code / weights / data | size, speed | URL | what we take |
|---|---|---|---|---|---|---|
| copisteria v7 detector `obj-recall-30m` (KobiMusic, 2026) | CenterNet-family dense heatmap, stride 4, FPN to P2; 266-270 classes (whole notes such as `note_eighth`, `beam`, `accid_*`); attributes at each note centre: staff position, stem dir, dots, grace, voice; a gathered verifier over candidates | detector alone: no per-class figure published; reader OMR-NED 34.4 % Polish piano scans, 8.7 % quartet scans (model card). Code docstrings: one-stage heads 0.64-0.69 precision on real handwritten scans, a second decision vs background 0.88-0.91 | Apache 2.0 / Apache 2.0 (model card) / renderer and data not released (PDMX renders) | 28.7 M (and 1.94 M); 10.6 px per staff space; page on desktop CPU about 15 s, 1.5 GB | github.com/kobimusic/copisteria | the design (heatmap + attributes + verifier), the code as a start, its readings as pseudo-labels |
| S2A-Net oriented boxes + ScoreAug (Tuggener et al., TISMIR 2024) | anchor-based oriented-box detector (ResNet + FPN) on DeepScoresV2 | DSv2 AP50 89.3 (Faster R-CNN 79.9, DWD 50.3); RealScores AP25 36.0 -> 73.7 with ScoreAug + full-page fine-tuning (abstract says 73.3); adversarial DA 36.0 -> 48.9 | repo `raember/s2anet` has no licence file / - / RealScores licence not stated | trained at 0.5 scale, 1000x1000 crops; sharp drop outside 8-12 px interline | transactions.ismir.net/articles/10.5334/tismir.157 | the augmentation recipe (real blank paper, darker-pixel merge), the warning on staff-space range |
| YOLOv8l + cropping (Yang et al., ISMIR 2024) | box detector on 1216-px crops resized to 640, MUSCIMA++ v2 (handwritten, staff removed) | mAP50 84.79 (163 classes), 85.67 (73), 94.22 (20 primitives; YOLOv4+CBAM 91.8, YOLOX 90.4, Faster R-CNN 86.2) | no licence file / AGPL (Ultralytics) / CC BY-NC-SA | 43.7 M | arxiv.org/abs/2409.00316 | tiling with margins and IoU merge at the borders; nothing else (licence) |
| YOLOv12 on MusiCorpus (Torras et al., arXiv 2605.18436, 2026) | box detector, 640x640 patches, 15 classes, real historical + handwritten pages | mAP50 OmniOMR / Dolores: black head 0.99/0.87, stem 0.93/0.78, beam 0.96/0.88, dot 0.95/0.72, sharp 0.99/0.91, barline 0.90/0.78, C clef 0.88/0.48 | - / AGPL (Ultralytics) / CC BY-NC-SA | - | arxiv.org/abs/2605.18436 | evidence that stems, dots, bar lines and clefs are the weak classes on real pages |
| YOLOv12 on DeepScoresV2-Dense (Indonesian journal, 2025) | noteheads only | notehead mAP50 0.75 after 30 epochs [snip] | AGPL | - | jurnal.unmer.ac.id (403 at fetch) | nothing |
| Mask R-CNN / Faster R-CNN on DoReMi (Shatri, Fazekas, arXiv 2408.15002, 2024) | instance segmentation vs boxes | Mask R-CNN R101 mAP50 59.70 %; Faster R-CNN R50 80.99 % (94 classes); stems and staff lines fail (downsampling) | - / - / DoReMi licence unknown | 1024x1024 resize | arxiv.org/abs/2408.15002 | the negative result: masks do not help thin primitives |
| oemer U-Nets (2023, still the base of homr and of a 2025 quartet OMR demo) | two U-Nets: (staff, all symbols), (heads, clef/accidentals, stems/rests); rules after | CER 85-90 % on real piano pages (older study) | MIT / MIT / DeepScores + CVC-MUSCIMA | 3-5 min per page on GPU | github.com/BreezeWhite/oemer | nothing new; our baseline is already this family |
| RF-DETR N/S/M/L (Roboflow, ICLR 2026) | DETR, DINOv2-S backbone, patch 16, one low-resolution feature map | COCO AP 48.4 / 53.0 / 54.7 / 56.5; T4 TRT fp16 2.3 / 3.5 / 4.4 / 6.8 ms at 384-704 px; RF100-VL AP 57.8-62.0 | Apache 2.0 / Apache 2.0 for N-L (Atto-Pico, XL, 2XL: PML 1.0, not free) / COCO | 30-34 M | github.com/roboflow/rf-detr | second choice for boxes of large symbols; patch 16 is coarse for dots and ledger lines |
| D-FINE N-X (2024) | RT-DETR family with fine-grained box distribution | COCO AP 42.8-55.8; T4 2.1-12.9 ms; 4-62 M | Apache 2.0 / COCO weights not stated; Objects365 weights "should not be assumed commercially cleared" | S: 10 M, 25 GFLOPs at 640 | github.com/Peterande/D-FINE | permissive DETR baseline (train from COCO-only or ImageNet weights) |
| DEIM v1 (CVPR 2025) / **DEIMv2** (2025-09) | DETR training recipe; v2 with DINOv3 backbones | DEIMv2 COCO AP 43.0 (N) to 57.8 (X) | DEIM v1: Apache 2.0. **DEIMv2: own licence, non-commercial only** (LICENSE.md, 2026) | - | github.com/Intellindust-AI-Lab/DEIMv2 | ideas only |
| RT-DETR / v2 (Baidu, 2023-2024; v4 2025-11) | DETR, multi-scale CNN backbone | v2-S 48.1 AP, 20 M, 217 FPS T4 at 640 | Apache 2.0 / converted Paddle weights, licence not stated separately | - | github.com/lyuwenyu/RT-DETR | as D-FINE |
| YOLOX (2021), RTMDet in mmdetection (2022) | anchor-free CNN box detectors, P3-P5 (P2 can be added) | no music result found | Apache 2.0 / Apache 2.0 (repos); mmdetection last push 2024-08 | - | github.com/Megvii-BaseDetection/YOLOX | permissive YOLO-like fallback |
| Ultralytics YOLOv8/11, YOLOv12, YOLOv13, YOLOE | box / seg / pose | most used in OMR papers | AGPL; Ultralytics: "All Ultralytics YOLO trained models fall under the AGPL-3.0 License"; YOLOv9 (WongKinYiu) GPL-3.0 | - | ultralytics.com/license | ideas only |

## 3. Answers

**Q1, families and results.** (a) *Box detectors* dominate the papers because Ultralytics is easy: YOLOv8 on MUSCIMA++ (94.22 mAP50
on 20 primitives, handwritten, staff lines removed, 2024), YOLOv12 on real historical pages (MusiCorpus 2026; stems 0.78, dots
0.72, C clef 0.48 on Dolores), YOLOv8 for systems in Legato 2 and for dynamics in "Full-Scale Piano Score Recognition" (Applied
Sciences 2025 [abs]). (b) *Oriented boxes*: S2A-Net on DSv2 is the best published DSv2 number (AP50 89.3, 2024); the DSv2 authors
found axis-aligned boxes unfit for long, thin, slanted objects (beams, ties) [snip]. (c) *Centre heatmaps*: copisteria's v7 detector
(2026) is a CenterNet-family model at stride 4 with an FPN down to P2, one heatmap per class, size and sub-cell offset at the centre
and note attributes read at the same cell; its author ran an architecture search (CornerNet, RetinaNet, FCOS, GFL, RepPoints,
column-slot DETR, staff-coordinate strips, axial attention) and kept a heatmap proposal stage + a gathered verifier. The search found
the trunk mattered little and the read-out a lot. (d) *Segmentation*: oemer/homr U-Nets (and our baseline). Mask R-CNN fails on stems
(DoReMi 2024). (e) *DETRs* (RF-DETR, D-FINE, DEIM, RT-DETR): no music benchmark found; an older thesis (Aalborg, about 2021 [snip])
reports DETR weak on small objects in scores. (f) *Line detectors for beams/stems*: no 2024-2026 OMR work found; beams are
boxes (DSv2, copisteria) or morphology on a segmentation map (oemer, the 2025 quartet demo [abs]).

**Q2, datasets.**

| dataset | size | classes useful to us | made how | licence, commercial? |
|---|---|---|---|---|
| DeepScoresV2 (2020) | 255 385 pages, 151 M instances, 135 classes; dense subset 1 714 pages (742 MB) | from a third-party YOLO config of its class names: `noteheadBlack/Half/Whole...Small`, `accidentalFlat/Natural/SharpSmall` (no small double sharp or double flat), `flag8thUp/DownSmall`, `graceNoteAcciaccatura*`, `ledgerLine`, `beam`, `stem`, `augmentationDot`, `fingering0-5` (separate from `numeral0-9`, `timeSig0-9`), `tuplet1-9`, `tupletBracket`, `ottavaBracket`, `ornamentTrill`, `keyFlat/Natural/Sharp`, `slur`, `tie`, rests, dynamics letters; oriented and axis boxes; no small-clef class seen | rendered (software not named on Zenodo; LilyPond for V1) | CC BY 4.0: commercial use allowed with attribution |
| MUSCIMA++ v2 (2017-2019) | 140 pages, 91 254 symbols, 163 classes, relation graph | heads, stems, beams, ledger lines, dots | real handwriting (CVC-MUSCIMA), binarised | CC BY-NC-SA 4.0: **no** |
| MusiCorpus v1.0 (arXiv 2605.18436, 2026) | 1 309 pages, 881 392 symbols, 15 classes | heads (3), stem, beam, flag, dot, 3 accidentals, 3 clefs, bar line, rests; no cue size, no ledger lines | real scans and photos, mostly handwritten, some printed | CC NC-SA: **no** |
| DoReMi (2021) | 6 432 pages, 94 classes, boxes + masks + MusicXML | Dorico test set, many rare notations | rendered by Dorico | not stated on any page I read: unknown |
| RealScores (TISMIR 2024) | 12 sheets / 12 553 boxes (also said 14 pages), 61 DSv2 classes | DSv2 classes on real IMSLP scans | real | not stated; repo has no licence: **no** until clarified |
| OMR-Datasets list (apacha) | the rest are classification crops (Rebelo CC BY-SA, UMSC MIT, Choi accidentals unknown) or measure boxes (AudioLabs) | - | - | mixed |

No 2024-2026 dataset of real **printed piano** scans with symbol boxes was found. FLSS (Zenodo 2026 [snip]) is layout-level; OLiMPiC
scanned systems have LMX, no boxes. So our own LLM-checked annotations are the only real labels we will have, and they are symbolic.

**Q3, rendered -> real.** Tuggener 2024: DSv2-only training gives 36.0 AP25 on real IMSLP pages; ScoreAug (synthetic page merged with
one of 51 scanned blank pages by the darker pixel, plus blur, noise, edge roughness, rotation, contrast) + full-page fine-tuning gives
73.7; adversarial domain adaptation only 48.9 and it costs 15 points on DSv2. Copisteria renders 31 800-87 000 pages in random engraving
styles with scan effects (ink bleed, warps, rotation, noise, show-through; stated for the evidence model's 31 800 pages; the
detector's 87 000 pages are not described) and the whole reader reaches 8.7 % OMR-NED on quartet scans; its residual
errors on scans are precision errors that a background-competing verifier fixes. Luna-Barahona et al. (ISMIR 2024 [abs]) adapt
synthetic mensural models to real collections without labels. MusiCorpus argues, without an experiment, that born-digital data
generalises poorly. Not found: a published pseudo-label loop for OMR detectors. What closed the gap: realistic paper and ink
(real backgrounds), engraving variety (several fonts/styles), training at the right staff-space range, and a second-stage check.

**Q4, small and thin objects.** Facts: Tuggener's detector loses accuracy outside 8-12 px per staff space; copisteria normalises every
page to 10.6 px per staff space and predicts at stride 4 (about 2.6 cells per staff space), and its docstrings say an output stride
change was tried because a 3 px wide glyph "had one cell to itself"; Yang 2024 tiles 1216-px crops with margins and merges by IoU;
RF-DETR's paper: lower resolution costs small-object AP (APs 35.9 -> 34.8 from 640 to 576); Mask R-CNN loses stems by downsampling.
My reading [est]: at our 24 px per staff space a dot is about 10 px, a ledger line 2-3 px high, the gap between two beams about
6 px. A stride-4 map (6 cells per staff space) separates two beams' centres and a small accidental from the head it touches; stride
8+ (YOLO P3, DETR patch 16) does not. So: P2 (stride 4) output, no tiling needed for a compás crop, and the beam count and dots as
attributes of the stem/head (classification of a local window) rather than as separate tiny boxes that NMS may merge.

**Q5, licences.** AGPL/GPL (ideas only): Ultralytics YOLOv5/8/11 and every model trained with it, YOLOv12 (sunsmarterjie), YOLOv13
(iMoonLab), YOLOE, YOLOv9 (GPL-3.0), homr (AGPL). Non-commercial: DEIMv2 (code and weights), RF-DETR Atto/Femto/Pico/XL/2XL (PML 1.0),
MUSCIMA++, MusiCorpus, Objects365-pretrained checkpoints (D-FINE warns). Permissive with usable weights: RF-DETR N/S/M/L (Apache code
and COCO weights), copisteria (Apache code and weights), DEIM v1, D-FINE and RT-DETR code (Apache; COCO weights not separately
licensed: train from ImageNet/DINOv2 weights to be safe), YOLOX and mmdetection (Apache), MultimediaTechLab/YOLO (MIT code; weights
origin unverified). DeepScoresV2 data: CC BY 4.0. DINOv2 is Apache 2.0 (from memory, unverified here).

**Q6, speed and memory [est].** Budget: 2 s per page on the GPU for everything, 8-10 GB. A compás crop of 600x700 px is about the area
of a 640x640 image. D-FINE-S is 25 GFLOPs at 640, so 40 crops are about 1 TFLOP; a copisteria-size heatmap net (28.7 M) at this
area is of the same order. On a 24 GB card in fp16 that is tens of milliseconds per page, and memory for a batch of 40 crops is
1-3 GB for models up to about 30 M parameters. Every option in the table meets 2 s on the GPU. On the CPU (4-6 threads) 1 TFLOP is
several seconds to tens of seconds: copisteria reads a page at 10.6 px per staff space in about 15 s on a desktop CPU; at 24 px per
staff space the area is about 5 times larger. So for the CPU fallback: run the detector at 12-16 px per staff space (downscale the
crop) and keep 24 px only for small RoI verifiers (beam count, dots, accidental touching a head), or use a 2-4 M variant (copisteria's
1.94 M model exists for this). DETRs add a fixed decoder cost and 300 queries; a dense compás of a Liszt page can hold more than 150
primitives, so queries must be raised or crops kept small.

**Q7.** See section 4.

## 4. Ranking for our errors (baseline errors of brief section 3)

**First choice: our own heatmap detector + attribute heads + verifier, trained by us (copisteria design, Apache code as a start).**
- *Model*: CNN trunk (ResNet-18-like at P2/P3, depthwise at P4/P5) + FPN to stride 4; 5-30 M parameters; one forward per compás
  crop (batch of all crops of a page), or per línea strip.
- *Outputs*: (1) **notehead keypoints** with class {filled, hollow, whole, double whole} and attributes size {normal, small},
  staff position (line/space index from the segmenter's staff lines, also as a geometric check like copisteria's
  `geometric_positions`), number of ledger lines crossed, dots {0,1,2}; (2) **stems as segments** (two endpoints) with attributes
  beams-left and beams-right {0-4}, flags {0-4}, small; (3) **beam segments** (endpoints + thickness) per beam line; (4) boxes for
  accidentals (5 kinds x {normal, small}), clefs ({G,F,C} x {normal, small}), key-signature accidentals, bar lines (kinds), tuplet
  digits, trill sign and trill line, octava start/end; (5) **negative classes** that are detected and then dropped: fingering digits,
  text letters, dynamics, rests, slur/tie, tuplet bracket, staccato dot, pedal marks, arpeggio.
- *Input*: 12-16 px per staff space for the dense pass [est], 24 px for verifier RoIs.
- *Training*: pretrain on DeepScoresV2 (CC BY 4.0) + our own renders (Verovio or LilyPond from the CC BY subset of PDMX, several
  fonts, cue-size notes, ossia staves, cross-staff beams, 3+3 sub-groups, single short beams, fingering next to heads), merged with
  real blank paper cut from the user's scans (ScoreAug); then pseudo-labels: run the model on our real crops, assemble to `.ann`,
  keep as pixel labels only the crops whose annotation equals the LLM ground truth (symbolic labels become box labels for free).
- *Why, error by error*: small accidental touching a head -> explicit small classes at stride 4 + 24 px RoI check; fingering read as
  double sharp or flag -> fingering digits are a trained negative class (DSv2 has `fingering0-5` apart from `numeral`) and the verifier
  competes against background (copisteria: +20 points precision); tuplet bracket as beam -> `tupletBracket` negative class, and beams
  are segments tied to stem ends; grace vs normal -> size attribute on a staff-space-normalised input, where size is absolute;
  faint ledger lines -> ledger count as a head attribute (the head sees the line in its receptive field), plus faint-line
  augmentation; 6 = 3+3, short beams of one note, two close beams -> beams-left/right per stem is exactly the `.ann` beam format,
  classified from a 24 px window, not two thin boxes for NMS to merge; "o" and "0" as hollow heads -> letters and digits as negative
  classes + verifier; whole note beside a chord -> whole notes are their own class, offset sideways allowed; trills -> trill class;
  ossia staves -> scale normalised per staff from the segmenter; one hand on the other staff -> staff position relative to the
  nearest staff is an assembly matter, but the detector must output a staff-independent position (y in staff spaces).

**Second choice: RF-DETR-S/M (Apache) or D-FINE-S/M (Apache code, train from non-Objects365 weights), fine-tuned on boxes per
compás crop at 24 px per staff space,** with the same classes as boxes and a small attribute classifier on crops around each head
and stem. Reason: strong, maintained, permissive, easy to fine-tune, fast on GPU. Against it: one coarse feature map (RF-DETR patch
16), set prediction with a fixed number of queries, no published result on thin music primitives; the beam-count and dot errors
would move to the attribute classifier anyway.

**Third (fallback, quickest to try): use copisteria's released detector as is** (Apache, 270 classes with note attributes) as a
pseudo-labeller and as initial weights. Its classes are whole notes, not primitives, its scale is 10.6 px per staff space, and it
was trained on 87K pages whose kind the card does not state (its evidence model on PDMX renders), so it will not fix the
beam-structure errors by itself.

**What I would NOT do.**
- Ultralytics YOLO, YOLOv9/12/13, DEIMv2, homr weights in the product: AGPL / GPL / non-commercial (trained models included).
- Train on MUSCIMA++ or MusiCorpus: handwritten and NC-SA licences; their numbers (94 mAP50) say little about printed scans.
- Mask R-CNN or another instance-segmentation model for stems and beams: it lost stems in the DoReMi study and is slower.
- Detect each beam as its own axis-aligned box at stride 8+: two close beams and the tuplet bracket are exactly the baseline's
  errors; oriented boxes (S2A-Net) help but add anchor machinery and a code base without licence.
- A full page at 24 px per staff space in one DETR pass: too many objects for the queries and too slow on the CPU.
- Domain adaptation by adversarial training alone: 48.9 vs 73.7 for augmentation in the only OMR study, and it hurts the source.

## 5. Risks and what I could not verify

- The copisteria precision figures (0.64-0.69 one-stage, 0.88-0.91 with a second decision) come from code docstrings of its
  architecture search on **handwritten** real scans, not from a paper; how much transfers to printed scans is unknown.
- The DeepScoresV2 class names come from a third-party YOLO config (`dmgonzalez8/OMR`), not from the dataset JSON; whether each beam
  of a group is its own `beam` instance, and the renderer, were not verified. No small clef or small double-sharp class seen.
- The HAL paper "Full-page music symbols recognition: state-of-the-art deep models comparison" (bot wall) and the YOLOv12
  DeepScoresV2-Dense paper (403) could not be read; their numbers are missing or snippet-only.
- No speed was measured: every timing for our crop sizes is an estimate from FLOPs; the CPU fallback must be measured.
- Licences of D-FINE / RT-DETR COCO weights and of DINOv2/DINOv3 backbones were not read; RealScores and DoReMi licences not found.
- Pseudo-labels from symbolic annotations need a box for each symbol: the match "assembled `.ann` == LLM truth" is an assumption of
  mine; a crop can be right by chance with a wrong box (low risk for heads, higher for beams).
- Renders must match old engravings (Paderewski, Henle, old Peters): font and line-thickness variety is an assumption, not tested.

## 6. Sources

- https://github.com/kobimusic/copisteria (README, docs/ARCHITECTURE.md, src/copisteria/detector/small/*.py, detector/det/taxonomy.py) — read at the source
- https://huggingface.co/kobimusic/copista-28m — read at the source
- https://transactions.ismir.net/articles/10.5334/tismir.157 (Tuggener et al., Real World Music Object Recognition, TISMIR 2024) — read at the source
- https://arxiv.org/abs/2409.00316 (Yang et al., Toward a More Complete OMR Solution, ISMIR 2024; PDF) — read at the source
- https://arxiv.org/html/2605.18436 (Torras et al., MusiCorpus, 2026) — read at the source (first 100 000 characters)
- https://arxiv.org/html/2408.15002v2 (Shatri, Fazekas, instance segmentation for OMR, 2024) — read at the source
- https://github.com/BreezeWhite/oemer (README, oemer/dense_dataset_definitions.py) — read at the source
- https://zenodo.org/record/4012193 (DeepScoresV2) — read at the source
- https://github.com/dmgonzalez8/OMR/blob/main/yolo/deep_scores.yaml (DSv2 class names, third party) — read at the source
- https://apacha.github.io/OMR-Datasets/ — read at the source
- https://github.com/roboflow/rf-detr — read at the source; https://arxiv.org/html/2511.09554v2 (RF-DETR paper) — read at the source (first 100 000 characters)
- https://github.com/Peterande/D-FINE — read at the source
- https://github.com/Intellindust-AI-Lab/DEIMv2 (README, LICENSE.md) — read at the source
- https://github.com/ShihuaHuang95/DEIM (LICENSE) — read at the source
- https://github.com/lyuwenyu/RT-DETR — read at the source
- https://www.ultralytics.com/license and https://github.com/ultralytics/ultralytics/blob/main/LICENSE — read at the source
- GitHub API licence fields of YOLOX, mmdetection, yolov12, yolov13, yolov9, MultimediaTechLab/YOLO, yoloe, homr, completeOMR, s2anet — read at the source (licence field only)
- https://arxiv.org/abs/2604.16446 (bottleneck residual CRNN on PrIMuS, 2026: end-to-end, not a detector) — abstract only
- https://www.mdpi.com/2076-3417/15/5/2857 (Full-Scale Piano Score Recognition, YOLOv8, 2025) — abstract only
- https://ismir2024program.ismir.net/poster_45.html (Luna-Barahona et al., synthetic-to-real mensural, 2024) — search snippet only
- https://arxiv.org/pdf/2610.24530 (OMR tool for string quartets, oemer-based, 2025 demo) — search snippet only
- https://elonashatri.github.io/doremi-dataset.html, https://arxiv.org/abs/2107.07786 (DoReMi) — search snippet only (page 404)
- https://hal.science/hal-04268139v2 (full-page music symbol detector comparison) — search snippet only (bot wall)
- https://jurnal.unmer.ac.id/index.php/jtmi/article/download/16291/7677/59363 (YOLOv12 on DSv2-Dense, 2025) — search snippet only (403)
- https://projekter.aau.dk/projekter/files/414945223/mi1014f21_thesis.pdf (DETR for OMR, thesis about 2021) — search snippet only
- https://zenodo.org/records/19068882 (FLSS dataset) — search snippet only
