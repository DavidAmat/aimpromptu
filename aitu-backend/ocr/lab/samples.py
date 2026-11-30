"""The dataset folder tool of implementation 08 (Phase 3): turns finder proposals into crops and samples, records
acceptance, and tells which subsections still need samples.

Run from ``aitu-backend``::

    PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= taskset -c 16-31 .venv/bin/python ocr/lab/samples.py [--dataset DIR] <command>

``--dataset`` (before the command) is the folder (default ``dataset/samples``: ``crops.jsonl``, ``samples.jsonl``,
``ann/<crop>.ann``); ``--images`` the images root (default ``/mnt/ssd2/aimpromptu/ocr/crops/dataset``, never in git).

Commands (all idempotent):

    add --finder-json F.json... [--verdicts finder-result.json] [--only-crops crops.json] [--segments DIR] [--by MODEL]
        proposals (checked by lab.prompts.check_proposals; ontology aliases applied; an unknown slug refuses the file)
        -> crop rows (+ the 3 images, cut once) and sample rows with status `proposed`. With --verdicts only the
        (compases, subsection) that the verifier answered `yes` are kept. --only-crops: a list of {linea, compases}.
    accept <crop> <file.ann> --gt "<how>" [--fix-ctx]
        validate, check the ctx line against the crop row, copy to ann/<crop>.ann, set the samples to `accepted`
    reject <crop|crop#subsection> --why "..."
    tag <derived.jsonl> [--by NAME] [--only a/b,c/d] [--cap N]
        lines {cid, subs} (runs/phase3/derive.py: subsections that follow from the truth) -> samples of existing crops;
        accepted at once when the crop already has its ann, else proposed
    status [--split test|nontest|all]     per subsection: proposed, accepted, minimum, missing; totals; test crops
    wanted [--split test|nontest|all]     one line: the section/slug below their minimum (accepted + proposed)

Exit code 0 on success; ``error: ...`` and exit 1 otherwise.
"""

from __future__ import annotations

import argparse
import csv
import fcntl
import json
import os
import re
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # so `lab.prompts` imports when run as a script

from aitu_ocr.pdfs import DATASET  # noqa: E402

SAMPLES = DATASET / "samples"
IMAGES = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
ONTOLOGY = DATASET / "ontology.yaml"
TEST_PDFS = DATASET / "test-pdfs.csv"
STATUSES = ("proposed", "accepted", "rejected")


class SamplesError(Exception):
    pass


# ---------------------------------------------------------------- files


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


