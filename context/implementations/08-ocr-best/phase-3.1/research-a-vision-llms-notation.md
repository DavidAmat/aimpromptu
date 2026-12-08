# 08 Phase 3.1, research A: vision LLMs reading music notation and dense small symbols (2025-2026)

Only AI agents read this file. Research subagent, 2026-12-07. Nothing was run; no LLM CLI was used. It does not repeat `phase-4/sota-3-end-to-end.md` (trained OMR models)
or `phase-4/sota-4-tools.md` (tools, products).

Marks on every number:
- "read at the source" = the paper page was fetched and a fetch tool summarised it (a small model did the summary, so a copied digit can be wrong; the key ones are marked "check" if they drive a decision);
- "abstract only"; "search snippet only"; "(estimate)" = my judgement.
Where a PDF came back as unreadable binary I used the HTML version or say so. OMR-NED, TEDn, SER, CER are **error rates (lower is better)** unless stated.

## 1. Summary

- **No benchmark found measures what we measure.** Every published test of a general vision LLM on notation is page-level or QA; none is per-crop (1-3 bars), none reports per-notehead accuracy, none gives the model detector hints. Our 62 % crops / 96.5 % noteheads cannot be compared with any published number (estimate).
- **Frontier LLMs on whole piano pages were bad until late 2026.** GPT-5 on IMSLP piano pages: OMR-NED 98.7, TEDn 96.7 (Legato 1, ICLR 2026, read at the source). Gemini 3.1 Pro on the same kind of pages: OMR-NED 89.1 (Legato 2, 2026-07, read at the source). Both are near "nothing matches".
- **Newer generation is far better but still far from a specialist.** Cecilia (2026-11-20, read at the source): GPT-6 Astra OMR-NED 0.41-0.47 on rendered/camera string quartets and 0.32-0.37 on Lieder, Gemini 4 Argon 0.55-0.73, **Claude Fable 5.1 0.65-0.85 (worst in every column)**. The trained specialist: 0.18-0.25. Page level, prompts and effort not reported.
- **The image is the bottleneck, not the reasoning.** In MSU-Bench (ACL 2026) every model loses 17-36 points going from ABC text to the score image; the best image accuracy is 24 % (Claude Opus 4 24.2, Gemini 2.5 Pro 23.4). GPT-5-mini: 43.7 text vs 7.3 image (read at the source).
- **Cropping to the system helps.** Legato 2 credits system segmentation for "higher effective resolution" (read at the source). No paper tests zoom or crop size for a frontier LLM on notation (nothing found).
- **Output format.** For zero-shot frontier models ABC works best; MusicXML and kern failed outright in a pilot with Gemini (Rubato paper, audio task, read at the source). Direct MusicXML from GPT-6 Astra beat its own ABC on lyric and handwriting sets, not on notation-only sets (Cecilia).
- **Hints from a detector: the best-matching evidence is outside music.** GroundCount (2026-03): detector lines in the prompt gave +6.2 to +7.5 points on 4 of 5 small VLMs; lowering the detector threshold (more false hints) cost 1.3-16.9 points; "precision outweighs recall" (read at the source). This matches our finding that 65 % of errors copy a wrong hint.
- **Models follow wrong cues.** Visual sycophancy is documented in MLLMs; correct hints help, wrong ones hurt; lower image resolution increased sycophancy (EMNLP 2025, PENDULUM; search snippets only).
- **A VLM as verifier of a detector works if the verifier gets tags + boxes.** P&ID diagrams: assessor F1 0.876, mAP 0.728 -> 0.925 with Gemini 2.5 (read at the source). Red boxes drawn on the image gave recall 0.32 only.
- **Fine-tuning a small VLM beats prompting a big one on synthetic notation.** Qwen2.5-VL-7B + GRPO on 8 000 synthetic questions: 41.8 -> 70.6 % (above Gemini 2.5 Pro 55.4 %); Phi-3-MusiX (kern+) OMR G-Acc 68.4 vs GPT-4o 4.0 (read at the source). On real full pages a fine-tuned Qwen3-VL-8B reaches SER 17.1 vs 10.9 for a music-pretrained encoder (MuSViT, read at the source).
- **No product or repo was found that documents an LLM-based OMR pipeline with cost per page**, except PlayableNotes' terms (names OpenAI; $0.10 per line of music is my arithmetic from the price page; its benchmark page does not say an LLM reads the music).

