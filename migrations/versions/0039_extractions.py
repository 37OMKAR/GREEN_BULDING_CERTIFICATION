"""Stored document extraction records with human-decided credit suggestions.

Revision ID: 0039
Revises: 0038
"""
from alembic import op
import sqlalchemy as sa

revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("extractions", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("evidence_id", sa.Integer(), sa.ForeignKey("evidence.id", name="fk_extractions_evidence_id_evidence"), nullable=True),
        sa.Column("version_id", sa.Integer(), nullable=True), sa.Column("sha256", sa.String()), sa.Column("engine", sa.String()), sa.Column("status", sa.String()),
        sa.Column("words", sa.Integer(), nullable=True), sa.Column("text", sa.Text(), nullable=True), sa.Column("figures", sa.JSON(), nullable=True),
        sa.Column("expiry_candidates", sa.JSON(), nullable=True), sa.Column("suggestions", sa.JSON(), nullable=True), sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(), nullable=True), sa.Column("created", sa.DateTime()))
    op.create_index("ix_extractions_evidence_id", "extractions", ["evidence_id"])
    if op.get_bind().dialect.name != "postgresql": return
    STAFF = "app_role() IN ('admin','authority','assessor','reviewer')"; SYSTEM = "app_role() = 'system'"
    t = "extractions"; cond = f"EXISTS (SELECT 1 FROM evidence p WHERE p.id = {t}.evidence_id)"
    op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
    sel = f"{SYSTEM} OR {STAFF} OR (app_role() IN ('owner','consultant') AND {cond})"; wr = f"{SYSTEM} OR app_role() IN ('admin','assessor','reviewer') OR (app_role() IN ('owner','consultant') AND {cond})"
    op.execute(f"CREATE POLICY {t}_select ON {t} FOR SELECT USING ({sel})"); op.execute(f"CREATE POLICY {t}_insert ON {t} FOR INSERT WITH CHECK ({wr})")
    op.execute(f"CREATE POLICY {t}_update ON {t} FOR UPDATE USING ({wr}) WITH CHECK ({wr})"); op.execute(f"CREATE POLICY {t}_delete ON {t} FOR DELETE USING (app_role() = 'admin')")
    # organisation owners/consultants may edit their own organisation's registration profile (previously admin-only)
    own = f"{SYSTEM} OR app_role() = 'admin' OR (app_role() IN ('owner','consultant') AND id = app_org())"
    op.execute("DROP POLICY orgs_update ON orgs"); op.execute(f"CREATE POLICY orgs_update ON orgs FOR UPDATE USING ({own}) WITH CHECK ({own})")


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        a = "app_role() = 'system' OR app_role() = 'admin'"
        op.execute("DROP POLICY orgs_update ON orgs"); op.execute(f"CREATE POLICY orgs_update ON orgs FOR UPDATE USING ({a}) WITH CHECK ({a})")
    op.drop_table("extractions")
