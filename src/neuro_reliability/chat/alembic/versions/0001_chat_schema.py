"""Схема хранилища диалогов.

Уникальность операции — пара (chat_id, client_operation_id).
Ревизия карточки уникальна в паре (chat_id, revision).

Revision ID: 0001_chat_schema
Revises:
Create Date: 2026-12-10
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_chat_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Создать таблицы чатов, сообщений, карточек и задач."""
    op.create_table(
        "chats",
        sa.Column("chat_id", sa.Text(), nullable=False),
        sa.Column("owner_user_id", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.Column("deleted_at", sa.Text(), nullable=True),
        sa.Column("selection_mode", sa.Text(), nullable=False),
        sa.Column("selection_revision", sa.Integer(), nullable=False),
        sa.Column(
            "selection_document_ids",
            sa.Text(),
            nullable=False,
        ),
        sa.Column("selection_updated_at", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("chat_id"),
    )
    op.create_table(
        "messages",
        sa.Column("message_id", sa.Text(), nullable=False),
        sa.Column("chat_id", sa.Text(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("thread", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("message_text", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("client_operation_id", sa.Text(), nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("reply_to", sa.Text(), nullable=True),
        sa.Column("boundary_message_id", sa.Text(), nullable=True),
        sa.Column("message_refs", sa.Text(), nullable=False),
        sa.Column("query_scope", sa.Text(), nullable=True),
        sa.Column("answer_id", sa.Text(), nullable=True),
        sa.Column("answer_payload", sa.Text(), nullable=True),
        sa.Column("query_request", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["chat_id"], ["chats.chat_id"]),
        sa.PrimaryKeyConstraint("message_id"),
    )
    op.create_index(
        "ix_messages_chat_seq",
        "messages",
        ["chat_id", "seq"],
    )
    op.create_table(
        "operations",
        sa.Column("chat_id", sa.Text(), nullable=False),
        sa.Column("client_operation_id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("result_json", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["chat_id"], ["chats.chat_id"]),
        sa.PrimaryKeyConstraint("chat_id", "client_operation_id"),
    )
    op.create_table(
        "chat_creates",
        sa.Column("owner_user_id", sa.Text(), nullable=False),
        sa.Column("client_operation_id", sa.Text(), nullable=False),
        sa.Column("chat_id", sa.Text(), nullable=False),
        sa.Column("result_json", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["chat_id"], ["chats.chat_id"]),
        sa.PrimaryKeyConstraint(
            "owner_user_id",
            "client_operation_id",
        ),
    )
    op.create_table(
        "view_state",
        sa.Column("chat_id", sa.Text(), nullable=False),
        sa.Column("anchor_message_id", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["chat_id"], ["chats.chat_id"]),
        sa.PrimaryKeyConstraint("chat_id"),
    )
    op.create_table(
        "summaries",
        sa.Column("summary_id", sa.Text(), nullable=False),
        sa.Column("chat_id", sa.Text(), nullable=False),
        sa.Column("message_id", sa.Text(), nullable=False),
        sa.Column("boundary_message_id", sa.Text(), nullable=False),
        sa.Column("summary_text", sa.Text(), nullable=False),
        sa.Column("citation_ids", sa.Text(), nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["chat_id"], ["chats.chat_id"]),
        sa.PrimaryKeyConstraint("summary_id"),
    )
    op.create_table(
        "context_cards",
        sa.Column("chat_id", sa.Text(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("boundary_message_id", sa.Text(), nullable=False),
        sa.Column("card_json", sa.Text(), nullable=False),
        sa.Column("extractor_version", sa.Text(), nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["chat_id"], ["chats.chat_id"]),
        sa.PrimaryKeyConstraint("chat_id", "revision"),
    )
    op.create_table(
        "background_jobs",
        sa.Column("job_id", sa.Text(), nullable=False),
        sa.Column("job_type", sa.Text(), nullable=False),
        sa.Column("chat_id", sa.Text(), nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["chat_id"], ["chats.chat_id"]),
        sa.PrimaryKeyConstraint("job_id"),
        sa.UniqueConstraint(
            "chat_id",
            "idempotency_key",
            name="uq_background_jobs_key",
        ),
    )


def downgrade() -> None:
    """Удалить прикладные таблицы диалога."""
    op.drop_table("background_jobs")
    op.drop_table("context_cards")
    op.drop_table("summaries")
    op.drop_table("view_state")
    op.drop_table("chat_creates")
    op.drop_table("operations")
    op.drop_index("ix_messages_chat_seq", table_name="messages")
    op.drop_table("messages")
    op.drop_table("chats")
