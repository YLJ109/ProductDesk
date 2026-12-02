"""保存消息执行步骤与耗时。"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c04e73b98a12"
down_revision = "b92c840e713a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """旧消息使用空记录，不补造执行耗时。"""
    op.add_column(
        "conversation_messages",
        sa.Column("execution_trace", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
    )


def downgrade() -> None:
    """回退会删除执行摘要字段。"""
    op.drop_column("conversation_messages", "execution_trace")
