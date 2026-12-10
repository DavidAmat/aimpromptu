"""Phase 3B.1 (texto): the text boxes of a crop (fingering digits, tuplet numbers, dynamics, tempo words, pedal marks, bar numbers).

The user (2026-12-09): all text is found only as text, so that nothing else is taken for it, and then ignored. Signs that are an entity stay
signs (``tr``, the trino zigzag, the 8 / 15 of an octava with its dashed line); those are never ``texto``.

Sources, in this order of trust:

1. the tuplet numbers of the truth (``t<id>=n``), located by the matcher on the OCR digit or on the ink (``source: "truth"``);
2. RapidOCR (Apache 2.0, its own virtual environment, ``texto_rapid.py``): the raw detections ``match/texto-raw/<crop>.json``
   (``source: "rapidocr"``), filtered here.

A RapidOCR box is kept only when it is really text (every filter below was set by looking at the boxes drawn, not by a number):

- the recognised string has a letter or a digit, no CJK glyph, and is not an octava mark (``8``, ``8va``, ``15ma`` ...) nor a ``tr``;
- its box is tightened on the ink (the components of the ink without staff lines that lie in the detector's box); no ink -> dropped;
- it overlaps no head, stem, bar line, sign, clef, rest, slur piece, armadura, octava or trino known to the OCR or the truth -> else dropped
  (a note, a silencio or an alteración is never called text);
- inside a pentagrama (between its first and last line) it needs a confidence of 0.9 or more (music symbols read as letters score lower).

    1. /mnt/ssd2/aimpromptu/ocr/tools/rapid-venv/bin/python lab/granular/texto_rapid.py ids.txt      (raw detections, once)
    2. cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.texto --todo                  (the numbers to verify)
    3. /mnt/ssd2/aimpromptu/ocr/tools/rapid-venv/bin/python lab/granular/texto_rapid.py --verify /mnt/ssd2/aimpromptu/ocr/granular/match/texto-raw/truth-todo.json
    4. cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.texto [--only SUBSTR] [--jobs 4]

writes ``/mnt/ssd2/aimpromptu/ocr/granular/match/texto/<crop>.json`` = ``[{"box": [x0, y0, x1, y1], "text", "conf", "source"}]`` (crop px) for
the pasajes train and dev. ``load(cid)`` reads it (``[]`` when the file is not there).
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

import numpy as np

GRAN = Path("/mnt/ssd2/aimpromptu/ocr/granular")
RAW = GRAN / "match" / "texto-raw"
OUT = GRAN / "match" / "texto"
SP = 24.0

OCTAVA_RE = re.compile(r"^(8|15|22)\.{0,3}(va|vb|ma|mb|v|m|a|b)?\.{0,3}$", re.I)
TR_RE = re.compile(r"^[a-z]?tr[.~\-_ ]*$|^[dit]r[.~]*$|(^|[^a-z])tr([^a-z]|$)", re.I)
CJK_RE = re.compile(r"[぀-鿿＀-￯가-힯]")


def load(cid: str) -> list[dict]:
    """The text boxes of a crop (crop px), ``[]`` when the crop has no cache file."""
    p = OUT / f"{cid}.json"
    return json.loads(p.read_text()) if p.is_file() else []


# ------------------------------------------------------------------------------------------------ geometry


def _inter(a, b) -> float:
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def _area(b) -> float:
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def _shrink(b, d: float):
    return [b[0] + d, b[1] + d, b[2] - d, b[3] - d]


def _is_octava_text(s: str) -> bool:
    t = s.strip().replace(" ", "")
    return bool(OCTAVA_RE.match(t)) or t.lower() in ("loco", "8ª", "15ª")


def _is_tr_text(s: str) -> bool:
    return bool(TR_RE.search(s.strip()))


def text_ok(s: str) -> bool:
    """A recognised string that can be a text: a letter or a digit in it, no CJK glyph, not an octava number, not a ``tr``."""
    s = s.strip()
    if not s or CJK_RE.search(s) or not re.search(r"[0-9A-Za-zÀ-ÿ]", s):
        return False
    return not _is_octava_text(s) and not _is_tr_text(s)


# ------------------------------------------------------------------------------------------------ what the OCR and the truth know


def known_objects(cr, cid: str):
    """(``solid``, ``others``): boxes (crop px) a text must not cover. ``solid``: heads and stems and bar lines (any overlap of the inside
    drops the text); ``others``: signs, clefs, rests, slur pieces, armadura signs, octava and trino parts (an overlap of 15 % of the text box)."""
    from lab.granular import tiles as T

    solid, others = [], []
    for h in cr.heads:
        solid.append(T._ocr_box("heads", h))
    for s in cr.stems:
        solid.append([s["x"] - 2, s["y0"], s["x"] + 2, s["y1"]])
    for b in cr.o.get("bars", []):
        solid.append([b["x"] - 3, 0, b["x"] + 3, cr.H])
    for sg in cr.o.get("signs", []):
        others.append(T._ocr_box("signs", sg))
    for c in cr.o.get("clefs", []):
        others.append(T._ocr_box("clefs", c))
    recs = []
    for sub in ("units", "marks"):
        p = GRAN / "match" / sub / f"{cid}.json"
        if p.is_file():
            recs += json.loads(p.read_text())
    recs = T.apply_silencio_labels(cid, recs)
    others += [b for b in load_trinos(cid).values() if b]  # the trinos found by ``find`` / ``--trinos``: a tr read as a word is no text
    for r in recs:
        if r.get("categoria") == "silencios" and r.get("match") == "candidate":  # not labelled (nor rejected) by the reader: maybe a rest, never a text
            others.append(list(r["parts"][0]["box"]))
            continue
        for q in r["parts"]:
            if q["label"] == "trino" and not q.get("ocr"):
                continue  # a window above the note where a trino is expected, not a found sign: it would cover the fingerings that stand there
            if q["label"] in ("silencio", "ligadura", "clave", "signo-armadura", "octava-numero", "octava-linea", "trino", "alteracion"):
                others.append(list(q["box"]))
            elif q["label"] in ("cabeza", "palo"):
                solid.append(list(q["box"]))
    return solid, others, recs


def _in_staff(cr, box) -> bool:
    """The centre of the box lies between the first and the last line of a pentagrama (a little more: 0.3 sp)."""
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    for name in cr.names:
        top, bot = cr.staff_band(name, cx - 1, cx + 1)
        if top - 0.3 * SP <= cy <= bot + 0.3 * SP:
            return True
    return False


def tighten(cr, poly):
    """The box of the ink (staff lines out) of the components that lie in the detector's polygon box: ``[x0, y0, x1, y1]`` or None."""
    from lab.granular import tiles as T

    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    win = [int(min(xs)) - 2, int(min(ys)) - 2, int(math.ceil(max(xs))) + 2, int(math.ceil(max(ys))) + 2]
    db = [min(xs), min(ys), max(xs), max(ys)]
    cs, _, _ = T.comps(cr.nls, win, min_area=6)
    big = [db[0] - 3, db[1] - 3, db[2] + 3, db[3] + 3]  # the detector's box is tight: a glyph a few px bigger than it still belongs to it
    keep = [c for c in cs if _inter([c["x0"], c["y0"], c["x1"], c["y1"]], big) >= 0.95 * _area([c["x0"], c["y0"], c["x1"], c["y1"]])
            or _inter([c["x0"], c["y0"], c["x1"], c["y1"]], db) >= 0.7 * _area([c["x0"], c["y0"], c["x1"], c["y1"]])]
    if not keep:
        return None
    return [min(c["x0"] for c in keep), min(c["y0"] for c in keep), max(c["x1"] for c in keep), max(c["y1"] for c in keep)]


