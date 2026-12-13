"""Climate risk matrix inputs and declared reduction steps on adaptation actions.

Revision ID: 0045
Revises: 0044
"""
from alembic import op
import sqlalchemy as sa

revision = "0045"
down_revision = "0044"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("adaptation_actions", sa.Column("reduction_steps", sa.Integer(), nullable=True))
    op.create_table("risk_inputs", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("building_id", sa.Integer(), sa.ForeignKey("buildings.id", name="fk_risk_inputs_building_id_buildings")), sa.Column("hazard", sa.String()),
        sa.Column("consequence", sa.Integer()), sa.Column("rationale", sa.String()), sa.Column("set_by", sa.String()), sa.Column("updated", sa.DateTime()),
        sa.UniqueConstraint("building_id", "hazard", name="uq_risk_inputs_building_hazard"))
    op.create_index("ix_risk_inputs_building_id", "risk_inputs", ["building_id"])
    if op.get_bind().dialect.name != "postgresql": return
    SYSTEM = "app_role() = 'system'"; t = "risk_inputs"
    cond = f"EXISTS (SELECT 1 FROM buildings p WHERE p.id = {t}.building_id)"
    op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
    sel = f"{SYSTEM} OR app_role() IN ('admin','authority','assessor','reviewer') OR (app_role() IN ('owner','consultant') AND {cond})"
    wr = f"{SYSTEM} OR app_role() IN ('admin','assessor') OR (app_role() IN ('owner','consultant') AND {cond})"
    op.execute(f"CREATE POLICY {t}_select ON {t} FOR SELECT USING ({sel})"); op.execute(f"CREATE POLICY {t}_insert ON {t} FOR INSERT WITH CHECK ({wr})")
    op.execute(f"CREATE POLICY {t}_update ON {t} FOR UPDATE USING ({wr}) WITH CHECK ({wr})"); op.execute(f"CREATE POLICY {t}_delete ON {t} FOR DELETE USING (app_role() = 'admin')")


def downgrade():
    op.drop_table("risk_inputs")
    op.drop_column("adaptation_actions", "reduction_steps")
