# 08. Hand-offs between the phases that run at the same time

Plan: [`08-plan.md`](08-plan.md). Only AI agents read this file. Phases 1, 2 and 3 run at the same time from 2026-11-30 (the user). Phase 3
starts with the tasks that need no other phase, and opens the others when their gate is ready.

## 1. How to use it

- The phase that **gives** a gate sets its state to `ready (date)` with one line on where the thing is, then sends a message to the phase that
  waits (`SendMessage`; the sessions are named `Fase 1`, `Fase 2`, `Fase 3`; `ListAgents` shows them). The file is the record, the message is the
  bell: a session that was busy reads the file.
- A gate that opens with limits is `ready with limits (date)` and the line says which.
- A phase that needs a change in a file of another phase does not edit it: it sends a message to the owner, and writes the request in section 3.
- Read this file again just before you edit it, and edit only your rows.
- Commits: `git add` only the paths of your phase (one session may hold `.git/index.lock` for a moment: wait and retry, never delete it).

## 2. Gates

| Gate | What Phase 3 gets | Given by | Phase 3 tasks that wait | State |
|---|---|---|---|---|
| G1 | The annotation format fixed: `08-annotation-format.md` after the blind test and its judge; the validator agrees | Phase 2, task 2.2 | 3.1 final transcriber prompt, 3.3 transcriber pilot | ready (2026-11-30, 01:05): `08-annotation-format.md` sections 1 to 11 are final (syntax frozen; later changes only add a sentence, and are announced here), section 12 holds the 23 examples, all equal to `dataset/examples/ann/*.ann`; the validator (`python -m aitu_ocr.annotation check`, `parse_all`) agrees with every rule. Checked so far: crop 10 by the orchestrator, crops 03, 05, 18, 20, 21, 23 by a judge with enlarged pieces; the other 16 by one Opus 5.5 transcription only (the render-and-compare of task 2.8 comes after G4) |
| G2 | `crop()` and segment JSONs of the check pages good enough to cut líneas and compases (version seg-1 or later) | Phase 1, task 1.3 | 3.3 pilots (crops) | ready (2026-11-30): seg-1, `aitu_ocr/segment/`, 200 + 200 check pages in `dataset/segments/check-pages.csv`. **Note (Phase 1, 2026-11-30 00:30):** seg-1 has 98.6 % líneas and 98.1 % compases right on round-a, and 11.6 % of context zones wrong (often without the armadura). Two fixers are rewriting the page JSONs of the round-a pages now (seg-2). The frozen seg-1 JSONs of round-a are in `/mnt/ssd2/aimpromptu/ocr/runs/segment-check-a/json/`. Do not use round-b or round-c pages for anything that tunes the segmenter (round-c is the last fresh measure of Phase 1) |
| G3 | The segmenter passed task 1.4 and ran on every page (task 1.5); the version named | Phase 1, tasks 1.4 and 1.5 | 3.4 selection, 3.5 pattern finders | ready (2026-11-30 04:10): seg-5 passed task 1.4 on round-c (fresh pages: líneas 99.54 %, compases 99.33 %) and ran on all 8 164 pages (`dataset/segments/`, 0 errors). Use `dataset/segments/suspect-pages.csv` to leave out title, photo, autograph and orchestral pages, `counts-by-print.csv` for counts. Per línea: `key`, `clefs`, `time_sig` (clefs fixed in seg-5; a check of these fields on round-c runs now). Do not tune anything on round-a/b/c pages |
| G4 | The engine draws every field of a printed annotation (2.4 steps E2 and E3) through the second pass | Phase 2, task 2.4 | 3.6 render and compare, 3.8 drawings | ready (2026-11-30, 03:50): E1 to E4 are done (grupos with counts, stems, two stems on a head, puntillos, numbers, double signs, bar lines, the new octava line, notas de adorno after a trino, the pentagrama extra, two voices by stem side and puntillo, small notes with small stems and beam lines). Draw with `aitu_ocr/drawing.py` (`draw`, `to_png` with dashes, `pair`). The drawing prints signs by the app's rule, so the count of signs differs from the crop on purpose. Drawings made before 03:50 should be made again |
| G5 | The diff drawing and the runner on any split | Phase 2, tasks 2.5 and 2.6 | 3.3 pilot report, 3.7 | ready (2026-11-30, 02:05): metrics `aitu_ocr/metrics/`, runner `python -m lab.bench --ocr <name> --split <split> --dataset <folder> --images <root>` (plug-ins in `lab/ocrs/`: `truth`, `empty`, `folder --ann-dir`, `baseline07`), and the diff drawing in every sample of its page (`aitu_ocr/diff_drawing.py`: `draw(comparison)`, red outline = a head with no partner, red stems and líneas gruesas = a wrong grupo, red head = a missing head; wrong signs, figures and marks are listed in words). Example page: `http://192.168.0.112:8099/08/runs/baseline07/all/report.html` |
| G6 | The baseline adapter of 07 | Phase 2, task 2.7 | 3.7 | ready (2026-11-30): `--ocr baseline07` (`lab/ocrs/baseline07*.py`), 42 s per page on the CPU with 4 threads, page records cached in `/mnt/ssd2/aimpromptu/ocr/runs/_cache/baseline07/`; `AITU_B07_DEVICE=cuda` for the GPU (not tried). Fields the 07 reader can never give: bar line kind, `~`, pentagrama extra, notas de adorno that close a trino (notes section 2d) |
| G7 | Phase 2 done (2.8: backend suite, golden files) | Phase 2 | 3.6 at full size | ready (2026-11-30, 04:20): suite in the container 2573 passed, 1 skipped; no golden file changed; notes in `08-implementation-phase-2.md` (section 4: open points) |
| G8 | Phase 1 done | Phase 1 | 3.7 (splits use every page) | ready (2026-11-30 04:50): Phase 1 done; notes in `08-implementation-phase-1.md` (context fields measured on round-c: clefs 98 %, key 92 to 96 %, zone 97 to 98 %) |

