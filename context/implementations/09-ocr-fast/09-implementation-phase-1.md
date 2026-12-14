# 09 Phase 1: notes (the speed bench, the profiler, the accuracy gate, the baseline)

Only AI agents read this file. Orchestrator: Opus 5.5, started 2026-12-14.

## 1. State at the start (2026-12-14 ~12:15 Madrid)

- Branch `feat/ocr-fast`, HEAD fbd54ee0 (the 09 plan). The aimpromptu app containers are not running (no `aimpromptu-backend-1`); Phase 1
  changes nothing in `aitu-backend/src/` anyway.
- GPU at the start: 1.6 GB used of 24.5 GB, 0 % utilization; holders: the KB (`kb_common.gpu_child`, 1.15 GB) and ComfyUI of another
  project (`/mnt/ssd2/image-generation/ComfyUI`, 386 MB, idle). ComfyUI is idle and small, so the phase goes on with it present and every
  GPU number says so. KB claimed through `kb-compute` (project `aimpromptu`, 240 minutes).
- CPU package 49 C at rest. RAM: 62 GB, 21 GB available.

## 2. Layout (decided by the orchestrator; every subagent uses it)

| What | Where |
|---|---|
| Lab code of this implementation | `aitu-backend/ocr/lab/fast/` (a new package; `bench.py` = 1.1, `profile.py` + `timers.py` = 1.2, `gate.py` = 1.3) |
| Tests | `aitu-backend/ocr/tests/test_fast_<name>.py` |
| The speed bench | `context/implementations/09-ocr-fast/09-speed-bench.json` (also names the 150-page test PDF) |
| Data and run outputs | `/mnt/ssd2/aimpromptu/ocr/fast/<task>/` |
| How to run Python | `cd aitu-backend && OMP_NUM_THREADS=4 PYTHONPATH=ocr:src taskset -c 16-31 .venv/bin/python -m lab.fast.<module>` |

- The profiler and the gate measure the **lab** chain (`lab.granular.scene9.linea`), which the app copy equals (`export_app.py`); the
  app's own wrapper (`aitu_backend/ocr/reader.py`, `pdf_piece/worker.py`) is timed apart for the cold start.
- No change of the reading in Phase 1: the timers wrap functions from outside (or a switch that is off by default) and the gate proves it.

## 3. Tasks

- 2026-12-14 ~12:20: 1.1 (bench, Sonnet, cores 16-19), 1.2 (profiler, Sonnet, cores 20-25, GPU), 1.3 (gate, Sonnet, cores 26-31, GPU)
  started in parallel. Contract between 1.2 and 1.3: the profiler writes `<out>/anns/<pdf stem>__p<NNNN>__l<N>.ann`; `gate same` compares
  two such folders (the "same reading" check of Phase 2 on the speed bench).

### 1.1 The speed bench (done, Sonnet; checked by the orchestrator: 40 pages, 30 PDFs, 9 composers)
- `lab/fast/bench.py choose|show`; `09-speed-bench.json`; `test_fast_bench.py` 5 passed. Scan: 1 160 candidate pages segmented in 213 s
  (3 processes, cores 16-19, 86 C max), cached in `/mnt/ssd2/aimpromptu/ocr/fast/bench/scan.json` (seed 9).
- 40 pages, **218 líneas** (4-9 a page): 11 light, 14 medium, 15 dense (terciles of the ink density inside the líneas).
- Named sets: **Op. 2 p9-11 is Chopin's Op. 2 variations** (`Chopin/archive/chopin_op2_variations.pdf`), not Beethoven; Nocturne Op. 9/2
  = `Chopin/nocturnes/nocturne_op9_no2.pdf` p1-2; Schubert = `Schubert/impromptus_moments_musicals.pdf` p6-7. Pages from 1.
- **The 150-page test: `Schubert/Klavierstucke_i.pdf`, 153 pages**, ~5.9 líneas a page (~900 líneas), several works, no text layer.
  Runners-up in the JSON (Mozart klavierstucke 170, Rachmaninoff sonatas 147, Brahms works_2 161, Schubert Klavierstucke_ii 154).
- Only 6 PDFs have a text layer on their first pages; 16 of 1 160 candidates had no staffs (title or blank pages).

