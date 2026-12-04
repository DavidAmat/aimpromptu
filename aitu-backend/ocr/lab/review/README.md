# lab.review

The review page of the dataset's ground truth (plan 08, task 3.8): per sample, the crop, the drawing of its `.ann` by
the app's engine (`aitu_ocr.drawing.draw`) at the crop's staff space, the annotation, and the buttons "Bien" / "Mal"
(with a note). Pages in Spanish: the index (sections -> subsections with counts: muestras, revisadas, mal, cambiadas,
and the ontology's definition) and one page per subsection, with filters by dataset, estado and split.

URL: <http://192.168.0.112:8100/>

## Start and stop

From `aitu-backend` (pid file and log in `/mnt/ssd2/aimpromptu/ocr/runs/review/`):

```sh
ocr/lab/review/run.sh start      # the examples of Phase 2
ocr/lab/review/run.sh status
ocr/lab/review/run.sh stop
```

The dataset of Phase 3 (alone, or with the examples):

```sh
ocr/lab/review/run.sh restart \
  --dataset dataset=ocr/dataset/samples:/mnt/ssd2/aimpromptu/ocr/crops/dataset \
  --dataset examples=ocr/dataset/examples:/mnt/ssd2/aimpromptu/ocr/crops/phase2-examples
```

`--dataset [name=]folder:images` (repeat it); the name goes into each verdict. In the foreground:
`CUDA_VISIBLE_DEVICES= PYTHONPATH=ocr:src taskset -c 16-31 .venv/bin/python -m lab.review --dataset ...`
(`--port`, default 8100; `--reviews`, default `ocr/dataset/reviews.jsonl`; `--cache`).

## Data

- The dataset files are read again when they change (no restart for new samples, annotations or splits).
  The ontology's `aliases` are applied to the samples' `section/subsection`.
- Verdicts: one JSON line appended to `ocr/dataset/reviews.jsonl` per click: `time` (Europe/Madrid), `dataset`,
  `sample`, `crop`, `ann_sha1` (of the annotation shown), `verdict` (`bien` | `mal`), `note`. The latest line per
  (dataset, sample) wins. A sample whose `.ann` changed after its verdict shows "cambiado desde la revisión"
  (estado `cambiado`).
- Drawings: a worker process (`worker.py`) per version of the engine code; the version is a hash of the mtimes of
  `aitu_ocr/second_pass/`, `aitu_ocr/drawing.py`, `aitu_ocr/annotation/` and `src/aitu_backend/sheet/`, so a
  change of that code redraws on the next page load. Cache: `/mnt/ssd2/aimpromptu/ocr/runs/review/cache/<version>/
  <sha1 of the .ann>.json` (the last 3 versions kept). A drawing that fails shows its error; the second pass's
  problems are listed under the drawing.

Every line is also appended to a backup, `/mnt/ssd2/aimpromptu/ocr/runs/review/reviews-backup.jsonl` (`--backup`).
`reviews.jsonl` is only appended to. `GET /api/reviews` returns the latest verdict per sample as JSON. In the page,
the notes of open "Mal" forms are kept in localStorage until the server confirms the save; "Guardar todo" (bottom
right) saves every open form.

Read the verdicts:

```python
import json
latest = {}
for line in open("ocr/dataset/reviews.jsonl"):
    o = json.loads(line); latest[(o["dataset"], o["sample"])] = o
mal = [o for o in latest.values() if o["verdict"] == "mal"]
```

## /errores

`/errores` (link in the index header) lists again the crops of `ocr/dataset/review2.csv` (crop, group, time, note; read again when it changes), by group
(`?g=<group>` filters one): the user's earlier note, a badge (corregido / sin cambios when the `.ann` sha1 differs from / equals that of the latest "mal" verdict;
quitado; "revisado de nuevo" after the csv time), the card of `/compases` (same verdict endpoint, one line per sample into `reviews.jsonl`) and, if
`/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/<group>/before/<crop>.ann` exists, a collapsed diff "Anotación anterior".

## Always on (systemd user service)

The live page runs as `~/.config/systemd/user/aitu-review.service` (copy in this folder): `Restart=always`, started at boot
(linger is on). `systemctl --user restart aitu-review.service` after a change; `run.sh` is for other ports and tests.
Every click is appended to `reviews.jsonl` (fsync) before the page answers, and to `/mnt/ssd2/aimpromptu/ocr/runs/review/reviews-backup.jsonl`.
