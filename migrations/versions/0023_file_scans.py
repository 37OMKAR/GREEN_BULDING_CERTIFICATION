"""Malware-scan verdict per stored file.

Revision ID: 0023
Revises: 0022
"""
from alembic import op
import sqlalchemy as sa

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("file_scans", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("sha256", sa.String()), sa.Column("size", sa.Integer(), nullable=True),
        sa.Column("status", sa.String()), sa.Column("detail", sa.String(), nullable=True), sa.Column("engine", sa.String(), nullable=True),
        sa.Column("first_seen", sa.DateTime()), sa.Column("scanned_at", sa.DateTime()), sa.Column("purged", sa.Boolean(), nullable=False, server_default="0"))
    op.create_index("ix_file_scans_sha256", "file_scans", ["sha256"], unique=True); op.create_index("ix_file_scans_status", "file_scans", ["status"])
    if op.get_bind().dialect.name != "postgresql": return
    op.execute("ALTER TABLE file_scans ENABLE ROW LEVEL SECURITY"); op.execute("ALTER TABLE file_scans FORCE ROW LEVEL SECURITY")
    # any signed-in role records a verdict for what it uploads and reads it when downloading; only the system and administrators change or remove one
    op.execute("CREATE POLICY file_scans_select ON file_scans FOR SELECT USING (app_role() <> 'none')")
    op.execute("CREATE POLICY file_scans_insert ON file_scans FOR INSERT WITH CHECK (app_role() <> 'none')")
    op.execute("CREATE POLICY file_scans_change ON file_scans FOR UPDATE USING (app_role() IN ('system','admin')) WITH CHECK (app_role() IN ('system','admin'))")
    op.execute("CREATE POLICY file_scans_delete ON file_scans FOR DELETE USING (app_role() IN ('system','admin'))")


def downgrade():
    op.drop_table("file_scans")
