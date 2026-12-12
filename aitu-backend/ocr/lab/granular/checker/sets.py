"""The pilot sets of the checker (Phase 3B.3.4) and their inputs.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 29-31 uv run python -m lab.granular.checker.sets [--variant v1]

- ``p30``: 30 granular val crops, one planted error each from 3B.3.3's ``planted-val.jsonl``, 5 per kind of the closed list (figure, place,
  alteracion, puntillo, lost-note, extra-note); clave and bar are left out (the checker has no correction for them).
- ``c10``: 10 other granular val crops, the truth unchanged (every correction there breaks something right).
- ``real`` (``--set real``): the 190 granular val crops as 3B.3.2's reader read them from 3B.3.1's real scenes
  (``/mnt/ssd2/aimpromptu/ocr/granular/reader/real/<crop>.ann`` + ``.boxes.json``), copied here (the reader rewrites its files in place).
- ``--set <name> --source <dir>`` (3B.3.5): the same for any folder of readings, into ``inputs/<name>/<variant>/`` (the full chain's sets: ``full/<set>/reader/``).

Per crop, ``inputs/<set>/<variant>/<crop>/``: ``proposed.ann``, ``planted.json`` (the record, or null), ``boxes.json`` (``boxmap`` on the
proposed text, as the reader would give it), and the files of ``inputs.build``.
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from lab.granular.checker import boxmap as bm
from lab.granular.checker import inputs as inp

ROOT = Path("/mnt/ssd2/aimpromptu/ocr/granular/checker")
PLANTED = Path("/mnt/ssd2/aimpromptu/ocr/granular/checks/planted-val.jsonl")
KINDS = ("figure", "place", "alteracion", "puntillo", "lost-note", "extra-note")
SEED = 20261212


def draw(seed: int = SEED) -> dict[str, list[dict]]:
    rows: dict[str, dict[str, dict]] = {}
    for line in open(PLANTED):
        r = json.loads(line)
        rows.setdefault(r["crop"], {})[r["kind"]] = r
    crops = sorted(rows)
    rng = random.Random(seed)
    rng.shuffle(crops)
    p30, used = [], set()
    for k in KINDS:
        n = 0
        for c in crops:
            if c in used or k not in rows[c]:
                continue
            p30.append(rows[c][k])
            used.add(c)
            n += 1
            if n == 5:
                break
    c10 = []
    for c in crops:
        if c not in used:
            any_row = next(iter(rows[c].values()))
            c10.append({"crop": c, "kind": None, "truth": any_row["truth"], "planted": any_row["truth"], "record": None})
            used.add(c)
        if len(c10) == 10:
            break
    return {"p30": p30, "c10": c10}


DOUBT_VARIANTS = ("v3",)  # variants whose prompt lists the sure doubts of 3B.3.3


def sure_doubts(text: str) -> list[dict]:
    """The doubts of 3B.3.3 (``lab.granular.checks.doubts``) marked sure, saved with the inputs."""
    from lab.granular.checks.doubts import doubts

    return [d for d in doubts(text) if d.get("sure")]


READER_REAL = Path("/mnt/ssd2/aimpromptu/ocr/granular/reader/real")


def build_real(variant: str, name: str = "real", source: Path | str | None = None, skip_errors: bool = False) -> list[dict]:
    """The reader's real annotations (default: granular val, ``READER_REAL``; any folder of ``<crop>.ann`` + ``<crop>.boxes.json`` as ``source``), with their box files
    (copied: the source is rewritten by later scene versions), into ``inputs/<name>/<variant>/``. Returns one dict per crop (``crop``, ``images``, ``label_failures``, ``chars``,
    ``error``: with ``skip_errors`` a crop whose inputs fail is recorded and left out; without it the error is raised, as before)."""
    src = Path(source) if source else READER_REAL
    out = ROOT / "inputs" / name / variant
    rows = []
    for bpath in sorted(src.glob("*.boxes.json")):
        crop = bpath.name[: -len(".boxes.json")]
        boxes = json.loads(bpath.read_text())
        text = boxes.get("text") or (src / f"{crop}.ann").read_text()
        d = out / crop
        d.mkdir(parents=True, exist_ok=True)
        (d / "proposed.ann").write_text(text)
        (d / "planted.json").write_text("null\n")
        (d / "boxes.json").write_text(json.dumps(boxes, ensure_ascii=False) + "\n")
        try:
            r = inp.build(crop, text, boxes, d, variant=variant, doubts=sure_doubts(text) if variant in DOUBT_VARIANTS else None)
        except Exception as e:  # noqa: BLE001
            if not skip_errors:
                raise
            rows.append({"crop": crop, "error": repr(e)})
            print(f"{name} {crop} FAILED {e!r}", flush=True)
            continue
        rows.append({"crop": crop, "images": len(r["images"]), "label_failures": r.get("label_failures"), "chars": len(r["prompt"]), "error": None})
        print(f"{name} {crop} images={len(r['images'])} labels_bad={r.get('label_failures')} chars={len(r['prompt'])}", flush=True)
    return rows


def build_set(name: str, items: list[dict], variant: str) -> None:
    out = ROOT / "inputs" / name / variant
    for it in items:
        crop = it["crop"]
        d = out / crop
        d.mkdir(parents=True, exist_ok=True)
        text = it["planted"]
        (d / "proposed.ann").write_text(text)
        (d / "planted.json").write_text(json.dumps(it["record"], ensure_ascii=False, indent=1) + "\n")
        boxes = bm.boxmap(text, bm.load_ocr(crop))
        (d / "boxes.json").write_text(json.dumps(boxes, ensure_ascii=False) + "\n")
        r = inp.build(crop, text, boxes, d, variant=variant, doubts=sure_doubts(text) if variant in DOUBT_VARIANTS else None)
        print(f"{name} {crop} kind={it['kind']} images={len(r['images'])} labels_bad={r.get('label_failures')} chars={len(r['prompt'])}",
              flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--variant", default="v1")
    ap.add_argument("--set", default="pilot", help="pilot (p30 + c10), real (the reader's readings of granular val), or the name of a set of readings given with --source")
    ap.add_argument("--source", default=None, help="a folder of <crop>.ann + <crop>.boxes.json (the reader's output); default for `real`: the reader's real/ folder of granular val")
    a = ap.parse_args()
    if a.set == "real" or a.source:
        build_real(a.variant, a.set if a.set != "pilot" else "real", a.source)
        return
    if a.set != "pilot":
        ap.error("--set <name> needs --source <folder>")
    sets = draw()
    for name, items in sets.items():
        build_set(name, items, a.variant)
        (ROOT / "inputs" / name / f"{name}.jsonl").write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items))


if __name__ == "__main__":
    main()
