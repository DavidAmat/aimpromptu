# 09 Phase 2: notes (free speed: the same readings, faster)

Only AI agents read this file. Orchestrator: Opus 5.5, started 2026-12-14 ~16:00 Madrid.

## 1. State at the start (2026-12-14)

- Branch `feat/ocr-fast`, HEAD a74a27a5 (Phase 1 done, all of 1.1-1.5 ticked). The aimpromptu app containers are not running (no
  `aimpromptu-backend-1`); Phase 2 changes the lab only until task 2.7.
- GPU: 435 MB used of 24.5 GB, 0 %; only ComfyUI of another project (386 MB, idle). KB claimed through `kb-compute` (project `aimpromptu`,
  until 20:03 UTC). CPU package 38 C at rest.
- numba 0.66.0 is in the venv (already used by `lab/granular/palos.py` and `systems.py`, and by the app copy).

## 2. Layout (every subagent uses it)

| What | Where |
|---|---|
| Lab code of this phase | `aitu-backend/ocr/lab/fast/` (new modules) and the detector files a task names |
| Task 2.4 works in a separate worktree | `/home/david/Documents/projects/music/aimpromptu-wt-p24` (detached HEAD a74a27a5, no branch); the orchestrator copies its files into the main tree when it is verified |
| Tests | `aitu-backend/ocr/tests/test_fast_<name>.py` |
| Data and run outputs | `/mnt/ssd2/aimpromptu/ocr/fast/p2/<task>/` |
| Baseline annotations (same-reading reference on the speed bench) | `/mnt/ssd2/aimpromptu/ocr/fast/baseline/gpu_warm_light/anns` (GPU, 218 líneas, 1 failed by OOM: Liszt rhapsodies p61 l3) |
| Python (main tree) | `cd aitu-backend && OMP_NUM_THREADS=<t> PYTHONPATH=ocr:src taskset -c <cores> .venv/bin/python -m lab.fast.<module>` |
| Python (worktree) | `cd /home/david/Documents/projects/music/aimpromptu-wt-p24/aitu-backend && PYTHONPATH=ocr:src /home/david/Documents/projects/music/aimpromptu/aitu-backend/.venv/bin/python ...` |

Cores: task 2.1 uses 16-25 (at most ~8 busy), task 2.4 uses 26-31 (at most ~4 busy). The heat guard stops a run above 95 C.

## 3. Tasks

- 2026-12-14 ~16:05: 2.1 (worker pool, Sonnet, main tree) and 2.4 (compiled `grupos.decode`, Sonnet, worktree) started in parallel.
- Orchestrator's reading of the small tasks while 2.1 and 2.4 run (to apply after them):
  - **2.2** `grupos.predict.Detector.raw` averages the members in numpy (float32 `acc + r`, then `/ len(nets)`) after one `.cpu()` per
    map per member (11 maps x 3 members). The same float32 adds in the same order and the same division on the GPU are exact IEEE
    operations, so averaging on the GPU and copying once should be byte-equal. Same file as 2.4: done after 2.4 is merged. Batching
    across líneas changes the cuDNN algorithm per shape (floats may move) and the GPU is busy 5 %: not tried unless the GPU becomes
    the bottleneck after 2.1.
  - **2.3** The JSON round trips are 0.2 % of the time (Phase 1): left as they are. Kept: the scene7 adorno zoom keeps the native-scale
    grupos read of a tile across its scales; the staff re-read (`linea.py`, `sc.read` with the new staffs) reuses the Grupos network
    maps of the same image (only the decode depends on the staffs). After 2.1 (it may touch `fix/adornos/zoom.py`).
  - **2.5** Each línea has its own width, so CUDA graphs (fixed shapes) and `torch.compile` fit badly, and the GPU is idle; measured
    only if the GPU becomes the bottleneck after 2.1 + 2.4.

### 2.1 The reader pool (done, Sonnet; checked by the orchestrator: `gate same` baseline vs `p2/pool/n8t1lock` = 217 equal, 0 differs, only in B 1 = Liszt p61 l3)
- `lab/fast/pool.py` (stdlib-only module; chain, page cutter and reader given as `"module:function"` strings, loaded inside the processes,
  so the app can name its own in 2.7), `tests/test_fast_pool.py` (13 tests, fake chain, no GPU; `test_fast_*` 40 passed).
