"""会话可选产品范围，旧会话保持不限定。"""

import sqlalchemy as sa
from alembic import op

revision = "f193c21a70be"
down_revision = "e481a6c902df"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("conversations", sa.Column("product_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_conversations_product", "conversations", "products", ["product_id"], ["id"], ondelete="RESTRICT"
    )


def downgrade():
    op.drop_constraint("fk_conversations_product", "conversations", type_="foreignkey")
    op.drop_column("conversations", "product_id")
