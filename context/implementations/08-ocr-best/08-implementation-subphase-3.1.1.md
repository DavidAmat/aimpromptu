# 08. Subphase 3.1.1: the truth and the metrics (implementation notes)

Only AI agents read this file. Plan: [`08-plan-phase-3.1.md`](08-plan-phase-3.1.md), section 4. Orchestrator: Opus 5.5, started
2026-12-07 (branch `feat/ocr-best`), at the same time as 3.1.2.

## 1. State

| Task | State | Who |
|---|---|---|
| 3.1.1.1 anatomy | running: `lab/truth_audit/anatomy.py` (programmatic, all val, try2 and e00c) | Sonnet 5.5 |
| 3.1.1.2 truth audit | Astra high on `audit80.txt` running (76 try2-critical crops + 4); Opus reader waits for the Claude meter | orchestrator |
| 3.1.1.4-6 metric | running: severity coded in `aitu_ocr/metrics/`, runs measured again (`-m31`), `lab/experiments/keep_rule.py` | Sonnet 5.5 |
| 3.1.1.7 dev split | first half done: `dataset/samples/splits-3.1.csv` (section 4); the runs measured again: pending the new metric | Sonnet 5.5 |

## 2. Decisions

- **3.1.1.1 is first done by code on every val crop**, not by Sonnet readers on 60 crops: the kind of a difference and whether it changes the
  duration or the pitch follow from the two texts (`compare` already aligns them). The visual look (is it a reading error or a truth error) is
  the truth audit's job (3.1.1.2); the 60 crops of `anatomy60.txt` are the material of the visual check of the severity (3.1.1.8 and the
  orchestrator's zoomed look).
- **"notas" (3.1.1.5), first view**: the user's words ("qué son las notas o las blancas o las redondas o las negras o las corcheas") ask for the
  head AND its figure; plan 2.1 lists pitch, pentagrama, printed sign, figure, nota de adorno or not. So notas will count a head as right only
  when it has no critical error (place, column up to a minor shift, sign, figure, puntillos, adorno or not). To be confirmed on numbers.

## 3. The route to Codex (for the Astra reader)

- `codex-cli 0.174.0`, models listed in `~/.codex/models_cache.json` (gpt-6.2-astra, gpt-6.2-sol, gpt-6.1-terra; all take images).
- A trivial `codex exec` call costs 16 715 input tokens (13 696 cached): the fixed context of the Codex agent.
- **The usage meter**: `codex exec --json` events do not carry it; the session file of a non-ephemeral call does
  (`~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl`, `"rate_limits"`: `primary` = 5 h window, `secondary` = weekly). 2026-12-07 21:22:
  5 h 1 %, weekly 2 % (`plan_type` "plus" in the file).
- **No shell for a Codex agent here**: `-s workspace-write` fails inside the Claude Code sandbox (`bwrap: loopback: Failed RTM_NEWADDR`;
  with `sandbox_workspace_write.network_access=true`: `bwrap: setting up uid map: Permission denied`). The sandbox-off flag is not used.
  So the Astra reader (`lab/truth_audit/astra_read.py`) has no tools: `-s read-only`, every image made beforehand and attached with `-i`
  (grid, zoom tiles x3 per pentagrama in parts of at most 260 px plus 30 px overlap, context, línea; grayscale PNGs converted to RGB: a
  first try logged `unable to process image`), the measured staff lines (`images.lines`) in the text, the format part of
  `lab/prompts/transcriber.md`; answer from `-o`; `gold.py check`; one repair call on failure.
- Route test (2 crops, Astra high): 30 603 / 29 148 input tokens (13 696 cached), 434 / 1 603 output, 23.6 / 79.8 s, both valid.
  `beethoven__piano-compositions-i__p0047__l2__c3`: agrees with the truth. `beethoven__sonatas_32__p0148__l4__c7`: **the truth is wrong**
  (orchestrator, línea and zoom): a clave de sol on `U` in compás 1 is in force in compás 7, the truth (and the given ctx of `crops.jsonl`)
  says `U=bass`, so every U head is named a sixth off; Astra wrote `U=treble` with the right names and `~` on the first column (arcs come in
  from compás 6). try2 kept `U=bass` and invented a tied head. A ctx clef error of the finder that two Sonnet readings kept.

## 4. The dev split (task 3.1.1.7, first half)

`lab/make_splits_31.py` (Sonnet 5.5, seed 20261207) -> `dataset/samples/splits-3.1.csv`: train 948, **dev 154** (150 with a truth: 583
accepted samples, 604 counted by the runner, which also counts rejected samples of crops with a truth, as every earlier run), val 261, test
171. Whole page groups (`make_splits.groups()`, `same_as` included): 104 groups, 45 PDFs. Stratified by section (a crop is in every section
of its accepted samples); the 5 hardest sections by try2 val accuracy (trinos, densidad, tresillos, octavas, pentagramas-extra) at about 1.8
times their train share; no section above 30 % of its train crops. Checked by the orchestrator: 154 rows train -> dev, val and test identical
to `splits.csv`.
Use: `lab.bench --split dev --splits ocr/dataset/samples/splits-3.1.csv` or `AITU_SPLITS=<path>`; `aitu_ocr/dataset.py` `load(folder, split,
splits=None)`; the default (no option) reads the frozen `splits.csv`, proved identical (val truth run, `test_bench_run.py`,
`test_samples_tool.py`: 19 passed before and after). Networks train on the `train` rows of `splits-3.1.csv` (870 crops with a truth).

