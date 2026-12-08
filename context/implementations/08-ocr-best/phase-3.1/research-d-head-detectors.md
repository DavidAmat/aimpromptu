# 08 Phase 3.1, research D: head detectors, 0.97 -> 0.99 notehead F1, and a 2 s page

Only AI agents read this file. Research subagent, 2026-12-07. Adds to `phase-4/sota-1-detectors.md` and `phase-4/sota-5-training-data.md`
(read first; not repeated here). Tags: **[src]** read at the source (page text fetched); **[abs]** abstract only; **[snip]** search
snippet / search summary only; **[est]** my estimate, not measured. A number with no tag is [src].
Search tool returned summaries, not full texts, for many queries; those facts are [snip] even when a paper is named.

## 1. Summary

- **Nothing was found** for 2024-2026 papers that report notehead F1/AP on real printed piano scans. The best real-page numbers are
  MusiCorpus black head mAP50 0.99 (OmniOMR, historical) and 0.87 (Dolores, handwritten) [src, from sota-1]; the DeepScoresV2 numbers
  are aggregate AP only (AP50 89.3 [src, sota-1]). Our 0.97 on real printed crops is already near what the literature shows. There is no
  published recipe for 0.99; the plan below is engineering from adjacent results.
- First suspect for the gap is **label noise in our aligned labels**, not the network. Literature: cleaning labels lifted mAP 16-46 %
  (CLOD, ICDE 2024 submission) [snip]; missing boxes are the main real label error and automatic finders struggle with them [snip].
  Audit 100 residual val errors zoomed before any training change.
- Best-supported architectural change: a **second-stage verifier on 24 px crops around each head candidate, competing against an explicit
  background / non-head class**, trained on mined hard negatives. Copisteria: precision 0.64-0.69 -> 0.88-0.91 [src, sota-1; handwritten
  scans, docstrings]. Closest published analogue: DCR (re-score boxes with a stronger classifier trained on the detector's own false
  positives) [snip].
- Touching heads: the CenterNet design loses only objects whose centres collide in one stride-4 cell: under 0.1 % of COCO objects
  (614 same-class pairs in 860 001) [src]. Heads of a second sit about 3 cells apart at 24 px per staff space [est], so the miss is a
  training/decoding problem (Gaussian too wide, wrong peak kernel), not a limit of the design. No music paper studies seconds [none found].
- Confidence thresholding matters more than expected: at conf >= 0.10 precision went 87.8 -> 97.2 % on DeepScoresV2 and 35.7 -> 41.9 % on
  real IMSLP pages [src, Tuggener 2024]. Per-class thresholds and a post-hoc calibrator are cheap F1 points.
- Post-hoc calibration beats train-time calibration: Platt scaling D-ECE 12.8 -> 0.9 on COCO with D-DETR, AP unchanged at 44.1 [src,
  arXiv 2405.20459]. Fit per class on a held-out split, never on the val used for F1.
- Ensembles are the one measured big win on real scans: 20-cycle ensemble RealScores AP25 37.9 -> 46.7, +8.8 points [src, TISMIR 2024].
  Use them offline (teacher for pseudo-labels, distillation into the 2.9 M student), not at run time.
- Test-time augmentation costs time: CenterNet flip test +1.8 AP at 52 -> 28 FPS, multi-scale +4.3 AP at 52 -> 4 FPS [src].
  Use only on crops where a cheap signal says "unsure".
- Speed: INT8 is a doubtful win. RF-DETR-Base mixed INT8 on TensorRT: only 1.11-1.36x faster than fp16, -0.87 AP on COCO [src, Embedl
  card]. On an x86 CPU without VNNI, ONNX Runtime INT8 was 1.76x slower than fp32 (ResNet-50, i9-10900K) [src]. Small objects lose the
  most under PTQ (LW-DETR VisDrone mAP 15.7 -> 7.8 Tiny) [src]. Prefer fp16 + channels_last + TensorRT/torch.compile on GPU.
- DenseNet-style trunks are memory-bound on GPU (concatenation copies); in practice about the same speed as a ResNet with more FLOPs
  [snip]. Check where the time goes before quantising anything.
