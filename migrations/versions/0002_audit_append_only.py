"""Make the audit table append-only at database level (ADM-001/ADM-003).

Revision ID: 0002
Revises: 0001
"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    if op.get_bind().dialect.name != "postgresql": return
    op.execute("""
        CREATE FUNCTION audit_no_change() RETURNS trigger AS $$
        BEGIN RAISE EXCEPTION 'audit log is append-only'; END; $$ LANGUAGE plpgsql;
    """)
    op.execute("CREATE TRIGGER audit_immutable BEFORE UPDATE OR DELETE ON audit FOR EACH ROW EXECUTE FUNCTION audit_no_change();")
    op.execute("CREATE TRIGGER audit_no_truncate BEFORE TRUNCATE ON audit FOR EACH STATEMENT EXECUTE FUNCTION audit_no_change();")


def downgrade():
    if op.get_bind().dialect.name != "postgresql": return
    op.execute("DROP TRIGGER IF EXISTS audit_no_truncate ON audit; DROP TRIGGER IF EXISTS audit_immutable ON audit; DROP FUNCTION IF EXISTS audit_no_change();")
