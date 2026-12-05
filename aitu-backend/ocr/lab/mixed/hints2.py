"""Hints of round m4: the e04 annotation (``baseline07_segcut``, bar kinds + size) as the hint text, the e05 dense network's detections drawn
on the crop (heads, stem tips with beam counts, beam polygons, signs, puntillos, tuplet and fingering digits), and a "check here" list where
the two sources disagree.

The e05 JSON is in crop PNG pixels (24 px per staff space); the 07 page record (heads, units) is mapped to the same pixels by ``hints.findings``.
Run by hand: ``PYTHONPATH=ocr:src python -m lab.mixed.hints2 <crop id> <out folder>``.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw

from aitu_ocr.annotation import parse, resolve
from lab.mixed import hints as H
from lab.ocrs import baseline07_ann

DETS = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase4/e05/dets-val")
E04 = Path("/mnt/ssd2/aimpromptu/ocr/runs/e04-size-val/val/ann")
SP = 24.0
SIGN_CH = {"sharp": "#", "flat": "b", "natural": "n", "dsharp": "x", "dflat": "bb", "doublesharp": "x", "doubleflat": "bb"}
BLUE, GREEN, MAGENTA, ORANGE = (0, 90, 255), (0, 150, 60), (220, 0, 200), (240, 130, 0)
RED, GRAY, TEAL, YELLOW = (200, 0, 0), (120, 120, 120), (0, 160, 170), (200, 160, 0)


def _d(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def pair_units(units, staff_of, ann):
    """record unit (id) -> annotation Unit. Per pentagrama the record units go left to right; the columns of the annotation take as many of them
    as they hold units, and inside a column both sides are ordered by their lowest head. A pentagrama whose unit counts differ is not paired."""
    out = {}
    res = resolve(ann)
    for name in [s.name for s in res.staves]:
        mine = sorted((u for u in units if staff_of[u["pentagrama"]] == name), key=baseline07_ann.unit_x)
        cols = [col.parts[name] for col in res.columns if name in col.parts]
        if sum(len(c) for c in cols) != len(mine):
            continue
        k = 0
        for au in cols:
            group = sorted(mine[k:k + len(au)], key=lambda u: min(h["place"] for h in u["heads"]))
            k += len(au)
            for r, a in zip(group, au):  # the annotation's units are already ordered by their lowest head
                out[id(r)] = a
    return out


def hint(row: dict, ann_text: str, dets: dict, scale: int = 2):
    record, region, units = H.findings(row)
    img = Image.open(H.IMAGES / row["image"]).convert("RGB")
    W, Ht = img.size
    big = img.resize((W * scale, Ht * scale), Image.LANCZOS)
    dr = ImageDraw.Draw(big, "RGBA")
    font, fs = H._font(14), H._font(11)
    if region is None:
        return big, "No finding of the OCR in this crop.\n\nOCR annotation (e04):\n" + ann_text
    f = region["f"]
    bx, by = row["box"][0], row["box"][1]
    X = lambda x: x / f - bx  # noqa: E731  record px -> crop px
    Y = lambda y: y / f - by  # noqa: E731
    S = lambda v: v * scale  # noqa: E731
    staff_of = region["staff_of"]
    ann = parse(ann_text) if ann_text.strip().startswith("ann 1") else None
    paired = pair_units(units, staff_of, ann) if ann else {}
    lines: list[str] = []
    check: list[str] = []

    # bars
    sys_ = record["systems"][region["system"]]
    pents = record["pentagramas"]
    ys = [pents[i] for i in sys_["staffs"] if i in staff_of]
    top = min((p["top"] for p in ys), default=0) - 1.5 * record["space"]
    bot = max((p["bottom"] for p in ys), default=0) + 1.5 * record["space"]
    kinds = region.get("bar_kinds") or []
    for k, b in enumerate(region["bars"], 1):
        kind = kinds[k - 1] if k - 1 < len(kinds) else None
        dr.line([(S(X(b)), S(Y(top))), (S(X(b)), S(Y(bot)))], fill=GRAY + (140,), width=1)
        dr.text((S(X(b)) + 2, S(Y(top))), f"B{k}" + (f" {kind}" if kind and kind != "normal" else ""), fill=GRAY + (255,), font=fs)
        lines.append(f"B{k} bar line, kind {kind or 'unknown'}, x={X(b):.0f}")
    for i in sys_["staffs"]:
        if i in staff_of:
            p = pents[i]
            dr.text((2, S(Y((p["top"] + p["bottom"]) / 2)) - 8), staff_of[i], fill=(0, 0, 0, 255), font=font)

    # heads of the page record, numbered
    heads = []  # (n, unit, head, (x, y) crop px, small, hollow)
    n = 0
    for u in units:
        for h in u["heads"]:
            n += 1
            a = paired.get(id(u))
            small = (a.size is not None) if a is not None else bool(u["small"] or u["grace"])
            figure = a.figure if a is not None else baseline07_ann.figure_of(u["figure"])
            heads.append((n, u, h, (X(h["x"]), Y(h["y"])), small, figure <= 2, a))
    e5h = [d for d in dets.get("heads", []) if d["score"] >= 0.4]
    used5 = set()
    for n, u, h, (x, y), small, hollow, a in heads:
        col = (MAGENTA if small else BLUE) if not hollow else (ORANGE if small else GREEN)
        hw, hh = 0.65 * SP, 0.5 * SP
        dr.rectangle([S(x - hw), S(y - hh), S(x + hw), S(y + hh)], outline=col + (230,), width=1)
        dr.text((S(x - hw), S(y - hh) - 13), str(n), fill=col + (255,), font=fs)
        near = [(i, d) for i, d in enumerate(e5h) if _d(d["c"], (x, y)) < 0.8 * SP]
        if near:
            i, d = min(near, key=lambda t: _d(t[1]["c"], (x, y)))
            used5.add(i)
            if d["small"] != small:
                check.append(f"h{n}: size differs: the annotation says {'small' if small else 'normal'}, the network says {'small' if d['small'] else 'normal'} (score {d['score']})")
        else:
            check.append(f"h{n}: the annotation has a head here that the network does not find (may be an invented head)")
    for i, d in enumerate(e5h):
        if i not in used5:
            x, y = d["c"]
            r = 0.55 * SP
            dr.ellipse([S(x - r), S(y - r), S(x + r), S(y + r)], outline=YELLOW + (230,), width=2)
            dr.text((S(x + r), S(y - r) - 12), f"e{i + 1}?", fill=YELLOW + (255,), font=fs)
            check.append(f"e{i + 1}: the network finds a {'small ' if d['small'] else ''}{d['cls'][5:]} head at x={x:.0f}, y={y:.0f} (yellow circle) that the annotation lacks (score {d['score']})")

    # beam polygons (real shapes from the network)
    for bm in dets.get("beams", []):
        pts = [(S(px), S(py)) for px, py in bm["poly"]]
        if len(pts) >= 3:
            dr.polygon(pts, outline=RED + (200,))
    # stem tips: counts left|right (+ gancho) ; matched to the unit whose stem side is nearest
    for t in dets.get("stems", []):
        tx, ty = t["tip"]
        best = None
        for n, u, h, (x, y), small, hollow, a in heads:
            if u["stem"] is None or u["up"] is None:
                continue
            sx = x + 0.65 * SP if u["up"] else x - 0.65 * SP
            if abs(tx - sx) < 0.6 * SP and ((ty < y) if u["up"] else (ty > y)) and abs(ty - y) < 9 * SP:
                if best is None or abs(tx - sx) < best[0]:
                    best = (abs(tx - sx), n, u, a)
        flag = t.get("flag", 0)
        if best is None and t["left"] + t["right"] + flag == 0:
            continue  # a bar line or a stray stem taken as a tip 0|0: not drawn
        label = f"{t['left']}|{t['right']}" + (f" g{flag}" if flag else "")
        dr.ellipse([S(tx) - 3, S(ty) - 3, S(tx) + 3, S(ty) + 3], outline=RED + (230,), width=1)
        dr.text((S(tx) + 4, S(ty) - 14), label, fill=RED + (255,), font=fs)
        if best:
            _, n, u, a = best
            e4 = None
            if a is not None and a.grupo is not None and a.counts is not None:
                e4 = tuple(a.counts)
            elif a is not None:
                e4 = (0, 0)
            if e4 is not None:
                e5 = (t["left"], t["right"])
                if a is not None and a.grupo is None and flag and e4 == (0, 0):
                    pass
                elif e4 != e5:
                    check.append(f"h{n} stem: beams left|right differ: annotation {e4[0]}|{e4[1]}, network {e5[0]}|{e5[1]}" + (f" (flags {flag})" if flag else "")
                                 + (" [the network may be unsure: low confidence]" if min(t["conf"][:2]) < 0.7 else ""))

    # signs, dots, digits
    for s in dets.get("signs", []):
        if s["score"] < 0.4:
            continue
        x0, y0, x1, y1 = s["box"]
        dr.rectangle([S(x0), S(y0), S(x1), S(y1)], outline=ORANGE + (220,), width=1)
        kind = SIGN_CH.get(s["cls"][6:], s["cls"][6:])
        dr.text((S(x0), S(y1)), kind + ("s" if s["small"] else ""), fill=ORANGE + (255,), font=fs)
    owner: dict[int, list] = {}  # head n -> the signs of the network that belong to it (the nearest head to the right of the sign)
    for s_ in dets.get("signs", []):
        if s_["score"] < 0.5:
            continue
        cand = [(( x - s_["c"][0]) + 2 * abs(y - s_["c"][1]), n) for n, u, h, (x, y), small, hollow, a in heads
                if -0.1 * SP < x - s_["c"][0] < 3.2 * SP and abs(y - s_["c"][1]) < 1.6 * SP]
        if cand:
            owner.setdefault(min(cand)[1], []).append(s_)
    for n, u, h, (x, y), small, hollow, a in heads:
        sg = owner.get(n, [])
        has4 = h.get("sign") is not None
        if sg and not has4:
            check.append(f"h{n}: the network sees a {sg[0]['cls'][6:]} before this head; the annotation has no sign here")
        elif has4 and not sg:
            check.append(f"h{n}: the annotation has a sign ({H.SIGN_NAME.get(h['sign'])}) before this head; the network sees none")
        elif has4 and sg:
            k4 = {1: "sharp", -1: "flat", 0: "natural", 2: "doublesharp", -2: "doubleflat"}.get(h["sign"])
            k5 = sg[0]["cls"][6:]
            if k4 and k5.replace("double", "d") != k4.replace("double", "d") and not (k4 + "").startswith(k5[:3]):
                check.append(f"h{n}: sign kind differs: annotation {k4}, network {k5}")
    for d in dets.get("dots", []):
        if d["score"] < 0.4:
            continue
        x, y = d["c"]
        dr.ellipse([S(x) - 3, S(y) - 3, S(x) + 3, S(y) + 3], fill=TEAL + (200,))
    for n, u, h, (x, y), small, hollow, a in heads:
        dots5 = [d for d in dets.get("dots", []) if d["score"] >= 0.5 and 0.5 * SP < d["c"][0] - x < 2.2 * SP and abs(d["c"][1] - y) < 0.8 * SP]
        dots4 = (a.dots if a is not None else int(u["dots"] or 0))
        if bool(dots5) != bool(dots4):
            check.append(f"h{n}: puntillo differs: annotation {'has ' + str(dots4) if dots4 else 'has none'}, network {'sees one' if dots5 else 'sees none'}")
    num_groups = {}
    for n, u, h, (x, y), small, hollow, a in heads:
        if a is not None and a.number is not None:
            num_groups.setdefault(a.number[0], {"n": a.number[1], "xs": []})["xs"].append(x)
    for d in dets.get("digits", []):
        if d["score"] < 0.4:
            continue
        x0, y0, x1, y1 = d["box"]
        tup = d["cls"] == "tuplet_num"
        c = GREEN if tup else GRAY
        dr.rectangle([S(x0), S(y0), S(x1), S(y1)], outline=c + (230,), width=1)
        dr.text((S(x0), S(y0)) if False else (S(x1) + 1, S(y0)), "tuplet" if tup else "finger: ignore", fill=c + (255,), font=fs)
    for g in num_groups.values():
        lo, hi = min(g["xs"]) - SP, max(g["xs"]) + SP
        inside = [d for d in dets.get("digits", []) if d["score"] >= 0.4 and lo <= d["c"][0] <= hi]
        if not any(d["cls"] == "tuplet_num" for d in inside):
            what = "calls the digit near it fingering" if inside else "sees no digit there"
            check.append(f"the annotation has tuplet number {g['n']} over x={lo + SP:.0f}..{hi - SP:.0f}; the network {what}")
    for d in dets.get("digits", []):
        if d["score"] >= 0.5 and d["cls"] == "tuplet_num":
            if not any(lo <= d["c"][0] <= hi for lo, hi in ((min(g["xs"]) - SP, max(g["xs"]) + SP) for g in num_groups.values())):
                check.append(f"the network sees a tuplet digit at x={d['c'][0]:.0f}, y={d['c'][1]:.0f} (green box) where the annotation has no tuplet number")

    text = (
        "OCR HINTS. Two sources: (1) the reading `e04` (annotation at the end), (2) a neural detector drawn on the hint image (2x scale; coordinates "
        "below are pixels of the CLEAN crop). Both can be wrong.\n"
        "Drawing: numbered boxes = heads of the reading (blue filled, green hollow, magenta small filled, orange small hollow); yellow circle e<k> = a head the "
        "detector finds that the reading lacks; red `l|r` at a stem tip = beams on the left|right of that stem (g<k> = flags) seen by the detector, "
        "red outlines = beam shapes; orange boxes = signs with their kind (# b n x); small teal dots = puntillos; green box `tuplet` = a tuplet digit; "
        "gray box `finger: ignore` = a fingering digit; gray lines B = bar lines.\n"
    )
    text += "\nCHECK HERE (the two sources disagree; decide with your own eyes):\n" + ("\n".join("- " + c for c in check) if check else "- (no disagreement found)") + "\n"
    text += "\nBar lines:\n" + "\n".join(lines) + "\n"
    text += "\nOCR annotation (e04):\n" + ann_text
    return big, text


if __name__ == "__main__":
    cid, out = sys.argv[1], Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    p = E04 / f"{cid}.ann"
    im, tx = hint(H.crop_row(cid), p.read_text() if p.is_file() else "(no reading)", json.loads((DETS / f"{cid}.json").read_text()))
    im.save(out / f"{cid}.hint.png")
    (out / f"{cid}.hint.txt").write_text(tx)
    print(tx)
