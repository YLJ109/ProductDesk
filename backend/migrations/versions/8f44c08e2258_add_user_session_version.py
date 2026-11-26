"""add user session version

Revision ID: 8f44c08e2258
Revises: d874bc41fe74
Create Date: 2026-11-26 23:47:49.547763

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '8f44c08e2258'
down_revision: Union[str, Sequence[str], None] = 'd874bc41fe74'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 第一步：给 users 表增加 session_version 字段。
    op.add_column(
        "users",
        sa.Column(
            "session_version",
            sa.Integer(),
            server_default="1",
            nullable=False,
        ),
    )

    # 【新增位置】添加字段之后，再创建依赖这个字段的约束。
    op.create_check_constraint(
        "ck_users_session_version",
        "users",
        "session_version >= 1",
    )



def downgrade() -> None:
    # 【新增位置】删除字段之前，先删除依赖它的约束。
    op.drop_constraint(
        "ck_users_session_version",
        "users",
        type_="check",
    )

    # 第二步：删除 session_version 字段。
    op.drop_column("users", "session_version")
