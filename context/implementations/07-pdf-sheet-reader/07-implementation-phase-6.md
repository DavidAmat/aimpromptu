# 07, Phase 6: The reader in the backend

Date: 2026-11-17. Audience: the agents of Phases 7 to 10 (technical). Status: **tasks 6.1 to 6.5 done; decision point 6 (plan
section 7) open**: the reader on the CPU heats this machine past its limit (section 5.3). Plan: [`07-plan.md`](07-plan.md) section 5;
checklist: [`07-checklist.md`](07-checklist.md), Phase 6. Branch `feat/07-pdf-sheet-reader`. The phase before:
[`07-implementation-phase-5.md`](07-implementation-phase-5.md); the research's task 6.0: research commit `f6f1c12`.

# 1. Summary

- **The copy (6.1)**: `copy_code.py --code` from research `f6f1c12`: 17 package files in `aitu-backend/src/aitu_backend/omr/`, 184 test files
  in `aitu-backend/tests/omr/` (958 tests, 30 golden pages), each folder with its `SOURCE` (the research commit and the SHA-256 of every file).
  No file was edited after the copy; a dry run of the copy again accepts the tree.
- **The networks and the device (6.2)**: the package already checks the fingerprints (`omr.models.check`, size then SHA-256) and chooses the
  device (`omr.models.choose_device`, the GPU when it has 5 GB free). The app's side is new: `config.omr_models_dir()` (`AITU_OMR_MODELS`)
  and `aitu_backend/pdf_piece/networks.py` (the folder, the check with plain-words errors, the device rule with `AITU_DEVICE`, one load per
  device for the life of the process, `release` of the GPU cache). 6 tests in `tests/test_pdf_piece_networks.py`.
- **The tests (6.3)**: the 958 reader tests pass on the CPU in the backend container, the 30 golden pages included. The golden files are the
  research's own (`f6f1c12`), so the readings of the made-up pages equal the research's.
- **Time and memory (6.4)**, in a throwaway container of `aimpromptu-backend:dev`, on 20 real pages (the research's Chopin PDFs, mounted
  read-only, nothing written in aimpromptu):
  - **GPU: 1.33 s per page** (1.12 to 1.68), the drawing from the PDF included; **20 of 20 pages give exactly the research's `notes.pmn`**.
  - **GPU memory: 4.84 GB at most** (torch reserved, per page); the whole card peaked at **16 971 MiB of 24 564** with MuScriptor `large`
    loaded in the backend (11 106 MiB). Room is left.
  - **CPU: about 45 s per page** with 4 threads on cores 16-31 (40 to 47 s of work, 43 to 54 s with the heat pauses); 3 of 3 pages give the
    research's `notes.pmn`. **The CPU heats past the limit**: with 8 or 24 threads on all cores the package reached 90-91 °C in seconds, and
    8 threads on cores 16-31 reached 94 °C within one second (the guard killed it). The backend as it is would run the networks with 24
    threads on all cores.
- **The backend suite** on the CPU: **2 412 passed, 1 skipped** (1 448 before + 958 + 6).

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

# 3. The networks and the device (task 6.2)

**What the package does** (`aitu_backend/omr/models.py`, not changed): `check(folder)` compares each file's size and SHA-256 with
`models.json` and raises `ModelError`; `load(folder, device)` checks, loads the pair of image networks on the device and makes the text
detector the process's one (`textboxes.use`); `choose_device()` gives `cuda` when `torch.cuda.mem_get_info()` says 5 GB free (`GPU_ROOM_GB`),
else `cpu`.