@contextmanager
def _lock(folder: Path):
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / ".samples.lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def _read_jsonl(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    out = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise SamplesError(f"{path}:{n}: not JSON: {exc}") from None
    return out


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    _atomic_write(path, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


# ---------------------------------------------------------------- ontology, splits


def load_ontology(path: Path = ONTOLOGY) -> dict:
    """{"subs": {section/slug: minimum}, "aliases": {old: new}, "test_min": n}."""
    import yaml

    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    mins = data.get("min_samples", {})
    normal, rare, test = int(mins.get("normal", 40)), int(mins.get("rare", 10)), int(mins.get("test", 5))
    subs = {}
    for sec, items in (data.get("sections") or {}).items():
        for slug, spec in (items or {}).items():
            subs[f"{sec}/{slug}"] = rare if (spec or {}).get("rare") else normal
    return {"subs": subs, "aliases": dict(data.get("aliases") or {}), "test_min": test}


def apply_alias(onto: dict, name: str) -> str:
    """`section/slug` or a bare slug through the aliases (a bare alias key matches the slug of any alias)."""
    al = onto["aliases"]
    if name in al:
        return al[name]
    if "/" in name:
        return name
    for old, new in al.items():
        if old.split("/")[-1] == name:
            return new
    return name


def test_pdf_ids(path: Path = TEST_PDFS) -> set[str]:
    if not path.is_file():
        return set()
    with path.open(encoding="utf-8", newline="") as f:
        return {r["pdf_id"] for r in csv.DictReader(f)}


# ---------------------------------------------------------------- the folder


class Folder:
    def __init__(self, folder: Path, images: Path):
        self.folder = Path(folder)
        self.images = Path(images)
        self.crops_path = self.folder / "crops.jsonl"
        self.samples_path = self.folder / "samples.jsonl"
        self.crops = _read_jsonl(self.crops_path)
        self.samples = _read_jsonl(self.samples_path)

    def crop(self, cid: str) -> dict | None:
        return next((c for c in self.crops if c["id"] == cid), None)

    def save(self) -> None:
        _write_jsonl(self.crops_path, self.crops)
        _write_jsonl(self.samples_path, self.samples)


# ---------------------------------------------------------------- add


def cut_images(sample: dict, images: Path) -> dict:
    """Cut the 3 images of the crop of `sample` (lab.prompts.images) and return the crop row."""
    from lab.prompts import images as im

    pdf_id, page, linea = sample["pdf_id"], int(sample["page"]), int(sample["linea"])
    a, b = sample["compases"][0], sample["compases"][-1]
    cid = sample["crop"]
    ns = argparse.Namespace(
        pdf_id=pdf_id, page=page, linea=linea, compases=f"{a}-{b}" if b != a else str(a),
        out=str(images / f"{cid}.png"), space=im.CROP_SPACE_PX, margin=1.0,
        context=str(images / f"{cid}.ctx.png"), linea_out=str(images / f"{cid}.linea.png"), ctx=sample["ctx"])
    try:
        out = im.cmd_crop(ns)
        seg, _ = im.load(pdf_id, page)
        from aitu_ocr.segment import crop_box

        lbox = crop_box(seg, linea, "all", margin=1.0)
    except im.ToolError as exc:
        raise SamplesError(f"{cid}: {exc}") from None
    z = im.CROP_SPACE_PX / seg.space  # px per pt
    px = lambda box: [int(round(v * z)) for v in box]  # noqa: E731
    return {
        "id": cid, "pdf": pdf_id, "page": page, "dpi": int(round(72 * z)), "box": px(out["box_pt"]),
        "linea_box": px(lbox), "linea": linea, "compases": list(range(a, b + 1)), "ctx": out["ctx"],
        "image": f"{cid}.png", "linea_image": f"{cid}.linea.png", "pdf_id": pdf_id,
        "seg_version": out["seg_version"], "box_pt": out["box_pt"], "px_per_space": out["px_per_space"],
        "synthetic": False, "context_image": f"{cid}.ctx.png",
    }


def _images_present(row: dict, images: Path) -> bool:
    return all((images / row[k]).is_file() for k in ("image", "linea_image", "context_image") if row.get(k))


def parse_key(key: str) -> tuple[tuple[int, ...], str]:
    m = re.fullmatch(r"c(\d+(?:-\d+)*)\|(.+)", key)  # `c2-3-4` (a finder's slip) is read as 2 to 4
    if not m:
        raise SamplesError(f"verdict key {key!r}: `c<A>[-<B>]|<section>/<slug>` expected")
    nums = [int(x) for x in m.group(1).split("-")]
    return tuple(range(nums[0], nums[-1] + 1)), m.group(2)


def yes_verdicts(results: list[dict]) -> set[tuple[str, tuple[int, ...], str]]:
    out = set()
    for entry in results:
        for v in entry.get("verdicts") or []:
            if v.get("visible") == "yes":
                cs, sub = parse_key(v["key"])
                out.add((entry["linea"], cs, sub))
    return out


def alias_data(data: dict, onto: dict) -> dict:
    """A copy of a finder JSON with its subsections through the aliases."""
    data = json.loads(json.dumps(data))
    for p in data.get("proposals") or []:
        if isinstance(p, dict):
            subs = [p["subsections"]] if isinstance(p.get("subsections"), str) else p.get("subsections")
            if isinstance(subs, list):
                p["subsections"] = [apply_alias(onto, s) if isinstance(s, str) else s for s in subs]
    return data


def cmd_add(args, fo: Folder) -> None:
    from lab.prompts.check_proposals import check

    onto = load_ontology()
    if args.segments:
        os.environ["AITU_SEGMENTS_DIR"] = str(Path(args.segments).resolve())
    yes = yes_verdicts(json.loads(Path(args.verdicts).read_text(encoding="utf-8"))) if args.verdicts else None
    only = None
    if args.only_crops:
        only = {(c["linea"], tuple(c["compases"])) for c in json.loads(Path(args.only_crops).read_text(encoding="utf-8"))}
    new_crops = new_samples = dropped = refused = 0
    have = {s["id"] for s in fo.samples}
    with _lock(fo.folder):
        fo = Folder(fo.folder, fo.images)  # re-read under the lock
        have = {s["id"] for s in fo.samples}
        for fjson in args.finder_json:
            try:
                data = json.loads(Path(fjson).read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                print(f"refused {fjson}: {exc}")
                refused += 1
                continue
            data = alias_data(data, onto) if isinstance(data, dict) else data
            problems, samples = check(data)
            for line in problems:
                print(f"{Path(fjson).name}: {line}")
            if any(x.startswith("error") for x in problems):
                print(f"refused {fjson}: errors above (nothing taken from it)")
                refused += 1
                continue
            for s in samples:
                key = (f"{s['pdf_id']}__p{s['page']:04d}__l{s['linea']}", tuple(s["compases"]))
                if only is not None and key not in only:
                    continue
                if yes is not None and (key[0], key[1], f"{s['section']}/{s['subsection']}") not in yes:
                    dropped += 1
                    continue
                if f"{s['section']}/{s['subsection']}" not in onto["subs"]:
                    raise SamplesError(f"{s['id']}: unknown subsection {s['section']}/{s['subsection']}")
                if s["id"] in have:
                    continue
                row = fo.crop(s["crop"])
                if row is None or not _images_present(row, fo.images):
                    fresh = cut_images(s, fo.images)
                    if row is None:
                        fo.crops.append(fresh)
                        new_crops += 1
                    else:
                        row.update({k: v for k, v in fresh.items() if k != "ctx"})
                fo.samples.append({
                    "id": s["id"], "crop": s["crop"], "section": s["section"], "subsection": s["subsection"],
                    "shows": s["shows"], "status": "proposed", "proposed_by": args.by or s.get("proposed_by", ""),
                    "gt": "", "confidence": s.get("confidence", ""),
                })
                have.add(s["id"])
                new_samples += 1
        fo.save()
    print(f"added {new_crops} crops, {new_samples} samples; {dropped} proposals without a `yes`; {refused} files refused")
    if refused:
        raise SamplesError(f"{refused} files refused")


# ---------------------------------------------------------------- accept, reject


def _ctx_line(text: str) -> str:
    for line in text.splitlines():
        if line.startswith("ctx "):
            return " ".join(line.split())
    return ""


def _ctx_same(a: str, b: str) -> bool:
    from aitu_ocr.annotation import AnnError, parse

    try:
        x, y = parse(f"ann 1\n{a}\n"), parse(f"ann 1\n{b}\n")
    except AnnError:
        return False
    return (x.staves, x.key) == (y.staves, y.key)


def cmd_accept(args, fo: Folder) -> None:
    from aitu_ocr.annotation import parse_all, validate

    path = Path(args.ann)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SamplesError(f"{path}: {exc.strerror}") from None
    ann, errors = parse_all(text)
    if errors or ann is None:
        raise SamplesError(f"{path}:{errors[0].line if errors else '?'}: {errors[0] if errors else 'no annotation'}")
    for p in validate(ann):
        if p.level == "error":
            raise SamplesError(f"{path}:{p.line if p.line is not None else '?'}: {p.code}: {p.message}")
        print(f"warning {path}:{p.line if p.line is not None else '?'}: {p.code}: {p.message}")
    if not args.gt.strip():
        raise SamplesError("--gt says how the truth was made (for example `2 transcribers agree`)")
    with _lock(fo.folder):
        fo = Folder(fo.folder, fo.images)
        row = fo.crop(args.crop)
        if row is None:
            raise SamplesError(f"no crop {args.crop} in {fo.crops_path}")
        mine = [s for s in fo.samples if s["crop"] == args.crop]
        if not mine:
            raise SamplesError(f"the crop {args.crop} has no samples")
        given = _ctx_line(text)
        if not _ctx_same(row["ctx"], given):
            if args.fix_ctx:
                print(f"ctx of the crop changed: `{row['ctx']}` -> `{given}`")
                row["ctx"] = given
            else:
                print(f"warning: the ctx of the .ann is `{given}`, the crop row has `{row['ctx']}` (use --fix-ctx)")
        dest = fo.folder / "ann" / f"{args.crop}.ann"
        if dest.is_file() and dest.read_text(encoding="utf-8") != text:
            print(f"replaced {dest}")
        _atomic_write(dest, text)
        n = 0
        for s in mine:
            if s["status"] != "rejected":
                s["status"], s["gt"] = "accepted", args.gt
                n += 1
        fo.save()
    print(f"accepted {args.crop}: {n} samples, {dest}")


def cmd_reject(args, fo: Folder) -> None:
    with _lock(fo.folder):
        fo = Folder(fo.folder, fo.images)
        if "#" in args.target:
            hit = [s for s in fo.samples if s["id"] == args.target]
        else:
            hit = [s for s in fo.samples if s["crop"] == args.target]
        if not hit:
            raise SamplesError(f"no sample or crop {args.target!r}")
        if not args.why.strip():
            raise SamplesError("--why is the reason")
        for s in hit:
            s["status"], s["why"] = "rejected", args.why
        for cid in {s["crop"] for s in hit}:
            ann = fo.folder / "ann" / f"{cid}.ann"
            if ann.is_file() and not any(s["crop"] == cid and s["status"] == "accepted" for s in fo.samples):
                ann.unlink()
                print(f"removed {ann} (no accepted sample left)")
        fo.save()
    print(f"rejected {len(hit)} samples")


# ---------------------------------------------------------------- status, wanted


def _split_ok(split: str, pdf: str, tests: set[str]) -> bool:
    return split == "all" or (split == "test") == (pdf in tests)


def tally(fo: Folder, onto: dict, tests: set[str], split: str) -> dict:
    """{section/slug: {"proposed", "accepted", "min", "test"}} for the crops of `split`."""
    pdf_of = {c["id"]: c.get("pdf_id") or c["pdf"] for c in fo.crops}
    out = {k: {"proposed": 0, "accepted": 0, "min": m if split != "test" else onto["test_min"], "test": 0}
           for k, m in onto["subs"].items()}
    for s in fo.samples:
        key = f"{s['section']}/{s['subsection']}"
        if key not in out or s["status"] not in ("proposed", "accepted"):
            continue
        pdf = pdf_of.get(s["crop"], "")
        if _split_ok(split, pdf, tests):
            out[key][s["status"]] += 1
        if pdf in tests:
            out[key]["test"] += 1
    return out


def cmd_status(args, fo: Folder) -> None:
    onto, tests = load_ontology(), test_pdf_ids()
    t = tally(fo, onto, tests, args.split)
    print(f"split {args.split}: subsection\tproposed\taccepted\tmin\tmissing\ttest/{onto['test_min']}")
    tot = [0, 0, 0, 0]
    low = 0
    for k, v in t.items():
        missing = max(0, v["min"] - v["proposed"] - v["accepted"])
        print(f"{k}\t{v['proposed']}\t{v['accepted']}\t{v['min']}\t{missing}\t{v['test']}")
        for i, x in enumerate((v["proposed"], v["accepted"], v["min"], missing)):
            tot[i] += x
        low += missing > 0
    print(f"total\t{tot[0]}\t{tot[1]}\t{tot[2]}\t{tot[3]}")
    pdf_of = {c["id"]: c.get("pdf_id") or c["pdf"] for c in fo.crops}
    n_test = sum(1 for c in fo.crops if pdf_of[c["id"]] in tests)
    live = lambda st: sum(1 for s in fo.samples if s["status"] == st)  # noqa: E731
    print(f"{len(t)} subsections, {low} below their minimum; {len(fo.crops)} crops ({n_test} test); "
          f"samples: {live('proposed')} proposed, {live('accepted')} accepted, {live('rejected')} rejected")
    short = sum(1 for v in t.values() if v["test"] < onto["test_min"])
    print(f"test crops: {short} subsections below {onto['test_min']} (samples of test PDFs, proposed or accepted)")


def cmd_tag(args, fo: Folder) -> None:
    """Samples that follow from a ground truth (runs/phase3/derive.py): lines {cid, subs} -> new samples of existing crops.

    A crop that already has its ann/<crop>.ann gets the new samples accepted (gt of the crop + a note); others stay proposed
    and become accepted with the crop. --only: subsections to take (default all); --cap: stop a subsection at this many
    proposed + accepted samples (default: no cap).
    """
    onto = load_ontology()
    only = set(args.only.split(",")) if args.only else None
    rows = [json.loads(x) for x in Path(args.file).read_text(encoding="utf-8").splitlines() if x.strip()]
    with _lock(fo.folder):
        fo = Folder(fo.folder, fo.images)
        have = {s["id"] for s in fo.samples}
        count: dict[str, int] = {}
        for s in fo.samples:
            if s["status"] != "rejected":
                k = f"{s['section']}/{s['subsection']}"
                count[k] = count.get(k, 0) + 1
        added = skipped = 0
        for r in rows:
            row = fo.crop(r["cid"])
            if row is None or "subs" not in r:
                skipped += 1
                continue
            ann = fo.folder / "ann" / f"{r['cid']}.ann"
            gts = [s["gt"] for s in fo.samples if s["crop"] == r["cid"] and s["status"] == "accepted"]
            for k in r["subs"]:
                if k not in onto["subs"]:
                    raise SamplesError(f"{r['cid']}: unknown subsection {k}")
                if only is not None and k not in only:
                    continue
                if args.cap and count.get(k, 0) >= args.cap:
                    continue
                sec, slug = k.split("/")
                sid = f"{r['cid']}#{slug}"
                if sid in have:
                    continue
                done = ann.is_file() and gts
                fo.samples.append({
                    "id": sid, "crop": r["cid"], "section": sec, "subsection": slug,
                    "shows": "derived from the ground truth", "status": "accepted" if done else "proposed",
                    "proposed_by": args.by, "gt": f"{gts[0]}; subsection derived from the truth" if done else "",
                    "confidence": "derived",
                })
                have.add(sid)
                count[k] = count.get(k, 0) + 1
                added += 1
        fo.save()
    print(f"tagged {added} samples; {skipped} lines without a crop row")


def cmd_wanted(args, fo: Folder) -> None:
    t = tally(fo, load_ontology(), test_pdf_ids(), args.split)
    print(",".join(k for k, v in t.items() if v["proposed"] + v["accepted"] < v["min"]))


# ---------------------------------------------------------------- main


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="samples.py", description=__doc__.split("\n")[0])
    ap.add_argument("--dataset", default=str(SAMPLES))
    ap.add_argument("--images", default=str(IMAGES))
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("add")
    p.add_argument("--finder-json", nargs="+", required=True)
    p.add_argument("--verdicts")
    p.add_argument("--only-crops")
    p.add_argument("--segments")
    p.add_argument("--by")
    p = sub.add_parser("accept")
    p.add_argument("crop")
    p.add_argument("ann")
    p.add_argument("--gt", required=True)
    p.add_argument("--fix-ctx", action="store_true")
    p = sub.add_parser("reject")
    p.add_argument("target")
    p.add_argument("--why", required=True)
    p = sub.add_parser("tag")
    p.add_argument("file")
    p.add_argument("--by", default="derive.py")
    p.add_argument("--only")
    p.add_argument("--cap", type=int)
    for name in ("status", "wanted"):
        p = sub.add_parser(name)
        p.add_argument("--split", choices=("test", "nontest", "all"), default="all")
    return ap


COMMANDS = {"add": cmd_add, "accept": cmd_accept, "reject": cmd_reject, "status": cmd_status, "wanted": cmd_wanted,
            "tag": cmd_tag}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        fo = Folder(Path(args.dataset), Path(args.images))
        COMMANDS[args.command](args, fo)
    except SamplesError as exc:
        print(f"error: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
