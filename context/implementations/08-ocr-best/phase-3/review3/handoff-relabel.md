You are the orchestrator (Opus 5.5) of the night re-reading of the OCR dataset, implementation 08, Phase 3, branch `feat/ocr-best` (do not create a branch; commit at the end only the files of this job, never push). The readings run through the **Anthropic API** (Opus 5.5), paid by the API credits, not by the user's subscription.

## Why

- Review round 3 is done: the user checked every round-3 crop on `/errores` and found all of them right. The Sonnet 5.5 pilot showed that **Sonnet 5.5 is not good enough** (6 of 10 readings right). The user decided: re-read with **Opus 5.5**.
- Scope (decided by the user): only the crops **not reviewed by the user** that belong to a category that gave errors in rounds 1 to 3. That is the union of `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/risk/risk.csv`: **479 crops, 1 390 samples, about 127 expected wrong**. Tiers: A (p >= 0.5) 142 crops, B (0.15 to 0.5) 34, C (0.05 to 0.15) 303. None of them is reviewed (checked: 0 of 479 in `reviews.jsonl`). Do not touch reviewed crops or crops outside `risk.csv`.
- Budget: **252.72 $ of promotional API credits** (Opus 5.5: 4 $ / 1M input tokens, 20 $ / 1M output, cache reads 0.20 $; Batch API is also covered). Estimate of round 3: about 0.85 $ per crop with a zoom tool loop, about 0.30 $ with one request per crop. Hard stop: the job never spends more than **240 $** in total (keep the rest as margin).
- The user's subscription has about 10 % of the week left: **you (the orchestrator) must be frugal**. Do not spawn Claude Code subagents for readings; write scripts that call the API, and keep your own context small (read summaries and logs, not transcripts).

## Read first (only these)

