"""Persist normalized user avatars."""

import sqlalchemy as sa
from alembic import op

revision = "a731d829bc40"
down_revision = "f193c21a70be"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("avatar_url", sa.Text(), nullable=True))


def downgrade():
    op.drop_column("users", "avatar_url")
