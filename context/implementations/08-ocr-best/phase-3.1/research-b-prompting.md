# Research B: prompting methods for visual reading (mixed reader)

Date: 2026-12-07. Audience: AI agents. Source: web search and fetches, 2023-2026.

Marks used for every number:
- "read at the source" = from the fetched paper text (a small model summarised the page, so treat digits as ±typo).
- "abstract only" = only the abstract page was read.
- "search snippet only" = only the search result text was seen.
- "(estimate)" = my own inference, no source.

Limits of this research:
- The 2026 arXiv ids could not be cross-checked outside the fetch tool.
- No paper tests our exact case (hints drawn on a crop of printed piano music, one LLM call).
- Nothing was found on prompting for OMR with a vision LLM beyond benchmarks (see end of section 9).

## Summary

1. Strongest evidence: feedback from an external check beats self-review. In Liao et al. (CVPR 2025), GPT-4o intrinsic self-correction gained little or hurt; a VLM yes/no check per region gave +7.4 / +8.4 points at round 3; an oracle yes/no gave +23.9 / +27.7 (read at the source). A code check (durations, beams) is a cheap oracle for part of our errors (estimate).
2. A yes/no check per candidate on a crop or mark works better than one multiple-choice call. GPT-4o RefCOCO val 71.7 vs 62.1 (read at the source). Cost is one call per candidate. Tell the verifier "if uncertain, answer False" (it acts as a switch, not a dial).
3. Verbalised confidence of VLMs is poorly calibrated (abstract only). Detector confidence given as text hurt or did nothing for 4 of 5 models (GroundCount, read at the source). Do not give numeric confidences. Filter hints by threshold instead.
4. Detector hints: precision matters more than recall. Lowering the detector threshold 0.5 to 0.3 cost every model 1.3 to 16.9 points (read at the source). Our case: 65 % of errors copy a wrong hint, so drop low-precision hint kinds.
5. Models follow wrong text hints: sycophancy and prompt-induced hallucination are documented (abstract only / search snippet only). Asking the model to acknowledge or justify the cue does not reliably cut cue-following (abstract only). Warnings in the prompt are untested as a fix.
6. Mark style changes accuracy a lot: up to 21 points on the same items; text size and label position matter most, colour and shape less (read at the source). Evaluate 2 to 3 mark variants on val. No single style is best for every model.
7. Zoom or crop-and-refine methods give small gains at large cost on photos: Zoom-Refine +2 to +5 points at 3.5x time (read at the source). Our crops are already 1-3 bars. Expect low gain. Document layouts are a stated weak point of ZoomEye (read at the source).
8. Self-consistency has diminishing returns on modern models and can add noise on items already solved (abstract only). This matches our result that a second reading did not help. Use disagreement only to route an item to a check, not to vote.
9. Structured output: evidence is on text LLMs only. Strict formats hurt reasoning (abstract only), with disputed replication. No vision-specific result found. A per-mark verdict schema is a different thing and is worth a test (estimate).
10. Draft-edit versus rewrite for visual reading: nothing found. Anchoring evidence says drafts pull the model (search snippet only). Our hints are already a draft.
11. Telling the model its common errors: mixed, usually small (+0 to +3 points text tasks, one +21 on code-error labelling with descriptions) (search snippet only). Cheap, so worth one A/B.
12. Invented extra items grow late in long enumerations (ICCV 2025, search snippet only). Our "invented extra noteheads" fits. Shorter crops or per-staff output lists may help (estimate).

## (a) Numbered marks on the image (set-of-mark)

What: overlay numbered marks, masks or boxes on regions, then refer to them by number.

Results:
- Set-of-Mark (Yang et al. 2023), GPT-4V. RefCOCOg ACC@0.5: 25.7 without marks, 86.4 with marks (read at the source). Flickr30K R@1: numbers plus masks 84.4, plus boxes 89.2 (read at the source). Only about 100 images per dataset (read at the source).
- Only GPT-4V read the marks; LLaVA-1.5 and MiniGPT-v2 could hardly use them (read at the source). Follow-up 2404.16375: other models need fine-tuning to read marks (search snippet only). A GPT-6.2 model reading marks is untested in the sources, but our own result (96.5 % noteheads) shows it reads them.
- Known weak points (SoM authors): centre-placed marks can sit on the wrong object; numbers can clash with arithmetic or text in the image; letters can clash with document text (read at the source).
- Marks on small or unclear objects degrade GPT-4o (3DAxisPrompt, search snippet only).