**What the app adds** (the copy script replaces `aitu_backend/omr/` whole, so the app's code lives beside it):

| where | what |
|---|---|
| `config.omr_models_dir()` | `AITU_OMR_MODELS` as a path, or `None` (no reader). In the docstring table of `config.py`. `compose.yaml` sets `/home/app/omr` since Phase 3 |
| `pdf_piece/__init__.py` | the package of the PDF piece (Phase 7 adds the route and the job here) |
| `pdf_piece/networks.py` | `folder()`, `check()` (the fingerprints, `NetworksError` in plain words: what to set or copy again), `device()`, `load(on=None)` (one `Models` per folder and device, under a lock, logged), `release(nets)` (`torch.cuda.empty_cache()` after a reading on the GPU), `loaded()` |

**The device rule** (`networks.device()`): `AITU_DEVICE=cpu` (a laptop, a test) gives `cpu` and never asks the GPU; otherwise
`omr.models.choose_device()`: the GPU when it has 5 GB free, else the CPU. Unlike the transcription (which fails rather than run on the CPU),
the reader falls back on purpose: the plan's rule (section 4.1), and the same notes on both (section 5). **Section 5.3 shows this fallback is
not safe on this machine as it is**: decision point 6.

Loading: 0.16 s on the GPU, 0.06 s on the CPU (after the torch import), the SHA-256 of 38 MB included.

**Tests** (`tests/test_pdf_piece_networks.py`, 6): no `AITU_OMR_MODELS` says what to set; an empty folder is refused; the real files match;
a copy with one byte changed (same size) is refused by its SHA-256 and nothing is loaded; the device follows `AITU_DEVICE` and falls back to
the CPU when the GPU has no room; the networks load once per device. The 3 that need the files skip without `AITU_OMR_MODELS`.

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
against the research's. 20 pages chosen at random among the 169 measured ones (7 283 notes), plus a first page that warms the device and is not
counted. The machine claimed through kb-compute (22:14 to 22:36 UTC); the backend idle, MuScriptor `large` loaded in it.

## 5.1 The GPU

| | all cores (as the backend) | cores 16-31 |
|---|---|---|
| per page, mean (min to max) | **1.33 s** (1.12 to 1.68) | 2.51 s (1.96 to 3.26) |
| drawing from the PDF | 0.07 | 0.10 |
| staff lines | 0.39 | 0.79 |
| networks | 0.32 | 0.41 |
| symbols | 0.41 | 0.85 |
| notes | 0.15 | 0.35 |
| same `notes.pmn` as the research | 20 of 20 | 20 of 20 |

The research measured 1.51 s per page without the drawing (lines 0.38, networks 0.28, symbols 0.67, notes 0.18). Cores 16-31 are the
efficiency cores of the i9-14900KF: every step on the CPU takes about twice as long there.

`pages.pdf_space`: 0.13 to 0.23 s per page of the PDF on all cores (0.21 to 0.42 on cores 16-31); for a PDF of 100 pages, 13 to 23 s once per
upload (Phase 7: compute it in the job, not in the upload request).

## 5.2 The GPU memory next to the transcription model

- Per page, torch reserved **4.14 to 4.84 GB** (the research: 4.25 GB at most). `release` (`empty_cache`) gives it back after the reading.
- The whole card (`nvidia-smi` every 0.5 s): 11 546 MiB before (MuScriptor 11 106, ComfyUI 386), **16 971 MiB at the peak**, of 24 564. The
  reader's process there had its own CUDA context (a few hundred MB); inside the backend it shares MuScriptor's.
- So with MuScriptor loaded and nothing else, the GPU has room (13 GB free, the rule asks 5). It has no room when the KB's models are on
  it or MuScriptor transcribes at the same time (its working memory during a transcription was not measured here). The peak 4.84 GB is close
  to `GPU_ROOM_GB = 5`: the rule leaves little margin in a process without a CUDA context; inside the backend the context exists already.

## 5.3 The CPU, and the heat

| run | result |
|---|---|
| 8 threads, all cores | stopped by the guard at 90 °C before the first page ended |
| 24 threads (the backend's default), all cores | stopped at 91 °C before the first page ended |
| 6 threads, cores 16-31 | stopped at 86 °C before the first page ended (a guard that stopped at 85 °C) |
| **4 threads, cores 16-31**, paused at 80 °C, on at 70 °C | **3 pages: 40 to 47 s of work per page, 43 to 54 s with the pauses** (15 pauses, 90 °C at most); networks 41 to 47 s of it; 3 of 3 the research's `notes.pmn` |
| 8 threads, cores 16-31, the same guard | 94 °C within one second; killed |

The research had the same: 36.9 s at 8 threads and 48.5 s at 4 "with 52 heat pauses" (its Phase 1). The package goes from 45 °C to 90 °C in
a few seconds of the networks on the CPU; the machine crashed at 100 °C once under 16 workers. **The app has no heat guard**: a reading that
falls back to the CPU would run the networks with torch's 24 threads on every core, which this test shows is not safe. Hence decision point 6.

# 6. Decision point 6 (open)

The plan (section 7): "The reader on the CPU while the transcription model holds the GPU, if the CPU time is too long for a page". The CPU
time (45 s per page, 7.5 min for 10 pages) is long, and the CPU path as the backend would run it is not safe for the heat. Options, for the
user:

1. **GPU only; wait when it has no room** (recommended): the reading goes through the GPU queue of `transcription/jobs.py` and, when the GPU
   has less than 5 GB free, waits ("waiting for the GPU") and tries again; the CPU only with `AITU_DEVICE=cpu` (a laptop). Safe; a reading
   waits while another project holds the GPU.
2. **CPU fallback, slow and cool**: the networks on the CPU with 2 to 4 torch threads (process-wide in torch: also the transcription's,
   which runs on the GPU here). About 45 s per page at 4 threads, more at 2; still near 90 °C at 4 threads on this machine without pauses.
3. **CPU fallback as the plan says, unchanged**: not safe here (section 5.3).

`networks.device()` implements the plan as written (option 3) until the user chooses; nothing calls it yet (Phase 7 does).

# 7. Notes for Phase 7

- Use `networks.load()` and `networks.release(nets)` around `reader.read_pdf(...)`; compute `pages.pdf_space` once in the job and pass it as
  `space=`. `read_pdf` keeps the state from page to page: one call for the pages of a piece. `on_page(page, done, total)` gives the progress
  and stops the reading when it raises (Phase 3 report section 4.2).
- `models.load` sets the text detector for the whole process (`textboxes.use`); the networks of one device are shared: one reading at a time
  per device (the GPU queue of `transcription/jobs.py` does that for the GPU, `jobs.submit(gpu=True)`).
- The decision of section 6 changes `networks.device()` and the job (wait for the GPU, or cap the threads).
- The reader's readings on the GPU here equal the research's, page for page (sections 5.1, 5.3): a fault found on a user's PDF is the
  reader's, and goes to the research (plan section 4.5).

# 8. Checks

| check | result |
|---|---|
| `copy_code.py --code` from `f6f1c12`; a dry run again | copied; accepted (no file edited) |
| `tests/omr` on the CPU, container | **958 passed** |
| `tests/test_pdf_piece_networks.py`, `tests/test_config.py` | 13 passed |
| the backend suite on the CPU | **2 412 passed, 1 skipped**, 179 s |
| GPU, 20 real pages | 1.33 s per page, 20 of 20 `notes.pmn` equal to the research's, 4.84 GB at most |
| CPU, 3 real pages, 4 threads, cores 16-31 | about 45 s per page, 3 of 3 equal; heat past 85 °C in every CPU run |
| black (`-l 100`) on the new and changed files | clean |

# 9. Files

- `aitu-backend/src/aitu_backend/omr/` (the copy, with `SOURCE`), `aitu-backend/tests/omr/` (the copy, with `SOURCE`).
- `aitu-backend/src/aitu_backend/config.py` (`omr_models_dir`), `aitu-backend/src/aitu_backend/pdf_piece/__init__.py`, `pdf_piece/networks.py`.
- `aitu-backend/tests/test_pdf_piece_networks.py`.
- `context/implementations/07-pdf-sheet-reader/`: this report, the checklist, the plan (section 10), the README.
