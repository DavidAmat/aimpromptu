"""A fake piano for the tests that are not about the sound itself (implementation 10, Phase 1).

``fake_render`` has the signature of :func:`aitu_backend.sound.render.render` and answers at once with a deterministic
stereo signal of the right length: a short tone of the pitch of each note at its onset, then silence up to the end of
the last note and a tail. ``conftest.py`` puts it in place of the real render in every test (no binary, no samples),
unless the test is marked ``real_sound``. ``calls`` keeps what each render was asked for.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from aitu_backend.pmn.notes import Notes
from aitu_backend.sound import midi, setting

RATE = 44_100
TAIL_S = 0.6
BURST_S = 0.05
#: What every call of :func:`fake_render` was asked for: ``notes``, ``on_ms``, ``bar_ms``, ``setting``.
calls: list[dict[str, Any]] = []


def fake_render(
    notes: Notes, bar_ms: list[float], sound: setting.SoundSetting
) -> tuple[np.ndarray, int]:
    on_ms, len_ms, keys, _hands, _velocity = midi.notes_from(notes)
    calls.append(
        {
            "notes": int(on_ms.size),
            "on_ms": [float(x) for x in on_ms],
            "bar_ms": list(bar_ms),
            "setting": sound,
        }
    )
    end_s = float(np.max(on_ms + len_ms)) / 1000.0 if on_ms.size else 0.0
    out = np.zeros((int((end_s + TAIL_S) * RATE) + 1, 2), dtype=np.float32)
    size = int(BURST_S * RATE)
    t = np.arange(size) / RATE
    for on, key in zip(on_ms, keys):
        start = int(float(on) / 1000.0 * RATE)
        tone = 0.3 * np.sin(2 * np.pi * 440.0 * 2.0 ** ((int(key) - 69) / 12.0) * t)
        part = out[start : start + size]
        part += tone[: len(part), None].astype(np.float32)
    return np.clip(out, -0.9, 0.9), RATE
