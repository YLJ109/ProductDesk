"""Persist turn document scope and ticket soft deletion."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "b92c840e713a"
down_revision = "a731d829bc40"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("conversation_messages", sa.Column("document_ids", postgresql.JSONB(), nullable=True))
    op.add_column("tickets", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_column("tickets", "deleted_at")
    op.drop_column("conversation_messages", "document_ids")
