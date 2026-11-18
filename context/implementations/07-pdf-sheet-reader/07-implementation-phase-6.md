# 07, Phase 6: The reader in the backend

Date: 2026-11-17 and 2026-11-18. Audience: the agents of Phases 7 to 10 (technical). Status: **done**; decision point 6 taken by the user
(2026-11-18, section 6). Plan: [`07-plan.md`](07-plan.md) section 5; checklist: [`07-checklist.md`](07-checklist.md), Phase 6. Branch
`feat/07-pdf-sheet-reader`. The phase before: [`07-implementation-phase-5.md`](07-implementation-phase-5.md); the research's task 6.0:
research commit `f6f1c12`.

# 1. Summary

- **The copy (6.1)**: `copy_code.py --code` from research `f6f1c12`: 17 package files in `aitu-backend/src/aitu_backend/omr/`, 184 test files
  in `aitu-backend/tests/omr/` (958 tests, 30 golden pages), each folder with its `SOURCE` (the research commit and the SHA-256 of every file).
  No file was edited after the copy; a dry run of the copy again accepts the tree.
- **The networks and the device (6.2)**: the package already checks the fingerprints (`omr.models.check`, size then SHA-256) and chooses the
  device (`omr.models.choose_device`, the GPU when it has 5 GB free). The app's side is new, in `aitu_backend/pdf_piece/`:
  - `networks.py`: the folder (`config.omr_models_dir()`, `AITU_OMR_MODELS`), the check with plain-words errors, the device rule with
    `AITU_DEVICE`, one load per device for the life of the process, `release` of the GPU cache;
  - `reading.py` and `cpu_worker.py` (**the user's decision 6**): `read_pdf` reads on the GPU inside the backend when the GPU has room, and
    otherwise in a **child process tied to the efficiency cores 16-31 with 4 torch threads** (`AITU_OMR_CPU_CORES`, `AITU_OMR_CPU_THREADS`),
    with the progress page by page and a stop that kills the child.
  - 13 tests (`tests/test_pdf_piece_networks.py` 8, `tests/test_pdf_piece_reading.py` 5).
- **The tests (6.3)**: the 958 reader tests pass on the CPU in the backend container, the 30 golden pages included. The golden files are the
  research's own (`f6f1c12`), so the readings of the made-up pages equal the research's.
- **Time and memory (6.4)**, in a throwaway container of `aimpromptu-backend:dev`, on real pages (the research's Chopin PDFs, mounted
  read-only, nothing written in aimpromptu):
  - **GPU: 1.33 s per page** (1.12 to 1.68), the drawing from the PDF included; **20 of 20 pages give exactly the research's `notes.pmn`**.
  - **GPU memory: 4.84 GB at most** per page; the whole card peaked at **16 971 MiB of 24 564** with MuScriptor `large` loaded (11 106 MiB).
  - **CPU, cores 16-31, 4 threads (the setting chosen): 43 s per page** (39 to 47.5), 4 of 4 pages equal to the research's; the package at
    61 °C half of the time, under 80 °C nine tenths of it, **88 °C at most**, with no pause.
  - **The fast cores are not usable**: on all cores, 4 threads reach **100 °C** (the chip's limit) in 8 s, 8 threads in 26 s, 24 threads (the
    backend's default) at once.
- **The backend suite** on the CPU: **2 419 passed, 1 skipped** (1 448 before + 958 + 13).

# 2. The copy (task 6.1)

```bash
python3 /home/david/Documents/projects/music/poc-aitu-research/context/implementation-plans/02-reading-pdf-sheets/02c-port/copy_code.py \
  --app /home/david/Documents/projects/music/aimpromptu --code
```

- Research commit `f6f1c12a43336a8f737bc34e21ab5b617e2d292f` (2026-11-17 19:48, task 6.0). The script refused nothing: the app's `Note` has
  `trill_end` (Phase 4), the research tree was committed.
- One line still names the research, a comment (`staff_space.py:3`, "Moved from `aitu_research.scans.systems`"); no import of the research.
- Sizes: the package 652 KB (8 350 lines, `models.json`, `trill_templates.npz`, `README.md`), the tests 1.7 MB.
- The backend reloaded on the new folder with no error (nothing imports the package at start).

# 3. The networks, the device and the CPU reading (task 6.2)

**What the package does** (`aitu_backend/omr/models.py`, not changed): `check(folder)` compares each file's size and SHA-256 with
`models.json` and raises `ModelError`; `load(folder, device)` checks, loads the pair of image networks on the device and makes the text
detector the process's one (`textboxes.use`); `choose_device()` gives `cuda` when `torch.cuda.mem_get_info()` says 5 GB free (`GPU_ROOM_GB`),
else `cpu`.

**What the app adds** (the copy script replaces `aitu_backend/omr/` whole, so the app's code lives beside it, in `aitu_backend/pdf_piece/`):

| where | what |
|---|---|
| `config.py` | `omr_models_dir()` (`AITU_OMR_MODELS`, `None`: no reader; `compose.yaml` sets `/home/app/omr` since Phase 3); `omr_cpu_threads()` (`AITU_OMR_CPU_THREADS`, 1 to 64, default 4); `omr_cpu_cores()` (`AITU_OMR_CPU_CORES`, `16-31` or `0,2,4-7`, default `16-31`). In the docstring table |
| `pdf_piece/networks.py` | `folder()`, `check()` (`NetworksError` in plain words: what to set or copy again), `device()`, `load(on=None)` (one `Models` per folder and device, under a lock, logged), `release(nets)` (`torch.cuda.empty_cache()`), `loaded()` |
| `pdf_piece/reading.py` | `read_pdf(path, pages, space=, on_page=) -> PdfReading` (`reading`, `device`, `seconds`, `cores`, `threads`): `read_on_gpu` or `read_on_cpu` by `networks.device()`; `on_page(page, done, total)` with the page number; `ReadingError` |
| `pdf_piece/cpu_worker.py` | the child: `python -m aitu_backend.pdf_piece.cpu_worker <job.json>` |

**The device rule** (`networks.device()`): `AITU_DEVICE=cpu` (a laptop, a test) gives `cpu` and never asks the GPU; otherwise
`omr.models.choose_device()`: the GPU when it has 5 GB free, else the CPU. Unlike the transcription (which fails rather than run on the CPU),
the reader falls back on purpose (plan section 4.1): the same notes on both (section 5).

**The reading on the GPU** (`read_on_gpu`) runs in the backend's process with the networks loaded once (0.16 s, the SHA-256 of 38 MB
included) and `release` after, also after an error. `omr.reader` is imported only there: it loads OpenCV, pymupdf and scipy.

**The reading on the CPU** (`read_on_cpu`, the user's decision 6):

1. `networks.check()` first (a wrong file is said in plain words by the parent); one CPU reading at a time (`_cpu_lock`);
2. a job file in a temporary folder; a child `python -m aitu_backend.pdf_piece.cpu_worker` with `CUDA_VISIBLE_DEVICES=""`,
   `OMP_NUM_THREADS` and `MKL_NUM_THREADS` = the threads, `OPENBLAS_NUM_THREADS=1`;
3. the child ties itself to the asked cores that the machine has (`os.sched_setaffinity`; all its cores when it has none of them: a laptop)
   **before it imports numpy or torch** (its imports at the top are the standard library; `aitu_backend` and `aitu_backend.pdf_piece`
   import nothing at load), so every thread it starts stays there; then `torch.set_num_threads`, `models.load(..., "cpu")`, `reader.read_pdf`;
4. stdout lines `cores <list> threads <n>`, then `page <page> <done> <total>`; the parent calls `on_page`; when `on_page` raises, the
   parent kills the child and raises again; a non-zero exit raises `ReadingError` with the end of the child's stderr;
5. the `Reading` comes back as a pickle (written by the child just now; `Reading` pickles as it is).

Why a child process and not `torch.set_num_threads` in the backend: torch's threads are one setting per process (a transcription on the CPU at
the same time would get it too), the cores can be set only for threads not yet started, and a child can be stopped at once.

Checked: during a reading with the defaults, **all 22 threads of the child** have `Cpus_allowed_list: 16-31` (`/proc/<pid>/task/*/status`,
read every 0.2 s); 3 golden pages in 20 s, child start included.

**Tests** (13):

| file | tests |
|---|---|
| `test_pdf_piece_networks.py` (8) | no `AITU_OMR_MODELS` says what to set; an empty folder refused; the real files match; a copy with one byte changed (same size) refused by its SHA-256, nothing loaded; the device follows `AITU_DEVICE` and falls back to the CPU when the GPU has no room; the threads setting; the cores setting; one load per device |
| `test_pdf_piece_reading.py` (5) | the cores of the child (a laptop without 16-31); the device chooses the path; **a CPU reading in a child equals the reading in the backend's process** (frames text and `notes.pmn` of two golden pages), on the asked cores and threads, with the progress `(1,1,2), (2,2,2)`; a stopped reading kills the child; a failed child says why |

The tests that need the files skip without `AITU_OMR_MODELS`.

# 4. The tests (task 6.3)

```bash
docker exec -e CUDA_VISIBLE_DEVICES= -e NVIDIA_VISIBLE_DEVICES=void -w /work/aimpromptu/aitu-backend aimpromptu-backend-1 python -m pytest tests/omr
```

**958 passed, none skipped** (the container sets `AITU_OMR_MODELS`, so the golden pages and the text-box tests run). The slowest are the golden
pages, 1 to 2.5 s each. Note: the project's `addopts = "-q"` with another `-q` hides the summary line; use one `-q` or none.

The golden files are the ones the research made in task 6.0 at `f6f1c12` (the 8 files that changed there equal `phase-4-golden/` and
`phase-5-golden/`): equal readings on the CPU here mean equal readings to the research's, with the app's sheet of Phase 5.

# 5. Time and memory (task 6.4)

**How.** A scratch script (not kept; `speed.py` in the session's scratchpad) in a throwaway container of `aimpromptu-backend:dev` (`docker run
--rm`, the working tree read-only, the networks of `/mnt/ssd2/aimpromptu/home/omr`, the research's Chopin PDFs and its stored GPU readings
`experiments/02c-E01-package/out/read-gpu-book.jsonl`, both read-only). For each page: `pages.pdf_space` once per PDF (as the upload will),
`reader.read_pdf(path, [page], nets, space=...)`, the step times of `PageTimes`, `torch.cuda.max_memory_reserved()`, and the `notes.pmn` body
against the research's. Pages chosen at random among the 169 measured ones, plus a first page that warms the device and is not counted. The
machine claimed through kb-compute for each run; the backend idle, MuScriptor `large` loaded in it. The temperature: `sensors`, "Package id 0",
every second.

## 5.1 The GPU (20 pages, 7 283 notes)

| | all cores (as the backend) | cores 16-31 |
|---|---|---|
| per page, mean (min to max) | **1.33 s** (1.12 to 1.68) | 2.51 s (1.96 to 3.26) |
| drawing from the PDF | 0.07 | 0.10 |
| staff lines | 0.39 | 0.79 |
| networks | 0.32 | 0.41 |
| symbols | 0.41 | 0.85 |
| notes | 0.15 | 0.35 |
| same `notes.pmn` as the research | 20 of 20 | 20 of 20 |

The research measured 1.51 s per page without the drawing. Cores 16-31 are the efficiency cores of the i9-14900KF: the steps on the CPU take
about twice as long there. A reading on the GPU stays in the backend's process, on every core: those steps are short and single-threaded
mostly, and did not heat the machine (48 °C after the run).

`pages.pdf_space`: 0.13 to 0.23 s per page of the PDF on all cores; for a PDF of 100 pages, 13 to 23 s once per upload (Phase 7: compute it in
the job, not in the upload request).

## 5.2 The GPU memory next to the transcription model

- Per page, torch reserved **4.14 to 4.84 GB** (the research: 4.25 GB at most). `release` gives it back after the reading.
- The whole card (`nvidia-smi` every 0.5 s): 11 546 MiB before (MuScriptor 11 106, ComfyUI 386), **16 971 MiB at the peak**, of 24 564. The
  reader's process there had its own CUDA context (a few hundred MB); inside the backend it shares MuScriptor's.
- So with MuScriptor loaded and nothing else, the GPU has room (13 GB free, the rule asks 5). It has no room when the KB's models are on it or
  MuScriptor transcribes at the same time (its working memory during a transcription was not measured here): then the reading goes to the CPU.
  The peak 4.84 GB is close to `GPU_ROOM_GB = 5`; inside the backend the CUDA context exists already, so the margin is the context's size.

## 5.3 The CPU, and the heat

| run | per page | temperature |
|---|---|---|
| 24 threads (the backend's default), all cores | not one page | 91 °C in seconds, stopped |
| 8 threads, all cores (2026-11-17, stopped at 85 °C) | not one page | 90 °C, stopped |
| 4 threads, all cores (2026-11-18, stopped at 98 °C) | not one page | **100 °C after 8 s** |
| 8 threads, all cores (2026-11-18, stopped at 98 °C) | not one page | **100 °C after 26 s** |
| 6 threads, cores 16-31 (stopped at 85 °C) | not one page | 86 °C |
| 8 threads, cores 16-31 (paused at 80, stopped at 92) | not one page | 94 °C within one second |
| 4 threads, cores 16-31, paused at 80 °C, on at 70 °C (3 pages) | 40 to 47 s of work, 43 to 54 s with 15 pauses | 90 °C at most |
| **4 threads, cores 16-31, no pause (4 pages): the setting chosen** | **43.1 s** (39.2 to 47.5); networks 37 to 45 s | median 61 °C, 90 % of the time under 80 °C, **88 °C at most**, never 90 |

Every CPU run gave the research's `notes.pmn` (7 of 7 pages that ended).

**Why the fast cores heat so fast.** The board lets the chip draw 253 W with no time limit (`intel-rapl` long and short term both
253 000 000 µW: Intel's "Extreme" profile), and with a few cores busy the chip runs them at up to 6 GHz with a high voltage. 100 °C is the
chip's limit (TjMax), where it slows itself; Intel's specification allows it. The danger for this generation (13th and 14th, "Vmin shift")
is voltage, not heat; the microcode here is `0x133`, after Intel's fixes (`0x12B`, `0x12F`). The machine crashed once at 100 °C under 16
workers (a note of an earlier session), which points to instability more than to heat: a reason to stay far from the limit.

# 6. Decision point 6 (taken)

The plan (section 7): "The reader on the CPU while the transcription model holds the GPU, if the CPU time is too long for a page".

- 2026-11-17, raised: the CPU fallback as the plan says (torch's 24 threads) heats the machine past its limit.
- 2026-11-18, the user asked whether these temperatures are dangerous (section 5.3: within Intel's limit, the chip slows itself at 100 °C, the
  real risk of this generation is voltage) and chose **fewer threads on the CPU**; the measure then showed 4 threads on all cores reach
  100 °C in 8 s.
- 2026-11-18, the user chose: **a reading on the CPU runs only on the efficiency cores 16-31, with 4 threads, in a separate process**.
  Measured: 43 s per page, 88 °C at most, no pause. Built in `pdf_piece/reading.py` and `cpu_worker.py` (section 3).

The other options (GPU only and wait; a lower power limit for the whole machine) were not taken. A 10-page piece on the CPU takes about 7 min.

# 7. Notes for Phase 7

- **The job calls `pdf_piece.reading.read_pdf(path, pages, space=space, on_page=...)`** and builds `notes.pmn` and `sheet.f1` from
  `read.reading` (`omr.app.to_notes`, `to_frames`). Compute `space = pages.pdf_space(pages.open_pdf(path))` once in the job (13 to 23 s for
  100 pages) and pass it. One call per piece: the state goes from page to page.
- **The stop**: `on_page` raising stops both paths (on the CPU the child is killed at once; on the GPU after the page in progress).
- **The GPU queue**: a reading on the GPU should go through the GPU queue of `transcription/jobs.py` (`jobs.submit(gpu=True)`), one GPU job
  at a time, as a transcription. A reading on the CPU does not need the GPU queue; `read_on_cpu` lets one CPU reading run at a time. The
  device is chosen when the reading starts (`networks.device()`), so the job decides it before it enters a queue, or `read_pdf` inside a
  GPU job falls back to the CPU when another project holds the GPU.
- `models.load` sets the text detector for the whole process (`textboxes.use`); in the child it is the child's.
- `AITU_OMR_CPU_CORES` and `AITU_OMR_CPU_THREADS` are not in `compose.yaml` or `.env.example`: the defaults are this machine's choice
  (Phase 10 documents them in `pdf-reader.md`).
- The reader's readings here equal the research's, page for page (sections 4, 5): a fault found on a user's PDF is the reader's, and goes
  to the research (plan section 4.5).

# 8. Checks

| check | result |
|---|---|
| `copy_code.py --code` from `f6f1c12`; a dry run again | copied; accepted (no file edited) |
| `tests/omr` on the CPU, container | **958 passed** |
| `tests/test_pdf_piece_networks.py`, `test_pdf_piece_reading.py`, `test_config.py` | 20 passed |
| the backend suite on the CPU | **2 419 passed, 1 skipped**, 214 s |
| GPU, 20 real pages | 1.33 s per page, 20 of 20 `notes.pmn` equal to the research's, 4.84 GB at most |
| CPU, 4 real pages, 4 threads, cores 16-31, no pause | 43.1 s per page, 4 of 4 equal, 88 °C at most |
| the child's threads during a reading | 22 of 22 on cores 16-31 |
| black (`-l 100`) on the new and changed files | clean |
| `scripts/docs/check-links.py`, `check-names.py` | 0 broken links; the same findings as before the phase |

# 9. Files

- `aitu-backend/src/aitu_backend/omr/` (the copy, with `SOURCE`), `aitu-backend/tests/omr/` (the copy, with `SOURCE`).
- `aitu-backend/src/aitu_backend/config.py` (`omr_models_dir`, `omr_cpu_threads`, `omr_cpu_cores`), `aitu-backend/src/aitu_backend/pdf_piece/`
  (`__init__.py`, `networks.py`, `reading.py`, `cpu_worker.py`).
- `aitu-backend/tests/test_pdf_piece_networks.py`, `aitu-backend/tests/test_pdf_piece_reading.py`.
- `context/implementations/07-pdf-sheet-reader/`: this report, the checklist, the plan (section 10), the README.
