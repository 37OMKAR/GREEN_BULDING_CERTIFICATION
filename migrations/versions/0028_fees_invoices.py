"""Fee schedules and invoices.

Revision ID: 0028
Revises: 0027
"""
from alembic import op
import sqlalchemy as sa

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("fee_schedules", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("name", sa.String()),
        sa.Column("framework_id", sa.Integer(), sa.ForeignKey("frameworks.id", name="fk_fee_schedules_framework_id_frameworks"), nullable=True), sa.Column("building_category", sa.String(), nullable=True),
        sa.Column("currency", sa.String()), sa.Column("base_amount", sa.Float()), sa.Column("per_m2", sa.Float()), sa.Column("tax_pct", sa.Float()),
        sa.Column("active", sa.Boolean(), nullable=False, server_default="1"), sa.Column("created_by", sa.String()), sa.Column("created", sa.DateTime()))
    op.create_table("invoices", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("number", sa.String()), sa.UniqueConstraint("number", name="uq_invoices_number"),
        sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", name="fk_invoices_application_id_applications")),
        sa.Column("schedule_id", sa.Integer(), sa.ForeignKey("fee_schedules.id", name="fk_invoices_schedule_id_fee_schedules"), nullable=True),
        sa.Column("lines", sa.JSON()), sa.Column("subtotal", sa.Float()), sa.Column("tax", sa.Float()), sa.Column("total", sa.Float()), sa.Column("currency", sa.String()),
        sa.Column("status", sa.String()), sa.Column("issued", sa.DateTime()), sa.Column("paid_at", sa.DateTime(), nullable=True), sa.Column("payment_ref", sa.String(), nullable=True),
        sa.Column("recorded_by", sa.String(), nullable=True), sa.Column("void_reason", sa.String(), nullable=True))
    op.create_index("ix_invoices_application_id", "invoices", ["application_id"])
    if op.get_bind().dialect.name != "postgresql": return
    STAFF = "app_role() IN ('admin','authority','assessor','reviewer')"; SYSTEM = "app_role() = 'system'"
    for t in ("fee_schedules", "invoices"): op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY fee_schedules_select ON fee_schedules FOR SELECT USING (app_role() <> '')")
    for op_, clause in (("insert", "WITH CHECK"), ("update", "USING"), ("delete", "USING")):
        extra = " WITH CHECK (app_role() IN ('admin','system'))" if op_ == "update" else ""
        op.execute(f"CREATE POLICY fee_schedules_{op_} ON fee_schedules FOR {op_.upper()} {clause} (app_role() IN ('admin','system')){extra}")
    vis = "EXISTS (SELECT 1 FROM applications p WHERE p.id = invoices.application_id)"          # applications are themselves row-secured
    op.execute(f"CREATE POLICY invoices_select ON invoices FOR SELECT USING ({SYSTEM} OR {STAFF} OR (app_role() IN ('owner','consultant') AND {vis}))")
    wr = f"{SYSTEM} OR app_role() IN ('admin','authority')"
    op.execute(f"CREATE POLICY invoices_insert ON invoices FOR INSERT WITH CHECK ({wr})"); op.execute(f"CREATE POLICY invoices_update ON invoices FOR UPDATE USING ({wr}) WITH CHECK ({wr})")
    op.execute(f"CREATE POLICY invoices_delete ON invoices FOR DELETE USING (app_role() = 'admin')")


def downgrade():
    op.drop_table("invoices"); op.drop_table("fee_schedules")