def truth_numbers(cr, recs: list[dict]) -> list[dict]:
    """The tuplet numbers of the truth located by the matcher (the number parts of the ``t<id>=n`` records), measured on the ink;
    the digits of one number are one box."""
    from lab.granular import tiles as T

    out = []
    for r in recs:
        if r.get("subgrupo") not in ("numero-de-tresillo", "texto") or r.get("match") != "full" or "n" not in r.get("fields", {}):
            continue  # (the matcher's old files call it puntillos-y-numeros / numero-de-tresillo / numero; the new ones otros / texto / texto)
        boxes = []
        for p in r["parts"]:
            if p["label"] not in ("numero", "texto"):
                continue
            b = p["box"]
            cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
            bb = T.blob_near(cr.nl, cx, cy, T._ibox([b[0] - 0.5 * SP, b[1] - 0.4 * SP, b[2] + 0.5 * SP, b[3] + 0.4 * SP]), 2.4 * SP, 1.7 * SP, min_area=12, seed_r=0.45 * SP,
                             grow=0.22 * SP, min_h=0.35 * SP, grow_y=0.3 * SP, filt=True)
            if bb is not None:
                boxes.append(bb)
        if boxes:
            u = [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]
            out.append({"box": [int(v) for v in u], "text": str(r["fields"].get("n", "")), "conf": 1.0, "source": "truth"})
    return out


