"""AI usage log (provider, model, token counts, latency, status; no prompt or answer text).

Revision ID: 0047
Revises: 0046
"""
from alembic import op
import sqlalchemy as sa

revision = "0047"
down_revision = "0046"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("ai_usage", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("building_id", sa.Integer(), sa.ForeignKey("buildings.id", name="fk_ai_usage_building_id_buildings"), nullable=True), sa.Column("user_email", sa.String()), sa.Column("purpose", sa.String()),
        sa.Column("provider", sa.String()), sa.Column("model", sa.String()), sa.Column("input_tokens", sa.Integer(), nullable=True), sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True), sa.Column("status", sa.String()), sa.Column("guard_flagged", sa.Boolean(), nullable=False, server_default="0"), sa.Column("created", sa.DateTime()))
    op.create_index("ix_ai_usage_building_id", "ai_usage", ["building_id"])
    if op.get_bind().dialect.name != "postgresql": return
    SYSTEM = "app_role() = 'system'"; t = "ai_usage"
    cond = f"(building_id IS NULL OR EXISTS (SELECT 1 FROM buildings p WHERE p.id = {t}.building_id))"
    op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
    # building-scoped like other tables (INSERT ... RETURNING needs SELECT visibility); the API shows the usage summary to admins only
    op.execute(f"CREATE POLICY {t}_select ON {t} FOR SELECT USING ({SYSTEM} OR app_role() = 'admin' OR (app_role() IN ('owner','consultant','assessor','facility_manager') AND building_id IS NOT NULL AND {cond}))")
    op.execute(f"CREATE POLICY {t}_insert ON {t} FOR INSERT WITH CHECK ({SYSTEM} OR (app_role() IN ('owner','consultant','admin','assessor','facility_manager') AND {cond}))")


def downgrade():
    op.drop_table("ai_usage")
