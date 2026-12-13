"""Occupant comfort surveys.

Revision ID: 0026
Revises: 0025
"""
from alembic import op
import sqlalchemy as sa

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("surveys", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("building_id", sa.Integer(), sa.ForeignKey("buildings.id", name="fk_surveys_building_id_buildings")),
        sa.Column("title", sa.String()), sa.Column("token", sa.String()), sa.Column("status", sa.String()), sa.Column("zones", sa.JSON(), nullable=True),
        sa.Column("min_responses", sa.Integer()), sa.Column("created_by", sa.String()), sa.Column("created", sa.DateTime()))
    op.create_index("ix_surveys_building_id", "surveys", ["building_id"]); op.create_index("ix_surveys_token", "surveys", ["token"], unique=True)
    op.create_table("survey_responses", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("survey_id", sa.Integer(), sa.ForeignKey("surveys.id", name="fk_survey_responses_survey_id_surveys")),
        sa.Column("zone", sa.String(), nullable=True), sa.Column("scores", sa.JSON()), sa.Column("comment", sa.String(), nullable=True),
        sa.Column("client", sa.String(), nullable=True), sa.Column("created", sa.DateTime()))
    op.create_index("ix_survey_responses_survey_id", "survey_responses", ["survey_id"]); op.create_index("ix_survey_responses_client", "survey_responses", ["client"])
    if op.get_bind().dialect.name != "postgresql": return
    STAFF = "app_role() IN ('admin','authority','assessor','reviewer')"; SYSTEM = "app_role() = 'system'"
    cond = "EXISTS (SELECT 1 FROM buildings p WHERE p.id = surveys.building_id)"
    op.execute("ALTER TABLE surveys ENABLE ROW LEVEL SECURITY"); op.execute("ALTER TABLE surveys FORCE ROW LEVEL SECURITY")
    sel = f"{SYSTEM} OR {STAFF} OR (app_role() IN ('owner','consultant') AND {cond})"; wr = f"{SYSTEM} OR app_role() = 'admin' OR (app_role() IN ('owner','consultant') AND {cond})"
    op.execute(f"CREATE POLICY surveys_select ON surveys FOR SELECT USING ({sel})"); op.execute(f"CREATE POLICY surveys_insert ON surveys FOR INSERT WITH CHECK ({wr})")
    op.execute(f"CREATE POLICY surveys_update ON surveys FOR UPDATE USING ({wr}) WITH CHECK ({wr})"); op.execute(f"CREATE POLICY surveys_delete ON surveys FOR DELETE USING ({wr})")
    rc = "EXISTS (SELECT 1 FROM surveys s WHERE s.id = survey_responses.survey_id)"      # surveys is itself row-secured
    op.execute("ALTER TABLE survey_responses ENABLE ROW LEVEL SECURITY"); op.execute("ALTER TABLE survey_responses FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY survey_responses_select ON survey_responses FOR SELECT USING ({SYSTEM} OR ({STAFF} AND {rc}) OR (app_role() IN ('owner','consultant') AND {rc}))")
    op.execute(f"CREATE POLICY survey_responses_insert ON survey_responses FOR INSERT WITH CHECK ({SYSTEM})")
    op.execute(f"CREATE POLICY survey_responses_delete ON survey_responses FOR DELETE USING ({SYSTEM} OR app_role() = 'admin')")


def downgrade():
    op.drop_table("survey_responses"); op.drop_table("surveys")
