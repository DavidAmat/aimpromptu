# Local development

The app runs on the Ubuntu machine, in two containers (implementation 08), and the user opens it
from the Mac over the home network at `http://ubuntu:5173` and signs in (implementation 02,
Phase 4). The machines and the folders are described in
[02b-local-setup.md](02b-local-setup.md) section 12. Running the two services natively, without
containers, still works and is described after.

## 1. In containers (the usual way)

From the repository root, on Ubuntu:

```bash
make up              # build the images if needed, start the backend (GPU) and the frontend, wait
make logs            # follow both logs
make ps              # what is running
make down            # stop both
make build           # rebuild both images
make test-backend    # the backend tests inside the backend image (ARGS="-k pmn" to filter)
make shell-backend   # a shell in the running backend container
```

Both images hold only the tools and the packages. The repository itself is mounted at
`/work/aimpromptu`, so an edit on the host reloads the backend (`uvicorn --reload`) and the page
(Vite) at once, and the tests in the container run on the host's files. The frontend runs in
development mode (decision Q-5 of implementation 08).

| Container | Image | Port on Ubuntu | What it holds |
|---|---|---|---|
| `backend` | `aimpromptu-backend:dev`, 10.4 GB | `127.0.0.1:8765` | Python 3.12, `uv`, `ffmpeg`, PyTorch with CUDA, the `muscriptor`, `transcription` and `transkun` extras. Reserves the GPU and loads MuScriptor `large` at start |
| `frontend` | `aimpromptu-frontend:dev`, 1 GB | `0.0.0.0:5173` (`WEB_BIND`), every address of the machine | Node 22 and the Vite development server |

**Run `make up` again after a change of `uv.lock` or `package-lock.json`.** The images hold the
packages. (Until implementation 03, Phase 10 the frontend image also built `../vexflow-v2`, the old
sheet's renderer, so a change there needed `make build` too; the app no longer uses it.)
`make up` builds with `--build` and renews the frontend's `node_modules` volume, so a new image is
used at once.

**Variables.** Compose reads `.env` beside `compose.yaml` (copy `.env.example`, which lists the
variables with their defaults). One is required: `OPENAI_API_KEY` (compose stops without it). `HF_TOKEN` is exported in the shell,
`.database/` is `AITU_DATABASE_DIR` in `.env` (mounted at `/database` in the backend), the
master user is `master` unless `AITU_MASTER_USERNAME` says otherwise, and the Hugging Face cache is
`/mnt/ssd2/hf/data/hub`. The AI needs a key: `OPENAI_API_KEY` (required) for the
default model, `ANTHROPIC_API_KEY` (optional) only for an Anthropic model chosen in the dialog (the model of the LLM is a setting too); without the key a run answers "The AI is not set
up on this machine." ([ai/README.md](ai/README.md)). An edit of a backend `.py` file reloads the backend and stops a running
AI run. Three names of `.env` came with the users and the home network (implementation 02, Phase 4):

| Name | What it does |
|---|---|
| `AITU_MASTER_PASSWORD` | The master user's first password, read only while the master user has none. Without it the master user cannot sign in. On this machine `.env` holds a generated one |
| `WEB_BIND` | Where the page listens. Default `0.0.0.0`, every address, so the devices of the home network reach it; `127.0.0.1` keeps it to this machine and the SSH tunnel |
| `AITU_ALLOWED_HOSTS` | More host names the page answers to, separated by commas. Vite already answers to `localhost`, `ubuntu`, `david-ubuntu`, `david-ubuntu.local` and to any IP address, and refuses every other name |
| `AITU_SOUND_DIR` | The folder of the piano sound assets (samples, rooms, reference passages). `compose.yaml` sets `/home/app/sound` in the container (host: `/mnt/ssd2/aimpromptu/home/sound`). A host script or test must set it itself; default `~/sound` |
| `AITU_SFIZZ_RENDER` | The `sfizz_render` binary. The image has `/usr/local/bin/sfizz_render`; a script or a test run **on the host** must set it (here `/mnt/ssd2/aitu-research/handoff/02-sound/bin/sfizz_render`) |

**`.database/`**, where every record and every file of the app is ([07-database.md](07-database.md)).
On a new machine, make the folder before the first `make up` (Docker would make a missing one as
root; `make up` makes a plain folder when nothing is there):

```bash
mkdir -p /mnt/ssd2/aimpromptu/.database
```

Set `AITU_DATABASE_DIR=/mnt/ssd2/aimpromptu/.database` in `.env`. Do not put a link to that folder inside the repository: the editor follows the link and watches every file.

| Command (on the host, from the repository root) | Does |
|---|---|
| `make db-backup` | `.database-YYYYMMDD-HHMMSS.tar.zst` beside `.database/`; safe while the app runs |
| `make db-restore FILE=.database-….tar.zst` | Into an empty `.database/`; then `make up` |
| `make db-check` | The tables against the bundles and the audio store (`HASHES=1` hashes every file) |
| `make db-reindex` | The rows of the projects and the audio again, from the bundles on disk |

They run with the local environment (`uv run --no-sync`), because they need `tar` with zstd, which
the image does not have. The tables reach the newest Alembic revision by themselves when the backend
starts. The Makefile's Public Library targets (`public-import`, `regional-*`, `popularity-*`,
`genres-*`) are told in [music-library/reconciliation.md](music-library/reconciliation.md),
[popularity.md](music-library/popularity.md) and [genres.md](music-library/genres.md).

