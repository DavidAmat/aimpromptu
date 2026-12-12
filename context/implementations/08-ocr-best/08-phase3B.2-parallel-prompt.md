# Phase 3B.2, second session in parallel (2026-12-10)

You are the orchestrator (Opus 5.5) of a SECOND session on Phase 3B.2 of implementation 08. The first session, named "Phase 3B.2", is still running and is the owner of the phase. Both work in the same folder and on the same branch (`feat/ocr-best`).

## 1. Who does what
| Session | Detectors |
|---|---|
| First ("Phase 3B.2") | Grupos, Silencios, Claves and Armadura (done); **Octavas and Alteraciones (running now)**; the viewer layers; the final notes and the commit |
| You | **Puntillos y números** and **Figuras sueltas**, started now, both at once; then **Notas de adorno**; then **Otros** (trinos `tr` and zigzag; ligaduras and texto only to be ignored) |

## 2. Read first
1. `context/guidelines/guideline-orchestrator.md` and `context/guidelines/guideline-communication-style.md` (every message to the user follows it).
2. `08-plan-phase-3B.md` (sections 0, 2.3 and 5) and `08-implementation-phase-3B.2.md` (what the finished detectors did, and their faults).
3. `aitu-backend/ocr/lab/granular/det/README.md` (the contracts) and the code of `det/claves/` (the cleanest detector to copy) and `det/grupos/` (heads, palos and figures already exist there).

## 3. The loop of each detector
1. You write its contract in `det/README.md` (next free section: 9, 10, 11, 12; only add at the end): the JSON it predicts, what counts as right, what is never that thing.
2. One Sonnet 5.5 subagent builds `det/<name>/`: the measure first (with its tests), the baseline of the OCR of today, then network + synthetic samples + rules, up to 3 rounds. Two subagents at most at any time.
3. You check: run its measure again yourself, look at the errors zoomed (10 at most per round), and draw what the code THREW AWAY.
4. Granular `test` once, only by you. Then a review page for the user: 30 to 40 images, errors first, the DETECTOR's boxes (`det/claves/review_set.py` is the model; server `http://192.168.0.112:8103/?set=<name>`, do not restart it). Gate G3 is the user's OK.

## 4. What the first session learned
- Most "errors" of val and test are wrong boxes of the truth. Draw each one before believing it.
- The rules can drop real items in silence, and the measure does not see it (it happened with the changes of armadura). Always look at what is thrown away.
- A saved folder of predictions may be older than the numbers of the report: predict again before you trust it.
- The hard rules of the user (a box holds its whole symbol, tight, nothing else; nothing of another pentagrama) run as a code check on EVERY prediction, fallbacks included.
- What works: real symbols of train pages pasted on real crops, in crowded places too; ink that nothing explains has weight 0; pentagramas as input; place and size rules measured on the truth.
- A method that keeps failing is changed, not tuned.
- The user runs PDFs: the línea of both hands is the unit, líneas and pages in parallel. Measure on full líneas (`det/lineas.py`, `claves/measure_lineas.py`) and on PDFs left out of one training.

## 5. Notes on your detectors
- **Puntillos y números**: a puntillo is not a picado, nor the dot of a clave de fa, of a repeat bar or of a fermata; the number of a tresillo is not a fingering digit (`texto`). The dataset has 200 train / 30 val / 30 test puntillos and 19 / 1 / 1 doble puntillos, but **no sample of the numbers** of a tresillo: their truth is in the passages' truth and in the whole-crop records (`/mnt/ssd2/aimpromptu/ocr/granular/match/`).
- **Figuras sueltas**: a note in a grupo is never here. Reuse the heads, palos and figures of `det/grupos/` and the silencios: what is new is the gancho (corchea, semicorchea, fusa), blanca and redonda, the acorde, and the same note on both sides of a palo.
- **Notas de adorno**: the same things but small. Try first the detectors of Grupos, Figuras sueltas and Alteraciones on an enlarged image, before training anything. Alteraciones belongs to the first session: wait for it or ask.

## 6. Hard limits
- Train only on granular `train` pages; no pretrained weights (D3L and `models/signnet` included). Never open the pasajes `val` or `test` of `splits-3.1.csv`. `dataset/granular/` is frozen (only a new `pilots/<set>.jsonl` for a review page). `aitu-backend/src` untouched. No OpenCode. Opus never labels the dataset. GPT-6.2 Sol only through `lab/granular/sol.py`, whose limit is not changed.
- **Files**: do not edit the code in `det/grupos`, `det/silencios`, `det/claves`, `det/octavas`, `det/alteraciones`, nor `lab/ocrview/`: import it. Your notes go in a file of your own, `08-implementation-phase-3B.2-b.md`. In `08-checklist.md`, edit only the lines of your detectors.
- **No commit, push or merge**: the first session commits everything at the end.
- **GPU**: the claim of kb-compute is shared (same project `aimpromptu`). Read its end with `kb_compute_status`; claim again only to move the end later. **Never release it**: that would stop the first session. One training at a time, 4 GB at most.
- **CPU**: cores 16 to 31 (`taskset -c 16-31`), 3 threads for each subagent: the first session uses the same cores and the machine overheats. Before each training run `sensors | grep Package`; at 85 C or more, wait.
- To talk to the first session: SendMessage to "Phase 3B.2" (one short message, only when something of its work changes yours).
