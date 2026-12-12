"""MFA (TOTP), server-side sessions for token revocation, login attempt log for rate limiting.

Revision ID: 0008
Revises: 0007
"""
from alembic import op
import sqlalchemy as sa

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("users") as b:
        b.add_column(sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()))
        b.add_column(sa.Column("mfa_enabled", sa.Boolean(), nullable=False, server_default=sa.false()))
        b.add_column(sa.Column("mfa_secret_enc", sa.String()))
        b.add_column(sa.Column("mfa_pending_enc", sa.String()))
        b.add_column(sa.Column("mfa_last_step", sa.Integer(), server_default="0"))
        b.add_column(sa.Column("recovery_hashes", sa.JSON()))
        b.add_column(sa.Column("password_changed_at", sa.DateTime()))
        b.add_column(sa.Column("sessions_valid_after", sa.Integer(), server_default="0"))
    op.create_table("auth_sessions",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("jti", sa.String()),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", name="fk_auth_sessions_user_id_users")),
        sa.Column("created", sa.DateTime()), sa.Column("expires", sa.DateTime()), sa.Column("last_seen", sa.DateTime()),
        sa.Column("revoked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("ip", sa.String()), sa.Column("user_agent", sa.String()))
    op.create_index("ix_auth_sessions_jti", "auth_sessions", ["jti"], unique=True)
    op.create_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"])
    op.create_table("login_attempts",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("email", sa.String()), sa.Column("ip", sa.String()),
        sa.Column("at", sa.DateTime()), sa.Column("ok", sa.Boolean()))
    for c in ("email", "ip", "at"): op.create_index(f"ix_login_attempts_{c}", "login_attempts", [c])
    if op.get_bind().dialect.name != "postgresql": return
    for t in ("auth_sessions", "login_attempts"):
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
    # sessions: the sign-in code (role 'auth'), system and admins (to end a disabled user's sessions) manage them; a signed-in user sees and ends their own
    op.execute("CREATE POLICY auth_sessions_all ON auth_sessions FOR ALL USING (app_role() IN ('auth','system','admin') OR user_id = app_uid()) "
               "WITH CHECK (app_role() IN ('auth','system','admin') OR user_id = app_uid())")
    op.execute("CREATE POLICY login_attempts_all ON login_attempts FOR ALL USING (app_role() IN ('auth','system')) WITH CHECK (app_role() IN ('auth','system'))")
    op.execute("CREATE POLICY login_attempts_admin ON login_attempts FOR SELECT USING (app_role() = 'admin')")
    # users may now update their own row (MFA enrolment, password change); the sign-in code updates replay counters / recovery codes
    op.execute("DROP POLICY users_update ON users")
    op.execute("CREATE POLICY users_update ON users FOR UPDATE USING (app_role() IN ('system','admin','auth') OR id = app_uid()) "
               "WITH CHECK (app_role() IN ('system','admin','auth') OR id = app_uid())")


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP POLICY users_update ON users")
        op.execute("CREATE POLICY users_update ON users FOR UPDATE USING (app_role() IN ('system','admin')) WITH CHECK (app_role() IN ('system','admin'))")
        for t in ("auth_sessions", "login_attempts"):
            for p in ("all", "admin"): op.execute(f"DROP POLICY IF EXISTS {t}_{p} ON {t}")
    op.drop_table("login_attempts"); op.drop_table("auth_sessions")
    with op.batch_alter_table("users") as b:
        for c in ("sessions_valid_after", "password_changed_at", "recovery_hashes", "mfa_last_step", "mfa_pending_enc", "mfa_secret_enc", "mfa_enabled", "is_active"): b.drop_column(c)
