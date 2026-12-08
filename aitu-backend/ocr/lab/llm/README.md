# lab/llm: vision calls through the Codex CLI

`codex exec` (v0.174, ChatGPT login) with `gpt-6.2-sol`, effort `low`. The prompt goes in on stdin, the images with `-i`, the answer is the final message
(no tools, no files). From `aitu-backend/`:

    PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.llm.codex_vision --prompt-file P.txt --image A.png --image B.png --log /mnt/ssd2/aimpromptu/ocr/runs/<run>/calls.jsonl --tag x
    from lab.llm.codex_vision import call, run_many, usage_meter
    r = call(prompt, [img1, img2], log=Path(".../calls.jsonl"), tag="crop42")   # dict: text, seconds, rc, model, effort, usage, images, ok, quota, rate_limits
    run_many([dict(prompt=..., images=[...], log=..., tag=...), ...], max_parallel=3, budget=50)   # None for the jobs over the budget
    usage_meter()    # or: python -m lab.llm.codex_vision --meter   -> {"primary": 5-hour window, "secondary": weekly, used_percent, resets_at, plan}

- Every call: new empty folder (`/mnt/ssd2/aimpromptu/ocr/runs/phase31/llm/_work/`), `-s read-only --ephemeral --skip-git-repo-check`, no `OPENAI*`/`CODEX_API*` variable
  in the environment, refuses to run unless `codex login status` says ChatGPT, `--cuts all` by default (see below).
- One line per call in the log (`calls.jsonl`: tag, seconds, rc, usage, images, rate_limits, the exact command); raw events in `<log dir>/_events/`.
- `--schema F` passes `--output-schema` (checked: the answer is the JSON). `rate_limits` comes from `codex app-server` (`account/rateLimits/read`, no model call, ~1 s);
  `exec --json` has no rate-limit event. 5-hour and weekly percentages are of the whole ChatGPT plan (other sessions on the plan count too).
- Tests (no network): `PYTHONPATH=ocr uv run pytest ocr/lab/llm/test_codex_vision.py -p no:cacheprovider`.
- `codex debug prompt-input [-c ...] "text"` prints the model-visible input without a model call: use it to try a new cut for free (it shows the history only, not the
  whole request: confirm with one real call).

## Fixed context, measured (prompt "Reply with the word OK.", no image, 5 output tokens, 3.6-4.5 s per call)

| Cut (all inside an empty folder, ephemeral, read-only) | input tokens | of them cached |
|---|---|---|
| none: client as it is (3 runs) | 19 446 / 19 454 / 19 456 | 13 696 |
| `--ignore-user-config` only | 19 454 | 13 696 (no gain: user config is small) |
| `skills.include_instructions=false` only | 16 061 | 13 696 (-3.4k) |
| base text through `model_instructions_file` only | 14 075 | 7 040 (-5.4k) |
| catalog only (no shell/exec tool, no sub-agents, standard tool mode, one-line base text) | 9 621 | 0 (-9.8k) |
| `config`: every flag/config cut, no catalog | 11 013 | 0 |
| `all` (config cuts + catalog) | 1 120 | 0 |
| `all` + `incremental_tools`, `deferred_tool_world_state` disabled (current default) | 1 113 | 0 |

The default is `all`: 19 450 -> 1 113 input tokens (-94 %), all of it uncached but small. The ~1.1k floor is not explained: our text is ~40 tokens; the response shows
`tools: []`, `instructions: null`; it is probably added by the client/server and no flag found removes it. Cuts that change nothing measurable (bytes in `prompt-input`
or tokens): `multi_agent`, `multi_agent_v2`, `memories`, `hooks`, `image_generation`, `code_mode*`, `unified_exec`, `web_search`; `multi_agent` and `tool_mode` only go away through the catalog entry.
Caching: with a short prefix (`all`) nothing is cached; with the big default prefix 13.7k of 19.4k were.

## Cost of images (prompt "Reply with the word OK.", cuts `all`, base 1 113)

| Image | pixels | input tokens | tokens for the image | tokens / 1000 px |
|---|---|---|---|---|
| mozart crop 1x (565x539) | 304 535 | 1 531 | 418 | 1.37 |
| same, upscaled 2x (1130x1078) | 1 218 140 | 2 623 | 1 510 | 1.24 |
| mozart línea (1407x309) | 434 763 | 1 694 | 581 | 1.34 |
| beethoven crop 1x (1232x727) | 895 664 | 2 240 | 1 127 | 1.26 |

