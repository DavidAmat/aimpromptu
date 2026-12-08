# 08 Phase 3.1, task 3.1.2.4: the ideas ranked, with the subphase that takes each

Only AI agents read this file. Orchestrator of 3.1.2 (Opus 5.5), 2026-12-08. Sources: the four research reports in this folder
(`research-a` to `research-d`; their numbers carry their own source marks) and the measurements of 3.1.2 (notes
`08-implementation-subphase-3.1.2.md`, runs under `/mnt/ssd2/aimpromptu/ocr/runs/phase31/`). Measured here = on our crops; research =
read in a source, not measured here. Metrics: the severity rule of 3.1.1 (accuracy / intra-muestra / notas count critical errors).

## 1. What 3.1.2 measured (20 dev crops, 12 hard + 8 easy for e00c; a direction, not a decision)

| reader | intra | notas | crops with no critical error | critical errors | cost per crop |
|---|---|---|---|---|---|
| e00c (layer 1, the hints) | .908 | .830 | 13 | 100 | CPU / GPU only |
| Sol low, try 2's prompt (v1) | .926 | .910 | 16 | 36 | 0.35 % of a Plus 5-hour window |
| **Sol low + the OCR's geometry as text (v6)** | **.990** | **.997** | **17** | **6** | 0.35 % of a window, 11.5 s |
| (all of dev, 150 crops) Sol v1 / Sol v6 / e00c | .966 / .974 / .899 | .964 / .973 / .848 | 117 / 117 / 97 of 150 | 733 / 554 / 3 053 | keep rule v1 -> v6: DROP (73 % of resamples) |
| **(all of dev) Sol v3, one 2x tile per pentagrama** / v2 greyed margins | **.976** / .965 | **.978** / .960 | **119** / 118 of 150 | **456** / 788 | v1 -> v3: **KEEP** (97.4 %); v1 -> v2: DROP; v6 -> v3: DROP (72 %) |
| **(all of dev) Sol v3 + 3.1.3's post step** (fold of a head written twice) / v1 + post / v6 + post | **.995** / .985 / .989 | **.996** / .982 / .987 | **138** / 136 / 135 of 150 | **90** / 356 / 258 | v1 + post -> v3 + post: KEEP (notas 95.0 %) |
| **val (243 crops, once) Sol v3 / v3 + post** / try2 + post / m5 + post | **.976 / .988** / .986 / .989 | **.970 / .983** / .981 / .987 | 196 / 215 of 243 | 600 / 305 / 382 / 267 | v3 + post vs try2 + post KEEP (acc .896 vs .824); vs m5 + post DROP (notas -0.4) |
| Argon v6 (OpenCode Go) | .990 | .997 | 17 | 6 | $0.05 (Go: ~57 crops per 5 hours) |
| Haiku 5.5 v6 / Luna v6 | .915 / .908 | .856 / .833 | 12 / 13 | 86 / 93 | cheap, but no better than e00c |
| Qwen3.8 Flash, GLM-5.3 Flash, MiniMax M4 | pitch check 1/9, 2/9, 3/6 | | | | slow (1-4 min per call) |

Route: `codex exec` with every context cut = 1 113 fixed input tokens per call (client default 19 450; Cursor 62 000-73 000).

## 2. Ranking (expected gain on our critical errors, then cost)

| # | Idea | Evidence | Gain | Cost | Subphase |
|---|---|---|---|---|---|
| 1 | **Geometry text in the prompt** (on all of dev for Sol: notas .964 -> .973, intra .966 -> .974, NOT significant by the keep rule: DROP against v1; strong on 20 hard crops and for weak readers' pitches) (staff lines, bars, heads with step and ledger count, stems, beams with ends and slope, signs, dots, digits; crop pixels; `unsure` where sources disagree; no confidence numbers) | measured: Sol critical 36 -> 6, notas .910 -> .997; Argon v1 -> v6 the same; Luna pitch test 64 -> 88 % of heads | high | +2k input tokens | 3.1.3 (base of the LLM view and the prompts), 3.1.5 (the hints) |
| 2 | **Sol low on Codex with the cut context** as the reader; one call at a time on Plus | measured: 0.35 % of a 5-hour window, 0.05 % of a week per crop; no repair needed in 40 calls | high | low | 3.1.5 |
| 3 | Precise hints over many hints: drop low-precision kinds, mark the rest `unsure` | research (GroundCount: false hints cost 1.3-16.9 points; confidence numbers hurt 4 of 5 models); measured: weak models copy wrong hints | high | none | 3.1.3, 3.1.4.3 |
| 4 | **Checks from outside the model, then one repair call**: the parser (already), the durations per pentagrama against the time signature, a head left without support in the geometry | research (Liao et al.: an outside check +7 to 8 points; self-review ~0) | medium-high | code + a call only where a check fails | 3.1.4.4, 3.1.5.2 |
| 5 | Better layer 1 geometry (D2 heads, stems, beams; ledger lines detected, not derived; head boxes measured) | measured: the text is only as good as its sources; research d: a patch verifier with a "no head" class and hard negatives; per-class Platt calibration (D-ECE 12.8 -> 0.9) | medium-high | GPU training | 3.1.4.2, 3.1.4.3 |
| 6 | Routing: crops where layer 1 is sure skip the LLM; Argon (Go) as a second reader only for disagreements or failed checks | measured: Sol and Argon reach the same level with different answers; Argon $0.05 a crop | medium | small | 3.1.5.2, 3.1.5.3 |
| 7 | Narrow yes/no questions on a patch for disputed heads (Luna or Sol) | research (one yes/no per candidate 71.7 vs 62.1 multiple choice); Luna pitch with geometry 88-91 % | medium | very low (Luna) | 3.1.5.3 |
| 8 | **One 2x tile per pentagrama (v3)**: the only variant that beats v1 on all of dev by the keep rule (notas .964 -> .978, critical 733 -> 456); goes once to val. Next: tiles + geometry text together (not run). Greyed margins (v2): DROP on dev. Terra (v4), 4 crops per call (v5): not run | measured on dev (150 crops) | medium | +2.6k input tokens a call | 3.1.3 (the LLM view), 3.1.5 |
| 9 | Image size: no 2x hint image (Argon v7 ~ v6 at 16 % less); the clean crop at 1x | measured on Argon (14 crops) | low (cost only) | none | 3.1.5.4 |
| 10 | Fast layer 1: fp16 + channels_last + TensorRT after a profile; INT8 only with a measured win (small objects lose most) | research d | speed only | engineering | 3.1.4.6 |
| - | Not taken: Haiku, Luna, Qwen, GLM, MiniMax as full readers (measured); higher effort (Sol low -> high +1.5 points at 1.7x cost, research c); self-consistency everywhere (diminishing returns, research b; m5 dropped in Phase 4) | | | | |

## 3. Limits that shape the plan

- **ChatGPT is Plus, not Pro**: a full val pass of Sol v6 (243 crops) is about one 5-hour window and ~12 % of a week; the whole
  dataset (1 534 crops) about 7 windows and ~80 % of a week. Run sequentially, read `usage_meter()` before each batch.
- **OpenCode Go is not for bulk** (the user, 2026-12-08: 41 % weekly and 21 % monthly used after one evening; the 5-hour limit hit
  at ~$3 spent): Argon only for a few hard crops, Luna only for narrow questions.
- 20 crops are noise for small differences: every candidate goes to the full dev split, then once to val (plan 2.4).