### 1.2 The profiler (Sonnet; checked by the orchestrator)
- `lab/fast/timers.py`, `lab/fast/profile.py`; `test_fast_profile.py` 8 passed. `python -m lab.fast.profile --pages <bench json | "pdf:9-11,14;pdf2:1">
  --device cuda|cpu --threads 4 --out DIR [--cold] [--light] [--plain] [--second-pass] [--write-piece]`. Outputs `lineas.jsonl`, `pages.jsonl`,
  `summary.json`, `summary.md`, `anns/<pdf stem>__p<NNNN>__l<N>.ann`.
- ~40 functions wrapped from outside in `with profiling():`; full mode: a global module forward hook (outermost module) with CUDA events, a sync
  after each forward, `Tensor.cpu()` wrapped (copy time, bytes). `--light`: stage wall times only. `--plain`: the loop of `reader.py`, no profiler.
  `--cold`: one fresh process per run of consecutive pages of one PDF. `--write-piece`: the pure part of `piece.write` (events, f1, sound), no DB.
- Proof: plain vs full vs light vs cold, GPU Op. 2 p9-11 (12 líneas) and CPU p9: every `.ann` byte-equal. Own cost: light +2 %, full +5.5 % (GPU).
- Development profile (GPU shared with the gate, ComfyUI resident; cores 20-25, threads 4), Chopin Op. 2 p9-11 warm full: **88.8 s = 29.6 s a
  page, 7.4 s a línea**. Base read 73 %, scene6 9 %, scene7 6 %, scene8 5 %, find_all 4 %, scene9 1 %, JSON+deepcopy 0.2 %. **`grupos.decode`
  (pure Python) 44.7 s = half the wall** (enlarged read 26.2, normal 9.3, scene6 zoom 5.7, scene7 adornozoom 3.5). **GPU busy 4.9 s, idle 94 %**;
  438 forwards; D2H 11 GB in 2.4 s (grupos 9.4 GB). Peak 2.8 GB allocated, 3.8 GB nvidia-smi. Process ~1.1 cores busy: single-threaded Python.
  Second pass 0.08 s; the sound 3.9 s for 3 pages. Cold p9 30.8 s against ~26 s warm (imports 1.0 s, weights 1.1 s).
- CPU p9 warm: 41.5 s a línea, forwards 86 % (GruposNet 88.6 s of 166 s), decode 12.9 s.
- Not timed: host-to-device copies, implicit syncs (`.item()`), elementwise GPU work after a forward (shows as the wait before a copy, 0.04 s a page).

### 1.3 The accuracy gate (Sonnet; the ruler proved)
- `lab/fast/gate.py run|score|same`; `test_fast_gate.py` 14 passed. Proof run (GPU, 3 workers x 2 threads, cores 26-31, ~20 min for 754 líneas):
  `/mnt/ssd2/aimpromptu/ocr/fast/gate/scene9-proof/gate.md`. **gval 20, gtrain 140, pdev 22 critical; notas 0.9953 / 0.9919 / 0.9944; every crop
  reading byte-equal to scene-9 (190/190, 642/642, 133/133)**; one gtrain box moved 0.1 px (liszt rhapsodies p0109 l2 c1), notes equal.
- Command: `CUDA_VISIBLE_DEVICES=0 OMP_NUM_THREADS=2 PYTHONPATH=ocr:src taskset -c 26-31 .venv/bin/python -m lab.fast.gate run --set all --device cuda
  --workers 3 --threads 2 --out <dir> --name <n> [--chain mod:factory] [--set-flag mod:ATTR=v]`; `same A B` (equal / box noise / format only /
  differs / only in A or B; exit 1 on differs); `score --out DIR`. The chain factory: `factory(device=, threads=)` -> object with `scene(ln, seg)`.
- Layout: `<out>/<set>/{reader,anns,lineas,run.json,measure.json,measure.md}`; the línea annotations are in `<out>/<set>/anns/`; `same` also takes a
  folder that holds `anns/`.
- **Finding (for Phase 2): the 4 GB GPU cap of `Scene` crashes big líneas.** First gtrain pass: Debussy full_works p0196 l1 and p0212 l3 died with
  CUDA out-of-memory at the cap (244 critical). Re-read with a 12 GB cap: byte-equal. The gate now retries a línea once at 3x the cap and counts
  "línea errors". The app has the same 4 GB cap, so the app loses these líneas today.
