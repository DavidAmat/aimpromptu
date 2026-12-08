# Research C: the cheapest way to call a vision model per crop

Date of research: 2026-12-07. Reader: AI agents. Scope: documentation only; no `codex`, `cursor-agent` or LLM CLI was run.
Marks: [S] = read at the source. [A] = abstract only. [Snip] = search snippet only. [E] = estimate (mine, computed or inferred).
Crop under study: 1 200 x 700 px, one image, ~500 output tokens, current model GPT-6.2 Sol, effort low.

## Summary

- Image tokens are not the problem. A 1 200 x 700 crop is 836 patches x 1.2 = 1 004 tokens on the GPT-6 / GPT-5.6 patch rule [S, computed with the formula of OpenAI docs]. The fixed prompt of `codex exec` is ~9 400 tokens in an isolated home [S, 0xkato] and ~14 800 in another report [Snip]. Output plus reasoning tokens cost 5x more per token than input in Codex credits [S].
- Codex credits (the only documented proxy of subscription cost): GPT-6.2 Sol 50 input / 2.5 cached / 250 output per 1M tokens; GPT-6.1 Terra 25 / 1.25 / 125; GPT-6 Luna 2.5 / 0.25 / 12.5 [S, learn.chatgpt.com pricing]. Cached input is 1/20 of fresh input. Per crop the output side dominates [E]: ~0.25 credit output vs ~0.05 image vs ~0.03 cached prefix. So the first lever is fewer output and reasoning tokens, the second is a cheaper model (Terra = 1/2, Luna = 1/20 of Sol credits), the third is the prefix.
- Pro limit: the Codex pricing page says "Pro plans currently have no five-hour limit" [S]. A Dec 1 2026 blog says Pro has a weekly window only [S, secondary]. Older text and forum posts mention both windows [Snip]. How cached input weighs in the Pro meter is not documented (nothing found). The credit table suggests cached reads are metered cheaply [E].
- Meter from the CLI: `/status` (session token use) and `/usage` (account usage, weekly/daily) [S]; Settings -> Usage, chatgpt.com/codex/settings/usage [S, blog]. In the session JSONL, `token_count` events carry `rate_limits.primary/secondary.used_percent` (300 min and 10 080 min windows) [Snip, GitHub issue 28879]. `--ephemeral` skips saving rollout files [S], so do not use it when you want to read the meter from files. The percent is an integer, so one call is invisible: measure over 100+ calls [E].
- `codex exec --json` gives per-turn `usage`: `input_tokens`, `cached_input_tokens`, `output_tokens`, `reasoning_output_tokens` in the `turn.completed` event [S]. This is the exact way to measure tokens per crop and the cache hit.
- Ways to shrink the fixed prompt (all documented keys, effects unmeasured): `model_instructions_file` (replaces the ~3.7k-token base instructions; OpenAI warns of degradation [Snip]), `--ignore-user-config`, `--ignore-rules`, empty working dir without AGENTS.md (`-C` + `--skip-git-repo-check`), `features.multi_agent=false`, `features.apps=false`, `web_search="disabled"`, `personality="none"`, `[skills] include_instructions=false`, `[plugins._default] enabled=false`, MCP servers off [S, config reference/sample]. The tool block alone is ~3.9k tokens in one measurement [S, 0xkato]. Whether the tool block can be removed fully: not documented.
- Batching crops in one call: no published evidence on GPT-6.x, GPT-5.x or Claude 5.x. Studies on open VLMs say accuracy falls with vision-token sequence length and when information is spread across images [A]. Batching saves only the fixed prompt and the per-call latency, never the image tokens. Treat it as an A/B test, not a default.
- Caching helps only the fixed prefix. Crops differ, so the image is never a cache hit. Put all fixed text before the image and keep the image last. GPT-5.6+ min cacheable prefix 1 024 tokens, default TTL 30 min, cached read 0.05x input price on GPT-6.2 Sol/Terra [S].
- Upscaling costs area and gives no new information: 2x = 3 960 tokens (auto/original) or 2 919 (high) against 1 004 [S+E]. OpenAI's limitation list says "Enlarge text within the image to improve readability" [S]. No test of upscaling on GPT or Claude was found. At 470 dpi a staff space is ~32-37 px [E], about one 32-px patch, so 1.5x-2x might help dots and accidentals; test it.
- Reasoning effort: reported gains low -> high on OCR are small: GPT-6.2 Sol 87.5% -> 89.0% (cost x1.7, time x1.6) [S, Roboflow]. Keep `low`. No numbers found for music notation or fine symbol reading.
- Vision numbers for Terra, Luna: nothing numeric found. OpenAI claims Terra nearly matches GPT-6 Astra and GPT-6.1 Sol on MMMU-Pro [S, secondary]. Haiku 5.5 and Sonnet 5.5 OCR sits well below GPT-6.2 Sol on Roboflow (see task 5). Haiku 5.5 is cheapest on the API.

