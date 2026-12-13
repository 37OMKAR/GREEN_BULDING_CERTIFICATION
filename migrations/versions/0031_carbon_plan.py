"""Carbon targets and scenarios.

Revision ID: 0031
Revises: 0030
"""
from alembic import op
import sqlalchemy as sa

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("carbon_targets", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("building_id", sa.Integer(), sa.ForeignKey("buildings.id", name="fk_carbon_targets_building_id_buildings")),
        sa.Column("baseline_year", sa.Integer()), sa.Column("baseline_tco2e", sa.Float(), nullable=True), sa.Column("target_year", sa.Integer()),
        sa.Column("target_pct_reduction", sa.Float(), nullable=True), sa.Column("target_tco2e", sa.Float(), nullable=True), sa.Column("set_by", sa.String()), sa.Column("updated", sa.DateTime()),
        sa.UniqueConstraint("building_id", name="uq_carbon_targets_building_id"))
    op.create_table("carbon_scenarios", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("building_id", sa.Integer(), sa.ForeignKey("buildings.id", name="fk_carbon_scenarios_building_id_buildings")),
        sa.Column("name", sa.String()), sa.Column("measures", sa.JSON()), sa.Column("created_by", sa.String()), sa.Column("created", sa.DateTime()))
    op.create_index("ix_carbon_scenarios_building_id", "carbon_scenarios", ["building_id"])
    if op.get_bind().dialect.name != "postgresql": return
    STAFF = "app_role() IN ('admin','authority','assessor','reviewer')"; SYSTEM = "app_role() = 'system'"
    for t in ("carbon_targets", "carbon_scenarios"):
        cond = f"EXISTS (SELECT 1 FROM buildings p WHERE p.id = {t}.building_id)"
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        sel = f"{SYSTEM} OR {STAFF} OR (app_role() IN ('owner','consultant') AND {cond})"; wr = f"{SYSTEM} OR app_role() = 'admin' OR (app_role() IN ('owner','consultant') AND {cond})"
        op.execute(f"CREATE POLICY {t}_select ON {t} FOR SELECT USING ({sel})"); op.execute(f"CREATE POLICY {t}_insert ON {t} FOR INSERT WITH CHECK ({wr})")
        op.execute(f"CREATE POLICY {t}_update ON {t} FOR UPDATE USING ({wr}) WITH CHECK ({wr})"); op.execute(f"CREATE POLICY {t}_delete ON {t} FOR DELETE USING ({wr})")


def downgrade():
    op.drop_table("carbon_scenarios"); op.drop_table("carbon_targets")
