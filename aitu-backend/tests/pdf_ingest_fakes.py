"""Fakes for the tests of the ingest job (implementation 09, Phase 5), named as ``"pdf_ingest_fakes:segment"`` and so on, and loaded
inside the segmentation processes, the reading child and the skeleton child (no GPU, no weights, no real page).

The book has 6 pages with 2, 3, 3, 0, 2, 1 líneas. The reader answers one of the four small annotations of
``tests/data/pdf_piece`` for each (page, línea), so ``piece.write`` has real notes to write. ``FAKE_BAD_PAGE`` is a page that does
not cut, ``FAKE_BAD_LINEA`` (``"3:2"``) a línea that fails, ``FAKE_SKELETON`` the skeleton JSON the fake stage writes, and
``FAKE_PIDS`` (a folder) gets a file per reader process, ``FAKE_STAGE_CRASH`` kills the skeleton child after the
decoder's skeleton, ``FAKE_LLM_FAIL`` makes the final skeleton the decoder's, with a reason.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

LINEAS = {1: 2, 2: 3, 3: 3, 4: 0, 5: 2, 6: 1}
DATA = Path(__file__).resolve().parent / "data" / "pdf_piece"
FILES = [
    "02-grupos-concerto1-semicorcheas",
    "04-adorno-concerto1-orquesta",
    "05-alteraciones-ballade1-dobles-sostenidos",
    "07-armaduras-nocturne-op62-cambio",
]


def annotation(page: int, linea: int) -> str:
    return (DATA / f"{FILES[(page + linea) % 4]}.ann").read_text(encoding="utf-8")


@dataclass
class FakeSeg:
    page: int
    lineas: list[int] = field(default_factory=list)
    status: str = "ok"
    message: str = ""

    def dumps(self) -> str:
        return json.dumps({"page": self.page, "lineas": self.lineas})


def segment(path: str, page: int) -> FakeSeg:
    return FakeSeg(page, list(range(1, LINEAS.get(page, 0) + 1)))


class Chain:
    def __init__(self, device="cpu", threads=1):
        self.device = device


def chain(device="cpu", threads=1):
    return Chain(device, threads)


def prep(path: str, page: int):
    from aitu_backend.pdf_piece.pool import exact_segments

    if str(page) == os.environ.get("FAKE_BAD_PAGE"):
        raise ValueError(f"cannot cut page {page}")
    seg = exact_segments(page)
    assert seg is not None, "the exact segments were not given to the page cutter"
    numbers = [
        getattr(ln, "index", ln) for ln in seg.lineas
    ]  # the fake segmenter's ints, or the real segmenter's líneas
    return seg, [(k, {"page": page, "linea": k}, 1000) for k in numbers]


def read(chain: Chain, ln: dict, seg):
    folder = os.environ.get("FAKE_PIDS")
    if folder:
        (Path(folder) / str(os.getpid())).write_text("x")
    time.sleep(float(os.environ.get("FAKE_SLEEP", "0.01")))
    if f"{ln['page']}:{ln['linea']}" == os.environ.get("FAKE_BAD_LINEA"):
        raise ValueError("a línea that cannot be read")
    return annotation(ln["page"], ln["linea"]), {"device": chain.device}


def stage(cfg: dict, say) -> None:
    """The fake skeleton stage: the skeleton JSON of ``FAKE_SKELETON`` as the decoder's and as the final one."""
    from aitu_backend.skeleton.model import Skeleton

    sk = Skeleton.load(os.environ["FAKE_SKELETON"])
    sk.save(cfg["decoder_out"])
    say("decoder 0.1")
    if os.environ.get("FAKE_STAGE_CRASH"):  # the child dies after the decoder's skeleton was saved
        raise SystemExit(3)
    time.sleep(float(os.environ.get("FAKE_STAGE_SLEEP", "0")))
    if os.environ.get("FAKE_LLM_FAIL") and cfg["structure"] == "llm":
        sk.structure = {"failure": "the model could not be asked (fake)"}
    sk.save(cfg["final_out"])
    say(f"done {sk.splitter}")


class Llm:
    """The structure reader of the drawn-book test: no model. It answers the two candidates of the drawn book (a work at each, its
    first two OCR lines as title and opus), or fails as a model that cannot be asked (``FAKE_LLM_MODE=fail``).
    """

    model = "fake-llm"

    def ask(self, prompt: str) -> str:
        from aitu_backend.skeleton.structure_reader import ReaderError

        if os.environ.get("FAKE_LLM_MODE") == "fail":
            raise ReaderError("the model could not be asked (fake)")

        def work(n: int) -> dict:
            return {
                "start": n,
                "title_lines": [f"{n}.1"],
                "opus_lines": [f"{n}.2"],
                "parts": [],
                "sure": 0.9,
            }

        return json.dumps({"works": [work(1), work(2)]})


def llm() -> Llm:
    return Llm()