## 5. The anatomy of the red (task 3.1.1.1)

`lab/truth_audit/anatomy.py` (Sonnet 5.5; tests `tests/test_truth_audit_anatomy.py`, 8 passed; truth against itself: 243 crops right, 0 rows).
Data: `/mnt/ssd2/aimpromptu/ocr/runs/phase3.1/anatomy/` (`<run>.diffs.csv` one row per difference, `<run>.crops.csv`, `summary.md`,
`anatomy60.txt`, `audit80.txt`). 243 val crops, 5 405 truth heads.

| Reader | strictly right | minor only | critical | rows critical / minor |
|---|---|---|---|---|
| try2 (`mixed-try2-hints-val`) | 151 | 16 | 76 | 395 / 435 |
| e00c (`e00c-val-w4b`) | 98 | 23 | 122 | 1 000 / 971 |

- **About half of the red rows change nothing that is played** (try2 435 of 830, e00c 971 of 1 971), but they sit in few crops: only 16
  (try2) and 23 (e00c) crops are wrong by minor kinds alone. The strict rule is not the main reason for the low accuracy: most wrong crops
  have at least one critical error.
- **The cascade is real but not the main source of grupo red**: heads wrong only by `grupo`: e00c 445 (8.2 % of truth heads), of them 138
  cascade, 296 membership (units in or out of the grupo), 10 own counts; try2 176, of them 45 cascade, 127 membership. Cascade rows are 9 %
  of the non-right head rows.
- **try2's critical errors** (crops): extra head 35 (17 crops critical by extra heads alone: leading `~` tied heads at column 0 that the truth
  does not have, e.g. `beethoven__sonatas_32__p0148__l4__c7`, `beethoven__piano-compositions-ii__p0182__l5__c1`: truth audit), sign 14,
  missing head 13, figure 13, trino sign 8 (7 crops by that alone, e.g. `chopin__archive__nocturnes__p0090__l5__c2` truth `trzzn`, read
  `trzz`), tuplet number extra 6, clef missing 5. size: 151 heads `sm` against normal in 5 crops (minor), 84 adorno against normal in 3.
- **e00c's critical errors** (crops): figure 49, missing head 42, clef missing 27, sign 19, number missing 16, extra head 15, puntillos 14,
  adorno against normal 11.
- Column shift (an unmatched truth head and an unmatched read head of the same pentagrama and place, in the neighbour column, order kept):
  try2 17 pairs in 13 crops, e00c 27 in 17. They become one minor `column` difference instead of a missing and an extra head.

## 6. The severity table (task 3.1.1.4, decided by the orchestrator 2026-12-07)

A difference is **critical** when it changes what is played (which keys, when, how long), **minor** when it changes only the drawing. The
three metrics count only critical differences; the strict numbers stay beside them.

| Difference | Severity | Reason |
|---|---|---|
| a head missing or extra (no partner of the same pentagrama and place) | critical | a note not played or played wrongly (pitch = pentagrama + place) |
| a head in the neighbour column, order of the notes kept (column shift) | minor | same note, same order; only the vertical alignment of the drawing |
| `sign` | critical | the pitch |
| `figure`, `puntillos` | critical | the duration |
| `size`: `gr`/`gr/` against normal or `sm` | critical | a nota de adorno takes no time: the rhythm changes |
| `size`: `gr` against `gr/`; `sm` against normal | minor | the same notes, the same time; only the size or the crossing line |
| `tie` (`~`) | minor | the plan's proposal kept: the head is in the reading; the arc comes from outside the crop and images cannot tell it from a slur (e00d) |
| grupo: membership, counts, stem side, sub-grupo, short beam, cascade | minor | the durations are in `figure` (and `puntillos`), checked on their own head; the beams only draw them. A grupo error counts once, on its unit, never on every head of the grupo (no cascade) |
| bar missing, extra or moved to another gap | critical | a bar line ends the scope of a printed alteración and moves notes to another compás |
| bar kind only (double, final, repeat) | minor | the second pass and the app do not play repeats; the notes are the same |
| clef, key (armadura), octava: missing, extra, wrong, moved | critical | the pitch of every later note |
| trino missing, extra, or a wrong sign | critical | an ornament played or not, or played to another note |
| trino kind (`tr`/`zz`/`trzz`) or `zzend` only | minor | the same ornament; how long its wavy line is drawn |
| tuplet number missing, extra, or another `n` | critical | the durations of its notes |
| tuplet number on other units, when every unit it covers has its heads matched | critical | the durations of those units; when a covered head is already missing or extra, the error counts there only (no double count) |
| `rest` (column of silencios) | not scored (`SCORE_RESTS = False`, as before) | |
| the ctx line differs (a clef or the armadura of the given context) | critical for the sample (`accuracy` 0), not an item | the ctx is given with the crop; a reader that changes it reads other pitches |

