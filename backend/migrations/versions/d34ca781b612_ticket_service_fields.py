"""工单最小售后信息；不存客户联系方式，不自动外发或升级。"""

import sqlalchemy as sa
from alembic import op

revision = "d34ca781b612"
down_revision = "b596e23fb748"
branch_labels = None
depends_on = None


def upgrade():
    """为现有工单增加兼容默认值与可选字段。"""
    op.add_column("tickets", sa.Column("customer_reference", sa.String(100), nullable=True))
    op.add_column("tickets", sa.Column("priority", sa.String(20), server_default="normal", nullable=False))
    op.add_column("tickets", sa.Column("due_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint("ck_tickets_priority", "tickets", "priority IN ('low', 'normal', 'high', 'urgent')")


def downgrade():
    """回退会移除新增信息，生产回退须先导出。"""
    op.drop_constraint("ck_tickets_priority", "tickets", type_="check")
    for field in ("due_at", "priority", "customer_reference"):
        op.drop_column("tickets", field)
