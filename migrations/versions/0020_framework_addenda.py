"""Framework addenda and effective dates.

Revision ID: 0020
Revises: 0019
"""
from alembic import op
import sqlalchemy as sa

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("framework_versions") as b:
        b.add_column(sa.Column("effective_from", sa.String(), nullable=True)); b.add_column(sa.Column("effective_until", sa.String(), nullable=True))
        b.add_column(sa.Column("parent_version_id", sa.Integer(), nullable=True))
        b.create_foreign_key("fk_framework_versions_parent_version_id_framework_versions", "framework_versions", ["parent_version_id"], ["id"])
    op.create_table("framework_addenda", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("base_version_id", sa.Integer(), sa.ForeignKey("framework_versions.id", name="fk_framework_addenda_base_version_id_framework_versions")), sa.Column("number", sa.Integer()),
        sa.Column("title", sa.String()), sa.Column("rationale", sa.Text()), sa.Column("effective_from", sa.String()), sa.Column("changes", sa.JSON()), sa.Column("status", sa.String()),
        sa.Column("result_version_id", sa.Integer(), sa.ForeignKey("framework_versions.id", name="fk_framework_addenda_result_version_id_framework_versions"), nullable=True),
        sa.Column("created_by", sa.String()), sa.Column("created", sa.DateTime()), sa.Column("published_by", sa.String(), nullable=True), sa.Column("published_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("base_version_id", "number", name="uq_framework_addenda_base_number"))
    op.create_index("ix_framework_addenda_base_version_id", "framework_addenda", ["base_version_id"])
    if op.get_bind().dialect.name != "postgresql": return
    t = "framework_addenda"; SYSTEM = "app_role() = 'system'"; ADMIN = "app_role() = 'admin'"
    op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY {t}_select ON {t} FOR SELECT USING (app_role() <> 'none')")
    for x, c in (("insert", "WITH CHECK"), ):
        op.execute(f"CREATE POLICY {t}_{x} ON {t} FOR INSERT WITH CHECK ({SYSTEM} OR {ADMIN})")
    op.execute(f"CREATE POLICY {t}_update ON {t} FOR UPDATE USING ({SYSTEM} OR {ADMIN}) WITH CHECK ({SYSTEM} OR {ADMIN})")
    op.execute(f"CREATE POLICY {t}_delete ON {t} FOR DELETE USING ({SYSTEM} OR {ADMIN})")


def downgrade():
    op.drop_table("framework_addenda")
    with op.batch_alter_table("framework_versions") as b:
        b.drop_constraint("fk_framework_versions_parent_version_id_framework_versions", type_="foreignkey")
        b.drop_column("parent_version_id"); b.drop_column("effective_until"); b.drop_column("effective_from")