- **notas** (task 3.1.1.5): a truth head is right when it has a partner (same place, same column or a column shift) and no critical field
  (sign, figure, puntillos, adorno or not); notas = right heads / (truth heads + extra heads). The user asks for the right notes AND their
  figures ("las blancas, las redondas, las negras, las corcheas"); the old notas counted the place only. The old one is kept as `notas
  (place)` in `metrics.json`.
- **intra-muestra**: items with no critical difference / (truth items + extra items). **accuracy**: a sample with no critical difference.

## 7. The ctx clef: a check by code

The segmenter stores only the clefs at the start of a línea (`clefs` in the page JSON), so a clef change inside the línea before the crop
lives only in the finder's ctx. Consistency of the truths of one línea (crops sorted by compás; the clef in force at the end of a crop,
from its ctx and its `clef` marks, against the ctx of the next crop): 278 pairs, **23 mismatches** (val 7, test 2, train 14). Four pairs
touch or overlap (gap 0 or -1: one of the two truths is surely wrong): `beethoven__piano_compositions_ii__p0071__l5__c4`/`c5` (val),
`liszt__rhapsodies_ii__p0057__l1__c1`/`c1-2` (val), `liszt__rhapsodies_ii__p0055__l5__c1-3`/`c3`, `mozart__klavierstucke__p0144__l6__c1-2`/`c2`
(train). In the other 19 a compás between them may change the clef back (to be looked at on the línea). Script: inline, to be kept as
`lab/truth_audit/ctx_pairs.py` if the audit shows ctx errors are common.

## 8. The truth audit (task 3.1.1.2): running

- **Readers**: GPT-6.2 Astra high, no tools (`lab/truth_audit/astra_read.py`, out `runs/phase3.1/truth-audit/astra/<crop>/`); Opus 5.5 with
  the Phase 3 transcriber procedure and its zoom tools, one subagent at a time, 5 crops per subagent (batches
  `runs/phase3.1/truth-audit/opus/batch-NN.txt`, out `.../opus/<crop>/read.ann`). Both blind (no truth, no other reading).
