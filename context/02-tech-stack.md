# Tech stack

Locked versions from lockfiles. Re-read `uv.lock` and `package-lock.json` when upgrading.

## Backend (`aitu-backend/`)

| Item | Version / constraint |
|------|----------------------|
| Python | 3.12.13 (`.python-version`); `requires-python >=3.12.13,<3.13`. The backend image runs 3.12.14 |
| Package manager | `uv` + `uv.lock` |
| Build | hatchling; wheel/sdist package `src/aitu_backend` |
| Web | FastAPI 0.141.1, uvicorn[standard] 0.54.0. JSON answers are compressed with gzip (`compression.py`) |
| Validation | Pydantic 2.13.4 |
| Numerics | numpy 2.4.5, scipy 1.17.1 |
| Progress / uploads | tqdm >=4.67, python-multipart >=0.0.20 |
| YouTube | yt-dlp **>=2026.8.19** — a hard floor, not a preference: every earlier build picks a YouTube player client that now answers `403`, so downloads fail outright |
| MIDI | mido 1.3.3 (base dependency since implementation 08: the MIDI adapter of `pmn/`) |
| Database | SQLAlchemy 2.1.3, Alembic 1.20.0 (the records of `.database/aitu.sqlite`, [07-database.md](07-database.md)) |
| AI | openai 3.41.0 and anthropic 2.2.0, the SDKs of the two providers of the LLM; imported only when a run starts ([ai/README.md](ai/README.md)) |
| Audio files | soundfile 0.14.0 (a base dependency since implementation 10: reads the WAV of the piano renderer, writes the WAV and FLAC files of the piano sound), with scipy for the effects and mido for the MIDI |
| Piano sound | Accurate-Salamander Grand Piano 6.3 (SFZ samples) played by `sfizz_render` 1.2.3, a binary of the image; the samples are outside git ([backend/piano-sound.md](backend/piano-sound.md)) |
| Images | pillow 12.3.0 (the video reader's frames) |
| Passwords | argon2-cffi 25.1.0 (`>=23.1.0`): Argon2id hashes with its default parameters (`auth/passwords.py`, implementation 02, Phase 4) |
| Sessions | No library: 32 random bytes in the cookie `aitu_session` (`HttpOnly`, `SameSite=Lax`, 30 days, renewed on use), and only their SHA-256 in the `sessions` table (`auth/sessions.py`). See [08-security.md](08-security.md) |
| Optional extras | `muscriptor` (muscriptor 0.3.0, librosa 0.11.0; **the engine in use**), `transcription` (ByteDance's piano_transcription_inference 0.0.6, librosa), `transkun` (Transkun 2.0.1). All three pull torch **2.13.0** (with its own CUDA 13.0 libraries on Linux) and torchaudio 2.11.0. The lock is resolved for Linux and Apple Silicon only. **No `basic-pitch` extra** — it pins tensorflow <2.15.1, which has no cp312 wheels, and a declared-but-unresolvable extra breaks `uv lock` for the whole project |
| Dev group | pytest, httpx, black, flake8, mypy, pre-commit, types-tqdm (`[dependency-groups] dev`) |
| Notebooks | ipykernel 7.2.0, jupyterlab 4.5.7, ipywidgets (dev/exploratory) |

Runtime entry: `uv run python -m uvicorn aitu_backend.main:app` (see `Makefile`), or the backend
container (`compose.yaml`).

## Frontend (`aitu-frontend/`)

| Item | Version / constraint |
|------|----------------------|
| Runtime | React 19.2.6, react-dom 19.2.6 |
| Language | TypeScript 6.0.3 |
| Bundler | Vite 8.1.5, `@vitejs/plugin-react` 6.0.2. The development server proxies `/api` to the backend, and answers only to IP addresses and to the host names of `server.allowedHosts` in `vite.config.ts` (`localhost`, `ubuntu`, `david-ubuntu`, `david-ubuntu.local`, and the names of the setting `AITU_ALLOWED_HOSTS`) |
| Notation | None in the browser: the sheet is an SVG drawn by the backend (`GET /sheet/{uuid}`). `@aimpromptu/grid-notation` (`file:../../vexflow-v2`) was removed in implementation 03, Phase 10 |
| Routing | react-router-dom 7.x |
| Components | MUI 9.x (`@mui/material`, `@mui/icons-material`, `@mui/x-data-grid`) + emotion 11.x. The theme has a light and a dark colour scheme on CSS variables; MUI keeps the user's choice in the browser (`mui-mode`) |
| Lint | ESLint 10.4.0 flat config: `@eslint/js`, `typescript-eslint` 8.x, `eslint-plugin-react-hooks`, `eslint-plugin-react-refresh`, `globals` |
| Browser checks | Playwright 1.63.0 with its headless Chromium (the `.mjs` scripts: `check:flow`, `time:flow`, `bench:*`, `screenshot`, ...), and tsx 4.23.1 with jsdom 30.0.0 for the `check:*` scripts in TypeScript |

Scripts: `npm run dev` (vite), `npm run build` (`tsc -b && vite build`), `npm run lint`, the
`check:*`, `bench:*`, `time:flow` and `measure:lyric-fonts` scripts ([04-local-development.md](04-local-development.md)
section 5), `npm run preview`.

## Containers (implementation 08)

| Item | Value |
|------|-------|
| Runtime | Docker with Compose v2 and the NVIDIA Container Toolkit, on the Ubuntu machine |
| Backend image | `python:3.12-slim-bookworm`, `uv` 0.11.3, `ffmpeg`, `deno` (for yt-dlp), the three engine extras, `opencode`, and `sfizz_render` (below); the GPU reserved in `compose.yaml` |
| The `sfizz` build stage | A stage of `aitu-backend/Dockerfile` (`python:3.12-slim-bookworm` with `build-essential cmake ninja-build`) that downloads the **sfizz 1.2.3 source tarball** with `ADD --checksum=sha256:a9339eac...6822` (the build stops if the download differs), configures it with cmake and Ninja with every plugin off and `-DSFIZZ_RENDER=ON`, and builds **only the target `sfizz_render`** (29 s, a 2.7 MB binary that needs only libstdc++, libm, libgcc_s and libc). The final stage copies it to `/usr/local/bin/sfizz_render` after the `uv sync` layer, so a new renderer never rebuilds the Python environment. No source edit was needed on Linux x86-64 with gcc |
| Frontend image | `node:22-bookworm-slim`, the Vite development server (development mode, decision Q-5). It built `../vexflow-v2` too until implementation 03, Phase 10 |
| Code | Mounted from the host, not copied: edits reload both services |
| GPU | NVIDIA RTX 4090, driver 595.58.03; torch reports `cuda` inside the container |

## Cross-service

| Item | Value |
|------|-------|
| API base in the page | `/api`, passed to the backend by the Vite server (one port, on the home network or through the SSH tunnel), so the browser sends the session cookie by itself |
| Page address | `0.0.0.0:5173` on the Ubuntu machine (`WEB_BIND`); `http://ubuntu:5173` from the Mac |
| Backend address | `127.0.0.1:8765` on the Ubuntu machine, never on the network |
| Frontend override env | `VITE_AITU_API_URL` (no trailing slash) |
| JSON field casing | camelCase on the wire (Pydantic aliases on backend; TS types on frontend) |
| CORS | Backend allows all origins (`*`) without credentials, so no page of another origin can send the session cookie |

## Decisions for the implementation plan

Locked by the organizer for `context/implementations/01-mvp/01-epics-master-plan/plan/`; workers follow these unless the human supervisor agrees to a change.

| Area | Decision |
|------|----------|
| Python style/CI | pre-commit with `black`, `flake8` (ignore long-line/minor errors), `mypy`; commits go straight to `master` |
| Data models | Pydantic everywhere on the backend; camelCase wire format via aliases |
| Progress | `tqdm` for any >10 s processing, mirrored to the UI via a ProgressReporter + SSE |
| API | Plain FastAPI endpoints; functional over best-practice. Containers since implementation 08 |
| Matrix persistence | No matrix is stored: **only `notes.pmn` (the notes, the portable `.pmn` version 2) and the sheet (`sheet.f1` since implementation 03; an old `sheet.json` is still read) are stored per part**, and every matrix is derived per request. The `.npz` files of the old Piano Library were deleted in implementation 02, Phase 3 |
| Piano transcription | **MuScriptor `large`** since implementation 08: the only engine the user can choose, on the GPU, float16, one chunk at a time, piano only ([backend/muscriptor.md](backend/muscriptor.md)). Before it, `piano_transcription_inference` (ByteDance, onset threshold **0.5**) was the default and **Transkun** a second choice; both stay in the code behind `transcription/engine.py` and are refused by the route. Spotify Basic Pitch cannot install on Python 3.12 |
| Audio tooling | `ffmpeg` (prerequisite) for conversion/normalization, `yt-dlp` (run as `python -m yt_dlp`) for YouTube |
| Accepted audio | `.mp3 .aac .m4a .wav .webm .ogg` — webm/ogg for browser recordings (Chrome records only webm/opus; ffmpeg converts server-side) |
| Frontend components | MUI (+ MUI X) standard across all pages; Aceternity UI only decorative; palette from `context/colors/color-palette.md` as `palette.ts` |
| Notation rendering | The backend draws the sheet (`aitu_backend.sheet.engrave.frames`, the Leipzig glyphs and Verovio's drawing rules) as one SVG with a cursor map, and the browser shows it (`frames/FramesSheetPage`). No compases, tempo, puntillos or silencios. Until implementation 03, Phase 10 the old sheet was engraved in the browser by `@aimpromptu/grid-notation` ([deprecated/grid-notation.md](../documentation/deprecated/grid-notation.md)) |
| Time model | A column is a fixed number of milliseconds (`frameMs`, 40 by default) and carries no rhythmic meaning. No BPM, no granularity, no bar lines. See [backend/time-model.md](backend/time-model.md) |
| Storage | `.database/` (implementation 02, plan section 8): **SQLite** for the records (users, projects, the music library, requests), through **SQLAlchemy 2** models with **Alembic** migrations (`aitu_backend/db/`), and folders beside it for the audio files (stored once, by SHA-256) and the project bundles. On the Ubuntu machine a link to `/mnt/ssd2/aimpromptu/.database`, mounted into the backend container at `/database`. See [07-database.md](07-database.md) |
| GPU | The RTX 4090 of the Ubuntu machine (`AITU_DEVICE=cuda` in the container); natively the default stays `cpu` |
| AI (Enhance with AI) | The model of the LLM is the setting **`AITU_LLM_MODEL`** (empty: the default of `aitu_backend/config.py`); every run the user starts without choosing a model uses it. The dialog's **Model** selector offers the models of one table, `aitu_backend/llm_models.py` (label, provider, effort, prices, measured ratios), which the page reads from the backend. The clients are in `sheet_llm.py`: the OpenAI one (the Responses API, the setting `OPENAI_API_KEY`, required) and the Anthropic one (the setting `ANTHROPIC_API_KEY`, optional). Since implementation 04-6 (2026-11-03). The default model and the choices: [ai/README.md](ai/README.md) |

## Licences and credits of the piano sound (implementation 10)

| Part | Licence | What to do |
|---|---|---|
| sfizz 1.2.3 (the renderer) | BSD-2-Clause | Built from source into the image; nothing to show |
| **Accurate-Salamander Grand Piano 6.3** (the samples; from the Salamander Grand Piano V3 by Alexander Holm) | **CC-BY 3.0** (its `README.txt`) | **Credit it.** The Settings page does ("Piano samples: Accurate-Salamander Grand Piano 6.3 (Accurate-Salamander Project, from the Salamander Grand Piano V3 by Alexander Holm), CC-BY 3.0", with links) and so does [backend/piano-sound.md](backend/piano-sound.md). Keep both. The samples are not in git |
| The 10 reference passages (real fragments of **MAESTRO** recordings) and the 10 **rooms** (impulse responses extracted from the DDSP-Piano v2 checkpoint, trained on MAESTRO) | CC BY-NC-SA 4.0 | Fine in this private, non-commercial app. **Never redistributed, never in git**; the Settings credit says the rooms are non-commercial |

## Not used (POC)

- Cloud provider SDKs
- Database servers (SQLite is a file in `.database/`; the SQLAlchemy models can move to Postgres in the production version)
- HTTPS: the app is plain HTTP on the home network; the production answer is a reverse proxy ([08-security.md](08-security.md))

The sign in (implementation 02, Phase 4) uses one library, argon2-cffi, for the password hashes. The
session is the app's own: a random cookie checked against the `sessions` table, with no OAuth and no
JWT ([08-security.md](08-security.md)).

## Where to look deeper

- Run commands: [04-local-development.md](04-local-development.md)
- Service roles: [03-services-overview.md](03-services-overview.md)
- Coding style: [09-coding-conventions.md](09-coding-conventions.md)
- Locked dependency detail: `aitu-backend/uv.lock`, `aitu-frontend/package-lock.json`