## Task 1. Image tokens

### OpenAI (patch rule) [S: developers.openai.com/api/docs/guides/images-vision.md]
- Patch = 32 x 32 px. `patch_count = ceil(w/32) x ceil(h/32)`. Billable tokens = ceil(patch_count x multiplier). Multiplier 1.2 for gpt-6-astra, gpt-5.6-sol/terra/luna, gpt-5.5, gpt-5.4*, gpt-5.2 [S].
- Detail levels `low`, `high`, `original`, `auto`. Default `auto` [S].
- gpt-6-astra: `low` fits 512 x 512; `high` 2 500 patches and 65 535 px max side; `original` keeps size; `auto` = `original` [S].
- gpt-5.6-sol/terra/luna: `low` fits 512 x 512; `high` fits 2 048 x 2 048 and 2 500 patches; `original` keeps size; `auto` = `original` [S].
- gpt-5.5: `high` 2 500 patches, 2 048 px; `original` 10 000 patches, 6 000 px; `auto` = `original`. gpt-5.4*: `auto` = `high`; and `low` there can use MORE tokens than `high` (6 144-patch budget) [S].
- Hard limit 30 000 patches per image (rejected, not resized). No upscaling of small images by the API [S].
- NOT documented: the rows for gpt-6.2-sol, gpt-6.1-terra, gpt-6-luna, gpt-6.2-astra. The doc lists only gpt-6-astra and gpt-5.6-*. Assume the gpt-5.6 row for Sol/Terra/Luna [E]. Check with `usage.input_tokens` of one real call.
- Codex adds its own handling: a large PNG was resized and re-encoded to 1600 x 1600 before sending, a 32 x 32 PNG sent as is [S, 0xkato]. Codex CLI cannot set `detail` per message as of Nov 2026; only a feature flag `image_detail_original` for the `view_image` tool [S, codenote, secondary]. So with `-i` the `detail` is probably `auto` (= `original` on 6.x) [E]. Verify from `input_tokens` of a test run.

### Tokens of the crop (formula applied by me) [E from S formula]
| Scale | Size | Patches | OpenAI tokens (auto/original) | Claude (28 px) | Gemini 3 |
|---|---|---|---|---|---|
| 0.5x | 600 x 350 | 209 | 251 | 286 | 1 120 default |
| 0.75x | 900 x 525 | 493 | 592 | 627 | 1 120 |
| 1x | 1 200 x 700 | 836 | **1 004** | **1 075** | 1 120 |
| 1.5x | 1 800 x 1 050 | 1 881 | 2 258 | 2 470 | 1 120 |
| 2x | 2 400 x 1 400 | 3 300 | **3 960** (`high` on 5.6: 2 048 x 1 194 -> 2 432 patches -> 2 919) | **4 300** | 1 120 |
- `low` on 5.6: 512 x 299 -> 160 patches -> 192 tokens [E]. That scale is almost surely too small for notation.
- OpenAI image tokens scale with area; a 2x upscale is 3.9x the tokens.

