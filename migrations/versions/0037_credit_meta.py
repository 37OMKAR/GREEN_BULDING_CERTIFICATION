"""Credit metadata (objective, evidence requirements, references, dependencies).

Revision ID: 0037
Revises: 0036
"""
from alembic import op
import sqlalchemy as sa

revision = "0037"
down_revision = "0036"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("credits") as b: b.add_column(sa.Column("meta", sa.JSON(), nullable=True))


def downgrade():
    with op.batch_alter_table("credits") as b: b.drop_column("meta")