- Do not move to RF-DETR / D-FINE for heads: no music result; patch 16; fixed queries; INT8 needs care (naive quantisation dropped
  RF-DETR/D-FINE to near 0 AP; D-FINE fp16 export gave 0.5 AP until the ONNX opset was fixed) [src, RF-DETR paper].

## 2. Task 1: notehead detection results and what got the last points

**Reported numbers (all different tasks, not comparable to our F1):**

| work | data | result | tag |
|---|---|---|---|
| MusiCorpus YOLOv12 (2026) | real historical / handwritten pages, 640 patches | black head mAP50 0.99 / 0.87 | src (via sota-1) |
| Tuggener TISMIR 2024, S2A-Net + ScoreAug | DeepScoresV2 all classes (AP25) | 87.6 own test; 36.0 -> 56.5 with ScoreAug on real IMSLP; 73.7 with full-page finalise; ensemble 46.7 (finalise 63.6) | src |
| Choi et al. GREC 2017 / ICDAR 2019 | dense damaged printed piano, accidentals next to heads | 98.5 % localisation (IoU > 0.5), 99.2 % classification, small spatial-transformer net, 2955 crops; later version 40x faster, 18x less memory than Faster R-CNN/SSD | snip |
| Notehead CNN + box regression (2017) | MUSCIMA++ binary, handwritten | F 0.97 | snip |
| Audiveris on COMREF (unified evaluation paper) | real scans | recall of heads/stems/beams/flags > 75 %, about 20 % missing notes | snip |
| YOLOv12 on DeepScoresV2-Dense (2025) | noteheads only | mAP50 0.75 after 30 epochs | snip (sota-1) |

No per-class notehead AP table exists in the TISMIR article text [src]. No 2025-2026 notehead-specific paper found by four searches.

**What the papers say got points on real scans (not notehead-specific):**
- Scan-like augmentation with real blank paper: 36.0 -> 56.5 AP [src]. We already planned this (sota-5).
- Full-page fine-tuning on the real domain ("Finalise"): 46.7 -> 63.6 on RealScores, but 87.3 -> 81.5 on DSv2 [src]. Fine-tune on real
  crops costs source accuracy; keep a replay mix.
- Ensembles of independently trained members: +5.2 AP DSv2, +9.1 AP RealScores at 10-30 cycles; saturates near 20 (30 cycles worse on DSv2) [src].
- Confidence cut at 0.10: precision +9.4 DSv2, +6.2 real [src].
- Resolution: authors trained at 0.5 scale, expect higher resolution to help tiny objects, see a steep drop outside 8-12 px per staff
  space [src]. We run 24 px: inside the safe range for a 2x scale, no evidence for going higher.
- P2 (stride 4) heads in YOLO-style detectors: +3.2 AP50 on VisDrone (YOLOv8s), +30 % FLOPs [snip]; other papers: slight gain, extra
  latency [snip]. We are already at stride 4. No stride-2 heatmap study found.
- Staff-aware pitch: papers that detect staff lines and derive pitch from position, or use relative distance to staff lines, report
  better pitch accuracy [snip]. No ablation of head F1 with staff-aware coordinates found [none found].
- Staff-line removal vs none: no controlled comparison for printed scores with a CNN detector [none found]. Older mensural-notation
  work says removal errors propagate [snip]. Modern detectors (YOLO, S2A-Net, copisteria, ours) keep the lines.
- NMS-free heads: CenterNet reports IoU-NMS adds +0.5 AP (DLA-34) and 0 (Hourglass) [src]. Peak extraction is enough.
- Higher-capacity verifier stage: copisteria (see sota-1). Nothing newer.

## 3. Task 2: touching and overlapping small objects

- **Centre-heatmap design (CenterNet, stride 4):** one positive per object. "If two objects perfectly align, only one is detected."
  COCO: 614 same-class pairs share a centre cell in 860 001 objects; <0.1 % lost [src]. Heads of a chord second (opposite sides of the
  stem) have centres half a head width = 6 to 12 px apart at our scale [est], i.e. 1.5-3 cells. Not a collision in principle.
