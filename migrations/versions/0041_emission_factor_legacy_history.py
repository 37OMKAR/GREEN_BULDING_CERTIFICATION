"""Emission factors: mark pre-governance rows as legacy (not verified), add history and creator.

Rows that existed before 0040 were given status 'approved' only by the column default; nobody approved them. They become 'legacy':
visible and traceable, historical calculations that used them are untouched, but they cannot be used in NEW calculations until an
administrator approves them with full provenance.

Revision ID: 0041
Revises: 0040
"""
from alembic import op
import sqlalchemy as sa

revision = "0041"
down_revision = "0040"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("UPDATE emission_factors SET status = 'legacy' WHERE approved_by IS NULL")
    with op.batch_alter_table("emission_factors") as b:
        b.add_column(sa.Column("history", sa.JSON(), nullable=True)); b.add_column(sa.Column("created_by", sa.String(), nullable=True))
        b.alter_column("status", existing_type=sa.String(), server_default="legacy", existing_nullable=True)


def downgrade():
    with op.batch_alter_table("emission_factors") as b:
        b.alter_column("status", existing_type=sa.String(), server_default="approved", existing_nullable=True)
        b.drop_column("created_by"); b.drop_column("history")
    op.execute("UPDATE emission_factors SET status = 'approved' WHERE status = 'legacy'")
