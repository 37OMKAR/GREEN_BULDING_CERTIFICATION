"""Energy and water baselines (history per building).

Revision ID: 0042
Revises: 0041
"""
from alembic import op
import sqlalchemy as sa

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("baselines", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("building_id", sa.Integer(), sa.ForeignKey("buildings.id", name="fk_baselines_building_id_buildings"), nullable=True), sa.Column("kind", sa.String()),
        sa.Column("value", sa.Float()), sa.Column("unit", sa.String()), sa.Column("period", sa.String(), nullable=True), sa.Column("basis", sa.String()),
        sa.Column("note", sa.Text(), nullable=True), sa.Column("set_by", sa.String()), sa.Column("created", sa.DateTime()))
    op.create_index("ix_baselines_building_id", "baselines", ["building_id"])
    if op.get_bind().dialect.name != "postgresql": return
    STAFF = "app_role() IN ('admin','authority','assessor','reviewer')"; SYSTEM = "app_role() = 'system'"; t = "baselines"
    cond = f"EXISTS (SELECT 1 FROM buildings p WHERE p.id = {t}.building_id)"
    op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
    sel = f"{SYSTEM} OR {STAFF} OR (app_role() IN ('owner','consultant') AND {cond})"; wr = f"{SYSTEM} OR app_role() = 'admin' OR (app_role() IN ('owner','consultant') AND {cond})"
    op.execute(f"CREATE POLICY {t}_select ON {t} FOR SELECT USING ({sel})"); op.execute(f"CREATE POLICY {t}_insert ON {t} FOR INSERT WITH CHECK ({wr})")
    op.execute(f"CREATE POLICY {t}_update ON {t} FOR UPDATE USING ({wr}) WITH CHECK ({wr})"); op.execute(f"CREATE POLICY {t}_delete ON {t} FOR DELETE USING (app_role() = 'admin')")


def downgrade():
    op.drop_table("baselines")
