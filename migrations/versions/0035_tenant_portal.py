"""Tenant portal: public per-building page and occupant requests.

Revision ID: 0035
Revises: 0034
"""
from alembic import op
import sqlalchemy as sa

revision = "0035"
down_revision = "0034"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("tenant_portals", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("building_id", sa.Integer(), sa.ForeignKey("buildings.id", name="fk_tenant_portals_building_id_buildings"), nullable=False), sa.Column("token", sa.String()),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default="1"), sa.Column("welcome", sa.Text(), nullable=True),
        sa.Column("show_performance", sa.Boolean(), nullable=False, server_default="0"), sa.Column("created_by", sa.String()), sa.Column("created", sa.DateTime()))
    op.create_index("ix_tenant_portals_building_id", "tenant_portals", ["building_id"], unique=True); op.create_index("ix_tenant_portals_token", "tenant_portals", ["token"], unique=True)
    op.create_table("tenant_requests", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("building_id", sa.Integer(), sa.ForeignKey("buildings.id", name="fk_tenant_requests_building_id_buildings"), nullable=False), sa.Column("category", sa.String()),
        sa.Column("zone", sa.String(), nullable=True), sa.Column("message", sa.Text()), sa.Column("contact", sa.String(), nullable=True), sa.Column("status", sa.String()),
        sa.Column("note", sa.Text(), nullable=True), sa.Column("handled_by", sa.String(), nullable=True), sa.Column("client", sa.String(), nullable=True),
        sa.Column("created", sa.DateTime()), sa.Column("updated", sa.DateTime(), nullable=True))
    op.create_index("ix_tenant_requests_building_id", "tenant_requests", ["building_id"]); op.create_index("ix_tenant_requests_client", "tenant_requests", ["client"])
    if op.get_bind().dialect.name != "postgresql": return
    STAFF = "app_role() IN ('admin','authority','assessor','reviewer')"; SYSTEM = "app_role() = 'system'"
    for t in ("tenant_portals", "tenant_requests"):
        cond = f"EXISTS (SELECT 1 FROM buildings p WHERE p.id = {t}.building_id)"
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        sel = f"{SYSTEM} OR {STAFF} OR (app_role() IN ('owner','consultant') AND {cond})"; wr = f"{SYSTEM} OR app_role() = 'admin' OR (app_role() IN ('owner','consultant') AND {cond})"
        op.execute(f"CREATE POLICY {t}_select ON {t} FOR SELECT USING ({sel})"); op.execute(f"CREATE POLICY {t}_insert ON {t} FOR INSERT WITH CHECK ({wr})")
        op.execute(f"CREATE POLICY {t}_update ON {t} FOR UPDATE USING ({wr}) WITH CHECK ({wr})"); op.execute(f"CREATE POLICY {t}_delete ON {t} FOR DELETE USING ({wr})")


def downgrade():
    op.drop_table("tenant_requests"); op.drop_table("tenant_portals")
