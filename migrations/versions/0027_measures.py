"""Measures catalogue for recommendations.

Revision ID: 0027
Revises: 0026
"""
from alembic import op
import sqlalchemy as sa

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("measures", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("name", sa.String()), sa.Column("indicator", sa.String()),
        sa.Column("saving_pct", sa.Float()), sa.Column("capex_per_m2", sa.Float(), nullable=True), sa.Column("applies_categories", sa.JSON(), nullable=True),
        sa.Column("source", sa.String()), sa.Column("active", sa.Boolean(), nullable=False, server_default="1"), sa.Column("created_by", sa.String()), sa.Column("created", sa.DateTime()))
    if op.get_bind().dialect.name != "postgresql": return
    op.execute("ALTER TABLE measures ENABLE ROW LEVEL SECURITY"); op.execute("ALTER TABLE measures FORCE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY measures_select ON measures FOR SELECT USING (app_role() <> '')")          # platform-wide reference data, any signed-in role
    op.execute("CREATE POLICY measures_insert ON measures FOR INSERT WITH CHECK (app_role() IN ('admin','system'))")
    op.execute("CREATE POLICY measures_update ON measures FOR UPDATE USING (app_role() IN ('admin','system')) WITH CHECK (app_role() IN ('admin','system'))")
    op.execute("CREATE POLICY measures_delete ON measures FOR DELETE USING (app_role() IN ('admin','system'))")


def downgrade():
    op.drop_table("measures")
