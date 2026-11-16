# 07, Phase 3: branch, study, dependencies, networks

Date: 2026-11-16. Audience: the agents of Phases 4 to 10 (technical). Status: **done**. Plan: [`07-plan.md`](07-plan.md) section 5;
checklist: [`07-checklist.md`](07-checklist.md), Phase 3. Branch `feat/07-pdf-sheet-reader`. The phase before:
[`07-implementation-phase-2.md`](07-implementation-phase-2.md).

# 1. Summary

- **The branch** `feat/07-pdf-sheet-reader` from `master` (`9f7388a`, with 06 merged). Its first commit holds the documents that `copy-docs.sh`
  copied (this folder and the line of 07 in `context/implementations/README.md`).
- **The dependencies**: a new extra `omr` in `aitu-backend/pyproject.toml` with `opencv-python-headless==5.0.0.93`, `pymupdf==1.28.2` and
  `torch>=2.4`; `uv.lock` gains only those two packages (232 resolved, nothing else moved). The `Dockerfile` installs `--extra omr`.
- **The image** `aimpromptu-backend:dev` built again (3 min 17 s): 3 525 974 200 bytes before, 3 616 407 151 after (**+90 MB**; `docker images`
  says 10.7 GB and 11 GB unpacked). The image before is kept as `aimpromptu-backend:pre-07` until the merge.
- **The networks** placed by the research's `copy_code.py --models` (from research commit `6a08a4c`) in `/mnt/ssd2/aimpromptu/home/omr`, which
  the backend sees as **`/home/app/omr`** (the existing mount of `AITU_CACHE_DIR`). `compose.yaml` gives the backend `AITU_OMR_MODELS=/home/app/omr`.
- **They load**: in a throwaway container of the new image with the research's `src/` mounted read-only, `aitu_omr.models.load("/home/app/omr")`
  checks the three fingerprints and loads in 0.7 s on the CPU; a folder without them is refused (`ModelError`).
- **The backend container** recreated on the new image: healthy, `cv2` 5.0.0 and `pymupdf` 1.28.2 import, MuScriptor preloads as before.
- **The backend suite on the CPU**: 1 392 passed, 1 skipped, as before the phase.
- **Screenshots** of the screens the plan changes: `gallery/phase-3/`, served at `http://192.168.0.112:8099/07/phase-3/`.

# 2. The dependencies and the image (task 3.3)

**Why an extra and not the base list.** The project keeps heavy run-time libraries out of the base install (torch is only in the engine
extras `transcription`, `transkun`, `muscriptor`). The reader needs torch too, so it gets its own extra, `omr`, which the image installs with
the others. A native install that wants the reader runs `uv sync --extra omr`. The pins are exact on purpose: the golden pages of
`tests/omr` were read with these two versions (Phase 2 report, section 4.3).

The library versions in the new image are exactly those of Phase 2's scratch run, where the 958 reader tests passed:

| library | in the image |
|---|---|
| numpy | 2.4.5 |
| scipy | 1.17.1 |
| torch | 2.13.0+cu130 (CUDA available in the container) |
| pillow | 12.3.0 |
| opencv-python-headless | 5.0.0 (wheel 5.0.0.93) |
| pymupdf | 1.28.2 |

The reader imports `pymupdf` (not the deprecated name `fitz`), so it gives no deprecation warning.

# 3. The model folder (task 3.4)

| | |
|---|---|
| host folder | `/mnt/ssd2/aimpromptu/home/omr` (inside the default `AITU_CACHE_DIR`, `.env` does not set it) |
| in the backend container | `/home/app/omr` |
| variable | `AITU_OMR_MODELS=/home/app/omr` in `compose.yaml` (backend `environment`) |
| files | `symnet-a4.pt` (`1dafcaeb...`), `symnet-a6.pt` (`ffbc9bfb...`), `ppocr-v6-det-small.onnx` (`090f04ab...`); sizes and SHA-256 equal to `models.json` |

Since the variable is in the container, the test command of `07-context.md` section 6.1 no longer needs `-e AITU_OMR_MODELS=...`; the
command of the plan (section 6.2) runs `tests/omr` with the golden pages. Phase 6 reads the same variable for the app.

The load was checked on the CPU only. The GPU load, the time and the memory are Phase 6 (task 6.4).

# 4. The study (task 3.2)

## 4.1 How a piece is stored, and a piece with no audio (for Phase 7)

- A part's id is the `audio_uuid` of the routes (`db/models.py` 167, `audio/store.py` 3-11); a project made by the app has project id = its first
  part id (`storage/bundle.py` 598-599). The audio files are separate, keyed by SHA-256 (`audio_files`, `<db>/audio/<sha256>.<ext>`), and a part
  names its audio only in `timeline.json`.
- A part's folder: `<db>/users/<uid>/vault|library/<projectId>/parts/<partId>/` with `notes.pmn`, `sheet.f1`, `sheet.pending`, `sheet.edits.json`,
  `timeline.json` (`storage/paths.py`).