# ------------------------------------------------------------------------------------------------ one crop


def judge(cr, o: dict, solid: list, others: list):
    """One raw RapidOCR detection -> (tight box or None, why it was dropped or "")."""
    if not text_ok(o["text"]):
        return None, "text"
    tb = tighten(cr, o["box"])
    if tb is None:
        return None, "no-ink"
    if tb[2] - tb[0] < 5 or tb[3] - tb[1] < 8:
        return None, "tiny"
    inner = _shrink(tb, 2.0)
    if o["conf"] < 0.9:  # a doubtful reading: nothing known may touch it
        if any(_inter(inner, _shrink(s, 1.0) if s[2] - s[0] > 5 else s) > 0 for s in solid):
            return None, "solid"
    else:  # a sure reading: a head under 20 % of it, a stem or a bar line that does not cross its middle
        w, h = tb[2] - tb[0], tb[3] - tb[1]
        for s in solid:
            if s[2] - s[0] <= 6:
                if tb[0] + 0.2 * w < (s[0] + s[2]) / 2 < tb[2] - 0.2 * w and min(tb[3], s[3]) - max(tb[1], s[1]) >= 0.4 * h:
                    return None, "solid"
            elif _inter(tb, s) > 0.2 * _area(tb) or _inter(tb, s) > 0.5 * _area(s):
                return None, "solid"
    if any(_inter(tb, s) >= 0.15 * _area(tb) for s in others):
        return None, "object"
    if _in_staff(cr, tb) and o["conf"] < 0.9:
        return None, "in-staff"
    s = o["text"].strip()
    if len(s) == 1 and not s.isdigit() and (o["conf"] < 0.9 or s not in "pfmszr"):
        return None, "single-letter"  # a lone letter is a dynamic (p, f, m, s, z, r) read with a high score, else an accent, a rest, a trino or a flat
    return tb, ""


# ------------------------------------------------------------------------------------------------ trinos (tr and the zigzag)


TRINO_DROP: dict[tuple[str, str], str] = {  # (crop, record key) -> why: trinos found above that the eye saw wrong in the contact sheets (2026-12-09)
    ("beethoven__piano-compositions-i__p0133__l6__c2", "otros:U:c1u0:tr"): "the box is a slur piece, not a tr",
    ("chopin__archive__nocturnes__p0050__l4__c2", "otros:U:c12u0:trzz"): "the box holds the slur over the sign",
    ("chopin__archive__piano_concerto_1__p0027__l4__c1", "otros:L:c4u0:tr"): "the box holds the accent under the tr",
    ("liszt__rhapsodies__p0079__l3__c1", "otros:U:c1u0:trzz"): "the box holds the flag of a grace note at its left",
    ("mozart__sonatas__p0247__l2__c3", "otros:U:c9u0:trzz"): "the box is a chord of notes, not a tr",
}


def trino_cache_path(cid: str) -> Path:
    return GRAN / "match" / "trino" / f"{cid}.json"


def load_trinos(cid: str) -> dict:
    """``{record key: [x0, y0, x1, y1] or None}`` of the trinos of a crop, measured and read by ``find_trinos`` (``match/trino/<crop>.json``)."""
    p = trino_cache_path(cid)
    return json.loads(p.read_text()) if p.is_file() else {}


def _trino_seed(cr, rec: dict, part: dict):
    """(hx, y_hi, window) of a trino record: the x of the note, the y above which the sign lies (top of the head or of the pentagrama) and the
    search window [x0, y0, x1, y1] (crop px). A sign located by the OCR (``r07``) is searched around its own box instead."""
    b = part["box"]
    if part.get("ocr"):
        return b[0], (b[1] + b[3]) / 2, [b[0] - 1.0 * SP, b[1] - 1.6 * SP, b[0] + 3.5 * SP, b[3] + 1.6 * SP]
    hx = b[0] + 1.2 * SP
    heads = [h for h in cr.heads if abs(h["x"] - hx) < 1.0 * SP and h.get("staff") in rec.get("staves", [h.get("staff")])]
    head_top = min([h["y"] - h["h"] / 2 for h in heads], default=b[3] + 0.6 * SP)
    y_hi = head_top - 0.3 * SP  # the sign lies above the note, and inside the pentagrama when the note is low in it
    reach = 40.0 if "zz" in str(rec["fields"].get("trill", "")) else 3.0  # a wavy line runs on for as long as the trill lasts
    return hx, y_hi, [hx - 2.2 * SP, y_hi - 5.5 * SP, min(hx + reach * SP, cr.W), y_hi + 1.0 * SP]


