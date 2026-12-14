# 09: second consultation of GPT-6.2 Astra (2026-12-14, task 1.5)

Asked through `codex exec -m gpt-6.2-astra -c model_reasoning_effort=high -s read-only` with the brief below, after the baseline of task 1.4. The local sandbox failed again, so Astra read the GitHub `master` copy of the reader (the same reader code as the local branch) and the numbers of the brief. Its answer is kept as it came; it is an opinion, not a measurement. Only AI agents read this file.

## The brief

> # Consultation 2: rank the speed work of a piano-sheet OCR reader from its measured profile
> 
> You are consulted for your opinion only. Do not edit anything. You may read the repository read-only (folder `aitu-backend/ocr/lab/granular/`, the lab source of the reader; if the local sandbox fails, the GitHub `master` copy has the same reader code; the new profiler files `aitu-backend/ocr/lab/fast/` are only local). Answer in English, in at most ~1500 words, as concrete ranked lists with expected gains in seconds per page on the numbers below. Separate what you checked in the code from what you assume.
> 
> ## The system (you saw it in consultation 1; short reminder)
> "Scene-9" reads a printed piano page: classical-CV segmenter (page -> staffs -> líneas), each línea drawn at 24 px per staff space, a base read with ~10 small PyTorch detectors (`lab/granular/scene/scene.py` `Scene.read`/`detect`; detectors `lab/granular/det/<name>/predict.py`), then fixes: staffs completion (`fix/pentagramas`), scene6 (grupos, zoom tiles, parity), scene7 (adorno zoom), scene8 (frame, figuras, signs), scene9 (small notes, signs), the text reader writing one annotation per línea; then a second pass over all líneas. One process, líneas one after another. Today in the app: a child process per job, GPU memory capped at 4 GB by `Scene`.
> 
> ## Measured profile (2026-12-14, RTX 4090, torch 2.13 + CUDA 13, 1 process, 4 threads on cores 16-19; the GPU shared only with an idle 386 MB process)
> The speed bench: 40 pages, 218 líneas, 30 PDFs, 9 composers, light to dense. Warm = weights loaded before.
> 
> | Run | Page time |
> |---|---|
> | GPU warm, no profiler hooks | **20.25 s a page** (3.72 s a línea) |
> | GPU warm, full profiler (a sync after each forward) | 20.84 s a page |
> | GPU cold (fresh process per page set, imports 0.9 s, weights 1.1 s) | 21.23 s a page |
> | 150-page test (Schubert Klavierstücke I, 153 pages, warm, GPU) | **19.34 s a page: 2 959 s = 49.3 min** for 865 líneas (3.42 s a línea), 0 failed; second pass 5.2 s |
> | CPU warm, 10 pages of the bench, 4 threads | ~41.5 s a línea (dev run, Op. 2 p9; the bench run is in progress) |
> 
> Full-profile GPU run, 833.7 s wall for 40 pages (inclusive seconds; share of wall):
> - **GPU busy (sum of CUDA-event forward times) 40.6 s = 1.0 s a page; GPU idle 95 %.** 6 833 forwards. CPU seconds / wall = 1.28 (mostly single-threaded Python).
> - Device-to-host copies: **151 GB in 29.2 s** (grupos 106 GB); wait before copy 7.8 s.
> - **`grupos.decode` (pure Python decoding of the grupos maps): 310 s = 37 %** — base read 77 s, enlarged second scale ("grupos_enlarged") 158 s, scene7 adorno zoom 55 s (690 calls), scene6 zoom 16 s.
> - `grupos.raw` CPU part (outside forward and copy) 59 s; GruposNet forwards: 2 017 calls, one tile at a time, shapes 1x1x576x224, 1x1x608x224, 1x1x544x224, 1x1x960x368 (BF16 autocast), GPU 22 s.
> - Base read others (mostly CPU decode, forward ≤ 3 s each): puntillos 50 s (CPU 45), adornos 38 (CPU 37), octavas 29 (CPU 27), figuras.build 27, alteraciones 23, otros 20, assemble 19, claves 18, silencios 7.
> - `pentagramas.find_all` 41 s (CPU). scene6 34 s, **scene7 99 s (adornozoom 94)**, scene8 51 s (frame 18, figuras 21, signs 12), scene9 25 s (signs 21).
> - **AltNet in scene8/scene9 signs runs on the CPU**: forward wall 16.8 s with 0 GPU s (568 calls overall, 1x1x~400x400).
> - Segmentation 20 s (render 4.6, segment_image 14.7) + cut 8.3 s = 0.7 s a page. Second pass 1.1 s for all 30 PDFs. Writing (sound synthesis) 4.6 s.
> - Small nets: HeadNet 1 902 calls (39 429 items, 56x56), TipNet 864 calls (136x80), DigitNet 114 calls (28x28 batches of ~130).
> - Peak GPU memory 3.2 GB allocated; the 4 GB cap of `Scene` makes some big líneas fail with out-of-memory (1 of 218 on the bench; 2 of 754 benchmark líneas).
> 
> CPU (one línea, earlier dev run): 41.5 s a línea, forwards 86 % (GruposNet 89 s of 166 s for 4 líneas).
> 
> ## The accuracy facts that limit the work
> - Phase 2 must keep the **same reading** (byte-equal annotations on our gate: 965 benchmark crops, 754 líneas; ~20 min on 3 GPU workers).
> - Phase 4 may accept a **small loss** (critical rows ≤ +10 % per set: gval 20, pdev 22, gtrain 140 today; notas ≤ 0.002 lower).
> - **New: the reading is sensitive to tiny input changes.** Drawing the línea 0.05-0.1 % larger (rounded segmenter coordinates) changes 39 of 169 línea readings and moves gval from 20 to 24 critical rows (2 crops better, 4 worse). So any change of numerics (FP16, INT8, batching with padding, a different conv algorithm) may not stay byte-equal even when it is not worse.
> 
> ## The goal
> A page in 2-3 s at most (latency), a 150-page PDF in 5 minutes or less (throughput: 2 s a page end to end). Machine: i9 32 cores (only cores 16-31 for this, 4-6 threads per process; it reached 96 C with 2 CPU processes x 4 threads + other work, so ~12 busy cores is the safe limit), 62 GB RAM, RTX 4090 24 GB.
> 
> ## Questions
> 1. **Phase 2 (same reading)**: rank the work by expected seconds saved per page and by risk to byte-equality: (a) several pages/líneas in flight with CPU helper processes for the decoders (how many processes, how to share one GPU: one GPU-owner process feeding CPU decoders, or N full chains each with its own CUDA context?); (b) vectorizing or compiling (numba/Cython) `grupos.decode` and the other decoders — what output-equality traps to expect; (c) the ensembles averaged on the GPU and copied once; batching the grupos tiles; (d) avoid repeated work (the enlarged second scale, scene7 adorno zoom re-running grupos on 690 zoom tiles); (e) AltNet on the GPU; (f) channels_last / torch.compile / CUDA graphs. Which of these can stay byte-equal, and which will change floats? Give a target: with Phase 2 alone, what page time and 150-page time are realistic?
> 2. **Phase 4 (small loss allowed)**: given that the GPU is busy only 1 s a page, what is still worth doing on the networks (single member instead of ensembles, distillation, FP16, INT8, ONNX Runtime, lower resolution), and in what order? Which only matter for the CPU path?
> 3. Should the throughput goal (5 minutes for 150 pages) be reached mainly by parallel processes, and the latency goal (2-3 s a page) by faster decoders? What would you measure next to decide?
> 4. One warning list: what usually breaks in such a refactor.

