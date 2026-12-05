# lab/synth: the look of the real prints (08, Phase 4, task 4.4)

`measure_looks.py build` measures up to 30 real crops per print (never a test PDF) and writes `looks.json` (per print and pooled: median, p10, p90, n). Lengths are in staff spaces (ps, 24 px at the crops), ink threshold 128. Each measure is proved on a drawn image of known values in `tests/test_synth_noise.py`.

- `line`: staff lines are the rows kept by a horizontal opening (1.5 ps) that cover half the width; thickness = ink coverage (1 - v/255) summed over a column band of +-0.3 ps, median of the clean columns (band edges on paper). `ramp`: pixels with coverage 0.1 to 0.9 in that band, per edge. `line_jitter`, `edge_jitter`: spread (5th to 95th percentile) of thickness and of centroid after a 15-column median high-pass.
- `gap_fraction`, `gap_rate`: columns of a line's extent with no ink near its centre, and gaps per 10 ps of line. A whole note or a hollow head on a line also counts (a little noise).
- `skew_deg`, `curve`: line fit of the centroids (degrees; the crop is straightened first when the slope is over 0.15 degrees, then no jitter is given); `curve` = largest deviation of the quadratic fit from its line, in ps.
- `stem`: vertical strokes of at least 2 ps (vertical opening), not bar lines (staff top to bottom, or longer than 5 ps); median coverage of a 16 px window per row, away from staff line rows. `beam`: horizontal strokes of at least 1.8 ps and 0.3 ps thick (two openings), column coverage divided by the cosine of the slope; NaN without beams.
- `ink_level`, `paper_level`: median grey of the ink cores (3x3 erosion) and of the pixels above 155; `paper_noise`, `paper_blot`: std of paper far from ink (7x7 dilation), and of its blur (sigma 8 px): grain and unevenness. `grey_per_ink`: pixels between 30 and 225 per ink pixel. `ink_ratio`: share of pixels below 128.
- `speck_density` (per 100 000 px), `speck_size` (sqrt of the area, ps): isolated ink blobs of at most 0.04 ps2. `hole_density` (per 1 000 ink px): white blobs of at most 0.04 ps2 inside the ink.
- `renderer` in `looks.json`: the pooled p10 to p90 of `line`, `stem`, `beam` that the renderer draws its clean shapes with (the damage keeps thickness: blur plus a threshold near 0.5 keeps the area).

`paper_patches.py` cuts blank windows (96 px) of the real crops and línea images (no ink blob above 25 px) into `/mnt/ssd2/aimpromptu/ocr/synth/paper/` with `index.jsonl`; `noise.py` blends one in.

## The joined generator (agent G3a): look, damage, sets, pages

Run from `aitu-backend/` with `PYTHONPATH=ocr taskset -c 16-31 uv run --with verovio==6.4.1 python -m ...`.