def _trino_ink(cr, cid: str, win):
    """The ink of the search window with what is not the sign taken out: heads, stems, signs, OCR digits, the beam masks and the texts found."""
    from lab.granular import tiles as T

    erase = [T._ocr_box("heads", h) for h in cr.heads]
    erase += [[s["x"] - 4, s["y0"], s["x"] + 4, s["y1"]] for s in cr.stems]
    erase += [T._ocr_box("signs", sg) for sg in cr.o.get("signs", [])]
    erase += [T._ocr_box("digits", d) for d in cr.o.get("digits", [])]
    erase += [t["box"] for t in load(cid) if re.fullmatch(r"[0-9 .,:/-]+", t["text"])]  # the fingerings above the note (a tr read as a word is not)
    if cr.core.any():
        import cv2

        n, _lab, st, _ = cv2.connectedComponentsWithStats(cr.core.astype(np.uint8), connectivity=8)
        erase += [[st[i][0], st[i][1], st[i][0] + st[i][2], st[i][1] + st[i][3]] for i in range(1, n) if st[i][4] > 30]
    return T._erase(cr.nls, erase, 1)


def trino_candidates(cr, cid: str, rec: dict, part: dict) -> list[dict]:
    """Candidates ``{"box": [x0, y0, x1, y1] (crop px), "letters": box of the ``tr`` letters or None}`` for the sign of a trino record, best first.

    ``tr``: the letters of the sign: ink pieces 0.3 to 2.4 sp high chained left to right (gap under 0.7 sp), the whole group 0.9 to 3.6 sp wide
    and 0.8 to 2.6 sp high; ``trzz`` adds the wavy line that follows (pieces under 1.4 sp high, gap under 0.9 sp); ``zz`` is the wavy line alone
    (under 1.3 sp high, at least 0.8 sp wide). The groups nearest to the note come first; ``read_trinos`` keeps the first one the recogniser reads
    as a ``tr`` (the zigzag is read by eye in the contact sheets: there is no letter to read)."""
    from lab.granular import tiles as T

    kind = str(rec["fields"].get("trill", "tr"))[:4]
    kind = "trzz" if kind.startswith("trzz") else "zz" if kind.startswith("zz") else "tr"
    hx, y_hi, win = _trino_seed(cr, rec, part)
    m = _trino_ink(cr, cid, win)
    cs, _, _ = T.comps(m, T._ibox(win), min_area=12)
    wave = [c for c in cs if c["y1"] - c["y0"] <= 1.4 * SP and c["x1"] - c["x0"] >= 0.5 * SP
            and (c["x1"] - c["x0"] < 1.2 * SP or _wavy(m, [c["x0"], c["y0"], c["x1"], c["y1"]]))]  # a slur or a beam piece is not part of the line
    letters = [c for c in cs if 0.5 * SP <= c["y1"] - c["y0"] <= 2.4 * SP and c["x1"] - c["x0"] <= 2.4 * SP and c["y1"] <= y_hi + 1.0 * SP]
    out = []

    def chain(seeds, pool, gap, vtol):
        grp = list(seeds)
        grew = True
        while grew:
            grew = False
            gb = T._bbox(grp)
            for c in pool:
                if c in grp:
                    continue
                if max(c["x0"] - gb[2], gb[0] - c["x1"]) <= gap and min(c["y1"], gb[3]) - max(c["y0"], gb[1]) > -vtol:
                    grp.append(c)
                    grew = True
        return grp

    if kind == "zz":
        seeds = [c for c in wave if c["x1"] - c["x0"] >= 0.8 * SP and c["x0"] <= hx + 1.6 * SP and c["x1"] >= hx - 1.6 * SP]
        for sd in seeds:
            g = T._bbox(chain([sd], wave, 0.9 * SP, 0.2 * SP))
            if g[3] - g[1] <= 1.3 * SP and g[2] - g[0] >= 0.8 * SP and _wavy(m, g):
                out.append((abs(g[0] - hx) + abs((g[1] + g[3]) / 2 - y_hi) * 0.3, g, None))
    else:
        # a sign touching its wavy line, a slur or a stem is one big component: the first 2.2 sp of it (from its left edge) are tried as the letters
        cut = []
        for c in cs:
            if c in letters or c["y1"] > y_hi + 1.0 * SP or c["y1"] - c["y0"] < 0.8 * SP or c["x0"] > hx + 2.0 * SP or c["x1"] < hx - 1.6 * SP:
                continue
            if c["x1"] - c["x0"] > 2.4 * SP or c["y1"] - c["y0"] > 2.4 * SP:
                xe = min(c["x1"], c["x0"] + 2.2 * SP)
                sub = m[c["y0"]:c["y1"], c["x0"]:int(xe)]
                ys = np.nonzero(sub.any(1))[0]
                xs = np.nonzero(sub.any(0))[0]
                if ys.size and xs.size and (ys[-1] - ys[0]) <= 2.4 * SP:
                    cut.append({"x0": c["x0"] + int(xs[0]), "y0": c["y0"] + int(ys[0]), "x1": c["x0"] + int(xs[-1]) + 1, "y1": c["y0"] + int(ys[-1]) + 1, "area": int(sub.sum()),
                                "whole": [c["x0"], c["y0"], c["x1"], c["y1"]]})
        for sd in letters + cut:
            if sd["x0"] > hx + 2.0 * SP or sd["x1"] < hx - 1.6 * SP:
                continue
            g = T._bbox(chain([sd], letters, 0.45 * SP, 0.2 * SP)) if sd in letters else list(T._bbox([sd]))
            lt = list(g)
            w, h = g[2] - g[0], g[3] - g[1]
            if not (0.9 * SP <= w <= 3.6 * SP and 0.8 * SP <= h <= 2.6 * SP):
                continue
            if m[g[1]:g[3], g[0]:g[2]].mean() < 0.12:
                continue  # a thin arc (a slur, a tie) fills little of its box; the letters of a tr fill a quarter of it
            if kind == "trzz":
                seeds = [c for c in letters + wave if g[0] <= c["x0"] and c["x1"] <= g[2]] or [{"x0": g[0], "y0": g[1], "x1": g[2], "y1": g[3]}]
                ext = chain(seeds, [c for c in cs if c["y1"] - c["y0"] <= 1.0 * SP and c["x1"] - c["x0"] >= 0.3 * SP], 0.9 * SP, 0.8 * SP)
                tail = [c for c in ext if c["x0"] >= g[2] - 0.3 * SP and c["y0"] >= g[1] - 0.4 * SP and c["y1"] <= g[3] + 0.3 * SP]  # the line runs at the height of the letters
                if tail:
                    g = [g[0], min(g[1], min(c["y0"] for c in tail)), max(g[2], max(c["x1"] for c in tail)), max(g[3], max(c["y1"] for c in tail))]
                if "whole" in sd and sd["whole"][3] - sd["whole"][1] <= 2.6 * SP:  # the sign and its line are one component: the whole of it
                    g = [min(g[0], sd["whole"][0]), min(g[1], sd["whole"][1]), max(g[2], sd["whole"][2]), max(g[3], sd["whole"][3])]
            out.append((abs(g[0] - hx) + abs(g[3] - y_hi) * 0.3, g, [int(v) for v in lt]))
    out.sort(key=lambda t: t[0])
    seen, res = [], []
    # a detection of the whole crop that reads as a tr (``dtr``, ``tr``, ``tr~``...) inside the window is the surest candidate: it was read already
    rp = RAW / f"{cid}.json"
    late: list = []
    if kind != "zz" and rp.is_file():
        for o in json.loads(rp.read_text()):
            if not (_is_tr_text(o["text"]) or re.fullmatch(r"[a-zA-Z]{0,2}[rR]", o["text"].strip())) or re.fullmatch(r"[0-9]+", o["text"].strip()):
                continue
            tb = tighten(cr, o["box"])
            if tb is None or _inter(tb, win) < 0.7 * _area(tb) or tb[3] - tb[1] < 0.6 * SP:
                continue
            if abs((tb[0] + tb[2]) / 2 - hx) > 3.0 * SP or tb[2] - tb[0] > 3.6 * SP:
                continue
            (late if kind == "trzz" else res).append({"box": tb, "letters": tb, "read": o["text"]})  # (a trzz wants its line: the chains come first)
            seen.append(tb)
    for t in out:
        g = [int(v) for v in t[1]]
        if g in seen:
            continue
        seen.append(g)
        res.append({"box": g, "letters": t[2] if len(t) > 2 else None})
    return (res + late)[:6]


