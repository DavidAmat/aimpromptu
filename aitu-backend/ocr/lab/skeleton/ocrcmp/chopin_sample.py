"""Free truth for the first OCR comparison: about 30 one-work Chopin files, page 1; opus/number from the file name.

Reads ``ocr/dataset/skeleton/chopin_onework.json`` (written by the book tools); writes ``truth_checked.jsonl`` (what the crop really prints, looked at by eye) and ``pages.jsonl`` (input of
``make_crops``) and ``truth.jsonl`` (``{"id", "heading": null, "opus", "number", "title"}``; ``title`` is the genre word of
the file name, which a print may give in another language: informational only) into ``--out``. Pure Python::

    cd aitu-backend && PYTHONPATH=ocr:src .venv/bin/python -m lab.skeleton.ocrcmp.chopin_sample --out /mnt/ssd2/aimpromptu/ocr/skeleton/ocr/chopin1
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]  # aitu-backend/ocr
PER_GENRE = {"nocturne": 6, "mazurka": 6, "prelude": 4, "etude": 4, "waltz": 3, "polonaise": 3, "ballade": 2, "impromptu": 1,
             "scherzo": 1, "rondo": 1, "sonata": 1}

# Looked at by eye (2026-12-14, the 30 crops of seed 7 at 200 dpi): every file name agrees with the print where the print has the
# opus or the number. In 4 files the first page prints neither (the opus is printed on the first page of the collection): the
# truth of a crop is then empty. A title word is printed (in French) on these crops only.
NOT_PRINTED = {"chopin__preludes__prelude_op28_no15_p1", "chopin__preludes__prelude_op28_no10_p1",
               "chopin__preludes__prelude_op28_no11_p1", "chopin__preludes__prelude_op28_no21_p1"}
TITLE_PRINTED = {"chopin__nocturnes__nocturne_op72_no1_p1": "nocturne", "chopin__nocturnes__nocturne_op62_no1_p1": "nocturnes",
                 "chopin__mazurkas__mazurka_op56_no1_p1": "mazurkas", "chopin__mazurkas__mazurka_op67_no1_p1": "mazurkas",
                 "chopin__waltzes__waltz_op64_no2_p1": "valse", "chopin__waltzes__waltz_op18_p1": "valse brillante",
                 "chopin__waltzes__waltz_op69_no2_p1": "valse", "chopin__polonaises__polonaise_op26_no1_p1": "polonaises",
                 "chopin__ballades__ballade_op52_p1": "ballade", "chopin__ballades__ballade_op23_p1": "ballade",
                 "chopin__impromptus__impromptu_op36_p1": "impromptu", "chopin__scherzos__scherzo_op20_p1": "scherzo"}

# The heading as printed above the first línea (verbatim, lines joined by " / "; tempo word and page number left out), for the
# crops with a title; read by eye from the 200 dpi crops. Accents and case as printed.
HEADINGS = {
    "chopin__nocturnes__nocturne_op72_no1_p1": "NOCTURNE / Op. 72 Nr 1 / (Oeuvre posthume)",
    "chopin__nocturnes__nocturne_op62_no1_p1": "A Mademoiselle R. de Könneritz / DEUX NOCTURNES / Op. 62 Nr 1",
    "chopin__mazurkas__mazurka_op56_no1_p1": "A Mademoiselle C. Maberly / TROIS MAZURKAS / Op. 56 Nr 1",
    "chopin__mazurkas__mazurka_op67_no1_p1": "QUATRE MAZURKAS / (Oeuvre posthume) / Op. 67 Nr 1",
    "chopin__waltzes__waltz_op64_no2_p1": "A Madame la Baronne Nathaniel de Rothschild / VALSE / Op. 64 Nr 2",
    "chopin__waltzes__waltz_op18_p1": "A Mademoiselle Laura Horsford / GRANDE VALSE BRILLANTE / FR. CHOPIN / Op. 18",
    "chopin__waltzes__waltz_op69_no2_p1": "VALSE / (D'après l'Edition posthume de J. Fontana) / Op. 69 Nr 2",
    "chopin__polonaises__polonaise_op26_no1_p1": "A son ami J. Dessauer / DEUX POLONAISES / FR. CHOPIN / Op. 26 Nr 1",
    "chopin__ballades__ballade_op52_p1": "A Madame Nathaniel de Rothschild / BALLADE / FR. CHOPIN / Op. 52",
    "chopin__ballades__ballade_op23_p1": "A Monsieur le Baron de Stockhausen / BALLADE / FR. CHOPIN / Op. 23",
    "chopin__impromptus__impromptu_op36_p1": "IMPROMPTU / Op. 36",
    "chopin__scherzos__scherzo_op20_p1": "A Monsieur T. Albrecht / SCHERZO / FR. CHOPIN / Op. 20",
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--partituras", default="/mnt/ssd2/aimpromptu/ocr/partituras")
    a = ap.parse_args()
    files = json.loads((ROOT / "dataset/skeleton/chopin_onework.json").read_text())["files"]
    rng = random.Random(a.seed)
    pages, truth = [], []
    for genre, n in PER_GENRE.items():
        pool = [f for f in files if f["genre"] == genre and f["opus"] and not f["variant"] and not f["multi_part"] or
                f["genre"] == genre and f["opus"] and not f["variant"] and f["pages"] <= 6]
        pool = sorted({f["pdf"]: f for f in pool}.values(), key=lambda f: f["pdf"])
        for f in rng.sample(pool, min(n, len(pool))):
            fid = f["pdf_id"] + "_p1"
            pages.append({"id": fid, "pdf": str(Path(a.partituras) / f["pdf"]), "page": 1})
            truth.append({"id": fid, "heading": None, "opus": str(f["opus"]), "number": None if f["number"] is None else str(f["number"]),
                          "title": f["genre"]})
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "pages.jsonl").write_text("".join(json.dumps(r) + "\n" for r in pages))
    (out / "truth.jsonl").write_text("".join(json.dumps(r) + "\n" for r in truth))
    checked = [{**r, "opus": None if r["id"] in NOT_PRINTED else r["opus"], "number": None if r["id"] in NOT_PRINTED else r["number"],
                "title": TITLE_PRINTED.get(r["id"]), "heading": HEADINGS.get(r["id"])} for r in truth]
    (out / "truth_checked.jsonl").write_text("".join(json.dumps(r) + "\n" for r in checked))
    print(f"{len(pages)} files -> {out} (truth.jsonl: from the file names; truth_checked.jsonl: only what the crop prints)")


if __name__ == "__main__":
    main()