- **The Codex quota (critical for 3.1.2 and 3.1.5)**: the account is `plus`. At 21:37 the 5 h window hit its limit ("You've hit your usage
  limit ... try again at Dec 8th, 2026 2:22 AM"; primary 96 %, weekly 2 % -> 16 % in 15 minutes). 31 Astra high readings had been made
  (about 1.0 M input tokens, 0.42 M cached, 31 k output, plus the calls of 3.1.2 on the same account); 102 calls then failed in 4 s each
  (the runner wrote no `read.ann` for them). So **one 5 h window holds about 30 Astra-high crop readings, and a week about 6 windows**.
  The remaining 49 Astra readings run after 02:25 (background job, 2 workers). 3.1.2 was told.
- **First 31 Astra readings against the truths** (anatomy classes, ctx apart; run folder `runs/audit-astra/val/ann/`, anatomy
  `runs/phase3.1/anatomy-audit/`): 19 right, 1 minor only, 11 with 1 or 2 critical differences (to be looked at with the Opus reading):
  figure 2, sign 3 crops, key 3 (one is the ctx key of `beethoven__sonatas_32__p0092__l2__c1-2`: truth `key=0`, Astra `1b`), trino 1,
  number 2. ctx differs in 2 crops (`p0148`, confirmed truth error, section 3; `p0092`).

## 9. The metric by severity (tasks 3.1.1.4 and 3.1.1.5, Sonnet 5.5)

- Code: `aitu_ocr/metrics/compare.py` (column shift as a minor `column` field, `HeadResult.critical` / `.minor` / `.severity`,
  `ItemResult.severity`, `Comparison.grupo_units` = minor grupo differences once per truth unit, `context_clef_differs` /
  `context_key_differs`), `scores.py` (six numbers: `accuracy`, `accuracy (intra-muestra)`, `accuracy (notas)` by the table of section 6;
  `accuracy (strict)`, `accuracy (intra-muestra, strict)`, `accuracy (notas, place)` = the old ones; counts `n_critical`, `n_minor`),
  `diff.py` + `diff_drawing.py` (red `#d00` critical: unmatched heads, critical fields, a wrong figure's stem, missing heads; orange `#e80`
  minor: heads with minor fields or shifted, a unit with only a grupo difference), `lab/bench.py` (six numbers in `metrics.json` and
  `samples.csv`; the report shows the three, the strict ones in a small "estricta" line, each wrong item `[crítico]` / `[menor]`).
  `agree()` (acceptance of a truth) stays strict.
- Choices of the coder, accepted: `gr` against `sm` is critical (adorno against a note in time); a `zzend` orphan is minor; a number on other
  units is critical only when every covered truth head is matched (else the error counts on the head); trinos and numbers on a
  column-shifted head still pair strictly (rare); a differing ctx clef or key makes `accuracy` 0 and does not touch intra or notas.
- Tests: `test_metrics_severity.py` (18, one per row of the table), the 32 mutations keep their strict counts and get a hand-written
  critical expectation (19 of 32 change: 10 become right — tie, 6 grupo/stem variants, bar kind, `tr`/`trzz`, zzend; 6 lose notas — sign,
  sign added, figure, puntillos, `gr/` as normal, `sm` as `gr`; 3 gain intra by the end of the cascade). Whole `ocr/tests`: 777 passed, 72
  skipped. Cross-check with the anatomy classes on try2 and e00c: equal except 6 + 5 crops, all by the ctx rule (anatomy ignores the ctx).

## 10. Every earlier val run measured again (task 3.1.1.7, second half)

From the stored readings, `splits.csv` val (695 samples, 243 crops), runs `<run>-m31` (full table `runs/phase3.1/rescore.md`). The strict
numbers equal the old `metrics.json` for the 13 runs made after the truth fixes of 2026-12-05 (the 7 older ones differ only by those truth
fixes: their readings are byte-equal to their `-w4b` twins).

| Run | new accuracy / intra / notas | strict accuracy / intra / notas (place) |
|---|---|---|
| baseline07-val-w4b | 0.469 / 0.876 / 0.849 | 0.344 / 0.787 / 0.911 |
| e00b, e00c, e00d (any), e04-off | 0.479 / 0.878 / 0.854 | e00c: 0.396 / 0.795 / 0.916 |
| e04-size-val | 0.479 / 0.879 / 0.856 | 0.396 / 0.796 / 0.916 |
| mixed-try2-nohints-val | 0.522 / 0.910 / 0.889 | 0.476 / 0.847 / 0.926 |
| mixed-try2-hints-val | 0.682 / 0.955 / 0.947 | 0.624 / 0.907 / 0.965 |
| mixed-m4-dense-val | 0.688 / 0.951 / 0.939 | 0.624 / 0.902 / 0.974 |
| mixed-m5-judge-val | 0.699 / 0.962 / 0.960 | 0.640 / 0.913 / 0.969 |
| **mixed-m3-medium-val** | **0.711 / 0.967 / 0.966** | 0.655 / 0.917 / 0.974 |

- accuracy goes up 5 to 14 points (the minor-only crops); **notas goes down on every run** (try2 0.965 -> 0.947, e00c 0.916 -> 0.854):
  notas now asks for the sign, the figure, the puntillos and adorno-or-not of each head, as the user's goal says. The goal 0.99 is
  measured on this notas.
- e00b, e00c, e00d and e04 give the same new numbers: bar kinds, ties and sizes (`sm`) are minor. Those rounds of Phase 4 fixed drawing
  details only.

## 11. The keep rule (task 3.1.1.6): final

`lab/experiments/keep_rule.py <before> <after> [--split val]` (paired bootstrap over crops, 2 000 resamples, seed 20261207; output of the
pairs below: `runs/phase3.1/keep-rule.md`). **A change is kept when all of**:
(a) a real gain: notas has at least 95 % of the resamples above 0, or accuracy has at least 95 % above 0;
(b) no real loss: neither notas nor accuracy has its 97.5 % percentile below 0, and the notas change is at least -0.2 points;
(c) no section of 30 or more samples loses more than 2 points of notas, or accuracy by more than 2 samples' worth (2 / its samples);
sections under 30 samples are listed, not used. Cost (tokens, seconds) is reported beside, never in the verdict (plan 2.1: a change that
lowers accuracy to win cost is dropped anyway).

Why: the old rule (no section down more than 0.5 points of intra) dropped m3 for one sample of trinos; the first proposal of plan 2.5
(accuracy with 95 % of resamples above 0) still drops it (91.2 %), while m3's notas gain (+1.9 points) has 99.4 % of the resamples above 0
and intra 99.6 %. With 243 crops, accuracy (one 0/1 per sample) needs about +4 points to pass 95 %; notas (pooled over 5 405 heads) is
both the user's first goal and the stabler measure.

| Pair (val, `-m31`) | notas change, share > 0 | accuracy change, share > 0 | Verdict |
|---|---|---|---|
| try2 -> m3 (Sol medium) | +1.94, 99.4 % | +2.9, 91.2 % | **KEEP** (old rule: dropped) |
| try2 -> m4 (dense hints) | -0.75, 43.2 % | +0.6, 60.8 % | DROP (notas down; grupos -5 samples, -2.3 notas) |
| try2 -> m5 (judge) | +1.32, 98.8 % | +1.7, 85.0 % | KEEP (but below m3 alone) |
| e00c -> try2 | +9.22, 100 % | +20.3, 100 % | KEEP |
| e00b -> e00c (bar kinds) | 0, 0 % | 0, 0 % | DROP (no change under the new metric) |
| e00c -> e04 (size) | +0.13, 85.9 % | 0, 0 % | DROP |

So **the best reader on val today is m3** (GPT-6.2 Sol medium with the e00c hints: 0.711 / 0.967 / 0.966), 1.5x the time per call of try2
(24.4 s, 930 output tokens). Layer 1 is e00c (0.479 / 0.878 / 0.854).

## 12. The ctx line: wrong in the given data and in some truths (task 3.1.1.3, the main cause found so far)

- **Given ctx against truth ctx**: 36 crops (train 16, val 12, dev 6, test 2) have a `crops.jsonl` ctx (given to every reader) different
  from the truth's ctx (the transcriber corrected it against the línea, as its prompt asks). The metric's cross-check showed the effect:
  6 try2 and 5 e00c crops have every note right and still accuracy 0, because the reader copied the given ctx.
- **Image check** (Sonnet 5.5, `runs/phase3.1/ctx-check/result.tsv`, 59 crops: the 36, the later crop of 21 clef-inconsistent pairs,
  p0092, p0148; method: the línea rendered at 24 px per space from compás 1 to the crop, every clef and the armadura zoomed): the truth's
  ctx is right in all 36; both agree and are right in 18; **both are wrong in 5** (`chopin__archive__rondeaus__p0092__l2__c4` U=bass,
  `chopin__archive__piano_concerto_2-pdf__p0027__l5__c4` L=treble, `debussy__full_works__p0374__l4__c4` L=bass,
  `schumman__piano_works_3__p0049__l6__c5` U=bass, `beethoven__sonatas_32__p0092__l2__c1-2` key=1b), plus p0148 (section 3). Orchestrator
  spot check: schumman p0049 z1 (a clave de fa before the bar line of compás 1) and the pair check (the truth of compás 2 of the same
  línea has U=bass) agree.
- **Cause**: the pattern finder of Phase 3 wrote the ctx from the start of the línea and missed clef changes inside it (and miscounted 3
  armaduras: etudes p0095 4#, liszt p0081 6#, rondeaus p0092 l2 c1 0); the transcribers were told to check the clefs against the línea and
  fixed it in 36 crops, but kept it in at least 6. Readers (07, the mixed reader) are given the finder's ctx.
- **Sweep**: every val and dev crop that does not start its línea and was not in the first check (233 crops, `ctx-check/list2-*.tsv`), 4
  Sonnet checkers at once (`result2-*.tsv`). Fix tool `lab/truth_audit/fix_ctx.py` (Sonnet): `crops.jsonl` ctx, truth ctx, the heads of a
  pentagrama whose clef changes renamed by place up to its first `clef` mark, the start `key` mark; log `truth-audit/fixes.jsonl`,
  backups `truth-audit/backup/`.
- **Applied (first round)**: `fix_ctx.py` on `truth-audit/ctx-fix-list1.tsv` (Sonnet; 12 tests in `tests/test_truth_audit_fix_ctx.py`):
  `crops.jsonl` ctx changed for 42 crops; 6 truths changed (5 clef, 30 heads renamed; p0092 key 1b + its start `key 1b` mark; p0148 also
  got its three `~` by hand); validator ok before and after; log `truth-audit/fixes.jsonl`, backups `truth-audit/backup/`.
- **Sweep result** (233 val and dev crops, `result2-*.tsv`): 229 right, **4 wrong in both the given and the truth ctx** (1.7 %), all a clef
  change inside the línea before the crop: `beethoven__piano_compositions_ii__p0071__l5__c4` (val; U=treble, the sure pair conflict of
  section 7), `mozart__sonatas__p0207__l1__c2` (dev; L=treble), `rachmaninoff__piano_concerto_no3__p0030__l4__c6` (dev; L=bass, z1 checked
  by the orchestrator: a clave de fa), `liszt__rhapsodies__p0116__l1__c2` (dev; X=bass,small and L=treble). Applied
  (`ctx-fix-list2.tsv`): 4 ctx, 4 truths, 13 heads renamed. One `sure: no` (debussy p0091 l4 c5-6, 6# blurry; kept).
- **After both rounds**: truth against itself 1.000 on all 4 025 samples (`runs/phase3.1/scratch/truth/all`). Wrong given ctx in all:
  46 crops (of the 292 checked: every val and dev crop that does not start a línea, plus the 59 of the first list); wrong truth ctx: 10
  (val 3: p0148, p0092 l2 c1-2, p0071 l5 c4; dev 3; train 3; test 1: piano_concerto_2 p0027 l5 c4). Train crops not checked: the same cause may hit about 2 % of them (for 3.1.4 and 3.1.5: check the ctx of a
  train crop before trusting its truth for pitch labels; the networks learn places, not names, so head labels are not affected).

## 13. The user on Opus (2026-12-07)

The user: this audit is the last time Opus 5.5 annotates or re-reads dataset crops (too expensive for the subscription). Later subphases
(3.1.4, 3.1.5: dataset growth, audits) use Sonnet and GPT readers; Opus only for a few point checks. In this audit: Opus read batches 1 to 7
(35 crops) on every crop; for the other 45 crops Opus reads only the crops where Astra (after the Codex window) disagrees critically with
the truth.

## 14. A metric defect found by the audit: a head with two stems (fixed)

- A head in two grupos is written once plus `=` for its second stem; the two stems may come in either order (format 5.4). The metric took
  the figure from the first unit only, so the same music written in the other order counted as a critical `figure` error
  (`beethoven__piano-compositions-i__p0164__l5__c4`, `debussy__full_works__p0168__l1__c2`, both readers against the truth). Strict
  numbers had the same defect.
- Fix (`compare.py`, Sonnet): each head carries the list of (figure, puntillos) of all its stems. Severity view: a key is struck once and
  held for its LONGEST stem, so a different longest length (1/figure x (2 - 1/2^puntillos)) is critical (`figure` / `puntillos`); an equal
  longest length with another set of stems (a shorter stem lost, added or changed) is minor `stems`; an order swap is nothing. Strict view:
  the per-field multiset. A first version (any stem difference critical) made about 30 heads per mixed run critical; refused, as it is not
  what is played. Tests: 794 passed.
- **Numbers on one frozen truth** (`runs/phase3.1/truth-snapshot-m31/` = the truths after the ctx fixes of section 12 and p0353, before
  the content fixes of the audit; v1 = first unit, v3 = final rule): try2 0.681 / 0.958 / 0.951 -> 0.681 / 0.955 / 0.948; m3 0.704 /
  0.964 / 0.961 -> 0.707 / 0.963 / 0.959; m5 0.696 / 0.965 / 0.965 -> 0.699 / 0.963 / 0.962; e00c 0.478 / 0.879 / 0.854 -> 0.484 / 0.880 /
  0.855. `-m31` runs, `rescore.md` and `keep-rule.md` now use this snapshot.
- **Keep rule on the snapshot**: try2 -> m3 **DROP** (notas +1.09, 87.8 % of resamples above 0; accuracy 89.5 %); try2 -> m5 KEEP (notas
  +1.42, 99.4 %); try2 -> m4 DROP; e00c -> try2 KEEP; e00b -> e00c and e00c -> e04 DROP. **m3's lead over try2 shrank from +1.94 to +1.1
  notas points mostly by the truth fixes** (the metric versions move it by 0.1): part of the "gain" of m3 was agreement with wrong truths
  or the fixed crops. The final verdicts are measured again on the final truths at the end of 3.1.1.

## 15. The audit so far (2026-12-07 23:45) and what is left

- Read by both readers: 35 crops (Opus batches 1-7; Astra 31 of them). Decisions in `truth-audit/decisions.jsonl`. **Truths wrong: 11**
  (ctx clef p0148, ctx key p0092, staff names p0353, trino p0023, signs p0357, p0066, p0195, courtesy key p0091, p0034, number p0114, and
  the sweep's p0071 c4), **all fixed** (ctx/names by `fix_ctx.py`, content by `edit_line`, script `truth-audit/content_fixes_1.py`; log
  `fixes.jsonl`; validator ok). Truth right where one reader differs: p0092 puntillos, p0117 (user's number rule, with a comment), p0168
  (B3 one stem: Opus alone, unsure). Metric defects: the `=` order (fixed, section 14).
- Left: Astra reads the other 49 crops of `audit80.txt` and 20 random crops of the 163 val crops not in it (`anatomy/audit-fill20.txt`),
  through `codex_vision.call` after 3.1.2's trials (the 5 h window holds about 30 Astra readings with the old client context); Opus reads
  only crops where Astra disagrees critically with the truth (the user, section 13). Then: the share of wrong truths (two strata: try2
  critical 76, the other 167 sampled), the final rescore on the final truths, the color check 3.1.1.8.
- For 3.1.3 (format): (a) a courtesy armadura at the end of a línea (also when the segmenter makes it a compás of its own) is not written;
  (b) the user's round-3 rule "a number over a rest and two grupos (not one grupo) is not written" is not in section 6 of the format;
  (c) three pentagramas: U, L, X strictly top to bottom (the p0353 truth swapped L and X).
- For 3.1.4/3.1.5 (train truths not checked): `rachmaninoff__piano_concerto_no3__p0003__l6__c1` (ctx U=treble, segmenter start clef bass);
  given ctx wrong in about 2 % of crops that do not start a línea.

## 16. The user's priorities for the severity (2026-12-08 00:00, replaces rows of section 6)

The user, after reviewing the directed page: "no debemos ser tan picky". Order: (1) the notes (heads: pentagrama and place), (2) the
value of the figures (and the grupo that gives it; the fill of a head inside a grupo does not matter), (3) the alteraciones, (4) the
claves, (5) the lines of the score (bar lines). Not errors: small against normal heads ("hay partituras que se confunden"), the length of
an octava line, head fill. Applied (orchestrator's reading):

| Difference | Before | Now |
|---|---|---|
| `gr`/`gr/` against normal or `sm` (adorno) | critical | **minor** |
| octava line: start or end moved | critical | **minor** (missing, extra or another kind stay critical: the pitch) |
| trino (missing, extra, sign, kind, zzend) | critical / minor | **minor** (not in the user's list) |
| tuplet number (missing, extra, other n, other units) | critical | **minor** (the figure value is in `figure`; numbers are often fingering) |
| a hollow unit with no grupo (figure 1 or 2) against the same heads in a grupo of 3 or more beams (a tremolo printed ambiguously) | critical `figure` | **minor** `tremolo` |
| heads missing or extra, `figure`, `puntillos`, `sign`, clef, armadura, bar missing/extra/moved, ctx | critical | critical (unchanged) |

The user reviewed by hand: the 60 crops of `auditoria-3-1` (45 try2-critical + 15 random, all "bien"), then 7 of the 41 crops of the
directed page `auditoria-3-1-dirigida` (all "bien": the differences were details of this table); the user stopped there ("estas muestras ya
las he anotado yo"). Page bug fixed on the way: earlier "bien" verdicts of Phase 3 showed as this round's (`fresh_group`, csv rows with a
full time); calibration: the user's Phase 3 review had passed 7 of the 11 wrong truths found by two readers (signs, ctx, trino, number,
courtesy key).

## 17. The truth audit: result (tasks 3.1.1.2 and 3.1.1.3)

- **Val truths fixed: 11 crops** (4.5 % of 243): ctx clef p0148, p0071 c4; ctx key p0092; staff names p0353; signs p0357, p0066, p0195;
  courtesy key p0091, p0034; trino p0023; tuplet number p0114 (`truth-audit/decisions.jsonl`, `fixes.jsonl`). Plus dev 3, train 3, test
  1 ctx fixes (section 12) and 42 given ctx lines in `crops.jsonl`.
- **Share of wrong truths, two strata** (95 % Wilson intervals):
  - try2-critical stratum (76 crops): 35 read by two blind readers (Opus 5.5 + GPT-6.2 Astra high), **10 wrong (29 %, 16-45 %)**; under the
    section-16 severity **8 critical (23 %, 12-39 %)**. The other 45: the user's look (all "bien" on the 60-crop page; 7 of the 41 directed
    crops "bien"), which the calibration shows to miss signs and ctx (section 16): so about 23 % x 45 ~ **10 crops may still hold a
    critical truth error**, most likely a sign. Open doubts (sign questions left on the directed page, not looked at): 5 crops,
    `rachmaninoff__piano_concerto_no3__p0018__l3__c1` (4), `rachmaninoff__piano_concerto_no3__p0026__l5__c2` (6),
    `liszt__rhapsodies_ii__p0057__l1__c1-2` (2), `liszt__rhapsodies__p0078__l2__c1`, `mozart__klavierstucke__p0023__l4__c2`.
  - the other 167 crops: 15 random by the user, 0 wrong (0-20 %).
  - ctx clefs and keys: checked on every val and dev crop that does not start a línea, and on every compás-1 crop against the segmenter's
    start clefs (sections 12 and 15): fixed where wrong.
- **By kind** (the 11): signs 3, ctx 3, staff names 1, courtesy key 2, trino 1, tuplet number 1.
- **Causes**: (1) the finder's ctx missed clef changes inside the línea, and both Sonnet readings kept it (checked everywhere now);
  (2) sign misreadings (tall single sostenidos read as two, becuadro read as bemol, a missed sostenido on a blurred ff chord);
  (3) format edges the readers do not know (courtesy armadura at the end of a línea; the user's number rule; staff order of three
  pentagramas): for 3.1.3. Train crops of the same kinds for 3.1.4/3.1.5: the ctx of every train crop that does not start a línea is not
  checked (expect about 2 %); `rachmaninoff__piano_concerto_no3__p0003__l6__c1`.
- **Effect on the reader comparison**: m3's lead over try2 fell from +1.94 to +0.41 notas points with the fixes and the new severity;
  try2 itself: 14 crops are lost only by the ctx line, because try2 read them with the old given ctx (now fixed in `crops.jsonl`): a
  new run gets them back.

## 18. Final numbers of 3.1.1 (val, 243 crops, 695 samples; current truths; `-m31` runs; `runs/phase3.1/rescore.md`)

| Reader | accuracy / intra / notas (by severity) | strict accuracy / intra / notas (place) |
|---|---|---|
| baseline07 (`baseline07-val-w4b`) | 0.537 / 0.899 / 0.876 | 0.351 / 0.788 / 0.911 |
| e00c (= e00b, e00d, e04: layer 1) | 0.550 / 0.902 / 0.881 | 0.403 / 0.796 / 0.916 |
| GPT-6.2 Sol, no hints | 0.565 / 0.912 / 0.883 | 0.478 / 0.844 / 0.921 |
| try2 (Sol low + e00c hints) | 0.737 / 0.968 / 0.961 | 0.630 / 0.910 / 0.969 |
| m4 (dense hints) | 0.753 / 0.958 / 0.940 | 0.630 / 0.900 / 0.969 |
| m5 (two readings + judge) | 0.764 / 0.973 / 0.969 | 0.655 / 0.917 / 0.974 |
| m3 (Sol medium) | 0.765 / 0.972 / 0.965 | 0.658 / 0.916 / 0.969 |

Keep rule (section 11) on these: try2 -> m3 DROP (notas +0.41, 73.5 %); try2 -> m5 **KEEP** (notas +0.77, 98.5 %; accuracy 93.2 %);
try2 -> m4 DROP; e00c -> try2 KEEP; bar kinds and size (e00b -> e00c, e00c -> e04) change nothing. **The reference for 3.1.3 and 3.1.5:
try2 (cheapest kept reader) and m5 (best kept, two readings and a judge: about 2.3x the calls).** Critical rows left in try2 (69 crops):
extra heads 111 (34 crops), figure 50 (15), missing heads 50 (12), sign 24 (13), ctx 16 (old given ctx), clef missing 10 (5), key 7, bar 5.
**notas 0.961: the gap to 0.99 is mostly extra and missing heads and figures**, then signs.

## 19. Check of the diff colors (task 3.1.1.8; Sonnet 5.5 with no memory instead of Opus, the user's cost rule)

`runs/phase3.1/color-check/result.md` (16 val crops of try2: 10 at random, seed 20261208, 9 with a critical difference, + 6 with minor
marks; drawings rendered with headless Chrome: PyMuPDF drops the colors of `<use>`). Red 29: right 12, wrong color 0, truth wrong 1
(debussy p0117 `nB2`: both audit readers agreed with the truth: kept), not critical by section 16 but red: 10 (figure differences of
notas de adorno: **fixed: a figure or puntillos difference between two `gr` units is minor `adorno-figure`**), unclear 6 (ctx clef moves
a head; a doubled `=` head). Orange 14: right 9, wrong 0, unclear 5 (grupo stems orange when only a neighbour head shifted).
**Known limit, kept**: the drawing colors heads, stems and beams only; critical mark items (clef, armadura, bar line, ctx) are not
drawn, they are listed in words as `[crítico]` in the report under the drawing (as decided in Phase 2). A unison extra head is hidden
under its twin in the drawing.

## 20. The user's ideas on cost (2026-12-08), for 3.1.3 and 3.1.5

- Read each línea in order (líneas of a page in parallel): the first crop gets the clefs and armadura of the línea start (segmenter), each
  next crop gets the ctx in force as one text line from the previous crop's reading (clef and armadura changes carried); no línea image
  and no context image: one image per call. The head size of the línea goes as text (layer 1 measures it, `_size.py`). Risk: a misread
  change propagates; check it against layer 1.
- Images: black and white does not lower the price (billed by pixel size); SVG is not an image input and as text costs far more. What
  lowers it: fewer pixels (the lowest staff space where heads stay legible), tight margins.
- Estimate for 10 pages (about 170 crops) with try2 at the API list price of GPT-6.2 Sol ($2 / M input, $0.10 cached, $10 output; 
  third-party price pages, 2026-12-08): today about $2.7; one image + ctx as text about $2.2; smaller image about $2.0; edit form for the
  output (3.1.3) about $1.4; skipping sure crops (3.1.5, 40 % assumed) about $0.85; Batch API -50 % about $0.45. m5 is about 2.2x try2.

## 21. Final numbers of 3.1.1 (supersede section 18; after the `adorno-figure` rule)

Val, 243 crops, 695 samples, current truths, metric of sections 6 + 16 + 19 (`aitu_ocr/metrics`, 798 tests passed), runs `<run>-m31`
(`runs/phase3.1/rescore.md`), keep rule section 11 (`runs/phase3.1/keep-rule.md`):

| Reader | accuracy / intra / notas | strict (unchanged) |
|---|---|---|
| baseline07 | 0.545 / 0.905 / 0.879 | 0.351 / 0.788 / 0.911 |
| e00c (layer 1; = e00b, e00d, e04) | 0.560 / 0.908 / 0.885 | 0.403 / 0.796 / 0.916 |
| Sol, no hints | 0.577 / 0.915 / 0.885 | 0.478 / 0.844 / 0.921 |
| **try2** (Sol low + e00c hints) | **0.757 / 0.972 / 0.964** | 0.630 / 0.910 / 0.969 |
| m4 | 0.776 / 0.962 / 0.944 | 0.630 / 0.900 / 0.969 |
| m3 (Sol medium) | 0.787 / 0.975 / 0.967 | 0.658 / 0.916 / 0.969 |
| **m5** (two readings + judge) | **0.790 / 0.977 / 0.971** | 0.655 / 0.917 / 0.974 |

Keep: try2 -> m5 KEEP (notas +0.73, 97.2 %; accuracy 96.1 %); try2 -> m3 DROP (notas +0.33, 70.2 %); try2 -> m4 DROP; e00c -> try2
KEEP (+7.9 notas). Note for 3.1.3/3.1.5: 3.1.2's dev trial v6 (Sol low + the OCR's geometry as text, `lab/llm/geom.py`) reached notas
0.997 on 20 dev crops (36 -> 6 critical errors): the first candidate to bring to val.

## 1b. State at the end (2026-12-08)

All tasks 3.1.1.1 to 3.1.1.8 done. Commit on `feat/ocr-best`. Next: 3.1.3 and 3.1.4 (both ready, may run at the same time).
