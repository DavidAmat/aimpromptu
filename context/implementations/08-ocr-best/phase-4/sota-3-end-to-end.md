# 08 Phase 4, task 4.2: state of the art 3, end-to-end readers (image -> text)

Only AI agents read this file. Research subagent of the Phase 4 orchestrator, 2026-11-30. It updates the project's older study
(`poc-aitu-research/.../research/01-state-of-the-art.md`, 2026-11-03, "the old study") and its measurements on our pages
(`02-first-tries.md`, "the first tries"); it does not repeat them. Nothing was installed or run. A number with no mark was read at its
source (section 6); "(old study)" means taken from the old study and not re-checked; "(unverified)" means a snippet, my memory or my
estimate; "(estimate)" is my own arithmetic or judgement.

## 1. Summary

- **No end-to-end reader published to date reaches our bar.** The best numbers are on synthetic renders (GrandStaff SER 2.3 to 5.1 %, line
  error 8 to 17 %). On real scanned piano pages the best fine-tuned model (SMT++) is at SER 14.1 % (Mozarteum) and 25.8 % (Polish Scores);
  zero-shot readers trained only on synthetic data are at OMR-NED 34 to 64 % on real piano scans (Legato 2, Transcoda).
- **Converted to our metric** (share of compases fully right), the in-domain synthetic line error of the best models gives roughly 35 to 55 %
  (estimate, section 3.6); real scans give much less. A fine-tuned compás reader of our own could plausibly reach 40 to 65 % (estimate), not
  the 75 to 83 % of a strong LLM.
- **Speed is reachable but not with the published code**: 40 compases x up to 400 tokens in about 1.5 s needs about 4 ms per decoding step at
  batch 40 (4 000 to 10 700 tokens/s). SMT as measured here took 55 to 95 s per page (about 30 ms per token at batch 1).
