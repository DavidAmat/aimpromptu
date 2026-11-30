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
| G2 | `crop()` and segment JSONs of the check pages good enough to cut líneas and compases (version seg-1 or later) | Phase 1, task 1.3 | 3.3 pilots (crops) | ready (2026-11-30): seg-1, `aitu_ocr/segment/`, 200 + 200 check pages in `dataset/segments/check-pages.csv`. **Note (Phase 1, 2026-11-30 00:30):** seg-1 has 98.6 % líneas and 98.1 % compases right on round-a, and 11.6 % of context zones wrong (often without the armadura). Two fixers are rewriting the page JSONs of the round-a pages now (seg-2). The frozen seg-1 JSONs of round-a are in `/mnt/ssd2/aimpromptu/ocr/runs/segment-check-a/json/`. Do not use round-b pages for anything that tunes the segmenter |
| G3 | The segmenter passed task 1.4 and ran on every page (task 1.5); the version named | Phase 1, tasks 1.4 and 1.5 | 3.4 selection, 3.5 pattern finders | open |
| G4 | The engine draws every field of a printed annotation (2.4 steps E2 and E3) through the second pass | Phase 2, task 2.4 | 3.6 render and compare, 3.8 drawings | ready (2026-11-30, 03:50): E1 to E4 are done (grupos with counts, stems, two stems on a head, puntillos, numbers, double signs, bar lines, the new octava line, notas de adorno after a trino, the pentagrama extra, two voices by stem side and puntillo, small notes with small stems and beam lines). Draw with `aitu_ocr/drawing.py` (`draw`, `to_png` with dashes, `pair`). The drawing prints signs by the app's rule, so the count of signs differs from the crop on purpose. Drawings made before 03:50 should be made again |
| G5 | The diff drawing and the runner on any split | Phase 2, tasks 2.5 and 2.6 | 3.3 pilot report, 3.7 | ready (2026-11-30, 02:05): metrics `aitu_ocr/metrics/`, runner `python -m lab.bench --ocr <name> --split <split> --dataset <folder> --images <root>` (plug-ins in `lab/ocrs/`: `truth`, `empty`, `folder --ann-dir`, `baseline07`), and the diff drawing in every sample of its page (`aitu_ocr/diff_drawing.py`: `draw(comparison)`, red outline = a head with no partner, red stems and líneas gruesas = a wrong grupo, red head = a missing head; wrong signs, figures and marks are listed in words). Example page: `http://192.168.0.112:8099/08/runs/baseline07/all/report.html` |
| G6 | The baseline adapter of 07 | Phase 2, task 2.7 | 3.7 | ready (2026-11-30): `--ocr baseline07` (`lab/ocrs/baseline07*.py`), 42 s per page on the CPU with 4 threads, page records cached in `/mnt/ssd2/aimpromptu/ocr/runs/_cache/baseline07/`; `AITU_B07_DEVICE=cuda` for the GPU (not tried). Fields the 07 reader can never give: bar line kind, `~`, pentagrama extra, notas de adorno that close a trino (notes section 2d) |
| G7 | Phase 2 done (2.8: backend suite, golden files) | Phase 2 | 3.6 at full size | ready (2026-11-30, 04:20): suite in the container 2573 passed, 1 skipped; no golden file changed; notes in `08-implementation-phase-2.md` (section 4: open points) |
| G8 | Phase 1 done | Phase 1 | 3.7 (splits use every page) | open |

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
| W4a | G1 ready, and Phase 3 task 3.3 (the pilot) done: the first accepted samples exist | Phase 3 | `Fase 4` | 4.2 state of the art; 4.4 the generator of synthetic pages from annotations; a first draft of 4.3; a first error map of the baseline on the pilot samples (not the final 4.1) | waiting |
| W4b | Phase 3 task 3.7 done (splits frozen, baseline on val) and the user's word on the review page (task 3.8) | Phase 3 | `Fase 4` | all of Phase 4 | waiting |
| W5a | Phase 2 done (G7) | Phase 2 | `Fase 5` | 5.1 study; 5.3 (extra space of bar lines and grupos with the cursor, name suggestions on click, choice of the main pentagrama), tried on printed sheets made by the second pass from ground-truth annotations | ready (2026-11-30, 04:20): Phase 2 is done; the engine files are free. Read `08-implementation-phase-2.md` section 4 (what `part_sheet/` does not know yet: `stem2`, staff 3, `respell` on a printed sheet) and `phase-2/f1-printed-spec.md` |
| W5b | Phase 4 done (4.8: the user has the report) | Phase 4 | `Fase 5` | all of Phase 5 | waiting |

Files of the early tasks: Phase 4 owns `aitu_ocr/synth/`, `lab/synth/`, `lab/experiments/` and `08-implementation-phase-4.md`; Phase 5 owns the
app files of task 5.3 and `08-implementation-phase-5.md`. Phase 5 edits `aitu-backend/src` and `aitu-frontend/src` only after W5a (Phase 2 owns the
engine files before), and follows plan section 2.9 before each edit of `src`.

## 3. Requests between phases

| Date | From | To | Request | State |
|---|---|---|---|---|

## 4. Shared resources

- **GPU**: one claim at a time for project `aimpromptu`. Before `kb_compute_claim`, write your phase here; remove it after `kb_compute_release`.
  A phase never releases a claim it did not make. Holder: none.
- **CPU**: cores 16-31 for every phase together, about 12 threads in total (plan section 2.9). Holder of heavy CPU work: Phase 1 (2026-11-30, 00:30 to about 03:00): bursts of 6 processes (segmenter reruns of 200 pages).
- **Usage**: three orchestrators share the 5-hour window of the Claude subscription. A usage limit stops a fan-out: continue it after the reset,
  never change its model.