## 2. Task 1: benchmarks of general vision LLMs on sheet music

| Source (date) | Models | Task / data | Numbers | Mark |
|---|---|---|---|---|
| Legato 1, ICLR 2026 (arXiv 2506.19065v2) | GPT-5 | full page -> ABC; OpenScore Quartets camera, Lieder rendered, IMSLP piano | TEDn 90.5 / 91.4 / 96.7; IMSLP piano OMR-NED 98.7. Legato itself TEDn 60.4 / 28.9 / 29.7, OMR-NED 44.3. SMT++ TEDn 98.6 / 95.5 / 97.7, OMR-NED 91.9 | read at the source |
| Legato 2 (arXiv 2607.05769, 2026-07) | Gemini 3.1 Pro (GPT-5 only in QA) | full page -> ABC, 3 in-context image/ABC pairs; Table 1 | OMR-NED PDMX-Synth 90.3; rendered quartets 93.5; camera quartets 94.1; rendered Lieder 90.9; camera Lieder 91.7; **IMSLP piano 89.1**. Legato 2: 23.5 / 17.1 / 31.6 / 27.6 / 43.6 / 34.2 | read at the source |
| Cecilia (arXiv 2611.27465, 2026-11-20) | GPT-6 Astra (ABC and direct XML, temp 0, 64k out), Claude Fable 5.1 (ABC), Gemini 4 Argon (ABC); service names as reported, no snapshots | one full page PNG -> ABC or MusicXML; 252 pages quartets, 64 Lieder, 100 handwritten | OMR-NED rendered quartets / rendered Lieder / camera quartets / camera Lieder: Astra ABC 0.447 / 0.320 / 0.435 / 0.355; Astra XML 0.413 / 0.323 / 0.465 / 0.370; Gemini 4 0.727 / 0.618 / 0.704 / 0.624; Claude Fable 5.1 0.821 / 0.767 / 0.845 / 0.820. Cecilia-OMR 0.251 / 0.184 / 0.231 / 0.227. Prompts, crops, reasoning effort of the ABC baselines not reported | read at the source |
| MSU-Bench (arXiv 2511.20697, v1 2025-11, ACL 2026) | Gemini 2.5 Pro, GPT-5, GPT-5-mini, Claude Sonnet 4, Claude Opus 4, Grok 4, Qwen3-VL-235B, Qwen2.5-VL-72B | 1 800 QA on whole scores (pitch, rhythm, harmony, form); ABC text vs PDF image | ABC overall: Gemini 2.5 Pro 49.4, GPT-5 47.3, GPT-5-mini 43.7, Sonnet 4 42.6, Grok 4 42.6, Opus 4 41.3, Qwen3-VL 41.2. PDF: Opus 4 24.2, Gemini 2.5 Pro 23.4, Sonnet 4 22.3, Qwen2.5-VL-72B 21.6, Gemini Flash 20.6, Qwen3-VL 19.8, Grok 4 16.2, GPT-5-mini 7.3. LoRA fine-tune helps both modalities | read at the source (Table 2) |
| SSMR-Bench (arXiv 2509.04059, 2025-09) | Gemini 2.5 Pro, InternVL3-78B, Qwen2.5-VL-72B, Qwen2.5-VL-7B + GRPO | synthetic 4-choice questions on rendered scores (rhythm, chord, interval, scale) | visual: Gemini 2.5 Pro 55.4 (rhythm 44.8, interval 32.3), InternVL3 45.8, Qwen72B 45.6; Qwen7B 41.8 -> 70.6 after GRPO (rhythm 44.0 -> 66.5). ABC text: DeepSeek-R1 93.6 | read at the source |
| Legato 2 Table 3 | Gemini 3.1 Pro, GPT-5; Gemini 3 Flash, GPT-5-mini on MusiXQA | QA with and without a Legato 2 transcription as context | SSMR: Gemini 71.4 -> 92.7, GPT-5 51.8 -> 71.7. MusiXQA G-Acc 8.4 -> 25.3 (Flash), 8.0 -> 20.2 (mini) | read at the source |
| WildScore (arXiv 2509.04744, 2025-09) | GPT-4.1-mini 68.3 (image) / 65.8 (text only), Qwen2.5-VL 49.7, others lower | musicology MCQ on real score images | only GPT-4.1-mini gains from the image; perception probe (50 images): GPT-4.1-mini names the relevant symbol 52 %, InternVL 38 %, LLaVA 26 %. Reconstructing ABC: degrades on dense passages, omissions, repeated bars | read at the source |
| MusiXQA (arXiv 2506.23009, 2025-06) | GPT-4o | OMR questions on synthetic MusiX sheets | OMR G-Acc 4.0 (note durations/pitches of a bar); 8.4 with oemer output added (PNLS dropped) | read at the source |
| Rubato (arXiv 2605.24291, 2026-05) | Gemini 3.1 Pro | **audio** to score, not images | OMR-NED 98.6, 12 empty outputs | read at the source (audio, not relevant to reading) |

