"""Credit work plan: who takes care of each credit of an application, by when, and how far it is.
The applicant side's internal planning: assessors, reviewers, authorities and regulators cannot read it.

Revision ID: 0049
Revises: 0048
"""
from alembic import op
import sqlalchemy as sa

revision = "0049"
down_revision = "0048"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("credit_tasks", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", name="fk_credit_tasks_application_id_applications"), nullable=False),
        sa.Column("credit_code", sa.String(), nullable=False),
        sa.Column("assignee_id", sa.Integer(), sa.ForeignKey("users.id", name="fk_credit_tasks_assignee_id_users"), nullable=True),
        sa.Column("assigned_by", sa.Integer(), sa.ForeignKey("users.id", name="fk_credit_tasks_assigned_by_users"), nullable=True),
        sa.Column("due", sa.String(), nullable=True), sa.Column("status", sa.String(), nullable=False, server_default="not_started"),
        sa.Column("note", sa.Text(), nullable=True), sa.Column("updated_by", sa.String(), nullable=True), sa.Column("updated", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("application_id", "credit_code", name="uq_credit_tasks_application_id_credit_code"))
    op.create_index("ix_credit_tasks_application_id", "credit_tasks", ["application_id"])
    op.create_index("ix_credit_tasks_assignee_id", "credit_tasks", ["assignee_id"])
    if op.get_bind().dialect.name != "postgresql": return
    t = "credit_tasks"
    # applications has its own policy, so EXISTS only finds the applications this organisation or project team may see
    rule = f"app_role() IN ('system','admin') OR (app_role() IN ('owner','consultant') AND EXISTS (SELECT 1 FROM applications p WHERE p.id = {t}.application_id))"
    op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY {t}_select ON {t} FOR SELECT USING ({rule})"); op.execute(f"CREATE POLICY {t}_insert ON {t} FOR INSERT WITH CHECK ({rule})")
    op.execute(f"CREATE POLICY {t}_update ON {t} FOR UPDATE USING ({rule}) WITH CHECK ({rule})"); op.execute(f"CREATE POLICY {t}_delete ON {t} FOR DELETE USING ({rule})")


def downgrade():
    op.drop_table("credit_tasks")