def _wavy(m, g) -> bool:
    """The ink of the box zigzags: the mean height of its columns has at least 3 turns of 0.12 sp or more (a slur or a beam piece has none)."""
    sub = m[g[1]:g[3], g[0]:g[2]]
    cols = [np.nonzero(sub[:, j])[0] for j in range(sub.shape[1])]
    ys = np.array([c.mean() for c in cols if c.size], float)
    if ys.size < 8:
        return False
    k = max(3, int(0.12 * SP))
    ys = np.convolve(ys, np.ones(5) / 5, mode="valid")
    turns, last, ext = 0, None, ys[0]
    for v in ys[1:]:
        if last is None:
            if abs(v - ext) >= k:
                last = 1 if v > ext else -1
                ext = v
        elif last == 1:
            if v > ext:
                ext = v
            elif ext - v >= k:
                turns += 1
                last, ext = -1, v
        else:
            if v < ext:
                ext = v
            elif v - ext >= k:
                turns += 1
                last, ext = 1, v
    return turns >= 3


def _trino_records(cid: str) -> list[dict]:
    p = GRAN / "match" / "units" / f"{cid}.json"
    recs = json.loads(p.read_text()) if p.is_file() else []
    return [r for r in recs if r.get("categoria") == "otros" and str(r.get("subgrupo", "")).startswith("trino") and r.get("match") == "full"]


