# Grupos (beamed groups): notes

## 1. Research (2026-12-09)
1. Audiveris BEAMS step (audiveris.github.io): stems erased, morphological closing/opening with a disk of the beam thickness, glyphs filtered by width, mean thickness, slope; thick glyphs split into stacked levels; hooks. Worth trying (trial T1).
2. Run-length coding + line adjacency graph (Carter & Bacon 1992; used for staff removal in later work): vertical runs linked column to column, a beam is a long chain of runs of one thickness. Worth trying (T2).
3. Run-length vs Hough (ISMIR 2006, 1 030 images): run-length more precise and 5x faster than a blind Hough. So no blind Hough; a search with both ends on known stems is another thing (T3).
4. Beam = straight line between its first and last stem (engraving rule, used by the parallelogram search of rule systems): search (y at first stem, y at last stem), score = fill of thick ink. Worth trying (T3).
5. MUSCIMA++ / MuNG: grupo = graph of beam -> stem -> head edges. The truth gives the nodes and edges here; only the place is missing. Idea kept: a level touches each stem it joins (proof).
6. Edge prediction on detected objects (arXiv 2409.00316): needs beam detections first. Not here.
7. DeepScores / Mask R-CNN instance segmentation (arXiv 2408.15002): learned, synthetic fonts, needs a GPU; our detectors come after this dataset. Not here.
8. Deep watershed detector (arXiv 1805.10548, 1810.05423): bad on long thin slanted objects. Not here.
9. Staff removal comparison (Dalitz 2008): removal eats stems and beams near lines. So: no staff removal, the vertical opening (thicker than a line) drops the lines.
10. Beam height clustering (arXiv 2610.24530): counts levels from the beam block's height; kept as the check for levels that touch.

### 1.1 Segmentation and oriented objects (the user's idea: the beams as shapes, not boxes)
1. DeepScoresV2 (ICPR 2020; oriented boxes + instance masks; CC BY 4.0 by the ZHAW record): its authors say upright boxes fit beams badly, oriented ones 13 % less background. Confirms the idea; synthetic prints, so not needed to label our scans, possible later as training data for the detectors.
2. oemer / homr (U-Net semantic masks, notehead / stem-rest / beam classes; homr is AGPL): could only label (no code copied). The beam class is a mask without instances: the packs would still have to be made by rules. Not needed: our D3L beam map gives the same signal.
3. Mask R-CNN / Mask2Former / YOLO-seg (arXiv 2408.15002): instance masks of symbols, better in dense scores; needs training. Only if the ink methods fail (with our synthetic crops).
4. Oriented boxes (YOLO-OBB and others): a level = one oriented box = our parallelogram. A good target FORMAT for the detector of 3B.2 (the `polys` field serves it). Ultralytics is AGPL.
5. SAM-style: pretrained, usable to label only; masks of thin parallel bars 5 px apart are weak (and prompts are needed for each bar). Not tried.
6. LSD (AGPL) / M-LSD (Apache 2.0) / DeepLSD (MIT): thin edges; a beam gives 2 edges that must be paired again; the ink run of a beam is easier. Idea kept: parallel segments of one slope = a pack.
7. Chosen: own ink code, each level one parallelogram (rectify the ink along the beam's line, read the bars as horizontal bands).

## 2. Trials (440 grupos, 40 per subgrupo; scratchpad `grupos/trial.json`, `harness.py`)
- T1 blind segmentation: thick ink -> parallelograms -> packs -> grupos by their palos (Sonnet).
- T2 run-length / line-adjacency graph: vertical runs chained column to column from palo to palo (Sonnet).
- T3 guided parallelogram: search of (y at first palo, y at last palo), then the ink rectified along that line (B).

### 2.1 Result (same 440 grupos, palos of palos.py in T3)
| trial | accepted | audit on the accepted | why not |
|---|---|---|---|
| T1 blind segmentation | 245 (272 when a palo may jump 3 px of white) | G1 0, G2 1, G3 0 | levels miscounted when they touch; packs of other grupos taken apart by stems |
| T2 run-length graph | 288 | G1 0, G2 4, G3 0 | palos up and down not possible; chains break on specks and on staff lines |
| T3 guided parallelogram | 397 | G1 0, G2 10 (staff lines), G3 0 | winner: the search of one straight bar over ALL the palos is itself the proof |
(T1 and T2 rejected on the crude G6 of the trial harness too, 67 and 78 rows, so their real gap to T3 is smaller.)

## 3. `lab/granular/grupos.py` (wired in match.py `_beam_parts`, `build_grupo`; tiles.py `_beams`; schema.py `polys`; review.js)
- Base line: all (y first palo, y last palo); 88 % thick ink between every pair of neighbour palos (80 % as a last try); inside each palo's own unbroken run
  (a palo may end on an inner bar of the pack: old prints), the two end palos or 40 % of all reach the base bar; not a staff line (ink past both ends).
- The ink straightened along the base: rows with ink on 60 % of the columns = bars; the pack = bars at most 14 px of white apart.
- Levels per pair = min of the truth's counts, stubs per side; touching levels by thickness (the crop's own bar thickness). Different: rejected.
- Other rejections: a bar going on past the end palos, a hole of more than 4 px in a bar, a shape under 86 % ink, white (the user's rule), a palo on no bar.
- `_palos_by_the_bar` (match.py): a palo refused only because no thick bar was seen at its tip (`palo-no-beam`) is taken as its ink goes; grupos.py proves the bar.
- Output: `polys` [{level, stub, points}] per red box; the palos of the grupo end at the pack's outer edge.
- Scripts (scratchpad `grupos/`): `rebuild.sh`, `pdraw.py`, `fdraw.py`, `r4.py` (bars beside the pack that no shape covers), `marks.py`, `cmpba.py`.
