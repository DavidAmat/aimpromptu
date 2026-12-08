"""A dataset of implementation 08 (plan sections 2.5 to 2.7): crops, samples, ground truth annotations, splits.

A dataset is a folder with:

* ``crops.jsonl``: one crop per line (``id``, ``pdf``, ``page``, ``dpi``, ``box``, ``linea_box``, ``linea``, ``compases``,
  ``ctx`` (the context line of the format), ``image``, ``linea_image``; the images are file names under an images root);
* ``samples.jsonl``: one sample per line (``id``, ``crop``, ``section``, ``subsection``, ``shows``); a crop can be in several
  samples;
* ``ann/<crop id>.ann``: the ground truth of each crop;
* ``splits.csv`` (optional): columns ``crop,split``. With no file every crop is in the split ``all``. Another file can be used with
  ``load(..., splits=path)`` or the environment variable ``AITU_SPLITS`` (the argument wins); the default stays ``splits.csv``.

``load`` raises `DatasetError` when a file is broken (a line that is not JSON, a field missing). A sample whose crop does
not exist, and a crop with no ground truth or one that does not parse, are skipped with a warning and counted.
"""

from __future__ import annotations

import csv
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from aitu_ocr.annotation import AnnError, parse

CROP_FIELDS = (
    "id",
    "pdf",
    "page",
    "dpi",
    "box",
    "linea_box",
    "linea",
    "compases",
    "ctx",
    "image",
    "linea_image",
)
SAMPLE_FIELDS = ("id", "crop", "section", "subsection")
ALL = "all"


class DatasetError(ValueError):
    pass


@dataclass
class Crop:
    id: str
    pdf: str
    page: int
    dpi: int
    box: list[int]
    linea_box: list[int]
    linea: int
    compases: list[int]
    ctx: str
    image: str
    linea_image: str
    ann_path: Path  # the ground truth file (only the `truth` OCR and the runner read it)
    split: str = ALL


@dataclass
class Sample:
    id: str
    crop: str
    section: str
    subsection: str
    shows: str = ""


@dataclass
class Dataset:
    folder: Path
    split: str | None
    crops: dict[str, Crop]  # in the order of crops.jsonl
    samples: list[Sample]
    warnings: list[str] = field(default_factory=list)
    skipped_crops: int = 0  # no ground truth, or one that does not parse
    skipped_samples: int = (
        0  # no crop, or a skipped crop (samples of another split are not counted)
    )

    def truth(self, crop_id: str) -> str:
        return self.crops[crop_id].ann_path.read_text(encoding="utf-8")


def _jsonl(path: Path, required: tuple[str, ...]) -> list[dict]:
    if not path.is_file():
        raise DatasetError(f"{path}: the file is missing")
    out = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            raise DatasetError(f"{path}:{number}: not a JSON object: {exc}") from None
        if not isinstance(obj, dict):
            raise DatasetError(f"{path}:{number}: not a JSON object")
        missing = [k for k in required if k not in obj]
        if missing:
            raise DatasetError(f"{path}:{number}: the fields {', '.join(missing)} are missing")
        out.append(obj)
    return out


def _splits(folder: Path, splits: str | Path | None = None) -> dict[str, str] | None:
    explicit = splits or os.environ.get("AITU_SPLITS") or None
    path = Path(explicit) if explicit else folder / "splits.csv"
    if explicit and not path.is_file():
        raise DatasetError(f"{path}: the splits file is missing")
    if not path.is_file():
        return None
    out: dict[str, str] = {}
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None or not {"crop", "split"} <= set(reader.fieldnames):
            raise DatasetError(f"{path}: the columns are `crop,split`")
        for row in reader:
            out[row["crop"]] = row["split"]
    return out


def load(folder: str | Path, split: str | None = None, splits: str | Path | None = None) -> Dataset:
    """The crops and samples of `folder`; with `split`, only those of that split (`all` is every crop).

    `splits` is the file of the splits (default: `$AITU_SPLITS`, else `<folder>/splits.csv`)."""
    folder = Path(folder)
    ds = Dataset(folder=folder, split=split, crops={}, samples=[])
    splits = _splits(folder, splits)
    seen: set[str] = set()
    for obj in _jsonl(folder / "crops.jsonl", CROP_FIELDS):
        cid = str(obj["id"])
        if cid in seen:
            raise DatasetError(f"{folder / 'crops.jsonl'}: the crop {cid} is written twice")
        seen.add(cid)
        crop_split = ALL if splits is None else splits.get(cid)
        if crop_split is None:
            ds.warnings.append(f"crop {cid}: not in splits.csv, so in no split")
        if split not in (None, ALL) and crop_split != split:
            continue
        ann_path = folder / "ann" / f"{cid}.ann"
        if not ann_path.is_file():
            ds.warnings.append(f"crop {cid}: no ground truth ({ann_path}), skipped")
            ds.skipped_crops += 1
            continue
        try:
            truth = parse(ann_path.read_text(encoding="utf-8"))
        except AnnError as exc:
            ds.warnings.append(f"crop {cid}: the ground truth does not parse ({exc}), skipped")
            ds.skipped_crops += 1
            continue
        fields = {k: obj[k] for k in CROP_FIELDS}
        fields["id"] = cid
        crop = Crop(**fields, ann_path=ann_path, split=crop_split or "")
        try:
            given = parse(f"ann 1\n{crop.ctx}\n")
            same = (given.staves, given.key) == (truth.staves, truth.key)
        except AnnError:
            same = False
        if not same:
            ds.warnings.append(f"crop {cid}: the context of the ground truth is not `{crop.ctx}`")
        ds.crops[cid] = crop
    for obj in _jsonl(folder / "samples.jsonl", SAMPLE_FIELDS):
        sample = Sample(
            id=str(obj["id"]),
            crop=str(obj["crop"]),
            section=str(obj["section"]),
            subsection=str(obj["subsection"]),
            shows=str(obj.get("shows", "")),
        )
        if sample.crop in ds.crops:
            ds.samples.append(sample)
        elif sample.crop not in seen:
            ds.warnings.append(f"sample {sample.id}: no crop {sample.crop}, skipped")
            ds.skipped_samples += 1
        else:
            crop_split = ALL if splits is None else splits.get(sample.crop)
            if split in (None, ALL) or crop_split == split:  # its crop was skipped
                ds.skipped_samples += 1
    return ds