- API: `with Pool(workers, threads, device, cores, chain=, prep=, read=, warmup=(pdf, page)) as pool: for page in pool.read_pages([(pdf, page), ...])`
  -> `PageResult`s in reading order (each with `LineaResult`s: ann, error, info, worker, seconds, queue wait, oom, retried). Scripts need
  `if __name__ == "__main__":` (spawn).
- Design A: N full scene-9 chains (spawn, pinned, models loaded once) on one shared línea queue in reading order, plus 2 prep processes that
  segment and cut pages; at most `max_open_pages` pages open, 2N líneas and 256 MB of línea images in flight; `PR_SET_PDEATHSIG` (workers die
  with the parent; checked with kill -9). No chain gets two overlapping calls (scene7's `det.scale` is safe).
- OOM: gc + `empty_cache` and one retry in the same worker at 3x the cap (12 GB); `set_per_process_memory_fraction` wrapped with a floor so a
  lazy zoom loader cannot lower it. Counted per línea. A dead worker is restarted, its línea failed.
- GPU memory: a worker keeps ~4.2 GB reserved after its big passes; **`--big-lock` (the Grupos passes one at a time, `Scene._guard_big_raw`)
  + `--empty-cache` are needed for 8 workers** (peak 14.5 GB; without them 8 workers hit a physical OOM at 23.8 GB). Lock wait 13 % of a
  worker's time at N=8. **They are CLI flags, off by default in `Pool`: 2.6/2.7 must make them the defaults.**
- Design B (one GPU owner + CPU decode helpers) not tried: A is CPU-bound (6.7 busy cores, occupation 95 %).

Speed bench, GPU warm, cores 16-25, `--big-lock --empty-cache` (the 2.4 subagent ran on 26-31 at the same time, so temperatures include it):

| N | T | wall s | s a page | x vs 20.25 | startup s | busy cores | GPU peak MB | max C |
|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| 1 | 1 | 910.9 | 22.77 | 0.9 | 7.8 | 1.0 | 4180 | 85 |
| 2 | 1 | 473.0 | 11.82 | 1.7 | 8.6 | 2.0 | 6370 | 91 |
| 4 | 1 | 262.3 | 6.56 | 3.1 | 10.5 | 3.8 | 8722 | 91 |
| 4 | 2 | 243.9 | 6.10 | 3.3 | 11.1 | 4.2 | 8550 | 83 |
| 6 | 1 | 183.6 | 4.59 | 4.4 | 12.2 | 5.5 | 11814 | 89 |
| **8** | **1** | **156.1** | **3.90** | **5.2** | 14.2 | 6.7 | 14508 | 91 |

- More torch threads buy little (N=4: T=2 +7 % for 2x cores): more workers is the way. Stopped at N=8 (~90 C; N=10 leaves no core for prep).
- One page alone (Chopin Op. 2 p9, 4 líneas), N=8 T=1: 10.1-10.6 s (baseline 24.8 s): a page cannot go below its slowest línea (~9 s at T=1);
  the latency goal needs the decoders faster (2.4).
- Every run (N=1..8, pinned or not, lock or not): 217 equal, 0 differs; 1 OOM (Liszt p61 l3) retried and byte-equal to the earlier 12 GB read.
- Command: `cd aitu-backend && CUDA_VISIBLE_DEVICES=0 OMP_NUM_THREADS=1 PYTHONPATH=ocr:src .venv/bin/python -m lab.fast.pool --pages
  ../context/implementations/09-ocr-fast/09-speed-bench.json --device cuda --workers 8 --threads 1 --cores 16-25 --big-lock --empty-cache
  --out /mnt/ssd2/aimpromptu/ocr/fast/p2/pool/n8t1lock [--second-pass]`. Not run: the CPU device path, the 150-page test (end of phase).

### 2.4 The compiled grupos decoder (done in the worktree, Sonnet; checked by the orchestrator: `gate same scene9-proof` vs `p2/decode/gate2` = gval 169/169, pdev 112/112, gtrain 473/473 equal, 0 differs)
- Files (worktree, to copy into the main tree after 2.3 ends): new `lab/granular/det/grupos/fast.py` (943 lines), `predict.py` (+14: `FAST =
  True`; `False` = the old code), `det/puntillos/digits.py` (+8: `merge_pieces` pair search compiled, `digits.FAST`), `export_app.modules.txt`
  (+`lab.granular.det.grupos.fast`), new `lab/fast/decode_replay.py` (`capture`, `replay --impl old|new|both`), new
  `tests/test_fast_grupos_decode.py` (35 tests; 7 saved calls in `/mnt/ssd2/aimpromptu/ocr/fast/p2/decode/fixtures/`, skipped when missing).
- **70 % of `grupos.decode` is `lab/granular/grupos.py: find_grupo`** (14 % the `BeamImage` build, `palos._runs_of`). The subagent's edit of
  `grupos.py` was refused (outside its brief's file list), so `fast.py` holds a **copy of `find_grupo` / `_find` with compiled parts** (`FX.GRF`),
  used by `predict.finish` when `FAST`. Open point: two copies of `find_grupo` (a later change of `grupos.py` must be made in both, or the copy
  must become the only one).
- Compiled (numba `njit(cache=True)`, no fastmath, float32 kept float32): the line search `_lines` (with memos), `_fit_edges` points,
  `Straight.at/prof/profs`, `_turn` (numpy's pairwise sum reproduced), the run histogram of `bar`, short medians, `_runs_of` / `BeamImage`,
  `peaks`, `palo_end` / `stem_run`. Left in Python: `np.polyfit`, `beam_support`, `_packs`, `_stubs`, `_levels`, `_joined`, `_foreign`, cv2.
- Replay: 280 calls of 15 pages (base 78, enlarged 77, scene6 5, scene7 120), old and new both 280/280 equal (strict deep equality and pickle).

| kind | calls | old s | new s | x |
|---|--:|--:|--:|--:|
| base | 78 | 33.02 | 14.22 | 2.32 |
| enlarged | 77 | 67.29 | 22.33 | 3.01 |
| scene6 | 5 | 2.88 | 0.86 | 3.34 |
| scene7 | 120 | 12.28 | 4.47 | 2.75 |
| total | 280 | 115.5 | 41.9 | **2.76** |

- Profile Op. 2 p9-11 (GPU full, 2 threads, cores 26-31): wall 82.6 -> 53.8 s (27.5 -> 17.9 s a page), `grupos.decode` 43.7 -> 14.5 s; anns
  12/12 equal. Gate: gval 20, pdev 22, gtrain 140, every crop equal.
- Numba: cold compile 6.8 s on the first decode; warm on-disk cache 0.6 s first call. Cache in `det/grupos/__pycache__/` (~1 MB), keyed on the
  source path and mtime: **the app's Docker image needs `NUMBA_CACHE_DIR` on a writable (ideally persistent) folder, or a warm-up decode at
  start** (2.7). A recursive njit with `cache=True` segfaulted when loaded from cache: none is used.
- `tests/test_pdf_piece_networks.py::test_the_copy_of_the_reader_is_the_lab_s` fails until `export_app.py write` (2.7).
- Step 7 findings (cProfile, 3 pages; not changed): `figuras.ink` `ledgers` / `ledger_response` 11.4 s cum (32k calls, 192k lambdas; also the root
  of the adornos cost `unit_of_grupo` 5.6 s): vectorise or memoise; `pentagramas.find_all` 7.6 s (`_sets_in` 4.9 s, triple loop, 144k `_grid`,
  polyfit inside); torch `max_pool2d` peaks of all decoders 2.8 s over 1 865 calls (one shared numba `peaks`); `deepcopy` 6M calls;
  `np.polyfit` 100k calls 5.3 s; `tiles.line_thickness` 9.1 s; `octavas.decode` 0.9 s (leave).
- Replay data `/mnt/ssd2/aimpromptu/ocr/fast/p2/decode/replay/` 15 GB (to delete at the end of the phase).

- 2026-12-14 ~17:30: the 2.4 subagent continues in the worktree: 2.2 (ensemble mean on the GPU, one copy) and the next CPU decoders
  (`figuras.ink` ledgers, a shared compiled `peaks`, `pentagramas._sets_in`, `tiles.line_thickness`); 2.3 runs in the main tree (cores 16-25).

### 2.3 No repeated work (done, Sonnet, main tree; checked by the orchestrator: `gate same scene9-proof` vs `p2/reuse/gate` = 169/112/473 equal, 0 differs)
- Files: new `lab/granular/scene/reuse.py` (in `lab/granular/`, not `lab/fast/`: `export_app.target()` maps only `aitu_ocr.*` and
  `lab.granular.*`, so **every module the app needs must live under `lab/granular/` or `aitu_ocr/`** — also true for `lab/fast/pool.py` in 2.7),
  listed in `export_app.modules.txt`; `scene/scene.py` (`Scene.memo`, `hold_maps(on)`; `gdet.raw` wrapped after `_guard_big_raw`, a hit skips the
  lock and the card); `scene9/linea.py` (`hold_maps` around the first read and the staff stage, released in `finally`); `fix/adornos/zoom.py`
  (`read_part` reads the native-scale `G0` of a tile once, a deep copy per scale); new `tests/test_fast_reuse.py` (11 tests).
- Reused: the Grupos maps of the línea and of its 1.35 enlargement on the staff re-read (key = shape, dtype, blake2b of the content; at most 4
  items; cleared per línea); the scene7 native `G0` per tile (1 read instead of 3). Switch `reuse.ENABLED` or `AITU_REUSE=0` (inherited by
  the pool); `reuse.VERIFY=True` checks that no decode writes into a stored map (a hit returns the same arrays).
- Only 1 of 217 bench líneas takes the staff re-read (Liszt rhapsodies_ii p66 l1, ~1 s saved). Other detectors' forwards not cached (0.01-0.05 s
  a línea, staff-dependent). scene6 zoom: every read is a distinct input, nothing to reuse. Adorno zoom still rebuilds `enlarge` + `Ink(tile)` per
  scale (needs `det/adornos/predict.py`; not measured).
- Gain small: profiler 10 pages (1 process) ~2 % (231.6 -> 226.6 s; 411 -> 309 decode calls); pool 6x1 on the bench 195.1 -> 189.1 s (4.88 ->
  4.73 s a page, ~3 %, same session; the machine was warmer than in 2.1). Gate: gval 20, gtrain 140, pdev 22, every crop equal.
- `gate run` has no big lock: with 6 workers + the other subagent, 12 líneas hit a physical GPU OOM; re-run with `--resume --workers 2`, equal.

### 2.2 and 2.4 follow-up (done in the worktree, Sonnet; checked: `gate same scene9-proof` vs `p2/decode/gate3` = 169/112/473 equal, 0 differs)
- **2.2** `grupos.predict.Detector.raw`, switch `GPU_MEAN = True`: members added on the GPU in the same order with in-place float32 adds, divided
  by a 0-d tensor on the card (a Python scalar divisor becomes a multiply by the reciprocal: not exact). Proof: 90 real línea images (base and
  enlarged), every map same dtype, shape and bytes. `raw()` 0.179 -> 0.069 s an image; D2H 3x less; peak GPU memory slightly lower (2.50 vs 2.58 GB).
  Batching across líneas not done (the GPU is ~90 % idle).
- **Next CPU decoders**, each behind a `FAST` switch and proved on real captured inputs: `figuras.ink` `ledger_response` compiled (new
  `det/figuras/fast.py`; order-1 interpolation in the exact scipy summation order; outside points still scipy) and `ledgers` memoised per image (key
  includes the class: `scene/ledger.py: strict()` shares the Ink `__dict__` with a subclass); one shared compiled `peaks` for alteraciones, claves,
  puntillos (incl. its 5x5 `neg` map) and silencios (torch fallback for non-float32 / NaN); `pentagramas._sets_in` compiled (small gain: find_all
  3.10 -> 3.04 s; the rest is `_candidates`, `_tracks_to_items`); `lab/granular/tiles.py` `line_thickness` walk compiled. Not done: the strict ledger
  response of `scene/ledger.py` (scipy), `np.polyfit`, `deepcopy`.
- Profile Op. 2 p9-11 (GPU full, 2 threads): **82.6 s (old) -> 53.8 s (decode) -> 40.6 s (13.55 s a page)**; anns 12/12 equal; GPU 89 % idle.
  Per item: grupos.raw 6.97 -> 3.20, puntillos 4.05 -> 2.29, alteraciones 2.00 -> 1.04, claves 1.37 -> 0.80, adornos.build 2.83 -> 1.28,
  assemble 2.15 -> 1.06 s.
- **Merged into the main tree by the orchestrator** (~19:10): the worktree's 13 files copied (none of them touched by 2.3), the module list merged
  (+`lab.granular.scene.reuse`, `det.figuras.fast`, `det.grupos.fast`, kept sorted); `test_fast_*` all pass on the merged tree (1 skipped);
  worktree removed. The combined chain (2.2 + 2.3 + 2.4) is proved again in 2.6.

### 2.6 Several workers for a whole book, and the 2.5 measurement (done, Sonnet; checked by the orchestrator: test150 `same` 865/865 equal; combined gate `same` 169/112/473 equal)
- **Combined proof** (2.2 + 2.3 + 2.4, `reuse.VERIFY=True`, GPU, 3 workers): gval 20, gtrain 140, pdev 22; crops byte-equal 190/190, 642/642,
  133/133 (1 box noise in gtrain, as the proof); no write into a shared map. `/mnt/ssd2/aimpromptu/ocr/fast/p2/final/gate`.
- `lab/fast/pool.py`: big lock and empty cache are now the defaults (`--no-big-lock`, `--no-empty-cache`); `--gpu-slots K` (1 = Lock,
  K > 1 = Semaphore; only on cuda). `test_fast_pool.py` + `test_fast_reuse.py` 25 passed.

Speed bench, GPU, threads 1, cores 16-31 (all E-cores):

| run | wall s | s a page | startup s | busy cores | occupation | lock wait | GPU util mean | GPU peak | max C | same |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|---|
| N=8 slots 1 | 87.2 | **2.18** | 11.4 | 6.9 | 93 % | 8.9 % | 65 % | 14.8 GB | 93 | 217/217 |
| N=8 slots 1 (repeat) | 87.5 | 2.19 | 11.4 | 6.9 | 93 % | 8.9 % | 69 % | 15.8 GB | 94 | 217/217 |
| N=8 slots 2 | 86.4 | 2.16 | 11.9 | 7.2 | 92 % | 3.1 % | 67 % | 14.5 GB | 94 | 217/217 |
| N=9 / 10 / 12 | killed by the heat guard (97 / 99 / 96 C in the first ~20 s) | | | | | | | | | |

- **The 150-page test** (Schubert `Klavierstucke_i.pdf` p1-153, N=8, slots 1, `--second-pass`): **298.7 s = 4.98 min, 1.95 s a page**
  (+5.2 s startup), 9.9x the baseline (49.3 min); 865 líneas, 0 failed, 0 OOM; second pass 5.2 s, 1 369 problems (= baseline); worker
  occupation 99 %, 7.2 busy cores; GPU util 80 %, peak 16.8 GB; temperature mean 81 C (per-minute 78-84), 14 of 149 two-second samples above
  90 C, one at 95.0 C.
- One page alone (Chopin Op. 2 p9, 4 líneas): 5.2-5.7 s (2.1: ~10 s; baseline 24.8 s).
- Cold start (8 workers): 13.1 s with a warm numba cache, 20.9 s cold (each worker compiles at the same time).
- **2.5 judgment (no code):** the CPU is the limit at N=8 (occupation 93-99 %); 2 GPU slots cut the lock wait 9 % -> 3 % and changed nothing.
  CUDA graphs fit badly (one width per línea); `torch.compile` / `channels_last` move floats and could save at most ~0.2 s a page. Not done.
  The Grupos passes hold the lock 67-76 % of the wall: around N=11-12 one slot would saturate.
- **Heat:** the package sensor jumps 65 -> 99 C in 2 s under a burst; a single-sample 95 C guard blocks N > 8 although the mean of an N=8 run
  is ~80 C. A guard on a rolling mean was not added (the subagent's attempt was refused: out of its brief). Open point for Phase 5's load test.
- **For the app:** the backend holds ~11 GB for the transcription model when it runs; 8 workers peak at ~15-17 GB, so with the backend's model
  loaded only ~5-6 workers fit (estimated ~3 s a page). Phase 5 decides the defaults with the real backend.

### 2.7 Copied to the app (done, Sonnet; checked by the orchestrator: `test_fast_*` + `test_pdf_piece_*` 127 passed, 7 skipped without weights; `test_pdf_piece_networks.py` with `AITU_OMR_MODELS` 11 passed, incl. the copy-equals-lab test)
- App not running at the start (no aimpromptu container, no host uvicorn). `export_app.py trace` (one CPU page): 165 modules, the list unchanged
  (it already held the three new modules); `write` rewrote `src/aitu_backend/ocr/{core,granular}` (every file: the header's lab commit).
- **The pool has one source:** `src/aitu_backend/pdf_piece/pool.py` (the run-time `Pool`, `app_prep` / `app_read` = what `Reader.page` did;
  defaults `aitu_backend.ocr.granular.scene9.linea:Chain`); `lab/fast/pool.py` is the lab CLI + a thin `Pool` subclass with the lab's strings.
- `pdf_piece/worker.py`: the child still pins itself to the job cores first, then runs a `Pool`; stdout `cores ...`, new `workers <n>`, `page <p>
  <done> <total>` in order; the same JSON of `Linea`s. `reading.py`: same `read_pdf` signature, `PdfReading.workers`, sets `NUMBA_CACHE_DIR`
  for the child. `networks.py`: `gpu_free_gb`, `threads_for`, `workers_for`, `GPU_WORKER_GB = 2.0`, `GPU_HEADROOM_GB = 1.5`.
- **Settings** (`config.py`): `AITU_OMR_GPU_WORKERS` (default 8), `AITU_OMR_CPU_WORKERS` (default 1), `AITU_NUMBA_CACHE_DIR` (default
  `numba-cache` beside the OMR models folder: `/home/app/numba-cache` in the container, `/mnt/ssd2/aimpromptu/home/numba-cache` on the host;
  None -> numba's own place when not writable). GPU: N = min(setting, (free GB - 1.5) // 2, job cores), 1 thread each, big lock + empty cache;
  on an empty card N = 8, with the backend's 11 GB transcription model loaded the formula gives 5 (computed, not run). CPU: 1 worker x 4
  threads (as before). No `compose.yaml` / Dockerfile change needed.
- End to end (`reading.read_pdf`, no DB), Chopin Op. 2 p9-11 on the GPU: **12/12 líneas byte-equal to the lab baseline; 20.0 s warm (08's app:
  92 s), 28.1 s cold numba cache**; p9 alone 12.0 s warm, 18.1 s with 1 worker; CPU device p9 149.7 s, 4/4 equal. No process left after any run.
- Backend suite on the CPU with the weights set: 1762 passed, 3 skipped (two MuScriptor tests, `test_pmn`: no local data). New
  `tests/test_pdf_piece_pool.py` (12) + `tests/pdf_piece_fakes.py`.
- Not run: a real-chain stop on the GPU (the fake reader's stop test passes), the app inside Docker, CPU workers > 1.

## 4. Result of the phase

| Measure | Phase 1 baseline | Phase 2 | Gain |
|---|--:|--:|--:|
| Speed bench, GPU warm, s a page | 20.25 (1 process) | **2.18** (8 workers x 1 thread) | 9.3x |
| 150-page test | 49.3 min | **4.98 min** (1.95 s a page) | 9.9x |
| One page alone (Op. 2 p9) | 24.8 s | 5.2-5.7 s (lab), 12.0 s (app, incl. start) | 4.5x |
| Op. 2 p9-11 in the app | 92 s (08) | 20.0 s | 4.6x |
| CPU, one page | 167 s | ~150 s | small |
| Accuracy gate | gval 20, gtrain 140, pdev 22 | the same, every crop byte-equal | - |

- **The plan's goal (150 pages in 5 minutes) is met on the GPU with the same reading**, when the card is free (8 workers need ~15-17 GB).
  With the backend's transcription model loaded only ~5 workers fit (estimated ~3 s a page).
- Open points: (1) two copies of `find_grupo` (`lab/granular/grupos.py` and `det/grupos/fast.py`); (2) the 95 C single-sample heat guard blocks
  N > 8 (mean ~80 C at N = 8): a rolling-mean guard for Phase 5's load test; (3) the CPU path is still ~150 s a page (the networks: Phase 4's
  INT8 / ONNX / single member); (4) the rest of the CPU work (strict ledger scipy, `np.polyfit`, `deepcopy`, `pentagramas._candidates`);
  (5) the app reads with live segments (195 critical on the three sets, not 182): unchanged, a reading change for Phase 4 or the user.
- Data: `/mnt/ssd2/aimpromptu/ocr/fast/p2/{pool,decode,reuse,final}/` (the 15 GB replay folder deleted; `decode/fixtures/` kept for the tests).
