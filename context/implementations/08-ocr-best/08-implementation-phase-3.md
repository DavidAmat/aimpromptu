# 08. Phase 3: The dataset (implementation notes)

Only AI agents read this file. Plan: [`08-plan.md`](08-plan.md), section 6. Gates: [`08-handoffs.md`](08-handoffs.md). Orchestrator: Opus 5.5
(session `Fase 3`), started 2026-11-30 00:20, early start (Phases 1 and 2 run at the same time).

## 1. State

| Task | State | Who |
|---|---|---|
| ontology | version 1 written (orchestrator): 16 sections, 100 subsections, 23 rare | orchestrator |
| 3.1 prompts | done (ticked) | Opus 5.5 |
| 3.2 DeepSeek / Grok on images | done (ticked): not used | Sonnet 5.5 |
| 3.3 pilot | done (ticked): finder Sonnet; Sonnet high + Opus high readings, Opus judge, Opus check | workflows |
| 3.4 selection | done (ticked): 2 625 líneas | Sonnet 5.5, orchestrator |
| 3.5 / 3.6 | done (ticked): Sonnet only (the user's choice); 1 533 crops, 3 807 accepted samples; 30 subsections short (synthetic) | workflows |
| 3.7 splits, baseline | done (2026-12-05): `splits.csv` frozen and stable (`lab/make_splits.py`); baseline07 on val with every final truth: 0.329 / 0.786 / 0.910 (695 samples) | orchestrator |
| 3.8 review page | done (2026-12-05): the user reviewed rounds 1 to 3 and the `relabel` group; every mark fixed (section 8) | Sonnet 5.5, Opus 5.5 |
| **Phase 3** | **done (2026-12-05)**; W4b ready | orchestrator |
| dataset tool | `lab/samples.py` done | Sonnet 5.5 |

Wake-ups that Phase 3 gives (`08-handoffs.md` section 2b): **W4a** to `Fase 4` when G1 is ready and 3.3 is done; **W4b** when 3.7 is done and
the user gave their word on the review page.

## 2. Decisions

1. **Ontology version 1** (`aitu-backend/ocr/dataset/ontology.yaml`). Phase 2's version 0 was not valid YAML (a definition started with a quote).
   Version 1: `sections.<section>.<slug>: {def, rare?}`, `min_samples {normal 40, rare 10, test 5}`, `aliases`. Ten slugs renamed to the words
   the 23 examples of Phase 2 already use (they are the words of plan section 2.5): `tamano-normal-frente-a-pequeno`, `ambos`,
   `con-notas-de-adorno-antes-o-despues`, `nota-de-adorno-suelta` (tachada and sin tachar joined), `nota-en-grupo-superior-e-inferior`,
   `palos-arriba-y-abajo-en-el-mismo-grupo`, `linea-gruesa-corta-de-una-nota`. Alias `densidad/arpegio-y-alteraciones` ->
   `densidad/mucha-notacion-antes-de-una-nota`. 23 rare subsections (the cases one print in ten may hold: clef inside a grupo, doble bemol,
   15ma, ossia, three pentagramas, armadura changes, ...). Size: 77 x 40 + 23 x 10 = about 3 300 samples.
2. **Dataset layout** = the layout that `aitu_ocr.dataset.load` and `lab/bench.py` already read, so the runner works on it unchanged:
   `aitu-backend/ocr/dataset/samples/` with `crops.jsonl`, `samples.jsonl`, `ann/<crop>.ann` (the accepted ground truth), `splits.csv` (task
   3.7). Images in `/mnt/ssd2/aimpromptu/ocr/crops/dataset/`.
   - crop id: `<pdf_id>__p<NNNN>__l<L>__c<A>` or `__c<A>-<B>` (pack of compases) or `__lall` (whole línea).
   - crop row: the fields of the loader (`id, pdf` (= pdf_id), `page, dpi, box, linea_box` (px of the render at `dpi`), `linea, compases, ctx,
     image, linea_image`) plus `pdf_id, seg_version, box_pt` (PDF points), `px_per_space, synthetic` (bool).
   - sample row: `id` (= `<crop>#<subsection>`), `crop, section, subsection, shows` plus `status` (`proposed`, `accepted`, `rejected`),
     `proposed_by`, `gt` (how it was accepted: `agree <model>`, `decided <model>`).
   - The work of the acceptance (each transcription, decision, render check, audit) is text in `dataset/samples/work/<crop>/`.

3. **Pilot design (task 3.3)**, the orchestrator:
   - Pilot líneas from the trial pick of the check pages, never from the test PDFs (proposal of the test PDFs first).
   - Pattern finder: 20 líneas × Haiku 5.5, Sonnet 5.5, Opus 5.5. An Opus 5.5 verifier answers per proposal "is this subsection visible in
     these compases: yes / no" (one item per question, Phase 1's lesson). Precision per model = yes / proposals; recall = its yes / the union
     of yes. The finder = the cheapest with precision ≥ 0.9 (recall matters less: there are thousands of líneas).
   - Transcriber: 60 crops from verified proposals, about 4 per section. Truth per crop: two Opus 5.5 readings (high effort) + an Opus 5.5
     judge with zoom up to 8x; the orchestrator looks at the 10 hardest. Candidates: Haiku 5.5 and Sonnet 5.5 at effort low and high (the
     plan allows the effort of transcribers to be set). Score with `gold.py score` (the three metrics by section).
   - Phase 2's blind Sonnet and Haiku readings of the 23 examples are added to the table as early data.

4. **Test PDFs** (`aitu-backend/ocr/dataset/test-pdfs.csv`, decided 01:25 from the Sonnet proposal in `dataset/splits-draft/`): 14 groups,
   26 PDFs (9.6 % of 271), **1 067 unique music pages (16.2 % of 6 575)**, all 8 composers with 2 or more groups. The 15 % is measured in
   unique pages: the PDF share is low because 213 Chopin piece PDFs repeat book pages (a group = a book + its piece PDFs). Groups: Op. 2,
   Paderewski impromptus, scherzos and polonaises posth (the Paderewski family stays in train with 15 volumes), Chopin concerto 2,
   `beethoven__variations`, `brahms__works_1`, `liszt__consolations_liebestraum`, Mozart concertos 7 and 8, `rachmaninoff__piano_concerto_no2`
   (vector), `schubert__swan_songs` (14.3 px, old Peters), `schubert__dances_for_piano`, `schumman__piano_works_1`. Swapped from the main
   proposal: preludes, ballades and `brahms__works_2` hold examples of the format document, which Phase 4 reads. Op. 2 stays in test (plan);
   its example 14 (p. 9) is in the format document, so **no test sample may use the compases of example 14**. Risk: Op. 2 was the main source
   of pentagramas extra in the sampled pages; train keeps Debussy, Mozart sonatas, Liszt rhapsodies II, Schumann vol. 3.
5. **Selection** (`lab/select_lineas.py`, `lab/select_lineas.yaml`): works; `signals --ink` 0.05 s per page (about 6 min for every page with
   2 jobs). Pilot pool: `dataset/selection/lineas-pilot.csv`, 188 líneas, 33 prints, no test PDF (from the 200 unique check pages that exist,
   seg-1). To tune at full size: the `narrow` signal fires on 19 % of líneas (first compás holds the clef).

6. **Review page** (`lab/review/`, Opus 5.5, checked by the orchestrator: 200 on `/`, `run.sh status` running): `http://192.168.0.112:8100/`,
   examples dataset; `run.sh start|stop|status|restart [--dataset name=folder:images]`. Index by section and subsection with counts; cards with
   the crop above the drawing at one staff space, problems of the second pass, "Bien" / "Mal" + note → `dataset/reviews.jsonl` (does not exist
   yet: its first line will be the user's). Redraws when the code of the drawing changes. All 23 examples draw. Not linted (no ruff in the venv).

7. **Prompts (3.1)** in `lab/prompts/` (Opus 5.5): `pattern_finder.md` (about 1 000 words + `ontology-compact.txt`), `transcriber.md`
   (final after G1 and the 01:50 sentences, about 3 250 words: accepted, the rules are needed), `images.py` (`linea` 13 px per staff space,
   `crop` 24 px, `--context`, `--linea-image`, `zoom`, `grid`, `lines`, `extent`), `check_proposals.py`, `README.md` (brief templates).
   Smoke: the final transcriber prompt read example 17 exactly (`agree`). Measured cost: **one Opus transcription of a 30-head compás =
   72 000 to 75 000 subagent tokens, 27 to 30 tool calls, 3.5 min**. Answers to its questions: (a) a línea with no armadura has no `key`
   line (format section 7: a mark only when printed; `ctx key=0`); (b) the ctx line comes from the finder and is checked by the transcribers
   on the context strip (measured in the transcriber pilot); (c) one segmenter version per run: the orchestrator added
   `AITU_SEGMENTS_DIR` to `images.py` (reads a frozen copy of the page JSONs; `check_proposals` uses the same loader). Pilot snapshot:
   `/mnt/ssd2/aimpromptu/ocr/runs/phase3/pilot/segments/` (188 líneas, all seg-2).
8. **Finder pilot** launched 02:40 (workflow): 60 líneas (`/mnt/ssd2/aimpromptu/ocr/runs/phase3/pilot/lineas.tsv`, round robin over 33
   prints, the first 20 from 20 prints); Opus on 60, Sonnet and Haiku on the first 20; one Opus verifier per línea answers yes / no / unsure
   per (compases, subsection), after cutting the crops at 24 px. Outputs `/mnt/ssd2/aimpromptu/ocr/runs/phase3/pilot/finder/`.

9. **DeepSeek V4.1 Flash and Grok 4.7 are not used (task 3.2, Sonnet 5.5).** Through `cursor-agent` the read tool hands them a text
   description of the PNG, not the pixels (their own reasoning says so). Coarse fields right (two pentagramas, a grupo, 1 sostenido); pitches
   and bar line counts wrong in all 4 answered runs; Grok invented "treble clef, three flats" on a crop with no clef. Grok timed out at 420 s
   on 2 of 3. Calls used: DeepSeek 4, Grok 3. Command form in `lab/pilot/cursor-vision.md` (needs `< /dev/null`).

10. **Dataset tool** `lab/samples.py` (Sonnet 5.5; 9 tests pass, run by the orchestrator): `add` (verified proposals → crop and sample
    rows, cuts crop, línea and context images; `--segments` frozen JSONs; idempotent), `accept <crop> <ann> --gt` (validates, ctx check,
    `--fix-ctx`), `reject`, `status [--split]` (per subsection vs minimum, test counts), `wanted` (the WANTED list). Options `--dataset`,
    `--images`. Tried on the pilot in `/mnt/ssd2/aimpromptu/ocr/runs/phase3/samples-test/` (59 crops, 201 samples; the real
    `dataset/samples/` not created yet). dpi of a crop row = round(72 × 24 / staff space in points).

## 3. Numbers

Clock times in this file: only the ones read from git or a file are real; the other sessions' message times were estimates.

### Finder pilot (02:40 to 02:55, 160 agents, 8.06 M subagent tokens, no error)
On the 20 líneas read by every model, an Opus 5.5 verifier per línea (crops at 24 px, zoom):

| Model | Proposals (subsections) | Verified yes | Precision | Recall (of the union of yes) | ctx different from Opus |
|---|---|---|---|---|---|
| Opus 5.5 | 267 | 261 | 0.978 | 0.746 | |
| Sonnet 5.5 | 181 | 166 | 0.917 | 0.474 | 1 of 20 |
| Haiku 5.5 | 122 | 108 | 0.885 | 0.309 | 5 of 20 |

All 60 líneas: 934 claims, 886 yes, 45 no, 3 missing; yes in 76 of the 100 subsections; thin: pentagramas-extra 1, densidad 1, trinos 11,
octavas 13, tresillos 18, manos 16, adorno 23. Caveat: the verifier is Opus too (it may favour the Opus finder). Result file:
`/mnt/ssd2/aimpromptu/ocr/runs/phase3/pilot/finder-result.json`.

**Decision:** the finder at full size is **Sonnet 5.5** (the cheapest with precision ≥ 0.9; recall matters less with thousands of líneas),
with the WANTED list. Haiku is out (precision 0.885, ctx wrong 5 of 20). The 8 % wrong subsection labels are caught later: the
render-and-compare check also answers "does the crop show this subsection". Rare subsections need targeted líneas (selection signals,
WANTED lists), not more random líneas.

### Transcriber pilot
60 crops (`pilot-crops.json`: 224 samples, 75 subsections, every section, 5 packs, 58 líneas), cut at 24 px from the frozen seg-2 JSONs with
the Opus finder's ctx. Per crop: Opus high A and B → Opus high judge (diff, zoom 6-8x, risky items where both agree, ctx) → `truth/`;
candidates Sonnet low, Sonnet high, Opus low (60), Haiku high (first 20). Folder `/mnt/ssd2/aimpromptu/ocr/runs/phase3/pilot/`
(`read/<model-effort>/`, `truth/`, `samples.jsonl`).

**G4 ready**: engine step E4 done, the three limits are gone; any drawing made before 03:50 must be made again (the review page
redraws by itself: its cache key holds the mtimes of the engine). G7 (Phase 2 done) comes after the backend suite and the commit of Phase 2.

**G7 ready (commit at 01:45)**: Phase 2 done, commit 97bbf52 (backend suite 2573 passed, `ocr/tests` 415 passed; the 23 examples equal their
final drawings, checked by 8 Opus checkers). Phase 2 itself changed plan section 2.8 to Opus 5.5 for the vision check. The 07 reader on the
final 23 examples: accuracy 0.263 / intra 0.868 / notas 0.930 (prints it was tuned on). Limits of the second pass and the 07 reader:
`08-implementation-phase-2.md` sections 2c, 2d, 4.

### Transcriber pilot: results (380 agents, 24.65 M subagent tokens, no error)
Judge: 49 of 60 crops with A = B; 56 differences on 11 crops, decided 2 for A, 54 for B, 0 neither; 0 changes where A and B agreed; ctx of
the Opus finder right on 60 of 60. The B preference comes mostly from whole-crop errors of A counted per head (two crops: 25 differences, all
stem sides); the orchestrator checked `mozart__klavierstucke__p0023__l4__c2` enlarged: B (all stems `dn`) is right.

Crops fully right against the truth (by crop, not by sample; `gold.py score` by sample is in `/mnt/ssd2/aimpromptu/ocr/runs/phase3/pilot/`):

| Reading | Fully right crops | Tokens processed per reading (median, cache reads included) |
|---|---|---|
| Opus 5.5 high (reading A; B is biased: the judge took it) | 50 / 60 | 1.40 M |
| Sonnet 5.5 high | 44 / 60 | 1.21 M |
| Opus 5.5 low | 37 / 60 | 0.72 M |
| Sonnet 5.5 low | 32 / 60 | 0.72 M |
| Haiku 5.5 high | 8 / 20 | 2.97 M |
| judge (Opus high) | | 0.98 M |

Pairs (agree / agreed but wrong): Opus high A + B 49 / 0 (by construction); Sonnet high + Opus high A 39 / 0; Sonnet high + Opus low 32 / 0;
Sonnet high + Sonnet low 34 / **4**; Sonnet low + Opus low 26 / 2. By section (crops right, Opus A / Sonnet high): adorno 4/3 of 5,
lineas-adicionales 14/10 of 15, armaduras 13/11 of 16, trinos 4/2 of 4, grupos 20/17 of 25. Sonnet high errors: small size (`gr`) not
marked, `~` left out, grupo counts, missing heads, a bar kind, an armadura count.

**Decision (acceptance at full size, replaces "two readings by the cheapest model" of plan section 2.8, because no model reached 19 of
20):** per crop one **Sonnet 5.5 high** reading + one **Opus 5.5 high** reading (independent; different models make less correlated errors:
0 wrong agreements of 39, against 4 of 34 for two Sonnet readings). Agree → accepted to the check. Disagree (about 35 %) → an Opus 5.5 high
judge decides each difference from the print with zoom 6-8x (the diff list, no reading as a base). Then always the Opus 5.5 render-and-
compare check (plus "does the crop show each subsection"); a flagged crop goes to an Opus fixer. Audits: Opus 5.5, 20 per subsection.
Haiku 5.5 is out (8 of 20). Effort low is out for both models (37 and 32 of 60).

### Batch 1 (before G3)
G3 is open, so production starts on the 200 unique check pages that exist (the user's wish: use the quota before 07:00). Crops keep
`box_pt`, so a later segmenter version does not change them. Signals re-run on the current JSONs (now **seg-3**), `pick --n 400 --tag batch1
--exclude-pdfs test-pdfs.csv` gave 253 líneas (2 per page cap), 207 not in the pilot, 33 prints; frozen in
`/mnt/ssd2/aimpromptu/ocr/runs/phase3/batch1/segments/`. Pilot línea ids are seg-2: a crop may repeat a pilot crop under another línea
number; remove repeats by `box_pt` overlap before accepting. Finders: Sonnet 5.5, WANTED none; the choice of crops to transcribe is made
after, by code, against the quotas.

Finders done (207 agents, 9.9 M subagent tokens, no error): 785 candidate crops. Chosen by code
(`scratchpad/choose.py`: score = sum over its subsections still under their minimum, rare ×3, pack penalty, ≤ 2 crops per línea): **300
crops, 880 samples** added with `lab/samples.py add` (status proposed). Production launched with the workflow
`aitu-backend/ocr/lab/pilot/produce.workflow.js` (args `{B, n, images}`; per crop Sonnet high + Opus high → Haiku `gold.py diff` (agree →
copy Opus reading to truth) → Opus high judge on disagreement → Opus check (draws the pair, compares, answers each subsection) → Opus fixer
when flagged). Then `samples.py accept` per truth and `reject` of subsections answered "no".

### Pilot render check (30 agents, 2.2 M tokens)
60 pilot truths: 50 "same", 10 flagged; the Opus fixer found 0 of 13 differences real (no truth changed). All flags come from four things
the drawing does not show (request to Phase 2 in `08-handoffs.md` section 3). Subsection answers: 1 "no" of 224 (rejected:
`chopin__archive__fantasia-berceuse-barcarolle__p0034__l3__c1#dos-voces`). **The 60 pilot crops are accepted** in `dataset/samples/` (223
samples, gt "pilot: opus-high x2 + opus judge + opus render check"). W4a set ready and `Fase 4` woken. Review page restarted with
both datasets (examples, dataset).

Phase 2 answered the request (ba5f2a0, 02:47): clef change with no note after it, `gr` figures 16 / 4 / 2 now drawn; `gr` inside a grupo
was already drawn at 0.75 size. Left: a clef before a bar line with notes of that hand in the next compás is drawn after the bar line. The
checker prompt of `lab/pilot/produce.workflow.js` now says these (for later batches; batch 1 runs with the old text but draws fresh).
`--ocr baseline07` now finds the PDFs of `dataset/samples` by `pdf_id` (for task 3.7).

**Truth fixed, found by Phase 4:** `liszt__dances_for_piano_i__p0006__l4__c1`: `#E4 ... F4:2.` → `E4 ... #F4:2.` (the hole of the
sostenido at y 210 = Fa space; the Mi line is at 222; courtesy sostenido on the hollow Fa; the music reads Mi, Re#, Do## chromatic).
Two Opus readings, the judge and the check had all taken the musical reading. Added to `transcriber.md` step 4: a sign belongs to the head at
the height of its centre (measured), even against the musical sense; before a second it often stands left of both heads. Phase 4 also
reports: the 07 baseline on the 60 pilot crops = accuracy 0.464 / intra 0.874 / notas 0.968; its adapter loses heads on 3 crops (cut by
the reader's own bar lines); a page costs 45 to 95 s on 4 CPU threads (count it for 3.7).

### Full size (G3 ready at about 03:45: seg-5 on every page, 44 747 líneas, 37 906 on unique pages; `suspect-pages.csv` = 19 pages to leave out)
Plan of the orchestrator: (1) `signals --ink` on every unique page; (2) **round A**: about 1 200 líneas of the train/val PDFs (not the
suspect pages, not the líneas already used), Sonnet finders with WANTED = `samples.py wanted`, crops chosen by `choose.py` against the
quotas, the production workflow; (3) **test round**: about 300 líneas of the test PDFs (`pick --only-pdfs test-pdfs.csv`), WANTED =
`wanted --split test`, aim 5 to 8 samples per subsection (about 500 samples, near 15 % of the dataset); never the compases of example 14
(Op. 2 p. 9); (4) **round B**: líneas aimed by signals and by the seg-5 fields (`key`, `clefs`, extra pentagramas) at the rare
subsections still missing; then synthetic samples (train only) for cases the PDFs do not hold. Each round gets its own frozen segments
folder. seg-5 líneas carry `key`, `clefs`, `time_sig`: a second source for the ctx line.

Done: `signals --ink` on every unique page (6 867 pages, 37 906 líneas, 313 s with 3 jobs). `pick --n 1500 --tag roundA --exclude-pdfs`
and `pick --n 400 --tag test --only-pdfs`, then (orchestrator) dropped the pages used by the pilot and batch 1, the suspect pages and Op. 2
p. 9, and kept a seeded random sample (the pick lists líneas print by print; a head cut would drop prints): **round A 1 200 líneas (33 of 33
prints, 42 PDFs), test 300 líneas (14 of 14 prints)**, frozen seg-5 in `runs/phase3/{roundA,test}/segments/`. Images by
`runs/phase3/mk_lineas.sh <round>` (3 in parallel). WANTED files `runs/phase3/{roundA,test}/wanted.txt` (97 and 100 subsections). Finders
launched (one workflow, 1 500 Sonnet agents, test first). So far 1 767 líneas selected (pilot 60, batch 1 207, round A 1 200, test 300);
round B brings the total near 3 000.

**G8 ready**: Phase 1 done (commit 3ca8e1d). seg-5 context fields on 1 097 líneas of round-c: clefs 98 %, key 92-96 %, time signature
99 %, zone end 97-98 %: `key` is a hint only. Sonnet agrees with Opus on 96-99 % of narrow per-crop forced answers (but finds only 70 % of
Opus's errors on whole-page checks). Every dependency of Phase 3 is now ready; task 3.7 (splits) runs when the samples exist.

### The weekly limit, and the user's instruction after the reset
Both workflows stopped: the Claude weekly limit was reached (reset at 07:00), and a workflow can start at most 1 000 agents (the finder
run of 1 500 items and the batch 1 run of 300 × 5 hit that cap). State then: batch 1 had both readings for 300 crops, 213 truths, 37 checks;
the finders had done 205 of the 300 test líneas, 0 of round A.

Batch 1 numbers (Sonnet high + Opus high): agree 200 of 297 (67 %); the first 12 judges decided 122 differences: **54 for Sonnet, 68 for
Opus** (Sonnet reads almost as well as Opus); checks 34 "same" of 37; subsections "no" 8 of 168 (4.8 %). Median tokens per agent without
cache reads: Sonnet reading 141 k, Opus reading 118 k, Opus check 63 k, Opus judge 37 k, Haiku diff 28 k.

**The user (after the reset): no hard parallel fan-outs of Opus 5.5; prefer Sonnet 5.5, Haiku 5.5, DeepSeek.** DeepSeek cannot see images
through `cursor-agent` (task 3.2), so it gets only text work. **Decision:** from batch 2, two Sonnet high readings per crop (no Opus reading);
the agreement is computed by a script (`runs/phase3/agree.py <B> <readA> <readB> [journal]`, no Haiku agent); Opus only for the judge of
disagreements and the render check; Sonnet check for batch 1 crops where Sonnet and Opus agreed; a worker pool of 6 crops at once
(`lab/pilot/finish.workflow.js`, args `{B, images, ra, rb, judge, check, agreedChecker, judgedChecker, pool}`); every workflow under 1 000
agents. Batch 1 finish launched: 84 judges + Opus checks, 179 Sonnet checks. A memory of the project (another session) reads the
user's instruction as "at most one or two Opus subagents at a time": the first launch (one pool of 6) was stopped before any result and
relaunched with two pools (`opusPool` 2 for judged crops, `pool` 5 for Sonnet-checked crops).

**Test round**: the last 95 test finders done (Sonnet, pool 5). `runs/phase3/choose.py <B> <N> sonnet test` (test minimum 5, counted on
test-PDF samples only): **131 test crops, 451 samples**; 40 subsections still under 5 in test (the 14 test groups may not hold them; to
check after acceptance). 18 crops from Op. 2, none from p. 9. Readings: `lab/pilot/read.workflow.js` (two Sonnet high readings
`sonnet-a`, `sonnet-b`, pool 5), then `agree.py`, then `finish.workflow.js`. **Checks for two agreed Sonnet readings:** a Sonnet check
on every agreed crop, plus an Opus check on 1 crop in 4 of them to measure how many errors two agreed Sonnet readings and a Sonnet check
let through; judged crops get the Opus check. Scripts: `runs/phase3/{agree,choose,mk_todo}.py`, `mk_lineas.sh`.

### Sonnet only (the user, 2026-11-30, after the cost estimate)
The user chose: **every step on Sonnet 5.5, several crops per call, more agents at once; the user reviews the dataset and marks wrong
samples, and only those go to Opus 5.5.** The user accepts more errors (estimate 3-4 % of crops, more with grouped calls) to stay well
under 85 % of the weekly quota. Estimate given to the user (API-equivalent, measured medians of batch 1, Opus 5.5 $4/$20, Sonnet 5.5
$2/$10 per M): Opus reading $1.19, Sonnet reading $0.64, Opus judge ~$1.0, Opus check $0.69, Sonnet check $0.18 per call; per crop about
$2.65 (Sonnet ×2 + Opus judge/check) against $2.15 (all Sonnet); weekly limit of the plan between $1 100 and $3 900 API-equivalent (two
public estimates), so the rest of the dataset ≈ 45-65 % of a week on the high estimate. The user will read `/usage` to calibrate.

Workflow `lab/pilot/sonnet.workflow.js` (args `{jobs: [{mode: find|read|judge|check, B, ks or n, group, labels, ra, rb}], images,
pool}`): one agent handles a group (find 6 líneas, read 4 crops, judge 3, check 4); the check agent also corrects the truth when it
confirms a difference (verdict same / fixed / different) and answers each subsection. Pool 14. Run 1: the 59 batch 1 judges left (Sonnet,
readings opus-high and sonnet-high), the 59 test crops missing their readings, the 1 200 round A finders. The two earlier workflows
(Opus pool, single-crop readings) were stopped.

Accepted with `runs/phase3/accept_batch.py <B> <gt> <journals>` (accepts crops with a truth and a check result; rejects subsections
answered "no"): batch 1 241 crops; 51 samples rejected (subsection not shown). **Dataset now: 915 accepted samples, 588 proposed, 491 crops
(131 test); 90 subsections below their minimum; 40 below the test minimum of 5.**

Run 1 done (250 agents, 18.4 M subagent tokens, 53 min, no error): batch 1 has 300 of 300 truths; test 131 crops with both readings; round
A 1 200 finder files. Test: two Sonnet readings agree on 85 of 131 (65 %, the same as Sonnet + Opus). Round A: `choose.py roundA 1000
sonnet nontest` from 3 953 candidates: **762 crops, 1 689 samples** (760 rows in `todo.txt`); 46 subsections still under their minimum
after it (rare cases: round B). Run 2 launched (~430 agents): test judges 46, checks of batch 1 judged crops 59 and of test agreed crops
85, round A readings 760 × 2.

Run 2 done (433 agents, 61.9 M subagent tokens, 4 h 45 min, no error; the round A readings, ~6 per minute with pool 14, took most of
it). Sonnet check-and-fix verdicts: batch 1 58 same, 1 fixed; test 84 same, 1 fixed (Sonnet changes little: it missed 1 planted error in 4
in Phase 2's pilot; the user's review is the net). Batch 1 accepted in full (300 crops; 13 more samples rejected). Round A: the two
readings agree on **533 of 760 (70 %)**, 227 to the judge. Run 3 launched at 16:31 (~280 agents, pool 14): round A judges 227 (3 per agent),
test checks of the 46 judged crops, round A checks of the 533 agreed crops, then of the 227 judged ones (last in the queue, after their judges).

**Subsections derived from the truth (decision 11).** Round A's finders found the short subsections rarely (0 to 31 in 1 200 líneas), but
many of them are plain facts of the annotation. `runs/phase3/derive.py <truth.ann>...` lists, per crop, the subsections the truth proves:
redondas, negras out of a grupo, semicorcheas sueltas, `=` (nota en grupo superior e inferior), grupo entre las dos manos, palos arriba y abajo
in one pentagrama, a grupo across a bar line, sub-grupos (two stems joined by fewer líneas gruesas than both figures have), small notes
between two stems of a grupo, small blancas, small signs, `sm`, runs of more than 8 small notes, small and normal heads in one compás,
8vb, 15ma, a sign that lasts in the compás, `~` on a head with a sign, trinos zz / in a grupo / with a sign, ledger lines towards the other
pentagrama, crossing hands (an L head above a U head in one column). New command `samples.py tag <derived.jsonl> --only ... --cap N`
(test in `test_samples_tool.py`): samples of existing crops, accepted at once when the crop has its ann. Applied on the 300 + 60 accepted
crops, only the subsections below their minimum, capped at 15 (rare) and 60 (normal): **313 samples; missing 893 → 700, subsections
below the minimum 44 → 35.** On the round A truths before their check (proposed): 138 more; missing 612, 31 subsections short.

**Round B** (`runs/phase3/pick_roundB.py`, seed 7): new pages only, líneas aimed at the rare cases (35 % with an extra pentagrama, 45 %
dense = ink in the top decile of the print, 20 % narrow compases): **651 líneas (26 prints), test B 204 líneas (11 prints)**, frozen
segments in `runs/phase3/{roundB,testB}/segments/`. Finders (143 agents, 6 líneas each, pool 6, 8.2 M tokens, 34 min, no error), WANTED =
the 32 subsections still short after the derivation (test B: the 40 below 5). `choose.py`: **round B 243 crops, 278 samples (26
subsections still short); test B 40 crops, 44 samples (34 test subsections still short)**: the PDFs hold few of the rare cases; the rest
is for synthetic samples (train only). Readings of round B and test B launched at 17:10 (pool 8, beside run 3).

Run 3 done (279 agents, 25.1 M tokens, 53 min, no error). Check verdicts: round A 742 same, 15 fixed, 3 different (kept, first in the
review); test judged 46 same. Accepted: test 131 crops (53 samples rejected), round A 760 crops (160 rejected). Derived tags again on every
ann (the 15 fixed truths changed none of them) and on the test crops for the test minimum: +103. **Dataset: 1 534 crops (171 test),
3 517 accepted samples; 30 subsections below their minimum, 47 below the test minimum of 5.**

**Splits (task 3.7).** `ocr/lab/make_splits.py` → `dataset/samples/splits.csv`: test = the crops of the test PDFs; the others by page group
(a page and its `same_as` pages, union-find over `inventory/pages.csv`), val when sha1(smallest page key) % 100 < 20, so a crop added later
lands in the split of its page; `held` for a non-test page with the same music as a test page (none today). Now: train 1 102, val 261, test
171 crops. **Baseline07 on val** (`lab.bench --ocr baseline07 --split val --run baseline07-val`, CPU 4 threads, 40.8 s per crop): 208 crops
with a truth, 637 samples: **accuracy 0.327, intra-muestra 0.791, notas 0.920**; 3 unreadable, 8 invalid; 53 val crops of round B skipped
(no truth yet: run again when they are accepted). Report `/mnt/ssd2/aimpromptu/ocr/runs/baseline07-val/val/report.html`.
Run again the same day at 22:39 after round B (same run folder, so the first report is gone): 243 crops, 692 samples, **0.316 / 0.775 /
0.905**. **Final (2026-12-05, `--run baseline07-val-final`, every truth after rounds 2, 3 and the re-reading):** 243 crops measured (4
unreadable, 10 invalid, 18 val crops with every sample rejected and no truth skipped), 695 samples: **accuracy 0.329, intra-muestra 0.786,
notas 0.910**. The loader keeps rejected samples of crops that have a truth (41 in val); on the 654 accepted samples only: 0.326 / 0.788 /
0.909. 10 crops warn that the crop row's `ctx` differs from the truth's (the same 10 as before; the truth holds the clef the crop shows).
Report `http://192.168.0.112:8099/08/runs/baseline07-val-final/val/report.html`. `make_splits.py` again on 2026-12-05: `splits.csv` byte
for byte the same (train 1 102, val 261, test 171); the 2 crops removed by the user keep their rows (every sample rejected, no truth), so
no crop moved.

**Review page (task 3.8).** New page `/compases` (Sonnet subagent; `ocr/tests/test_review_crops.py`, 4 tests): one card per crop with its
subsections, 40 per page; a verdict writes one line per sample of the crop to `reviews.jsonl`; crops of `dataset/samples/review-first.txt`
first, with the reason: 13 "dudas del comprobador", 20 "corregido por el comprobador", 322 "las dos lecturas no coincidían".

Round B and test B: readings 142 agents (27.2 M tokens, 4 h 22 min, pool 8). Agreement: round B 152 of 243 (63 %), test B 31 of 40. Run 4
(106 agents, 10.2 M tokens, 37 min, no error): round B 234 same, 8 fixed, 1 different; test B 39 same, 1 fixed. Accepted 243 + 40 crops
(59 samples rejected); `beethoven__sonatas_32__p0379__l3__c1` rejected as a crop (its ctx has only U, the print has a lower pentagrama: a
segmenter miss). Derived tags +29. `review-first.txt` now 426 crops (12 dudas, 27 corregidos, 387 lecturas distintas).

**Dataset at the end of the Sonnet run: 1 533 crops (171 test), 3 807 accepted samples, 339 rejected; splits train 1 102, val 261, test
171 crops.** Short: 30 subsections, 407 samples (rare cases the PDFs barely hold: dos-notas-fundidas, lineas-poco-visibles,
cabeza-compartida, acorde-mixto-hueco-y-lleno, formas-de-imprenta, tresillos sin número, notas en el pentagrama de la otra...); test: 47
subsections below 5. Total subagent tokens of the Sonnet runs (1 to 4, finders and readings of round B): about 160 M.

**Baseline07 on the full val** (22:35, cache warm, 6.4 s per crop): 243 crops, 692 samples: **accuracy 0.316, intra-muestra 0.775, notas
0.905**; 4 unreadable, 10 invalid (the ctx of the truth differs from the crop row: the runner refuses them), 18 skipped (crops whose
every sample was rejected: no ann). 37 accepted crops have a truth ctx (clef or armadura) that differs from the segmenter's: they head
`review-first.txt` (reason "clave o armadura distinta del segmentador"); after the user's review, `samples.py accept --fix-ctx` on the
ones the user confirms. 107 crops have every sample rejected (the check said the subsection is not shown): they stay in `crops.jsonl`
with no ann; the loader and the runner skip them.

**The user's first review (19:00 to 22:00, 9 crops marked "mal").** Truth errors (5): a bemol that is a becuadro, a chord of 5 heads
that has 3, a semifusa that is a fusa, a passage read a third low, a wrong subsection label (`muchas-lineas-adicionales` on two líneas).
One Opus agent fixed the four truths (`runs/phase3/userfix/`, `--gt "user review + opus fix"`); the label was rejected. Drawing faults (4
crops: fusas whose líneas gruesas cross the heads; a tresillo against corcheas spaced unevenly and too wide; a second-voice head of a chord
drawn away from its column): request to Phase 2 in `08-handoffs.md` section 3; Phase 2 took it (with Phase 5's agreement).

**Cause of the passage read a third low: the staff-lines tool.** `lab.prompts.images lines` took a thick beam one space above the treble
pentagrama for its top line, so every head was read one line low; two Sonnet readings and the Sonnet check all trusted it. Fixes: the tool
now prints `warnings` when a line stands one space beyond the five it found (`transcriber.md` step 2 says to zoom then); a scan of every
accepted crop against the segmenter's lines (`runs/phase3/staff_vs_segmenter.py`: tool top line off by 0.5 to 2.6 spaces) flagged 163
crops; a Sonnet re-check (41 agents, 3.0 M tokens, 12 min) found **6 more crops with a pentagrama read a third off** (fixed, accepted, first in
`review-first.txt` as "alturas corregidas") and 157 right.

### Render-and-compare checkers (Phase 2's pilot)
69 pairs (23 right, 46 with one planted error of 15 kinds), 3 pairs of different crops per agent, zoom tool. Found / flagged for another reason
/ missed of 46: **Opus 5.5 43 / 2 / 1**, Sonnet 5.5 32 / 3 / 11, Haiku 5.5 19 / 5 / 22. Right pairs flagged (of 23): Opus 5 (3 engine faults
fixed in E4, 1 rule of the plain second stem, **1 real error of a ground truth that two Opus readings and a judge had missed**: example 03, a
grupo of 6 that is 2 grupos of 3), Sonnet 4, Haiku 4 (Haiku invents heads from dynamics). Sonnet weak on: removed bar line 1/4, head moved a
third 1/3, stem side 1/3, nota de adorno turned normal 0/3. Cost about 90 000 tokens per agent of 3 pairs (6.5 M for 72 agents).
**Decision: the render-and-compare checker is Opus 5.5, not Sonnet 5.5 as plan section 2.8 says** (Sonnet misses 1 of 4 planted errors).
Its prompt lists what the drawing leaves out on purpose (signs by the app's rule, silencios, ligaduras, hollow heads on a grupo drawn filled,
the gancho of a head on a grupo, a plain second stem); Phase 2's `checkPrompt` is in
`/home/david/.claude/projects/-home-david-Documents-projects-music-aimpromptu/21a3a565-7bc0-4361-ac60-e38a3e792358/workflows/scripts/vision-check-pilot-wf_e8b62b7e-8f4.js`;
files `/mnt/ssd2/aimpromptu/ocr/renders/vision-pilot/`. The same check also answers "does the crop show each subsection of its samples".

Earlier note: Phase 2 ran this pilot on its 23 examples (69 pairs: 23 right, 46 with one planted error; Haiku, Sonnet, Opus as checkers) with
`lab/vision_check_pilot.py` (`plant`, `draw`; works on any dataset folder of our layout). G4 ready with limits (03:00): every field drawn,
pentagrama extra included; until step E4 ends, two voices of one column that differ only by stem side or puntillo are drawn as one chord,
small notes in time keep full-size stems, columns with mixed octavas.

## 4. Open points

- G1 ready (01:05): sections 1-11 final, section 12 equals `dataset/examples/ann/`. The prompts agent was told to make the transcriber final.
  Phase 2 is running blind Sonnet 5.5 and Haiku 5.5 readings of the 23 examples and will send a model table: early pilot data.
- `lab/gold.py` (Phase 2, tested, handed to Phase 3): `page`, `cut`, `check`, `diff`, `score`, `zoom`. Its `page`/`cut` run the segmenter
  fresh, which can be worse than the stored JSON while Phase 1 edits it.
- Phase 1 rewrites the round-a page JSONs (seg-2) now; the frozen seg-1 copies are in `/mnt/ssd2/aimpromptu/ocr/runs/segment-check-a/json/`.
- Drawing (Phase 2, 01:15): `aitu_ocr/drawing.py` `draw()`, `to_png()`, `pair(crop, svg)` (crop above, drawing below at one staff space);
  CLI `python -m aitu_ocr.drawing a.ann --pair CROP.png OUT.png`. G4 still open (engine changes). **For render-and-compare checkers:** the
  drawing writes the sign of every note outside the armadura every time, so signs may differ in count from the print; compare notes, places,
  figures, grupos and marks, never the count of signs.
- **Early pilot data (Phase 2, 01:55)**: blind readings from format sections 1-11, scored on the 38 samples of the 23 examples (all now read
  twice and judged). accuracy / intra / notas: Opus 5.5 0.737 / 0.957 / 0.981 (biased up: the judge saw it); **Sonnet 5.5 0.500 / 0.857 /
  0.991** (heads right as often as Opus; loses on `sm`/`gr` (adorno intra 0.580), counts and stem sides of hard grupos (clef inside a grupo
  0.405, stems up and down 0.722)); **Haiku 5.5 0.026 / 0.121 / 0.197**, 18 of 23 files written: not usable with that prompt. Files:
  `/mnt/ssd2/aimpromptu/ocr/phase2-tmp/blind2/` (`scores/*-sections.json`). Format: 7 sentences added at 01:50 (sections 4, 4.1, 8).
- G5 ready (02:05): the runner's page shows the diff drawing of every sample (`aitu_ocr/diff_drawing.py`). G4 still open: pentagrama extra
  (E3) running, then two voices of one column that differ only by stem side or puntillo (drawn as one chord today), small notes in time
  with full-size stems. Render-and-compare checkers must not flag these until G4.
- Phase 1 calibration: Sonnet and Haiku checkers miss many errors with a whole-page brief; a cheap checker needs one strip or one item per
  question with a forced answer. Use it for the render-and-compare check of 3.6.
- Phase 2 fact: two Opus transcriptions of 8 hard crops agreed fully in 2 of 8 (`accuracy (notas)` 0.83 to 1.00); give transcribers a zoom tool.

## 5. Review round 2 (2026-12-04, orchestrator Opus 5.5, session `aimpromptu-27`)

Prompt: `08-phase3-prompt.md`. Files: `phase-3/review2/` (README = shared brief, one report per group, `prompt-merge.md`), the list of
crops `aitu-backend/ocr/dataset/review2.csv` (crop, group, time, note), work files `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/<group>/`,
merges `.../review2/merge/` (`merge3.py` three-way merge of a group fix with the current truth; `s.sh` runs `lab.samples`). Review page
`http://192.168.0.112:8100/errores` (`?g=<group>`), with badges corregido / sin cambios / quitado and the old annotation as a diff.

- 59 crops marked "mal" (8 already fixed in round 1) + 4 named in the prompt, in 10 groups; one Opus 5.5 agent per group (the user's
  instruction), at most 6 Opus at once; truth agents never ran `accept`/`reject` (race on `samples.jsonl`): the orchestrator merged and
  accepted serially. Engine agents one at a time: render-espaciado, then render-colisiones, then tres-pentagramas (engine part).
- Truths accepted (`gt` "user review 2 ..."): columnas 2, adorno-tamano 10, armaduras 127 (4 marked + 123 found by `detect_keys.py`:
  9.1 % of truths had a wrong armadura, all from the Sonnet finder's ctx, segmenter key right in 3 of 4 disagreements), acordes 6,
  notas-duplicadas 14 (3 + 11 found), numeros 23 (8 fingering read as number/octava + 15 by the user's rule "no `t` tag without
  línea gruesa"), figuras-y-alteraciones 5, tres-pentagramas 5. Removed: 2 crops (`quitar`). Samples rejected where the subsection
  vanished; crops left with no sample were re-tagged from `runs/phase3/derive.py`.
- Engine (printed sheets only unless said): spacing near the print (engine width 0.854 -> 0.918 of the print, within-línea spread
  0.121 -> 0.110), notas de adorno at 0.6 size close to their note, order adorno, sign, note; facing stems 1 space apart; printed signs
  always drawn (`Note.sign_printed`, `C4!` in F1 text), the app rule only adds signs; signs at 0.7 in dense chords and grupos;
  overlap check `aitu_ocr.drawing --overlaps` (all 1 425 crops: 25 strict overlaps -> 2); segundas up-right for every sheet; tests
  1 581 engine + 682 OCR passed.
- Prompt merge: `transcriber.md` 3 369 -> 4 715 words; `find_lines` from rows over 80 % dark (one line off 86 -> 30 of 1 425 crops);
  `KEY HINT` from the segmenter; `check_proposals` key check; `gold check` warnings `number-no-grupo`, `number-count`, `key-start`;
  validator warnings `staff-order`, `grupo-ossia`; `pentagrama_names` U L X top to bottom. Workflows need a `key_hint` field in
  `todo.txt` / `finder-batches.txt` before the next run.
- Risk of the 1 184 crops not reviewed (`review2/risk/summary.md`): 468 flagged, about 107 expected wrong; tier A (p >= 0.5) 99 crops,
  318 samples, about 77 wrong; tier B 23 crops; tier C 346 crops, about 26 wrong. Not re-run yet: waits for the user.
- Kept on purpose: plan rule "a note outside the armadura shows its sign every time" (the user's brief), so the drawing has more signs
  than the print. Open: E3 (a `gr` grupo across U and L at a column with no note of its pentagrama), an ossia printed at normal size,
  a bracket "6" over a negra and a beamed pair.

## 6. Review round 3 (2026-12-04, orchestrator Opus 5.5)

Hand-off: `phase-3/review2/handoff-round3.md`. Files: `phase-3/review3/` (README = round-3 brief over the round-2 one, one report per
group, `prompt-merge.md`, `pilot.md`), work files `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/<group>/`, merges with
`review2/merge/merge3.py` (`acc.log` in `review3/merge/`). The 24 "mal" crops of the user's second pass on `/errores` (verdicts
`time` >= 18:25) are rows of `review2.csv` with groups `r3-<slug>` (titles in `ERRORES_GROUPS`; old copies under
`review3/<group>/before/`, served by `ERRORES_BEFORE_R3`); crops found by detectors were added to the same groups with a note
"(detectado, no marcado por ti)".

- Groups and results (one Opus 5.5 agent each; truth agents in parallel, engine agents one at a time; accepted serially, `gt`
  "user review 3 + opus fix", "user review 3 rule + opus fix ...", "opus fix (round-2 acordes detector)"):
  - `r3-quitar` 2 crops rejected (the user's request).
  - `r3-lectura` 9 truths: corchea read as semicorchea (a staff line on the stem taken for a línea gruesa), a chord's pitches, a
    missing doble sostenido, and the 6 sure chord errors of round 2 (`acordes/list-sure.txt`; 2 with `--fix-ctx`). Liszt p0079
    was a drawing fault (grupos of notas de adorno merged), passed to `r3-adorno-dibujo`.
  - `r3-numeros` 5 truths (rule: a number over figures that are not all the same is not a grupo; also the open "6 over a negra and
    a beamed pair"), 1 sample rejected; `gold check` warning `number-mixed`.
  - `r3-alineacion` 3 truths + engine: near-but-not-aligned notes keep the print's small offset (`_crossed_shifts`), aligned voices
    keep the column with a shorter stem (`Chord.stem_stop`).
  - `r3-adorno-dibujo` engine only: grace runs about half as wide (drawing/print width 1.19 -> 0.99, median), small signs, short
    ledger lines, long stem for a low grace with a gancho, grupo ids of notas de adorno carried by `second_pass/walk.py`.
  - `r3-adorno-dos-manos` 2 truths (`gr` on the small fusas of debussy p0103; becuadros in p0359) + engine: open point E3 solved (a
    grace grupo from the mano izquierda into the mano derecha drawn in order, one línea gruesa).
  - `r3-silencios` 3 truths + **format addition `rest <figure>`** (a column of silencios with no head; drawn as blank space in
    proportion to its length, never as a silencio): parser, validator (`rest-in-grupo`), second pass (`Sheet.rests`, not in F1),
    engine, MEI skip. Metrics: `compare.SCORE_RESTS = False` until the truths are read again (old truths have no `rest`).
  - `r3-lineas-gruesas` engine: `_fit_beam` keeps every línea gruesa off every head box (move, then slant, then thinner); new
    overlap kind `beam-head`: crops with a beam over a head 5 -> 0 (1 423 accepted crops).
  - `r3-pentagrama-extra` 9 truths (`--fix-ctx`: the 6 `staff-order` crops of round 2, an ossia missing `,small`, a cut ossia added,
    a next-línea ossia removed) + engine/second pass: a fourth pentagrama (`Y`, F1 `extra Y=`) is drawn. Open: a línea with five
    pentagramas (liszt rhapsodies_ii p0066) has no name for the fifth.
- Total: 31 truths accepted, 2 crops removed. Every engine change is for printed sheets only: 222 stored audio sheets byte-identical
  after each group; one stored printed sheet (`58e4c6e9`) changed as intended. `--overlaps`: still 1 known crop (beethoven variations
  p0073). Tests at the end: OCR 705 passed, 67 skipped; engine (container) 1 693 passed at the last engine group, `-k sheet` 704 passed
  after all groups. Drawings checked zoomed by the orchestrator: chopin ballade p0010, brahms p0061, polonaise p0082, debussy p0341,
  beethoven p0137, debussy p0415, brahms p0174.
- Prompt: `transcriber.md` 4 715 -> 5 146 words (merge of the groups' rules, +348; then the pilot's 3 fixes: ledger-line stubs, one
  sign one head, pair split white pieces / never add what was not seen). `pattern_finder.md` and the workflows' prompt text follow.
  Workflows: `key_hint` field now written by `runs/phase3/mk_todo.py` and `mk_lineas.sh` (from the segmenter's línea `key`).
- Sonnet pilot (`pilot.md`, page `/piloto`, `review3/pilot/`): 5 unreviewed high-risk crops, 2 Sonnet 5.5 readings each, Opus 5.5
  supervisor: **6 of 10 readings right**; the risk-class rule followed in 9 of 10; the 4 errors are basic slips (ledger line read one
  step off by both readings, one sign given to two heads, a blurred cluster counted twice + an invented puntillo). Current truths: 3 of 5
  right, and their errors never overlapped the readings' errors. Supervisor's estimate per crop, one reading: Sonnet about 35 % on
  tier A, Opus about 20 %. Recommendation: one new Sonnet reading per crop, diffed against the current truth, Opus judge on each
  difference; two Sonnet readings alone are not enough (1 of 3 agreements wrong). The 3 prompt fixes are applied but not re-tested.
- Risk after round 3 (`review3/risk/`, `build_risk.py` adds the round-3 classes): 1 062 unreviewed crops with a truth, 479 flagged,
  about 127 expected wrong. Tier A (p >= 0.5) **142 crops, 407 samples**, about 96 wrong (59 by `r3:silencios-both`: a `rest` line
  missing); tier B 34 crops, 91 samples, about 8; tier C 303 crops, 892 samples, about 23. Not re-run: waits for the user.
- Kept, open: the sign rule "a note outside the armadura shows its sign every time" (debussy p0205 now draws the doble sostenido before
  all 12 later Sols); grace beams that still touch a sign (3 crops); `rest` lines missing in the unreviewed truths (detector 71 crops).

## 7. Night re-reading with the API (2026-12-04/05, orchestrator Opus 5.5)

Hand-off: `phase-3/review3/handoff-relabel.md`. Runner `aitu-backend/ocr/lab/relabel/run.py`; work files, logs and the cost ledger
(`ledger.jsonl`, one line per API request) in `/mnt/ssd2/aimpromptu/ocr/runs/phase3/relabel/`. Scope: the 479 unreviewed crops of
`review3/risk/risk.csv` (tier A 142, B 34, C 303), order A, B, C by `p_wrong` from high to low (`full-crops.txt`).

### 7.1 Design

- **Tool loop**, one conversation per crop. System prompt = `transcriber.md` unchanged (`cache_control`); the first user message
  adds a short adapter (no Read/Bash: tools `run` for `RUN -m lab.prompts.images grid|zoom|lines|extent|size ...` and
  `RUN ocr/lab/gold.py check OUT`, `view`, `write_ann`), the CROP / CONTEXT / LINEA images and CTX (crops.jsonl), KEY HINT (segmenter
  key), FIRST. Paths are placeholders (CROP, WORK/...) checked by the runner; local tools on cores 16-31, at most 5 processes.
- `claude-opus-5-5`, adaptive thinking, streaming, `max_tokens` 64 000, `fallbacks: "default"` (beta `server-side-fallback-2026-07-01`),
  automatic caching of the conversation tail (the system prompt is a cache read from the second request on: 13.4 k tokens).
- After the reading: `gold.py check` (errors sent back once), `gold.py diff <truth> <new>`; `agree` -> the truth is the final file;
  else **one Opus 5.5 judge** (effort `high`, same system prompt and tools): readings `a` (truth) and `b` (new), the numbered diff,
  "decide every difference from the print only, zoom 6 to 8, never by majority; agreed text stays unless a zoom shows beyond doubt
  that both are wrong"; it writes the final `.ann` and one line per difference. Results: `agree`, `kept` (judge final = truth),
  `changed`, `judge-invalid`, `error`. The runner never writes the dataset (`final/<crop>.ann`, `decisions.jsonl`).
- One-request design (zooms made first) not built: the tool loop already costs less than its estimate (0.26 $ against 0.30 $).

### 7.2 Pilot (15 crops: 10 of `risk.csv`, seed 20261204, 7 tier A, 2 B, 1 C; 5 crops the user judged right in round 3, truth unchanged)

| Effort of the reading | Crops done | $ per crop (mean / max) | Reading $ | Judges (mean $) | Time per crop | Tool calls per reading | agree / kept / changed |
|---|---|---|---|---|---|---|---|
| `medium` | 14 | 0.220 / 0.596 | 0.173 | 8 (0.083) | 69 s | 11.6 | 6 / 4 / 4 |
| `high` | 14 | 0.258 / 0.566 | 0.227 | 6 (0.074) | 82 s | 15.0 | 8 / 4 / 2 |

- The 15th crop (rachmaninoff concerto 3 p0028, a known-right crop) failed in both runs: the API account hit its own spend limit
  at 10.23 $ (`You have reached your specified API usage limits`); the user raises it.
- Finals equal between the two efforts on 10 of 14 crops (both changed mozart sonatas p0069: L clef is bass from compás 1, so the
  grupo is C3 E3 bB3 ..., checked by me on the print; both changed chopin mazurkas p0073: three small heads made `gr`).
- Differences, checked by me zoomed: **schubert klavierstucke p0131** (known right): the `medium` reading dropped the nota de adorno
  `D4:16 dn gr` and its judge called it a semicorchea silencio (wrong: a small head, stem down, two flags on the right); `high` read it
  and kept the truth. **beethoven ii p0049**: the `medium` final adds `bar repeat-start` (right, printed); `high` agreed with the old
  truth, which lacks it. debussy p0205: only an `# unsure` comment differs.
- Right finals: `medium` 13 of 14, `high` 13 of 14; but the `medium` error makes a user-approved truth wrong (a lost note), the
  `high` error leaves an old missing mark as it was. Smoke test (schubert sonatas ii p0045, `medium`): the reading wrote 14 wrong stem
  directions, the judge kept the truth.
- **Decision: effort `high`** for the readings (no regression of a right truth; +0.04 $ per crop, about 20 $ on 479 crops).
  Extrapolation: 479 x 0.26 $ = **about 125 $** (+ 10.23 $ of pilot) < 240 $: all tiers fit.
- State at the hand-off (2026-12-05, `phase-3/phase-3-B3-handoff.md`): full job not started (the API account's spend limit; the user
  raises it to 200 $ and moves the orchestrator to Cursor with the API). The 10 risky pilot crops are in `relabel/final/` (pilot
  `high` finals; beethoven ii p0049 the `medium` one). Ledger 10.23 $. Next: confirm that the promotional credits pay, 5-crop test,
  then 469 crops with `--budget 180`.

### 7.3 Billing check (2026-12-05, orchestrator Opus 5.5 in Cursor with the API key)

- Docs: the plan credits (Max / Ultra) of the linked Console organization are spent first by every API key of that organization;
  no payment method is needed; with no card on file the API refuses requests when the credits end (no debt); credit-paid usage
  counts toward the monthly spend limit. The grants expire with no rollover: Max on 2026-12-13, Ultra on 2026-12-26.
- Before: Max 88.92 $, Ultra 153.56 $ (242.48 $). 5-crop test (the first 5 not-done crops of tier A): ledger +3.58 $ (0.57 $ of it
  from a first launch killed by the tool shell, see 7.6). After: Max 84.56 $ (-4.36 $ = ledger + about 0.8 $ of Cursor usage);
  no charge elsewhere. The user confirmed and started the full job.

### 7.4 Full job (464 crops, effort `high`, judge `high`, 10 workers, about 60 min)

| Tier | Crops | agree | kept | changed | judge-invalid | $ (mean per crop) | Time per crop |
|---|---:|---:|---:|---:|---:|---:|---:|
| A | 142 | 76 | 15 | 49 | 2 | 37.69 (0.265) | 84 s |
| B | 34 | 16 | 6 | 10 | 2 | 19.21 (0.565) | 182 s |
| C | 303 | 204 | 52 | 45 | 2 | 83.76 (0.276) | 90 s |
| All | 479 | 296 | 73 | 104 | 6 | 140.66 (0.294) | |

- Rows include the 10 pilot finals and the 5-crop test. No `error` row. 183 crops went to the judge (38 %).
- **Total cost: 149.20 $** in the ledger (the 140.66 $ of the final rows, plus the pilot's discarded `medium` run, the smoke test,
  the killed first launch and the refused probes). Of the 242.48 $ of credits at the start of 7.3, about 139 $ of the job and a few $
  of Cursor usage are spent.
- `judge-invalid` (old truth kept, not re-read): schumman works 3 p0143 l2 c2 (A), mozart sonatas p0106 l2 c4 (A), schumman works 2
  p0138 l5 c5-6 (B), rachmaninoff concerto 3 p0018 l3 c1 (B), rachmaninoff preludes p0094 l2 c1 and c1-2 (C).

### 7.5 Accept and review

- `ocr/lab/relabel/accept.py` accepted the 104 `changed` finals serially with `lab.samples accept ... --gt "opus relabel (night
  run, effort <x>)"` (`--fix-ctx` when accept warned: 13 crops), each old truth first copied to `relabel/before/`.
- Risk table rebuilt (`review3/risk/build_risk.py`: gt `opus relabel` and every `agree` / `kept` / `changed` crop of
  `decisions.jsonl` count as fixed for every class). The union went from 479 crops (about 127 expected wrong) to the 6
  `judge-invalid` crops (2.2 expected wrong). Old table and summary in `relabel/risk-before.csv`, `relabel/summary-before.md`.
- `/errores` group `relabel` (104 rows in `review2.csv`; `server.py` reads the old truths from `relabel/before/`):
  `http://192.168.0.112:8100/errores?g=relabel`. OCR tests: exit 0.

### 7.6 Open points

- The 104 changes and the 13 ctx changes were decided by the Opus judge from the print and not checked by the orchestrator; the user
  reviews them on `/errores`.
- `agree` and `kept` count as fixed in the risk table: two Opus readings (old truth and new reading, or judge) agree, but the pilot
  showed that a shared blind spot is possible.
- The 6 `judge-invalid` crops keep their old truths and stay at risk.
- A runner started in the background from Cursor's tool shell dies with the shell: start it with `setsid nohup ... & disown`.
- User review (2026-12-05): all 104 changed crops right (340 samples, `reviews.jsonl`); 2 crops removed as too hard
  (liszt rhapsodies ii p0066 l1 c1, rachmaninoff concerto 2 p0009 l4 c3: 6 samples rejected, `.ann` deleted).

## 8. Closing (2026-12-05, orchestrator Opus 5.5)

- **Splits**: `make_splits.py` again; `splits.csv` unchanged (train 1 102, val 261, test 171 crops). Crops with a truth: train 1 020,
  val 243, test 158; the other 113 crops have every sample rejected and no `.ann` (the runner skips them).
- **Baseline07 on val** (final, every truth): 0.329 / 0.786 / 0.910 on 695 samples of 243 crops (old: 0.316 / 0.775 / 0.905 on 692,
  2026-11-30 22:39). Numbers and caveats in the "Splits (task 3.7)" paragraph of section 3. 20 s: every page was in the baseline cache.
- **Sizes** (`lab.samples status`): 3 795 accepted samples, 366 rejected; **31 subsections below their minimum** (416 samples missing),
  47 below the test minimum of 5. Against the end of the Sonnet run (30 short, 407 missing, 47 test): the reviews and the re-reading
  rejected samples where the subsection vanished from the truth. New short subsection: `tresillos/numero-con-corchete` 10 -> 6 (rare, 10
  wanted): the user's round-3 rule "a number over figures that are not one grupo is not written" removed the number from 4 truths, so
  the case leaves the real data by the user's choice; synthetic samples (Phase 4) or a new definition. `figuras/redondas` fell to 4 test
  samples: 6 test crops whose truth holds a redonda were tagged (`runs/phase3/derived-test-redondas.jsonl`, `samples.py tag --only
  figuras/redondas`), test now 10. The other 30 short subsections are the rare cases of section 3 (synthetic samples, train only); the
  47 test subsections below 5 are cases the test PDFs barely hold (no synthetic sample may go to test).
- **Section 2.8**: every accepted sample went through the user's form of it (2026-11-30): two Sonnet high readings, a judge, a Sonnet
  check-and-fix; the Opus audits replaced by the user's review of rounds 1 to 3 and the Opus re-reading of the 479 risky crops
  (section 7). The 6 `judge-invalid` crops keep their old truths (about 2 wrong).
- **User marks**: 229 "mal" verdicts in `reviews.jsonl`; 215 samples got a later "bien"; of the 14 whose last verdict is "mal", 13 are
  rejected and 1 (chopin mazurkas p0059 l3 c1, armadura-frente-a-alteracion, round 2) has its truth fixed (three corcheas) and was not
  shown again (plan 3.8: a new look only above 2 % wrong). Drawing-only marks were fixed by Phase 2 (`08-handoffs.md` section 3).
- **For Phase 4**: the runner counts rejected samples of crops with a truth (41 in val), and `compare.SCORE_RESTS = False` (truths
  read before round 3 have no `rest` line; the re-reading added them only on the 479 risky crops).
