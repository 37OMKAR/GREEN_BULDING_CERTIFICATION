"""Water balance entries and the waste register.

Revision ID: 0018
Revises: 0017
"""
from alembic import op
import sqlalchemy as sa

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("water_entries", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("building_id", sa.Integer(), sa.ForeignKey("buildings.id", name="fk_water_entries_building_id_buildings")),
        sa.Column("month", sa.String()), sa.Column("kind", sa.String()), sa.Column("kl", sa.Float()), sa.Column("note", sa.String(), nullable=True),
        sa.Column("entered_by", sa.String()), sa.Column("updated", sa.DateTime()),
        sa.UniqueConstraint("building_id", "month", "kind", name="uq_water_entries_building_month_kind"))
    op.create_index("ix_water_entries_building_id", "water_entries", ["building_id"])
    op.create_table("waste_entries", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("building_id", sa.Integer(), sa.ForeignKey("buildings.id", name="fk_waste_entries_building_id_buildings")),
        sa.Column("date", sa.String()), sa.Column("phase", sa.String()), sa.Column("stream", sa.String()), sa.Column("destination", sa.String()), sa.Column("kg", sa.Float()),
        sa.Column("hauler", sa.String(), nullable=True), sa.Column("facility", sa.String(), nullable=True), sa.Column("ticket_ref", sa.String(), nullable=True), sa.Column("note", sa.String(), nullable=True),
        sa.Column("voided", sa.Boolean(), nullable=False, server_default="0"), sa.Column("void_reason", sa.String(), nullable=True), sa.Column("voided_by", sa.String(), nullable=True),
        sa.Column("entered_by", sa.String()), sa.Column("created", sa.DateTime()))
    op.create_index("ix_waste_entries_building_id", "waste_entries", ["building_id"]); op.create_index("ix_waste_entries_date", "waste_entries", ["date"])
    if op.get_bind().dialect.name != "postgresql": return
    STAFF = "app_role() IN ('admin','authority','assessor','reviewer')"; SYSTEM = "app_role() = 'system'"
    for t in ("water_entries", "waste_entries"):
        cond = f"EXISTS (SELECT 1 FROM buildings p WHERE p.id = {t}.building_id)"
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        sel = f"{SYSTEM} OR {STAFF} OR (app_role() IN ('owner','consultant') AND {cond})"
        wr = f"{SYSTEM} OR app_role() = 'admin' OR (app_role() IN ('owner','consultant') AND {cond})"
        op.execute(f"CREATE POLICY {t}_select ON {t} FOR SELECT USING ({sel})")
        op.execute(f"CREATE POLICY {t}_insert ON {t} FOR INSERT WITH CHECK ({wr})")
        op.execute(f"CREATE POLICY {t}_update ON {t} FOR UPDATE USING ({wr}) WITH CHECK ({wr})")
        op.execute(f"CREATE POLICY {t}_delete ON {t} FOR DELETE USING ({wr})")


def downgrade():
    op.drop_table("waste_entries"); op.drop_table("water_entries")
