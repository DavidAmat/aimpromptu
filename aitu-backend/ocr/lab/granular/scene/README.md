# lab/granular/scene: one pass of all the detectors (the scene)

Owner: subphase 3B.3.1 (plan `context/implementations/08-ocr-best/08-plan-phase-3B.md` section 6.1). This file is the contract between the scene and its readers
(3B.3.2 the reader, 3B.3.4 the checker, the viewer). A change of a field is written here first and told to the sessions that read it.

## 1. What a scene is
- One scene = what every detector of `lab/granular/det/` found on **one línea** (both hands, the Phase 1 segmenter's línea, drawn by `det.lineas.cut_page` at 24 px per
  staff space), after the conflicts between detectors are solved (section 4). It is a decision, not a list of candidates: every item in it passed its detector's threshold
  (`params` says which) and the user's hard rules of `det/README.md`.
- A **crop scene** is the same thing cut to a pasajes crop (`crop_scene(linea_scene, crop_id)`, section 5): the detectors always run on the whole línea, never on the crop.
- Every coordinate is in pixels of the scene's own image (the línea image, or the crop image for a crop scene), 24 px per staff space, origin at its top left.
- Ids (`h3`, `g0`, `f2`, `a1`, `s4`, `al7`...) are unique inside one scene file and mean nothing across files.

## 2. Files
    /mnt/ssd2/aimpromptu/ocr/granular/scene/lineas-<split>/<pdf>__pNNNN__lN.json   (+ .png: the grey línea image the detectors saw)
    /mnt/ssd2/aimpromptu/ocr/granular/scene/crops-<split>/<crop id>.json            (the crop scenes; the image is the pasajes crop: /mnt/ssd2/aimpromptu/ocr/crops/dataset/)
    /mnt/ssd2/aimpromptu/ocr/granular/scene/index-<split>.json                      ({"lineas": [...], "crops": {crop id: {"linea", "box", "shift", "ncc"}}, "version", "written"})
In the index, `box` = the crop's box in línea pixels (`shift` + the crop's size): the reader may cut the compases of a crop from the línea scene itself.
`<split>` = the granular split of the crop's page group (`dataset/granular/splits.csv`): `val` (190 crops, 169 líneas) and `train`. **`test` is written only by 3B.3.5.**
The files are overwritten when the scene gets better; `version` in each file says which code wrote it.

Python (`aitu-backend/ocr` on the path):

    from lab.granular.scene import Scene, load_scene, crop_scene
    sc = Scene(device="cuda")                       # every detector loaded once
    scene = sc.read(img, staffs, bars=None)         # img: grey uint8 línea at 24 px / space; staffs: list of det.claves.rules.Staff (the segmenter's: staffs_from_seg)
    scene = sc.read_linea(pdf, page, linea)         # draws the línea and takes its staffs and bars from the segmenter
    scene = load_scene("val", "beethoven__sonatas_32__p0010__l3")
    cs = crop_scene(scene, "beethoven__sonatas_32__p0010__l3__c2")

## 3. The JSON of a scene
    {"version": "...", "image": {...}, "staffs": [...], "compases": [...], "bars": [...],
     "heads": [...], "grupos": [...], "figuras": [...], "adornos": [...], "orphans": [...],
     "silencios": [...], "alteraciones": [...], "puntillos": [...], "numeros": [...],
     "claves": [...], "armaduras": [...], "octavas": [...], "trinos": [...],
     "dropped": [...], "params": {...}, "timing": {...}}

### 3.1 The image
`"image": {"kind": "linea"|"crop", "id", "pdf", "page", "linea", "size": [w, h], "origin": [x0, y0], "zoom", "space": 24, "box_pt": [x0, y0, x1, y1]}`
- `origin` = the image's top left in the pixels of the whole page drawn at `zoom` px per PDF point (as `det/lineas.py`). A crop scene also has `"crop": crop id` and
  `"shift": [dx, dy]`: crop pixel (x, y) is línea pixel (x + dx, y + dy).

### 3.2 Staffs, compases, bars (the segmenter; trusted)
- `"staffs": [{"index": 0, "role": "upper"|"lower"|"single"|"extra", "extra": null|"ossia"|..., "small": false, "x0", "x1", "lines": [[x, y0, y1, y2, y3, y4], ...]}]`, top to
  bottom; `lines` samples the five lines (top to bottom) every 32 px from `x0` to `x1`, linear between samples. These are the lines the detectors used. `index` = the
  `pentagrama` of every item below. All staffs of one línea are played together, except an `extra` that is `ossia` or `other-instrument`.
