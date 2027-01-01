"""code folder: chats.folder, messages.steps, messages.changes

Revision ID: 0002
Revises: 0001
Create Date: 2027-01-01
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONType = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column("chats", sa.Column("folder", sa.String(length=500), nullable=True))
    op.add_column("messages", sa.Column("steps", JSONType, nullable=True))
    op.add_column("messages", sa.Column("changes", JSONType, nullable=True))


def downgrade() -> None:
    op.drop_column("messages", "changes")
    op.drop_column("messages", "steps")
    op.drop_column("chats", "folder")
