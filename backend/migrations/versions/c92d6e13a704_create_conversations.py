"""创建对话与消息表。"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c92d6e13a704"
down_revision = "b81a4c72d936"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 先创建对话表，再创建引用它的消息表。
    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("knowledge_base_id", sa.Uuid(), nullable=False),
        sa.Column("mode", sa.String(20), nullable=False),
        sa.Column("title", sa.String(100), server_default="新对话", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["knowledge_base_id"], ["knowledge_bases.id"], ondelete="RESTRICT"),
        sa.CheckConstraint("mode IN ('knowledge', 'agent')", name="ck_conversations_mode"),
    )
    op.create_index("ix_conversations_owner_mode_updated", "conversations", ["created_by", "mode", "updated_at"])
    for column in ("workspace_id", "knowledge_base_id"):
        op.create_index(f"ix_conversations_{column}", "conversations", [column])

    op.create_table(
        "conversation_messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("content", sa.Text(), server_default="", nullable=False),
        sa.Column("status", sa.String(20), server_default="completed", nullable=False),
        sa.Column("sources", postgresql.JSONB(), server_default="[]", nullable=False),
        sa.Column("ticket_draft_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["ticket_draft_id"], ["ticket_drafts.id"], ondelete="RESTRICT"),
        sa.CheckConstraint("role IN ('user', 'assistant')", name="ck_conversation_messages_role"),
        sa.CheckConstraint(
            "status IN ('generating', 'completed', 'stopped', 'failed')", name="ck_conversation_messages_status"
        ),
        sa.CheckConstraint("position >= 1", name="ck_conversation_messages_position"),
        sa.UniqueConstraint("conversation_id", "position", name="uq_conversation_messages_position"),
        sa.UniqueConstraint("conversation_id", "request_id", "role", name="uq_conversation_messages_request_role"),
    )
    op.create_index("ix_conversation_messages_ticket_draft_id", "conversation_messages", ["ticket_draft_id"])


def downgrade() -> None:
    # 降级会删除这两张表中的记录，不用于日常验证。
    op.drop_table("conversation_messages")
    op.drop_table("conversations")