## 2. Open the app from the Mac

Open `http://ubuntu:5173` (the Mac's `/etc/hosts` maps `ubuntu`) or `http://192.168.0.112:5173`.
`make up` prints this address when it ends. The page calls the backend at `/api`, which the Vite
server passes to the backend container; the audio files and the progress stream go the same way. The
backend itself stays on `127.0.0.1:8765` of Ubuntu.

Every page first asks to sign in: **Username** `master` (or `AITU_MASTER_USERNAME`) and the
**Password** of `AITU_MASTER_PASSWORD` in `.env`. The other users are made in **Admin → Users**.
After signing in the page opens on **Projects**; a project goes through Source, Audio, Notes,
Sheet ([frontend/projects.md](frontend/projects.md)). The users, the session and what each user
can open are in [08-security.md](08-security.md).

The SSH tunnel still works, as the fallback (away from home, or with `WEB_BIND=127.0.0.1`):

```bash
ssh -N -L 5173:localhost:5173 ubuntu      # or scripts/tunnel-from-mac.sh
```

Then open `http://localhost:5173` and sign in the same way.

## 3. Natively, without containers

```bash
make serve        # both services in the background, prints where they are
make status       # what is running
make logs-native  # follow both
make stop         # shut both down
```

`make up` stops the native servers first, because both ways use the same two ports. Natively the
backend runs on the CPU unless `AITU_DEVICE=cuda` is set, and it needs the extras:

```bash
cd aitu-backend
uv sync --extra muscriptor --extra transcription --extra transkun
make test
```

The frontend natively: `cd aitu-frontend && npm install && npm run dev`. Its proxy then sends `/api`
to `http://127.0.0.1:8765`. Natively the page listens on `localhost` only, so the Mac reaches it
through the tunnel. `VITE_AITU_API_URL` overrides the base if a page must call another
backend directly.

`ffmpeg` must be on `PATH` (uploads answer `503` without it). `yt-dlp` is a Python dependency and
needs nothing more.

## 4. The transcription engines

MuScriptor is the only engine the user can choose. ByteDance and Transkun stay in the code and their
tests run, but `POST /matrix/transcribe` refuses them. The MuScriptor weights are gated on Hugging
Face: the account behind `HF_TOKEN` must have accepted the licence of `muscriptor-large` once.
`GET /matrix/engine` says whether the model is loaded, on which device, and any error at start.
Details: [backend/muscriptor.md](backend/muscriptor.md).

## 4b. The piano sound assets (implementation 10)

A PDF piece plays a sampled piano ([backend/piano-sound.md](backend/piano-sound.md)). The renderer is in the backend image; the
samples are not in git (806 MB), so a new machine needs them once:

1. Put the sound folder at `$AITU_CACHE_DIR/sound/` (on this machine `/mnt/ssd2/aimpromptu/home/sound/`, which the container sees as
   `/home/app/sound`, as `omr/` is) with three folders: `accurate-salamander-6.3/` (the Accurate-Salamander 6.3 SFZ set: `48khz24bit/`,
   `sfz_live/`, its `README.txt`), `rooms/` (the ten `maestro-<year>.wav`) and `reference-passages/` (ten passages, as FLAC, MIDI and
   JSON, and `index.json`). Here they were copied from the research bundle: `/mnt/ssd2/aitu-research/handoff/02-sound/`
   (`accurate-salamander-6.3/`, `rooms/`, `unzipped/assets/reference-passages/`).
2. Build the image (`make build`, or `docker compose build backend`): its `sfizz` stage compiles `sfizz_render`
   ([02-tech-stack.md](02-tech-stack.md)). Recreate the backend container with it. A copy of the binary for host scripts:
   `docker compose cp backend:/usr/local/bin/sfizz_render <path>`.
3. Check the files against the manifest `aitu_backend/sound/assets.json` (691 files, sizes and SHA-256; it also runs at the first
   render, and says in plain words what is missing):

```bash
docker compose exec backend python -m aitu_backend.sound.assets --check
# on the host:
cd aitu-backend && AITU_SOUND_DIR=/mnt/ssd2/aimpromptu/home/sound uv run python -m aitu_backend.sound.assets --check
```

Without the folder or the renderer a PDF piece answers that its sound cannot be made and says what to set; everything else works.

## 5. Checks

**Backend.** `make test-backend` (in the container). The one known failure of earlier phases,
`test_time_score_payload.py::test_the_worked_example_at_00_46_prints_three_equal_corcheas`, was
removed with the old sheet's payload in implementation 03, Phase 10. Two GPU tests run only when a GPU and the weights are present. The piano sound is a fast fake in every test (`tests/sound_fakes.py`, an
autouse fixture), except the tests marked **`real_sound`**, which play the real renderer and the real samples (in the container they run;
on the host set `AITU_SOUND_DIR` and `AITU_SFIZZ_RENDER`, else they skip): `CUDA_VISIBLE_DEVICES="" AITU_SOUND_DIR=... AITU_SFIZZ_RENDER=...
uv run pytest -q -m real_sound`. Every
test acts as the master user unless it is marked `real_login`, in which case it signs in through
`/auth`; `test_auth.py` and `test_rights.py` check the sign in and the rights table.