How marks should look (VPBench, 2512.17875, nine VLMs, 16 variants of a default small red circle with a label above):
- Up to 21 points swing on the same image-question pairs from marker style (read at the source).
- Largest effects: text size and label position. Smaller effects: colour, shape (read at the source).
- Llama 4 Scout and InternVL lost 10+ points when the text got smaller (read at the source).
- No marker style was best or worst for all models. Every model had at least one variant that changed accuracy significantly (read at the source).
- JPEG quality shifts rankings on depth tasks (read at the source). Send PNG or high JPEG quality to the Codex CLI.

Number anchoring (2605.11218, six small VLMs): a visible number on the image shifted quality scores by 0.6 to 2.4 points on a 0-10 scale; anchors explained 18-77 % of variance (read at the source). That task asks to rate the image, so an ID label is a different case. Risk for us is low but not zero (estimate).

Fit to our reader: already in use. Do not redesign blind. Run a small grid on val: label size (small / large), label position (outside the head, above the staff), box colour, and an arm with only the problematic mark kinds drawn. Cost: render time only, plus one reader pass per variant (estimate).

## (b) Zoomed tiles and crops

- Zoom-Refine (2506.01663, training-free, two passes: answer from the downsized image, predict a box, crop at full resolution, answer again). MME-RealWorld reasoning, InternVL3-78B: 49.62 to 53.22; HR-Bench 8K: 69.1 to 74.1 (read at the source). Time 447 min against 128 min baseline, about 3.5x (read at the source). Only one round tested (read at the source).
- ZoomEye (2411.16044, tree search over sub-regions). V*: LLaVA-v1.5-7B 48.68 to 83.25; Qwen2.5-VL-3B 76.96 to 89.01; HR-Bench 4K InternVL2.5-8B 66.00 to 75.13 (read at the source). The abstract's +17.69 does not match the tables (read at the source). Call count not reported. Authors say it is less suited to document layouts, and some MME-RealWorld subtasks fell (read at the source).
- LVLM-Count (2412.00686): split the image along cuts that avoid objects, count per sub-image, sum. FSC-147 MAE GPT-4o 25.57 to 17.86; crowded scenes (>=100 objects) 89.22 to 57.87; a naive straight cut made it worse, 25.57 to 33.04 (read at the source). Cuts must not split objects. Fit: bar lines are natural cuts, a straight pixel cut is not.
- Crop versus marks as a verifier input (Liao et al.): RoI crop F1 61.71 vs marks 56.16 for LLaVA-1.5; for ViP-LLaVA marks won, 60.47 vs 58.18 (read at the source). Model dependent. GPT-4o and GPT-4V crop-versus-marks results are in the CVPR 2025 supplement and were not read.
- Thin symbols are hard for Sol: in OmniScore-Bench, symbol localisation F1 91.0 overall, but thin-symbol F1 58.9, and 72.3 with a one-pixel tolerance (read at the source). That hints at precision limits on thin stems and beams (estimate: one tile per staff, upscaled, could help the thin items).

Fit: low to medium. The gain is large on 4K-8K photos and small on already-cropped inputs. Try only one variant: render each staff of the crop as its own enlarged image next to the full crop (cost: about 2x image tokens, no extra call).

## (c) Structured output schema against free text

- Tam et al. (2408.02442, EMNLP 2024 industry), text LLMs: stricter format constraints lower reasoning accuracy; classification can be equal or better; key order can interfere (abstract only / search snippet only). Replications disagree: dottxt reports no loss for Llama-3-8B; a replication found a loss for GPT-4o-mini (search snippet only).
- JSONSchemaBench (2501.10868): constrained decoding can speed generation by 50 % (search snippet only). Our case has no constrained decoding via Codex CLI (estimate), only a schema in the prompt.
- Vision extraction (invoices, documents): JSON validity 95-100 % for strong open VLMs, low for small OCR models; below 4B parameters, schema compliance is the bottleneck; "schema echo" errors (search snippet only). A 2025 invoice benchmark found native image reading generally beat structured approaches (search snippet only).
- OmniScore-Bench: answers had to be JSON or MusicXML with no fences. Stripping code fences raised scoreable answers a lot for some models (Qwen 3.7 Plus 341 to 2,824) (read at the source). Format failure can look like content failure.
- Nothing found on schema field order for visual extraction, or on "reason first, then fill JSON" for vision.