- **Where it breaks in practice** [est, nothing measured in OMR]: (1) training Gaussian radius larger than a head (neighbouring peaks
  fuse); (2) decode kernel 5x5 or greater (the weaker neighbour is suppressed); (3) receptive field sees one blob, not two; (4) the loss
  is dominated by easy backgrounds. Fixes in order: Gaussian sigma about 1/6 of head width and a floor of one cell; 3x3 max-pool decode;
  sub-cell offset head; weight the loss at pixels near other heads; synthetic dense seconds oversampled.
- Gaussian smoothing before decoding suppresses multiple peaks around one object and cuts false positives in dense aerial scenes
  (YOLC 2024) [snip]. It pulls the opposite way to the line above: tune on a seconds-only val subset.
- Size-adaptive heatmap peak strength for small targets (Mask Focal Loss 2022) [snip]: relevant for grace / cue heads.
- Box detectors: NMS merges touching heads of the same class; the IoU of two adjacent heads is above 0.3 [est]. DETRs use set
  prediction and avoid NMS but need enough queries (RF-DETR: 300 default; dropping 100 changes little) [src].
- Separation tricks that need no new model [est]: (a) a stem-side / column-slot attribute per head (left/right of the stem) so the
  second's pair is read as two slots, not one blob; (b) a head-pair channel: heatmap at the midpoint of two touching heads;
  (c) "count" regression per column (heads per column vs peaks found); (d) verifier crop of 24 px centred on a column.
- Oriented-box or watershed alternatives (DeepScores DWD) exist; DWD splits touching blobs by an energy map [snip, abstract level].
  No gain over heatmaps shown for heads.
- **Nothing found:** no paper on seconds/clusters in OMR, no density-vs-recall curve for heads.

## 4. Task 3: hard negatives, "nothing here" classes, calibration

**Hard negatives and background classes**
- Focal loss beats OHEM by 3.2 AP in RetinaNet [snip, abstract-level summary of Lin 2017]; a later study finds the ranking depends on
  detector and dataset (OHEM better on SSD / VOC AP50) [snip]. For a heatmap net the penalty-reduced focal loss of CenterNet is the
  standard; check that ours has it, and add the mined negatives below.
- Mine them from layer 1 itself: every detection above 0.1 on train crops that matches no GT head is a labelled hard negative. Group
  by cause (digit, letter, o/0, neighbour-system head, ledger-line blob, flag/stem blob). Real-crop negatives are free because the truth
  is symbolic [est].
- Render distractors in the synthetic set as explicit negative classes: fingering 0-5 (DSv2 has `fingering0-5`), text letters, o/0, dynamics,
  tuplet digits (sota-1/sota-5).
