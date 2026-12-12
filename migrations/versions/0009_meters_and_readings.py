"""Utility meters and meter readings (operations monitoring), with row-level security like other building data.

Revision ID: 0009
Revises: 0008
"""
from alembic import op
import sqlalchemy as sa

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

STAFF = "app_role() IN ('admin','authority','assessor','reviewer')"
SYSTEM = "app_role() = 'system'"


def upgrade():
    op.create_table("meters",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("building_id", sa.Integer(), sa.ForeignKey("buildings.id", name="fk_meters_building_id_buildings")),
        sa.Column("name", sa.String()), sa.Column("kind", sa.String()), sa.Column("unit", sa.String()), sa.Column("serial", sa.String()),
        sa.Column("source", sa.String()), sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()), sa.Column("created", sa.DateTime()))
    op.create_index("ix_meters_building_id", "meters", ["building_id"])
    op.create_table("meter_readings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("meter_id", sa.Integer(), sa.ForeignKey("meters.id", name="fk_meter_readings_meter_id_meters")),
        sa.Column("period_start", sa.String()), sa.Column("period_end", sa.String()), sa.Column("value", sa.Float()),
        sa.Column("quality", sa.String()), sa.Column("note", sa.String()), sa.Column("entered_by", sa.String()), sa.Column("created", sa.DateTime()))
    op.create_index("ix_meter_readings_meter_id", "meter_readings", ["meter_id"])
    if op.get_bind().dialect.name != "postgresql": return
    for t, cond in (("meters", "EXISTS (SELECT 1 FROM buildings p WHERE p.id = meters.building_id)"),
                    ("meter_readings", "EXISTS (SELECT 1 FROM meters p WHERE p.id = meter_readings.meter_id)")):
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        # the EXISTS sub-select is itself filtered by the parent's policy, so applicants only reach their own organisation's rows
        sel = f"{SYSTEM} OR {STAFF} OR (app_role() IN ('owner','consultant') AND {cond})"
        wr = f"{SYSTEM} OR app_role() = 'admin' OR (app_role() IN ('owner','consultant') AND {cond})"
        op.execute(f"CREATE POLICY {t}_select ON {t} FOR SELECT USING ({sel})")
        op.execute(f"CREATE POLICY {t}_insert ON {t} FOR INSERT WITH CHECK ({wr})")
        op.execute(f"CREATE POLICY {t}_update ON {t} FOR UPDATE USING ({wr}) WITH CHECK ({wr})")
        op.execute(f"CREATE POLICY {t}_delete ON {t} FOR DELETE USING ({wr})")


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        for t in ("meter_readings", "meters"):
            for x in ("select", "insert", "update", "delete"): op.execute(f"DROP POLICY IF EXISTS {t}_{x} ON {t}")
    op.drop_table("meter_readings"); op.drop_table("meters")
