"""Check the JSON of a pattern finder (implementation 08, task 3.1; prompt ``pattern_finder.md``).

Run from ``aitu-backend``::

    PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= taskset -c 16-31 .venv/bin/python -m lab.prompts.check_proposals \
        <proposals.json> [--wanted grupos/sub-grupos,claves/en-una-sola-mano] [--samples OUT.jsonl] [--finder NAME]

Checks: the JSON parses (a ```json fence around it is accepted); the línea id names a stored page and línea; the
ctx lines parse and name the pentagramas of the línea; each proposal has 1 to 3 consecutive compases that exist in
the línea; every subsection is a slug of ``dataset/ontology.yaml``; with ``--wanted``, every subsection is wanted or
rare; at most 8 proposals (a warning above); the ``key=`` of the línea ctx equals the segmenter's armadura of the línea
(its ``key``, stored since seg-3: the finder's KEY HINT), else an error, a warning when the finder's ``note`` says
``key: counted <its key> ...`` (a recount: the segmenter is wrong on about a quarter of the disagreements). Prints one line per problem (``error ...`` or ``warning ...``) and
``ok: N proposals, M samples``; exit code 1 when there is an error. ``--samples`` writes one JSON line per sample
(crop id, subsection, ctx, where) for the orchestrator, only when there is no error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

MAX_PROPOSALS = 8
LINEA_ID = re.compile(r"(?P<pdf>[A-Za-z0-9_.-]+?)__p(?P<page>\d{4})__l(?P<linea>\d+)")
KEYS = {"compases", "subsections", "where", "ctx", "confidence"}


def _load_json(text: str):
    t = text.strip()
    m = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", t, re.S)
    if m:
        t = m.group(1)
    return json.loads(t)


def ctx_key(ctx: str) -> str | None:
    """The `key=` value of a ctx line."""
    m = re.search(r"\bkey=(\S+)", ctx)
    return m.group(1) if m else None


def check(data, wanted: set[str] | None = None) -> tuple[list[str], list[dict]]:
    """(problems, samples) of a finder's answer. A problem starts with ``error`` or ``warning``."""
    from lab.prompts.images import ToolError, check_ctx, key_hint, load, ontology_slugs, pentagrama_names

    errs: list[str] = []
    samples: list[dict] = []
    if not isinstance(data, dict):
        return ["error: the answer is not a JSON object"], []
    extra = set(data) - {"linea", "ctx", "proposals", "note"}
    if extra:
        errs.append(f"warning: unknown keys {sorted(extra)} (ignored)")
    lid = data.get("linea")
    m = LINEA_ID.fullmatch(lid) if isinstance(lid, str) else None
    if not m:
        return errs + [f"error: `linea` is `<pdf_id>__p<NNNN>__l<L>`, not {lid!r}"], []
    pdf_id, page, li = m.group("pdf"), int(m.group("page")), int(m.group("linea"))
    try:
        seg, _ = load(pdf_id, page)
    except ToolError as exc:
        return errs + [f"error: {exc}"], []
    ln = next((x for x in seg.lineas if x.index == li), None)
    if ln is None:
        return errs + [f"error: no línea {li} on {pdf_id} p{page} (it has {len(seg.lineas)})"], []
    names = pentagrama_names(ln)
    n = len(ln.compases)
    try:
        base_ctx = check_ctx(str(data.get("ctx", "")), names)
    except ToolError as exc:
        errs.append(f"error: línea ctx: {exc}")
        base_ctx = None
    hint = key_hint(ln)
    if base_ctx and hint is not None:
        key = ctx_key(base_ctx)
        if key != hint:
            note = data.get("note") if isinstance(data.get("note"), str) else ""
            recount = re.search(rf"\bkey:\s*counted\s+{re.escape(key)}(?![#b\d])", note) is not None
            errs.append(
                f"{'warning' if recount else 'error'}: the línea ctx says key={key}, the segmenter counted {hint} (KEY HINT): "
                "zoom on the start of both pentagramas and count the armadura sign by sign (sostenidos F C G D A E B, "
                "bemoles B E A D G C F); a sign right before the first note is that note's. When your count stays "
                f"{key}, write in `note`: `key: counted {key} (the signs you saw), KEY HINT {hint}`"
            )
    slugs = ontology_slugs()
    props = data.get("proposals")
    if not isinstance(props, list):
        return errs + ["error: `proposals` is a list (empty when nothing is proposed)"], []
    if len(props) > MAX_PROPOSALS:
        errs.append(f"warning: {len(props)} proposals, the prompt allows {MAX_PROPOSALS}")
    seen: dict[tuple, int] = {}
    for k, p in enumerate(props, 1):
        where = f"proposal {k}"
        if not isinstance(p, dict):
            errs.append(f"error: {where}: not an object")
            continue
        unknown = set(p) - KEYS
        if unknown:
            errs.append(f"warning: {where}: unknown keys {sorted(unknown)} (ignored)")
        cs = p.get("compases")
        if isinstance(cs, int):
            cs = [cs]
        if not (isinstance(cs, list) and cs and all(isinstance(c, int) and not isinstance(c, bool) for c in cs)):
            errs.append(f"error: {where}: `compases` is a list of 1 to 3 compás numbers, not {p.get('compases')!r}")
            cs = None
        elif len(cs) > 3:
            errs.append(f"error: {where}: {len(cs)} compases, at most 3")
            cs = None
        elif cs != list(range(cs[0], cs[0] + len(cs))):
            errs.append(f"error: {where}: compases {cs} are not consecutive and in order")
            cs = None
        elif cs[0] < 1 or cs[-1] > n:
            errs.append(f"error: {where}: compases {cs}, the línea has 1 to {n}")
            cs = None
        subs = p.get("subsections")
        if isinstance(subs, str):
            subs = [subs]
        if not (isinstance(subs, list) and subs and all(isinstance(s, str) for s in subs)):
            errs.append(f"error: {where}: `subsections` is a list of `section/slug`")
            subs = []
        good = []
        for s in subs:
            if s not in slugs:
                tail = s.split("/")[-1]
                near = [x for x in slugs if x.endswith("/" + tail)]
                hint = f" (did you mean {near[0]}?)" if near else ""
                errs.append(f"error: {where}: no subsection {s!r} in the ontology{hint}")
            elif wanted is not None and s not in wanted and not slugs[s]:
                errs.append(f"error: {where}: {s} is not wanted and not rare")
            elif s in good:
                errs.append(f"warning: {where}: {s} named twice")
            else:
                good.append(s)
        text = p.get("where")
        if not isinstance(text, str) or len(text.split()) < 3:
            errs.append(f"error: {where}: `where` is one or two sentences")
        conf = p.get("confidence")
        if conf not in ("high", "medium"):
            errs.append(f"error: {where}: `confidence` is `high` or `medium`, not {conf!r}")
        ctx = base_ctx
        if p.get("ctx"):
            try:
                ctx = check_ctx(str(p["ctx"]), names)
            except ToolError as exc:
                errs.append(f"error: {where}: ctx: {exc}")
        if cs is None:
            continue
        a, b = cs[0], cs[-1]
        crop = f"{pdf_id}__p{page:04d}__l{li}__c{a}" + (f"-{b}" if b != a else "")
        for s in good:
            key = (crop, s)
            if key in seen:
                errs.append(f"warning: {where}: {s} on compases {cs} repeats proposal {seen[key]}")
                continue
            seen[key] = k
            sec, sub = s.split("/", 1)
            samples.append({"id": f"{crop}#{sub}", "crop": crop, "pdf_id": pdf_id, "page": page, "linea": li,
                            "compases": cs, "section": sec, "subsection": sub, "ctx": ctx,
                            "shows": " ".join(str(text).split()), "confidence": conf,
                            "seg_version": seg.version})
    return errs, samples


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="lab.prompts.check_proposals", description=__doc__.split("\n")[0])
    ap.add_argument("file", help="the finder's JSON (or - for stdin)")
    ap.add_argument("--wanted", help="comma separated section/slug list given to the finder")
    ap.add_argument("--samples", help="write the samples as JSON lines here (only when there is no error)")
    ap.add_argument("--finder", help="the name of the finder, written as `proposed_by` in --samples")
    args = ap.parse_args(argv)
    text = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
    try:
        data = _load_json(text)
    except json.JSONDecodeError as exc:
        print(f"error: the answer is not JSON: {exc}")
        return 1
    wanted = {w.strip() for w in args.wanted.split(",") if w.strip()} if args.wanted else None
    problems, samples = check(data, wanted)
    for line in problems:
        print(line)
    failed = any(x.startswith("error") for x in problems)
    if failed:
        print(f"{sum(x.startswith('error') for x in problems)} errors")
        return 1
    if args.samples:
        out = Path(args.samples)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8") as f:
            for s in samples:
                if args.finder:
                    s["proposed_by"] = args.finder
                f.write(json.dumps(s, ensure_ascii=False) + "\n")
    print(f"ok: {len(data.get('proposals', []))} proposals, {len(samples)} samples")
    return 0


if __name__ == "__main__":
    sys.exit(main())