Which is best, on printed piano? Only Legato 1 (GPT-5) and Legato 2 (Gemini 3.1 Pro) tested piano pages: IMSLP piano, 32 real pages, OMR-NED 98.7 vs 89.1 (read at the source). Not the same run, so only "both are very poor at page level". The newer Cecilia generation puts GPT-6 Astra clearly first, Gemini 4 Argon second, Claude Fable 5.1 last, but on quartets and Lieder, not piano (read at the source). In MSU-Bench image-QA the Claude models and Gemini 2.5 Pro are level (22-24 %), GPT-5-mini far behind (read at the source). I found no per-model reading of Sol, Astra or Opus on cropped bars.

Not found: any benchmark of Claude on bar-level or note-level reading; any published number for GPT-6.2 Sol; any per-notehead accuracy of any frontier model.

## 3. Task 2: what made them better

- **System-level crops.** Legato 2 cuts systems with YOLOv8m so the VLM "processes each system at a higher effective resolution". Its page-level result 34.2 vs Legato 1 44.3 on IMSLP piano (read at the source). Not tested on a frontier LLM (nothing found).
- **Giving the model a symbolic transcription as context.** Legato 2 prompt for QA: "transcriptions may be imperfect, so prefer the image if they conflict". Accuracy: SSMR Gemini 71.4 -> 92.7 (read at the source). This is the same idea as our hints, but the hint was a full good transcription, not a detector's guess.
- **Prompt to stop refusals.** GPT-5 on full pages declined ("not legible enough to transcribe accurately"); a system prompt asking for valid ABC only and "a best guess when unsure" fixed it (Legato 1 appendix A.2, read at the source). Legato 2 D.1: valid ABC 2.1, "output only the ABC", three in-context image/ABC examples (read at the source).
- **In-context learning.** In the audio task it improved recall of the piece, not the transcription (OMR-NED 98.6 -> 97.6; Rubato, read at the source). For notation images no ablation was found.
- **Chain of thought.** Rubato: a "reasoning" prompt did not help (98.6 -> 98.6) and increased recall-from-memory (72 % of outputs started by naming the piece). Audio task, so weak evidence for us. No music-image ablation of reasoning effort found. Our own data (Sol medium +3 and +0.9 points) is the only effort measure we have.
- **Output format.**
  - ABC: shortest, bar lines explicit, best for zero-shot LLMs (Legato 1 argument; Rubato pilot: MusicXML failed, kern failed on one model, ABC worked best; read at the source).
  - Cecilia: GPT-6 Astra XML beat ABC on lyric and handwriting sets, ABC was better or equal on rendered quartets (read at the source). MusicXML is about 27.7 times longer than their compact format (read at the source).
  - Fine-tuned small models: kern+ (compact) gave OMR G-Acc 68.4 vs 9.2 for JSON; JSON models stay at "well-formatted but musically wrong" (MusiXQA, read at the source). For us: our custom line format is closer to kern+ than to JSON. Keep it compact.