Fit: low for the main annotation. Keep free-text annotation. Option worth a test: add a second block with one verdict per hint id (keep / drop / move) so the model must decide each mark explicitly (estimate, see section d and h).

## (d) Ask for edits to a draft instead of a full rewrite

What was found:
- Nothing on "list of corrections to a given visual reading" for vision LLMs. Searched for OCR post-correction by VLM: no hit.
- Self-correction in VLMs without outside feedback is weak: VLMs struggle to fix their own answers by repeated inference alone (He et al., ACL 2025 Findings, abstract only). Intrinsic self-review in Liao et al. changed GPT-4o ADE20k accuracy 33.81 to 37.50 at round 3, with a swing down in between (read at the source).
- Anchoring in text LLMs is wide and simple mitigations (chain of thought, reflection) did not help GPT-4 / GPT-4o (2412.06593, abstract only / search snippet only). No vision-specific anchoring test found.
- Sycophancy in LVLMs: leading queries worsen it (2408.11261, abstract only). PENDULUM: a model counted 3 correctly, then adopted a user's wrong 2 (2512.19350, search snippet only).
- Prompt-induced hallucination (2601.05201): asked about four objects when three exist, models conform more as counts grow (abstract only). Ablating a few attention heads cut it by at least 40 % (abstract only; not usable through an API).
- Code editing (diff vs whole file), text only: whole-file output was more reliable on older GPT models; diff formats cut wasted output; mixed on newer models (search snippet only). No numbers found that transfer to us.

Fit: low expected gain, medium risk. The mixed reader already works as "draft (hints) in, full annotation out". An edit-only output would save output tokens (the annotation is long), but would raise anchoring (estimate). If tried, make the output a list of rejected or added marks, and run on val against the full rewrite.

## (e) Narrow yes/no or multiple-choice checks on a patch

Evidence for:
- Binary Verification for Zero-Shot Vision (2511.10983), GPT-4o, one True/False question per candidate shown as a mark: RefCOCO val ACC@0.5 71.7 vs 62.1 single-pass multiple choice, 63.6 with majority vote, 8.4 for open GPT-4o; Spatial-Grid 95.0 vs 47.2; BLINK-Jigsaw 56.8 vs 51.6 (read at the source). Majority vote sometimes hurt. Calls: about one per candidate, plus one when the result is not exactly one True (read at the source).
- Liao et al. (CVPR 2025): decomposing into yes/no checks gave reliable feedback; VLM verifier gains of +7.36 (ADE20k) and +8.43 (COCO) for GPT-4o at round 3, abstract says up to 5 points for a simple automated check and 15+ for noise-free feedback (read at the source / abstract only).
- Their verifier can flip a correct answer to wrong, and open models ignored explicit correction feedback in about 25 % of cases (read at the source).
- Crop-per-candidate verification as a precision filter in detector cascades (polyp detector plus Qwen-VL; GPT-5-mini crop verifier with strict keep/drop rules including "reject truncated crops") (search snippet only). A trained verifier beat a yes/no VLM gate at a fixed false-accept rate (search snippet only).
- Woodpecker (2310.16045): question-guided check of claims, POPE accuracy +30.66 / +24.33 points for MiniGPT-4 / mPLUG-Owl (search snippet only). Old and weak models; no GPT-class numbers.

Calibration:
- VLM verbalised confidence is overconfident (Groot 2024, 2504.14848, 2604.02543, search snippet only). Reasoning models are better calibrated (2505.20236, abstract only). A two-stage "visual confidence-aware prompting" exists; gain not read.
- The "if uncertain answer False" instruction works as a switch, not a tunable knob; calibration and yes-bias were not measured (read at the source).
- POPE-style yes/no has a yes-ratio metric; adversarial negatives (objects that co-occur with real ones) are where models confirm absent objects (search snippet only). Our invented noteheads sit next to real ones, so they are adversarial negatives (estimate).
- With the Codex CLI there are no token log-probs, so no probability-based calibration (estimate).

Fit: high for the "invented extra notehead" class (112 of 291 own errors). Design (estimate): for each notehead the reader wrote that has no hint under it (or each hint it dropped), render a tight crop with the head marked, ask "is there a notehead exactly here? yes/no/unsure", and treat "unsure" as keep-the-programmatic-view. Use a cheaper model or low effort. Cost: one call per candidate, so route only the unsupported ones. Test balanced positives and negatives so yes-bias shows.

