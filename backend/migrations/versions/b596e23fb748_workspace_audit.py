"""空间成员操作审计。"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "b596e23fb748"
down_revision = "a485d12ea637"
branch_labels = None
depends_on = None


def upgrade():
    """新增审计表，不改变现有业务数据。"""
    op.create_table(
        "workspace_audit_logs",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("actor_id", sa.UUID(), nullable=False),
        sa.Column("target_id", sa.UUID(), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("changes", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_workspace_audit_scope_time", "workspace_audit_logs", ["workspace_id", "created_at", "id"])


def downgrade():
    """仅供已确认数据备份的回退使用。"""
    op.drop_index("ix_workspace_audit_scope_time", table_name="workspace_audit_logs")
    op.drop_table("workspace_audit_logs")
