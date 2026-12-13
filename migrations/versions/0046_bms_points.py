"""BMS point mapping (BACnet / Modbus / MQTT points mapped to meters and sensors).

Revision ID: 0046
Revises: 0045
"""
from alembic import op
import sqlalchemy as sa

revision = "0046"
down_revision = "0045"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("bms_points", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("building_id", sa.Integer(), sa.ForeignKey("buildings.id", name="fk_bms_points_building_id_buildings")), sa.Column("name", sa.String()),
        sa.Column("protocol", sa.String()), sa.Column("device_id", sa.Integer(), nullable=True), sa.Column("object_type", sa.String(), nullable=True), sa.Column("object_instance", sa.Integer(), nullable=True),
        sa.Column("address", sa.String(), nullable=True), sa.Column("target_kind", sa.String()), sa.Column("target_id", sa.Integer()), sa.Column("source_unit", sa.String()), sa.Column("poll_seconds", sa.Integer()),
        sa.Column("min_valid", sa.Float(), nullable=True), sa.Column("max_valid", sa.Float(), nullable=True), sa.Column("active", sa.Boolean(), nullable=False, server_default="1"),
        sa.Column("created_by", sa.String()), sa.Column("created", sa.DateTime()))
    op.create_index("ix_bms_points_building_id", "bms_points", ["building_id"])
    if op.get_bind().dialect.name != "postgresql": return
    SYSTEM = "app_role() = 'system'"; t = "bms_points"
    cond = f"EXISTS (SELECT 1 FROM buildings p WHERE p.id = {t}.building_id)"
    op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
    sel = f"{SYSTEM} OR app_role() IN ('admin','authority','assessor','reviewer') OR (app_role() IN ('owner','consultant','facility_manager') AND {cond})"
    wr = f"{SYSTEM} OR app_role() IN ('admin','assessor') OR (app_role() IN ('owner','consultant','facility_manager') AND {cond})"
    op.execute(f"CREATE POLICY {t}_select ON {t} FOR SELECT USING ({sel})"); op.execute(f"CREATE POLICY {t}_insert ON {t} FOR INSERT WITH CHECK ({wr})")
    op.execute(f"CREATE POLICY {t}_update ON {t} FOR UPDATE USING ({wr}) WITH CHECK ({wr})"); op.execute(f"CREATE POLICY {t}_delete ON {t} FOR DELETE USING (app_role() = 'admin')")


def downgrade():
    op.drop_table("bms_points")