- **One real crop per synthetic image.** `gallery.py calibrate` adds to `looks.json` (keys only added): per print `crops`
  (the measures of every real crop of the print, plus `beam2`, its PDF's `native` px per staff space and `bpc`),
  `beam_render` (quantiles of `beam2`), and at the top `width_ratio` (per print: real crop width over the drawing's at
  Verovio's default spacing, snapshot crops). `noise.sample_ref` draws one real crop of the print; `noise.sample_look`
  and `noise.sample_params` copy its numbers together (a grey soft page and a crisp black page of one print are not
  mixed into an image that is neither). `beam2`: G2's `beam` measure takes thick staff lines (0.2 ps and more) for
  beams; measured again after the staff lines are removed (`gallery.unstaff`) it gives 0.60 instead of 0.33 on
  unknown-12.
- **Units of `Look`** (found here, G1's README says staff spaces): `staff_line`, `stem`, `ledger`, `bar` and
  `thick_bar` are Verovio's MEI units, half a staff space (0.3 draws a 0.15 ps line); `beam` is in staff spaces.
  Verovio draws staff lines of at most 0.15 ps: thicker ones (unknown-03, -07, -12: 0.23 to 0.25 ps) are thickened in
  the image by the `ink` step of `noise.py` (`staff_extra`, from the labels' staves; nothing moves). Heavy ink prints
  also get `ink.spread` (every stroke and head grown, `noise.spread_of`); the renderer draws that much thinner.
  Beams are drawn at most 0.62 ps thick (`noise.BEAM_MAX`): Verovio puts beams 0.75 ps apart, a thicker beam closes
  the white between two (real 0.69 ps beams of unknown-06 and the Paderewski fantasia have a wider pitch).
- **The damage** (`noise.py`, its docstring has the chain): at the native resolution of the PDF (cap 60 px per space;
  1-bit: threshold, area resampling down / linear up; grey under 24 px per space: nearest up, as the PDF renderer
  does, 4-bit: 16 levels); edge noise only in the ramp of the edges, and the spine of a stroke is kept (never a fragment
  on the paper, never a cut line); breaks only on thin strokes and only where the reference crop's black lines break;
  specks: irregular clusters of a few scan pixels, at most 0.016 ps2 (a staccato dot is 0.07), plus single-pixel dust;
  pinholes inside the ink; real paper patches of the same PDF whose own specks are not more than the reference crop's,
  levelled to white (their grain and specks, not their tint), a different patch per tile. Vector prints: the PDF
  renderer's antialiasing only, plus a 0.45 px softening.
- `make.py`: the set maker (docstring); `--verify-ink SET`: share of head centres on ink (or inside a hollow head's
  ring) and of stems over a dark vertical run.
- `gallery.py`: `set SET` (the page of a set, served at
  `http://192.168.0.112:8099/08/runs/phase4/synth-gallery/<set>/index.html`), `pairs OUT` (real crop above, the
  same annotation drawn in the look of that print below, and an enlarged cut of both), `realism TAG` (real against
  synthetic measures per print and pooled, and a real-or-synthetic classifier with 5-fold cross-validation; tables in
  `/mnt/ssd2/aimpromptu/ocr/runs/phase4/synth-g3a/real-vs-synth-<TAG>.txt`).
- Calibration (`noise._CAL`), set by hand from `realism` and the pairs. Classifier accuracy on the measures, 33
  prints: 0.99 (trees) / 0.98 (logistic) for G1's default look + G2's damage, 0.82 / 0.67 now (50 % would be
  indistinguishable). What still gives the synthetic crops away is in the report of G3a.

## Neighbours and font weights (`make.py`)

- `--neighbours P` (default 0.7): per side, with chance P, a neighbour compás is drawn (`make(left=, right=)`): a real truth of the dataset with the same pentagramas (and the same clefs when one exists; 30 % of them a mutation of it), picked by a separate generator `[seed, i, 1]`, so the image's other draws and the truth (`ann/<id>.ann`) are the same with or without it. Its objects are `in_truth: false`. The engine's cut shows only 1 staff space of a neighbour (`MARGIN` in `aitu_ocr/synth/__init__.py`, not changed); with a neighbour the set maker passes `margin` uniform in 1.5..3.5 spaces. A sample whose neighbours fail a check is tried once more without them. The right neighbour is not drawn after `bar final`, and none is drawn left of a compás that starts with clefs; each crop row has `neighbours: {"left", "right"}` of what is really drawn, `stats.json` the counts.
- `--fonts "Leipzig:3,Bravura:3,Leland:3,Gootville:2,Petaluma:0.5"` (default): weighted choice of the font; weight 0 leaves a font out.

## Set of 2026-12-05 for the new format (`set-a2-check`)

`/mnt/ssd2/aimpromptu/ocr/synth/set-a2-check/` (300 images, `--source truth,mutate,compose --seed 7 --clutter 0.5`, 23 refused of
323 tried): made with the generator after the changes of W4b (columns of silencios, three pentagramas of one size, a nota de
adorno in the column of the other pentagrama, a key change at the start of the crop). `--ocr truth` on it gives 1.000 / 1.000 /
1.000 (582 samples), also with `SCORE_RESTS = True`. It holds 8 samples with 11 `rest` lines (17 silencios in truth in the
labels), 10 of three normal pentagramas, 6 with a `key` mark at the start and 2 with a nota de adorno in a column of the other
pentagrama. The composer draws two new recipes (`ruido/silencios`, `pentagramas-extra/linea-de-tres-pentagramas`) in the
`compose` source; `make.py` itself did not change. Objects of class `rest` in truth are the silencios of `rest` lines
(`labels/*.json`: `role: "column"`), every other `rest` is clutter.