## The answer

**I’d target five minutes per PDF with faster CPU decoders plus concurrent líneas. For 2–3 seconds on a single page, I’d also run that page’s líneas concurrently and keep the reader warm.** Eliminating every measured CUDA forward would recover only **1.02 s/page** in the serial run. Making `grupos.decode` four times faster would recover **5.81 s/page** across the base read and fixes.

**What I checked.** I read the reader on GitHub `master`. Local sandbox access failed, so I used your profiler numbers and did not verify the local hooks. `Scene` already supports off-process Grupos decoding, submits the base and enlarged reads before several independent detectors, and by default shares the 1.35× result between Figuras and Adornos. The existing lab runner uses a spawned process pool and passes NumPy maps as task arguments. I would reuse those dependencies and measure the cost of serializing the maps before adopting that transport for Scene-9. [Scene](https://github.com/DavidAmat/aimpromptu/blob/master/aitu-backend/ocr/lab/granular/scene/scene.py) · [Lab runner](https://github.com/DavidAmat/aimpromptu/blob/master/aitu-backend/ocr/lab/granular/scene/run.py)

### Phase 2, ranked

The ranges below are engineering estimates. Item 1 estimates **throughput**. The others estimate **warm, serial page savings** against the current reader. Several cover the same work.

| Rank | Change | Expected gain and equality risk |
|---|---|---|
| 1 | Run independent líneas concurrently | **8–12 s/page of throughput improvement** if two or three warm full-chain workers deliver 1.7–2.5× sustained scaling. Low equality risk with identical inputs, model settings and ordered writes. Start with **two full chains × four threads** as the cheap baseline. Compare with **one GPU owner, four single-thread CPU helpers, four líneas in flight**, then six helpers. Give helpers the other CPU-heavy stages too. An owner that still runs most Python decoders serially will bottleneck. Prefer the owner if it wins end to end or resolves memory pressure. Keep measured busy cores under 12. |
| 2 | Compile the hot loops in `grupos.decode` | **3.9–5.8 s/page** at 2–4× whole-decoder speedup on its 7.75 s/page. Best serial investment. Profile the link-pair scan, intervening-tip scan, stem walks and hypothesis search on saved maps. Start with array-based inner loops in Numba or Cython, preserving traversal order and disabling fast math. Moderate equality risk. [Grupos decoder](https://github.com/DavidAmat/aimpromptu/blob/master/aitu-backend/ocr/lab/granular/det/grupos/predict.py) |
| 3 | Optimize the remaining CPU routines | **1.5–3 s/page** if the selected routines yield that much *exclusive* time. Start with Puntillos, staff finding, Adornos and Octavas. Their reported CPU or stage totals are about **1.13, 1.03, 0.93 and 0.68 s/page** respectively. Sample inside them before choosing loops to compile. Exact reuse of image-derived arrays is lower risk than rewriting decision logic. |
| 4 | Average Grupos ensemble maps on GPU | Budget **0.3–0.8 s/page** including host arithmetic. Assuming three members, one transfer per averaged map removes about **71 GB** over the bench, worth **0.34 s/page** at the observed average copy rate. The code applies sigmoid/softmax per member, then adds FP32 maps in member order and divides on CPU. Reproduce that sequence explicitly and byte-compare maps, especially division. Averaging logits changes the model. [Grupos `raw`](https://github.com/DavidAmat/aimpromptu/blob/master/aitu-backend/ocr/lab/granular/det/grupos/predict.py) |
| 5 | Reuse identical scene7 tile reads | **Tentatively 0.1–0.5 s/page**, before decoder acceleration. `read_part` loops over scales for the same tile. `detect` accepts a cached `G0` but recomputes it when omitted. Cache that native-scale result per tile after verifying consumers leave it intact. The enlarged `G1` differs by scale. The full-línea 1.35× decode already serves two consumers, so its **3.95 s/page** is not an available duplicate saving. [Zoom loop](https://github.com/DavidAmat/aimpromptu/blob/master/aitu-backend/ocr/lab/granular/fix/adornos/zoom.py) · [Adornos detector](https://github.com/DavidAmat/aimpromptu/blob/master/aitu-backend/ocr/lab/granular/det/adornos/predict.py) |
| 6 | Move signs AltNet to GPU | **0.15–0.35 s/page** estimated, **0.42 s/page** gross forward ceiling. The signs reader explicitly selects CPU and disables autocast. Try GPU FP32 first. Expect float differences and require the annotation gate. [Signs reader](https://github.com/DavidAmat/aimpromptu/blob/master/aitu-backend/ocr/lab/granular/fix/signs/small.py) |
| 7 | Batch tiles or tune GPU execution | Budget **0–0.3 s/page per experiment**, with overlapping gains. Grupos forwards total **0.55 s/page**. Try exact-shape batches first. Even equal-shape batching can change convolution results. Extra padding can also change edge predictions. `channels_last` can select other kernels and `torch.compile` can fuse arithmetic. CUDA graphs replaying identical kernels on fixed shapes offer the lowest numerical risk here. Measure launch gaps first. [PyTorch numerical accuracy](https://docs.pytorch.org/docs/stable/notes/numerical_accuracy.html) |

**Phase 2 planning target.** Assuming the decoder gains above, I’d budget **10–14 s/page warm and serial**, **4–7 s for an isolated warm page** with its líneas in flight, and **2–3 s/page sustained**, or **5–7.5 minutes for 150 pages**. Five minutes is the optimistic end. Your profiled CPU demand is roughly **26.7 core-seconds/page**. Even perfect distribution over 12 busy cores gives **2.22 s/page** at today’s CPU cost, before contention. Parallelism alone is a poor bet. For isolated app requests, the quoted imports and weight loading already consume about **2 seconds** when the child starts cold.

### Phase 4, ranked

1. **Test selective zoom first.** Replay annotations with one scene7 scale omitted, measuring lost votes and changed figures. Then test a conservative trigger for the full-línea enlarged read. Avoiding half today’s enlarged decodes is worth **1.98 s/page** in decode alone, or **0.50 s/page after a 4× decoder speedup**. The entire scene7 adorno zoom costs **2.35 s/page** today. Its scale votes affect figure selection.
2. **Test the best single Grupos member, then distill if accuracy requires it.** Three members reduced to one would save about **0.37 s/page of GPU forward time**, plus any remaining per-member transfer and host work. The merged map still needs decoding. On CPU, network work dominates. Using the four-línea dev sample and 5.45 líneas/page, halving Grupos forward time alone would save roughly **61 s/page**. That is an extrapolation from one score.
3. **Prioritize ONNX Runtime and calibrated INT8 on CPU.** Benchmark Grupos first with the actual shapes and thread limit. On GPU, BF16 is already active for Grupos. FP16, INT8 and a runtime change rank below zoom and ensemble reduction unless the concurrent run develops a GPU bottleneck. Even doubling *all* GPU forward speeds saves only **0.51 s/page** at today’s serial baseline.
4. **Try lower resolución last.** It could reduce both map size and decoding cost, but the observed resize experiment already exceeds the gval allowance. Evaluate each change and the final combination against critical-row ceilings **22 / 24 / 154** and the **0.002 notas** limit.

### Next measurements and warnings

1. Run the same 40 pages hook-free across the worker configurations. Record isolated-page p50/p95, sustained pages/s, queue waits, map IPC bytes/time, peak reserved VRAM, failures and sustained CPU temperature. Confirm the winner on all 153 pages including startup and second pass. CUDA forward events omit transfers and other device activity.
2. Replay frozen maps and compare intermediate ordered candidates. Preserve plateau enumeration, stable ties, first-match wins, Python rounding, dtype promotion and threshold inclusivity. Then require byte-equal annotations on all **965 crops / 754 líneas**. Count OOMs explicitly and establish reference output for previously failing líneas.
3. Bound queues by **bytes**. Use shared-memory buffers if pickling is material, and retain each buffer until its consumer finishes. Scene7 mutates `det.scale` inside its loop, so overlapping calls on one detector can race. Preserve línea order and the PDF second-pass barrier. Raise the owner’s memory allowance with measured headroom and check the zoom loader too, since it reapplies a process-wide GPU cap. [Zoom loader](https://github.com/DavidAmat/aimpromptu/blob/master/aitu-backend/ocr/lab/granular/fix/adornos/zoom.py)