## (f) Self-consistency and selective re-reading

- Self-consistency still helps on weak setups but its edge shrinks on modern models. Gains flatten early and can drop at high sample counts, read as noise on items already solved (2511.00751, abstract only / search snippet only).
- Adaptive stopping: Adaptive-Consistency needs on average 3.3x fewer samples, up to 7.9x (2305.11860); CASE saves 85 % tokens and gains +2.24 points (EMNLP 2026 Findings); ReASC up to 70 % lower cost (search snippet only). All text reasoning, none visual-perception.
- VLM variant: AVIS adaptive test-time scaling (search snippet only). No VLM paper found that re-reads only where samples disagree.
- Majority voting over MCQ answers hurt on BLINK-Jigsaw, 51.6 to 45.2 with 3x vote (read at the source).
- Our own result: a second reading plus a judge did not help.

Fit: low as a vote. Medium as a router. Use disagreement between the reader and the programmatic OCR, or between two cheap reader passes at the notehead level, to decide which noteheads go to the yes/no check in (e). Medium effort gave a small gain at 1.5x time in our run; GPT-5 spatial tasks show medium effort as the usual sweet spot and high can time out (SpatialViz-Tiny low 54.24, medium 56.78, high 52.54 with timeouts counted wrong) (search snippet only). RF100-VL detection: high effort did not improve (search snippet only).

## (g) Checks that code can run, and a repair loop

- Render-and-compare for visual-to-code: ChartIR, METAL, RRVF render the generated code and compare with the source (search snippet only). RRVF's trained model beat the stronger model that gave feedback (search snippet only). No numbers read.
- Sheet music: Image2Struct (2410.22456) renders the model's LilyPond and scores it against the source image; best sheet-music score 0.402 against 0.830 for LaTeX equations (search snippet only). Single pass, no repair loop. No work found on a render-and-repair loop for sheet music.
- OmniScore-Bench (2611.17870) shows count-versus-evidence gaps: Opus count F1 59.7 but evidence F1 10.3; Sol 75.6 and 85.8 (read at the source). Lesson: check components, a plausible total can hide wrong items.
- External feedback is what works. Oracle yes/no feedback: GPT-4o ADE20k 33.81 to 57.78 over three rounds; intrinsic review 37.50 (read at the source). A code check is a partial oracle.
- Checks available to us (estimate): bar duration versus the time signature, beam groups with stems, notehead count per stem, chord size, voice overlap, grace notes, ties across bars, stem direction per beam.
- Failures a check can find without an LLM (estimate): a bar with the wrong total duration; a beam with one head missing; an extra head that breaks a count.
- Repair loop (estimate): when a check fails, send only the failing bar, the failed rule in words, and the crop. Do not send "please review". Cap at one or two rounds; Liao shows gains still rising at round 3 but with diminishing steps.

Fit: high for cost, medium for coverage. Many invented noteheads may still satisfy durations (a duplicated head on a chord does not change the bar length), so pair with (e).

## (h) Showing hints of unknown reliability without anchoring

- GroundCount (2603.10978), YOLOv13x detections added as text to the prompt (class, index, 3x3 grid position, confidence), 0.5 threshold:
  - PhD counting: Ovis2.5-2B 74.7 to 81.3 (+6.6); four of five models +6.2 to +7.5; InternVL3.5-1B fell 64.0 to 62.5 (read at the source).
  - Threshold 0.5 to 0.3 hurt every model by 1.3 to 16.9 points (read at the source). Authors: precision outweighs recall.
  - Removing confidence scores helped four of five models by 0.1 to 4.8 points; removing position information hurt strong models and helped weak ones (read at the source).
  - For Molmo2, boxes drawn on the image gave 71.1 against 74.9 for text hints (read at the source). One model, one benchmark.
- Hints can pull the model against the image: VLMs favour the prompt over image evidence (2601.05201, abstract only). Option-redirecting text (a plausible wrong option in the text) cost up to 53.1 points on four VQA sets; a prompt warning that the text may be unreliable was used as a template, not measured as a fix (abstract only / search snippet only).
- Cue acknowledgement: models can mention a cue and still follow it; asking for evidence and acknowledgement does not consistently improve resistance (2611.27389, abstract only).
- OCR text as input helps on text-heavy tasks but costs length (TAP-VL, search snippet only). No study of noisy OCR hints found.

