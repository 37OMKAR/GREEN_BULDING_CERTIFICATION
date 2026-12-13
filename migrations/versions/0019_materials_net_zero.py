"""Material / EPD catalogue, building bills of quantities, net-zero evaluation snapshots.

Revision ID: 0019
Revises: 0018
"""
from alembic import op
import sqlalchemy as sa

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("materials", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("org_id", sa.Integer(), sa.ForeignKey("orgs.id", name="fk_materials_org_id_orgs"), nullable=True),
        sa.Column("name", sa.String()), sa.Column("category", sa.String()), sa.Column("unit", sa.String()),
        sa.Column("gwp_a1_a3", sa.Float()), sa.Column("gwp_a4", sa.Float(), nullable=True), sa.Column("gwp_a5", sa.Float(), nullable=True), sa.Column("gwp_c1_c4", sa.Float(), nullable=True),
        sa.Column("supplier", sa.String(), nullable=True), sa.Column("source", sa.String()), sa.Column("epd_number", sa.String(), nullable=True),
        sa.Column("epd_programme", sa.String(), nullable=True), sa.Column("epd_valid_until", sa.String(), nullable=True),
        sa.Column("epd_verified", sa.Boolean(), nullable=False, server_default="0"), sa.Column("recycled_content_pct", sa.Float(), nullable=True),
        sa.Column("density_kg_m3", sa.Float(), nullable=True), sa.Column("region", sa.String(), nullable=True), sa.Column("status", sa.String()),
        sa.Column("created_by", sa.String()), sa.Column("created", sa.DateTime()))
    op.create_index("ix_materials_org_id", "materials", ["org_id"])
    op.create_table("building_materials", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("building_id", sa.Integer(), sa.ForeignKey("buildings.id", name="fk_building_materials_building_id_buildings")),
        sa.Column("material_id", sa.Integer(), sa.ForeignKey("materials.id", name="fk_building_materials_material_id_materials")), sa.Column("quantity", sa.Float()),
        sa.Column("element", sa.String(), nullable=True), sa.Column("supplier", sa.String(), nullable=True), sa.Column("invoice_ref", sa.String(), nullable=True),
        sa.Column("recycled_content_pct", sa.Float(), nullable=True), sa.Column("note", sa.String(), nullable=True), sa.Column("entered_by", sa.String()), sa.Column("created", sa.DateTime()))
    op.create_index("ix_building_materials_building_id", "building_materials", ["building_id"])
    op.create_table("net_zero_evals", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("building_id", sa.Integer(), sa.ForeignKey("buildings.id", name="fk_net_zero_evals_building_id_buildings")),
        sa.Column("overall", sa.String()), sa.Column("result", sa.JSON()), sa.Column("by", sa.String()), sa.Column("created", sa.DateTime()))
    op.create_index("ix_net_zero_evals_building_id", "net_zero_evals", ["building_id"])
    if op.get_bind().dialect.name != "postgresql": return
    STAFF = "app_role() IN ('admin','authority','assessor','reviewer')"; SYSTEM = "app_role() = 'system'"
    for t in ("materials", "building_materials", "net_zero_evals"):
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
    # catalogue: platform rows (org_id NULL) are readable by everyone signed in; an organisation's own rows only by it
    sel = f"{SYSTEM} OR {STAFF} OR org_id IS NULL OR (app_role() IN ('owner','consultant') AND org_id = app_org())"
    wr = f"{SYSTEM} OR app_role() = 'admin' OR (app_role() IN ('owner','consultant') AND org_id = app_org())"
    op.execute(f"CREATE POLICY materials_select ON materials FOR SELECT USING ({sel})")
    op.execute(f"CREATE POLICY materials_insert ON materials FOR INSERT WITH CHECK ({wr})")
    op.execute(f"CREATE POLICY materials_update ON materials FOR UPDATE USING ({wr}) WITH CHECK ({wr})")
    op.execute(f"CREATE POLICY materials_delete ON materials FOR DELETE USING ({wr})")
    for t in ("building_materials", "net_zero_evals"):
        cond = f"EXISTS (SELECT 1 FROM buildings p WHERE p.id = {t}.building_id)"
        sel = f"{SYSTEM} OR {STAFF} OR (app_role() IN ('owner','consultant') AND {cond})"
        wr = f"{SYSTEM} OR app_role() = 'admin' OR (app_role() IN ('owner','consultant') AND {cond})"
        op.execute(f"CREATE POLICY {t}_select ON {t} FOR SELECT USING ({sel})")
        op.execute(f"CREATE POLICY {t}_insert ON {t} FOR INSERT WITH CHECK ({wr})")
        op.execute(f"CREATE POLICY {t}_update ON {t} FOR UPDATE USING ({wr}) WITH CHECK ({wr})")
        op.execute(f"CREATE POLICY {t}_delete ON {t} FOR DELETE USING ({wr})")


def downgrade():
    op.drop_table("net_zero_evals"); op.drop_table("building_materials"); op.drop_table("materials")