- **Licenses cut the list hard**: Qwen2.5-VL-3B is non-commercial; ConvNeXt-V2 pretrained weights (Transcoda's encoder) are CC BY-NC 4.0; Zeus
  2026 weights are CC BY-NC-SA, 2024 weights CC BY-SA; homr is AGPL; Legato needs the Llama 3.2 license and is gated; Legato 2 is not released.
- **Recommendation:** not the main reader. Build one small compás-level encoder-decoder of our own (MIT/Apache parts only, about 40 to 60 M
  parameters), trained on our synthetic renders + real crops + filtered LLM pseudo-labels, used as a **second reader and verifier** of the
  detector pipeline: it scores the pipeline's candidate annotations in one teacher-forced pass, and decodes freely only where they disagree.

## 2. The options

| Name (year) | What it does | Measured results, and ON WHAT | License code / weights / data | Size, speed | URL | What we can take |
|---|---|---|---|---|---|---|
| SMT (ICDAR 2024) | one system image -> bekern; ConvNeXt (from scratch) or CNN encoder, 8-layer decoder, d=256, 2D pos. enc. | GrandStaff CER/SER/LER 3.9/5.1/13.1; Camera GrandStaff 5.3/6.2/13.5; Quartets 1.3/1.4/5.6 (all synthetic) | MIT / MIT on HF (old study) / GrandStaff MIT on HF (old study) | params not reported; our first tries: system model repeats one token on our images | github.com/antoniorv6/SMT | architecture, 2D positional encoding, curriculum |
| SMT++ / SMT_NeXt full page (IJCV 2026, vol. 134 art. 49) | page -> bekern, no layout step; curriculum 1 -> 5 systems | FP-GrandStaff (rendered) SER 6.9; **real**: Mozarteum SER 14.1 fine-tuned / 38.9 zero-shot; Polish SER 25.8 / 65.4; SER 35.3 on 8-system pages when trained to 5 | MIT (old study) / grandstaff open, real-scan checkpoints gated / Mozarteum, Polish on request | first tries: 55-95 s per page on our GPU (2 000-3 000 tokens, one at a time) | github.com/antoniorv6/SMT-plusplus | proof that < 100 real pages of fine-tuning halve the real error |
| Zeus + OLiMPiC (ICDAR 2024; OmniOMR/zeus 2026) | grand-staff image (height 192 px) -> LMX (Linearized MusicXML) -> MusicXML; ResNet-like CNN + 2 BiLSTM + LSTM decoder with attention | GrandStaff SER 2.77, LER 8.19 (synthetic); OLiMPiC synthetic SER 11.29; **OLiMPiC scanned (real IMSLP systems) SER 59.9 without augmentation, 17.72 with augmentation**, trained on synthetic only | MIT / 2024 weights CC BY-SA, 2026 solo-staff weights CC BY-NC-SA / OLiMPiC CC BY-SA | 500 epochs, batch 64, one A100 40 GB; first tries: 0.5 s per system on CPU, 8 of 18 systems not convertible | github.com/OmniOMR/zeus, github.com/ufal/olimpic-icdar24 | LMX idea; the augmentation result; the scanned test set for a check |
| TrOMR / Polyphonic-TrOMR (NetEase, 2023) | one staff -> rhythm, pitch, "lift" (accidental) streams; ResNetV2 + 4-block ViT (d 256) + 12-sublayer decoder | abstract claims better than others on real camera scores, no number read; SMT++ table: Mozarteum SER 25.7, Polish 53.2 | Apache-2.0 (code and weights per a GGUF model card; LICENSE file not read) / training code "later" | 21.5 M parameters (GGUF card) | github.com/NetEase/Polyphonic-TrOMR | the split heads (pitch / rhythm / accidental) |
| homr transformer (0.7, 2026) | dewarped single staff -> symbols; TrOMR based, enc/dec dim 512 | no metric on the README; first tries: notes 73-97 % | AGPL-3.0 (ideas only) | 2-4 days training, RTX 3090 class, bf16 | github.com/liebharc/homr | only one primary beam per note, no 8va: confirms beam structure is the hard part |
| Transcoda (arXiv 2605.10835, 2026-05) | page 1485x1050 -> normalised kern; ConvNeXt-V2 tiny (27.9 M, pretrained) + 8-layer decoder (28.3 M), 3 000-token BPE, grammar-constrained decoding | synthetic OMR-NED 18.46; **real Polish scans 63.97** (SMT++ 80.16, Legato 86.73 in their runs) | AGPL-3.0 / CC BY 4.0 (old study), but its encoder init is CC BY-NC / synthetic from PDMX etc. | 58.8 M; trained ~6 h on one RTX 5090 on 310 554 synthetic pages; first tries 3-6 s per page | arxiv.org/abs/2605.10835 | **the recipe**: normal form of the target, injected non-target notation, degradation, grammar masks |
| Legato (ICLR 2026) | page -> ABC; frozen Llama 3.2 11B Vision encoder (836 M) + 101 M decoder | real camera/IMSLP piano TEDn 29.7, OMR-NED 44.3 (Legato 2 paper) | MIT + Llama 3.2 license, gated (old study) | > 20 GB fp32 (old study), beam 10 | huggingface.co/guangyangmusic/legato | nothing for the product |
| Legato 2 (arXiv 2607.05769) | YOLOv8m systems + VLM (Llama 3.2 Vision encoder, 113.7 M trainable) -> ABC system by system | IMSLP Piano (32 real pages) OMR-NED 34.2; camera Lieder 43.6; Gemini 3.1 Pro 89.1 on the same piano pages | not released ("upon publication") | speed not reported | arxiv.org/abs/2607.05769 | **Qwen3-VL-2B as backbone was worse on all six sets** (piano 38.4 vs 34.2) |
| PaliGemma 2 (2024) | general VLM fine-tuned on GrandStaff -> kern, 896 px square | GrandStaff CER 1.6, SER 2.3, LER 16.7 (paper; the model card says LER 6.7); 10B no better than 3B; error falls with resolution | Gemma terms (commercial use allowed under Gemma terms: unverified) | 3B; trained 30k steps x batch 256 on 256 TPU v5e | arxiv.org/abs/2412.03555 | evidence that a general pretrained encoder + fine-tune beats SMT on symbols |
| GOT-OCR 2.0 (2024) | general OCR; ViTDet-base 80 M + Qwen-0.5B, 1024x1024 -> 256 image tokens; "sheet music" = single system -> kern | 100 rendered samples: edit distance 0.046 (synthetic only) | Apache-2.0 on the -hf card | 580 M; speed not read | huggingface.co/stepfun-ai/GOT-OCR-2.0-hf | a candidate to fine-tune, but 256 tokens per image is coarse for 24 px/space detail (estimate) |
| Florence-2 base / large | seq2seq VLM (DaViT encoder + small enc-dec) | no music result found | MIT | 0.23 B / 0.77 B | huggingface.co/microsoft/Florence-2-base | the cheapest general model to fine-tune fully in 8-10 GB (estimate) |
| SmolVLM-256M; Granite-Docling-258M | SigLIP (93 M) + 135 M LM, 64 tokens per 512 px tile; Granite: siglip2-base-512 + Granite 165 M | no music result | Apache-2.0 both | < 1 GB inference (SmolVLM card) | huggingface.co/HuggingFaceTB/SmolVLM-256M-Instruct, huggingface.co/ibm-granite/granite-docling-258M | small, commercial-clean, vLLM support for Granite |
| Qwen2.5-VL 3B / 7B; Qwen3-VL 2B+ | general VLMs, 28 px grid, 4 to 16 384 visual tokens | no OMR result; Legato 2 ablation above; plan 01 found 12-20 % of notes for small local VLMs (old study) | **3B: Qwen Research License, non-commercial**; 7B Apache-2.0; Qwen3-VL-2B Apache-2.0 | 3-8 B | huggingface.co/Qwen | not for us (size, tokens per image) |
| Doc-OCR VLMs of 2025-2026: DeepSeek-OCR, dots.ocr, PaddleOCR-VL, LightOnOCR-2, GLM-OCR, OvisOCR, TeleOCR | page -> markdown | none reads music | DeepSeek-OCR MIT (3B); dots.ocr MIT (1.7B LM, 3B total); PaddleOCR-VL Apache-2.0 (0.9B, ERNIE-4.5-0.3B LM); LightOnOCR-2 Apache-2.0 (1B); GLM-OCR MIT (0.9B, snippet); OvisOCR, TeleOCR Apache (snippets) | 0.9-3 B; LightOnOCR-2 says 2x faster than PaddleOCR-VL, 5x than dots.ocr on one H100 | see section 6 | nothing music-specific; too big for 40 crops in 2 s with plain generate (estimate) |
| Donut; Pix2Struct | Swin + BART; ViT with variable resolution | no music result | MIT; Apache-2.0 | ~0.2 B (unverified); 0.3 B | huggingface.co/naver-clova-ix/donut-base, google/pix2struct-base | older; Pix2Struct's variable aspect input fits our crops |
| Others 2026 | Phi-3-MusiX (MusiXQA, synthetic MusiX sheets, LoRA on Phi-3-Vision, kern+ beat JSON); CRNN-CTC on PrIMuS (2604.16446, monophonic); BeadSolver two-stage polyphonic decoding (2604.20522, no numbers read); active learning for SMT (2611.25975) | monophonic or synthetic | various | - | section 6 | kern+ (compact) > JSON (verbose) for note-level output |

## 3. Answers

### 3.1 The music-specific models
Table rows 1 to 8. Common pattern of 2024-2026: CNN or ConvNeXt encoder (often from scratch), 8-layer transformer decoder, kern / LMX / ABC
output, trained on renders of KernScores (GrandStaff), OpenScore Lieder and PDMX, then (SMT++ only) fine-tuned on < 100 real pages. Every
real-scan number is page or system level, in SER / OMR-NED / TEDn; **none is "share of bars fully right"**, and none is on a print of the kind of
ours with a published per-bar ground truth. New since the old study: Legato 2's backbone ablation (Qwen3-VL-2B worse), the Zeus 2026 snapshots
(NC), the active-learning curves for SMT (3.5), and the CC BY-NC encoder under Transcoda.

### 3.2 Datasets
| Dataset | Size | Real or rendered | License | Real 19th-c. piano engravings with truth? |
|---|---|---|---|---|
| GrandStaff | 53 882 systems (46 882 train incl. augmented encodings, ~7 000 test) | rendered (Verovio), Camera version distorted | MIT on HF (old study) | no |
| FP-GrandStaff | 688 pages | rendered | public on HF | no |
| OLiMPiC 1.0 | 15 014 synthetic train systems; dev 1 438, test 1 493 systems, each synthetic **and** scanned (IMSLP) | both; scanned has dev/test only | CC BY-SA (share-alike: training data only with care) | **yes, partly**: piano systems of Lieder editions from IMSLP (edition years not checked) |
| PrIMuS / Camera-PrIMuS | 87 678 incipits | rendered, monophonic | MIT per a third-party index (official text not read) | no |
| Sheet Music Benchmark | 685 pages, 469 pianoform, 4 039 regions, kern | scans from KernScores sources, Baroque to Ragtime | not stated; HF gated | yes, but license unknown; SMT from scratch: pianoform OMR-NED 57.4 |
| Polish Scores | 112 pages (HF copy; 117 in SMT++) | real historical scans | "other": upstream declares none | yes (piano) but no license |
| Mozarteum | 101 pages | real | on request | yes, no license |
| PDMX | 250 k scores; `no_license_conflict` subset 222 856 | symbolic (render yourself) | scores CC0 / public domain, dataset packaging CC BY (sources disagree) | no images |
| OpenScore Lieder | > 1 350 scores | symbolic (MuseScore) | CC0 | IMSLP scan links exist (OLiMPiC used them) |
| MusiCorpus (2605.18436) | 1 309 pages | real, mostly handwritten | paper CC BY-NC-SA | no (handwritten) |
| IMSLP Piano (Legato 2) | 32 pages | real | not released | - |

So: the only real piano engravings with a usable license are OLiMPiC scanned (CC BY-SA, system level, LMX) and our own crops. None gives
beam counts, columns or small-note tags in our sense.

### 3.3 General document models
Table rows 9 to 15. Only PaliGemma 2 (GrandStaff, synthetic) and GOT-OCR 2.0 (100 rendered samples) report anything on music; Legato 2 tried
Qwen3-VL-2B. Fine-tuning on our GPU share (8-10 GB, not 24): full fine-tune is realistic up to about 0.3 B parameters (bf16 weights + grads +
AdamW about 16 bytes per parameter: 0.23 B -> about 3.7 GB before activations; estimate); 0.9-1 B models need LoRA; 2-3 B need QLoRA and
become slow. Speed for 40 crops of 600x700 px: no source gives it; my estimate with plain Hugging Face `generate` is 10 to 30 ms per decoding
step at batch 40 for 0.2-1 B models, so 400 steps = 4 to 12 s per page (estimate, must be measured); vLLM (Granite-Docling, PaddleOCR-VL and
Qwen support it) could cut it by 2-4x (unverified).

### 3.4 Failure modes that matter to us
- **Invented or dropped notes in dense bars.** Transcoda: "structural misalignment in dense pianoform textures", hallucinated spine splits and
  merges that drift, runaway loops in 1.18 % of synthetic cases (up to 4x the target length; grammar masks do not stop them); its worst real
  scans are heavy density, bleed-through, complex chords. SMT: errors pile up in the last systems; most errors are pitch misplacements and
  missed accidentals. SMT's system model loops on one token on our images (first tries). Legato 2: redundant chords early in an example.
- **Beam structure.** homr: one primary beam per note only. Transcoda claims it recovers internal beam subdivisions that baselines miss (no
  number). kern encodes partial beams; ABC (Legato) cannot express a secondary-beam break inside a group (unverified, my reading of ABC).
- **Vertical alignment (our column).** kern and LMX align the staves by **time**, not by what stands on one vertical line; our `.ann` column is
  visual (10 against 6 notes). A model trained on kern learns rhythm alignment; trained on our renders it would learn ours. OLiMPiC notes a
  voice changing staves inside a beamed group cannot be written in kern; our format can.
- **Small against normal size, grace notes.** Not analysed in any paper read. Our rule "judge against the línea" needs context a compás crop
  lacks: give the model the staff-space size or a strip of the línea (estimate).
- **Accidentals as printed.** kern writes sounding pitch; the SMT paper says renders omit accidentals that kern requires, and Transcoda's normal
  form removes courtesy accidentals. These targets fight "as printed". MusicXML keeps a printed `<accidental>` apart from `<alter>`; whether
  LMX keeps it I could not check. Our own target has no such conflict.
- **Prints never seen.** The central weakness: Zeus 59.9 -> 17.7 % SER on real scans only with augmentation; Transcoda's ablation: without
  degradation +11 points, without score concatenation +14; SMT++ zero-shot 65.4 vs fine-tuned 25.8 on Polish; Transcoda perfect on Verovio and
  45-65 % of notes on our scans (first tries).
- **Staff lines, scale.** None removes staff lines. All resize to a fixed input: Zeus height 192 px for a grand staff (about 8-10 px per staff
  space, estimate), SMT systems <= 256 px high (first tries), Transcoda 1485x1050, PaliGemma 2 white-padded square 896 (error fell with
  resolution), GOT 1024x1024. homr dewarps each staff first.

### 3.5 The data need
- SMT++: GrandStaff systems, then curriculum 2 -> 5 systems (40 000 steps per step), then synthetic/real mixing over 200 000 steps with
  "fewer than 100" real pages per corpus. Ablation: no pretraining and no curriculum SER 42.6, both 6.9.
- Active learning on SMT (2611.25975): Mozarteum SER 75.2 zero-shot -> 36.4 (10 real pages), 25.3 (25), 18.0 (50), all data 16.4; Polish
  61.6 -> 43.3, 34.4, 27.2, all 24.9. Gains grow about logarithmically. **A page holds roughly 20 to 40 bars (estimate), so < 100 pages is
  about 2 000 to 4 000 bars: our 3 000 crops are the same order, not more.**
- Zeus: 15 014 synthetic systems (or GrandStaff), 0 real; augmentation alone made real scans usable.
- Transcoda: 310 554 synthetic pages, no real; in-domain FCMAE pretraining of the encoder helped a little (65.8 -> 60.7 OMR-NED).
- Legato: 214 k to 238 k synthetic image-ABC pairs; Legato 2: the same PDMX-Synth, 5 epochs. PaliGemma 2: 53.7 k GrandStaff images x about
  140 epochs (30k x 256). GOT: about 0.5 M rendered sheet samples.
- New output language from a pretrained music model: I found **no published case** of fine-tuning SMT or Zeus to another output language.
  OLiMPiC trained Zeus from scratch on LMX; PaliGemma 2 and GOT moved general encoders to kern. Reusing an encoder with a new decoder
  vocabulary is ordinary practice (TrOCR, Donut), not shown for music.

### 3.6 Honest estimate for our case
- **Accuracy.** A compás of ours has about 8 to 16 columns (estimate from the examples of `08-annotation-format.md`). The best kern line error
  (a kern line is one time slice of both staves, close to our column) is 8.2 % (Zeus), 13.1 % (SMT), 16.7 % (PaliGemma 2), on synthetic data
  of their own kind; on real Mozarteum fine-tuned SMT has LER 28.2 %. If errors were independent, 8 columns at 92 % give 51 % fully right, at
  87 % give 33 %; on real scans at 72 %, 7 %. Errors cluster, so the true share is higher, and our crops are short, our target cleaner (no
  rhythm alignment, no spine bookkeeping) and our synthetic renders can match our prints. My estimate: **40 to 65 % fully right after a serious
  effort, possibly 70 % on the prints best covered; above 75-83 % is unlikely** (estimate). Notes-level (`accuracy (notas)`) could be close to
  the baseline's 0.93.
- **Pseudo-labels.** An LLM at 75-83 % fully right gives 17-25 % wrong labels; keep only pseudo-labels on which two readers agree (Opus and
  Sonnet, or LLM and the pipeline) (estimate).
- **Speed.** Page = 40 compases x 60 to 400 tokens = 2 400 to 16 000 tokens (about 6 000 at 150 on average). Leave 0.5 s for segmenter,
  encoder and second pass: 1.5 s of decoding. Batched decoding lasts as long as the longest sequence: 400 steps / 1.5 s = **267 steps per
  second, 3.75 ms per step at batch 40**; aggregate **4 000 tokens/s on average, 10 700 tokens/s if all are 400 long**. With a closed vocabulary
  that writes one token per head, figure, tag (estimate: about half the BPE length), 200 steps -> 7.5 ms per step. A 40-60 M model with KV
  cache and a static graph should do 1-3 ms per step at batch 40 (estimate); the SMT code as measured (about 30 ms per token) does not. The CPU
  fallback (4-6 threads) would take several seconds to tens of seconds per page for free decoding (estimate); teacher-forced scoring of
  candidates (one pass, no loop) is the CPU-safe use.
- **What I would fine-tune.** Not a general VLM. Our own encoder-decoder: ConvNeXt (v1, `timm convnext_tiny.fb_in22k`, Apache-2.0; not V2,
  CC BY-NC) or a ConvNeXt pretrained by us (FCMAE/MAE) on the 6 867 pages minus the test PDFs, + 6-8 layer decoder d=512, 2D positional
  encoding, about 40-60 M parameters. Second choice for a quick probe: Florence-2-base (MIT, 0.23 B), full fine-tune.
- **Input scale.** Keep the dataset's 24 px per staff space (or 16-20 if the encoder stride needs it), no square padding, crop as cut (about
  600x700). Give `ctx` as a forced prefix (it is given) and, as extra input, the staff space of the línea for small-note size (estimate).
