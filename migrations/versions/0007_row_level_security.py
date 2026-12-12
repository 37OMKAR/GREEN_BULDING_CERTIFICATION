"""PostgreSQL row-level security: tenant isolation enforced by the database (ORG-005).

The app sets three transaction-local settings per request (see app/models.py set_ctx):
  app.role  admin | authority | assessor | reviewer | owner | consultant | auth | verify | system | '' (none)
  app.org_id, app.uid
Applicants (owner/consultant) only see rows that belong to their organisation. Staff roles can read across organisations;
what they may WRITE is limited per table. Unknown or missing context sees nothing.
RLS does not apply to superusers: the application must connect as an ordinary role (see scripts/db_roles.sql).

Revision ID: 0007
Revises: 0006
"""
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

STAFF = "app_role() IN ('admin','authority','assessor','reviewer')"
SYSTEM = "app_role() = 'system'"
ADMIN = "app_role() = 'admin'"

# table -> (applicant condition, staff may write?, applicants may write?, extra read condition)
EXISTS = lambda parent, fk, pk="id": f"EXISTS (SELECT 1 FROM {parent} p WHERE p.{pk} = {{t}}.{fk})"
TENANT = {
    "buildings":           ("{t}.org_id = app_org()", False, True, "app_role() = 'verify'"),
    "campuses":            ("{t}.org_id = app_org()", False, True, None),
    "applications":        (EXISTS("buildings", "building_id"), True, True, "app_role() = 'verify'"),
    "assessments":         (EXISTS("applications", "application_id"), True, True, None),
    "evidence":            (EXISTS("applications", "application_id"), True, True, None),
    "evidence_versions":   (EXISTS("evidence", "evidence_id"), True, True, None),
    "observations":        (EXISTS("applications", "application_id"), True, True, None),
    "observation_messages": (EXISTS("observations", "observation_id"), True, True, None),
    "score_versions":      (EXISTS("applications", "application_id"), True, True, None),
    "app_status_history":  (EXISTS("applications", "application_id"), True, True, None),
    "certificates":        (EXISTS("applications", "application_id"), True, False, "app_role() = 'verify'"),
    "cert_status_history": (EXISTS("certificates", "certificate_number", "number"), True, False, None),
    "attachments":         (EXISTS("buildings", "building_id"), True, True, None),
    "inspections":         (EXISTS("buildings", "building_id"), True, True, None),
    "non_conformances":    (EXISTS("buildings", "building_id"), True, True, None),
    "site_boundaries":     (EXISTS("buildings", "building_id"), False, True, None),
    "climate_indicators":  (EXISTS("buildings", "building_id"), True, True, None),
    "calc_results":        (EXISTS("buildings", "building_id"), True, True, None),
    "building_floors":     (EXISTS("buildings", "building_id"), False, True, None),
    "building_changes":    (EXISTS("buildings", "building_id"), False, True, None),
    "building_ownership":  (EXISTS("buildings", "building_id"), False, True, None),
}
REFERENCE = ["frameworks", "framework_versions", "credits", "emission_factors"]   # readable by every signed-in role; written by admin only
VERIFY_READ = {"orgs": None, "frameworks": None, "framework_versions": None}      # public verification page reads these


