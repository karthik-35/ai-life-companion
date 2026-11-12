"""Enable the PostgreSQL vector extension as foundation infrastructure.

Revision ID: 0002_enable_pgvector
Revises: 0001_system_metadata
"""

from alembic import op

revision = "0002_enable_pgvector"
down_revision = "0001_system_metadata"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")


def downgrade() -> None:
    # Extensions are database-wide capabilities shared across schemas. Retain the
    # extension on rollback; dropping it could remove another application's data.
    pass