1. `context/guidelines/guideline-communication-style.md` (messages to the user in Spanish, short; music words in the user's Spanish words, AI terms in English).
2. `context/implementations/08-ocr-best/08-implementation-phase-3.md` section 6 (round 3) and `context/implementations/08-ocr-best/phase-3/review3/pilot.md` (why Sonnet failed, the error types, the judge design).
3. `context/implementations/08-ocr-best/phase-3/review2/README.md` section 3 (where crops, truths, tools, validator and drawing are) and `aitu-backend/ocr/lab/prompts/README.md` (the transcriber brief and the image tools).
4. Before you write API code: load the `claude-api` skill (model id `claude-opus-5-5`, adaptive thinking cannot be disabled, `output_config.effort`, streaming, prompt caching, `fallbacks`).

## The API key

- It is `ANTHROPIC_API_KEY` in the `.env` at the repo root. Load it in the script (for example `set -a; . ./.env; set +a`, or `python-dotenv`). **Never print it, log it, or put it in a file, a commit or a message.**
- Check it first with one tiny request (a few tokens) and print only the model id and the usage.

## The reading (one request per crop)

- Write the runner in `aitu-backend/ocr/lab/relabel/` (Python, `anthropic` SDK; add the package to the venv if it is missing). Work files and logs in `/mnt/ssd2/aimpromptu/ocr/runs/phase3/relabel/`.
- System prompt: `aitu-backend/ocr/lab/prompts/transcriber.md` as it is now (5 146 words; it has the round-3 rules and the pilot's 3 fixes), with `cache_control` so every request reads it from the cache. Each crop gets its own request (its own conversation): the cache reuses the system prompt across separate requests, and a shared conversation would make every later crop pay for the images of the earlier ones.
- Input per crop, as in the transcriber brief: CROP, CONTEXT, LINEA images (`/mnt/ssd2/aimpromptu/ocr/crops/dataset/<crop>.png`, `.ctx.png`, `.linea.png`), CTX (from `crops.jsonl`), KEY HINT (the segmenter key, see `runs/phase3/mk_todo.py` `key_hint`), FIRST.
- The zoom step of the prompt is required. Choose one of these two designs, and test both in the pilot if the cost is unclear:
  - **Tool loop:** custom tools that run `lab.prompts.images` (`zoom`, `lines`, `extent`, `size`) and `lab.gold check` locally and return the image or the text. This is closest to how the truths were made.
  - **One request:** the script makes the zooms first (every chord, every grupo, every head near ledger lines, at the scales of the prompt) and sends them with the crop; the model answers the `.ann` only. Cheaper; check that it reads as well.
- Model `claude-opus-5-5`, adaptive thinking, streaming, `max_tokens` about 64 000, server-side `fallbacks: "default"` (beta `server-side-fallback-2026-07-01`). Effort: test **`medium`** against `high` in the pilot (below) and decide.
- **10 requests in parallel** (the user's choice). Use the SDK's retries for 429/5xx; do not add a retry loop of your own. Local tools on the CPU only: `taskset -c 16-31`, at most 6 threads in total (the machine overheats), run from `aitu-backend` with `PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES=`.
- Every response: validate with `lab.gold check`; if it fails, send the errors back in the same conversation once; log per crop the usage (input, cache write, cache read, output tokens), the cost in $, the time and the result to a JSONL log. A running total stops the job at 240 $.

## Judging (Opus against the current truth)

- Compare the new reading with the current truth (`ocr/lab/gold.py diff <truth> <new>`). `agree`: keep the truth, nothing to do.
- Different: one Opus 5.5 judge request per crop. It gets the crop, the zooms of the places that differ, both annotations and the diff list, and it decides each difference from the print (zoom 6 to 8, "change an agreed text only when the zoom shows it beyond doubt"). Output: the final `.ann`, plus one line per difference (which side won and why). The pilot showed that the errors of the old truths (the risk class) and of a new reading (basic slips) did not overlap, so the judge must decide from the print, never by majority.
- The runner never writes the dataset. It writes `relabel/final/<crop>.ann` plus a decision log. You (the orchestrator) accept serially at the end with `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/merge/s.sh accept <crop> <ann> --gt "opus relabel (night run, effort <x>)"` (`--fix-ctx` when the ctx line changed; a crop with no sample left after a reject: re-tag it from `runs/phase3/derive.py` first). Use `merge3.py` if a truth changed after the run started.

## Pilot first (before the full job)

1. Take **10 random crops** of `risk.csv` (fixed seed, at least 4 of tier A), plus **5 crops the user reviewed and judged right** in round 3 (from `reviews.jsonl`, verdict `bien`, a truth that has not changed since) as a known check.
2. Run them with effort `medium` and with effort `high` (same design).
3. **Evaluate them yourself as orchestrator**: for each crop, look at the print zoomed in (`images.py zoom`) and the drawing of the final `.ann` (`python -m aitu_ocr.drawing <ann> --pair <crop.png> <out.png>`), and decide right or wrong. Count right/wrong per effort, the cost per crop and the time per crop.
4. Decide: `medium` if it is as right as `high` on these 15 crops, else `high`. Decide the design (tool loop or one request) the same way. Extrapolate the total cost to the 479 crops. If it is above 240 $, run tier A, then B, then as much of C as the budget allows (always in that order).
5. Write the pilot's numbers in the notes (below) before the full job starts.

## The full job

- Order: tier A, then B, then C, by `p_wrong` from high to low inside each tier, so the riskiest crops are done if the budget or the night ends.
- Run it in the background (`nohup` or a `systemd --user` unit), so it survives your session. It must be resumable: skip a crop that already has a final file.
- Check it every so often (`ScheduleWakeup` about every 20 to 30 minutes): cost so far, crops done, errors. Stop it if the error rate of `gold check` or of the requests is high, fix the cause, and resume.
- The app may be running: do not edit `aitu-backend/src/` (a backend reload stops AI jobs) and do not touch the real database.

## At the end

1. Accept the final truths serially. Rebuild the risk table (`/mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/risk/build_risk.py`, `make_summary.py`; treat gt "opus relabel" as fixed for every class).
2. Show the user what changed: add a group `relabel` to `aitu-backend/ocr/dataset/review2.csv` with the crops whose truth changed (old copies in `/mnt/ssd2/aimpromptu/ocr/runs/phase3/relabel/before/`; make `ERRORES_BEFORE` in `ocr/lab/review/server.py` find them; add the title to `ERRORES_GROUPS`; `systemctl --user restart aitu-review`). The link is `http://192.168.0.112:8100/errores?g=relabel`.
3. Run the OCR tests (`PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= taskset -c 16-31 .venv/bin/python -m pytest -q ocr/tests` from `aitu-backend`; exit 0).
4. Notes: add section 7 "Night re-reading with the API" to `context/implementations/08-ocr-best/08-implementation-phase-3.md`: design, effort chosen and why, pilot numbers, crops read / changed / unchanged per tier, total cost in $, open points. Commit the runner, the accepted truths, `review2.csv`, the server change and the notes (no images, no logs with the key, no `.env`).
5. Final message to the user in Spanish (SUMMARY, CRITICAL ISSUES, DECISIONS TAKEN, DECISIONS NEEDED, HUMAN INTERVENTION): crops re-read and changed, money spent of the 252.72 $, effort used, the link to review.

Rules: ask the user only for decisions that are theirs (the user is asleep: decide alone what the brief allows, and stop only at the budget limit or at a failure you cannot solve). Links for the user are `http://192.168.0.112:...`, never file paths.
