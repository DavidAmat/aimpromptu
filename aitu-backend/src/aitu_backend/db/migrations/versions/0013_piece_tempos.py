"""The tempo of a piece read from a PDF (implementation 10, Phase 3).

``piece_tempos``: one row per user and piece, with the tempo the user chose for it (1 is the score's own speed; the sound
of the piece is rendered at that tempo). A user with no row for a piece plays with the master user's row for it, and with
none either, the piece plays a preview of its first 10 seconds until a tempo is saved.

Only a table is added, so nothing already stored changes. Deleting the user or the piece deletes the row.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-19 12:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "piece_tempos",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("part_id", sa.String(length=36), nullable=False),
        sa.Column("tempo", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["part_id"], ["parts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "part_id"),
    )


def downgrade() -> None:
    op.drop_table("piece_tempos")
