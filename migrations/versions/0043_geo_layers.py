"""Hazard layers for GIS screening, with provenance and approval.

Revision ID: 0043
Revises: 0042
"""
from alembic import op
import sqlalchemy as sa

revision = "0043"
down_revision = "0042"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("geo_layers", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("name", sa.String()), sa.Column("hazard", sa.String()), sa.Column("provider", sa.String()),
        sa.Column("source_url", sa.String(), nullable=True), sa.Column("licence", sa.String(), nullable=True), sa.Column("terms_verified", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("version", sa.String(), nullable=True), sa.Column("data_year", sa.Integer(), nullable=True), sa.Column("resolution", sa.String(), nullable=True), sa.Column("status", sa.String()),
        sa.Column("features", sa.JSON()), sa.Column("feature_count", sa.Integer()), sa.Column("holes_ignored", sa.Integer()), sa.Column("sha256", sa.String()), sa.Column("uploaded_by", sa.String()),
        sa.Column("approved_by", sa.String(), nullable=True), sa.Column("created", sa.DateTime()), sa.Column("history", sa.JSON(), nullable=True))
    op.create_index("ix_geo_layers_hazard", "geo_layers", ["hazard"])
    if op.get_bind().dialect.name != "postgresql": return
    t = "geo_layers"; SYSTEM = "app_role() = 'system'"; ADMIN = "app_role() = 'admin'"
    op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY {t}_select ON {t} FOR SELECT USING (app_role() <> 'none')"); op.execute(f"CREATE POLICY {t}_insert ON {t} FOR INSERT WITH CHECK ({SYSTEM} OR {ADMIN})")
    op.execute(f"CREATE POLICY {t}_update ON {t} FOR UPDATE USING ({SYSTEM} OR {ADMIN}) WITH CHECK ({SYSTEM} OR {ADMIN})"); op.execute(f"CREATE POLICY {t}_delete ON {t} FOR DELETE USING ({SYSTEM} OR {ADMIN})")


def downgrade():
    op.drop_table("geo_layers")
