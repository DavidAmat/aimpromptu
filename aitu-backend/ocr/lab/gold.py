"""The gold set tool of implementation 08 (Phase 3): one command line for the finders, transcribers and judges.

Run from ``aitu-backend``::

    PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= taskset -c 16-31 .venv/bin/python ocr/lab/gold.py <command> ...

Commands (``--root`` before the command overrides the data root ``/mnt/ssd2/aimpromptu/ocr/gold``):

    pdfs [--print PRINT]                       the PDFs of the inventory
    page <pdf_id> <page>                       segment a page: page.png + one strip L<k>.png per línea
    thumb <pdf_id> <first> <last>              a contact sheet of up to 6 pages (no segmentation)
    cut <pdf_id> <page> <linea> <a[-b]> --finder N --section S --subsection SUB --ctx "ctx U=.. L=.. key=.."
        --shows "..." [--also SUB2 ...]        cut a crop and its línea, append a proposal
    merge                                      proposals/*.jsonl -> dataset/gold/crops.jsonl, samples.jsonl
    check <file.ann> [...]                     parse errors, validator problems and the review warnings (lab_warnings)
    diff <a.ann> <b.ann>                       compare (a = truth): agree, or the metrics and the differences
    canon <in.ann> <out.ann>                   write the canonical text
    score --truth DIR --read DIR [--samples F] [--name N]   the three metrics, global / section / subsection
    zoom <image.png> <x0> <y0> <x1> <y1> [--scale 3] --out FILE   enlarge a part (fractions 0..1)
    zoom <image.png> --grid 2x1 --out PREFIX   cut into overlapping enlarged pieces

Every command prints short plain text, exits 0 on success, and prints one line ``error: ...`` and exits 1 otherwise.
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

sys.path.insert(0, str(Path(__file__).resolve().parent))  # lab/overlay.py

from aitu_ocr.pdfs import DATASET  # noqa: E402

ROOT = Path("/mnt/ssd2/aimpromptu/ocr/gold")
GOLD = DATASET / "gold"
INVENTORY = DATASET / "inventory"
ONTOLOGY = DATASET / "ontology.yaml"
CROP_SPACE_PX = 20.0  # pixels per staff space of a crop
STRIP_SPACE_PX = 24.0
PAGE_WIDTH = 1500
THUMB_WIDTH = 500
HAND_NAMES = {"upper": "U", "lower": "L", "single": "U"}
EXTRA_NAMES = ("X", "Y")


class GoldError(Exception):
    pass


# ---------------------------------------------------------------- small helpers


def _read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _inventory() -> dict[str, dict]:
    return {r["pdf_id"]: r for r in _read_csv(INVENTORY / "pdfs.csv")}


def _pdf_row(pdf_id: str) -> dict:
    inv = _inventory()
    if pdf_id not in inv:
        raise GoldError(f"no PDF {pdf_id!r} in the inventory (run `gold.py pdfs`)")
    return inv[pdf_id]


def _ontology() -> set[tuple[str, str]]:
    """Every (section, subsection) of ontology.yaml (version 1: under `sections`; version 0: at the top)."""
    import yaml

    data = yaml.safe_load(ONTOLOGY.read_text(encoding="utf-8")) or {}
    secs = data.get("sections", data) if isinstance(data, dict) else {}
    return {(str(sec), str(sub)) for sec, subs in secs.items() if isinstance(subs, dict) for sub in subs}


def _resolve_sub(onto: set[tuple[str, str]], text: str, section: str) -> tuple[str, str]:
    """`sub` (in `section`, else the one section that has it) or `section/sub` -> (section, sub)."""
    if "/" in text:
        sec, sub = text.split("/", 1)
        if (sec, sub) not in onto:
            raise GoldError(f"no subsection {text!r} in {ONTOLOGY.name}")
        return sec, sub
    if (section, text) in onto:
        return section, text
    secs = sorted(sec for sec, sub in onto if sub == text)
    if len(secs) == 1:
        return secs[0], text
    if not secs:
        raise GoldError(f"unknown subsection {text!r} (see {ONTOLOGY})")
    raise GoldError(f"the subsection {text!r} is in several sections ({', '.join(secs)}): write section/subsection")


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


@contextmanager
def _lock(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_name(path.name + ".lock"), "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def _jsonl(path: Path) -> list[dict]:
    out = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise GoldError(f"{path}:{n}: not JSON: {exc}") from None
    return out


def _write_png(path: Path, img) -> None:
    import cv2

    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.stem}.", suffix=".png")
    os.close(fd)
    if not cv2.imwrite(tmp, img):
        os.unlink(tmp)
        raise GoldError(f"cannot write {path}")
    os.replace(tmp, path)


def _page_dir(root: Path, pdf_id: str, page: int) -> Path:
    return root / "browse" / pdf_id / f"p{page:04d}"


def _segment(root: Path, pdf_id: str, page: int):
    """The segments of a page: those that `page` stored for the finder (so the numbers are those it saw), else new."""
    from aitu_ocr.segment import VERSION, PageSegments, segment_page

    _pdf_row(pdf_id)
    f = _page_dir(root, pdf_id, page) / "seg.json"
    if f.is_file():
        try:
            seg = PageSegments.load(f)
            if seg.version == VERSION:
                return seg
        except Exception:  # noqa: BLE001 (segment again)
            pass
    seg = segment_page(pdf_id, page)
    if seg.status == "error":
        raise GoldError(f"the segmenter failed on {pdf_id} p{page}: {seg.message or 'no message'}")
    _atomic_write(f, seg.dumps())
    return seg


def _pentagrama_names(linea) -> list[str]:
    names, extras = [], 0
    for p in linea.pentagramas:
        if p.role == "extra":
            names.append(EXTRA_NAMES[extras] if extras < len(EXTRA_NAMES) else f"extra{extras + 1}")
            extras += 1
        else:
            names.append(HAND_NAMES.get(p.role, "?"))
    return names


def _parse_compases(text: str) -> list[int]:
    m = re.fullmatch(r"(\d+)(?:-(\d+))?", text.strip())
    if not m:
        raise GoldError(f"compases are `3` or `3-4`, not {text!r}")
    a = int(m.group(1))
    b = int(m.group(2) or a)
    if a < 1 or b < a:
        raise GoldError(f"compases {text!r}: the first is 1 or more and the last not before the first")
    return list(range(a, b + 1))


def _r(v: float) -> float:
    return round(float(v), 1)


# ---------------------------------------------------------------- pdfs, page, thumb


def cmd_pdfs(args) -> None:
    rows = _read_csv(INVENTORY / "pdfs.csv")
    if args.print:
        rows = [r for r in rows if r["print_id"] == args.print]
        if not rows:
            raise GoldError(f"no PDF of the print {args.print!r} (see dataset/inventory/prints.csv)")
    print("pdf_id\tprint\tcomposer\tpages\tmusic_pages")
    for r in rows:
        print(f"{r['pdf_id']}\t{r['print_id'] or '-'}\t{r['composer']}\t{r['pages']}\t{r['music_pages']}")
    print(f"{len(rows)} PDFs")


def cmd_page(args) -> None:
    import cv2
    import overlay
    from aitu_ocr.pdfs import pdf_path
    from aitu_ocr.segment.render import open_doc, render

    root = Path(args.root)
    pages = int(_pdf_row(args.pdf_id)["pages"] or 0)
    if not 1 <= args.page <= max(pages, 1):
        raise GoldError(f"{args.pdf_id} has pages 1 to {pages}")
    seg = _segment(root, args.pdf_id, args.page)
    out = _page_dir(root, args.pdf_id, args.page)
    pdf = str(pdf_path(args.pdf_id))
    for old in out.glob("L*.png"):
        old.unlink()
    z = PAGE_WIDTH / seg.width
    gray = render(open_doc(pdf), seg.page - 1, z)
    pic = overlay.draw(seg, gray, z) if seg.lineas else cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    _write_png(out / "page.png", pic)
    print(out / "page.png")
    if seg.status == "no-staff" or not seg.lineas:
        print("no-staff")
        return
    for k, strip in enumerate(overlay.strips(seg, pdf, STRIP_SPACE_PX), 1):
        _write_png(out / f"L{k}.png", strip)
    for ln in seg.lineas:
        names = _pentagrama_names(ln)
        extra = [p for p in ln.pentagramas if p.role == "extra"]
        hands = len(ln.pentagramas) - len(extra)
        more = "".join(f" + extra {p.extra or 'unknown'}{' small' if p.small else ''}" for p in extra)
        flags = f" flags={','.join(ln.flags)}" if ln.flags else ""
        print(f"L{ln.index}: {len(ln.compases)} compases, {hands} pentagramas{more} (ctx names {' '.join(names)})"
              f"{flags}  {out / f'L{ln.index}.png'}")


def cmd_thumb(args) -> None:
    import cv2
    import numpy as np
    from aitu_ocr.pdfs import pdf_path
    from aitu_ocr.segment.render import open_doc, render

    root = Path(args.root)
    pages = int(_pdf_row(args.pdf_id)["pages"] or 0)
    if not 1 <= args.first <= args.last <= pages:
        raise GoldError(f"pages from 1 to {pages}, first <= last")
    if args.last - args.first + 1 > 6:
        raise GoldError("at most 6 pages in a contact sheet")
    doc = open_doc(str(pdf_path(args.pdf_id)))
    tiles = []
    for p in range(args.first, args.last + 1):
        w = doc[p - 1].rect.width
        g = render(doc, p - 1, THUMB_WIDTH / w)
        if g.shape[1] != THUMB_WIDTH:
            g = cv2.resize(g, (THUMB_WIDTH, max(1, round(g.shape[0] * THUMB_WIDTH / g.shape[1]))), interpolation=cv2.INTER_AREA)
        band = np.full((36, g.shape[1]), 255, np.uint8)  # the page number above the page, never over it
        t = cv2.cvtColor(np.vstack([band, g]), cv2.COLOR_GRAY2BGR)
        cv2.putText(t, f"p{p}", (6, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 220), 2)
        cv2.rectangle(t, (0, 0), (t.shape[1] - 1, t.shape[0] - 1), (160, 160, 160), 1)
        tiles.append(t)
    h = max(t.shape[0] for t in tiles)
    tiles = [np.pad(t, ((0, h - t.shape[0]), (0, 0), (0, 0)), constant_values=255) for t in tiles]
    cols = min(3, len(tiles))
    gap = np.full((h, 8, 3), 255, np.uint8)
    rows = []
    for i in range(0, len(tiles), cols):
        row = tiles[i:i + cols] + [np.full_like(tiles[0], 255)] * (cols - len(tiles[i:i + cols]))
        parts = []
        for t in row:
            parts += [t, gap]
        rows.append(np.hstack(parts[:-1]))
    sheet = np.vstack([np.vstack([r, np.full((8, r.shape[1], 3), 255, np.uint8)]) for r in rows])
    out = root / "browse" / args.pdf_id / f"thumb_p{args.first:04d}-{args.last:04d}.png"
    _write_png(out, sheet)
    print(out)


# ---------------------------------------------------------------- cut


def _check_ctx(ctx: str, names: list[str]) -> str:
    from aitu_ocr.annotation import parse_all

    ctx = " ".join(ctx.split())
    if not ctx.startswith("ctx "):
        ctx = "ctx " + ctx
    ann, errors = parse_all(f"ann 1\n{ctx}\n")
    if errors or ann is None:
        raise GoldError(f"--ctx does not parse: {errors[0] if errors else 'no context'}")
    given = ann.staff_names
    if sorted(given) != sorted(names):
        raise GoldError(f"--ctx names {len(given)} pentagramas ({' '.join(given)}) but the línea has {len(names)} "
                        f"({' '.join(names)}, top to bottom)")
    return ctx


def cmd_cut(args) -> None:
    from aitu_ocr.segment import crop, crop_box

    root = Path(args.root)
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.finder):
        raise GoldError("--finder is letters, digits, `_` or `-`")
    onto = _ontology()
    if (args.section, args.subsection) not in onto:
        others = sorted(sec for sec, sub in onto if sub == args.subsection)
        hint = f": it is in {', '.join(others)}" if others else f" (see {ONTOLOGY})"
        raise GoldError(f"no subsection {args.subsection!r} in the section {args.section!r}{hint}")
    also = [_resolve_sub(onto, a, args.section) for a in args.also or []]
    keys = [(args.section, args.subsection)] + also
    if len(set(keys)) != len(keys):
        raise GoldError("a subsection is named twice (--subsection and --also)")
    if not args.shows.strip():
        raise GoldError("--shows is one or two sentences")
    compases = _parse_compases(args.compases)
    row = _pdf_row(args.pdf_id)
    seg = _segment(root, args.pdf_id, args.page)
    if seg.status != "ok" or not seg.lineas:
        raise GoldError(f"{args.pdf_id} p{args.page}: {seg.status} {seg.message}".strip())
    ln = next((x for x in seg.lineas if x.index == args.linea), None)
    if ln is None:
        raise GoldError(f"no línea {args.linea} on p{args.page} (it has {len(seg.lineas)})")
    n = len(ln.compases)
    if compases[-1] > n:
        raise GoldError(f"línea {args.linea} has compases 1 to {n}")
    ctx = _check_ctx(args.ctx, _pentagrama_names(ln))
    which = compases[0] if len(compases) == 1 else (compases[0], compases[-1])
    cid = f"{args.pdf_id}__p{args.page:04d}__l{args.linea}__c{compases[0]}" + (
        f"-{compases[-1]}" if len(compases) > 1 else "")
    try:
        img = crop(seg, args.linea, which, margin=1.0, space_px=CROP_SPACE_PX)
        full = crop(seg, args.linea, "all", margin=1.0, space_px=CROP_SPACE_PX)
        box = crop_box(seg, args.linea, which, margin=1.0)
        lbox = crop_box(seg, args.linea, "all", margin=1.0)
    except Exception as exc:  # noqa: BLE001
        raise GoldError(f"the crop failed: {exc}") from None
    crops = root / "crops"
    _write_png(crops / f"{cid}.png", img)
    _write_png(crops / f"{cid}.linea.png", full)
    rec = {
        "id": cid, "pdf": args.pdf_id, "page": args.page, "linea": args.linea, "compases": compases,
        "box": [_r(v) for v in box], "linea_box": [_r(v) for v in lbox], "space": round(float(seg.space), 2),
        "dpi": round(72 * CROP_SPACE_PX / seg.space), "ctx": ctx,
        "image": f"{cid}.png", "linea_image": f"{cid}.linea.png",
        "print": row["print_id"], "composer": row["composer"],
        "section": args.section, "subsection": args.subsection, "also": [f"{a}/{b}" for a, b in also],
        "shows": " ".join(args.shows.split()), "finder": args.finder,
    }
    path = root / "proposals" / f"{args.finder}.jsonl"
    with _lock(path):
        old = _jsonl(path) if path.is_file() else []
        kept = [r for r in old if r.get("id") != cid]
        replaced = len(kept) != len(old)
        lines = [json.dumps(r, ensure_ascii=False) for r in kept + [rec]]
        _atomic_write(path, "\n".join(lines) + "\n")
    print(f"crop {cid}{' (replaced)' if replaced else ''}")
    print(crops / f"{cid}.png", f"{img.shape[1]}x{img.shape[0]}")
    print(crops / f"{cid}.linea.png", f"{full.shape[1]}x{full.shape[0]}")
    print(f"{path} ({len(kept) + 1} proposals)")


# ---------------------------------------------------------------- merge

CROP_KEYS = ("id", "pdf", "page", "dpi", "box", "linea_box", "linea", "compases", "ctx", "image", "linea_image",
             "space", "print", "composer")


def merge(root: Path, out: Path) -> dict:
    crops: dict[str, dict] = {}
    samples: dict[str, dict] = {}
    files = sorted((root / "proposals").glob("*.jsonl"))
    for f in files:
        for r in _jsonl(f):
            cid = r["id"]
            if cid not in crops:
                crops[cid] = {k: r.get(k) for k in CROP_KEYS}
                crops[cid]["finders"] = []
            if r.get("finder") not in crops[cid]["finders"]:
                crops[cid]["finders"].append(r.get("finder"))
            cases = [(r["section"], r["subsection"])]
            for a in r.get("also") or []:
                cases.append(tuple(a.split("/", 1)) if "/" in a else (r["section"], a))
            for section, sub in cases:
                sid = f"{cid}#{sub}"
                if sid in samples:
                    continue
                samples[sid] = {"id": sid, "crop": cid, "section": section, "subsection": sub,
                                "shows": r.get("shows", ""), "finder": r.get("finder")}
    out.mkdir(parents=True, exist_ok=True)
    (out / "ann").mkdir(exist_ok=True)
    _atomic_write(out / "crops.jsonl", "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in crops.values()))
    _atomic_write(out / "samples.jsonl", "".join(json.dumps(s, ensure_ascii=False) + "\n" for s in samples.values()))
    by_linea: dict[tuple, list[set]] = {}
    for c in crops.values():
        by_linea.setdefault((c["pdf"], c["page"], c["linea"]), []).append(set(c["compases"]))
    overlaps = sum(1 for sets in by_linea.values() for i in range(len(sets)) for j in range(i + 1, len(sets))
                   if sets[i] & sets[j])

    def count(key, items):
        d: dict[str, int] = {}
        for x in items:
            d[key(x)] = d.get(key(x), 0) + 1
        return dict(sorted(d.items(), key=lambda kv: (-kv[1], kv[0])))

    return {
        "files": len(files), "crops": len(crops), "samples": len(samples), "overlaps": overlaps,
        "sections": count(lambda s: s["section"], samples.values()),
        "subsections": count(lambda s: f"{s['section']}/{s['subsection']}", samples.values()),
        "composers": count(lambda c: c["composer"] or "?", crops.values()),
        "finders": count(lambda s: s["finder"] or "?", samples.values()),
    }


def cmd_merge(args) -> None:
    out = Path(args.out) if args.out else GOLD
    s = merge(Path(args.root), out)
    print(f"{out}/crops.jsonl, {out}/samples.jsonl (from {s['files']} proposal files)")
    print(f"crops {s['crops']}  samples {s['samples']}  overlapping crop pairs (same línea) {s['overlaps']}")
    for title, key in (("per section (samples)", "sections"), ("per subsection (samples)", "subsections"),
                       ("per composer (crops)", "composers"), ("per finder (samples)", "finders")):
        print(title + ":")
        for k, v in s[key].items():
            print(f"  {v:5d}  {k}")


# ---------------------------------------------------------------- check, diff, canon


def _read(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise GoldError(f"cannot read {path}: {exc.strerror}") from None


def lab_warnings(ann) -> list:
    """Warnings of the dataset review (round 2) that the validator does not give: a printed number on notes with no
    línea gruesa, a printed number over notes that are not one grupo (a grupo plus independent notes, or grupos of
    different figures: review round 3), a printed number whose count differs from the notes under it (often fingering),
    and an armadura mark at the start of a línea that differs from the ctx `key=`."""
    from aitu_ocr.annotation import Problem
    from aitu_ocr.annotation.model import Column, Mark

    out: list = []
    cols = ann.columns
    first: dict[int, tuple[int, int | None]] = {}  # number id -> (columns with the tag, line of its first unit)
    count: dict[int, int] = {}
    grupos_of: dict[int, set[int]] = {}
    nobeam: dict[int, int | None] = {}
    figures_of: dict[int, set[tuple[int, int]]] = {}  # number id -> (figure, puntillos) of its units
    for col in cols:
        ids = set()
        for units in col.parts.values():
            for u in units:
                if u.number is None:
                    continue
                nid, n = u.number
                ids.add(nid)
                first.setdefault(nid, (n, col.line))
                figures_of.setdefault(nid, set()).add((u.figure, u.dots))
                if u.grupo is None:
                    nobeam.setdefault(nid, col.line)
                else:
                    grupos_of.setdefault(nid, set()).add(u.grupo)
        for nid in ids:
            count[nid] = count.get(nid, 0) + 1
    for nid, line in nobeam.items():
        n = first[nid][0]
        if nid in grupos_of:
            # a grupo plus notes outside it (the user's rule of review round 3): one warning, the mixed one
            out.append(Problem(first[nid][1], "warning", "number-mixed",
                               f"`t{nid}={n}` is on a grupo and on notes with no `b` tag: a number over notes that are not "
                               "one grupo (corcheas of a grupo plus a corchea with a gancho, a negra or a blanca) is not a "
                               "grupo: write no `t` tag and write the notes as independent notes"))
            continue
        out.append(Problem(line, "warning", "number-no-grupo",
                           f"`t{nid}={n}` on a unit with no `b` tag: a printed number is written only on notes "
                           "joined by líneas gruesas; a number or bracket over negras, blancas or corcheas with a gancho gets "
                           "no `t` tag, and a small upright digit at one head is fingering"))
    for nid, grupos in grupos_of.items():
        # figures that differ inside one grupo (8. 16 8 under a "3") are a real grupo; across grupos they are not
        if nid not in nobeam and len(grupos) > 1 and len(figures_of[nid]) > 1:
            out.append(Problem(first[nid][1], "warning", "number-mixed",
                               f"`t{nid}={first[nid][0]}` is on several grupos of different figures: a number over figures "
                               "that are not all the same and not joined by one línea gruesa is not a grupo: write no `t` "
                               "tag and write the notes as independent notes"))
    # grupos that go on outside the crop (a count above 0 at an open end): their number may cover notes not in the crop
    units_of: dict[int, list] = {}
    for col in cols:
        for units in col.parts.values():
            for u in units:
                if u.grupo is not None:
                    units_of.setdefault(u.grupo, []).append(u)
    open_ = {g for g, us in units_of.items()
             if (us[0].counts and us[0].counts[0] > 0) or (us[-1].counts and us[-1].counts[1] > 0)}
    for nid, (n, line) in first.items():
        k = count[nid]
        if k > 1 and k != n and not (grupos_of.get(nid, set()) & open_):
            out.append(Problem(line, "warning", "number-count",
                               f"`t{nid}={n}` is on {k} columns: a printed number normally equals the notes under it. A "
                               "digit over fewer or more notes is often fingering (write no `t` tag), unless a silencio, a "
                               "puntillo or a bracket over whole grupos explains it"))
    lead = []
    for x in ann.lines:
        if isinstance(x, Column):
            break
        lead.append(x)
    clefs = {m.staff for m in lead if isinstance(m, Mark) and m.kind == "clef"}
    if ann.staves and clefs >= {s.name for s in ann.staves}:
        keys = [m for m in lead if isinstance(m, Mark) and m.kind == "key"]
        mark = keys[0].value if keys else "0"
        if mark != ann.key:
            out.append(Problem(keys[0].line if keys else 2, "warning", "key-start",
                               f"the crop starts a línea with armadura `{'key ' + mark if keys else 'none'}` but the ctx says "
                               f"`key={ann.key}`: count the signs of the armadura one by one in both pentagramas and write the "
                               "same count in both places (no armadura printed: `key=0` and no `key` line)"))
    return out


def check_lines(paths: list[str]) -> tuple[list[str], bool]:
    from aitu_ocr.annotation import parse_all, validate

    out, failed = [], False
    for path in paths:
        try:
            text = Path(path).read_text(encoding="utf-8")
        except OSError as exc:
            out.append(f"{path}: error read: {exc.strerror}")
            failed = True
            continue
        ann, errors = parse_all(text)
        for exc in errors:
            out.append(f"{path}:{exc.line}: error parse: {exc}")
        if errors:
            failed = True
            if ann is not None:
                out.append(f"{path}: validator not run: fix the lines above first")
            continue
        problems = sorted(validate(ann) + lab_warnings(ann), key=lambda p: (p.line is None, p.line or 0))
        for p in problems:
            out.append(f"{path}:{p.line if p.line is not None else '?'}: {p.level} {p.code}: {p.message}")
            failed = failed or p.level == "error"
        if not problems:
            out.append(f"{path}: ok")
    return out, failed


def cmd_check(args) -> None:
    lines, failed = check_lines(args.files)
    print("\n".join(lines))
    if failed:
        raise GoldError(f"{sum(1 for x in lines if ': error ' in x)} errors")


def _unit(ann, col: int, staff: str, unit: int) -> str:
    from aitu_ocr.annotation.write import unit_text

    return unit_text(ann.columns[col].parts[staff][unit])


def _ln(line) -> str:
    return f"line {line}" if line is not None else "line ?"


def diff_lines(a: str, b: str) -> tuple[bool, list[str]]:
    """(agree, lines) for a truth text `a` and a reading text `b`."""
    from aitu_ocr.metrics import agree, compare, metrics

    c = compare(a, b)
    if not c.unreadable and agree(a, b):
        return True, ["agree"]
    out = [f"{k} {v:.3f}" for k, v in metrics(c).items()]
    out.append(f"heads: {c.heads_truth} in a, {c.heads_right} right, {c.heads_truth - c.heads_right_place} missing, "
               f"{c.heads_extra} extra; marks: {c.items_truth - c.heads_truth} in a")
    if c.unreadable:
        out.append(f"b does not parse ({c.read_error}): it counts as an empty reading")
    if c.context_differs:
        out.append("the context lines differ: a `" + _ctx(c.truth) + "`, b `" + _ctx(c.read) + "`")
    extra = list(c.extra_heads)
    for h in c.heads:
        t = h.truth
        where = f"a {_ln(t.line)} {t.staff} {t.text}"
        if h.read is None:
            near = next((e for e in extra if e.staff == t.staff and e.place == t.place and e.place is not None), None)
            if near is not None:
                extra.remove(near)
                out.append(f"{where}: in another column in b ({_ln(near.line)} {near.text}): missing here, extra there")
            else:
                out.append(f"{where}: missing in b")
        elif h.fields:
            r = h.read
            out.append(f"{where}: {', '.join(h.fields)} differ{'s' if len(h.fields) == 1 else ''}: a `{_unit(c.truth, t.column, t.staff, t.unit)}`, "
                       f"b {_ln(r.line)} `{_unit(c.read, r.column, r.staff, r.unit)}`")
    for e in extra:
        out.append(f"b {_ln(e.line)} {e.staff} {e.text}: extra head (not in a)")
    for it in c.items:
        if it.state == "right":
            continue
        if it.state == "missing":
            out.append(f"a {_ln(it.truth.lines[0] if it.truth.lines else None)} `{it.truth.text}`: missing in b")
        elif it.state == "extra":
            out.append(f"b {_ln(it.read.lines[0] if it.read.lines else None)} `{it.read.text}`: extra (not in a)")
        else:
            why = f" ({it.reason})" if it.reason else ""
            out.append(f"a {_ln(it.truth.lines[0] if it.truth.lines else None)} `{it.truth.text}`: wrong{why}: "
                       f"b {_ln(it.read.lines[0] if it.read and it.read.lines else None)} "
                       f"`{it.read.text if it.read else ''}`")
    return False, out


def _ctx(ann) -> str:
    from aitu_ocr.annotation.write import write

    return write(ann).splitlines()[1]


def cmd_diff(args) -> None:
    from aitu_ocr.annotation import AnnError, parse

    a = _read(args.a)
    try:
        parse(a)
    except AnnError as exc:
        raise GoldError(f"{args.a}:{exc.line}: a (the truth) does not parse: {exc}") from None
    b = _read(args.b)
    _, lines = diff_lines(a, b)
    print("\n".join(lines))


def cmd_canon(args) -> None:
    from aitu_ocr.annotation import AnnError, canonical, parse, write

    try:
        ann = parse(_read(args.inp))
    except AnnError as exc:
        raise GoldError(f"{args.inp}:{exc.line}: does not parse: {exc}") from None
    _atomic_write(Path(args.out), write(canonical(ann)))
    print(args.out)


# ---------------------------------------------------------------- score


def score(truth_dir: Path, read_dir: Path, samples: Path | None) -> tuple[dict, list[str]]:
    from aitu_ocr.annotation import AnnError, parse
    from aitu_ocr.metrics import aggregate, compare

    truths = sorted(truth_dir.glob("*.ann"))
    if not truths:
        raise GoldError(f"no .ann file in {truth_dir}")
    by_crop: dict[str, list[tuple[str, str, str]]] = {}
    if samples is not None:
        for s in _jsonl(samples):
            by_crop.setdefault(s["crop"], []).append((s["id"], s["section"], s["subsection"]))
    rows, notes, missing = [], [], 0
    for t in truths:
        cid = t.stem
        text = t.read_text(encoding="utf-8")
        try:
            parse(text)
        except AnnError as exc:
            notes.append(f"{t}: the truth does not parse ({exc}), skipped")
            continue
        rp = read_dir / t.name
        read = rp.read_text(encoding="utf-8") if rp.is_file() else ""
        missing += not rp.is_file()
        c = compare(text, read)
        if samples is None:
            rows.append((cid, "-", "-", c))
        else:
            if cid not in by_crop:
                notes.append(f"{cid}: no sample in {samples}, skipped")
            for sid, sec, sub in by_crop.get(cid, []):
                rows.append((sid, sec, sub, c))
    if not rows:
        raise GoldError("nothing to score")
    agg = aggregate(rows)
    agg["missing_readings"] = missing
    agg["truths"] = len(truths)
    return agg, notes


def cmd_score(args) -> None:
    from aitu_ocr.metrics import METRICS

    root = Path(args.root)
    agg, notes = score(Path(args.truth), Path(args.read), Path(args.samples) if args.samples else None)
    for n in notes:
        print(n)
    w = max([6] + [len(s) for s in agg["sections"]] + [len(s) + len(ss) + 3 for s, d in agg["subsections"].items()
                                                         for ss in d])
    head = f"{'group':<{w}}  {'samples':>7}  {'accuracy':>8}  {'intra':>6}  {'notas':>6}"

    def line(name, s):
        return f"{name:<{w}}  {s['samples']:>7}  {s[METRICS[0]]:>8.3f}  {s[METRICS[1]]:>6.3f}  {s[METRICS[2]]:>6.3f}"

    print(f"{agg['truths']} truths, {agg['missing_readings']} readings missing (scored as empty)")
    print(head)
    print(line("global", agg["global"]))
    if args.samples:
        for sec, s in agg["sections"].items():
            print(line(sec, s))
            for sub, ss in agg["subsections"][sec].items():
                print(line(f"  {sub}", ss))
    name = args.name or f"{Path(args.read).name}"
    out = root / "scores" / f"{name}.json"
    _atomic_write(out, json.dumps(agg, ensure_ascii=False, indent=1) + "\n")
    print(out)


# ---------------------------------------------------------------- zoom


def cmd_zoom(args) -> None:
    import cv2

    img = cv2.imread(args.image, cv2.IMREAD_UNCHANGED)
    if img is None:
        raise GoldError(f"cannot read the image {args.image}")
    h, w = img.shape[:2]
    s = float(args.scale)
    if not 0.1 <= s <= 12:
        raise GoldError("--scale is between 0.1 and 12")

    def cut(x0, y0, x1, y1):
        a, b = int(round(x0 * w)), int(round(x1 * w))
        c, d = int(round(y0 * h)), int(round(y1 * h))
        part = img[c:d, a:b]
        return cv2.resize(part, (max(1, round(part.shape[1] * s)), max(1, round(part.shape[0] * s))),
                          interpolation=cv2.INTER_CUBIC if s > 1 else cv2.INTER_AREA)

    if args.grid:
        m = re.fullmatch(r"(\d+)x(\d+)", args.grid)
        if not m or not (1 <= int(m.group(1)) <= 8 and 1 <= int(m.group(2)) <= 8):
            raise GoldError("--grid is CxR (columns x rows), 1 to 8 each: `2x1`")
        if args.box:
            raise GoldError("give a box or --grid, not both")
        nc, nr = int(m.group(1)), int(m.group(2))
        ov = 0.1  # each piece overlaps its neighbours by 10 % of a piece
        prefix = args.out[:-4] if args.out.endswith(".png") else args.out
        for r in range(nr):
            for k in range(nc):
                pw, ph = 1 / nc, 1 / nr
                x0, x1 = max(0.0, k * pw - ov * pw), min(1.0, (k + 1) * pw + ov * pw)
                y0, y1 = max(0.0, r * ph - ov * ph), min(1.0, (r + 1) * ph + ov * ph)
                out = Path(f"{prefix}_r{r + 1}c{k + 1}.png")
                piece = cut(x0, y0, x1, y1)
                _write_png(out, piece)
                print(out, f"x {x0:.2f}-{x1:.2f} y {y0:.2f}-{y1:.2f}", f"{piece.shape[1]}x{piece.shape[0]}")
        return
    if not args.box or len(args.box) != 4:
        raise GoldError("give x0 y0 x1 y1 (fractions 0 to 1) or --grid CxR")
    try:
        x0, y0, x1, y1 = (float(v) for v in args.box)
    except ValueError:
        raise GoldError("x0 y0 x1 y1 are numbers from 0 to 1") from None
    if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
        raise GoldError("the box is 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1 (fractions of width and height)")
    piece = cut(x0, y0, x1, y1)
    out = Path(args.out if args.out.endswith(".png") else args.out + ".png")
    _write_png(out, piece)
    print(out, f"{piece.shape[1]}x{piece.shape[0]}")


# ---------------------------------------------------------------- main


class _Parser(argparse.ArgumentParser):
    def error(self, message):  # one line, exit 1
        usage = " ".join(self.format_usage().split()).removeprefix("usage: ")
        print(f"error: {message} (usage: {usage})")
        sys.exit(1)


def build_parser() -> argparse.ArgumentParser:
    ap = _Parser(prog="gold.py", description=__doc__.split("\n")[0])
    ap.add_argument("--root", default=str(ROOT))
    sub = ap.add_subparsers(dest="command", required=True, parser_class=_Parser)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", default=argparse.SUPPRESS)  # also accepted after the command
    _add = sub.add_parser
    sub.add_parser = lambda name, **kw: _add(name, parents=[common], **kw)  # type: ignore[method-assign]
    p = sub.add_parser("pdfs")
    p.add_argument("--print")
    p = sub.add_parser("page")
    p.add_argument("pdf_id")
    p.add_argument("page", type=int)
    p = sub.add_parser("thumb")
    p.add_argument("pdf_id")
    p.add_argument("first", type=int)
    p.add_argument("last", type=int)
    p = sub.add_parser("cut")
    p.add_argument("pdf_id")
    p.add_argument("page", type=int)
    p.add_argument("linea", type=int)
    p.add_argument("compases")
    p.add_argument("--finder", required=True)
    p.add_argument("--section", required=True)
    p.add_argument("--subsection", required=True)
    p.add_argument("--ctx", required=True)
    p.add_argument("--shows", required=True)
    p.add_argument("--also", nargs="+", default=[])
    p = sub.add_parser("merge")
    p.add_argument("--out", help="the dataset folder (default aitu-backend/ocr/dataset/gold)")
    p = sub.add_parser("check")
    p.add_argument("files", nargs="+")
    p = sub.add_parser("diff")
    p.add_argument("a")
    p.add_argument("b")
    p = sub.add_parser("canon")
    p.add_argument("inp")
    p.add_argument("out")
    p = sub.add_parser("score")
    p.add_argument("--truth", required=True)
    p.add_argument("--read", required=True)
    p.add_argument("--samples")
    p.add_argument("--name")
    p = sub.add_parser("zoom")
    p.add_argument("image")
    p.add_argument("box", nargs="*")
    p.add_argument("--scale", default=3.0, type=float)
    p.add_argument("--grid")
    p.add_argument("--out", required=True)
    return ap


COMMANDS = {"pdfs": cmd_pdfs, "page": cmd_page, "thumb": cmd_thumb, "cut": cmd_cut, "merge": cmd_merge,
            "check": cmd_check, "diff": cmd_diff, "canon": cmd_canon, "score": cmd_score, "zoom": cmd_zoom}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        COMMANDS[args.command](args)
    except GoldError as exc:
        print(f"error: {exc}")
        return 1
    except Exception as exc:  # noqa: BLE001 (one line for the agents)
        print(f"error: {type(exc).__name__}: {str(exc).splitlines()[0] if str(exc) else ''}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