### Claude 5.x [S: platform.claude.com/docs/en/build-with-claude/vision.md]
- Patch 28 x 28; tokens = `ceil(w/28) x ceil(h/28)`. High-resolution tier for "Claude 4.7 and later models" (this includes Opus 5.5, Sonnet 5.5, Haiku 5.5): max long edge 2 576 px, max 4 784 tokens. Older standard tier: 1 568 px / 1 568 tokens [S].
- Table in the doc: 1000 x 1000 = 1 296 tokens [S]. High-res images use up to ~3x the tokens of the standard tier [S].
- Advice: images before text; label several images "Image 1:", "Image 2:"; legible text, avoid tiny text; images under 200 px may be misread [S].

### Gemini 3 [S: aistudio.google.com/docs/media-resolution.md.txt]
- Fixed tokens per image by `media_resolution`: low 280, medium 560, high 1 120 (default), ultra_high 2 240 (per item). Size does not change the count [S].
- Google says `medium` saturates OCR on PDFs; `high` is advised for images [S]. Older rule: 258 tokens up to 384 px, else 768 x 768 tiles of 258 [S].
- Gemini is not in the user's subscriptions. It is a comparison only.

### Does upscaling help?
- OpenAI doc: limitations say "Enlarge text within the image to improve readability" [S]. Guide: use `original` for OCR and small-object tasks [S].
- Study of multimodal LLMs on character-level OCR: resolution matters [A, search snippet of a 2025 paper]. InternLM-XComposer2-4KHD reads text better at higher inference resolution [A]. Plain bicubic upsampling is a strong baseline against generative super-resolution on a CRNN OCR [A]. These are open models or classic OCR, not GPT or Claude.
- Nothing found on upscaling with GPT-6.x or Claude 5.x. My reasoning [E]: upscaling adds no information, only more patches per symbol; it helps only when the model's effective resolution is the limit. Test 1x vs 1.5x vs 2x.

## Task 2. Codex CLI on ChatGPT Pro

### How usage is counted
- Official pricing page: usage depends on model, task size and context held. Reasoning, tool use, retrieval and caching "also count". Local and cloud use the same allowance. "Pro plans currently have no five-hour limit." [S, learn.chatgpt.com/docs/pricing.md]
- The same page: estimates for Plus per 5 h, local messages: GPT-6.2 Sol 17-180; GPT-6.1 Terra 35-285; GPT-6 Luna 350-3 000; GPT-6.2 Astra 6-50 [S]. No Pro figure is published ("5x or 20x more than Plus" [Snip]).
- Credit rates, Standard speed, credits per 1M tokens (input / cached / output): GPT-6.2 Sol 50 / 2.5 / 250; GPT-6.1 Sol 50 / 2.5 / 250; GPT-6.1 Terra 25 / 1.25 / 125; GPT-6 Luna 2.5 / 0.25 / 12.5; GPT-6.2 Astra 200 / 10 / 1 000 [S]. "Codex credit billing has no separate cache-write charge." Fast mode ~2-2.5x included usage; ultrafast 6-8x [S].
- Help center: usage is "measured in tokens"; depends on model and task; shared pool for ChatGPT and Codex from December; Pro windows and cached tokens are not addressed [S, help.openai.com 20001625].
- Blog dated 2026-12-01 ($100 Pro account): weekly window only; Settings -> Usage or `/status` shows it [S, secondary]. Window history: 5-hour limit lifted in July, restored for Plus on 2026-08-25 [Snip]. Sources disagree on Pro; check the dashboard of the account.
- Is cached input counted in the Pro meter, and at what weight: nothing found. The credit table is the only hint [E].
- One user report: ~57k input + 3.6k reasoning tokens moved the 5-hour meter ~1%; later 18-24k input prompts moved it 9-27% (metering bug claimed; plan not stated) [Snip, GitHub issue 28879]. Metering has changed over time; measure now.

