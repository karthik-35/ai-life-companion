"""Create deployment metadata; no user-domain tables.

Revision ID: 0001_system_metadata
Revises:
"""

import sqlalchemy as sa
from alembic import op

revision = "0001_system_metadata"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    metadata = op.create_table(
        "system_metadata",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("value", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("key", name="pk_system_metadata"),
    )
    op.bulk_insert(metadata, [{"key": "application", "value": "ai-life-companion"}])


def downgrade() -> None:
    op.drop_table("system_metadata")
