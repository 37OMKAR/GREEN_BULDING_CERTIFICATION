"""Stored land-cover lookups (area sent, theme, returned classes, provenance). The access token is never stored.

Revision ID: 0048
Revises: 0047
"""
from alembic import op
import sqlalchemy as sa

revision = "0048"
down_revision = "0047"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("land_cover", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("building_id", sa.Integer(), sa.ForeignKey("buildings.id", name="fk_land_cover_building_id_buildings"), nullable=True), sa.Column("theme", sa.String()),
        sa.Column("radius_m", sa.Integer()), sa.Column("geometry_sent", sa.Text()), sa.Column("year", sa.String()), sa.Column("source_url", sa.String()), sa.Column("status", sa.String()),
        sa.Column("error", sa.Text(), nullable=True), sa.Column("rows", sa.JSON(), nullable=True), sa.Column("summary", sa.JSON(), nullable=True), sa.Column("response_sha256", sa.String(), nullable=True),
        sa.Column("fetched_by", sa.String()), sa.Column("created", sa.DateTime()))
    op.create_index("ix_land_cover_building_id", "land_cover", ["building_id"])
    if op.get_bind().dialect.name != "postgresql": return
    STAFF = "app_role() IN ('admin','authority','assessor','reviewer')"; SYSTEM = "app_role() = 'system'"; t = "land_cover"
    cond = f"EXISTS (SELECT 1 FROM buildings p WHERE p.id = {t}.building_id)"
    op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
    sel = f"{SYSTEM} OR {STAFF} OR (app_role() IN ('owner','consultant') AND {cond})"; wr = f"{SYSTEM} OR app_role() IN ('admin','assessor') OR (app_role() IN ('owner','consultant') AND {cond})"
    op.execute(f"CREATE POLICY {t}_select ON {t} FOR SELECT USING ({sel})"); op.execute(f"CREATE POLICY {t}_insert ON {t} FOR INSERT WITH CHECK ({wr})")
    op.execute(f"CREATE POLICY {t}_update ON {t} FOR UPDATE USING ({wr}) WITH CHECK ({wr})"); op.execute(f"CREATE POLICY {t}_delete ON {t} FOR DELETE USING (app_role() = 'admin')")


def downgrade():
    op.drop_table("land_cover")
