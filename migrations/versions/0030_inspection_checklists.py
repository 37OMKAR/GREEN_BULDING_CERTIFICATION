"""Inspection checklist results.

Revision ID: 0030
Revises: 0029
"""
from alembic import op
import sqlalchemy as sa

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("inspections") as b:
        b.add_column(sa.Column("kind", sa.String(), nullable=True)); b.add_column(sa.Column("checklist", sa.JSON(), nullable=True))


def downgrade():
    with op.batch_alter_table("inspections") as b:
        b.drop_column("checklist"); b.drop_column("kind")
