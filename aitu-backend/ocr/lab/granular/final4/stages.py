"""Step 3 of the final run: the four stages of a set from the readings and the checker's answers (code only, no LLM).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 20-27 .venv/bin/python -m lab.granular.final4.stages --set gval|pdev

Reads  ``final4/<set>/reader/<crop>.{ann,boxes.json}``, the checker's inputs ``checker/inputs/f4-<set>/v2/<crop>/{proposed.ann,ids.json}`` and its combined answers ``checker/answers/f4-<set>/best-v2/<crop>.json``.
Writes ``final4/<set>/<stage>/<crop>.{ann,boxes.json}`` for the stages

  checker         the checker's corrections applied (``checker.corrections.apply``)
  checker+guard   the same without the ``place`` corrections the place guard refuses (``fix.place.guard``: the scene's place is sure)
  final           ``checker+guard`` then the same-head fix, last (``full.final.samehead``)

and ``final4/<set>/stages.json``: per crop the corrections with their effect alone on the crop's critical count (``checker.score.score_crop`` against the truth: ``fix`` / ``break`` / ``none`` / ``refused``), the guard's
refusals, the same-head fixes. A crop whose text equals the reader's keeps the reader's ``boxes.json``; a changed crop gets ``boxes.json`` from ``checker.boxmap.boxmap`` on the new text and the set's OCR (heads with no
OCR partner are ``est``), the box file the rule checks and the drawing need.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

import cv2

from ..checker import boxmap as BM
from ..checker import corrections as corr_mod
from ..checker import score as SC
from ..checker.score import _answer_corrections
from ..checker.sets import ROOT as CHECKER
from ..fix.place.guard import guard
from ..full import sets as full_sets
from ..full.final import samehead
from . import INPUTS_NAME, OCR_DIR, RUN, SETS, SPLIT, crops_of, scenes_dir, set_dir

TRUTHS = full_sets.ANN


class SceneCache:
    """the línea scene and image of a crop in a scene root (read once per línea)"""

    def __init__(self, root: Path, split: str):
        self.root, self.split = Path(root), split
        self.index = json.loads((self.root / f"index-{split}.json").read_text())["crops"]
        self._c: dict = {}

    def get(self, crop: str):
        name = self.index[crop]["linea"]
        if name not in self._c:
            p = self.root / f"lineas-{self.split}" / f"{name}.json"
            self._c[name] = (json.loads(p.read_text()), cv2.imread(str(p.with_suffix(".png")), cv2.IMREAD_GRAYSCALE))
        return self._c[name]


def _write(folder: Path, crop: str, text: str, boxes: dict | None) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{crop}.ann").write_text(text)
    if boxes is not None:
        (folder / f"{crop}.boxes.json").write_text(json.dumps(boxes, ensure_ascii=False) + "\n")


def make(set_name: str, truths: Path = TRUTHS, checker_root: Path = CHECKER, crops: list[str] | None = None) -> dict:
    base = set_dir(set_name)
    reader = base / "reader"
    name = INPUTS_NAME[set_name]
    scenes = SceneCache(scenes_dir(set_name), SPLIT[set_name])
    crops = list(crops if crops is not None else crops_of(set_name))
    st = {"set": set_name, "crops": len(crops), "no_inputs": [], "no_answer": [], "per_crop": {}, "boxes_remade": {s: 0 for s in ("checker", "checker+guard", "final")},
          "corrections": {"total": 0, "applied": 0, "refused_by_apply": 0, "guard_refused": 0}, "samehead_fixes": 0, "samehead_crops": 0}
    for crop in crops:
        text = (reader / f"{crop}.ann").read_text()
        rboxes = json.loads((reader / f"{crop}.boxes.json").read_text())
        d = checker_root / "inputs" / name / "v2" / crop
        ans = checker_root / "answers" / name / RUN / f"{crop}.json"
        rec: dict = {"corrections": []}
        chk = gd = text
        if not (d / "ids.json").is_file():
            st["no_inputs"].append(crop)
        else:
            proposed = (d / "proposed.ann").read_text()
            ids = json.loads((d / "ids.json").read_text())
            if not ans.is_file():
                st["no_answer"].append(crop)
            cs = _answer_corrections(json.loads(ans.read_text())) if ans.is_file() else []
            truth = (truths / f"{crop}.ann").read_text()
            per = SC.score_crop(truth, proposed, ids, cs)  # the effect of each correction alone
            chk, applied, refused = corr_mod.apply(proposed, ids, cs)
            scene, img = scenes.get(crop)
            boxes_in = json.loads((d / "boxes.json").read_text())
            gref = set()
            for i, c in enumerate(cs):
                if not isinstance(c, dict):
                    continue
                _, r = guard([c], ids, boxes_in, scene, img)
                if r:
                    gref.add(i)
            kept = [c for i, c in enumerate(cs) if i not in gref]
            gd, applied_g, refused_g = corr_mod.apply(proposed, ids, kept)
            rec["corrections"] = [{"correction": p["correction"], "effect": p["effect"], "guard_refused": p["index"] in gref} for p in per["corrections"]]
            rec["before"], rec["after_checker"] = per["before"], per["after"]
            st["corrections"]["total"] += len(cs)
            st["corrections"]["applied"] += len(applied)
            st["corrections"]["refused_by_apply"] += len(refused)
            st["corrections"]["guard_refused"] += len(gref)
        fin, n = samehead(gd)
        rec["samehead_fixes"] = n
        st["samehead_fixes"] += n
        st["samehead_crops"] += n > 0
        ocr = None
        for stage, t in (("checker", chk), ("checker+guard", gd), ("final", fin)):
            if t == text:
                b = rboxes
            else:
                ocr = ocr or json.loads((OCR_DIR[set_name] / f"{crop}.json").read_text())
                b = BM.boxmap(t, ocr)
                b["crop"] = crop
                st["boxes_remade"][stage] += 1
            _write(base / stage, crop, t, b)
        rec["changed"] = {"checker": chk != text, "checker+guard": gd != text, "final": fin != text}
        st["per_crop"][crop] = rec
    (base / "stages.json").write_text(json.dumps(st, indent=1, ensure_ascii=False))
    return st


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, choices=SETS, dest="set_name")
    a = ap.parse_args(argv)
    st = make(a.set_name)
    print(json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in st.items() if k != "per_crop"}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
