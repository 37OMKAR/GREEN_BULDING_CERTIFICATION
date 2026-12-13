"""Organisation registration profile and verification status.

Revision ID: 0038
Revises: 0037
"""
from alembic import op
import sqlalchemy as sa

revision = "0038"
down_revision = "0037"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("orgs") as b:
        b.add_column(sa.Column("profile", sa.JSON(), nullable=True))
        b.add_column(sa.Column("verification_status", sa.String(), nullable=False, server_default="unverified"))
        b.add_column(sa.Column("verified_by", sa.String(), nullable=True))
        b.add_column(sa.Column("verified_at", sa.DateTime(), nullable=True))


def downgrade():
    with op.batch_alter_table("orgs") as b:
        b.drop_column("verified_at"); b.drop_column("verified_by"); b.drop_column("verification_status"); b.drop_column("profile")
