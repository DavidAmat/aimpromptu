# 09: first consultation of GPT-6.2 Astra (2026-12-14)

Asked through `codex exec -m gpt-6.2-astra -c model_reasoning_effort=high -s read-only` with the brief below (GPT-6.3 Astra is refused by Codex with a ChatGPT account). The local sandbox could not start, so Astra read the `master` copy of the repository on GitHub (the same code as the local `master` of 2026-12-13). Its answer is kept as it came; it is an opinion, not a measurement. Only AI agents read this file.

## The brief

> # Consultation: make a piano-sheet OCR reader 10-15x faster, and split big PDFs into works
> 
> You are consulted for your opinion only. Read code if useful (read-only); do not edit anything. Answer in English, in at most ~1500 words,
> with concrete, ranked recommendations and rough expected gains. Separate what you checked in the code from what you assume.
> 
> ## The system today
> Repository: aimpromptu (this folder). A printed piano score PDF is read by "scene-9", a chain of our own small PyTorch detectors:
> - Code: `aitu-backend/src/aitu_backend/ocr/` (a generated copy of the lab `aitu-backend/ocr/lab/granular/` and `aitu-backend/ocr/aitu_ocr/`).
>   Entry: `ocr/reader.py` (`Reader.page`) -> `ocr/granular/scene9/linea.py` (`Chain.scene`, `read_linea`, `cut_lineas`).
>   The base read: `ocr/granular/scene/scene.py` (`Scene.read_cut`). Detectors: `ocr/granular/det/<name>/predict.py`.
>   App job: `aitu-backend/src/aitu_backend/pdf_piece/{reading,worker,piece}.py` (one child process per job; líneas read one after another).
> - Steps per page: segmenter (pages -> staffs -> líneas, classical CV) -> each línea cut at 24 px per staff space -> base read with ~10
>   detectors: grupos (beams/heads; ensemble g234 = 3 nets, run at 2 scales: "grupos_net" and "grupos_big_net"), silencios (ensemble of 3),
>   claves (2), octavas, alteraciones, figuras (3 parts), puntillos (+digits, numclf), adornos, otros (trills; 3 runs + alt) -> fixes:
>   staffs completion (re-reads the línea when a staff is added), scene6 (grupos, zoom tiles on dense parts, adornos, parity), scene7
>   (subgrupos, adorno zoom, heads, ornament), scene8 (frame, figuras, signs), small-notes chain -> a text reader -> second pass.
>   JSON round trips between stages. Weights: 22 files, 137 MB in total.
> - Measured: GPU (RTX 4090) about 30 s a page (5-6 líneas a page), CPU about 20-40 s a línea. CPU base read of one línea (no fixes):
>   grupos_net 4-6 s, grupos_big_net 7-11 s, silencios 1.3-1.9, claves 1.4-2.0, alteraciones 1.4-2.0, otros 1.5-2.0, puntillos 1.0-1.5,
>   octavas 0.5-0.8, figuras/adornos 0.2-0.3, total 19-28 s. An earlier, shorter chain reached 1.21 s a línea on the GPU with pages in
>   parallel and a shared grupos read; the later fixes (scene 6-9) and the app's sequential child brought it to ~5 s a línea.
> - Machine: Ubuntu, 32 cores (i9; heats fast: we limit CPU jobs to cores 16-31), 64 GB RAM, RTX 4090 24 GB (another service holds ~11 GB
>   at times), torch 2.13 + CUDA 13, onnxruntime installed (no TensorRT, no OpenVINO).
> 
> ## Goals
> 1. A page in 2-3 s at most; a 150-page PDF in 5 min or less. Small, non-critical accuracy losses are acceptable for a dramatic gain,
>    measured on our benchmark (critical errors per crop must not rise noticeably).
> 2. Big PDFs (collected works, up to ~460 pages; 272 PDFs, 8 167 pages; almost none have a text layer) are first split into works:
>    a "skeleton" of the works (title, subtitle, opus/number, a big number before the first línea, the end of a work: final double bar,
>    blank space, the next work's heading; also the file name like `nocturne_op32_no2.pdf`), so each work can go to its own worker and
>    become its own piece with its own title (only what is printed), and later be filed in a library tree by composer and genre
>    (Mazurkas, Polonaises, Nocturnes, Waltzes, Concertos, Variations...).
> 
> ## Questions
> A. Speed: rank the techniques worth trying for this pipeline, with expected gain and risk: batching líneas/pages per detector,
>    pipelining CPU stages against GPU stages, several workers (processes) on CPU and GPU, merging the 2 grupos scales or distilling the
>    ensembles into one net, fp16/bf16/channels_last, torch.compile / CUDA graphs, ONNX Runtime or TensorRT (CUDA EP / TensorRT EP),
>    INT8 quantization (GPU and CPU), pruning, lower input resolution, skipping fixes on easy líneas, caching weights in a long-lived
>    worker, vectorizing the Python post-processing (decoders). Which order would you do them in, and what would you measure first?
> B. The work skeleton: which text OCR / layout models (open, runnable locally on this machine, GPU or CPU) fit printed music title pages
>    and headings (e.g. PaddleOCR / PP-Structure, docTR, Surya, Tesseract, small VLMs such as Qwen-VL or Florence-2), and which signals and
>    rules would you combine to detect where a work starts and ends? How would you validate it cheaply?
> C. Anything you would warn us about (risks, what usually breaks).

## The answer

**I’d start with one GPU worker, several CPU helpers, and a trace of the full scene‑9 path.** The app already uses BF16 for grupos and shares the enlarged read. The clearest opportunity is that the GPU worker waits for CPU decoding and repeatedly transfers ensemble outputs to the host. I’d address those costs before changing recognition behavior.

**The five-minute target is the stricter one.** At 150 pages it allows **2.0 seconds/page end to end**, or roughly **0.33–0.40 seconds/línea** at 5–6 líneas/page, including splitting and writing. Your earlier 1.21 seconds/línea would still take 15–18 minutes if that was sustained throughput. Measure single-page latency and whole-book throughput separately. A 15× gain remains unproven.

## A. Speed, in recommended order

**What I checked.** I read the repository’s GitHub `master` copy because the local shell could not start. I could not verify local differences or run benchmarks. The app constructs one `Reader` per job, then loops over pages and líneas. The base `Scene` supports asynchronous grupos decoding, but scene‑9 constructs it without a decoder. Consequently, both `grupos_net` timers include synchronous decoding. `Detector.raw` already runs each grupos model under CUDA BF16 autocast, copies each output map to NumPy **for each ensemble member**, then averages on CPU. The 1.35× read already serves both figuras and adornos. [App worker](https://github.com/DavidAmat/aimpromptu/blob/master/aitu-backend/src/aitu_backend/pdf_piece/worker.py) · [Base scene](https://github.com/DavidAmat/aimpromptu/blob/master/aitu-backend/src/aitu_backend/ocr/granular/scene/scene.py) · [Grupos predictor](https://github.com/DavidAmat/aimpromptu/blob/master/aitu-backend/src/aitu_backend/ocr/granular/det/grupos/predict.py)

**Measure first.** On the same easy, dense, and poor-scan pages, time cold startup, segmentation/rendering, GPU forwards with CUDA events, device-to-host copies, CPU decode, staff rereads, each fix, second pass, and WAV/write. Record batch shapes, zoom-tile counts, peak VRAM, GPU idle gaps, and failed líneas. `Linea.seconds` starts after cutting, and the app’s reading timer excludes WAV/write. Benchmark with the other GPU service resident. All gains below are planning estimates, with overlapping benefits. [Reader](https://github.com/DavidAmat/aimpromptu/blob/master/aitu-backend/src/aitu_backend/ocr/reader.py) · [Piece writer](https://github.com/DavidAmat/aimpromptu/blob/master/aitu-backend/src/aitu_backend/pdf_piece/piece.py)

| Rank | Experiment | Expected gain and principal risk |
|---|---|---|
| 1 | Adapt the lab runner’s existing CPU decode helpers and page prefetch to scene‑9. Start with one persistent GPU owner, 2–3 pages in flight, and 2–4 single-thread CPU helpers on cores 16–31. Restore reading order before second pass. | **1.5–3× book throughput** if CPU waits dominate. Measure map serialization and sustained thermal clocks. Try a second GPU process only if the first still leaves gaps. Persistent weights mainly save startup on short works. [Lab runner](https://github.com/DavidAmat/aimpromptu/blob/master/aitu-backend/ocr/lab/granular/scene/run.py) |
| 2 | Average grupos probabilities/regressions on GPU in FP32, preserving the existing activation order. Transfer the averaged maps once. Batch same-detector inputs across líneas, starting at 2, then 4, bucketed by height and width. Crop outputs per item and check edge predictions. | **Approximately 3× fewer grupos map bytes transferred** for three members. Budget **1.2–2× on the affected stage** for batching if utilization is low. Large padded inputs can erase the gain. `Scene` sets a 4 GiB allocator cap, so measure actual headroom before increasing it. |
| 3 | Remove repeat work. Staff completion triggers a full reread on **extension as well as addition**. Test completing equivalent staff geometry before detection, or reusing image-only maps while rerunning staff-conditioned decoding. Profile grupos peak extraction/search and the deep copies plus JSON conversions between fixes. | Saves **one base read per affected línea** if geometry is equivalent. Optimize the hottest decoder loops first. Preserve tie ordering, JSON key types, and mutation isolation. The existing scene‑9 comparison is a good regression check. [Scene‑9 chain](https://github.com/DavidAmat/aimpromptu/blob/master/aitu-backend/src/aitu_backend/ocr/granular/scene9/linea.py) |
| 4 | Ablate zoom fixes individually. Gate expensive rereads using their existing candidate regions, small-head evidence, and staff uncertainty. Then benchmark the best single grupos member at **both** scales. If accuracy drops, distill the three-member teacher. Test selective enlarged tiles before dropping the second scale globally. | An equal-cost student removes roughly **two-thirds of ensemble forward work**. A fix consuming 40% of wall time and safely skipped 75% of the time yields **1.43× overall**. Missed ornaments and small heads are the main risk, including confident misses. |
| 5 | Compare BF16 with FP16 and `channels_last` on hot CNNs. Try `torch.compile` on tensor forwards, then CUDA graphs for stable buckets if launches dominate. Export one hot net to ORT CUDA with I/O binding. Check `get_available_providers()` and actual node placement. Trial TensorRT EP only after confirming compatible CUDA/cuDNN/TensorRT builds. | Budget **1.0–1.5× incremental on a hot forward** and allow for regression. Compilation, graph buffers, engine building, and shape churn matter on a shared card. [PyTorch tuning](https://docs.pytorch.org/tutorials/recipes/recipes/tuning_guide.html) · [ORT CUDA](https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html) · [ORT TensorRT](https://onnxruntime.ai/docs/execution-providers/TensorRT-ExecutionProvider.html) |
| 6 | For CPU fallback, test calibrated static INT8 on grupos first. Test GPU INT8 after a competitive FP16 baseline. Leave pruning and global resolution reduction last. | CPU INT8 might deliver **1.3–2× on supported convolutions**. Unstructured pruning can yield zero speedup on dense kernels. Going from 24 to 20 px/space removes 31% of pixels but changes the scale assumed by decoders and threatens dots, accidentals, and cue notes. [ORT quantization](https://onnxruntime.ai/docs/performance/model-optimizations/quantization.html) |

For every accuracy-changing step, predeclare an acceptable increase in **critical errors per crop**, compare paired outputs on held-out PDFs, and report a confidence interval clustered by PDF. Inspect dense and small-note subsets separately. Count failed or dropped líneas as failures. If the measured GPU forward time alone exceeds the page budget after batching, move distillation ahead of further scheduling work.

## B. Work skeleton

**Use the segmenter as the layout model first.** It already distinguishes `final`, `double`, and repeat bars. Cache page segments for the later music read. OCR the whitespace above the first system, unusually large inter-system gaps, and text-only pages. Re-render candidate text crops at higher resolution. This catches mid-page starts and avoids feeding thousands of noteheads to a text detector. [Segmenter bar rules](https://github.com/DavidAmat/aimpromptu/blob/master/aitu-backend/src/aitu_backend/ocr/core/segment/bars.py)

1. **Start with PaddleOCR PP‑OCRv5 mobile** detection plus the appropriate multilingual recognizer. Use **Tesseract on CPU** as the cheap baseline, with single-line mode for a heading and sparse-text mode for a title page. Compare exact opus/number and accented-title accuracy on your scans. [PaddleOCR models](https://www.paddleocr.ai/latest/en/version3.x/algorithm/PP-OCRv5/PP-OCRv5_multi_languages.html) · [Tesseract modes](https://tesseract-ocr.github.io/tessdoc/ImproveQuality.html)
2. **Use docTR as the challenger** if heading recognition disappoints. Try PP‑StructureV3 or Surya on ornate covers and contents pages if locating text is the failure. Surya’s weights have commercial-use conditions. Reserve Florence‑2 or Qwen2.5‑VL‑3B for ambiguous crops, and require visible evidence for every saved field. [docTR](https://github.com/mindee/doctr) · [PP‑StructureV3](https://www.paddleocr.ai/v3.3.1/en/version3.x/pipeline_usage/PP-StructureV3.html) · [Surya](https://github.com/datalab-to/surya) · [Florence‑2](https://huggingface.co/microsoft/Florence-2-base) · [Qwen‑VL](https://huggingface.co/Qwen/Qwen2.5-VL-3B-Instruct)

**Score boundaries between systems.** Strong evidence combines a centered title, subtitle, opus or oversized number immediately above the next system with a terminal bar, short final system, or extra whitespace before it. Suppress recurring running heads, folios, publisher marks, and contents listings. Treat tempo changes, Roman numerals, variation headings, and repeats as weak evidence individually. A concerto movement can have both a final bar and a new heading. Preserve movement/variation children under their work and flag ambiguous cases for review.

Store each work as a source-PDF span with first and last `(page, línea)`, printed fields, evidence boxes, and confidence. Give each work its own ordered second pass while sharing GPU inference. The current ingest defaults the project title to the filename stem. Keep `nocturne_op32_no2.pdf` as a matching hint, leave absent printed fields empty, and store inferred composer/genre separately for library filing. [Ingest and write](https://github.com/DavidAmat/aimpromptu/blob/master/aitu-backend/src/aitu_backend/pdf_piece/piece.py)

**Validate cheaply.** Label contact sheets for 15–20 *complete* books across editions, including single works, collections, concertos, and same-page transitions. Mark boundary systems and transcribe headings only. Hold out entire books. Report exact-system boundary precision/recall, false splits per book, missed works, printed-field exact match, and review rate. Reviewing every proposed split **and** a sample of unflagged transitions exposes both kinds of error before processing all 8,167 pages.