- Verifier with a background class: copisteria [src, sota-1] and DCR (re-scoring stage trained on the detector's false positives)
  [snip]. Caveat from the cascade literature: a second stage cannot recover first-stage misses [snip]; keep layer-1 recall high
  (low threshold, 0.05-0.10) and let the verifier cut precision.
- "Nothing here" at crop level: Choi's accidental detector trains a reject class (968 rejects vs 1987 symbols) and gets 99.2 % [snip].
  Reject-class sampling at about 1:2 is a known working mix for small crops [est from that ratio].
- Label noise check (cheap, first): CLOD-style audits find missing / spurious / mislocated boxes, cleaning lifted mAP 16-46 % [snip].
  Loss-inspection (WACV 2024): rank train items by detector loss and review the top [snip]. A 2026 paper says missing annotations
  dominate real label errors and automatic finders have low recall on them [snip]. For us: items with a high-confidence detection
  and no GT head are the first to look at.

**Calibration**
- Temperature scaling (one T) leaves non-top-class probabilities poorly calibrated [snip]; the detection-specific post-hoc methods win:
  Platt scaling (scale + bias on logits) and isotonic regression, per class, with a per-class confidence threshold, fit on in-distribution
  held-out data [src, 2405.20459].
- Numbers [src]: COCO D-DETR D-ECE at 0.30: raw 12.8, train-time Cal-DETR 8.7, Platt 0.9, isotonic 1.3; AP 44.1 unchanged. Cityscapes
  LaECE: raw 20.3 -> Platt 9.6, isotonic 9.0. Under large natural shift, post-hoc calibrators can slightly worsen LaECE (17.0 vs 16.4).
- Train-time losses cost AP: KDE loss -2.0 AP RetinaNet; temperature scaling -1.2 AP FCOS (single T) [src, 2312.06645]. Avoid.
- Heatmap landmark detectors: temperature on logits + a radial-error statistic flags unreliable landmarks (CVPR-style work) [snip];
  conformal keypoint detection thresholds on peak location and probability [snip]. Agreement signals (TTA, ensemble, verifier vs
  layer-1 disagreement) measure epistemic uncertainty and suit "flag for review" [snip, reasoning].
- No source gave a per-class vs global temperature comparison for detectors [none found].

## 5. Task 4: speed

**Model / hardware numbers (not our net; use as order of magnitude):**

| item | number | tag |
|---|---|---|
| RF-DETR N/S/M, T4, TensorRT 10.4, 384/512/576 px, batch 1 | 2.3 / 3.5 / 4.4 ms; 30.5 / 32.1 / 33.7 M params; 31.9 / 59.8 / 78.8 GFLOPs | src |
| RF-DETR resolution 640 -> 576 | APs 35.9 -> 34.8, 4.7 -> 4.0 ms | src |
| RF-DETR-Base Embedl INT8 (backbone INT8, projector + decoder fp16, 128 COCO images, MSE) vs fp16, Jetsons, TensorRT | latency 1.11x (AGX Thor 2.23 -> 2.01 ms) to 1.36x (Orin Nano Super); AP50-95 -0.85 to -0.87 | src |
| D-FINE N on T4 fp16 | 2.1 ms; no INT8 result found | snip |
| CenterNet ResNet-18 512x512, no TTA | 7 ms / 142 FPS (paper's GPU, 2019) | src |
| PicoDet-S 0.99 M params, 320 px | 30.6 mAP, 123 FPS on a mobile ARM CPU | snip |
| ONNX Runtime INT8 vs fp32, ResNet-50, QDQ | Pi 5 A76 1.83x faster, Orin A78AE 2.11x faster, i9-10900K (no AVX-512 VNNI) 1.76x slower, A53 1.65x slower | src |
| INT8 vs fp32 on Xeon with VNNI, ORT, vendor | ResNet-50 3.5x throughput | snip (vendor) |
| TensorRT INT8 vs fp16 on RTX 4090, ResNet-50 | forum title: "30 % slowdown with ModelOptimizer INT8"; no measurement read | snip |
| fp16 vs fp32 on Ampere/Turing, TensorRT, segmentation nets | about 2x | snip |
| channels_last, A100, conv backbone | -22 % latency (blog) | snip |

**Quantisation and small objects**
- PTQ hurts small objects most: LW-DETR (Tiny/Small/Medium) COCO mAP 42.6/48.0/52.5 fp32 -> 36.0/41.6/44.0 PTQ (8/8/16) -> 37.9/43.7/47.1 QAT;
  VisDrone 15.7 -> 7.8 PTQ -> 10.9 QAT (Tiny). APS COCO drops 5.0-7.8 points under PTQ; QAT recovers less for small objects [src, arXiv 2607.24981].
- YOLO12 PTQ static INT8 on TensorRT: 1.5-3.3x speedup, 3-7 % mAP50-95 [snip]. YOLOv8 INT8 average -6.5 mAP [snip]. QAT-trained RepVGG/YOLOv6:
  -1.3 mAP vs -7.4 PTQ [snip].
- Mixed precision (INT8 backbone, fp16 elsewhere, Embedl) lost 0.87 AP on COCO [src]: the cheapest sound INT8 recipe found.
- fp16 is not free for DETRs: naive fp16 export dropped D-FINE to 0.5 AP until the ONNX opset was changed; YOLOv8-M 49.3 -> 47.3 [src, RF-DETR paper].
  Heatmap nets with sigmoid heads usually survive fp16 [est]; check the focal-loss logits for overflow.
- No INT8 study on thin / tiny music strokes (stems 3 px, ledger lines 2-3 px) [none found]. Treat INT8 on heads as unproven; stems and
  beams would be the first to degrade [est].

**DenseNet-like trunk on GPU**
- Concatenation makes explicit copies and extra DRAM traffic; ResNet-50 has 33 % more FLOPs than DenseNet-121 yet about the same GPU speed
  [snip]. HarDNet (fewer, sparser concat links) is 30-40 % faster than DenseNet/ResNet at equal accuracy (Titan V, fp32 era) [snip].
- Consequence [est]: FLOP counts mislead. Profile the real net (torch profiler, fp16, channels_last, batch of 40 crops). Likely
  fixes if concat dominates: fuse by pre-allocating the dense buffer; TensorRT usually folds concats; reduce growth rate at stride 1-2 stages;
  put the trunk's high-resolution stage at stride 2 with depthwise or 3x3 groups.

**Reaching 2 s per page** (our net is 2.9 M parameters; page size and current times unknown to me) [est]:
1. GPU path: fp16 + channels_last, batch all crops of a page padded to a few bucketed sizes, CUDA graphs or torch.compile, TensorRT
   engine. Expect tens to a few hundred ms for the network on a consumer RTX card [est]; the segmenter, crop cutting, assembly and
   Python overhead usually cost more. Time each step before tuning the network.
2. CPU fallback (4-6 threads, i9): run heads at 12-16 px per staff space where heads still resolve, verifier at 24 px only on candidates
   (sota-1 plan); skip blank tiles by ink mask; share the trunk between head, stem and digit heads (already one trunk). ONNX Runtime
   or OpenVINO fp32 first; INT8 only after a measured win: the i9-10900K showed 1.76x slower, and Alder/Raptor Lake i9 have AVX-VNNI
   [est, from memory, not checked] so a newer i9 may win. Per-layer profile needed (ORT sometimes slows individual layers) [snip].
3. Do not use TTA, ensembles or DETRs in the 2 s path. Use them offline or on flagged crops only.
4. A 1-3 M detector at about 1000x700 px is typically 5-30 ms on GPU and 50-300 ms on a few CPU threads in fp32 [est]; no source measured
   this for music.

## 6. Task 5: ranked changes for our layer 1

Gain is the guess of F1 points on real val from 0.97 (target +2.0). Cost: person-days. License: all items use our own code and permissive
tools unless noted.

| rank | change | expected gain | cost | license / note |
|---|---|---|---|---|
| 1 | **Audit of the 3 % errors, zoomed**: split into (a) GT wrong/missing, (b) real network error by class (chord/second, ledger, neighbour system, small, text/digit/o, normal-as-small). Fix GT where the alignment was wrong; re-score. Gives the true ceiling and the order of the rest | high (may be 0.5-1.0 point by itself, [est]) | low (1-2 d) | none; CLOD/loss-inspection ideas [snip] |
| 2 | **Verifier on 24 px crops of each candidate** with classes {head filled, hollow, whole, small head, not-a-head: digit/letter/o/ledger blob/stem blob/neighbour-system, plus duplicate}; trained on hard negatives mined from layer 1 on train + synthetic distractors; runs only on ~100-300 candidates per crop | high (copisteria precision +20 points [src, other domain]; ours: false heads on text/digits/o/neighbours, normal-as-small) | medium (4-6 d) | own net; ~0.1-0.3 M params; cheap in time |
| 3 | **Staff-geometry post-filter and input channels**: drop heads whose centre is outside the crop's own staff band plus ledger allowance; add y-in-staff-space coordinate channels (CoordConv); score penalty for off-grid y (heads sit on half-integer staff places); needs the segmenter's staff lines | medium (neighbour-system heads, ledger heads) | low (1-2 d) | none; no head-F1 ablation published [none found] |
| 4 | **Hard-negative training of layer 1**: oversample mined false-positive crops; synthetic dense seconds/clusters, cue/grace heads, fingering digits and text; penalty-reduced focal loss check; Gaussian sigma and decode kernel for touching heads; sub-cell offset | medium-high (chords/seconds, small heads) | medium (3-5 d) | Verovio (LGPL) per sota-5 |
| 5 | **Per-class thresholds + post-hoc Platt/isotonic calibration** on a held-out split of val (not the F1 val); calibrator input: layer-1 peak, verifier probability, TTA disagreement; output: calibrated p and an "unsure" flag for the LLM reader | medium (+0.2-0.5 F1 from thresholds [est]; the flag is for downstream) | low (1-2 d) | [src] 2405.20459: AP unchanged, D-ECE 12.8 -> 0.9 |
| 6 | **Ensemble teacher -> distil student**: 3-5 members with different seeds/fonts/augment; average heatmaps on unlabelled real crops; accept pseudo-labels only where the teacher agrees with the symbolic truth (sota-5 rule); retrain the 2.9 M student | medium (ensemble +5 to +9 AP on real in the only OMR study [src]; distilled share unknown) | medium (3-5 d GPU, small nets) | own |
| 7 | **TTA on flagged crops only**: scale 0.9/1.0/1.1 of staff space, average heatmaps; flag by disagreement | low-medium (+0.2-0.4 [est]; CenterNet flip +1.8 AP, multiscale +4.3 AP on COCO [src]) | low (1 d) | own; 2-3x time on <20 % of crops |
| 8 | **Scale/ossia robustness**: staff-space jitter 20-28 px, per-staff scale normalisation (ossia, cue staves) | low-medium | low | the [src] 8-12 px drop-off warning refers to detectors at one scale |
| 9 | Speed pass: profile; fp16 + channels_last + TensorRT/torch.compile; crop batching in size buckets; ink-mask skipping; CPU fp32 ONNX/OpenVINO; INT8 only on measured win; mixed INT8 (backbone only) if tried | needed for 2 s; no F1 gain | medium (3-4 d) | ORT MIT, TensorRT free; Embedl recipe [src] |
| 10 | Stride 2 for the head channel only | low (no evidence) [est] | high (FLOPs x4 on the head path) | skip unless audit shows centres 1 cell apart |

**Order I would run:** 1 -> (3 and 5 in parallel with 2) -> 4 -> 6 -> 7 -> 9. Stop when the audit shows the remaining errors are GT errors.

**Not recommended**
- RF-DETR / D-FINE for heads: patch 16 (RF-DETR), no music benchmark, INT8/fp16 export hazards [src]; only worth testing as a verifier backbone, not as the detector.
- Train-time calibration losses (cost 1-2 AP) [src].
- Adversarial domain adaptation (48.9 vs 73.7 [src, sota-1]).
- INT8 of the whole detector before measuring on stems and ledger lines.
- Staff-line removal as a preprocessing step: no evidence it helps a CNN detector; adds a failure source [est].

## 7. Not found / limits

- No 2024-2026 notehead F1/AP on real printed piano scans; no stride-2 vs stride-4 comparison; no seconds/cluster study; no hard-negative study
  in OMR besides copisteria's docstrings; no D-FINE INT8; no small-object INT8 study on CNN heatmap detectors; no DenseNet fp16 benchmark on
  a modern GPU; no verified RTX 4090 INT8-vs-fp16 number for conv nets (a forum title says INT8 slower).
- Several facts are search summaries [snip], especially DCR, CLOD, focal vs OHEM, YOLC, Choi accidental numbers, INT8 on YOLO.
- Fetches of PDFs (CenterNet pdf, GREC 2017, ORT cross-platform) returned binary; the ar5iv / HTML versions were read instead.
- I did not read our code or val results (limits of the brief); all "[est]" gains must be checked on the audit in rank 1.

## 8. Sources

- https://ar5iv.labs.arxiv.org/html/1904.07850 (CenterNet: collision count, NMS ablation, TTA table, ResNet-18 speed) - read at the source
- https://transactions.ismir.net/articles/10.5334/tismir.157 (Tuggener 2024: ensembles, finalise, confidence cut, 8-12 px) - read at the source; no per-class table in the text
- https://arxiv.org/html/2405.20459 (post-hoc Platt/isotonic for detectors) - read at the source (first 100 000 characters)
- https://arxiv.org/html/2312.06645v1 (KDE calibration of detectors, TS, TCD) - read at the source
- https://huggingface.co/embedl/rf-detr-base (INT8 RF-DETR on TensorRT) - read at the source
- https://arxiv.org/html/2511.09554v2 (RF-DETR: latency, APs vs resolution, fp16/quantisation warning, queries) - read at the source (first 100 000 characters)
- https://arxiv.org/html/2609.16085 (INT8 portability: ORT on i9, Pi 5, Orin, A53) - read at the source
- https://arxiv.org/html/2607.24981 (integer-only LW-DETR, PTQ/QAT, APs on COCO and VisDrone) - read at the source
- https://www.cs.rit.edu/~rlaz/files/choi_icdar_2019.pdf, https://www.cs.rit.edu/~rlaz/files/Choi_GREC_2017.pdf (accidentals in dense piano) - search snippet only (PDF binary)
- https://arxiv.org/abs/1708.01806 (notehead CNN, F 0.97 handwritten) - search snippet only
- https://link.springer.com/article/10.1007/s10032-024-00485-8 (unified OMR evaluation; Audiveris COMREF) - search snippet only
- https://www.mdpi.com/2076-3417/15/5/2857 (Full-Scale Piano Score Recognition: YOLOv8 for staves/dynamics, no notehead model) - search snippet only
- https://arxiv.org/abs/1708.02002 (focal loss vs OHEM); https://arxiv.org/pdf/2008.07294 (AP-Loss, OHEM comparison) - search snippet only
- https://arxiv.org/pdf/2404.06180 (YOLC: heatmap downsampling, Gaussian filter before decoding); https://arxiv.org/pdf/2212.11542 (Mask Focal Loss) - search snippet only
- https://arxiv.org/pdf/2509.22365 (HierLight-YOLO, P2 +3.2 AP50), https://arxiv.org/pdf/2512.16493 (YOLO11-4K P2 slight gain), https://arxiv.org/pdf/2609.14560 (stride-4 vs resolution) - search snippet only
- https://arxiv.org/pdf/2303.08747 and https://openaccess.thecvf.com/content/CVPR2023W/EarthVision/papers/Meethal_Cascaded_Zoom-In_Detector_for_High_Resolution_Aerial_Images_CVPRW_2023_paper.pdf (DCR; zoom-in cascade) - search snippet only
- https://arxiv.org/pdf/2211.13993 (CLOD), https://arxiv.org/pdf/2303.06999 (loss inspection, WACV 2024), https://arxiv.org/pdf/2609.21822 (benchmarks incomplete, 2026) - search snippet only
- https://arxiv.org/pdf/2508.19600 (YOLO12 PTQ robustness), https://arxiv.org/pdf/2511.13453 (YOLOv8 on Android INT8), https://arxiv.org/pdf/2212.01593 (RepVGG QAT) - search snippet only
- https://intel.github.io/neural-compressor/2.3/docs/source/validated_model_list.html (Xeon INT8 3.5x ResNet-50, vendor) - search snippet only
- https://arxiv.org/pdf/1909.00948 (HarDNet), https://arxiv.org/pdf/1905.05661 (ladder DenseNets; concat copy cost) - search snippet only
- https://forums.developer.nvidia.com (RTX 4090 ResNet-50 INT8 slowdown thread, title only); https://arxiv.org/pdf/2203.07908 (SwiftNet fp16 about 2x) - search snippet only
- https://arxiv.org/pdf/2111.00902 (PicoDet) - search snippet only
- https://arxiv.org/pdf/2303.12246 (conformal keypoint detection) and the heatmap landmark temperature-scaling work (ora.ox.ac.uk) - search snippet only
- https://arxiv.org/html/2605.18436 (MusiCorpus), https://github.com/kobimusic/copisteria, sota-1 and sota-5 files - as cited there