About 1 token per 750-800 px (a 28x28 block ~ 1 token, +~30); 2x costs 3.6x the tokens of 1x, so upscaling is paid in tokens (and gains only if the model needs the detail).

## Pixel check (3 train crops, 3 composers, first 3 note columns of the upper staff, letter + octave, no key applied)

| Crop | answered | truth (`.ann`) |
|---|---|---|
| mozart p0006 l5 c4 | E5 / B4 / A4 | C5 / B4 / A4 |
| debussy p0341 l5 c4 | A3 / A3 / B3 | A3 / A3 / B3 |
| schubert p0046 l5 c6 | C5 / A4,F5 / C5 | C5 / A4,F5 / C5 |

8 of 9 columns right (including a chord, a grace note and low ledger lines); the same prompt without the image gets "No image provided" (control), so the pixels are read.

## Trials of 3.1.2.3 (`trials.py`, `trials_score.py`, `trials/`)

Five ways to call the mixed reader on the 20 dev crops of `trials/crops20.txt` (rule: `trials.pick_crops`, seed 20261207). `python -m lab.llm.trials --variant v1..v5 --out DIR
[--budget 22] [--dry-run]`; `trials/run_all.sh` runs all five and the table (stops at 80 % of the 5-hour or weekly window); `python -m lab.llm.trials_score [--prove]` scores
with the bench's own functions (`--prove`: the e00c answers against the bench's `samples.csv`). `run_many(..., stop=fn)` stops sending calls once `fn(result)` is true.

## OpenCode Go route (`opencode_vision.py`, `opencode_checks.py`)

Same interface as `codex_vision` (`call`, `run_many`, `usage_meter`, same `calls.jsonl` line plus `raw_tokens`, `cost`, `allowance`, `steps`), through `opencode run`
(v2.4.5, `/home/david/.opencode/bin/opencode`: not on the PATH of a non-login shell). Status: **built and unit-tested; not yet run on the real service, because the
OpenCode Go account is not connected** (`opencode auth list`: only DeepSeek and Hugging Face; `opencode models` under our config lists no `opencode-go/` model). The tables below
are to be filled by the first run.

    PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.llm.opencode_vision --check                       # is the model available (Go connected)? no model call
    PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.llm.opencode_vision --prompt-file P.txt --image A.png --model opencode-go/qwen3.8-flash --log .../calls.jsonl
    export OPENCODE_API_KEY=...    # the Go key: for --meter and the rate_limits of every call (without it usage_meter() is None; never printed or logged)
    PYTHONPATH=ocr uv run python -m lab.llm.opencode_vision --meter                                         # {"rolling": 5 h, "weekly", "monthly": percent, resets_at}
    PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.llm.opencode_checks --part a|b                     # the checks below (<= 12 calls in all)
    PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.llm.trials --backend opencode [--model opencode-go/glm-5.3-flash] --variant v1 --out DIR   # trials on Go (default backend: codex)

- Only `opencode-go/<model>[#variant]` is accepted (`NotGoModel` before any process starts); every preset config also has the policies `provider.use * deny` +
  `provider.use opencode-go allow`, so the stored DeepSeek key (API billing) and `HF_TOKEN` cannot be used even by mistake (measured: `opencode models` lists no model
  with the guard when Go is not connected). The environment passed on has no key of any other provider. `call` refuses (`NotConnected`) unless `opencode models` lists the model.
- Each call: new empty folder (`/mnt/ssd2/aimpromptu/ocr/runs/phase31/llm-opencode/_work/`), `run --standalone` (a private server that inherits our environment; the shared
  background service would not read `OPENCODE_CONFIG`), `--format json --archived --title ... --agent vision -m <model> -f img1 -f img2 -- "<prompt>"` (the prompt is one
  argument, max 100 000 characters; repeated `-f` is accepted: measured by the error on the second of two files). The session (it stores the images) is deleted afterwards.
  `OPENCODE_CONFIG` = a file of this folder (the global `~/.config/opencode/` is not edited; it loads first, only `-m` and the policies matter), plus
  `OPENCODE_DISABLE_PROJECT_CONFIG/CLAUDE_CODE/CLAUDE_CODE_PROMPT/FILEWATCHER/AUTOUPDATE=1`.
