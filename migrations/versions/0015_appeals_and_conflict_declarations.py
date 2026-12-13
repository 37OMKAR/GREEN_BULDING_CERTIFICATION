"""Appeals / reassessment and assessor conflict-of-interest declarations.

Revision ID: 0015
Revises: 0014
"""
from alembic import op
import sqlalchemy as sa

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("appeals", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", name="fk_appeals_application_id_applications")),
        sa.Column("filed_by", sa.String()), sa.Column("reason", sa.Text()), sa.Column("filed_at", sa.DateTime()), sa.Column("status", sa.String()),
        sa.Column("original_assessor_id", sa.Integer()), sa.Column("decided_by", sa.String()), sa.Column("decision_note", sa.Text()), sa.Column("decided_at", sa.DateTime()))
    op.create_index("ix_appeals_application_id", "appeals", ["application_id"])
    op.create_table("coi_declarations", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", name="fk_coi_declarations_application_id_applications")),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", name="fk_coi_declarations_user_id_users")),
        sa.Column("conflict", sa.Boolean()), sa.Column("note", sa.Text()), sa.Column("at", sa.DateTime()),
        sa.UniqueConstraint("application_id", "user_id", name="uq_coi_application_user"))
    op.create_index("ix_coi_declarations_application_id", "coi_declarations", ["application_id"])
    if op.get_bind().dialect.name != "postgresql": return
    EX = "EXISTS (SELECT 1 FROM applications p WHERE p.id = {t}.application_id)"
    for t, applicant_write in (("appeals", True), ("coi_declarations", False)):
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        cond = EX.format(t=t)
        sel = f"app_role() IN ('system','admin','authority','assessor','reviewer') OR (app_role() IN ('owner','consultant') AND {cond})"
        wr = "app_role() IN ('system','admin','authority','assessor')" + (f" OR (app_role() IN ('owner','consultant') AND {cond})" if applicant_write else "")
        op.execute(f"CREATE POLICY {t}_select ON {t} FOR SELECT USING ({sel})")
        op.execute(f"CREATE POLICY {t}_insert ON {t} FOR INSERT WITH CHECK ({wr})")
        op.execute(f"CREATE POLICY {t}_update ON {t} FOR UPDATE USING ({wr}) WITH CHECK ({wr})")
        op.execute(f"CREATE POLICY {t}_delete ON {t} FOR DELETE USING (app_role() IN ('system','admin'))")


def downgrade():
    for t in ("coi_declarations", "appeals"):
        if op.get_bind().dialect.name == "postgresql":
            for x in ("select", "insert", "update", "delete"): op.execute(f"DROP POLICY IF EXISTS {t}_{x} ON {t}")
        op.drop_table(t)
