"""对象生命周期与工单管理字段。"""

import sqlalchemy as sa
from alembic import op

revision = "e481a6c902df"
down_revision = "483a922b7f4e"
branch_labels = None
depends_on = None


def upgrade():
    """新增可空字段与工单版本，不删除已有记录。"""
    for table in ("workspaces", "knowledge_bases", "conversations"):
        op.add_column(table, sa.Column("deleted_at", sa.DateTime(timezone=True)))
    op.add_column("documents", sa.Column("display_name", sa.String(255)))
    op.add_column("invitations", sa.Column("revoked_at", sa.DateTime(timezone=True)))
    op.add_column("tickets", sa.Column("assigned_to", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT")))
    op.add_column("tickets", sa.Column("version", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("tickets", sa.Column("resolution_note", sa.Text()))
    op.create_table(
        "ticket_activities",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("ticket_id", sa.Uuid(), sa.ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_ticket_activities_ticket_id", "ticket_activities", ["ticket_id"])


def downgrade():
    """回退会丢失新管理字段，部署前评估数据影响。"""
    op.drop_table("ticket_activities")
    for column in ("resolution_note", "version", "assigned_to"):
        op.drop_column("tickets", column)
    op.drop_column("invitations", "revoked_at")
    op.drop_column("documents", "display_name")
    for table in ("conversations", "knowledge_bases", "workspaces"):
        op.drop_column(table, "deleted_at")