- **Output tokenisation.** Not BPE of the raw text: a closed vocabulary from the `.ann` grammar (`U:` `L:` `X:`, sign, letter+octave, `,`,
  figure, `.`, `up`/`dn`, `b<id>`, beam counts as one token `l/r`, `t<id>=<n>`, `gr` `gr/` `sm`, trill tags, mark lines, newline), canonical
  order from the writer, ids renumbered in order, always the long beam form `b1=l/r` (explicit counts teach sub-groups), decoding masked by
  the validator's grammar. Small vocabulary (a few hundred) is what SMT (bekern 184-215 symbols) and Zeus (LMX 133-224) found best; kern+ beat
  JSON in MusiXQA.

## 4. Ranking for the baseline's errors (brief-context section 3)

| Baseline error | Does an end-to-end reader help? (estimate, from 3.4) |
|---|---|
| fingering read as double sharp or flag; "o"/"0" read as hollow heads | **yes**: it reads the whole crop; train with injected fingering and text (Transcoda's "non-target notation") |
| tuplet bracket read as a beam | **yes**: context |
| sub-groups (3+3), short beams, two beams close together | **likely**: if the target spells counts `l/r`; Transcoda reports beam subdivisions recovered |
| trills; whole note beside a chord | likely, if the renders hold them |
| notes of one hand on the other staff | likely: our target allows it, kern does not |
| grace notes against normal size; ossia staffs | partly: needs the staff-space input; ossia is rare in data |
| small accidentals that touch a head | uncertain: SMT's main errors are pitch and missed accidentals |
| faint ledger lines (exact place) | **no**: pitch misplacement is the main e2e error; keep the pipeline's geometry |
| dense bars (invented / dropped notes) | **no**: the known e2e weakness; keep the detector for heads |

Ranking of the options for us: (1) own small compás encoder-decoder as second reader and verifier; (2) Florence-2-base fine-tune as a fast
probe of the same idea; (3) Granite-Docling-258M / SmolVLM-256M (Apache, but token-hungry tiling); (4) GOT-OCR 2.0 (Apache, 580 M, coarse
256 tokens). Not for the product: SMT/SMT++ weights (render style, loops on our images, speed as is), Zeus (TensorFlow 2.12, share-alike or NC
weights), Transcoda (AGPL, NC encoder), Legato 1/2, PaliGemma 2 (3 B, Gemma terms), Qwen VLs (non-commercial 3B; token count), doc-OCR VLMs.

**What I would NOT do:** an end-to-end reader of a whole línea or page (error grows with length: SMT 13.9 -> 35.3 SER from 5 to 8 systems);
kern or MusicXML as an intermediate target (sounding accidentals, time alignment instead of columns); fine-tune a 2-8 B VLM; train on synthetic
renders of one print style only (Zeus 59.9 % SER on scans without augmentation); trust free decoding without the validator's grammar and a
length cap (loops); count on a vote of two readers trained on the same LLM labels (their errors correlate).

**How the vote works (proposal).** The pipeline writes one or a few candidate annotations per compás; the model scores each in one batched
teacher-forced pass (cheap on GPU and CPU); where the best candidate's per-column likelihood is low, the model decodes that compás freely and
the second pass or the bench decides. This uses the model where 3.4 says it is strong (structure, beams, marks, ignoring noise) and keeps the
pipeline where it is strong (heads, places, dense chords).

## 5. Risks and what I could not verify

- No paper reports a per-bar "fully right" rate; section 3.6 converts line error with an independence assumption (estimate).
- I did not read: the TrOMR paper body (abstract only), the Polyphonic-TrOMR LICENSE file, homr's LICENSE_FAQ for the weights, the Legato
  2 tail of the paper (last 9.5 k characters), the LMX accidental tokens, the official PrIMuS license, the SMB license, Gemma terms on
  commercial use, the PDMX license conflict wording.
- PaliGemma 2 GrandStaff LER: 16.7 in the paper, 6.7 on the model card.
- Decoding speeds of every general model on 40 crops: not published; all speed numbers in 3.3 and 3.6 are estimates to be measured.
- OLiMPiC scanned edition years and print style: not checked; "19th century" is an assumption.
- The 2026 doc-OCR models (GLM-OCR, OvisOCR, TeleOCR) were seen in search snippets only.
- Our risk: synthetic renders from our own engine may not look like the 44 prints; the share-alike license of OLiMPiC data if used for
  training; the GPU share (8-10 GB) slows every training run.

## 6. Sources

- SMT++ (IJCV 2026, arXiv 2405.12105v4): https://arxiv.org/html/2405.12105v4 — read at the source
- SMT (ICDAR 2024): https://arxiv.org/html/2402.07596 — read at the source
- OLiMPiC / Zeus paper: https://arxiv.org/html/2403.13763 — read at the source
- Zeus repository: https://github.com/OmniOMR/zeus — read at the source
- OLiMPiC repository: https://github.com/ufal/olimpic-icdar24 — read at the source
- TrOMR paper: https://arxiv.org/abs/2308.09370 — abstract only
- Polyphonic-TrOMR: https://github.com/NetEase/Polyphonic-TrOMR — search snippet only; GGUF card https://huggingface.co/cstr/tromr-GGUF — read at the source
- homr: https://github.com/liebharc/homr, https://github.com/liebharc/homr/blob/main/Training.md, https://github.com/liebharc/homr/blob/main/IDEAS_FOR_CONTRIBUTORS.md — read at the source
- Transcoda: https://arxiv.org/html/2605.10835 — read at the source
- Legato: https://arxiv.org/html/2506.19065v2 — read at the source; https://huggingface.co/guangyangmusic/legato — old study, not re-read
- Legato 2: https://arxiv.org/html/2607.05769 — read at the source (first 100 k characters)
- Active learning for SMT: https://arxiv.org/html/2611.25975 — read at the source
- PaliGemma 2: https://arxiv.org/html/2412.03555, https://huggingface.co/google/paligemma2-3b-pt-448 — read at the source
- GOT-OCR 2.0: https://arxiv.org/html/2409.01704, https://huggingface.co/stepfun-ai/GOT-OCR-2.0-hf — read at the source
- Qwen2.5-VL-3B license: https://huggingface.co/Qwen/Qwen2.5-VL-3B-Instruct/blob/main/LICENSE — read at the source
- Qwen2.5-VL-7B: https://huggingface.co/Qwen/Qwen2.5-VL-7B-Instruct; Qwen3-VL-2B: https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct — read at the source
- SmolVLM-256M: https://huggingface.co/HuggingFaceTB/SmolVLM-256M-Instruct — read at the source
- Granite-Docling: https://huggingface.co/ibm-granite/granite-docling-258M — read at the source
- Florence-2: https://huggingface.co/microsoft/Florence-2-base — read at the source
- Donut: https://huggingface.co/naver-clova-ix/donut-base; Pix2Struct: https://huggingface.co/google/pix2struct-base — read at the source
- DeepSeek-OCR: https://huggingface.co/deepseek-ai/DeepSeek-OCR; dots.ocr: https://huggingface.co/rednote-hilab/dots.ocr — read at the source
- PaddleOCR-VL: https://huggingface.co/PaddlePaddle/PaddleOCR-VL — read at the source
- LightOnOCR-2: https://huggingface.co/blog/lightonai/lightonocr-2 — read at the source; https://arxiv.org/html/2601.14251 — search snippet only
- GLM-OCR, TeleOCR: https://rits.shanghai.nyu.edu/ai/glm-ocr-z-ais-0-9b-model-takes-the-top-spot-on-document-understanding-benchmarks/, https://rits.shanghai.nyu.edu/ai/teleocr-parses-crumpled-photographed-pages/ — search snippet only; OvisOCR https://huggingface.co/AIDC-AI/OvisOCR — search snippet only
- ConvNeXt licenses: https://huggingface.co/timm/convnextv2_tiny.fcmae_ft_in22k_in1k (cc-by-nc-4.0), https://huggingface.co/timm/convnext_tiny.fb_in22k (apache-2.0) — read at the source
- Sheet Music Benchmark: https://arxiv.org/html/2506.10488v2 — read at the source; https://huggingface.co/datasets/PRAIG/SMB — search snippet only
- Polish Scores: https://huggingface.co/datasets/btrkeks/polish-scores — read at the source
- PDMX: https://zenodo.org/records/15571083, https://arxiv.org/html/2409.10831 — search snippet only
- OpenScore Lieder: https://github.com/OpenScore/Lieder — search snippet only
- PrIMuS: https://grfia.dlsi.ua.es/primus/ — search snippet only
- MusiCorpus: https://arxiv.org/html/2605.18436 — search snippet only
- MusiXQA / Phi-3-MusiX: https://arxiv.org/html/2506.23009 — search snippet only
- Sheet music RL problems (Qwen2.5-VL-7B GRPO): https://arxiv.org/html/2509.04059v1 — search snippet only
- CRNN-CTC on PrIMuS: https://arxiv.org/abs/2604.16446; BeadSolver: https://arxiv.org/abs/2604.20522; string quartet tool: https://arxiv.org/abs/2610.24530 — abstract only