- **Sampling.** Cecilia (its own decoder, not the LLMs): temperature 0.3 and 0.7 beat 1.0 at every candidate count; choosing between candidates by validity lowered macro OMR-NED 0.2591 -> 0.2232 (read at the source).
- **Batching.** In MSU-Bench asking all 12 questions of a score together helped Claude Sonnet 4 / Opus 4 and Qwen2.5-VL-72B (read at the source). Weak hint that more context per call is not harmful.
- **Fine-tuning instead of prompting.** GRPO Qwen2.5-VL-7B (+28.75 points, synthetic); Phi-3-MusiX kern+; fine-tuned Qwen3-VL-8B real full-page SER 17.1, MuSViT 10.9, prior best 20.0 (MuSViT, read at the source). Counter-evidence: Legato 2's Qwen3-VL-2B backbone had a higher (worse) OMR-NED than its default backbone on all 6 sets (piano 38.4 vs 34.2); the paper says one token per patch exhausts the context window (read at the source; sota-3 agrees on the direction).
- **Resolution of the encoder.** MusiXQA: Phi-3-V tiles the image into 336 px crops and the authors credit it with better small symbols; PaliGemma 2 at 448 px gave weak OCR (read at the source). MuSViT: 16x16 patches at 1024x1024 so one patch holds one notehead or accidental (read at the source).
- **Verification by rendering.** No music paper found. Outside music: RRVF, METAL, ChartIR (chart-to-code with render-compare loops; search snippets only; METAL +11.33 % over direct prompting with LLaMA 3.2 11B, snippet only).
- **Nothing found** on: number of bars per call, prompt ablations on crop size, zoom or upscaling for frontier LLMs on notation, hint-based prompts for music.

## 4. Task 3: other dense small-symbol tasks, failure modes and fixes

- **Counting and small objects.** Uniform downsampling erases local detail; "small object blindness" leads to invented and missed objects (Zoomer, arXiv 2505.00742, read at the source). Zoomer on GPT-4o: V* 56.5 -> 71.7 % with detector-chosen patches (15.2 points absolute); plain resize 41.9 % (-14.6); a plain crop 58 vs 57 %, a zoomed crop 64 % (read at the source). Detector misses still cause wrong answers.
- **Tiling dense images.** ABACUS splits dense images recursively into quadrants and assigns objects on a cut line to one quadrant to avoid double counting (search snippet only). Relevant to crops that cut a note at a bar line.
- **Detector hints in the prompt.** GroundCount (2026-03; small VLMs 1-4B, PhD counting): text lines per detection (class, index, 3x3 position, confidence) gave +6.2 to +7.5 points on 4 of 5 models (InternVL3.5-1B lost 1.5); detector alone 72.8 %; threshold 0.5 -> 0.3 cost 1.3-16.9 points; overlaying boxes (71.1) was worse than text (74.9) for Molmo2 (read at the source). The paper does not test copying of wrong detections directly.
- **VLM as assessor of a detector (P&ID, 7168x4561 px diagrams).** Gemini 2.5 Flash as judge: missing-object F1 0.813 (tags), 0.802 (boxes), 0.876 (tags + boxes); mAP 0.728 -> 0.925 after PaliGemma added the missing objects. Plain red-box highlighting: recall 0.32. VLMs "struggle" in dense areas. Gemma 3 had good recall but poor precision (many false positives) (arXiv 2510.03376, read at the source).
- **Detector first, VLM only where unsure.** YOLO high-recall screening, then Qwen-VL-Plus re-checks low-confidence items (arXiv 2511.19920, search snippet only). Sketch2Feedback: the VLM only phrases errors a checker confirmed; the hallucinations came from the classical perception stage (arXiv 2602.18520, snippet only).
- **Sycophancy to a hint.** Pi et al., EMNLP 2025: visual sycophancy is stronger than in text LLMs and **lower image resolution increased it**; PENDULUM: correct cues help, models prefer alignment with the prompt over visual grounding, OCR categories drop most; misleading-cue rates above 86 % (arXiv 2411.02708) (all search snippets only). Fine-tuning against misleading instructions makes models stubborn (arXiv 2509.16149, snippet only).
- **Handwriting.** "Generative recognition introduces hallucinated correction" (OmniHandwritingOCR 2026, CIKM, PDF unreadable; snippet only). Gemini on historical documents: most errors are omissions and punctuation (snippet only). Feeding OCR text of a document with the page image to an MLLM improved results by letting the model learn the OCR's error patterns (arXiv 2503.15195, abstract via snippet only).
- **Chemical structures.** GPT-5 86.2 % on simple molecular recognition, most others below 60 % (MolLangBench, ICLR 2026, snippet only); in MolRecBench-Wild a Gemini 2.5 Pro turned all bonds of a benzene ring aromatic (valid but counted wrong), and GPT-5 had the largest discrepancy from the truth on a complex molecule (CVPR 2026 supplement, snippet only). Nothing found on crowded labels specifically.
- **Circuits and schematics.** Benchmarks (AMSbench, CircuitPerception-Bench, OmniSch) conclude MLLMs "fail to reliably" ground entities on schematics (search snippets only). No numbers read.
- **Zoom tools and agents.** DeepEyes (7B, RL): V* 90.1 % (+18.9); caveats: models do "answer first, crop later" with a perfunctory crop (arXiv 2603.27494), RL zoom policies pick tiny meaningless regions (arXiv 2506.14821), repeated crop calls are slow (arXiv 2602.11858) (all snippets only).

