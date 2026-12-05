# Hand-off: night re-reading with the API, part 2 (implementation 08, Phase 3)

You are the orchestrator (Opus 5.5, running in **Cursor with the Anthropic API**) of the re-reading of the risky OCR crops,
branch `feat/ocr-best` (do not create a branch; commit at the end only the files of this job; never push). The previous
orchestrator (Claude Code, 2026-12-04/05) built and tested the runner and ran the pilot; the full job has **not** started.

## Read first (only these)

1. `context/implementations/08-ocr-best/phase-3/review3/handoff-relabel.md`: the original brief. It still holds for scope, judging,
   accept, the end steps and the rules. This file only adds what changed.
2. `context/guidelines/guideline-communication-style.md`: messages to the user in **Spanish**, short; AI and software terms in
   English; links `http://192.168.0.112:...`, never file paths.
3. `context/implementations/08-ocr-best/08-implementation-phase-3.md` **section 7** (design, pilot numbers, effort decision).
4. `aitu-backend/ocr/lab/relabel/run.py` (the runner; its docstring has the command).

## Money and accounts (the user's words, 2026-12-05)

- The user's Claude Code subscription is almost used up for the week: that is why you run in Cursor. **Your own Cursor requests
  bill the same Anthropic API account as the job**: keep your context small (read logs and summaries, not transcripts), no
  subagents, no wide image reading.
- The user has **242.48 $ of API promotional credits** left, in two grants (one from the old Max subscription, one from the Ultra
  subscription). **No payment method is on file** in the Console ("Payment details").
- The API account had a monthly spend limit of about 10 $: the pilot stopped at 10.23 $ with
  `You have reached your specified API usage limits. You will regain access on 2027-01-01`. The user is raising the limit to
  **200 $** now. The 10.23 $ already spent count against it for December.
- The user wants every cent to come from the promotional credits, never from a bank account. **Step 1 below must confirm this
  before the full job starts.**

## State of the work

- Runner: `aitu-backend/ocr/lab/relabel/run.py` (not committed yet). Tool loop per crop: the model calls local tools
  (`lab.prompts.images` grid/zoom/lines/extent/size, `gold.py check`, write the `.ann`); then `gold.py diff` against the truth;
  on a difference, one Opus judge (same tools) writes the final file. Every API request is logged with its $ in
  `/mnt/ssd2/aimpromptu/ocr/runs/phase3/relabel/ledger.jsonl` (total now **10.23 $**); `--budget` stops the job on that total.
- Pilot done (section 7.2): effort **`high`** chosen (the `medium` run dropped a nota de adorno of a crop the user had approved).
  Measured: 0.26 $ and 82 s per crop at `high`; caching works (the 13.4 k token system prompt is read from cache).
- Already in the full job folder `relabel/final/`: the 10 risky pilot crops (pilot `high` finals; beethoven ii p0049 takes the
  `medium` final, checked on the print), rows in `relabel/decisions.jsonl` with `from_pilot`. The runner skips them.
- To do: **469 crops** of `relabel/full-crops.txt` (ordered tier A, B, C by risk), about **122 $** at 0.26 $ per crop.
- Not done: the known-right pilot crop rachmaninoff concerto 3 p0028 (failed on the spend limit; not needed for the decision).
- `relabel/start-when-open.sh` (a watcher that started the job when the API opened) is **stopped. Do not use it**: it skips Step 1.

## Step 1: check that the job bills the promotional credits (before anything else)

1. **Search the internet** (Anthropic docs, Console help, Cursor docs) and answer in 3 to 5 bullets with links:
   - How Console API billing uses promotional credits: are they spent before any card charge? What happens with **no payment
     method on file** when the credits end (requests rejected, or a debt)? Does the spend limit stop the requests at the limit?
   - Do subscription-related API credits (Max / Ultra grants) apply to any API key of the same organization?
   - In Cursor with an Anthropic API key: which requests bill the key, and which features still bill Cursor (Cursor's own plan)?
2. Ask the user to read the balance of the two credit grants now on `https://platform.claude.com/spending/billing` (the value
   before the test).
3. **Test on 5 crops in parallel** (real work of the job, it stays in `final/`), from `aitu-backend`:

   ```bash
   R=/mnt/ssd2/aimpromptu/ocr/runs/phase3/relabel
   python3 -c "
   import os; R='$R'; n=0
   for l in open(R+'/full-crops.txt'):
       c=l.split('\t')[0]
       if not os.path.exists(f'{R}/final/{c}.ann') and n<5: print(l, end=''); n+=1" > $R/test5.txt
   set -a; . ../.env; set +a
   PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= nohup taskset -c 16-31 .venv/bin/python ocr/lab/relabel/run.py \
     --base $R --crops $R/test5.txt --effort high --judge-effort high --workers 5 --budget 180 > $R/test5.log 2>&1 &
   ```

   Never print or log the API key. When `test5.log` prints `done`, read the ledger delta (sum of `usd` of the new lines).
4. Tell the user (Spanish, short): the ledger cost of the test, and ask them to open
   `https://platform.claude.com/spending/billing` and report the balance of **each of the two credit grants** (Max and Ultra) and
   any invoice or card charge. The drop in the grants should equal the test cost plus your own Cursor usage.
5. Start the full job **only when the user confirms** that the credits went down and nothing is billed elsewhere. If the user
   sees a charge outside the credits, stop and ask.

## Step 2: the full job

- Same command with `--crops $R/full-crops.txt --workers 10` and output to `$R/full.log` (resumable: the done crops are skipped).
- **Budget:** keep `--budget 180` (ledger total, the pilot's 10.23 $ included; it stops starting crops at 168 $). The spend limit
  is 200 $ and your own Cursor requests are not in the ledger: they need the other 20 $. Raise `--budget` only if the user raises
  the spend limit, and never above the credits left (242.48 $ at the start of this hand-off).
- Check the job every 20 to 30 minutes by reading the tail of `full.log` and counting results in `decisions.jsonl`
  (`agree`, `kept`, `changed`, `judge-invalid`, `error`). Stop it if many crops end in `error`, fix the cause, resume.
  An error row is not a final file, so the next run tries that crop again.
- The app may be running: do not edit `aitu-backend/src/` and do not touch the real database. CPU work on cores 16-31 only.

## Step 3: the end (as in the original brief, "At the end")

- Accept serially with `review2/merge/s.sh accept <crop> <final.ann> --gt "opus relabel (night run, effort high)"` only the crops
  whose result is `changed` (`--fix-ctx` when the ctx line changed, as on mozart sonatas p0069). `agree` and `kept` need nothing;
  `judge-invalid` keeps the old truth (list it in the notes). Copy each old truth to `relabel/before/` first.
- Then: rebuild the risk table, the `relabel` group on `/errores` (`review2.csv`, `ERRORES_BEFORE`, `ERRORES_GROUPS`,
  `systemctl --user restart aitu-review`), OCR tests, notes section 7.3 onwards (crops read / changed / unchanged per tier, cost in
  $, open points), commit (runner, accepted truths, `review2.csv`, server change, notes; no images, no logs, no `.env`), and the
  final message to the user in Spanish with the link `http://192.168.0.112:8100/errores?g=relabel`.
