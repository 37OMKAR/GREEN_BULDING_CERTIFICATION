"""Data retention policies and legal holds.

Revision ID: 0022
Revises: 0021
"""
from alembic import op
import sqlalchemy as sa

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("retention_policies", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("key", sa.String()), sa.Column("days", sa.Integer()),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default="0"), sa.Column("updated", sa.DateTime()), sa.Column("updated_by", sa.String()), sa.UniqueConstraint("key"))
    op.create_table("legal_holds", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("org_id", sa.Integer(), sa.ForeignKey("orgs.id", name="fk_legal_holds_org_id_orgs")),
        sa.Column("reason", sa.String()), sa.Column("placed_by", sa.String()), sa.Column("created", sa.DateTime()), sa.Column("released_at", sa.DateTime(), nullable=True), sa.Column("released_by", sa.String(), nullable=True))
    op.create_index("ix_legal_holds_org_id", "legal_holds", ["org_id"])
    if op.get_bind().dialect.name != "postgresql": return
    for t in ("retention_policies", "legal_holds"):
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY {t}_all ON {t} FOR ALL USING (app_role() IN ('system','admin')) WITH CHECK (app_role() IN ('system','admin'))")


def downgrade():
    op.drop_table("legal_holds"); op.drop_table("retention_policies")