What this suggests (estimate):
1. Raise the precision of hints before showing them: drop kinds with measured low precision (use the e00b/e00c per-kind precision on val) rather than show low-confidence ones in grey.
2. No numeric confidence in the text. If a split is needed, two classes only (drawn / not drawn), chosen by the programmatic threshold.
3. A/B: hints as image only, text only, both (current). GroundCount saw text beat boxes for one model.
4. Put the hints as "candidates to check, some are wrong" and ask for a per-mark verdict (keep or drop) before the annotation. This counts as an explicit decision per hint (estimate); acknowledgement alone did not help in 2611.27389, so test the effect, not the wording.
5. Show the same mark kinds always in the same style, so the model learns what a mark means (VPBench: style matters).

## (i) Telling the model its common errors

- Text LLMs, mixed evidence (search snippet only for all):
  - Logical-error classification with descriptions of the error categories: GPT-3.5 35 % to 56 % (2404.19336).
  - Error Reflection Prompting: GSM8K GPT-3.5 74.6 to 77.8, smaller on commonsense (2508.16729).
  - Naming nine error types in a maths prompt: negligible gain, order mattered (2406.00755).
  - Translation quality: error-type explanations and missed-error examples improved span metrics, not human correlation (2603.10775).
  - Radiology: examples helped only if relevant and specific (2504.04336).
- Nothing found for vision-language readers listing their own failure modes. Nothing comparing "do not do X" lines with a common-mistakes list.
- Hallucinated objects appear more often later in a response (ICCV 2025, search snippet only). Unconditional suppression can shorten answers and lower recall (AACL 2026, search snippet only).

Fit: low to medium, near zero cost. Add 3 to 5 lines describing the top error classes of our own val map (invented extra heads; a wrong hint copied; the specific wrong-hint patterns), each with a concrete image-based test ("a head exists only if a filled or open oval is visible at the mark; a mark on a stem or beam is not a head"). Compare A/B on val. Expect small gains (estimate).

## Ranked list: what to try on our reader

Errors: 65 % copy a wrong hint; 35 % own (112 of 291 invented extra heads). Gain labels are estimates.

| # | Try | Gain | Cost | Basis |
|---|-----|------|------|-------|
| 1 | Code checks (duration, beams, counts) with a targeted one-bar repair call when a check fails | medium (own errors, partly) | very low, calls only on failures | (g), Liao oracle gap |
| 2 | Yes/no check per unsupported or disputed notehead on a tight crop, "unsure" counts as keep programmatic | high for invented heads | one cheap call per candidate; route by disagreement | (e), Hu, Liao |
| 3 | Cut hint noise: drop mark kinds with low val precision; no numeric confidence; compare text-only / image-only / both | high for the 65 % copied hints | zero extra calls; one val run per arm | (h), GroundCount |
| 4 | Per-hint keep/drop verdict list before the annotation | medium | more output tokens, same call | (h), untested; anchoring papers say wording alone is weak |
| 5 | Mark style grid on val (label size, position, colour; not covering the head) | medium | render only, one val pass per arm | (a), VPBench |
| 6 | Short list of the reader's known errors with image tests in the prompt | low to medium | zero | (i), mixed evidence |
| 7 | One enlarged tile per staff beside the full crop | low to medium | about 2x image tokens | (b), thin-symbol result in OmniScore |
| 8 | Medium effort only on disputed bars | low to medium | 1.5x on those bars | our run, GPT-5 spatial snippet |
| 9 | Edit-only output (list of changes to the hints) | low, risk of anchoring | fewer output tokens | (d), no direct evidence |
| 10 | Second full reading with vote or judge | low (already shown no help) | 2x | (f) |
| 11 | JSON schema for the whole annotation | low | none | (c), no vision evidence |

Suggested order: 3 (free), 1, 2, then 5 and 6. Run each as one arm on val with the same crops and read crop-level exact match and notehead accuracy (our two metrics). Report separately the effect on copied-hint errors and invented-head errors.

## Nothing found