### Reading the meter from the CLI
- TUI `/status`: session config and token use. `/usage`: account token use, daily/weekly/cumulative, rate-limit reset [S, developer-commands page].
- `codex exec --json`: JSONL events `thread.started`, `turn.started`, `turn.completed`, `turn.failed`, `item.*`, `error`. `turn.completed.usage` has `input_tokens`, `cached_input_tokens`, `output_tokens`, `reasoning_output_tokens` [S, non-interactive page].
- Session JSONL under `~/.codex/sessions` has `token_count` events with cumulative totals and `rate_limits` (`primary` 300 min, `secondary` 10 080 min, `used_percent`, `plan_type`, `resets_at`) [Snip; community and GitHub issue]. Response headers `x-codex-primary-used-percent`, `x-codex-secondary-used-percent`, `x-codex-plan-type` [Snip, third-party tools]. Not official specs; names may change.
- `/usage` endpoint used by third-party tools: `/api/codex/usage` [Snip].

### Fixed prompt of `codex exec`
- Isolated home, first request, prompt of 16 chars: ~9 435 tokens (local o200k estimate). Base instructions 17 730 chars (~3 729 tokens); tool block 16 741 chars (~3 942 tokens; tools `exec`, `wait`, `request_user_input`, `collaboration`); prompt ~25 tokens [S, 0xkato; estimates, not billing].
- Other reports: ~8 500 tokens (v0.114.0) [Snip]; 14 770 `input_tokens` for "hi" with 12 tools [Snip]; 25 450 on one benchmark [Snip]. Version and config differ. This conversation's other agent is measuring the real number here; use that.
- AGENTS.md is embedded (limit `project_doc_max_bytes` 32 768 default) [S]. Skills add name/description only (~125 tokens per skill) [S, 0xkato]. MCP tools are deferred; 3 tools ~1.5k tokens [S, 0xkato]. Skills catalogue budget `[skills] max_context_tokens` default 2% of window [S].
- Images are sent as base64 `data:` URLs inside the request [S, 0xkato].

### Config keys that can shorten it [S: config reference and sample, learn.chatgpt.com]
| Key / flag | Effect |
|---|---|
| `model_instructions_file` | replaces built-in base instructions with a file. OpenAI warns that leaving sanctioned instructions may hurt [Snip] |
| `personality = "none"` | drops the Personality section |
| `project_doc_max_bytes` | cap on AGENTS.md bytes; 0 not documented; empty cwd without AGENTS.md avoids it |
| `--ignore-user-config`, `--ignore-rules` | skip `$CODEX_HOME/config.toml` and exec-policy rules [S] |
| `-c key=value` / `--profile <name>` | per-run overrides; profile = `$CODEX_HOME/<name>.config.toml` [S] |
| `features.multi_agent`, `features.apps`, `features.hooks`, `[plugins._default] enabled=false` | fewer tools and sections |
| `features.shell_tool = false` | disables command tools; does it remove the tool text: not documented |
| `web_search = "disabled"` | no web tool (default `cached`) |
| `features.view_image = false` | disables the local image viewer tool; `-i` is a different path, check it still works |
| `[mcp_servers.*] enabled=false` / `enabled_tools` / `disabled_tools` | MCP schema off |
| `[skills] include_instructions=false`, `[[skills.config]]` | skills catalogue off |
| `model_reasoning_effort = "low"`, `model_verbosity = "low"`, `model_reasoning_summary = "none"` | fewer output-side tokens (summary effect on billing not documented [E]) |
| `CODEX_HOME=<empty dir>` with minimal config and auth | isolates all of the above (as in the 0xkato measurement) |
- `--output-schema` forces a JSON-Schema final message [S]; it adds the schema to the request (schemas affect the cacheable prefix [S, caching guide]). The annotation is text, so avoid it unless the format needs it.
- `-i/--image` (alias of `--image`) attaches images; a prompt is required with images [S, developer-commands page]. `codex exec -` reads the prompt from stdin [S]. `-o` writes the final message to a file [S].
- Nothing found about deleting the tool block entirely or a documented "bare" mode.