- **`GET /sheet/{uuid}` needs no audio file**: it needs the part to exist (`audio_store.exists`, a database and `project.json` lookup) and
  `notes.pmn` (else 409) (`api/sheet.py` 71-78, `160-166`). With no `sheet.f1` the algorithm draws the sheet. A stored `sheet.f1` is used as stored
  only when its record's `handsRevision` equals the one in the `notes.pmn` header (`part_sheet/build.py` 465-488): the job of Phase 7 must write
  both with the same revision.
- **A piece with no audio already exists: From scratch.** `POST /projects {scratch: true}` makes a project of `source.kind = "composed"` with an
  empty `notes.pmn` and no audio at all (`api/projects.py` 336-352). Its status sets `scratch` (opens on the Sheet step, the Audio step closed)
  only for `composed` with no audio (`pieces/status.py` 84-91, `157`); the page then hides the step tabs (`PiecePage.tsx` 400-401).
- `source.kind` must be a value of the enum `AudioSource` (`schemas/metadata.py` 45-53: upload, recording, youtube, segment, composed), checked by
  `_metadata` (`audio/store.py` 114). A PDF piece needs a new value (for example `pdf`) and the status rule of `scratch` extended to it, or it
  is stored as `composed`.
- What fails with no audio: `/audio/{uuid}/file` and `/waveform` 404, `/frames/peaks` and `/cuts` 409 (`api/audio.py`). On the page:
  `PiecePage` needs `audioApi.get(uuid)` to answer (it does for a scratch project: it reads the metadata, not the file); the Audio step and the
  Notes player need the file; the Sheet tab's `ScorePlayer` plays `/audio/{uuid}/file` and shows a warning when it fails
  (`ScorePlayer.tsx` 140, `282-322`). How From scratch plays its sheet today is the first thing Phase 7 and 8 should read.
- The other near cases: a MIDI take writes a **silent synthesized WAV** (`editing/passages.py` 418-423); the video reader and YouTube ingest the
  **real audio**; a `.aitu` import with no audio in its timeline gives a project with no audio (`storage/exchange.py`).

**For decision point 7 of the plan:** the code probably settles it: a PDF piece stored like From scratch (no audio, opens on the Sheet step), with
its own source kind. Phase 7 confirms it by reading how a scratch project plays and asks the user only if that does not hold.

## 4.2 The job system (for Phase 7)

- `transcription/jobs.py`: a `Job` is `waiting`, `running`, `done` or `error`, kept in memory only (the last 50). `submit(work, gpu=, key=,
  describe=)` runs `work(reporter)` on a thread, or on `_GpuQueue` (one worker, in order of arrival) when `gpu=True`; a `key` stops a second job
  of the same key. The reporter has `stage(name, total)`, `advance` and `send(name, payload)` (`progress.py` 105-129).
- The page follows a job by SSE: `GET /matrix/progress/{jobId}` (with `Last-Event-ID`, ends with `event: done`), the same at
  `GET /video/progress/{jobId}`; `useProgress` in the frontend reads it.
- The step status shows "running" only for the job keys `transcribe:<id>` and `video-read:<id>` (`pieces/status.py` 80,
  `api/projects.py` 197-206, `library/flow.py` 106). A new kind (for example `pdf-read:<id>`) must be added in those three places.
- The video read (`POST /video/{uuid}/read`, key `video-read:<uuid>`) is **not** on the GPU queue; it writes the notes with
  `save_edit(new_notes=True)`, `clear_rhythm`, `clear_new_sheet` (`video/piece.py` 163-174, `187-222`). It is the closest model for the PDF read.
- **No job can be stopped today** (only the sheet AI has a stop, `POST /sheet/{uuid}/llm/stop`). Implementation 06 Phase 5 plans a generic
  `jobs.stop` (06-plan section 4.6) after 07. For the PDF job, `read_pdf(on_page=...)` stops when the callback raises, so Phase 7 can give its
  own job a stop flag without waiting for 06, and 06 Phase 5 should then reuse it.
- **GPU or not:** the reader's networks run on the GPU when 5 GB are free, else on the CPU (`models.choose_device`). If the PDF job goes on the
  GPU queue it waits behind a transcription; if not, it may meet a transcription on the GPU. Phase 7 chooses, with the measures of Phase 6.

## 4.3 Uploads (for Phase 7)

- `python-multipart` is there. **No upload size limit exists** in the code (only the `.aitu` import has limits: 2 GB, `storage/exchange.py` 60-62).
  Phase 7 should set one for a PDF.
- Audio streams into `<db>/audio/.upload-*`; the video and YouTube use `tempfile.TemporaryDirectory` in the system temporary folder; the
  per-user temporary folder is `<db>/tmp/<uid>/<partId>/` (`storage/paths.py` 264), the place for the stored PDF and its page pictures.

## 4.4 New project and From source (for Phase 8)

- The menu `NewProjectButton` (`ProjectsPage.tsx` 519-612): **From source** ("An audio, a video or a YouTube link", to `/projects/new`), **From
  scratch**, **From other projects**, **Import** (a `.aitu` file). No MIDI file import and no PDF source exist.