- Presets (`--cuts`): `none` = `opencode_config_none.json` (the client as it is: agent `build`, every tool, its own system prompt, only the provider guard); `perms` =
  `opencode_config_perms.json` (agent `vision`, `permissions: [* * deny]`, the provider's system prompt); `all` (default) = `opencode_config.json` (+ system text of one line
  = `base_instructions.md`, `share: disabled`, no snapshots / lsp / formatter / mcp / plugins / websearch / automations / warming, no instructions, `media.image` limits raised
  to 4096 px / 8 MiB because the client's default 2000 px would shrink the 2x hint images, up to 3288 px wide). `agents.vision.permissions` ends with `* * deny` (checked with
  `opencode debug agents`: same shape as the built-in `title` agent, which "denies all actions"), the effective list of tools sent to the model is NOT inspectable without a call
  (`tool_items` in the log must be 0).
- Events (from the client source; `--format json`, one object per line): `step_start`, `text` (`part.text`), `tool_use`, `step_finish` (`part.tokens` = {input, output, reasoning,
  cache: {read, write}}, `part.cost`), `retry`, `error` (`error.message`; e.g. `Model unavailable: ...`, measured). `usage`: input_tokens = input + cache read + cache write (the whole
  prompt, as in Codex), cached_input_tokens = cache read, output_tokens / reasoning_output_tokens as reported (ASSUMED disjoint: not verified). The Go docs say responses
  carry `opencode.allowance` (what the request counted); the client does not appear to print it, `allowance` in the log collects it if it ever shows in the events.
- Usage: `GET https://opencode.ai/inference/go/v1/usage` (`Authorization: Bearer $OPENCODE_API_KEY`) -> rolling (5 h, 20 % of the monthly allowance), weekly (50 %), monthly,
  `percent` 0-100. `usage_meter()` also gives `primary` (= rolling) and `secondary` (= weekly) in the shape of the Codex meter, so `trials.result_stop` / `meter_stop`
  (stop at 80 %) work on both; with no key or an HTTP error `trials` refuses to start. Careful: with "Extra Usage" on in the Console, past the limits Go bills the credit balance.
- The credentials live in the client's database, not in a file: `OPENCODE_API_KEY` is needed only for the meter (and works as the provider key too, to be checked).

### Fixed context, measured (prompt "Reply with the word OK.", no image) — TO RUN: `opencode_checks --part a`

| Preset | input tokens | cached | output | seconds |
|---|---|---|---|---|
| none | | | | |
| perms | | | | |
| all | | | | |

### Pixel check (3 train crops, first 3 upper columns, letter + octave) — TO RUN: `opencode_checks --part b`

| Crop | answered with the image | without the image (same prompt) | truth (`.ann`) |
|---|---|---|---|
| mozart p0006 l5 c4 | | | C5 / B4 / A4 |
| debussy p0341 l5 c4 | | | A3 / A3 / B3 |
| schubert p0046 l5 c6 | | | C5 / A4,F5 / C5 |

(Codex: 8 of 9 columns right with the image, "No image provided" without. A client that turns images into text descriptions gives wrong pitches, as DeepSeek through cursor-agent did in Phase 3.)

## Geometry text, v6 / v7, cost guard (`geom.py`, `geom_dets.py`, `go_cost.py`)

- `geom.geometry_text(row)`: the OCR's findings as pixel coordinates of the clean crop at 1x (staff lines at both edges, bar lines, heads with staff step / ledger lines / e00c pitch,
  ledger lines, stems, beams with end points and slope, signs, puntillos, tuplet-digit candidates over a beam group, other marks). Sources: the segmenter's JSON (lines, bars), the 07
  record through `lab.mixed.hints.findings` (ids h/b/s/B as the hint image), the e00c `.ann` for pitches, the D2 network (`python -m lab.llm.geom_dets`, CPU, ~9 s for the 20 crops, JSONs in
  `runs/phase31/trials/dets-d2/`). No confidence numbers; `unsure(...)` where the sources disagree (a reason repeated on 4 or more heads is said once as a NOTE). Derived, not measured: ledger
  lines (head step, x +- 1 space) and head boxes (fixed size per kind). Not listed: D2's fingering digits (they fire on heads and clefs), clef/brace/key furniture at the left end.
  `python -m lab.llm.geom [--all | crop ...] --draw DIR [--zoom 2]` prints the text and writes the debug drawing (the text drawn back on the clean crop; not for a model).
