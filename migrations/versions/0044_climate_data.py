"""Stored climate-data fetches (provider, request, response hash, summary).

Revision ID: 0044
Revises: 0043
"""
from alembic import op
import sqlalchemy as sa

revision = "0044"
down_revision = "0043"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("climate_data", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("building_id", sa.Integer(), sa.ForeignKey("buildings.id", name="fk_climate_data_building_id_buildings"), nullable=True), sa.Column("provider", sa.String()),
        sa.Column("year_from", sa.Integer()), sa.Column("year_to", sa.Integer()), sa.Column("lat_sent", sa.Float()), sa.Column("lon_sent", sa.Float()), sa.Column("source_url", sa.String()),
        sa.Column("licence", sa.String()), sa.Column("status", sa.String()), sa.Column("error", sa.Text(), nullable=True), sa.Column("monthly", sa.JSON(), nullable=True),
        sa.Column("summary", sa.JSON(), nullable=True), sa.Column("response_sha256", sa.String(), nullable=True), sa.Column("fetched_by", sa.String()), sa.Column("created", sa.DateTime()))
    op.create_index("ix_climate_data_building_id", "climate_data", ["building_id"])
    if op.get_bind().dialect.name != "postgresql": return
    STAFF = "app_role() IN ('admin','authority','assessor','reviewer')"; SYSTEM = "app_role() = 'system'"; t = "climate_data"
    cond = f"EXISTS (SELECT 1 FROM buildings p WHERE p.id = {t}.building_id)"
    op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
    sel = f"{SYSTEM} OR {STAFF} OR (app_role() IN ('owner','consultant') AND {cond})"; wr = f"{SYSTEM} OR app_role() IN ('admin','assessor') OR (app_role() IN ('owner','consultant') AND {cond})"
    op.execute(f"CREATE POLICY {t}_select ON {t} FOR SELECT USING ({sel})"); op.execute(f"CREATE POLICY {t}_insert ON {t} FOR INSERT WITH CHECK ({wr})")
    op.execute(f"CREATE POLICY {t}_update ON {t} FOR UPDATE USING ({wr}) WITH CHECK ({wr})"); op.execute(f"CREATE POLICY {t}_delete ON {t} FOR DELETE USING (app_role() = 'admin')")


def downgrade():
    op.drop_table("climate_data")