## 5. Task 4: products and repos using an LLM for OMR in 2026

- **PlayableNotes**: terms name OpenAI and Cloudflare as providers that "read the music"; 1 credit per line of music (both staves); packs $10 / 100, $25 / 300, $70 / 1 000 credits; 1-2 min per reading; so about $0.10 per line (arithmetic from the price page, estimate) (read at the source). Its benchmark (17 uploads, 97.7 % bars exact, first blind run 82.3 %) does **not** say how the music is read, and tested no general LLM as a reader (read at the source). So the claim "PlayableNotes reads through an LLM" in `sota-4-tools.md` rests on the terms page only.
- **Songscription blog** (vendor): says Claude and Gemini "can recognise symbols with very high accuracy but convert them to wrong notes most of the time", falling back to even quarter notes and scale runs; no numbers, no test (read at the source). Treat as a claim, but the failure type (rhythm and pitch priors overriding what is on the page) matches Rubato's recall-from-memory finding.
- **Clarity-OMR** (GitHub, GPL-3.0, 2026-03): YOLO staff detection at 300 DPI, per-staff token recogniser, MusicXML; no LLM; no accuracy given (read at the source). **sheet-music-mcp** (2026-12): MCP servers wrapping oemer or Audiveris, plus a MusicXML diff tool (search snippet only). **ScanScore** (open source, Audiveris based) uses an LLM only to identify instruments (snippet only).
- **Frontier labs' pages (Cecilia citations):** GPT-6 Astra, Claude Fable 5.1, Gemini 4 Argon are the 2026-10/11 models tested; none of them is sold as an OMR product.
- Nothing found: an open repo that sends bar crops to a vision LLM together with detector findings; a cost per page for any LLM-based OMR other than the PlayableNotes arithmetic above.

## 6. Task 5: what this means for our errors

Our setup (crop of 1-3 bars, detector findings drawn, a text annotation per notehead) is **ahead of everything published** for frontier LLMs: published readers get page-level OMR-NED 0.32-0.99 (not comparable with 96.5 % noteheads) (estimate).

