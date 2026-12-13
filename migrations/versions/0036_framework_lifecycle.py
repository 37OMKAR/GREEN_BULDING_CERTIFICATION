"""Framework lifecycle, provenance, validation record and scoring rules on framework versions.

Revision ID: 0036
Revises: 0035
"""
from alembic import op
import sqlalchemy as sa

revision = "0036"
down_revision = "0035"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("framework_versions") as b:
        b.add_column(sa.Column("lifecycle", sa.String(), nullable=False, server_default="validated"))
        b.add_column(sa.Column("provenance", sa.JSON(), nullable=True))
        b.add_column(sa.Column("validation", sa.JSON(), nullable=True))
        b.add_column(sa.Column("rules", sa.JSON(), nullable=True))


def downgrade():
    with op.batch_alter_table("framework_versions") as b:
        b.drop_column("rules"); b.drop_column("validation"); b.drop_column("provenance"); b.drop_column("lifecycle")