def upgrade():
    if op.get_bind().dialect.name != "postgresql": return
    op.execute("CREATE FUNCTION app_role() RETURNS text LANGUAGE sql STABLE AS $$ SELECT coalesce(nullif(current_setting('app.role', true), ''), 'none') $$")
    op.execute("CREATE FUNCTION app_org() RETURNS integer LANGUAGE sql STABLE AS $$ SELECT nullif(current_setting('app.org_id', true), '')::integer $$")
    op.execute("CREATE FUNCTION app_uid() RETURNS integer LANGUAGE sql STABLE AS $$ SELECT nullif(current_setting('app.uid', true), '')::integer $$")

    def enable(t):
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")       # applies to the table owner too (superusers still bypass)

    def policies(t, select, write):
        op.execute(f"CREATE POLICY {t}_select ON {t} FOR SELECT USING ({select})")
        op.execute(f"CREATE POLICY {t}_insert ON {t} FOR INSERT WITH CHECK ({write})")
        op.execute(f"CREATE POLICY {t}_update ON {t} FOR UPDATE USING ({write}) WITH CHECK ({write})")
        op.execute(f"CREATE POLICY {t}_delete ON {t} FOR DELETE USING ({write})")

    for t, (cond, staff_write, app_write, extra) in TENANT.items():
        # applicant rule only for applicant roles: otherwise a role that can read a parent (e.g. 'verify' reading applications)
        # would inherit read access to every child table through the EXISTS check
        cond = f"app_role() IN ('owner','consultant') AND {cond.format(t=t)}"; enable(t)
        sel = f"{SYSTEM} OR {STAFF} OR ({cond})" + (f" OR ({extra})" if extra else "")
        wr = f"{SYSTEM} OR " + (STAFF if staff_write else ADMIN) + (f" OR ({cond})" if app_write else "")
        policies(t, sel, wr)

    # organisations and users
    enable("orgs")
    policies("orgs", f"{SYSTEM} OR {STAFF} OR id = app_org() OR app_role() = 'verify'", f"{SYSTEM} OR {ADMIN}")
    enable("users")
    policies("users", f"{SYSTEM} OR {STAFF} OR app_role() = 'auth' OR org_id = app_org() OR id = app_uid()", f"{SYSTEM} OR {ADMIN}")
    # notifications: you only ever read your own; anyone signed in may create one for someone else
    enable("notifications")
    op.execute(f"CREATE POLICY notifications_select ON notifications FOR SELECT USING ({SYSTEM} OR user_id = app_uid())")
    op.execute("CREATE POLICY notifications_insert ON notifications FOR INSERT WITH CHECK (app_role() <> 'none')")
    op.execute(f"CREATE POLICY notifications_update ON notifications FOR UPDATE USING ({SYSTEM} OR user_id = app_uid() OR {ADMIN}) WITH CHECK ({SYSTEM} OR user_id = app_uid() OR {ADMIN})")
    op.execute(f"CREATE POLICY notifications_delete ON notifications FOR DELETE USING ({SYSTEM} OR {ADMIN})")
    # audit: every signed-in role appends, only oversight roles read (immutability is enforced by trigger)
    enable("audit")
    op.execute("CREATE POLICY audit_insert ON audit FOR INSERT WITH CHECK (app_role() <> 'none')")
    op.execute(f"CREATE POLICY audit_select ON audit FOR SELECT USING ({SYSTEM} OR app_role() IN ('admin','authority'))")
    op.execute(f"CREATE POLICY audit_update ON audit FOR UPDATE USING ({SYSTEM} OR {ADMIN}) WITH CHECK ({SYSTEM} OR {ADMIN})")
    op.execute(f"CREATE POLICY audit_delete ON audit FOR DELETE USING ({SYSTEM} OR {ADMIN})")
    # reference data
    for t in REFERENCE:
        enable(t)
        read = "app_role() <> 'none'" if t not in VERIFY_READ else "app_role() <> 'none'"
        policies(t, read, f"{SYSTEM} OR {ADMIN}")


def downgrade():
    if op.get_bind().dialect.name != "postgresql": return
    tables = list(TENANT) + ["orgs", "users", "notifications", "audit"] + REFERENCE
    for t in tables:
        for suffix in ("select", "insert", "update", "delete"): op.execute(f"DROP POLICY IF EXISTS {t}_{suffix} ON {t}")
        op.execute(f"ALTER TABLE {t} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} DISABLE ROW LEVEL SECURITY")
    for f in ("app_uid", "app_org", "app_role"): op.execute(f"DROP FUNCTION IF EXISTS {f}()")
