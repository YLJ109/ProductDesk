"""版本化平台模型连接配置，密钥只保存密文。"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "a485d12ea637"
down_revision = "f374c01d9526"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "platform_model_configuration",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("configuration", postgresql.JSONB(), nullable=False),
        sa.Column("cloud_secret", sa.Text(), nullable=True),
        sa.Column("local_secret", sa.Text(), nullable=True),
        sa.Column("updated_by", sa.UUID(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("id = 1", name="ck_model_configuration_singleton"),
    )


def downgrade():
    op.drop_table("platform_model_configuration")