def trino_todo_of(cid: str):
    """The candidates of every trino record of a crop, for the recogniser (the part that reads is ``texto_rapid.py --verify``)."""
    from lab.granular import tiles as T

    out = []
    try:
        cr = T.Crop(cid)
    except Exception:  # noqa: BLE001
        return cid, out
    for r in _trino_records(cid):
        part = r["parts"][0]
        for i, c in enumerate(trino_candidates(cr, cid, r, part)):
            out.append({"box": c["letters"] or c["box"], "full": c["box"], "key": r["key"], "k": f"{r['key']}|{i}", "kind": str(r["fields"].get("trill", "tr")), "read": c.get("read")})
    return cid, out


def trino_pick_of(cid: str):
    """``{record key: box or None}`` of a crop: the first candidate whose ``tr`` letters the recogniser read as a ``tr`` (a zigzag: the first
    candidate, which the contact sheets then show to the eye). Written to ``match/trino/<crop>.json``."""
    _cid, cands = trino_todo_of(cid)
    done = _trino_done().get(cid, {})
    res = {r["key"]: None for r in _trino_records(cid)}
    for c in cands:
        if res.get(c["key"]) is not None:
            continue
        if c["kind"].startswith("zz") or c.get("read") or _is_tr_reading(done.get(c["k"], "")):
            res[c["key"]] = c["full"]
    trino_cache_path(cid).parent.mkdir(parents=True, exist_ok=True)
    trino_cache_path(cid).write_text(json.dumps(res))
    return cid, res


_TDONE = None


def _trino_done() -> dict:
    global _TDONE
    if _TDONE is None:
        p = RAW / "trino-done.json"
        _TDONE = json.loads(p.read_text()) if p.is_file() else {}
    return _TDONE


def _is_tr_reading(s: str) -> bool:
    """What the recogniser says on the ``tr`` of a score (a curly t and an r): ``tr``, ``dr``, ``r``, ``tr.``, ``Ir`` ... never a word or a digit."""
    t = s.strip().replace(" ", "")
    if re.fullmatch(r"[0-9]+", t) or not t:
        return False
    if CJK_RE.search(t) or re.search(r"[一-鿿]", t):  # the recogniser reads the curly t of a printed ``tr`` as a Chinese glyph (女, 血, 如 ...)
        return True
    return bool(re.search(r"tr", t, re.I) or re.fullmatch(r"[A-Za-z]{0,2}[rRvVyY][.~\-_]*|[Tt][.~]?", t) or re.fullmatch(r"[A-Za-z]{0,1}[rR].{0,2}", t))


