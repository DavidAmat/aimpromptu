# lab/train/dense (08, Phase 4, e05)

Dense net: the trunk and head branch of the e02 B1 head net plus a 38-channel branch at stride 4 (stem, beam and clutter masks; stem-tip
heatmap with offset and three count maps: beams left, beams right, ganchos; 10 sign heatmaps; puntillo; tuplet digit; fingering digit;
shared offset and size). 2.88 M parameters. `train.py` (20 000 steps, batch 16, 10 min, 1.3 GB; last 300 images held out; real e02 crops
supervise heads only), `eval.py` (held-out synthetic, real val weak checks, dets JSON, drawings), `dets.py` (decode, crop-PNG pixel coordinates).
Results and dets: `/mnt/ssd2/aimpromptu/ocr/runs/phase4/e05/` (`results.json`, `dets-val/`, `draw/`); weights `/mnt/ssd2/aimpromptu/ocr/models/e05/D1/last.pt`.