**Frontend**, from `aitu-frontend/` on the host (the scripts that open a browser need `make up` and
Playwright's Chromium, installed once with `npx playwright install chromium`):

| Command | What it checks |
|---|---|
| `npm run build`, `npm run lint` | Types, the production build, ESLint |
| `npm run check:history`, `check:geometry` | Undo and redo; the video piano overlay against the backend's fixture |
| `npm run check:cuts`, `check:notes` | The Audio tab's cuts; the Notes tab's arrays, edits and operations |
| `npm run check:flow` | A project walked in a headless Chromium on a temporary upload (about 2 minutes with the transcription) |
| `npm run check:projects`, `check:library` | The Projects page, New project, export and import; Save to library, a version, Edit, Replace, history |
| `npm run check:pdf-import` | A piece from a made-up PDF (`scripts/fixtures/check-pdf-import.pdf`): the page choice, the reading (on the GPU when it has room, else on the CPU), the sheet kept as printed and its piano sound (its speed kept when it is made again), Read other pages, Stop (implementation 07, Phase 8) |
| `npm run check:piano-sound` | The piano sound of a PDF piece (implementation 10, Phases 1 to 3), on a **temporary copy** of the Nocturne Op. 9 No. 2 of Classical (deleted at the end): "Preparing the sound" and then the player; the segments answer `audio/flac` and last at least up to the last note; seeks to 2 s, the middle and 5 s before the end land with the cursor within 20 ms of the audio clock; the preset `dry` gives a new key and new segments (the master user's setting is put back); Play mode plays |
| `npm run check:settings` | The Settings page: the sidebar item opens `/settings` with no console error; the lists show 10 and 7 rows; the credit; one **Ours** and one **Real** play, one at a time, **Real** starting where **Ours** was; a moved slider changes the request but does not restart the sound; **Use the room of** and the preset show **Not saved**. It never presses **Save as my sound** or **Back to default** (they would change the real setting) and writes nothing |
| `npm run check:tempo` | The per-piece tempo (implementation 10, Phase 3), on a **temporary copy** of the same nocturne: no saved tempo gives the preview (the line, a 10 s band, playing stops at 10 s with no stall, a click past 10 s is refused); 0.5 in the speed field doubles the bar and gives a preview in a few seconds; **Save** renders the whole piece, the band grows ahead of the playhead, and two segment joins are crossed with 0 stalls; the cursor is within 20 ms of the audio clock after seeks; a jump far ahead at 0.25 plays within a few seconds; a reload plays at once from the browser's cache. The copy and its `piece_tempos` rows are deleted (36 checks) |
| `npm run check:paste` | Copy and paste of a passage on the new sheet (the sheet toolbox's Transpose and Lyrics: `check:frames-toolbox`) |
| `npm run check:passage` | Recording in Sheet: Current and Proposal, a take written and promoted (it transcribes; `-- --played` sends the takes' keys instead and needs no GPU) |
| `npm run check:compose`, `check:play` | From other projects, the parts, songs playlists; Play mode |
| `npm run check:public`, `check:requests` | The Public Library and Add to my library; requests, the review and sharing, with a temporary second user |
| `npm run check:frames-sheet`, `check:frames-edit`, `check:frames-tools`, `check:frames-toolbox` | The sheet on a copy of a library version: drawn and played; picking notes, the hand, undo and redo; the note and range toolboxes; the sheet toolbox, lyrics and Print to PDF (`--live` spends a few cents of the AI) |
| `npm run check:frames-page` | The sheet page on a copy of a library version: the AI symbol, the header and its buttons, the Speed field (the cursor measured at 0.5, 0.87, 1.24 and 1: implementation 07, Phase 9), the floating bar hidden and shown, ⌘ and the wheel (and a pinch) zoom, the cursor dragged across lines (implementation 04, Phase 1); the frame marks on the sheet (after the zoom, on the printed pages), the frames typed in the range toolbox, a decoration note lit at its own onset (implementation 04-3, Phase 2b; `--version c0e39afe-…` for a sheet with decoration notes) |
| `npm run check:ai-run-panel` | The panel of an AI run on a copy (2026-10-30): it opens on a running run, lists each batch and its state, the sheet draws them, Stop, the end (Stopped, Not written), Revert with the run's snapshot, Close. The browser is told a run is going: no AI is asked |
| `npm run check:ai-history` | The first batch of a level run and its panel (**Check batch 1**, an answer to the AI, **Go on with the other 3 batches**), then **History**, the history of AI runs. No AI is asked (implementation 04-5) |
| `npm run check:folders` | Folders, the pills and the metadata of My projects and My Library, on temporary copies (implementation 04-3, Phase 1) |
| `npm run check:enhance-dialog` | The Enhance with AI dialog on a copy of a library version: the whole song (the runs and their cost) and a stretch (opened on the selection's hand, sent with the hand and the words). The requests that would start the AI are answered by a stand-in in the browser: no credits (implementation 04, Phase 4) |
| `npm run check:journey` | **The whole journey**, timed: a YouTube link to a piano sheet, saved, published, reviewed and accepted, then pulled, played and composed by a second user (two temporary users; it transcribes) |
| `npm run time:flow` | The whole flow, timed, on three temporary pieces (an upload, a copied library piece, a new YouTube download) |
| `npm run bench:roll` | The Notes tab's frame rate |
| `npm run screenshot -- <path> [--piece <uuid>] [--theme dark] [--signed-out]` | One screenshot of the app, in the light or the dark scheme, signed in or on the sign-in page |
| `npm run measure:lyric-fonts` | Not a check: measures the lyrics fonts in the browser and writes `sheet/engrave/lyric_fonts.json` of the backend |

**`check:printed-sheet` makes its trial pieces with a host script** (`ocr/lab/app_piece.py`), which makes the piano sound of each piece
on the host: run it with `AITU_SOUND_DIR` and `AITU_SFIZZ_RENDER` set (section 4b), as in
`AITU_SOUND_DIR=/mnt/ssd2/aimpromptu/home/sound AITU_SFIZZ_RENDER=/mnt/ssd2/aitu-research/handoff/02-sound/bin/sfizz_render npm run check:printed-sheet`.

Run the browser checks one at a time, and not while the backend tests run on the CPU: under load a
check can time out while the page is right. When another project holds the GPU, skip the checks
that transcribe (`check:flow` without `--no-transcribe`, `check:passage`, `check:journey`,
`time:flow`).

**The scripts that open the app sign in** as the master user (`scripts/session.mjs`), with
`AITU_MASTER_USERNAME` and `AITU_MASTER_PASSWORD` of `.env`, or with `AITU_CHECK_USERNAME` and
`AITU_CHECK_PASSWORD` when these are set: every `check:*` that opens a browser,
`time:flow` and `screenshot`. Without a password they stop at once and say so.

**Every script that clicks or writes in the app works on temporary copies** (of a project, or a
temporary user it makes), never on a project of a library, and removes what it made at the end.

## 6. The notation renderer

The backend lays out and draws the sheet (`aitu_backend/sheet/`, `GET /sheet/{uuid}`): there is no
renderer to build on the frontend side. The old one (`../vexflow-v2`) and its checks left in
implementation 03, Phase 10. See [frontend/rendering.md](frontend/rendering.md).

## 7. Troubleshooting

| Symptom | Check |
|---|---|
| "Could not reach the backend" | `make ps`; the page's server answers 502 when the backend is down. `make logs` shows why |
| A transcription ends at once with no notes | `curl localhost:8765/matrix/engine`. "No CUDA GPUs are available" means the container lost its GPU: `docker compose up -d --force-recreate backend` |
| The model does not load | `GET /matrix/engine` `error`: a missing `HF_TOKEN`, or a licence not accepted on Hugging Face |
| The Mac cannot open `ubuntu:5173` | `make ps`; `WEB_BIND` in `.env` must not be `127.0.0.1`. A page saying the host is not allowed means a name Vite does not know: add it to `AITU_ALLOWED_HOSTS` |
| The Mac cannot open `localhost:5173` | The tunnel closed (the Mac slept). Run it again |
| The page keeps asking to sign in | The session ended (a password changed, the user was disabled, or 30 days passed), or the password is wrong. The master user's first password is `AITU_MASTER_PASSWORD` of `.env` |
| A PDF piece says "The sound could not be made" | The message says what: the samples (`AITU_SOUND_DIR`, section 4b) or the renderer (`AITU_SFIZZ_RENDER`, or an image built before implementation 10) are missing, or a file differs from `sound/assets.json`. **Try again** asks for a new render |
| Upload answers `503` | `ffmpeg` is not on `PATH` (natively) |
| Port 5173 or 8765 already in use | `make stop` (native servers) or `make down` |

## Where to look deeper

- The machines, the folders and the tunnel: [02b-local-setup.md](02b-local-setup.md)
- Tech versions: [02-tech-stack.md](02-tech-stack.md)
- The piano sound and its assets: [backend/piano-sound.md](backend/piano-sound.md)
- Services and ports: [03-services-overview.md](03-services-overview.md)
- Endpoint detail: [../documentation/services/backend/endpoints.md](../documentation/services/backend/endpoints.md)
- Where files land: [07-database.md](07-database.md) and
  [../documentation/services/backend/paths-and-data.md](../documentation/services/backend/paths-and-data.md)
