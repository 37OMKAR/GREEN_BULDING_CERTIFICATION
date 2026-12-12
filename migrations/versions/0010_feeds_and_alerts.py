"""BMS/IoT ingestion (keys, interval samples) and meter alerts.

Revision ID: 0010
Revises: 0009
"""
from alembic import op
import sqlalchemy as sa

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None
STAFF = "app_role() IN ('admin','authority','assessor','reviewer')"
SYSTEM = "app_role() = 'system'"
BLD = "EXISTS (SELECT 1 FROM buildings p WHERE p.id = {t}.building_id)"
MTR = "EXISTS (SELECT 1 FROM meters p WHERE p.id = {t}.meter_id)"


def upgrade():
    with op.batch_alter_table("meter_readings") as b:
        b.add_column(sa.Column("origin", sa.String(), server_default="manual"))
    op.create_table("ingest_keys", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("building_id", sa.Integer(), sa.ForeignKey("buildings.id", name="fk_ingest_keys_building_id_buildings")),
        sa.Column("name", sa.String()), sa.Column("prefix", sa.String()), sa.Column("key_hash", sa.String(), unique=True), sa.Column("created", sa.DateTime()),
        sa.Column("created_by", sa.String()), sa.Column("revoked", sa.Boolean(), nullable=False, server_default=sa.false()), sa.Column("last_used", sa.DateTime()))
    op.create_index("ix_ingest_keys_building_id", "ingest_keys", ["building_id"])
    op.create_table("meter_samples", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("meter_id", sa.Integer(), sa.ForeignKey("meters.id", name="fk_meter_samples_meter_id_meters")),
        sa.Column("ts", sa.String()), sa.Column("value", sa.Float()), sa.UniqueConstraint("meter_id", "ts", name="uq_meter_samples_meter_ts"))
    op.create_index("ix_meter_samples_meter_id", "meter_samples", ["meter_id"])
    op.create_table("alert_rules", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("building_id", sa.Integer(), sa.ForeignKey("buildings.id", name="fk_alert_rules_building_id_buildings")),
        sa.Column("meter_id", sa.Integer(), sa.ForeignKey("meters.id", name="fk_alert_rules_meter_id_meters")),
        sa.Column("kind", sa.String()), sa.Column("threshold", sa.Float()), sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()), sa.Column("created", sa.DateTime()))
    op.create_index("ix_alert_rules_building_id", "alert_rules", ["building_id"])
    op.create_table("alerts", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("rule_id", sa.Integer(), sa.ForeignKey("alert_rules.id", name="fk_alerts_rule_id_alert_rules")),
        sa.Column("building_id", sa.Integer(), sa.ForeignKey("buildings.id", name="fk_alerts_building_id_buildings")),
        sa.Column("meter_id", sa.Integer(), sa.ForeignKey("meters.id", name="fk_alerts_meter_id_meters")),
        sa.Column("message", sa.String()), sa.Column("raised", sa.DateTime()), sa.Column("status", sa.String()), sa.Column("dedupe", sa.String(), unique=True))
    op.create_index("ix_alerts_building_id", "alerts", ["building_id"])
    if op.get_bind().dialect.name != "postgresql": return
    for t, cond in (("ingest_keys", BLD), ("meter_samples", MTR), ("alert_rules", BLD), ("alerts", BLD)):
        cond = cond.format(t=t)
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        sel = f"{SYSTEM} OR {STAFF} OR (app_role() IN ('owner','consultant') AND {cond})"
        wr = f"{SYSTEM} OR app_role() = 'admin' OR (app_role() IN ('owner','consultant') AND {cond})"
        op.execute(f"CREATE POLICY {t}_select ON {t} FOR SELECT USING ({sel})")
        op.execute(f"CREATE POLICY {t}_insert ON {t} FOR INSERT WITH CHECK ({wr})")
        op.execute(f"CREATE POLICY {t}_update ON {t} FOR UPDATE USING ({wr}) WITH CHECK ({wr})")
        op.execute(f"CREATE POLICY {t}_delete ON {t} FOR DELETE USING ({wr})")


def downgrade():
    for t in ("alerts", "alert_rules", "meter_samples", "ingest_keys"):
        if op.get_bind().dialect.name == "postgresql":
            for x in ("select", "insert", "update", "delete"): op.execute(f"DROP POLICY IF EXISTS {t}_{x} ON {t}")
        op.drop_table(t)
    with op.batch_alter_table("meter_readings") as b: b.drop_column("origin")