- From source is `SourceTab.tsx`, `NewSource` (`:88-270`): one drop zone for an audio or video file (`.mp4 .mov .m4v .mkv` go to
  `POST /video/upload`, the others to `POST /audio/upload`), and a YouTube field with **Audio** and **Video**. The drop zone is the natural
  place for a `.pdf`, which then opens the page choice.
- The steps are fixed (`pieces.ts` 15: source, audio, notes, sheet); the backend's `GET /pieces/{uuid}/status` decides which are enabled and where
  `/projects/<id>` opens (`status.resume`). A video project only changes the label of the Audio step.
- A long job on the page: `VideoStep.tsx` is the model (stage words, `role="status"` bars, on done `refresh()` and navigate).
- The browser check to copy for `check:pdf-import` is `scripts/check-projects.mjs` (it covers From source with a made-up video, keeps the ids it
  made and deletes them with `DELETE /api/projects/{id}` at the end). Sign-in: `scripts/session.mjs`.

## 4.5 The drawing code the fixes touch (for Phases 4 and 5)

Every app name of plan section 4.3 and `07-context.md` section 5.2 exists on this branch: `engrave/layout.py` `_stems` (714), `_extents` (894),
`_ornaments` (2035), `_draw_chord` (1317); `engrave/frames.py` `_chords` (205), `_x_of` (675); `sheet/frames.py` `check` (191), `printed_signs`
(150), `key_at` (136), `MAX_BEAM` (44); `sheet/spelling.py` rule 4 (lines 9, 67), `STEP_PC`, `WHITE`, `key_alter`, `spell`; `sheet/data.py`
`collapse_clefs`; `common.figure_quarters`; `figures.FIGURES`; `pitch.pitch_to_midi`; `pmn.columns.encode_hands`; `pmn.notes.Notes`.
`engrave/leipzig.json` has no `ornamentShortTrill` yet (fix 9 adds it). `sheet/data.py` has no `trill_end`, `print_small` or `__slots__`.

The sheet and `pmn` code is unchanged since `5753878`, the commit Phase 2 tested on, and
`git apply --check phase-4-draft/f1-trills.patch` passes on this branch.

# 5. Screenshots (task 3.5)

`gallery/phase-3/index.html`, served at `http://192.168.0.112:8099/07/phase-3/` (the 8099 server serves
`context/implementations/04-app-enhancements/gallery/`; the link `07` there points to this folder's `gallery/` and is in `.git/info/exclude`, as for
06). Three pictures, taken with headless Chromium at 1440 x 900, nothing changed: the New project menu, the From source screen, and the Sheet tab
of 7 Years (read only).

# 6. Checks

| check | result |
|---|---|
| `uv lock` | 232 packages; only `opencv-python-headless` and `pymupdf` added |
| the image builds | yes, 3 min 17 s, +90 MB |
| the libraries in the image | the versions of section 2; CUDA available |
| the networks load in the container | yes, CPU, 0.7 s; a folder without them refused |
| the backend container | recreated on the new image, healthy; MuScriptor preloaded (11 106 MiB of GPU memory) |
| the backend suite on the CPU | **1 392 passed, 1 skipped** (a GPU test of MuScriptor), 143 s; the same as at the end of 06 Phase 3 |

# 7. Notes for the next phases

- **Phase 4**: start from `phase-4-draft/f1-trills.patch` (it applies). Nothing in this phase changed `sheet/`.
- **Phase 6**: the test command needs no `-e AITU_OMR_MODELS` any more (section 3). **The GPU:** the backend's MuScriptor preload holds
  **11 106 MiB** of the card's 24 564 MiB (the plan's risk list says about 3.5 GB); 11 546 MiB were in use in total (the other process was
  ComfyUI, 386 MiB), so about 13 000 MiB were free at that moment. The reader wants 5 GB free (`GPU_ROOM_GB`). Measure it again in Phase 6 with the knowledge base of the machine running.
- **Phase 7**: section 4.1 (the PDF piece like From scratch, a new `source.kind`, the `handsRevision` of `notes.pmn` and `sheet.f1`), 4.2 (the job
  key in three places, a stop of its own through `on_page`, GPU queue or not), 4.3 (an upload size limit).
- **Phase 8**: section 4.4.
- **Phase 10**: the image `aimpromptu-backend:pre-07` can be deleted after the merge (`docker rmi aimpromptu-backend:pre-07`).

# 8. Files

- `aitu-backend/pyproject.toml` (the extra `omr`), `aitu-backend/uv.lock`, `aitu-backend/Dockerfile` (`--extra omr`), `compose.yaml`
  (`AITU_OMR_MODELS`).
- `context/implementations/07-pdf-sheet-reader/`: this report, `gallery/phase-3/`, the checklist and the plan (section 10).
- Outside git: `/mnt/ssd2/aimpromptu/home/omr/` (the three networks); the link `context/implementations/04-app-enhancements/gallery/07`.
