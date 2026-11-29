"""add document chunk artifacts

Revision ID: 93e3519997f5
Revises: 51b9f4d939e5
Create Date: 2026-11-29 12:45:09.629621

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "93e3519997f5"
down_revision: Union[str, Sequence[str], None] = "51b9f4d939e5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """新增切分产物关联，已有版本保持为空。"""
    op.add_column("document_versions", sa.Column("chunked_object_key", sa.String(length=500), nullable=True))
    op.add_column("document_versions", sa.Column("chunking_profile", sa.String(length=200), nullable=True))


def downgrade() -> None:
    """移除切分关联字段，不删除磁盘文件。"""
    op.drop_column("document_versions", "chunking_profile")
    op.drop_column("document_versions", "chunked_object_key")
