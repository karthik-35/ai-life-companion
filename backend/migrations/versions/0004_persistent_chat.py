"""Persistent conversations, fenced idempotent turns, and completed messages.

Revision ID: 0004_persistent_chat
Revises: 0003_auth_and_user_isolation
"""

import sqlalchemy as sa
from alembic import op

revision = "0004_persistent_chat"
down_revision = "0003_auth_and_user_isolation"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversations")),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            ondelete="CASCADE",
            name=op.f("fk_conversations_owner_id_users"),
        ),
        sa.CheckConstraint("length(trim(title)) > 0", name=op.f("ck_conversations_nonempty_title")),
    )
    op.create_index(
        "ix_conversations_owner_updated", "conversations", ["owner_id", "updated_at", "id"]
    )
    op.create_table(
        "chat_turns",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("input_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("attempt_id", sa.Uuid(), nullable=False),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_turns")),
        sa.UniqueConstraint(
            "conversation_id", "request_id", name=op.f("uq_chat_turns_conversation_id")
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            ondelete="CASCADE",
            name=op.f("fk_chat_turns_conversation_id_conversations"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'completed', 'failed')", name=op.f("ck_chat_turns_valid_status")
        ),
    )
    op.create_index(
        "ix_chat_turns_conversation_created", "chat_turns", ["conversation_id", "created_at", "id"]
    )
    op.create_table(
        "messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("turn_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(12), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_messages")),
        sa.UniqueConstraint("turn_id", "role", name=op.f("uq_messages_turn_id")),
        sa.ForeignKeyConstraint(
            ["turn_id"],
            ["chat_turns.id"],
            ondelete="CASCADE",
            name=op.f("fk_messages_turn_id_chat_turns"),
        ),
        sa.CheckConstraint("role IN ('user', 'assistant')", name=op.f("ck_messages_valid_role")),
        sa.CheckConstraint(
            "length(content) > 0 AND length(content) <= 64000",
            name=op.f("ck_messages_content_size"),
        ),
    )
    op.create_index("ix_messages_turn_id", "messages", ["turn_id"])


def downgrade():
    op.drop_table("messages")
    op.drop_table("chat_turns")
    op.drop_table("conversations")
