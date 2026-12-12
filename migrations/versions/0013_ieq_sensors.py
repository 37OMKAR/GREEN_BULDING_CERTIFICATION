"""IEQ sensors, samples and per-building limits.

Revision ID: 0013
Revises: 0012
"""
from alembic import op
import sqlalchemy as sa

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None
STAFF = "app_role() IN ('system','admin','authority','assessor','reviewer')"


def upgrade():
    op.create_table("sensors", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("building_id", sa.Integer(), sa.ForeignKey("buildings.id", name="fk_sensors_building_id_buildings")),
        sa.Column("name", sa.String()), sa.Column("kind", sa.String()), sa.Column("zone", sa.String()), sa.Column("floor", sa.Integer()),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()), sa.Column("created", sa.DateTime()))
    op.create_index("ix_sensors_building_id", "sensors", ["building_id"])
    op.create_table("sensor_samples", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("sensor_id", sa.Integer(), sa.ForeignKey("sensors.id", name="fk_sensor_samples_sensor_id_sensors")),
        sa.Column("ts", sa.String()), sa.Column("value", sa.Float()), sa.UniqueConstraint("sensor_id", "ts", name="uq_sensor_samples_sensor_ts"))
    op.create_index("ix_sensor_samples_sensor_id", "sensor_samples", ["sensor_id"])
    op.create_table("ieq_limits", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("building_id", sa.Integer(), sa.ForeignKey("buildings.id", name="fk_ieq_limits_building_id_buildings")),
        sa.Column("kind", sa.String()), sa.Column("min_value", sa.Float()), sa.Column("max_value", sa.Float()), sa.Column("basis", sa.String()),
        sa.UniqueConstraint("building_id", "kind", name="uq_ieq_limits_building_kind"))
    op.create_index("ix_ieq_limits_building_id", "ieq_limits", ["building_id"])
    if op.get_bind().dialect.name != "postgresql": return
    for t, cond in (("sensors", "EXISTS (SELECT 1 FROM buildings p WHERE p.id = sensors.building_id)"),
                    ("sensor_samples", "EXISTS (SELECT 1 FROM sensors p WHERE p.id = sensor_samples.sensor_id)"),
                    ("ieq_limits", "EXISTS (SELECT 1 FROM buildings p WHERE p.id = ieq_limits.building_id)")):
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        sel = f"{STAFF} OR (app_role() IN ('owner','consultant') AND {cond})"
        wr = f"app_role() IN ('system','admin') OR (app_role() IN ('owner','consultant') AND {cond})"
        op.execute(f"CREATE POLICY {t}_select ON {t} FOR SELECT USING ({sel})")
        op.execute(f"CREATE POLICY {t}_insert ON {t} FOR INSERT WITH CHECK ({wr})")
        op.execute(f"CREATE POLICY {t}_update ON {t} FOR UPDATE USING ({wr}) WITH CHECK ({wr})")
        op.execute(f"CREATE POLICY {t}_delete ON {t} FOR DELETE USING (app_role() IN ('system','admin'))")


def downgrade():
    for t in ("ieq_limits", "sensor_samples", "sensors"):
        if op.get_bind().dialect.name == "postgresql":
            for x in ("select", "insert", "update", "delete"): op.execute(f"DROP POLICY IF EXISTS {t}_{x} ON {t}")
        op.drop_table(t)
