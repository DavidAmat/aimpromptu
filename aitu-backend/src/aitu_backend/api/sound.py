"""``/sound``: the piano sound setting of the user and the excerpts the Settings page plays (implementation 10, Phase 2).

The setting travels in its own names (snake_case, the model of :mod:`aitu_backend.sound.setting`). An excerpt is audio made with
a setting that need not be saved: ``ours.wav?s=<setting>`` takes the setting as the base64url of its canonical JSON, so the same
setting is the same address and the browser keeps the answer for good; without ``s`` it plays the setting in force.
"""

from __future__ import annotations

import base64
import binascii
import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ValidationError

from aitu_backend.db.users import current_user_id
from aitu_backend.sound import assets, engine, excerpts, setting, store

router = APIRouter(prefix="/sound", tags=["sound"])

IMMUTABLE = {"Cache-Control": "private, max-age=31536000, immutable"}
NO_CACHE = {"Cache-Control": "private, no-cache"}


class SettingOut(BaseModel):
    """A setting and where it comes from: ``mine``, ``master`` (the app's default) or ``default`` (the code's)."""

    setting: setting.SoundSetting
    source: str


class SettingState(SettingOut):
    default: setting.SoundSetting
    presets: dict[str, setting.SoundSetting]


class ReferenceItem(BaseModel):
    id: str
    work: str
    year: int
    seconds: float
    texture: str


class ChopinItem(BaseModel):
    id: str
    title: str
    genre: str
    seconds: float


class ExcerptsOut(BaseModel):
    reference: list[ReferenceItem]
    chopin: list[ChopinItem]


def _state() -> SettingState:
    user = current_user_id()
    chosen, source = store.setting_for(user)
    return SettingState(
        setting=chosen,
        source=source,
        default=store.default_for(user),
        presets=dict(setting.PRESETS),
    )


@router.get("/setting", response_model=SettingState)
def get_setting() -> SettingState:
    """The setting in force for the user, where it comes from, what **Back to default** gives, and the presets."""
    return _state()


@router.put("/setting", response_model=SettingOut)
def put_setting(body: setting.SoundSetting) -> SettingOut:
    """Save the body as the user's own setting (422 when it is not a valid setting)."""
    store.save(current_user_id(), body)
    return SettingOut(setting=body, source="mine")


@router.delete("/setting", response_model=SettingOut)
def delete_setting() -> SettingOut:
    """Forget the user's own setting; the answer is the setting now in force (the master user's, or the default)."""
    user = current_user_id()
    store.reset(user)
    chosen, source = store.setting_for(user)
    return SettingOut(setting=chosen, source=source)


@router.get("/excerpts", response_model=ExcerptsOut)
def list_excerpts() -> ExcerptsOut:
    """The two lists: the reference pairs (a real fragment and the same one played by the piano) and the Chopin excerpts."""
    return ExcerptsOut(
        reference=[
            ReferenceItem(id=r.id, work=r.work, year=r.year, seconds=r.seconds, texture=r.texture)
            for r in excerpts.references()
        ],
        chopin=[
            ChopinItem(id=c.id, title=c.title, genre=c.genre, seconds=c.seconds)
            for c in excerpts.chopin()
        ],
    )


def decode_setting(text: str) -> setting.SoundSetting:
    """The setting of the ``s`` parameter (base64url of its JSON, padding optional). Raises ``ValueError``."""
    try:
        raw = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
        data: Any = json.loads(raw.decode("utf-8"))
        return setting.SoundSetting.model_validate(data)
    except (binascii.Error, UnicodeDecodeError, ValueError, ValidationError) as exc:
        raise ValueError(f"The setting in s is not a valid sound setting: {exc}") from exc


def _ours(excerpt_id: str, chosen: setting.SoundSetting) -> Path:
    try:
        return excerpts.ours_file(excerpt_id, chosen)
    except excerpts.Missing as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (engine.EngineError, assets.SoundAssetsError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/excerpts/{excerpt_id}/ours.wav")
def excerpt_ours(excerpt_id: str, s: str | None = None) -> FileResponse:
    """The excerpt played with the setting of ``s``, or with the setting in force when ``s`` is absent. It is made now when
    it is not cached (an excerpt is short)."""
    if s is not None:
        try:
            chosen = decode_setting(s)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        headers = IMMUTABLE
    else:
        chosen = store.setting_for_current_user()
        headers = NO_CACHE
    return FileResponse(_ours(excerpt_id, chosen), media_type="audio/wav", headers=headers)


@router.get("/excerpts/{excerpt_id}/real.wav")
def excerpt_real(excerpt_id: str) -> FileResponse:
    """The real fragment of a reference pair (404 for a Chopin excerpt, which has none)."""
    try:
        path = excerpts.real_file(excerpt_id)
    except excerpts.Missing as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(path, media_type="audio/wav", headers=NO_CACHE)
