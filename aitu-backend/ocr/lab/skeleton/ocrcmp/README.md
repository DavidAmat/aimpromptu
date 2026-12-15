# Text OCR comparison for the work skeleton (09 Phase 3, task 3.3)

Three engines in three separate environments under `/mnt/ssd2/aimpromptu/ocr/skeleton/envs/` (CPU only; nothing in the app's
`.venv`). One harness: the same crops through every engine, one scorer.

## Rebuild the environments

```bash
E=/mnt/ssd2/aimpromptu/ocr/skeleton/envs; mkdir -p $E; cd $E
export UV_CACHE_DIR=$E/.uvcache                      # pip cache on the SSD
PY=/home/david/.pyenv/versions/3.12.11/bin/python

# PaddleOCR 3.x (PP-OCRv5 mobile detector + latin recognizer, models auto-downloaded from the official host on first use)
uv venv --python $PY paddle
uv pip install --python paddle/bin/python paddlepaddle paddleocr          # paddlepaddle 3.3.1 (CPU wheel), paddleocr 3.8.0
# models go to $E/paddle_models (run_paddle.py sets PADDLE_PDX_CACHE_HOME); first run: PP-OCRv5_mobile_det, latin_PP-OCRv5_mobile_rec

# docTR (CPU torch from the official PyTorch CPU index; weights from the mindee releases into $E/doctr_models)
uv venv --python $PY doctr
uv pip install --python doctr/bin/python --index-url https://download.pytorch.org/whl/cpu torch torchvision
uv pip install --python doctr/bin/python python-doctr                      # 1.2.0 (torch 2.15.0+cpu)

# Tesseract 5.5 (no sudo, no apt): micromamba from conda-forge; the package brings all the tessdata (eng deu fra ita pol ...)
mkdir _mm_dl && cd _mm_dl && curl -sL https://micro.mamba.pm/api/micromamba/linux-64/latest | tar xj && cd ..
export MAMBA_ROOT_PREFIX=$E/_mamba_root
./_mm_dl/bin/micromamba create -y -p $E/tesseract -c conda-forge --override-channels tesseract
./_mm_dl/bin/micromamba install -y -p $E/tesseract -c conda-forge --override-channels tesserocr pillow numpy   # in-process API
```

Sizes on disk: paddle 1.2 G (+13 M models), doctr 1.4 G (+158 M weights), tesseract 751 M (+ 918 M micromamba package cache in
`_mamba_root`, deletable), uv cache 94 M.

Paddle 3.3.1 CPU needs oneDNN off (`enable_mkldnn=False`, the default of `run_paddle.py`): with it the first call fails with
`NotImplementedError ... ConvertPirAttribute2RuntimeAttribute`.

## Files

| File | Runs in | What |
|---|---|---|
| `heading.py` | app venv (pure Python) | `parse_heading(text)` -> opus, number, key, catalogue, title words |
| `make_crops.py` | app venv | crops (space above the top staff line of the first línea; whole page if no staffs; `--also-page`) at chosen dpi + manifest |
| `run_paddle.py`, `run_doctr.py`, `run_tesseract.py` | their env | manifest -> JSONL `{"id","engine","lines":[{"text","box","conf"}],"seconds"}` + `<out>.meta.json` (load time) |
| `runio.py` | shared | manifest in, JSONL out, timing (one untimed warm-up call first) |
| `score.py` | app venv | opus/number match, title recall, CER, seconds per crop, one table |
| `chopin_sample.py` | app venv | 30 one-work Chopin files, page 1: `pages.jsonl`, `truth.jsonl` (file names), `truth_checked.jsonl` (what the crop prints) |
| `sheet.py` | app venv | contact sheets of heading crops, to look at them |

## Run

```bash
cd aitu-backend; M=/mnt/ssd2/aimpromptu/ocr/skeleton/ocr/chopin1; E=/mnt/ssd2/aimpromptu/ocr/skeleton/envs; R=ocr/lab/skeleton/ocrcmp
PYTHONPATH=ocr:src .venv/bin/python -m lab.skeleton.ocrcmp.chopin_sample --out $M
OMP_NUM_THREADS=4 PYTHONPATH=ocr:src taskset -c 24-27 .venv/bin/python -m lab.skeleton.ocrcmp.make_crops --pages $M/pages.jsonl --dpi 200 300 --also-page --out $M
for d in 200 300; do
  taskset -c 24-27 $E/paddle/bin/python    $R/run_paddle.py    --manifest $M/d$d/manifest.jsonl --out $M/runs/d$d/paddle.jsonl    --threads 4
  taskset -c 24-27 $E/doctr/bin/python     $R/run_doctr.py     --manifest $M/d$d/manifest.jsonl --out $M/runs/d$d/doctr.jsonl     --threads 4
  taskset -c 24-27 $E/tesseract/bin/python $R/run_tesseract.py --manifest $M/d$d/manifest.jsonl --out $M/runs/d$d/tesseract.jsonl --threads 4
  PYTHONPATH=ocr:src .venv/bin/python -m lab.skeleton.ocrcmp.score --truth $M/truth_checked.jsonl --runs $M/runs/d$d/*.jsonl --label d$d
done
```
Tesseract variants: `--name tesseract-psm7 --psm-heading 7` (also `--lang eng`). docTR variants: `--det db_mobilenet_v3_large --reco crnn_mobilenet_v3_small`.
Paddle variants: `--det-side 1000`, `--rec PP-OCRv5_server_rec`.

Tests: `cd aitu-backend && PYTHONPATH=ocr:src .venv/bin/python -m pytest ocr/tests/test_skeleton_heading.py -q`.

## The real-heading comparison (09 Phase 3, task 3.3, second part; dev books only)

| File | What |
|---|---|
| `testset.py` | the crops the pipeline reads at the 256 true work starts, 116 part starts and 149 negative líneas of the 10 dev books: every non-recurring text box (modes `d150 d200 d300 dada`, adaptive) and one strip per línea (`s150 s200`, trimmed `s150t s200t s300t`); `groups.jsonl` is the truth per group |
| `subset.py` | a stratified subset (90 works, 50 parts, 50 negatives) for the slow engines |
| `score_real.py` | opus / number / key / title / CER / part label / negatives' false cues / seconds a crop and a group, by run and by book; `--combine boxes:strip` |
| `shortlist.py` | how many líneas the splitter reads on each dev book (leave-one-book-out layout shortlist) and the OCR seconds |
| `endtoend.py` | `cands` renders the strip of every shortlisted línea, `eval` runs the leave-one-book-out splitter with the text of an engine's run in place of the truth stand-in |

Tesseract with `tesserocr` from the wheel (`uv pip install --target envs/tesserocr_wheel tesserocr`, Tesseract 5.5.4 inside) is read by the
app venv through `AITU_TESSEROCR_PATH=<envs>/tesserocr_wheel` and `AITU_TESSDATA=<envs>/tesseract/share/tessdata`. The runners
`run_tesseract.py` (`--psm-box`, `--psm-strip`, `--var key=value`), `run_paddle.py` (`--box-thresh`), `run_doctr.py` (`--natural`: the
detector sees each crop at its own size) work on any manifest with `kind` box or strip. Results: the report of the subagent and the
notes of Phase 3 (3.3).
