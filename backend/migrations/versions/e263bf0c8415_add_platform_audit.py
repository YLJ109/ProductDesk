"""记录平台管理操作，不存储密码或租户正文。"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "e263bf0c8415"
down_revision = "d152ae9b7304"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """审计身份保留 UUID 快照，不随账号删除级联消失。"""
    op.create_table(
        "platform_audit_logs",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("actor_id", sa.UUID(), nullable=True),
        sa.Column("target_user_id", sa.UUID(), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("changes", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_platform_audit_logs_created_at", "platform_audit_logs", ["created_at"])


def downgrade() -> None:
    """回退会丢失审计历史，实际环境须先备份。"""
    op.drop_index("ix_platform_audit_logs_created_at", table_name="platform_audit_logs")
    op.drop_table("platform_audit_logs")
