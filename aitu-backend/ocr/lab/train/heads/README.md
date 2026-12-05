# lab/train/heads (08, Phase 4, e01)

Head network: fully convolutional (2.58 M parameters, ResNet blocks with dilations), grey crop at 12 px per staff space in, stride 4 out:
6 centre heatmaps (filled, hollow, whole, each normal or small) + 2 offsets. CenterNet focal loss. `train.py` (augment: scale 0.85-1.15,
rotation ~0.8 deg, patches 256x384, contrast), `eval.py` (real val crops: multiset of (pentagrama, place) vs truth and vs a run's readings; held-out
synthetic images; drawings), `data.py`, `model.py`. Sets: `make.py --only-split train` (sources from train truths only). Results: `/mnt/ssd2/aimpromptu/ocr/runs/phase4/e01/results.json`.
Train 15 000 steps, batch 24, about 12 minutes each, under 1.6 GB GPU. Run commands are in the docstrings.