# ------------------------------------------------------------------------------------------------ the number of an octava pack


def octava_todo_of(cid: str):
    """The number boxes of the octava records of a crop (``match/marks``), for the recogniser."""
    p = GRAN / "match" / "marks" / f"{cid}.json"
    out = []
    if p.is_file():
        for r in json.loads(p.read_text()):
            if r.get("categoria") == "octavas" and r.get("match") == "full":
                for q in r["parts"]:
                    if q["label"] == "octava-numero":
                        out.append({"box": [int(v) for v in q["box"]], "k": r["key"], "n": ""})
    return cid, out


_ODONE = None


def octava_ok(cid: str, key: str) -> bool:
    """The recogniser read the number box of an octava record as an octava number (an 8 or a 15, with its ``va`` / ``ma`` / ``vb`` / ``mb`` when
    printed): the box of an octava is a number AND a dashed line, and the number must be a number (``octava_todo_of`` + ``texto_rapid.py --verify``)."""
    global _ODONE
    if _ODONE is None:
        q = RAW / "octava-done.json"
        _ODONE = json.loads(q.read_text()) if q.is_file() else {}
    t = _ODONE.get(cid, {}).get(key, "").replace(" ", "")
    if not re.fullmatch(r"(8|15|22)(\.|\.?(va|vb|ma|mb|a|b)\.?)?", t, re.I):
        return False
    box = _obox().get((cid, key))
    if box is not None and re.fullmatch(r"(8|15|22)\.?", t):  # a bare number is as wide as its digits: wider means something else is in the box (a fingering)
        w, h = box[2] - box[0], max(box[3] - box[1], 1)
        return w / h <= (0.95 if len(t.rstrip(".")) == 1 else 1.5)
    return True


_OB = None


def _obox() -> dict:
    global _OB
    if _OB is None:
        q = RAW / "octava-todo.json"
        _OB = {(c, b["k"]): b["box"] for c, lst in (json.loads(q.read_text()) if q.is_file() else {}).items() for b in lst}
    return _OB


def _truth_done() -> dict:
    """``match/texto-raw/truth-done.json`` (``texto_rapid.py --verify``): crop -> {box key: the string the recogniser reads on it}."""
    global _DONE
    if _DONE is None:
        p = RAW / "truth-done.json"
        _DONE = json.loads(p.read_text()) if p.is_file() else {}
    return _DONE


_DONE = None


def build(cid: str, why: dict | None = None, todo: list | None = None) -> list[dict]:
    """The text boxes of one crop (from ``match/texto-raw`` and the truth's tuplet numbers). ``why``: filled with the reason of every drop.
    ``todo``: when a list is given, the numbers found by the matcher with no detection on them are appended to it (``{"box", "n", "k"}``) for
    ``texto_rapid.py --verify`` and are kept in the result; without it they are kept only when the recogniser read their digits on the ink."""
    from lab.granular import tiles as T

    cr = T.Crop(cid)
    solid, others, recs = known_objects(cr, cid)
    raw = []
    rp = RAW / f"{cid}.json"
    if rp.is_file():
        raw = json.loads(rp.read_text())
    out = []
    for o in raw:
        tb, reason = judge(cr, o, solid, others)
        if tb is None:
            if why is not None:
                why.setdefault(reason, []).append(o)
            continue
        out.append({"box": [int(v) for v in tb], "text": o["text"].strip(), "conf": round(o["conf"], 3), "source": "rapidocr"})
    # a tuplet number of the truth: when a detection sits on it, the detection's box (the whole glyph, measured on the ink) stands for it; else
    # the number found by the matcher stands, if it is big enough to be a digit
    res = []
    used = set()
    for n in truth_numbers(cr, recs):
        nb = n["box"]
        near = [i for i, t in enumerate(out) if _inter(t["box"], [nb[0] - 0.5 * SP, nb[1] - 0.5 * SP, nb[2] + 0.5 * SP, nb[3] + 0.5 * SP]) > 0.3 * _area(t["box"])
                and _area(t["box"]) <= 6 * max(_area(nb), 1)]
        if near:
            used.update(near)
            res += [dict(out[i], source="rapidocr+truth", truth=n["text"]) for i in near]
        elif 0.6 * SP <= nb[3] - nb[1] <= 1.8 * SP and nb[2] - nb[0] >= 0.25 * SP and 0.5 <= (nb[3] - nb[1]) / (nb[2] - nb[0]) <= 2.0:
            # the box has the size and the shape of a digit (or of a few); no detection backs it, so the recogniser must read the number on it
            k = ",".join(str(v) for v in nb)
            if todo is not None:
                todo.append({"box": nb, "n": n["text"], "k": k})
                res.append(n)
            elif re.sub(r"\D", "", _truth_done().get(cid, {}).get(k, "")) == n["text"]:
                res.append(dict(n, source="truth+recogniser"))
            elif why is not None:
                why.setdefault("truth-unread", []).append({"box": nb, "text": n["text"], "conf": 1.0})
    res += [t for i, t in enumerate(out) if i not in used]
    # two detections on the same ink: the surer one
    res.sort(key=lambda t: -t["conf"])
    keep = []
    for t in res:
        if any(_inter(t["box"], k["box"]) > 0.5 * min(_area(t["box"]), _area(k["box"])) for k in keep):
            continue
        keep.append(t)
    keep.sort(key=lambda t: (t["box"][0], t["box"][1]))
    return keep