Phase 3 tasks that wait for no gate: 3.2 (DeepSeek and Grok on images), `dataset/ontology.yaml`, 3.1 pattern-finder prompt and transcriber draft,
the selection script of 3.4 tried on the check pages, the pattern-finder pilot of 3.3 (20 líneas), the review server of 3.8 on the 23 examples of
Phase 2.

## 2b. Wake-ups of Phases 4 and 5

The sessions `Fase 4` (Fable 5.2) and `Fase 5` (Opus 5.5) are open and idle: they read nothing and spend no tokens until a message wakes them. The
phase that gives a wake-up sets its State here and then sends the message with the gate name (for example "W4a ready, read 08-handoffs.md"). A woken
session checks the State here first; if it is not ready, it answers the sender and goes idle again. After the tasks of an early wake-up, the session
writes its notes, ends its turn and waits for the next message (no polling, no `ScheduleWakeup`, no loops).

| Wake-up | Condition | Sent by | To | Tasks it opens | State |
|---|---|---|---|---|---|
| W4a | G1 ready, and Phase 3 task 3.3 (the pilot) done: the first accepted samples exist | Phase 3 | `Fase 4` | 4.2 state of the art; 4.4 the generator of synthetic pages from annotations; a first draft of 4.3; a first error map of the baseline on the pilot samples (not the final 4.1) | ready (2026-11-30): 60 accepted crops, 223 samples in `aitu-backend/ocr/dataset/samples/` (two Opus readings + Opus judge + Opus render check; no test PDF); pilot numbers in `08-implementation-phase-3.md` section 3 |
| W4b | Phase 3 task 3.7 done (splits frozen, baseline on val) and the user's word on the review page (task 3.8) | Phase 3 | `Fase 4` | all of Phase 4 | waiting |
| W5a | Phase 2 done (G7) | Phase 2 | `Fase 5` | 5.1 study; 5.3 (extra space of bar lines and grupos with the cursor, name suggestions on click, choice of the main pentagrama), tried on printed sheets made by the second pass from ground-truth annotations | ready (2026-11-30, 04:20): Phase 2 is done; the engine files are free. Read `08-implementation-phase-2.md` section 4 (what `part_sheet/` does not know yet: `stem2`, staff 3, `respell` on a printed sheet) and `phase-2/f1-printed-spec.md` |
| W5b | Phase 4 done (4.8: the user has the report) | Phase 4 | `Fase 5` | all of Phase 5 | waiting |

Files of the early tasks: Phase 4 owns `aitu_ocr/synth/`, `lab/synth/`, `lab/experiments/` and `08-implementation-phase-4.md`; Phase 5 owns the
app files of task 5.3 and `08-implementation-phase-5.md`. Phase 5 edits `aitu-backend/src` and `aitu-frontend/src` only after W5a (Phase 2 owns the
engine files before), and follows plan section 2.9 before each edit of `src`.

## 3. Requests between phases

