"""The sound setting: everything the user can change about how a piece sounds, as one small model.

A setting is plain data. It is stored as JSON (snake_case names, the same as in Python), and a
short hash of its canonical JSON names the audio made with it, so the same setting always finds
the same cached file and a changed setting makes a new one.

All the models are frozen: a setting is never changed in place, a new one is made instead
(``setting.model_copy(update=...)`` does not validate, so build a new ``SoundSetting`` from a dict).
"""

from __future__ import annotations

import hashlib
import json
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

__all__ = [
    "DEFAULT",
    "EQ_BANDS_HZ",
    "MAESTRO_YEARS",
    "PRESETS",
    "PedalSetting",
    "RoomSetting",
    "SoundSetting",
    "VelocitySetting",
    "canonical_json",
    "setting_hash",
]

#: The split points of the equalizer, in hertz. They make seven bands: below 125, 125-250,
#: 250-500, 500-1k, 1k-2k, 2k-4k and above 4k.
EQ_BANDS_HZ = (125, 250, 500, 1000, 2000, 4000)

#: The years of the MAESTRO recordings whose hall can be used as the room.
MAESTRO_YEARS = (2004, 2006, 2008, 2009, 2011, 2013, 2014, 2015, 2017, 2018)

EqGain = Annotated[float, Field(ge=-9.0, le=9.0)]


class _Frozen(BaseModel):
    """Base of the models: immutable, and an unknown field is an error, not ignored."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class RoomSetting(_Frozen):
    """The room around the piano: a real hall of the MAESTRO recordings, a made one, or none."""

    kind: Literal["maestro", "synthetic", "none"] = "maestro"
    #: The year of the MAESTRO hall (used when ``kind`` is ``"maestro"``).
    year: int = 2011
    #: The level of the room sound against the dry piano, in decibels.
    wet_db: float = Field(-18.0, ge=-30.0, le=-6.0)
    #: How long the made room rings, in seconds (used when ``kind`` is ``"synthetic"``).
    rt60_s: float = Field(1.25, ge=0.3, le=3.0)
    predelay_ms: float = Field(10.0, ge=0.0, le=50.0)
    #: The colour of the made room: -1 dark, +1 bright.
    brightness: float = Field(0.0, ge=-1.0, le=1.0)

    @field_validator("year")
    @classmethod
    def _known_year(cls, year: int) -> int:
        if year not in MAESTRO_YEARS:
            raise ValueError(f"year must be one of {MAESTRO_YEARS}, got {year}")
        return year


class PedalSetting(_Frozen):
    """The sustain pedal: lifted at every bar line so one bar does not blur into the next."""

    on: bool = True
    #: How long before the bar line the pedal goes up, in milliseconds.
    up_before_ms: float = Field(10.0, ge=0.0, le=100.0)
    #: How long after the bar line the pedal goes down again, in milliseconds.
    down_after_ms: float = Field(80.0, ge=0.0, le=300.0)
    #: The value of CC64 when the pedal is down (127 is fully down).
    depth: int = Field(127, ge=1, le=127)


class VelocitySetting(_Frozen):
    """The loudness of the notes. The OCR gives no loudness, so every note starts at ``base``."""

    base: int = Field(64, ge=20, le=110)
    #: Added to the highest right-hand note of each chord (the tune a little above the rest).
    top_accent: int = Field(0, ge=0, le=20)
    #: Added to the notes that start on a bar line.
    bar_accent: int = Field(0, ge=0, le=20)


class SoundSetting(_Frozen):
    """The whole setting of the sound of a piece."""

    version: Literal[1] = 1
    #: A free label: the preset that this setting started from.
    preset: str = "maestro-hall"
    #: The overall level, in decibels.
    level_db: float = Field(0.0, ge=-12.0, le=12.0)
    #: The gain of the seven equalizer bands (see :data:`EQ_BANDS_HZ`), in decibels.
    eq_db: tuple[EqGain, ...] = Field((0.0,) * 7, min_length=7, max_length=7)
    room: RoomSetting = Field(default_factory=RoomSetting)
    pedal: PedalSetting = Field(default_factory=PedalSetting)
    velocity: VelocitySetting = Field(default_factory=VelocitySetting)


#: The "MAESTRO hall" sound: the sample set tamed in the low end, a little brighter on top (the
#: gains measured against the real recordings of the reference passages, Phase 0).
DEFAULT = SoundSetting(eq_db=(-5.0, -3.0, 1.5, 0.0, 1.0, 1.5, 5.0))


def _presets() -> dict[str, SoundSetting]:
    presets = {
        "maestro-hall": DEFAULT,
        "dry": SoundSetting(preset="dry", room=RoomSetting(kind="none")),
    }
    for year in MAESTRO_YEARS:
        name = f"maestro-{year}"
        presets[name] = DEFAULT.model_copy(update={"preset": name, "room": RoomSetting(year=year)})
    return presets


PRESETS: dict[str, SoundSetting] = _presets()


def _rounded(value: Any) -> Any:
    """The JSON value with every float rounded to 3 decimals (and -0.0 made 0.0)."""
    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        return round(value, 3) + 0.0
    if isinstance(value, dict):
        return {key: _rounded(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_rounded(item) for item in value]
    return value


def canonical_json(setting: SoundSetting) -> str:
    """The setting as JSON in one fixed form: sorted keys, no spaces, floats to 3 decimals."""
    data = _rounded(setting.model_dump(mode="json"))
    return json.dumps(data, sort_keys=True, separators=(",", ":"))


def setting_hash(setting: SoundSetting) -> str:
    """The first 16 hex characters of the SHA-256 of the canonical JSON."""
    return hashlib.sha256(canonical_json(setting).encode("utf-8")).hexdigest()[:16]