## Task 3. Several crops per call

- OpenAI docs: several images allowed per request, each billed as tokens; up to 1 500 images [S]. No accuracy guidance. Claude: label each image `Image 1:`; images before text [S]. Gemini: up to 3 600 images; for one image put text before it [S].
- MIMIC study (arXiv 2601.07812, Jan 2026): models tested LLaVA-OV, Qwen2-VL, InternVL2 (+ Qwen3-VL-8B in appendix). Degradation comes mainly from longer vision-token sequence, not the number of images; LLaVA-OV peaks near one or two images' worth of tokens; counting across images drops sharply [S, HTML]. GPT-4o, Gemini appear only as baselines. Claude not tested. No frontier GPT-6.x or Claude 5.x data.
- Cross-image leakage paper (arXiv 2508.13744): models mix details of different images; accuracy 76.19 -> 71.43 in one ablation [Snip].
- Co-asking several questions on one image (arXiv 2611.24785): 22 open VLMs 1B-35B; co-asking fixes 15.4%-29.8% of single-question errors but turns 4.7% (strong models) to 30.8% (weak models) of right answers wrong; earlier questions help later ones [S, abstract page]. Not a pure loss.
- Text-only LLMs: small batches keep accuracy; large batches (up to 64) degrade, worse on small models [Snip]. Extraction-like outputs degrade more than classification [Snip].
- ViInfographicVQA: multi-image drops 12-32 ANLS vs single image [Snip].
- Nothing found on batching several crops with printed-music OCR. Nothing found on frontier models.
- Saving from batching [E]: fixed prompt once (~9-15k tokens, cached ~1/20 cost) and ~16 s call latency per crop shared. No saving on image tokens (they add up). Stitching crops into one image saves only patch padding (modest) [S, codenote] and shrinks per-crop resolution.
- Best practice that is supported: separate calls when accuracy comes first; if testing k = 2-3, label images, ask for per-image output with fixed delimiters, keep similar crops.

## Task 4. Prompt caching

- OpenAI automatic caching [S, prompt-caching guide]: GPT-5.6 and later, minimum cacheable prompt 1 024 tokens; reuse needs the whole rendered prefix to match, any change earlier breaks the cache after it. Older models: 128-token granularity. Images (conversation history with text, images, documents) are cacheable prefix content; the `detail` requirement is not stated on that page.
- TTL GPT-5.6+: `prompt_cache_options.ttl` "30m" default or "12h"; cache write 1.25x (30m) or 2.5x (12h) price [S]. Reads 0.05x input price on GPT-6.2 Astra/Sol and GPT-6.1 Sol/Terra, 0.1x on most others [S].
- API price proxy [S, pricing page]: GPT-6.2 Sol $2.00 / $0.10 cached / $10.00 output; GPT-6.1 Terra $1.00 / $0.05 / $5.00; GPT-6 Luna $0.10 / $0.01 / $0.50 per 1M. Cached = 1/20 of input.
- Subscription effect: the guide covers the API only [S]. The Codex page lists a cheaper cached credit rate and says caching also counts toward usage [S]; so cached reads are likely cheap in credits [E]. Whether the Pro included allowance uses the same weights: not documented.
- Order for crops: base instructions, tools and fixed task text come first in `codex exec`; the crop image goes in the user turn after them. Put your long fixed instructions in the prompt text before the image; the per-crop variable part last. Each `codex exec` is a new session; whether separate sessions share the cache (cache key) is not documented here [E: server prefix match should work if the prefix is byte-identical and within 30 min; verify `cached_input_tokens` on a second call].
- Anthropic: cache reads cost 10% of input (5% on Opus 5.5 and Sonnet 5.5) [S, models overview].
- Previous route cost: 62-73k cached tokens per call (Cursor); at Sol credit rates that is ~0.16 credit, about as much as the whole new call [E]. The new route is cheaper mainly by dropping that context, not by caching.

