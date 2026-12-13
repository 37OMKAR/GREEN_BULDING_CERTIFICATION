"""Construction milestones, stage checklists, inspection schedule.

Revision ID: 0024
Revises: 0023
"""
from alembic import op
import sqlalchemy as sa

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None

TABLES = ("milestones", "checklist_items", "inspection_schedule")


def fk(t): return sa.ForeignKey("buildings.id", name=f"fk_{t}_building_id_buildings")


def upgrade():
    op.create_table("milestones", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("building_id", sa.Integer(), fk("milestones")),
        sa.Column("name", sa.String()), sa.Column("phase", sa.String()), sa.Column("planned_date", sa.String()), sa.Column("actual_date", sa.String(), nullable=True),
        sa.Column("percent", sa.Float()), sa.Column("note", sa.String(), nullable=True), sa.Column("created_by", sa.String()), sa.Column("updated", sa.DateTime()))
    op.create_table("checklist_items", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("building_id", sa.Integer(), fk("checklist_items")),
        sa.Column("stage", sa.String()), sa.Column("code", sa.String()), sa.Column("text", sa.String(), nullable=True),
        sa.Column("required", sa.Boolean(), nullable=False, server_default="0"), sa.Column("custom", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("done", sa.Boolean(), nullable=False, server_default="0"), sa.Column("done_by", sa.String(), nullable=True),
        sa.Column("done_at", sa.DateTime(), nullable=True), sa.Column("note", sa.String(), nullable=True))
    op.create_table("inspection_schedule", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("building_id", sa.Integer(), fk("inspection_schedule")),
        sa.Column("title", sa.String()), sa.Column("due", sa.String()), sa.Column("assignee", sa.String(), nullable=True), sa.Column("status", sa.String()),
        sa.Column("inspection_id", sa.Integer(), sa.ForeignKey("inspections.id", name="fk_inspection_schedule_inspection_id_inspections"), nullable=True),
        sa.Column("created_by", sa.String()), sa.Column("created", sa.DateTime()))
    for t in TABLES: op.create_index(f"ix_{t}_building_id", t, ["building_id"])
    if op.get_bind().dialect.name != "postgresql": return
    STAFF = "app_role() IN ('admin','authority','assessor','reviewer')"; SYSTEM = "app_role() = 'system'"
    for t in TABLES:
        cond = f"EXISTS (SELECT 1 FROM buildings p WHERE p.id = {t}.building_id)"
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        sel = f"{SYSTEM} OR {STAFF} OR (app_role() IN ('owner','consultant','contractor','facility_manager','regulator','investor') AND {cond})"
        wr = f"{SYSTEM} OR app_role() IN ('admin','assessor') OR (app_role() IN ('owner','consultant','contractor','facility_manager') AND {cond})"
        op.execute(f"CREATE POLICY {t}_select ON {t} FOR SELECT USING ({sel})")
        op.execute(f"CREATE POLICY {t}_insert ON {t} FOR INSERT WITH CHECK ({wr})")
        op.execute(f"CREATE POLICY {t}_update ON {t} FOR UPDATE USING ({wr}) WITH CHECK ({wr})")
        op.execute(f"CREATE POLICY {t}_delete ON {t} FOR DELETE USING ({wr})")


def downgrade():
    for t in reversed(TABLES): op.drop_table(t)
