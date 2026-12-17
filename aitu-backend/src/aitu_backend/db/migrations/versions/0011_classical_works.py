"""The classical music section (implementation 09, Phase 6, plan section 9).

``classical_works``: one row per project that is a work read from a sheet-music PDF: composer, genre (each with where it
came from), opus, number, key, catalogue number, the printed fields and the movements of the skeleton, the PDF it was
read from and where it sits in it, a review mark, and the fields the user changed. The title is not a column: it is the
project's title. The tree composer -> genre is worked out from the rows.

Only a table is added, so nothing already stored changes. Deleting the user or the project deletes the row.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-16 12:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "classical_works",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("composer", sa.String(200), nullable=False),
        sa.Column("composer_source", sa.String(16), nullable=False),
        sa.Column("genre", sa.String(200), nullable=False),
        sa.Column("genre_source", sa.String(16), nullable=False),
        sa.Column("opus", sa.String(100), nullable=True),
        sa.Column("number", sa.String(100), nullable=True),
        sa.Column("musical_key", sa.String(100), nullable=True),
        sa.Column("catalogue", sa.String(100), nullable=True),
        sa.Column("printed", sa.JSON(), nullable=False),
        sa.Column("movements", sa.JSON(), nullable=False),
        sa.Column("source_pdf", sa.String(500), nullable=False),
        sa.Column("source_sha1", sa.String(40), nullable=True),
        sa.Column("first_page", sa.Integer(), nullable=False),
        sa.Column("first_linea", sa.Integer(), nullable=False),
        sa.Column("last_page", sa.Integer(), nullable=False),
        sa.Column("last_linea", sa.Integer(), nullable=False),
        sa.Column("review", sa.Boolean(), nullable=False),
        sa.Column("edited", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id"),
    )
    op.create_index("ix_classical_works_owner_id", "classical_works", ["owner_id"])


def downgrade() -> None:
    op.drop_index("ix_classical_works_owner_id", table_name="classical_works")
    op.drop_table("classical_works")