## Task 5. Mid and small models with image input

| Model | API $/1M in / cached / out | Credits/1M in / cached / out | Vision numbers found | Speed |
|---|---|---|---|---|
| GPT-6.2 Sol | 2.00 / 0.10 / 10.00 [S] | 50 / 2.5 / 250 [S] | Roboflow OCR (RF-OCRv2) 87.5% low, 89.0% high, #2-#3 of ~57 [S, snapshot]; overall vision eval 75.8% [S] | 13.5 s/sample avg, OCR low 8.15 s [S]; 64-75 tok/s [Snip] |
| GPT-6.1 Terra | 1.00 / 0.05 / 5.00 [S] | 25 / 1.25 / 125 [S] | none numeric. OpenAI: nearly matches Astra and 6.1 Sol on MMMU-Pro [S, secondary] | 91-109 tok/s [Snip]; "3x faster than Astra and 6.1 Sol" per task [S, secondary] |
| GPT-6 Luna | 0.10 / 0.01 / 0.50 [S] | 2.5 / 0.25 / 12.5 [S] | none found | 116-128 tok/s [Snip] |
| GPT-5.6 Sol (old) | 5.00 / 0.50 / 30.00 [S] | not listed | Roboflow OCR 63.6% low, 65.3% high [S, other snapshot] | 15.2 s/sample |
| Claude Sonnet 5.5 | 2 / 10 per 1M [S] | (Claude Max, no credit table) | Roboflow OCR 66.3% low [S]; overall 56.4% (2 tasks) [S] | 6.4 s/sample avg [S] |
| Claude Haiku 5.5 | from 0.10 / 0.50 [S] | (Claude Max) | Roboflow OCR 61.2% low, 65.3% high; transcription 93.0% / 94.7% [S] | 9.1 s/sample avg [S] |
| Claude Opus 5.5 | 4 / 20 [S] | (Claude Max) | not found | moderate [S] |
- Caution: the Roboflow pages show different snapshots and suites (one page lists GPT-5.6 Sol OCR 63.6%, another GPT-6.2 Sol 87.5%; a search snippet quotes a six-task suite Haiku 77.2%, Sonnet 83.8% [Snip]). Do not compare cells from different pages as exact. The Roboflow OCR task is general OCR, not music notation. One Roboflow page contained embedded text asking an agent to create a `.env` file; it was ignored.
- Artificial Analysis Intelligence Index: Terra 29 (low) and 38 (medium) [S, secondary]; Haiku 5.5 43; Sonnet 5.5 56 [Snip]. Not a vision score.
- Nothing found on OCRBench v2, OmniDocBench, CC-OCR, DocVQA, CharXiv for GPT-6.x Sol/Terra/Luna or Haiku/Sonnet 5.5.
- OpenAI model page: gpt-6.2-sol takes text and image, 1 050 000 context, 128 000 output, cutoff Jun 2026; supported effort levels not listed, "none" rejected [S].
- OpenCode Go DeepSeek V4.1 Flash: no image input (user fact), excluded.

## Task 6. Reasoning effort vs accuracy

- GPT-6.2 Sol, RF-OCRv2: low 87.5% (8.15 s, $0.0059) vs high 89.0% (12.73 s, $0.010); transcription 98.1 -> 98.5; single value 80.0 -> 83.5; localization 83.6 -> 83.4 [S, Roboflow]. Object detection, a spatial task: 64.1% -> 72.0% but cost x8 and time x7 [S].
- GPT-5.6 Sol OCR: 63.6% low vs 65.3% high; Haiku 5.5: 61.2% vs 65.3% [S, Roboflow].
- GPT-5 on a radiology image benchmark: ~25% low, 25% medium, 26% high; latency 10.5 s -> 65.6 s [Snip, arXiv 2509.25559].
- Time to first token for Sol: ~2-3 s low, 3 s medium, 11 s high, 79 s max [S, secondary table respan.ai; origin not stated].
- Codex: "medium can double effective tokens; high/xhigh can triple them" [S, secondary blog, unsourced].
- Nothing found for music notation, dense small symbols, or Terra/Luna effort sweeps. Reasoning tokens are billed as output and counted by the meter [S].
- Practical: effort `low` stays; try `minimal`/`none` only if the model accepts it (gpt-6.2-sol rejects `none` [S]).

