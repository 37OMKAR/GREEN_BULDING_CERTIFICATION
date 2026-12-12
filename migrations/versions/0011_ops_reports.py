"""Monthly operations report snapshots.

Revision ID: 0011
Revises: 0010
"""
from alembic import op
import sqlalchemy as sa

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("ops_reports", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("building_id", sa.Integer(), sa.ForeignKey("buildings.id", name="fk_ops_reports_building_id_buildings")),
        sa.Column("month", sa.String()), sa.Column("data", sa.JSON()), sa.Column("created", sa.DateTime()),
        sa.UniqueConstraint("building_id", "month", name="uq_ops_reports_building_month"))
    op.create_index("ix_ops_reports_building_id", "ops_reports", ["building_id"])
    if op.get_bind().dialect.name != "postgresql": return
    t = "ops_reports"; cond = "EXISTS (SELECT 1 FROM buildings p WHERE p.id = ops_reports.building_id)"
    op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
    sel = f"app_role() IN ('system','admin','authority','assessor','reviewer') OR (app_role() IN ('owner','consultant') AND {cond})"
    wr = "app_role() IN ('system','admin')"    # snapshots are written by the scheduled job only
    op.execute(f"CREATE POLICY {t}_select ON {t} FOR SELECT USING ({sel})")
    op.execute(f"CREATE POLICY {t}_insert ON {t} FOR INSERT WITH CHECK ({wr})")
    op.execute(f"CREATE POLICY {t}_update ON {t} FOR UPDATE USING (false)")
    op.execute(f"CREATE POLICY {t}_delete ON {t} FOR DELETE USING ({wr})")


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        for x in ("select", "insert", "update", "delete"): op.execute(f"DROP POLICY IF EXISTS ops_reports_{x} ON ops_reports")
    op.drop_table("ops_reports")
