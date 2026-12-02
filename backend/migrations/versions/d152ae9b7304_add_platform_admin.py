"""增加独立的平台管理身份，旧账号默认无权限。"""

import sqlalchemy as sa
from alembic import op

revision = "d152ae9b7304"
down_revision = "c04e73b98a12"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """不根据邮箱或空间角色自动提升权限。"""
    op.add_column("users", sa.Column("is_platform_admin", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    """回退将丢弃平台身份标记。"""
    op.drop_column("users", "is_platform_admin")
