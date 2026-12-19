"""Which sound setting a user plays with, and where it is kept (implementation 10, Phase 2).

One row of ``sound_settings`` per user that saved a setting. The setting in force is the first of:

1. the user's own row (``"mine"``);
2. the master user's row, the default of the app that its owner chose (``"master"``): the one read of another user's data,
   written in ``context/07-database.md``;
3. the default of the code, :data:`setting.DEFAULT` (``"default"``).

A row that no longer passes the model (it was saved by an older version) counts as none. The callers (the sound of a piece,
the opening of a work) ask :func:`setting_for_current_user`, which acts as the user of the request, or as the master user
outside one.
"""

from __future__ import annotations

from typing import Literal

from pydantic import ValidationError
from sqlalchemy import select

from aitu_backend.db import users
from aitu_backend.db.database import session
from aitu_backend.db.models import SoundSettingRow, utc_now
from aitu_backend.sound import setting

__all__ = [
    "Source",
    "default_for",
    "reset",
    "save",
    "setting_for",
    "setting_for_current_user",
    "source_for_current_user",
    "source_of",
]

#: Where the setting in force comes from.
Source = Literal["mine", "master", "default"]


def _own(user_id: int) -> setting.SoundSetting | None:
    """The setting saved by the user, ``None`` when there is none or it no longer passes the model."""
    with session() as db:
        row = db.get(SoundSettingRow, user_id)
        data = dict(row.setting) if row is not None else None
    if data is None:
        return None
    try:
        return setting.SoundSetting.model_validate(data)
    except ValidationError:
        return None


def setting_for(user_id: int) -> tuple[setting.SoundSetting, Source]:
    """The setting in force for a user and where it comes from."""
    own = _own(user_id)
    if own is not None:
        return own, "mine"
    master = users.master_user_id()
    if user_id != master:
        shared = _own(master)
        if shared is not None:
            return shared, "master"
    return setting.DEFAULT, "default"


def source_of(user_id: int) -> Source:
    return setting_for(user_id)[1]


def setting_for_current_user() -> setting.SoundSetting:
    """The sound setting of the user of this request (or job), the master user outside one."""
    return setting_for(users.current_user_id())[0]


def source_for_current_user() -> Source:
    """``"mine"``, ``"master"`` or ``"default"``: where :func:`setting_for_current_user` comes from."""
    return setting_for(users.current_user_id())[1]


def default_for(user_id: int) -> setting.SoundSetting:
    """What **Back to default** gives a user: the master user's setting for another user, else the default of the code."""
    master = users.master_user_id()
    if user_id != master:
        shared = _own(master)
        if shared is not None:
            return shared
    return setting.DEFAULT


def save(user_id: int, sound: setting.SoundSetting) -> None:
    """Keep ``sound`` as the user's own setting (replacing the one saved before)."""
    data = sound.model_dump(mode="json")
    with session() as db:
        row = db.scalar(select(SoundSettingRow).where(SoundSettingRow.user_id == user_id))
        if row is None:
            db.add(SoundSettingRow(user_id=user_id, setting=data, updated_at=utc_now()))
        else:
            row.setting = data
            row.updated_at = utc_now()


def reset(user_id: int) -> None:
    """Delete the user's own row: the user plays with the master's setting, or the default, again."""
    with session() as db:
        row = db.get(SoundSettingRow, user_id)
        if row is not None:
            db.delete(row)