- Edit-list versus full rewrite for visual reading (d).
- Anchoring to a draft in VLMs, as a direct test (d).
- Calibration or yes-bias of GPT-class models on per-candidate yes/no crop checks (e); only the POPE yes-ratio idea and general overconfidence results.
- A VLM paper that re-reads only where samples disagree (f).
- Render-and-repair for sheet music (g).
- Effect of a warning that hints may be unreliable, measured (h).
- Prompting studies on OMR with a vision LLM and OMR hints. MusiXQA: GPT-4o + RAG + OMR slightly raised G-Acc and slightly lowered PNLS (search snippet only). LEGATO 2 (2607.05769): symbolic transcription helps frontier LLMs on dense scores, an example only (search snippet only).
- Optimal numeric label placement and clutter effects (a).

## Sources

- Set-of-Mark, 2310.11441: https://arxiv.org/abs/2310.11441 (full text read via ar5iv)
- Follow-up on tags for other MLLMs, 2404.16375: https://arxiv.org/abs/2404.16375
- Visually Prompted Benchmarks Are Surprisingly Fragile, 2512.17875: https://arxiv.org/abs/2512.17875
- Numeric anchors on VLM judgments, 2605.11218: https://arxiv.org/html/2605.11218v1
- Medical visual prompts can mislead, 2501.02385: https://arxiv.org/pdf/2501.02385
- 3DAxisPrompt, 2503.13185: https://arxiv.org/pdf/2503.13185
- Zoom-Refine, 2506.01663: https://arxiv.org/html/2506.01663v1
- ZoomEye, 2411.16044: https://arxiv.org/html/2411.16044v3
- LVLM-Count, 2412.00686: https://arxiv.org/html/2412.00686v4
- Let Me Speak Freely, 2408.02442: https://arxiv.org/abs/2408.02442
- dottxt rebuttal: https://blog.dottxt.ai/say-what-you-mean.html ; replication: https://dylancastillo.co/posts/say-what-you-mean-sometimes.html
- JSONSchemaBench, 2501.10868: https://arxiv.org/abs/2501.10868
- OmniScore-Bench, 2611.17870: https://arxiv.org/html/2611.17870
- MusiXQA, 2506.23009: https://arxiv.org/abs/2506.23009
- MuseAgent-1, 2601.11968; LEGATO 2, 2607.05769: https://arxiv.org/pdf/2607.05769
- Image2Struct, 2410.22456: https://arxiv.org/html/2410.22456v1
- Self-correction in VLMs (He et al.), 2410.04055: https://arxiv.org/abs/2410.04055
- Anchoring bias in LLMs, 2412.06593: https://arxiv.org/abs/2412.06593 ; 2505.15392
- Sycophancy in LVLMs, 2408.11261: https://arxiv.org/abs/2408.11261 ; PENDULUM 2512.19350
- Prompt-induced hallucination, 2601.05201: https://arxiv.org/abs/2601.05201
- Option-redirecting bias, 2609.32489: https://arxiv.org/abs/2609.32489
- Cue acknowledgment, 2611.27389: https://arxiv.org/abs/2611.27389
- GroundCount, 2603.10978: https://arxiv.org/html/2603.10978
- Binary Verification for Zero-Shot Vision, 2511.10983: https://arxiv.org/html/2511.10983v1
- Can LVLMs correct semantic grounding errors by themselves, 2404.06510: https://arxiv.org/html/2404.06510v2
- Woodpecker, 2310.16045: https://arxiv.org/abs/2310.16045
- Seeing is Believing (verbalised calibration), 2505.20236: https://arxiv.org/abs/2505.20236 ; 2504.14848 ; 2604.02543 ; 2405.02917
- POPE 2305.10355 ; RePOPE 2504.15707 ; H-POPE 2411.04077
- Self-Consistency Is Losing Its Edge, 2511.00751: https://arxiv.org/pdf/2511.00751 ; Adaptive-Consistency 2305.11860 ; CASE (EMNLP 2026 Findings 1983) ; ReASC (ACL 2026 Findings 1085) ; AVIS
- Error-prompting studies: 2404.19336, 2508.16729, 2406.00755, 2603.10775, 2504.04336
- Hallucination position in long responses (ICCV 2025, Zheng et al.); deflection benchmark 2604.12033
- GPT-5 effort studies: 2508.13142 (spatial), 2509.23108 (imagery), Roboflow RF100-VL via latent.space/p/gpt5-vision
- Detector plus VLM verifier cascades: 2512.12492 ; 2611.11873
- Diffs versus whole files: https://aider.chat/docs/benchmarks.html ; 2609.05779 ; 2604.27296