- The gate used the stored page segments by default (as 08's `check`). **Live segmentation (the app's way), gval, orchestrator's run
  (`/mnt/ssd2/aimpromptu/ocr/fast/gate/scene9-live/`): 24 critical (not 20), notas 0.9941, 14 of 190 crops not equal (11 box noise), 2 better, 4
  worse.** A Sonnet subagent checked why (`/mnt/ssd2/aimpromptu/ocr/fast/segcheck/`):
  - **Cause: rounding in the stored segments.** `PageSegments.to_json()` rounds `space` to 0.01 pt and coordinates to 0.1 pt (`aitu_ocr/segment/model.py`
    ~line 188); `cut_lineas` draws at `zoom = 24 / space`, so the stored segments draw each línea 0.05-0.1 % larger or smaller: 162 of 169 gval
    línea images differ by 1-3 px. Segmenter unchanged since 3ca8e1d1 (seg-5); 157 of 161 pages equal once rounding is ignored (4 differ in
    `cont_prev`, which a lone page call cannot know; no geometry change).
  - The gate cuts crops right with live segments (3 crops checked: same compás, bounds within 1 px). The **reading itself** changes: 39 of 169
    whole-línea annotations differ; all 14 differing crops lie on them.
  - So **the app reads like "live"**, and scene-9's benchmark numbers belong to the rounded segments. **The reading is sensitive to a 0.1 % change
    of scale: gval 20 -> 24 critical, 2 crops better and 4 worse, by noise alone.**
- **Decision (orchestrator):** the official gate keeps `--segments stored` (it reproduces scene-9 byte for byte, so any difference in Phase 2 or
  Phase 4 comes from the chain). The live result is the **noise floor**: a trial of Phase 4 whose loss is inside this noise is not a real loss of the
  method, and the notes of Phase 4 must say so.