def _one(cid: str):
    try:
        res = build(cid)
    except Exception as e:  # noqa: BLE001
        return cid, None, f"{type(e).__name__}: {e}"
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{cid}.json").write_text(json.dumps(res))
    return cid, len(res), None


def _todo_of(cid: str):
    lst: list = []
    try:
        build(cid, todo=lst)
    except Exception:  # noqa: BLE001
        pass
    return cid, lst


def main(argv=None) -> int:
    import os

    os.environ.setdefault("OMP_NUM_THREADS", "1")
    from multiprocessing import Pool

    from lab.granular import tiles as T

    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--trinos-todo", action="store_true", help="write match/texto-raw/trino-todo.json (the sign candidates to read with texto_rapid.py --verify)")
    ap.add_argument("--octavas-todo", action="store_true", help="write match/texto-raw/octava-todo.json (the octava numbers to read with texto_rapid.py --verify)")
    ap.add_argument("--trinos", action="store_true", help="write match/trino/<crop>.json from trino-done.json")
    ap.add_argument("--todo", action="store_true", help="write match/texto-raw/truth-todo.json (the numbers to verify with texto_rapid.py --verify) and stop")
    a = ap.parse_args(argv)
    ids = [c for c in T.crops_to_run(a.only, None) if (RAW / f"{c}.json").is_file()]
    if a.octavas_todo:
        todo = {}
        for cid in ids:
            _c, lst = octava_todo_of(cid)
            if lst:
                todo[cid] = lst
        (RAW / "octava-todo.json").write_text(json.dumps(todo))
        print(len(todo), "crops,", sum(len(v) for v in todo.values()), "octava numbers to read")
        return 0
    if a.trinos_todo or a.trinos:
        ids = [c for c in ids if _trino_records(c)]
        if a.trinos_todo:
            todo = {}
            with Pool(min(a.jobs, 6)) as pool:
                for cid, lst in pool.imap_unordered(trino_todo_of, ids, chunksize=2):
                    if lst:
                        todo[cid] = lst
            (RAW / "trino-todo.json").write_text(json.dumps(todo))
            print(len(ids), "crops with trinos,", sum(len(v) for v in todo.values()), "candidates to read")
        else:
            with Pool(min(a.jobs, 6)) as pool:
                res = list(pool.imap_unordered(trino_pick_of, ids, chunksize=2))
            print(len(res), "crops;", sum(1 for _, d in res for v in d.values() if v), "trinos found of", sum(len(d) for _, d in res))
        return 0
    if a.todo:
        todo = {}
        with Pool(min(a.jobs, 6)) as pool:
            for cid, lst in pool.imap_unordered(_todo_of, ids, chunksize=4):
                if lst:
                    todo[cid] = lst
        (RAW / "truth-todo.json").write_text(json.dumps(todo))
        print(len(todo), "crops,", sum(len(v) for v in todo.values()), "numbers to verify")
        return 0
    n = tot = 0
    with Pool(min(a.jobs, 6)) as pool:
        for cid, k, err in pool.imap_unordered(_one, ids, chunksize=4):
            if err:
                print("ERROR", cid, err)
            else:
                n += 1
                tot += k
    print(f"{n} crops, {tot} text boxes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
