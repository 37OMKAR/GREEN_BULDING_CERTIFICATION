"""Conditional credits and alternative compliance paths.

Revision ID: 0025
Revises: 0024
"""
from alembic import op
import sqlalchemy as sa

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("credits") as b:
        b.add_column(sa.Column("condition", sa.JSON(), nullable=True)); b.add_column(sa.Column("paths", sa.JSON(), nullable=True))
    with op.batch_alter_table("assessments") as b:
        b.add_column(sa.Column("path", sa.String(), nullable=True))


def downgrade():
    with op.batch_alter_table("assessments") as b: b.drop_column("path")
    with op.batch_alter_table("credits") as b:
        b.drop_column("paths"); b.drop_column("condition")
