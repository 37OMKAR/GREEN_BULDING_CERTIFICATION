"""Adaptation actions.

Revision ID: 0029
Revises: 0028
"""
from alembic import op
import sqlalchemy as sa

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("adaptation_actions", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("building_id", sa.Integer(), sa.ForeignKey("buildings.id", name="fk_adaptation_actions_building_id_buildings")),
        sa.Column("hazard", sa.String()), sa.Column("action", sa.String()), sa.Column("owner", sa.String(), nullable=True), sa.Column("due", sa.String(), nullable=True),
        sa.Column("cost", sa.Float(), nullable=True), sa.Column("status", sa.String()), sa.Column("note", sa.String(), nullable=True), sa.Column("created_by", sa.String()), sa.Column("created", sa.DateTime()))
    op.create_index("ix_adaptation_actions_building_id", "adaptation_actions", ["building_id"])
    if op.get_bind().dialect.name != "postgresql": return
    t = "adaptation_actions"; STAFF = "app_role() IN ('admin','authority','assessor','reviewer')"; SYSTEM = "app_role() = 'system'"
    cond = f"EXISTS (SELECT 1 FROM buildings p WHERE p.id = {t}.building_id)"
    op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
    sel = f"{SYSTEM} OR {STAFF} OR (app_role() IN ('owner','consultant') AND {cond})"; wr = f"{SYSTEM} OR app_role() IN ('admin','assessor') OR (app_role() IN ('owner','consultant') AND {cond})"
    op.execute(f"CREATE POLICY {t}_select ON {t} FOR SELECT USING ({sel})"); op.execute(f"CREATE POLICY {t}_insert ON {t} FOR INSERT WITH CHECK ({wr})")
    op.execute(f"CREATE POLICY {t}_update ON {t} FOR UPDATE USING ({wr}) WITH CHECK ({wr})"); op.execute(f"CREATE POLICY {t}_delete ON {t} FOR DELETE USING ({wr})")


def downgrade():
    op.drop_table("adaptation_actions")