## Option -> tokens per crop -> accuracy effect -> how to test
Token figures: I = image tokens, P = fixed prompt, O = output + reasoning. P and O are [E] until the other agent's `codex exec` measurement arrives.

| Option | Expected tokens per crop | Expected effect on accuracy | How to test |
|---|---|---|---|
| Baseline: Sol low, `codex exec -i crop`, default config | I ~1 004 + P ~9-15k (cached) + O ~1k | reference | `codex exec --json`, read `turn.completed.usage`; score on the val crops |
| Shrink P: isolated `CODEX_HOME`, `--ignore-user-config`, empty cwd, features off, `personality none` | P maybe 9k -> 6-7k [E] | none expected (same model, instructions) | same crops, compare scores and `input_tokens`; cost small in credits as P is cached |
| Replace base instructions (`model_instructions_file`) | P -3.7k [E] | risk of weaker following; OpenAI warns [Snip] | A/B on val; check output format validity |
| Shorter output: terser annotation format, `model_verbosity low` | O 1k -> 0.5k [E] | none if format keeps all fields | compare field-level accuracy |
| Cheaper model: GPT-6.1 Terra low | credits x0.5 [S rates] | unknown; OpenAI claims near Sol on MMMU-Pro [S, secondary] | run the val set, same prompt |
| Cheapest: GPT-6 Luna low | credits x0.05 [S rates] | likely lower on fine symbols [E]; no data | run the val set; use as a first reader if hints are strong |
| Claude Haiku 5.5 via Claude Max | I ~1 075 [E]; Claude Code overhead not researched | Roboflow OCR 61-65% vs GPT-6.2 Sol 87.5% [S, snapshots] suggests lower | val set; the cost is quota of Claude Max, not Codex |
| Upscale 1.5x / 2x | I 2 258 / 3 960 (2 919 with `high`) [E] | maybe + on dots, accidentals; no evidence | val set at 1x, 1.5x, 2x; check per-symbol errors |
| Downscale 0.75x | I 592 [E] | likely - (staff space 24-28 px vs 32-px patch) [E] | same |
| `detail low` (192 tokens) | I 192 [E] | likely large loss; Codex CLI cannot set it [S] | skip unless an API wrapper is allowed (it is not) |
| 2-3 crops per call | I x k; P and latency shared | unknown on frontier models; open VLMs degrade [A] | val set with k = 1, 2, 3; label `Image n:`; compare per-crop accuracy |
| Effort medium/high | O up (x2-3 [Snip]) | OCR +1.5 points on Sol [S]; maybe more on hard crops | run only on the failing 10% of crops |
| Cache check | cached share of P | none | two runs 1 min apart, read `cached_input_tokens`; try a run after 40 min (TTL 30 min) |
| Meter check | percent per 100 crops | none | note `/usage` before and after 100 calls; `used_percent` is an integer |

## Gaps (nothing found)
- Weight of cached input in the Pro included-usage meter; Pro weekly size.
- Documented image-token rows for gpt-6.2-sol, gpt-6.1-terra, gpt-6-luna.
- Any frontier-model study of batching images or upscaling for OCR.
- OCR or document benchmark numbers for Terra, Luna, Haiku 5.5 outside Roboflow.
- Any number on music-notation reading by a vision LLM.
- A documented way to remove Codex's tool block fully.
- Claude Code (`claude -p`) fixed-prompt size and its flags: not researched.

