"""The tags of the G5 page: where a crop's reading changed against the base4 reader, and by which family (the user's kinds of faults).

``kinds(set)`` -> ``{crop: [keys]}``, from the stored readings only (no truth):

  pentagramas  the crop's línea has other staffs in the pentagramas scene (3B.4.1) than in base4's (``scene6/trials/<set>/pent-only/scenes`` against ``base4/<set>/scenes``), or its reading changed by that step alone
  adornos      the reading changed by the adornos step alone (``alone-adornos``) or the chain without it differs (``without-adornos`` against ``chain-gz``)
  zoom         the same for ``alone-zoom`` / ``without-zoom``
  grupos       the same for ``alone-grupos`` / ``without-grupos``
  place        the same for ``alone-parity`` / ``without-parity`` (a head moved to its place on the ledger lines)
  ia           the AI checker changed the reading (``final`` against the scene-6 reader)
  ia_mejor / ia_peor   the same crops with fewer / more critical rows than the scene-6 reader (the truths of gval and pdev: tuning sets)

A kind is given only to a crop whose final reading differs from the base4 reader's (the pentagramas kind also to a crop whose staffs changed with the same reading).
"""

from __future__ import annotations

import json
from pathlib import Path

from .. import base4
from . import SCENE6, SPLIT, crops_of, set_dir

LABELS = [("pentagramas", "pentagramas"), ("adornos", "notas de adorno"), ("zoom", "zoom en pasajes densos"), ("grupos", "grupos y palos"), ("place", "nota en sitio equivocado"),
          ("ia", "corregido por la IA"), ("ia_mejor", "la IA lo mejoró"), ("ia_peor", "la IA lo empeoró"), ("gval", "granular val"), ("pdev", "pasajes dev")]
STEP = {"adornos": "adornos", "zoom": "zoom", "grupos": "grupos", "place": "parity"}


def _read(folder: Path, crop: str) -> str | None:
    p = folder / f"{crop}.ann"
    return p.read_text() if p.is_file() else None


def staffs_changed(set_name: str, crops: list[str]) -> set[str]:
    """the crops whose línea has other staffs in the pentagramas scene than in base4's"""
    sp = SPLIT[set_name]
    a = base4.scenes_dir(set_name)
    b = SCENE6 / "trials" / set_name / "pent-only" / "scenes"
    ia = json.loads((a / f"index-{sp}.json").read_text())["crops"]
    out = set()
    for c in crops:
        name = ia[c]["linea"]
        sa = json.loads((a / f"lineas-{sp}" / f"{name}.json").read_text())["staffs"]
        sb = json.loads((b / f"lineas-{sp}" / f"{name}.json").read_text())["staffs"]
        if json.dumps(sa, sort_keys=True) != json.dumps(sb, sort_keys=True):
            out.add(c)
    return out


def critical_per_crop(set_name: str, folder: Path) -> dict[str, int]:
    from ..base4 import measure as BM

    cmps, _ = BM.comparisons(folder, crops_of(set_name))
    return {c: v.n_critical for c, v in cmps.items()}


def kinds(set_name: str, final: str = "final", measured: bool = True) -> dict[str, list[str]]:
    crops = crops_of(set_name)
    tr = SCENE6 / "trials" / set_name
    base = base4.reader_dir(set_name)
    chain = SCENE6 / set_name / "reader"
    fin = set_dir(set_name) / final
    pent_scene = staffs_changed(set_name, crops)
    crit_r = critical_per_crop(set_name, chain) if measured else {}
    crit_f = critical_per_crop(set_name, fin) if measured else {}
    out: dict[str, list[str]] = {}
    for c in crops:
        keys = []
        b, ch, f = _read(base, c), _read(chain, c), _read(fin, c)
        changed = f != b
        if c in pent_scene or (changed and _read(tr / "pent-only" / "reader", c) != b):
            keys.append("pentagramas")
        if changed:
            for k, step in STEP.items():
                if _read(tr / f"alone-{step}" / "reader", c) != b or _read(tr / f"without-{step}" / "reader", c) != ch:
                    keys.append(k)
        if f != ch:
            keys.append("ia")
            if measured and crit_f[c] < crit_r[c]:
                keys.append("ia_mejor")
            if measured and crit_f[c] > crit_r[c]:
                keys.append("ia_peor")
        out[c] = keys
    return out
