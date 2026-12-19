"""Which tempo a user plays a piece at, and where it is kept (implementation 10, Phase 3).

One row of ``piece_tempos`` per user and piece that the user saved a tempo for. The tempo in force for a piece is the first of:

1. the user's own row (``"mine"``);
2. the master user's row for that piece (``"master"``): the tempo its owner chose, the same one read of another user's data
   that the sound setting has (:mod:`.store`, written in ``context/07-database.md``);
3. none (``None``): the piece plays a preview of its first 10 seconds until a tempo is saved.
"""

from __future__ import annotations

from typing import Literal

from sqlalchemy import select

from aitu_backend.db import users
from aitu_backend.db.database import session
from aitu_backend.db.models import PieceTempoRow, utc_now
from aitu_backend.sound.segments import clean_tempo

__all__ = [
    "Source",
    "reset",
    "save",
    "saved_by_anyone",
    "tempo_for",
    "tempo_for_current_user",
]

#: Where the tempo in force comes from.
Source = Literal["mine", "master"]


def _own(user_id: int, part_id: str) -> float | None:
    with session() as db:
        row = db.get(PieceTempoRow, (user_id, part_id))
        return float(row.tempo) if row is not None else None


def tempo_for(user_id: int, part_id: str) -> tuple[float, Source] | None:
    """The tempo in force for a user and a piece, and where it comes from; ``None`` when there is none."""
    own = _own(user_id, part_id)
    if own is not None:
        return own, "mine"
    master = users.master_user_id()
    if user_id != master:
        shared = _own(master, part_id)
        if shared is not None:
            return shared, "master"
    return None


def tempo_for_current_user(part_id: str) -> tuple[float, Source] | None:
    """The tempo in force for the user of this request (or job), the master user outside one."""
    return tempo_for(users.current_user_id(), part_id)


def save(user_id: int, part_id: str, tempo: float) -> float:
    """Keep ``tempo`` (to three decimals; ``ValueError`` outside 0.25 to 4) as the user's own for the piece."""
    chosen = clean_tempo(tempo)
    with session() as db:
        row = db.get(PieceTempoRow, (user_id, part_id))
        if row is None:
            db.add(PieceTempoRow(user_id=user_id, part_id=part_id, tempo=chosen, updated_at=utc_now()))
        else:
            row.tempo = chosen
            row.updated_at = utc_now()
    return chosen


def reset(user_id: int, part_id: str) -> None:
    """Delete the user's own row: the piece plays at the master's tempo, or as a preview, again."""
    with session() as db:
        row = db.get(PieceTempoRow, (user_id, part_id))
        if row is not None:
            db.delete(row)


def saved_by_anyone(part_id: str) -> set[float]:
    """Every tempo saved for the piece by any user: their rendered segments are not pruned."""
    with session() as db:
        return {float(t) for t in db.scalars(select(PieceTempoRow.tempo).where(PieceTempoRow.part_id == part_id))}