- `"compases": [{"index", "number", "x0", "x1", "left": bar index, "right": bar index, "cont_prev", "cont_next"}]` (index from 1, as the segmenter).
- `"bars": [{"x", "kind": "start"|"none"|"normal"|"double"|"final"|"repeat-start"|"repeat-end"|"repeat-both", "joined", "score": null}]`, left to right. There is no bar-line
  detector: these are the segmenter's, and a wrong or missing one is measured apart (section 6).

### 3.3 Notes: one list of heads, one owner each
- `"heads": [{"id": "h0", "box", "pentagrama", "place", "hollow": bool|null, "small": bool, "score", "owner": "grupo"|"figura"|"adorno"|"orphan", "of": "g0"|"f3"|"a1"|null}]`
  - `place` = half spaces from the bottom line of its pentagrama (0 = bottom line, 8 = top line, -2 = first ledger line below), computed once here with the ledger lines
    counted on the ink (`det/figuras/ink.Ink.place`, the logic of `lab/ocrs/layer1_staff.py`). The reader never computes it again.
  - `pentagrama` of a head in the gap between two pentagramas (`scene-5`, `ledger.py`, switch `ledger.ON`): the pentagrama whose ledger lines in the ink reach it (every ledger line between the staff's edge and the head
    found as a thin line, not the edge of a beam); when the ink shows both or neither, the pentagrama of the other heads of its own palo if they all stand in one of the two; else the nearest. The place is then counted in that
    pentagrama. The heads moved are listed in `params.ledger` of the línea scene (head, old, new, why). One palo with heads inside both pentagramas (Debussy) is left as it is.
  - Every head the detectors are sure of is in this list exactly once. A head in no grupo, figura or adorno is `owner: "orphan"` and its id is also in `"orphans"`.
  - `why`: for an orphan the reason it has no unit (the detector's own reason for dropping it, e.g. `small-no-unit`, `chord-neighbour`; or `no-unit`, `small`, `en-grupo`, `unit-dropped`); `null` for any other head.
- `"grupos": [{"id": "g0", "box", "score", "pentagramas": [0, 1], "members": [{"palo": box, "up": bool, "tip": [x, y], "heads": [ids], "left", "right", "figure": 8|16|32|64,
  "score"}], "polys": [{"level", "stub", "points"}]}]` (det/README section 2); members left to right. A grupo of notas de adorno is never here.
- `"figuras": [{"id": "f0", "box", "heads": [ids], "palo": box|null, "up": bool|null, "ganchos", "gancho": box|null, "figure": 1|2|4|8|16|32|64, "subgrupo", "palo_broken",
  "same_note", "pentagrama", "score"}]` (section 10). A nota de adorno is never here.
- `"adornos": [{"id": "a0", "box", "kind": "figura"|"grupo", "slash", "members": [{"heads": [ids], "palo", "up", "ganchos", "figure", "left", "right"}], "polys", "pentagrama", "score"}]` (section 11; `left` / `right` as in a grupo,
  copied from the grupo the adorno came from; 0 for a figura).
  `in_time` small notes (an orchestra's notes, a small pentagrama, a long run) are NOT adornos: they stay grupos or figuras with `small: true` heads.

### 3.4 Everything else (each refers to heads by id where it belongs to one)
- `"silencios": [{"id": "s0", "box", "kind", "puntillo": box|null, "pentagrama", "score"}]` (section 4).
- `"alteraciones": [{"id": "al0", "box", "kind", "small", "parens", "pentagrama", "place", "head": id|null, "score"}]` (section 8). `head` = the nearest head in pixels to its
  right in the same pentagrama (the 3B.2 notes: the place of a sign is less reliable than the nearest head), except in a staggered chord: a head at the sign's own place in the
  same first column (at most 1.5 spaces farther right) wins (`assemble.alt_head`, `scene-4`); the alteraciones of notas de adorno are here too, with their head.
- `"puntillos": [{"box", "of": "nota"|"silencio", "head": id|null, "silencio": id|null, "order": 1|2, "pentagrama", "score"}]` (section 9).
- `"numeros": [{"box", "n", "bracket": box|null, "grupo": id|null, "members": [member indexes], "heads": [ids], "pentagrama", "score"}]`: only the sure ones (`numeros.sure`).
  `members` = the members of `grupo` the number covers: those whose palo lies under the bracket (± 0.5 space), else the `n` neighbouring members nearest the number's centre;
  `heads` = their heads. A number may cover part of a grupo, and one grupo may have two numbers.
- `"claves": [{"id", "box", "kind": "clave-de-sol"|"clave-de-fa", "small", "pentagrama", "score"}]`; `"armaduras": [{"box", "kind", "count", "signs": [{"box", "kind"}],
  "pentagrama", "score"}]` (section 6).
- `"octavas": [{"kind", "numero": box|null, "linea": box, "line": [[x, y], ...], "x0", "x1", "has_start", "has_end", "hook", "pentagrama", "side", "score"}]` (section 7);
  `x0`, `x1` = the x range of the notes it covers (the number's left edge to the line's end).
- `"trinos": [{"box", "kind": "tr"|"zigzag"|"tr-zigzag", "wave": box|null, "head": id|null, "alteracion": {"box", "kind"}|null, "pentagrama", "score"}]` (section 12).

### 3.5 For the viewer and the checks
- `"dropped": [{"detector", "item", "why", "box", "score"}]`: what a detector's rules or the conflicts of section 4 took out. The reader ignores it.
- `"params"`: the runs and the thresholds used. `"timing"`: seconds per detector and in all.

## 4. Conflicts (one owner per printed mark; 3B.3.1.2; code `conflicts.py`, called from `assemble.build_scene`)
- Notas de adorno take their heads out of Grupos and Figuras (`grupos_de_adorno`, `figuras_de_adorno` of `det/adornos`); `in_time` ones stay normal notes.
- A sign of an armadura is no alteración; the dot of a silencio or of an octava's line is no puntillo; a digit of an octava is no número.
- A head the Grupos network is sure of (score >= 0.5) that ends in no grupo, figura nor adorno is an `orphan` with its `why`, never lost in silence. Only a head that a rule proved is no note goes to `dropped`: the detectors'
  `cut-by-edge` (a note of the neighbour línea), `no-ledger-lines`, `no-pentagrama` (a text, a metronome mark), `small-no-unit` and `no-palo` (seen on val: slur ends, dots, a "Ped.", a metronome mark), and the scene's own
  `outside-pentagramas`, `armadura` (a head in no unit on a sign of an armadura), `silencio` (a small head of a figura, or in no unit, inside a silencio's box: the rest's blob). `chord-neighbour` and every unknown reason stay orphans.
- An orphan that a stem serves (the stem stands at the head's edge and runs over it) or that is stacked on a head of a chord belongs to that figura or grupo member (`conflicts.unit_serving`, `unit_touching`); small heads never.
- A puntillo of a nota inside an alteración's box is a stroke of that sign (`why: alteracion`).
- `outside-pentagramas`: a head farther than 6 staff spaces from every pentagrama of the línea with no ledger line found on the way is no note of the línea (a footnote's example printed under it): it is out, and its grupo or figura with it when it has no head left.
- What a conflict takes out goes to `dropped` with `"detector": "scene"` and its reason. `conflicts.audit` counts the pairs of items of different detectors whose boxes still overlap in finished scenes.
- `cache.py` keeps what the detectors gave (one `.pkl` per línea) so that a change of this section is tried on all val scenes in seconds, without the GPU (`python -m lab.granular.scene.cache capture|rebuild`).

## 5. Crop scenes
`crop_scene(scene, crop_id)` cuts a línea scene to the box of a pasajes crop (found inside the línea by the pixel grids and checked by the normalised correlation, as
`det/lineas_measure.py`). An item is kept when its box centre lies in the crop; a grupo, an adorno or an octava only when its box lies wholly inside (± 2 px; a grupo
cut by the crop's border is left out, as the measures do), and its heads with it. Staffs, compases and bars are cut to the crop; indexes of pentagramas stay those of
the línea.

## 6. What is measured (3B.3.1)
- Per detector on the crop scenes of granular val: the same numbers as in the 3B.2 notes (a scene must not lose what the detector alone found).
- Bar lines of the segmenter against the bar marks of the truth of the val crops: missing, extra, wrong kind.
- Time per línea, per detector and in all (target 1.5 s a línea or less, líneas and pages in parallel).