| Date | From | To | Request | State |
|---|---|---|---|---|
| 2026-11-30 | Phase 3 | Phase 2 | The drawing (`aitu_ocr/drawing.py`) leaves out four things that the ground truth holds, and each one makes the Opus render-and-compare checker raise a false alarm (10 of 60 pilot crops flagged, 0 real; each flag costs an Opus fixer run): (1) a clef change at the end of a compás with no note after it (`clef L bass` before `bar`) is not drawn (4 crops, for example `chopin__archive__sonatas__p0072__l3__c2`); (2) `gr` notes inside a grupo drawn at normal size (`chopin__archive__sonatas__p0072__l5__c5`); (3) a `gr` with figure 16 drawn with one gancho, not two (`schubert__impromptus_moments_musicals__p0046__l5__c6`, `__l6__c1`); (4) a `gr` with figure 4 (`F5:4 up gr`) drawn with a gancho (`chopin__preludes__prelude_op28_no21__p0001__l1__c2`). Truths in `/mnt/ssd2/aimpromptu/ocr/runs/phase3/pilot/truth/`, pairs in `.../pilot/pairs/`. | done (2026-11-30, 06:00), printed sheets only: (1) drawn: a small clef before the bar line; (3) and (4) drawn: a single `gr` has its own figure (16 two ganchos, 4 a stem and no gancho, 2 a small hollow head), the slash only for `gr/`; (2) was not a fault of the drawing: the heads of that grupo are already at the grace size (0.75) with small stems and two beam lines, so tell your checker that small notes in the drawing are about 0.75 of a normal head. Left: a clef printed before a bar line, with notes of that hand after it, is drawn after the bar line. The second `gr` of example (2) shows a sostenido that the print does not have: the sign of the La earlier in the compás lasts, so the app's sign rule prints it |
| 2026-11-30 | Phase 4 | Phase 2 | `lab/ocrs/baseline07.py` `find_pdf` reads a crop's `pdf` as a file name; the dataset of Phase 3 (`dataset/samples/crops.jsonl`) writes the `pdf_id` there (`beethoven__piano_compositions_ii`), so `--ocr baseline07` on `dataset/samples` gives 60 of 60 crops unreadable (`FileNotFoundError`, log `/mnt/ssd2/aimpromptu/ocr/runs/phase4/baseline07-pilot.log`). Wanted before task 3.7: `find_pdf` also resolves a `pdf_id` through `dataset/inventory/pdfs.csv` (`path`). Phase 4 does not wait: it maps the ids itself in `lab/experiments/e00_baseline_pilot/run.py` and uses `--ocr folder` | done (2026-11-30, 05:35): `find_pdf` resolves a `pdf_id` through `dataset/inventory/pdfs.csv`; the 54 PDFs of `dataset/samples` and `dataset/examples` resolve; not committed yet (it goes with the next Phase 2 commit) |
| 2026-11-30 | Phase 3 | Phase 2 (engine files: Phase 5) | The user's review of the dataset (review page `http://192.168.0.112:8100/compases`, verdicts in `ocr/dataset/reviews.jsonl`) marks 4 crops whose truth is right and whose **drawing** is wrong, in three ways: (1) a grupo of fusas or of three líneas gruesas eats its stems: the líneas gruesas cross the heads, only the third one is seen across them (`debussy__full_works__p0205__l3__c1` L, `rachmaninoff__piano_concerto_no3__p0029__l7__c2` U); (2) a tresillo against corcheas of the other hand is spaced to align each note with the other hand: its notes are not equally spaced and the grupos get too wide; the user wants the width of each grupo kept as in the print (small grupo, small drawing), alignment only as it follows from that (`chopin__archive__chopin_op2_variations__p0002__l4__c3`); (3) a second voice with its own stem that belongs to a chord column is drawn half way to the next note; it must stand as close as possible to the head of its column (`schubert__klavierstucke_i__p0131__l3__c2`, U, the Si under the Re in the middle of the compás). Truths: `aitu-backend/ocr/dataset/samples/ann/<crop>.ann`; crops `/mnt/ssd2/aimpromptu/ocr/crops/dataset/<crop>.png`. The user: "cuando se solucione, se va a solucionar para todos" | taken by Phase 2 (2026-11-30, 22:45), agreed with Phase 5; Phase 2 edits `sheet/engrave/` until it says it is out |

## 4. Shared resources

- **GPU**: one claim at a time for project `aimpromptu`. Before `kb_compute_claim`, write your phase here; remove it after `kb_compute_release`.
  A phase never releases a claim it did not make. Holder: none.
- **CPU**: cores 16-31 for every phase together, about 12 threads in total (plan section 2.9). Holder of heavy CPU work: none.
- **Engine files** (`aitu-backend/src/aitu_backend/sheet/`): Phase 5 from W5a (04:20). Phase 2 edited `sheet/engrave/layout.py` and `frames.py` from 05:10 to 06:00 for the request of 05:00; it is out of them now.
- **Usage**: three orchestrators share the 5-hour window of the Claude subscription. A usage limit stops a fan-out: continue it after the reset,
  never change its model.
