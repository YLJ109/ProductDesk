"""add workspace reference to products

Revision ID: 5f4781f58ec3
Revises: 88d5837ed4a4
Create Date: 2026-11-27 16:59:15.899053

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5f4781f58ec3"
down_revision: Union[str, Sequence[str], None] = "88d5837ed4a4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 添加所属空间字段；旧产品暂时允许没有归属。
    op.add_column("products", sa.Column("workspace_id", sa.Uuid(), nullable=True))

    # 为按空间查询产品建立索引。
    op.create_index("ix_products_workspace_id", "products", ["workspace_id"], unique=False)

    # 创建具名外键：产品引用的空间必须存在。
    op.create_foreign_key(
        "fk_products_workspace_id", "products", "workspaces", ["workspace_id"], ["id"], ondelete="RESTRICT"
    )


def downgrade() -> None:
    # 撤销时，先删除外键和索引，再删除字段。
    op.drop_constraint("fk_products_workspace_id", "products", type_="foreignkey")
    op.drop_index("ix_products_workspace_id", table_name="products")
    op.drop_column("products", "workspace_id")
