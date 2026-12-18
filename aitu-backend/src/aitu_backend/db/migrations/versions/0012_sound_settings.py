"""The piano sound setting of a user (implementation 10, Phase 2, plan section 3).

``sound_settings``: one row per user that saved a setting, with the setting as JSON (the model of ``aitu_backend.sound.setting``,
checked when it is read, so a row of an older version is ignored, never an error) and the time it was saved. A user with no row
plays with the master user's row, and with none either, with the default of the code.

Only a table is added, so nothing already stored changes. Deleting the user deletes the row.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-18 12:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sound_settings",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("setting", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )


def downgrade() -> None:
    op.drop_table("sound_settings")
