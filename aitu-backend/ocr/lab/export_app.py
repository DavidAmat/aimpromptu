"""Copy the run-time part of the scene-9 reader into the app (implementation 08, Phase 5, task 5.2).

The app cannot import ``ocr/`` (the lab): ``aitu_backend.ocr`` holds a copy of the modules the reader uses at run time, made
by this script and never edited by hand. The lab stays where the reader is changed and measured; after a change of the
reader, run ``trace`` and ``write`` again and the check of ``tests/test_ocr_copy.py``.

    cd aitu-backend && OMP_NUM_THREADS=4 PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= taskset -c 16-21 .venv/bin/python ocr/lab/export_app.py trace
    cd aitu-backend && PYTHONPATH=ocr:src .venv/bin/python ocr/lab/export_app.py write [--dest DIR]
    cd aitu-backend && PYTHONPATH=ocr:src .venv/bin/python ocr/lab/export_app.py weights --to DIR     # the weight files + their sizes and SHA-256 (``models.json``)

``trace`` reads one página of a PDF with ``lab.granular.scene9.linea`` (every lazy import runs), then the second pass,
and writes the modules that were loaded to ``ocr/lab/export_app.modules.txt`` (in git: ``write`` reads it).

``write`` copies each module to ``src/aitu_backend/ocr/`` (``aitu_ocr.X`` -> ``aitu_backend.ocr.core.X``, ``lab.granular.X`` ->
``aitu_backend.ocr.granular.X``), rewrites the imports and the module names written in strings, and makes the paths of
the weights (``/mnt/ssd2/aimpromptu/ocr/models/det/<detector>``) a call of ``aitu_backend.ocr.weights.det``. It deletes
and rewrites only ``core/`` and ``granular/``: the hand-written files of ``aitu_backend/ocr/`` stay.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

OCR = Path(__file__).resolve().parents[1]  # aitu-backend/ocr
BACKEND = OCR.parent
DEST = BACKEND / "src" / "aitu_backend" / "ocr"
LIST = Path(__file__).with_name("export_app.modules.txt")
WEIGHTS = "/mnt/ssd2/aimpromptu/ocr/models/det"
TRACE_PDF = "/mnt/ssd2/aimpromptu/ocr/partituras/Chopin/archive/chopin_op2_variations.pdf"
TRACE_PAGE = 9
HEADER = "# Copied from aitu-backend/ocr/{src} by ocr/lab/export_app.py (lab commit {commit}). Do not edit: change the lab and copy again.\n"


def target(mod: str) -> str:
    """the module name in the app"""
    if mod == "aitu_ocr" or mod.startswith("aitu_ocr."):
        return "aitu_backend.ocr.core" + mod[len("aitu_ocr"):]
    if mod == "lab.granular" or mod.startswith("lab.granular."):
        return "aitu_backend.ocr.granular" + mod[len("lab.granular"):]
    raise ValueError(f"not a module of the reader: {mod}")


def trace(pdf: str, page: int) -> int:
    import json as _json

    from aitu_ocr.annotation import write
    from aitu_ocr.second_pass import second_pass
    from aitu_ocr.segment import segment_page
    from lab.granular.scene9 import linea as L

    seg = segment_page(pdf, page)
    ch = L.Chain(device="cpu")
    anns = []
    for ln in L.cut_lineas(pdf, page, seg):
        s9, _ = ch.scene(ln, seg)
        anns.append(write(L.read_linea(s9)[0]))
    r = second_pass(anns)
    mods = sorted(m for m, v in sys.modules.items() if m.startswith(("lab.granular", "aitu_ocr")) and getattr(v, "__file__", None))
    mods = [m for m in mods if m != "lab.granular.scene9.linea"] + ["lab.granular.scene9.linea"]
    LIST.write_text("".join(m + "\n" for m in sorted(set(mods))))
    print(f"{len(mods)} modules -> {LIST}; {len(anns)} líneas, {len(r.sounding)} notes, problems {len(r.problems)}")
    _json.dumps(r.pmn)
    return 0


def _source(mod: str) -> Path:
    parts = mod.split(".")
    base = OCR.joinpath(*parts)
    return base / "__init__.py" if base.is_dir() else base.with_suffix(".py")


_W = re.compile(r'(?:__import__\("pathlib"\)\.Path|Path)\("' + re.escape(WEIGHTS) + r'(?:/([^"]*))?"\)|"' + re.escape(WEIGHTS) + r'(?:/([^"]*))?"')

#: a weight folder built from a lab folder: ``T.GRAN.parent / "models" / "det" / "otros"`` (``/mnt/ssd2/aimpromptu/ocr`` + models/det)
_W_PARENT = re.compile(r'[\w.]+\.parent / "models" / "det" / "([\w/]+)"')


def rewrite(text: str) -> str:
    """the imports and module names (``lab.granular.``, ``aitu_ocr``) and the weight paths"""
    text = re.sub(r"\blab\.granular\b", "aitu_backend.ocr.granular", text)
    text = re.sub(r"\baitu_ocr\b", "aitu_backend.ocr.core", text)
    used = False

    def w(m):
        nonlocal used
        used = True
        sub = m.group(1) if m.group(1) is not None else m.group(2)
        call = f'_weights("{sub}")' if sub else "_weights()"
        return call if m.group(0).endswith('")') else f"str({call})"

    def w_parent(m):
        nonlocal used
        used = True
        return f'_weights("{m.group(1)}")'

    lines = text.split("\n")
    out = []
    for line in lines:
        s = line.lstrip()
        if s.startswith(("#",)) or "``" in line:  # comments and docstring lines keep the lab's paths
            out.append(line)
            continue
        line = _W.sub(w, line)
        line = _W_PARENT.sub(w_parent, line)
        out.append(line)
    text = "\n".join(out)
    if used:
        text = _add_import(text, "from aitu_backend.ocr.weights import det as _weights  # noqa: E402")
    return text


def _add_import(text: str, imp: str) -> str:
    """after ``from __future__ import annotations`` when there is one, else after the module docstring"""
    m = re.search(r"^from __future__ import annotations\n", text, re.M)
    if m:
        return text[: m.end()] + imp + "\n" + text[m.end():]
    m = re.match(r'(\s*(?:"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\')\s*\n)', text)
    at = m.end() if m else 0
    return text[:at] + imp + "\n" + text[at:]


def write_copy(dest: Path) -> int:
    mods = [m for m in LIST.read_text().split() if m]
    commit = subprocess.run(["git", "-C", str(OCR), "rev-parse", "--short=12", "HEAD"], capture_output=True, text=True).stdout.strip() or "?"
    for sub in ("core", "granular"):
        if (dest / sub).exists():
            shutil.rmtree(dest / sub)
    n = 0
    for mod in mods:
        src = _source(mod)
        rel = target(mod).split(".")[2:]  # below aitu_backend.ocr
        out = dest.joinpath(*rel)
        out = out / "__init__.py" if src.name == "__init__.py" else out.with_suffix(".py")
        out.parent.mkdir(parents=True, exist_ok=True)
        text = rewrite(src.read_text())
        out.write_text(HEADER.format(src=src.relative_to(OCR), commit=commit) + text)
        n += 1
    for d in (dest / "core", dest / "granular"):  # every folder a package
        for p in [d, *[q for q in d.rglob("*") if q.is_dir() and q.name != "__pycache__"]]:
            if not (p / "__init__.py").exists():
                (p / "__init__.py").write_text(HEADER.format(src="(no file: a package marker)", commit=commit))
    print(f"{n} modules -> {dest}/core, {dest}/granular")
    return 0


def weights(to: Path) -> int:
    """copy the weight files the trace's run reads to ``to`` (the tree below ``det/`` kept) and print ``models.json``"""
    import torch  # noqa: F401  (the same runs as scene.assemble.RUNS)

    sys.path.insert(0, str(OCR))
    from lab.granular.scene.assemble import RUNS

    files = []
    root = Path(WEIGHTS)
    want = [f"adornos/{RUNS['adornos_tip']}/weights.pt", "otros/alt/weights.pt"]
    for k in ("alteraciones", "claves", "figuras", "octavas", "otros", "puntillos", "silencios"):
        want += [f"{k}/{r}/weights.pt" for r in RUNS[k].split(",")]
    want += [f"puntillos/digits/{RUNS['digits']}/weights.pt", f"puntillos/numclf/{RUNS['numclf']}/weights.pt"]
    want += [f"grupos/{r}/last.pt" for r in ("g2", "g3", "g4")] + ["grupos/g234/ensemble.json"]  # the ensemble g234
    for rel in sorted(set(want)):
        src = root / rel
        dst = Path(to) / "det" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.exists() or dst.stat().st_size != src.stat().st_size:
            shutil.copyfile(src, dst)
        files.append({"path": f"det/{rel}", "bytes": src.stat().st_size, "sha256": hashlib.sha256(src.read_bytes()).hexdigest()})
    print(json.dumps({"files": files}, indent=1))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("trace")
    t.add_argument("--pdf", default=TRACE_PDF)
    t.add_argument("--page", type=int, default=TRACE_PAGE)
    w = sub.add_parser("write")
    w.add_argument("--dest", default=str(DEST))
    g = sub.add_parser("weights")
    g.add_argument("--to", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "trace":
        return trace(a.pdf, a.page)
    if a.cmd == "write":
        return write_copy(Path(a.dest))
    return weights(Path(a.to))


if __name__ == "__main__":
    sys.exit(main())
