"""The drawing worker of the review page: one process per version of the engine code (the server starts a new one
when that code changes, so a drawing always comes from the code on disk).

Reads one JSON object per line on stdin, writes one JSON object per line on stdout:

* ``{"op": "draw", "ann": text}`` -> ``{"svg", "error", "width", "problems": [{level, kind, line, message}]}``;
* ``{"op": "space", "image": path}`` -> ``{"space": px or null}`` (the staff space of a crop image).
"""

from __future__ import annotations

import json
import os
import sys


def main() -> int:
    out = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)  # whatever the engine prints goes to the log, not into the answers
    sys.stdout = sys.stderr
    try:
        from aitu_ocr import drawing
    except Exception as exc:  # the code is being changed: answer every request with the error
        drawing, import_error = None, f"{type(exc).__name__}: {exc}"
    for line in sys.stdin:
        if not line.strip():
            continue
        req = json.loads(line)
        try:
            if drawing is None:
                raise RuntimeError(import_error)
            if req["op"] == "draw":
                d = drawing.draw(req["ann"])
                ans = {
                    "svg": d.svg,
                    "error": d.error,
                    "width": d.width,
                    "px_per_space": drawing.PX_PER_SPACE,
                    "problems": [
                        {"level": p.level, "kind": p.kind, "line": p.line, "message": p.message}
                        for p in d.problems
                    ],
                }
            elif req["op"] == "space":
                import numpy as np
                from PIL import Image

                gray = np.asarray(Image.open(req["image"]).convert("L"))
                ans = {"space": drawing.staff_space(gray)}
            else:
                ans = {"error": f"unknown op {req['op']!r}"}
        except Exception as exc:
            ans = {"error": f"{type(exc).__name__}: {exc}", "svg": "", "problems": [], "space": None}
        out.write(json.dumps(ans) + "\n")
        out.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
