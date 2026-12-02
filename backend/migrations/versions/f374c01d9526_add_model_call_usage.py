"""保存模型调用元信息，不记录提示词与回答。"""

import sqlalchemy as sa
from alembic import op

revision = "f374c01d9526"
down_revision = "e263bf0c8415"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """未知 token 保留 NULL，不给历史消息回填虚构记录。"""
    op.create_table(
        "model_call_usage",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column(
            "message_id", sa.UUID(), sa.ForeignKey("conversation_messages.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("workspace_id", sa.UUID(), sa.ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("provider", sa.String(40), nullable=False),
        sa.Column("model", sa.String(200), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("duration_ms", sa.BigInteger(), nullable=False),
        sa.Column("input_tokens", sa.BigInteger(), nullable=True),
        sa.Column("output_tokens", sa.BigInteger(), nullable=True),
        sa.Column("total_tokens", sa.BigInteger(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("message_id", "run_id", name="uq_model_call_usage_message_run"),
        sa.CheckConstraint("status IN ('completed', 'failed', 'stopped')", name="ck_model_call_usage_status"),
        sa.CheckConstraint("duration_ms >= 0", name="ck_model_call_usage_duration"),
        sa.CheckConstraint("input_tokens IS NULL OR input_tokens >= 0", name="ck_model_call_usage_input"),
        sa.CheckConstraint("output_tokens IS NULL OR output_tokens >= 0", name="ck_model_call_usage_output"),
        sa.CheckConstraint("total_tokens IS NULL OR total_tokens >= 0", name="ck_model_call_usage_total"),
    )
    op.create_index("ix_model_call_usage_workspace_created", "model_call_usage", ["workspace_id", "created_at"])


def downgrade() -> None:
    """回退会删除用量历史，实际环境执行前应备份。"""
    op.drop_index("ix_model_call_usage_workspace_created", table_name="model_call_usage")
    op.drop_table("model_call_usage")