- `trials.py` v6 = v1 + the geometry text; v7 = clean crop + línea + hint text (first paragraph rewritten, no hint image) + the geometry text.
- `go_cost.py`: OpenCode reports `cost: 0` for Luna (Argon reports a figure that equals our formula), so every call logs `cost_usd` from its tokens and the public prices (reasoning counted as
  output). `trials` (backend opencode) refuses to start and stops sending calls when the last 5 hours of that model, over every `calls.jsonl` under `runs/phase31/`, reach 80 % of its 5-hour
  limit (= 20 % of $15 monthly = $3.00, stop at $2.40), and on any rate-limit / quota error (`error_stop`). `trials_score --match 'v*-gpt-6-luna,v*-gemini-4-argon' --per-crop-csv F` adds $ columns
  and the per-crop CSV (metrics, complexity from the OCR alone, tokens, seconds, $).

## Pitch test (`pitch_test.py`), Luna, 20 dev crops (2026-12-07)

The first 3 note columns of EVERY staff of each crop (letter + octave, key not applied), truth from the `.ann` (first 3 units with heads per staff; a rest is no column, a grace note is);
163 heads in 112 columns. The clean crop is the only image. `PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.llm.pitch_test --model opencode-go/gpt-6-luna --prompts P0 P1 P2 P3`
(answers and report in `runs/phase31/trials/pitch/gpt-6-luna/`). P0 = the pixel prompt of `opencode_checks.py` made to ask every staff; P1 = P0 + an explicit method (clef and its bottom-line
note, number the lines, step from the bottom line, ledger lines, chords bottom to top, columns per staff); P2 = P1 + the STAVES and HEADS lines of the geometry text (staff line y at both edges,
head centres, staff steps; the e00c pitch taken out; a sentence says the listing's step counts from the TOP line); P3 = P2 with the e00c pitch left in (how much it copies the hints).

| prompt | heads right / asked | columns right / 112 | in tok | out | reasoning | s/call | $ (20 calls) |
|---|---|---|---|---|---|---|---|
| P0 | 104 / 163 (64 %) | 60 | 1 293 | 47 | 3 134 | 23.9 | 0.035 |
| P1 | 103 / 163 (63 %) | 64 | 1 625 | 50 | 3 238 | 25.0 | 0.037 |
| P2 | 143 / 163 (88 %) | 95 | 2 259 | 49 | 1 627 | 13.4 | 0.022 |
| P3 | 148 / 163 (91 %) | 99 | 2 318 | 49 | 1 460 | 12.6 | 0.021 |

Error kinds, in columns (a column can have two kinds): P0: one step off 26 (of them 10 on a ledger-line head), 2 or more steps off 20 (4 on ledger heads), extra head 13, missing chord head 6,
no answer 5, octave 4, treble/bass-like shift (12 or 5 steps) 2. P1: 2 or more steps off 38 (9 ledger), one step off 12, extra head 10, missing chord head 5, no answer 3, octave 1, clef-like 1.
P2: 2 or more steps off 8 (2 ledger), clef-like shift 5, extra head 4, no answer 3, missing chord head 2, one step off 1. P3: 2 or more steps off 7, extra head 4, clef-like 4, no answer 3.
Findings: (1) the written method does NOT help Luna alone (P1 = P0 in heads; it moves errors from one step to 2-6 steps, e.g. schubert p0099 U/L all shifted by a clef/octave slip it did not make
in P0); (2) the geometry lines help a lot (+39 heads of 163, +35 columns) and halve the reasoning tokens and the time; the e00c pitch adds 5 more heads (it is partly copying). (3) the remaining
P2 errors are columns counted differently (chord order / which note is column 3: schubert p0053, debussy p0412), and a staff whose clef the model does not read as the ctx says (chopin variations p0016 L
is `treble` in the ctx; Luna answers as if bass in P0/P1 and in P2 stays off by 1-2 steps). Not tested: P0 on gemini-4-argon (skipped: the
guard was over its stop, see the trials notes; the window frees about 04:34 local).