- **The noise floor, all three sets** (live segments = the app's reading today, GPU, 2-3 workers; `/mnt/ssd2/aimpromptu/ocr/fast/gate/scene9-live*`):

  | Set | scene-9 (stored) critical / notas | live critical / notas | crops better / worse | crops not equal |
  |---|---|---|---|---|
  | gval | 20 / 0.9953 | **24** / 0.9941 | 2 / 4 | 14 of 190 |
  | pdev | 22 / 0.9944 | **24** / 0.9938 | 2 / 3 | 12 of 133 |
  | gtrain | 140 / 0.9919 | **147** / 0.9915 | 10 / 14 | 63 of 642 |
  | all | 182 | **195 (+7 %)** | 14 / 21 | 89 of 965 |

  A 0.05-0.1 % change of scale moves the total by +7 % (gval alone +20 %, above its "small loss" line of 22). So the per-set "small loss" lines
  of the plan sit inside the noise for gval; Phase 4 should judge a trial on the three sets together and against this table.
- Possible later fix (not Phase 1, it changes the reading): the app could round the segments as the stored files do (`PageSegments.from_json(
  seg.to_json())`), so that the app reads exactly as the benchmark. To propose in Phase 2's notes, as a reading change for the user or Phase 4.

## 4. Baseline (task 1.4, 2026-12-14 12:50-14:25)

Runs: `/mnt/ssd2/aimpromptu/ocr/fast/baseline/` (`run.sh`, `run_cpu.sh`, `run_noise.sh`; `temps.log`). RTX 4090, torch 2.13.0+cu130, one
process, 4 threads, cores 16-19; the GPU shared only with ComfyUI (386 MB, idle); KB paused (claim). Page time = PDF to annotations.

| Run | Pages / líneas | Wall | Page time | Línea time | Notes |
|---|---|---|---|---|---|
| GPU warm, light (no hooks) | 40 / 218 | 809.9 s | **20.25 s** | 3.72 s | 1 línea failed (OOM at the 4 GB cap: Liszt rhapsodies p61 l3) |
| GPU warm, full profiler | 40 / 218 | 833.7 s | 20.84 s | 3.82 s | 89 C max (the CPU runs were on at the start) |
| GPU cold, light (fresh process per page set) | 40 / 218 | 849.1 s | 21.23 s | 3.89 s | process start ~2-3 s (imports 0.9, weights 1.1, CUDA) |
| **150-page test** GPU warm, light (`Schubert/Klavierstucke_i.pdf` 1-153) | 153 / 865 | **2 958.9 s = 49.3 min** | **19.34 s** | 3.42 s | 0 failed; second pass 5.2 s; 81 C max |
| CPU warm, full, 10 pages of the bench (`bench_cpu10.json`) | 10 / 51 | 1 674.5 s | **167.45 s** | 32.83 s | one process, 4 threads, cores 24-27; 89 C max (the live gate ran beside it) |

- The first CPU try (2 processes x 4 threads on cores 24-31, beside the GPU run and a subagent on 20-23) reached **96 C at 12:53** and the guard
  stopped it. Redone with one process on 10 pages (`bench_cpu10.json`, every 4th bench page) after the GPU runs.
- CPU: the forwards are 1 497 of 1 675 s (89 %): GruposNet 956 s (57 %; base + enlarged + scene7 zoom), Ens 210, AltNet 112, TrNet 104,
  PunNet 61, OctNet 35; `grupos.decode` only 74 s (4 %). CPU/wall 3.48 (torch uses the 4 threads). So the CPU path needs cheaper networks
  (Phase 4: single member, INT8, ONNX), while the GPU path needs faster decoders and parallel líneas (Phase 2).
- The writing of the piece (pure part, no DB) for the 40 bench pages: 5.3 s, of which the sound 4.6 s. Second pass 1.1 s for 30 PDFs.

**Where the time goes (GPU warm full, 833.7 s, 40 pages):**

| Part | Seconds | Share | Kind |
|---|---|---|---|
| GPU busy (sum of forward CUDA events) | 40.6 | 5 % | GPU; **idle 95 %**; 6 833 forwards |
| **`grupos.decode`** (pure Python) | **310.1** | **37 %** | base 77.2, enlarged scale 157.7, scene7 adorno zoom 55.1 (690 calls), scene6 zoom 15.7 |
| `grupos.raw` own CPU (around the forwards) | 59.1 | 7 % | GruposNet 2 017 forwards, one tile each (1x1x~576x224, BF16) |
| device-to-host copies | 29.2 | 3.5 % | **151 GB** (grupos 106 GB) |
| base read, other detectors (CPU decode) | ~232 | 28 % | puntillos 50, adornos 38, octavas 29, figuras.build 27, alteraciones 23, otros 20, assemble 19, claves 18, silencios 7 |
| `pentagramas.find_all` | 40.8 | 4.9 % | CPU |
| scene6 / scene7 / scene8 / scene9 | 33.5 / 99.1 / 50.9 / 24.6 | 4 / 12 / 6 / 3 % | scene7 = adorno zoom (94, mostly grupos again) |
| AltNet forwards in scene8/9 signs **on the CPU** | 16.8 | 2 % | 0 GPU s: this net runs on the CPU even on a GPU run |
| segmentation + cut | 28.4 | 3.4 % | 0.7 s a page |

- CPU seconds / wall = 1.28: the chain is single-threaded Python. Peak GPU memory 3.2 GB allocated (3.8 GB reserved).
- **Arithmetic for the goal**: 150 pages in 5 min = 2.0 s a page of throughput: today 19.3 s, so **~10x**. The CPU work is ~18.7 CPU-s a page; 12
  busy cores (the heat limit) alone would give ~1.6 s a page if it were spread perfectly; the latency goal (one page in 2-3 s) needs the decoders
  themselves 7-10x faster or spread over many processes per page.

## 5. Astra's ranking (task 1.5) and the orchestrator's reading

Consultation: `09-astra-consultation-2.md` (GPT-6.2 Astra high, read the GitHub copy of the reader and the baseline numbers).

**The key arithmetic (Astra, checked by the orchestrator):** the profiled CPU demand is ~26.7 core-seconds a page (CPU/wall 1.28 x 20.84 s).
Spread perfectly over 12 busy cores (the heat limit) that is 2.22 s a page, before contention: **parallel workers alone do not reach 5 minutes for
150 pages; the decoders must also get faster.** Removing every GPU forward would save only 1.02 s a page.

**Phase 2 (same reading), ranked by the numbers** (estimates of Astra, seconds a page on the 20.25 s baseline):
1. Several warm workers, líneas in flight: 8-12 s a page of throughput. Try two full chains x 4 threads first (cheap), then one GPU owner + 4-6
   single-thread CPU helpers; under 12 busy cores. Low risk to the reading.
2. **`grupos.decode` compiled (Numba/Cython, array-based inner loops, no fast math): 3.9-5.8 s a page** (2-4x on its 7.75 s a page). The best
   serial gain. Keep traversal order, stable ties, first-match wins, Python rounding, dtype promotion, threshold inclusivity. Replay saved maps first.
3. The other CPU decoders (puntillos 1.13, find_all 1.03, adornos 0.93, octavas 0.68 s a page): 1.5-3 s a page; sample inside before compiling.
4. Grupos ensemble averaged on the GPU and copied once: 0.3-0.8 s a page (71 GB less copy); reproduce the member order and FP32 sum exactly.
5. scene7 zoom: cache the native-scale `G0` per tile (`fix/adornos/zoom.py` loops over scales): 0.1-0.5 s a page.
6. AltNet of the signs on the GPU (`fix/signs/small.py` selects the CPU on purpose): 0.15-0.35 s a page, **floats change** -> not a Phase 2
   item unless byte-equal; else Phase 4.
7. Batching tiles, channels_last, torch.compile: 0-0.3 s a page each, **floats may change**; CUDA graphs on fixed shapes are the safest.
- Astra's Phase 2 target: 10-14 s a page warm serial; 4-7 s one warm page with its líneas in flight; **2-3 s a page sustained = 5-7.5 min for 150
  pages** (5 min is the optimistic end).

**Phase 4 (small loss), ranked:** (1) selective zoom: a trigger for the full-línea enlarged grupos read (half of it saves ~2 s a page today, ~0.5 s
after a 4x decoder) and fewer scene7 scales; (2) the best single grupos member, then distillation; (3) ONNX Runtime + calibrated INT8 **for the CPU
path** (on the GPU, BF16 is already on and all forwards are 1 s a page); (4) lower resolution last.

**Warnings to carry (Astra):** bound queues by bytes (maps are big; shared memory if pickling costs); scene7 mutates `det.scale` inside its loop (no
two overlapping calls on one detector); keep línea order and the second-pass barrier; the zoom loader re-applies a process-wide GPU cap; count OOMs.

**Orchestrator's decisions from this:**
- Phase 2 order changed: the workers (2.1) and the compiled `grupos.decode` (2.4) are the two big items and run in parallel; the ensemble on the
  GPU (2.2) and the repeated work (2.3) are small; AltNet on the GPU moves to Phase 4 unless byte-equal.
- **The 4 GB GPU cap goes into 2.1**: a worker with a measured larger cap (or a retry at a larger cap) so that no línea fails by OOM (3 of ~970
  líneas today: Debussy p196 l1, p212 l3, Liszt rhapsodies p61 l3). This changes the reading only of líneas that fail today.
- Phase 2's "done when" gets Astra's realistic target (2-3 s a page sustained); Phase 4 is where the 5 minutes are closed.

## 6. Open points

- **The app reads with live segments** (195 critical on the three sets, not scene-9's 182): a reading change of the app (round the segments as
  the stored files do) would make the app equal to the benchmark. It is noise, not a method loss; left for Phase 2's notes as a proposal.
- The 4 GB GPU cap loses ~3 of 1 000 líneas in the app today (out of memory): fixed in Phase 2 task 2.1.
- The `--write-piece` timing covers only the pure part (no DB); Phase 5 measures the whole writing.
- Subagents' leftover watchers: a `while pgrep -f "<pattern>"` loop matches its own shell and never ends (one blocked the baseline for 25 min).
  Briefs of later phases: wait on a PID or a done-file, never on `pgrep -f` of a pattern that the watcher's own command line contains.

## 7. Files of the phase

- Code: `aitu-backend/ocr/lab/fast/{__init__,bench,timers,profile,gate}.py`; tests `aitu-backend/ocr/tests/test_fast_{bench,profile,gate}.py`
  (27 passed, 2026-12-14). Data: `/mnt/ssd2/aimpromptu/ocr/fast/{bench,profile,gate,segcheck,baseline}/`.
- `09-speed-bench.json`, `09-astra-consultation-2.md`, this file; plan (Phases 2 and 4 edited, change log) and checklist.
