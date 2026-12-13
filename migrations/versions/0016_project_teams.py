"""Project teams: cross-organisation access to a single building, enforced in the database.

Revision ID: 0016
Revises: 0015
"""
from alembic import op
import sqlalchemy as sa

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("project_members", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("building_id", sa.Integer(), sa.ForeignKey("buildings.id", name="fk_project_members_building_id_buildings")),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", name="fk_project_members_user_id_users")),
        sa.Column("access", sa.String()), sa.Column("added_by", sa.String()), sa.Column("added_at", sa.DateTime()),
        sa.UniqueConstraint("building_id", "user_id", name="uq_project_members_building_user"))
    op.create_index("ix_project_members_building_id", "project_members", ["building_id"])
    op.create_index("ix_project_members_user_id", "project_members", ["user_id"])
    if op.get_bind().dialect.name != "postgresql": return
    # SECURITY DEFINER lookups read project_members without triggering its own policy (which refers back to buildings): no policy recursion.
    # project_members is therefore ENABLE (not FORCE) row-level security: the table owner, whom these functions run as, is exempt; the app role is not.
    for name, extra in (("app_member", ""), ("app_manages", " AND m.access = 'manage'")):
        op.execute(f"CREATE FUNCTION {name}(bid integer) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS "
                   f"$$ SELECT EXISTS (SELECT 1 FROM project_members m WHERE m.building_id = bid AND m.user_id = app_uid(){extra}) $$")
    op.execute("ALTER TABLE project_members ENABLE ROW LEVEL SECURITY")
    sel = ("app_role() IN ('system','admin','authority','assessor','reviewer') OR user_id = app_uid() OR app_manages(building_id) OR "
           "(app_role() IN ('owner','consultant') AND EXISTS (SELECT 1 FROM buildings p WHERE p.id = project_members.building_id AND p.org_id = app_org()))")
    wr = ("app_role() IN ('system','admin') OR user_id = app_uid() OR app_manages(building_id) OR "
          "(app_role() IN ('owner','consultant') AND EXISTS (SELECT 1 FROM buildings p WHERE p.id = project_members.building_id AND p.org_id = app_org()))")
    op.execute(f"CREATE POLICY project_members_select ON project_members FOR SELECT USING ({sel})")
    op.execute(f"CREATE POLICY project_members_insert ON project_members FOR INSERT WITH CHECK (app_role() IN ('system','admin') OR app_manages(building_id) OR (app_role() IN ('owner','consultant') AND EXISTS (SELECT 1 FROM buildings p WHERE p.id = project_members.building_id AND p.org_id = app_org())))")
    op.execute(f"CREATE POLICY project_members_update ON project_members FOR UPDATE USING ({wr}) WITH CHECK ({wr})")
    op.execute(f"CREATE POLICY project_members_delete ON project_members FOR DELETE USING ({wr})")
    # buildings: applicants now also see buildings they were added to; every child table reaches buildings through EXISTS, so it follows
    for x in ("select", "insert", "update", "delete"): op.execute(f"DROP POLICY buildings_{x} ON buildings")
    STAFF = "app_role() IN ('admin','authority','assessor','reviewer')"; SYSTEM = "app_role() = 'system'"
    cond = "app_role() IN ('owner','consultant') AND (buildings.org_id = app_org() OR app_member(buildings.id))"
    sel = f"{SYSTEM} OR {STAFF} OR ({cond}) OR (app_role() = 'verify')"
    wr = f"{SYSTEM} OR app_role() = 'admin' OR ({cond})"
    op.execute(f"CREATE POLICY buildings_select ON buildings FOR SELECT USING ({sel})")
    op.execute(f"CREATE POLICY buildings_insert ON buildings FOR INSERT WITH CHECK ({wr})")
    op.execute(f"CREATE POLICY buildings_update ON buildings FOR UPDATE USING ({wr}) WITH CHECK ({wr})")
    op.execute(f"CREATE POLICY buildings_delete ON buildings FOR DELETE USING ({wr})")
    # organisations: also the owner of a building you were added to (certificate pages show it)
    op.execute("DROP POLICY orgs_select ON orgs")
    op.execute(f"CREATE POLICY orgs_select ON orgs FOR SELECT USING ({SYSTEM} OR {STAFF} OR id = app_org() OR app_role() = 'verify' OR "
               "EXISTS (SELECT 1 FROM buildings b WHERE b.org_id = orgs.id AND app_member(b.id)))")


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        STAFF = "app_role() IN ('admin','authority','assessor','reviewer')"; SYSTEM = "app_role() = 'system'"
        for x in ("select", "insert", "update", "delete"): op.execute(f"DROP POLICY buildings_{x} ON buildings")
        cond = "app_role() IN ('owner','consultant') AND buildings.org_id = app_org()"
        sel = f"{SYSTEM} OR {STAFF} OR ({cond}) OR (app_role() = 'verify')"; wr = f"{SYSTEM} OR app_role() = 'admin' OR ({cond})"
        op.execute(f"CREATE POLICY buildings_select ON buildings FOR SELECT USING ({sel})")
        op.execute(f"CREATE POLICY buildings_insert ON buildings FOR INSERT WITH CHECK ({wr})")
        op.execute(f"CREATE POLICY buildings_update ON buildings FOR UPDATE USING ({wr}) WITH CHECK ({wr})")
        op.execute(f"CREATE POLICY buildings_delete ON buildings FOR DELETE USING ({wr})")
        op.execute("DROP POLICY orgs_select ON orgs")
        op.execute(f"CREATE POLICY orgs_select ON orgs FOR SELECT USING ({SYSTEM} OR {STAFF} OR id = app_org() OR app_role() = 'verify')")
        for x in ("select", "insert", "update", "delete"): op.execute(f"DROP POLICY IF EXISTS project_members_{x} ON project_members")
        op.execute("DROP FUNCTION app_manages(integer)"); op.execute("DROP FUNCTION app_member(integer)")
    op.drop_table("project_members")
