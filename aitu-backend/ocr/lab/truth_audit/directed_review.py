"""A directed review page for the user (plan 3.1, task 3.1.1.2): for each crop, the reading of try2 drawn with its
differences from the truth (red critical, orange minor) and the critical differences as questions in Spanish.

    PYTHONPATH=ocr:src .venv/bin/python -m lab.truth_audit.directed_review --crops <file> --group <name> --time <ISO minute>

Writes `<runs>/phase3.1/user-check2/<crop>.svg` (served by the review page, `/audit-svg/<crop>`) and appends one row per
crop to `dataset/review2.csv` (crop, group, time, note): the page `/errores?g=<group>` shows them.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

from aitu_ocr.diff_drawing import draw, drawing_error
from aitu_ocr.metrics import compare

OCR = Path(__file__).resolve().parents[2]
ANN = OCR / "dataset" / "samples" / "ann"
REVIEW2 = OCR / "dataset" / "review2.csv"
OUT = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase3.1/user-check2")
READ = Path("/mnt/ssd2/aimpromptu/ocr/runs/mixed-try2-hints-val/val/ann")

NOTE = {"C": "Do", "D": "Re", "E": "Mi", "F": "Fa", "G": "Sol", "A": "La", "B": "Si"}
SIGN = {"#": " sostenido", "b": " bemol", "n": " becuadro", "x": " doble sostenido", "bb": " doble bemol", "": ""}
STAFF = {"U": "pentagrama de arriba (U)", "L": "pentagrama de abajo (L)", "X": "pentagrama X", "Y": "pentagrama Y"}
FIG = {1: "redonda", 2: "blanca", 4: "negra", 8: "corchea", 16: "semicorchea", 32: "fusa", 64: "semifusa"}


def nota(text: str) -> str:
    """`#C5` -> `Do sostenido 5 (#C5)`; a `~` or `=` is dropped."""
    t = text.lstrip("~=")
    sign = t[:2] if t.startswith("bb") else t[:1] if t[:1] in "#bnx" and len(t) > 2 else ""
    rest = t[len(sign):]
    letter, octave = rest[:1], rest[1:]
    return f"{NOTE.get(letter, letter)}{SIGN.get(sign, sign)} {octave} ({text.lstrip('~=')})"


def unit_of(ann, ref):
    return ann.columns[ref.column].parts[ref.staff][ref.unit]


def fig(u) -> str:
    return FIG.get(u.figure, str(u.figure)) + (" con puntillo" * u.dots)


def cols(cs: list[int]) -> str:
    cs = sorted(set(cs))
    parts, i = [], 0
    while i < len(cs):
        j = i
        while j + 1 < len(cs) and cs[j + 1] == cs[j] + 1:
            j += 1
        parts.append(str(cs[i]) if i == j else f"{cs[i]}-{cs[j]}")
        i = j + 1
    return ("col " if len(cs) == 1 else "cols ") + ", ".join(parts)


def number_text(text: str) -> str:
    """`t=3 on 2 units` -> `un 3 sobre 2 notas`."""
    import re

    m = re.match(r"t=(\d+) on (\d+) units", text or "")
    return f"un {m[1]} sobre {m[2]} notas" if m else (text or "ninguno")


def questions(truth: str, read: str, limit: int = 6) -> list[str]:
    """The critical differences of try2 against the truth as questions; like ones grouped (same kind, same values)."""
    c = compare(truth, read)
    r2t = {r: t for t, r in c.pairs}
    groups: dict[tuple, list] = {}

    def add(key, col, text=None):
        groups.setdefault(key, []).append((col, text))

    for h in c.heads:
        col = h.truth.column + 1
        st = h.truth.staff
        if h.read is None and getattr(h, "shift", None) is None:
            add(("missing", st), col, nota(h.truth.text))
            continue
        other = h.read or h.shift
        for f in getattr(h, "critical", []) or []:
            if f == "sign":
                add(("sign", st, h.truth.text, other.text), col)
            elif f in ("figure", "puntillos"):
                tu, ru = unit_of(c.truth, h.truth), unit_of(c.read, other)
                add(("figure", st, fig(tu), fig(ru)), col, nota(h.truth.text))
            elif f == "adorno":
                tu, ru = unit_of(c.truth, h.truth), unit_of(c.read, other)
                add(("adorno", st, tu.size or "normal", ru.size or "normal"), col)
    shifted = {(h.shift.column, h.shift.staff, h.shift.unit, h.shift.head) for h in c.heads if getattr(h, "shift", None)}
    for h in c.extra_heads:
        if (h.column, h.staff, h.unit, h.head) in shifted:
            continue
        t = r2t.get(h.column)
        if t is None:
            t = max([tt for tt, r in c.pairs if r < h.column], default=-1)
        add(("extra", h.staff), t + 1, nota(h.text))
    for i in c.items:
        if getattr(i, "severity", None) != "critical":
            continue
        gap = (i.truth or i.read).gaps
        add(("item", i.kind, i.truth.text if i.truth else "", i.read.text if i.read else ""), gap[0] + 1 if gap else 0)

    size = {"normal": "normal", "sm": "pequeña tocada en el compás (sm)", "gr": "de adorno (gr)", "gr/": "de adorno tachada (gr/)"}
    kinds = {"bar": "barra de compás", "clef": "clave", "key": "armadura", "octava": "línea de octava", "trino": "trino",
             "zzend": "fin del trino", "number": "número de tresillo"}
    out = []
    for key, vals in groups.items():
        cs = [v[0] for v in vals]
        notes = ", ".join(dict.fromkeys(v[1] for v in vals if v[1]))
        k = key[0]
        if k == "missing":
            out.append(f"{cols(cs)}, {STAFF.get(key[1], key[1])}: el truth tiene {notes} y el lector no. ¿Están esas notas?")
        elif k == "extra":
            out.append(f"junto a {cols(cs)}, {STAFF.get(key[1], key[1])}: el lector lee {notes} y el truth no. ¿Están esas notas?")
        elif k == "sign":
            out.append(f"{cols(cs)}, {STAFF.get(key[1], key[1])}: truth {nota(key[2])}, lector {nota(key[3])}. ¿Qué alteración está impresa?")
        elif k == "figure":
            out.append(f"{cols(cs)}, {STAFF.get(key[1], key[1])} ({notes}): truth {key[2]}, lector {key[3]}. ¿Qué figura es?")
        elif k == "adorno":
            out.append(f"{cols(cs)}, {STAFF.get(key[1], key[1])}: truth nota {size.get(key[2], key[2])}, lector nota "
                       f"{size.get(key[3], key[3])}. ¿Cuál es?")
        else:
            kind = kinds.get(key[1], key[1])
            t, r = key[2], key[3]
            if key[1] == "number":
                t, r = number_text(t) if t else "ninguno", number_text(r) if r else "ninguno"
            where = f" (antes de la col {cs[0]})" if cs and cs[0] else ""
            out.append(f"{kind}{where}: truth «{t or 'nada'}», lector «{r or 'nada'}». ¿Cuál es la correcta?")
    if len(out) > limit:
        out = out[:limit] + [f"y {len(out) - limit} diferencia(s) más del mismo tipo en el dibujo rojo"]
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--crops", required=True)
    ap.add_argument("--group", required=True)
    ap.add_argument("--time", required=True, help="ISO minute, e.g. 2026-12-08T00:15 (earlier verdicts hidden)")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    crops = [ln.split("#")[0].strip() for ln in open(a.crops) if ln.split("#")[0].strip()]
    rows, none = [], []
    for crop in crops:
        truth = (ANN / f"{crop}.ann").read_text()
        rp = READ / f"{crop}.ann"
        read = rp.read_text() if rp.is_file() else "ann 1\n"
        qs = questions(truth, read)
        if not qs:
            none.append(crop)
            continue
        svg = draw(compare(truth, read))
        if svg:
            (OUT / f"{crop}.svg").write_text(svg if svg.lstrip().startswith("<?xml") or svg.lstrip().startswith("<svg")
                                             else f'<svg xmlns="http://www.w3.org/2000/svg">{svg}</svg>')
        else:
            print(f"{crop}: no drawing ({drawing_error()})")
        note = (f"{len(qs)} punto(s) donde el lector (try 2) y el truth no coinciden; abajo, la lectura con las diferencias en rojo. "
                "Marca Bien si el truth tiene razón en todos; Mal si en alguno tiene razón el lector (di cuál). — "
                + " | ".join(f"{k + 1}) {q}" for k, q in enumerate(qs)))
        rows.append([crop, a.group, a.time, note])
    with open(REVIEW2, "a", newline="") as f:
        csv.writer(f).writerows(rows)
    print(f"{len(rows)} rows written; {len(none)} crops with no critical difference left: {none}")


if __name__ == "__main__":
    main()