| Our error | What the evidence says | Source marks |
|---|---|---|
| Copying a wrong hint (65 %) | Wrong hints hurt; lowering the detector's confidence threshold (more wrong hints) lost 1.3-16.9 points; precision of hints matters more than recall; lower resolution raises sycophancy; drawn boxes are weaker than text for the VLM (71.1 vs 74.9) | GroundCount read at the source; sycophancy snippets only |
| Invented extra noteheads (the model's own errors) | Same failure as "invented a cactus" in counting and as repeated bars / omissions in ABC reconstruction; MolRecBench and P&ID show invented or wrongly typed objects in dense areas; a checker with tags + boxes recovers recall, not precision (Gemma 3 had many false positives) | Zoomer, P&ID read at the source; WildScore read at the source |
| Wrong beam groups | No notation-specific study. Legato and SMT++ read triplets as literal eighths (Legato 1 error analysis, read at the source). homr and others derive secondary beams from durations (sota-4). A beam is a structure over several heads, which per-patch vision is poor at (estimate) | |
| Small vs normal notes (grace, cue) | Not analysed in any paper found. MuSViT argues one 16 px patch per notehead matters; ossia/cue need relative size, which a 1-3 bar crop lacks (estimate, also in sota-3 3.4) | MuSViT read at the source |
| Rhythm / structure priors overriding the print | Rubato: the model outputs a memorised score (72 % of reasoning outputs name the piece); Songscription claims the same for pitch (even quarters, scales) | Rubato read at the source; Songscription claim |

## 7. Ideas worth trying on our reader

Gain refers to our two error classes (copying a hint; own invented noteheads). Cost is time per crop and work.

| # | Idea | Why (source) | Expected gain | Cost |
|---|---|---|---|---|
| 1 | **Raise hint precision, not recall.** Drop or flag low-confidence hint noteheads; send the confidence per hint; test threshold 0.5 vs 0.3 equivalent | GroundCount: precision outweighs recall; threshold ablation | high on the 65 % copy errors | low: no extra LLM call; rerun on val |
| 2 | **Hints as text lines per notehead (id, staff position, confidence) beside the drawn overlay; keep the overlay thin** | text beat drawn boxes 74.9 vs 71.1 (Molmo2); red boxes recall 0.32 (P&ID) | medium | low |
| 3 | **Make the model judge each hint explicitly**: "for hint k answer keep / reject / move", then add missing; wording "hints may be wrong, the image wins" | Legato 2 prompt D.2.2; sycophancy literature; P&ID assessor | medium-high | low (prompt) to medium (output longer) |
| 4 | **Independent second reader with no hints, then compare**; disagreement list goes to a third zoomed call that rules on the disputed notehead only | the 35 % own errors are likely not the same as hint errors (estimate); P&ID: assessor mAP 0.728 -> 0.925 | high | medium: about 2-2.5x calls on disputed crops only if disagreement is rare |
| 5 | **Programmatic check of each annotated notehead on the image** (ink and ledger geometry at the claimed place), reject invented heads; ask the LLM again only for rejected ones | invented objects are the model's main own error; render-compare loops exist (RRVF, METAL snippets), ours can be cheaper than a model call (estimate) | high on invented noteheads | medium: code in the pipeline, no LLM |
| 6 | **Self-consistency**: 3 samples at temperature 0.3-0.7, per-notehead majority | Cecilia: low temperature better, candidate selection helped (-0.037 macro OMR-NED on its own decoder) | medium | 3x time unless used only on crops flagged by 4 or 5 |
| 7 | **Upscale the crop or zoom per bar (1.5-2x)**; compare with the current size | Zoomer: resize down -14.6 points, zoomed crop +7; lower resolution raises sycophancy; Legato 2 "higher effective resolution". Provider token limits could cap the gain (estimate) | medium | low to medium (more image tokens) |
| 8 | **Separate zoomed crop for beam regions** (one call or tile) for beam groups | beam errors are structural; no evidence, my idea (estimate) | medium on beam groups | medium |
| 9 | **Few-shot examples** (2-3 crops with exact annotations: a small note, a 3+3 beam, a cue) | Legato 2 uses 3 image/ABC examples for frontier models; Rubato: ICL fixed recall priors only | low-medium | medium: image tokens, slower |
| 10 | **Reasoning effort**: medium already measured (0.655 / 0.974 at 1.5x). No published effort study on notation, so a "high" test is a gamble | our data; Rubato: reasoning did not help | low | 1.5-3x time |
| 11 | **Fine-tune a small open VLM (Qwen3-VL 4-8B, LoRA) on our crops + hints + validated labels**, use it as second reader | SSMR GRPO +28.75 points; Phi-3-MusiX kern+ 68.4 vs GPT-4o 4.0 (synthetic); MuSViT: fine-tuned Qwen3-VL-8B 17.1 SER real full pages; license of Qwen3-VL-8B not checked | high, but uncertain on real prints | high: training data, GPU share, time |
| 12 | **Keep the compact custom format**, no MusicXML or JSON | kern+ vs JSON; MusicXML failed zero-shot; 27.7x tokens | low (protects, not gains) | none |

Order of attack (estimate): 1 and 2 first (an hour of work each on val), then 3, then 5 and 4 together as the verifier pass, then 7. Ideas 11 and 8 only if the others stop at about 98 %.

## 8. Limits and what I did not verify

- All numbers marked "read at the source" came through a fetch tool that summarises pages; I did not open any table myself. The fetch summary of Legato 2's Qwen3-VL-2B table was ambiguous on direction; I took "higher error = worse", as sota-3 did.
- The Cecilia model names (GPT-6 Astra, Claude Fable 5.1, Gemini 4 Argon) are the paper's service names without snapshots, so they cannot be mapped to our GPT-6.2 Sol with certainty. Prompts and reasoning effort of the ABC baselines were not reported, so "Claude is worst" may be a prompt effect.
- PDFs of the string-quartet benchmark, Cecilia, OmniHandwritingOCR, MolRecBench-Wild and MuseAgent-1 came back as binary. I used HTML (string quartet: no LLM tested; Cecilia: read) or the snippets; MuseAgent-1 (2601.11968) was not read at all beyond its title and references.
- Not found: any LLM test on cropped bars; any test of detector hints for music; Claude or Gemini 3 per-note accuracy; any open LLM-based OMR repo with cost; the last 48 k characters of Cecilia and 9.5 k of Legato 2.

## 9. Sources

- Legato 2: https://arxiv.org/html/2607.05769 (read at the source, first 100 k characters)
- Cecilia: https://arxiv.org/html/2611.27465 (read at the source, first 100 k characters; PDF unreadable)
- Legato 1: https://arxiv.org/html/2506.19065v2 (read at the source)
- MSU-Bench: https://arxiv.org/html/2511.20697 (read at the source, first 100 k characters); abstract https://arxiv.org/abs/2511.20697
- SSMR-Bench / AI Musician: https://arxiv.org/html/2509.04059v1 (read at the source)
- WildScore: https://arxiv.org/html/2509.04744v1 (read at the source)
- MusiXQA: https://arxiv.org/html/2506.23009 (read at the source)
- Rubato: https://arxiv.org/html/2605.24291 (read at the source)
- MuSViT: https://arxiv.org/html/2606.31811 (read at the source, first 100 k characters)
- Sheet Music Benchmark: https://arxiv.org/html/2506.10488 (read at the source; no LLM tested)
- String quartet benchmark: https://arxiv.org/html/2608.10978; tool: https://arxiv.org/html/2610.24530 (read at the source; no LLM)
- Schenkerian OMR: https://arxiv.org/html/2611.26958 (read at the source; no LLM tested)
- Zoomer: https://arxiv.org/html/2505.00742v2 (read at the source)
- GroundCount: https://arxiv.org/html/2603.10978 (read at the source)
- P&ID detector + VLM assessor: https://arxiv.org/html/2510.03376v1 (read at the source)
- PlayableNotes: https://playablenotes.com/sheet-music-ocr; benchmark: https://github.com/nmharmon8/sheet-music-scanner-benchmark (read at the source)
- Songscription blog: https://www.songscription.ai/blog/can-gemini-make-sheet-music (read at the source; vendor claim)
- Clarity-OMR: https://github.com/clquwu/Clarity-OMR (read at the source)
- Search snippets only: DeepEyes https://arxiv.org/pdf/2505.14362; Zoom Eye https://arxiv.org/pdf/2411.16044; https://arxiv.org/html/2603.27494v1; https://arxiv.org/pdf/2506.14821; https://arxiv.org/pdf/2602.11858; RRVF https://arxiv.org/html/2507.20766v4; METAL https://arxiv.org/html/2502.17651; ChartIR https://arxiv.org/pdf/2506.14837; ABACUS https://arxiv.org/pdf/2606.23835; CountQA https://arxiv.org/pdf/2508.06585; HoloCount https://arxiv.org/pdf/2607.06420; sycophancy https://arxiv.org/pdf/2411.02708, https://arxiv.org/pdf/2512.19350, https://arxiv.org/pdf/2509.16149; recall detector + VLM https://arxiv.org/pdf/2511.19920; Sketch2Feedback https://www.arxiv.org/pdf/2602.18520; MolLangBench https://iclr.cc/virtual/2026/poster/10010113; MolRecBench-Wild https://arxiv.org/pdf/2605.05832 (PDF unreadable); OmniHandwritingOCR https://arxiv.org/pdf/2608.18586 (PDF unreadable); OCR + page image multi-page handwriting https://arxiv.org/pdf/2503.15195v2; AMSbench https://arxiv.org/html/2505.24138v2; MuseAgent-1 https://www.arxiv.org/pdf/2601.11968 (not read); sheet-music-mcp https://github.com/raulkivi/sheet-music-mcp