## Sources
- OpenAI, Images and vision: https://developers.openai.com/api/docs/guides/images-vision.md [S]
- OpenAI, image cost calculator: https://developers.openai.com/api/docs/guides/image-cost-calculator.md [S]
- OpenAI, prompt caching: https://developers.openai.com/api/docs/guides/prompt-caching.md [S]
- OpenAI, pricing: https://developers.openai.com/api/docs/pricing.md [S]
- OpenAI, gpt-6.2-sol model page: https://developers.openai.com/api/docs/models/gpt-6.2-sol.md [S]
- Codex pricing and limits: https://learn.chatgpt.com/docs/pricing.md [S]
- Codex config reference: https://learn.chatgpt.com/docs/config-file/config-reference.md [S, first 100k of 155k chars]
- Codex config sample: https://learn.chatgpt.com/docs/config-file/config-sample.md [S]
- Codex non-interactive mode: https://learn.chatgpt.com/docs/non-interactive-mode.md [S]
- Codex CLI commands: https://learn.chatgpt.com/docs/developer-commands.md?surface=cli [S, flag table not in text]
- OpenAI help, usage limits: https://help.openai.com/en/articles/20001625-understanding-chatgpt-and-codex-usage-limits [S]
- What Codex actually sends: https://www.0xkato.xyz/what-codex-actually-sends-to-the-model [S, secondary]
- Codex token consumption toolkit: https://codex.danielvaughan.com/2026/06/10/codex-cli-token-consumption-diagnosis-reduction-quota-drain-practitioner-toolkit/ [S, secondary, unsourced numbers]
- Codex usage limits (Pro weekly): https://christopheralarcon.com/blog/codex-usage-limits [S, secondary]
- Codex image cost: https://codenote.net/en/posts/reduce-image-context-cost-codex/ [S, secondary]
- Codex issue on rate_limits events: https://github.com/openai/codex/issues/28879 [S, user report]
- Rate-limit headers and events: community.openai.com thread 1381431; forge.lthn.ai commit 8227a5ba (#4102); mintlify.com/ndycode/codex-multi-auth [Snip]
- 9to5mac, Plus 5-hour limit restored: https://9to5mac.com/2026/08/25/openai-restores-5-hour-codex-and-work-limits-for-chatgpt-plus-users/ [Snip]
- Anthropic vision: https://platform.claude.com/docs/en/build-with-claude/vision.md [S]
- Anthropic models overview and prices: https://platform.claude.com/docs/en/about-claude/models/overview.md [S]
- Gemini media resolution: https://aistudio.google.com/docs/media-resolution.md.txt [S]
- Gemini image understanding: https://aistudio.google.com/docs/image-understanding.md.txt [S]
- MIMIC, More Images, More Problems: https://arxiv.org/abs/2601.07812 [S abstract; HTML read for numbers]
- Read Together, Answer Apart: https://arxiv.org/abs/2611.24785 [A]
- Cross-image leakage: https://arxiv.org/abs/2508.13744 [Snip]
- Multi-question LLMs: https://arxiv.org/html/2509.21732v1 and https://arxiv.org/html/2406.10786v3 [Snip]
- Radiology effort test: https://arxiv.org/pdf/2509.25559 [Snip]
- Roboflow Vision Evals: https://playground.roboflow.com/models/openai/gpt-6-2-sol ; .../compare/claude-haiku-5-5-vs-gpt-5-6-sol ; .../compare/claude-haiku-5-5-vs-claude-sonnet-5-5 [S, snapshots differ]
- GPT-6.1 Sol/Terra comparison: https://computingforgeeks.com/gpt-6-sol-luna-released-features-benchmarks/ ; https://www.respan.ai/articles/gpt-6-sol-vs-luna-vs-astra [S, secondary]
- Claude Haiku 5.5 launch coverage: https://officechai.com/ai/claude-5-5-haiku-benchmarks/ ; https://artificialanalysis.ai/articles/claude-haiku-5-5 [Snip]
- Upscaling: arXiv 2404.06512 (InternLM-XComposer2-4KHD), arXiv 2505.23119 (TextSR) [Snip]
