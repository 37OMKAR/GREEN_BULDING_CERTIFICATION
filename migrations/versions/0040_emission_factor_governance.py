"""Emission-factor registry governance: lifecycle, source URL, validity, scope, approval.

Revision ID: 0040
Revises: 0039
"""
from alembic import op
import sqlalchemy as sa

revision = "0040"
down_revision = "0039"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("emission_factors") as b:
        b.add_column(sa.Column("status", sa.String(), nullable=True, server_default="approved"))
        for n, ty in (("source_url", sa.String()), ("valid_from", sa.String()), ("valid_to", sa.String()), ("scope", sa.Integer()), ("approved_by", sa.String()),
                      ("approved_at", sa.DateTime()), ("supersedes_id", sa.Integer()), ("notes", sa.Text())):
            b.add_column(sa.Column(n, ty, nullable=True))


def downgrade():
    with op.batch_alter_table("emission_factors") as b:
        for n in ("notes", "supersedes_id", "approved_at", "approved_by", "scope", "valid_to", "valid_from", "source_url", "status"): b.drop_column(n)
