"""Custom roles: a base role plus a list of denied capabilities (restrict-only).

Revision ID: 0034
Revises: 0033
"""
from alembic import op
import sqlalchemy as sa

revision = "0034"
down_revision = "0033"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("custom_roles", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("name", sa.String(), nullable=False), sa.Column("base_role", sa.String(), nullable=False),
        sa.Column("denied", sa.JSON(), nullable=True), sa.Column("description", sa.Text()), sa.Column("created_by", sa.String()), sa.Column("created", sa.DateTime()),
        sa.UniqueConstraint("name", name="uq_custom_roles_name"))
    with op.batch_alter_table("users") as b:
        b.add_column(sa.Column("custom_role_id", sa.Integer(), nullable=True))
        b.create_foreign_key("fk_users_custom_role_id_custom_roles", "custom_roles", ["custom_role_id"], ["id"])
    if op.get_bind().dialect.name != "postgresql": return
    op.execute("ALTER TABLE custom_roles ENABLE ROW LEVEL SECURITY"); op.execute("ALTER TABLE custom_roles FORCE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY custom_roles_select ON custom_roles FOR SELECT USING (app_role() <> '')")
    for op_, clause in (("insert", "WITH CHECK"), ("update", "USING"), ("delete", "USING")):
        extra = " WITH CHECK (app_role() IN ('admin','system'))" if op_ == "update" else ""
        op.execute(f"CREATE POLICY custom_roles_{op_} ON custom_roles FOR {op_.upper()} {clause} (app_role() IN ('admin','system')){extra}")


def downgrade():
    with op.batch_alter_table("users") as b:
        b.drop_constraint("fk_users_custom_role_id_custom_roles", type_="foreignkey"); b.drop_column("custom_role_id")
    op.drop_table("custom_roles")
