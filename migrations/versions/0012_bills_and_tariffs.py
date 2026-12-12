"""Utility bills (with stored file) and tariffs.

Revision ID: 0012
Revises: 0011
"""
from alembic import op
import sqlalchemy as sa

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None
STAFF = "app_role() IN ('system','admin','authority','assessor','reviewer')"


def upgrade():
    op.create_table("utility_bills", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("meter_id", sa.Integer(), sa.ForeignKey("meters.id", name="fk_utility_bills_meter_id_meters")),
        sa.Column("bill_number", sa.String()), sa.Column("period_start", sa.String()), sa.Column("period_end", sa.String()),
        sa.Column("units", sa.Float()), sa.Column("amount", sa.Float()), sa.Column("currency", sa.String()),
        sa.Column("filename", sa.String()), sa.Column("mime", sa.String()), sa.Column("sha256", sa.String()), sa.Column("reading_id", sa.Integer()),
        sa.Column("uploaded_by", sa.String()), sa.Column("created", sa.DateTime()),
        sa.UniqueConstraint("meter_id", "bill_number", name="uq_utility_bills_meter_number"))
    op.create_index("ix_utility_bills_meter_id", "utility_bills", ["meter_id"])
    op.create_table("tariffs", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("building_id", sa.Integer(), sa.ForeignKey("buildings.id", name="fk_tariffs_building_id_buildings")),
        sa.Column("kind", sa.String()), sa.Column("name", sa.String()), sa.Column("effective_from", sa.String()), sa.Column("effective_to", sa.String()),
        sa.Column("slabs", sa.JSON()), sa.Column("fixed_monthly", sa.Float()), sa.Column("currency", sa.String()),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()), sa.Column("created", sa.DateTime()))
    op.create_index("ix_tariffs_building_id", "tariffs", ["building_id"])
    if op.get_bind().dialect.name != "postgresql": return
    for t, cond in (("utility_bills", "EXISTS (SELECT 1 FROM meters p WHERE p.id = utility_bills.meter_id)"), ("tariffs", "EXISTS (SELECT 1 FROM buildings p WHERE p.id = tariffs.building_id)")):
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        sel = f"{STAFF} OR (app_role() IN ('owner','consultant') AND {cond})"
        wr = f"app_role() IN ('system','admin') OR (app_role() IN ('owner','consultant') AND {cond})"
        op.execute(f"CREATE POLICY {t}_select ON {t} FOR SELECT USING ({sel})")
        op.execute(f"CREATE POLICY {t}_insert ON {t} FOR INSERT WITH CHECK ({wr})")
        op.execute(f"CREATE POLICY {t}_update ON {t} FOR UPDATE USING ({wr}) WITH CHECK ({wr})")
        op.execute(f"CREATE POLICY {t}_delete ON {t} FOR DELETE USING (app_role() IN ('system','admin'))")


def downgrade():
    for t in ("tariffs", "utility_bills"):
        if op.get_bind().dialect.name == "postgresql":
            for x in ("select", "insert", "update", "delete"): op.execute(f"DROP POLICY IF EXISTS {t}_{x} ON {t}")
        op.drop_table(t)
