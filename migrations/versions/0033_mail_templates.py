"""Admin-editable e-mail templates per notification kind.

Revision ID: 0033
Revises: 0032
"""
from alembic import op
import sqlalchemy as sa

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("mail_templates", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("kind", sa.String(), nullable=False), sa.Column("subject", sa.String()),
        sa.Column("body", sa.Text()), sa.Column("updated_by", sa.String()), sa.Column("updated", sa.DateTime()), sa.UniqueConstraint("kind", name="uq_mail_templates_kind"))
    if op.get_bind().dialect.name != "postgresql": return
    op.execute("ALTER TABLE mail_templates ENABLE ROW LEVEL SECURITY"); op.execute("ALTER TABLE mail_templates FORCE ROW LEVEL SECURITY")
    for op_, clause in (("select", "USING"), ("insert", "WITH CHECK"), ("update", "USING"), ("delete", "USING")):
        extra = " WITH CHECK (app_role() IN ('admin','system'))" if op_ == "update" else ""
        op.execute(f"CREATE POLICY mail_templates_{op_} ON mail_templates FOR {op_.upper()} {clause} (app_role() IN ('admin','system')){extra}")


def downgrade():
    op.drop_table("mail_templates")
