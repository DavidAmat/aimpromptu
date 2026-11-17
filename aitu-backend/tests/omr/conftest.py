"""The reader's tests (plan 02c, section 4.2): when ``AITU_OMR_MODELS`` names the folder of the networks, its text detector is the one the
reader uses (as ``aitu_backend.omr.models.load`` sets it), so the tests of the text boxes run. Without it they are skipped, as the golden pages are.
In the research the text detector is already set by ``aitu_backend.omr``; in aimpromptu this file sits beside every test of the reader."""

from __future__ import annotations

import os
from pathlib import Path

from aitu_backend.omr import models, textboxes

if os.environ.get("AITU_OMR_MODELS") and textboxes.MODEL is None:
    textboxes.use(Path(os.environ["AITU_OMR_MODELS"]) / models.FINGERPRINTS["text"]["file"])
