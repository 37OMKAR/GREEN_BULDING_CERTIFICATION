"""E-mail outbox, invite / reset tokens, scheduler job state, notification preferences.

Revision ID: 0017
Revises: 0016
"""
from alembic import op
import sqlalchemy as sa

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("email_notifications", sa.Boolean(), nullable=False, server_default="1"))
    op.add_column("users", sa.Column("email_muted", sa.JSON(), nullable=True))
    op.create_table("email_outbox", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", name="fk_email_outbox_user_id_users"), nullable=True),
        sa.Column("to_email", sa.String()), sa.Column("subject", sa.String()), sa.Column("body", sa.Text()), sa.Column("kind", sa.String()),
        sa.Column("status", sa.String()), sa.Column("attempts", sa.Integer()), sa.Column("last_error", sa.Text()),
        sa.Column("next_attempt", sa.DateTime()), sa.Column("created", sa.DateTime()), sa.Column("sent_at", sa.DateTime(), nullable=True),
        sa.Column("dedupe", sa.String(), nullable=True), sa.UniqueConstraint("dedupe"))
    op.create_index("ix_email_outbox_status", "email_outbox", ["status"])
    op.create_table("auth_tokens", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", name="fk_auth_tokens_user_id_users")),
        sa.Column("kind", sa.String()), sa.Column("token_hash", sa.String()), sa.Column("expires", sa.DateTime()),
        sa.Column("used_at", sa.DateTime(), nullable=True), sa.Column("created", sa.DateTime()), sa.UniqueConstraint("token_hash"))
    op.create_index("ix_auth_tokens_user_id", "auth_tokens", ["user_id"])
    op.create_table("job_runs", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("name", sa.String()),
        sa.Column("next_due", sa.DateTime()), sa.Column("locked_until", sa.DateTime(), nullable=True),
        sa.Column("last_started", sa.DateTime(), nullable=True), sa.Column("last_finished", sa.DateTime(), nullable=True),
        sa.Column("last_status", sa.String(), nullable=True), sa.Column("last_detail", sa.Text(), nullable=True), sa.UniqueConstraint("name"))
    if op.get_bind().dialect.name != "postgresql": return
    for t in ("email_outbox", "auth_tokens", "job_runs"):
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
    # outbox: any signed-in role may queue a mail (a notification for someone else); only system and admins read or deliver
    op.execute("CREATE POLICY email_outbox_insert ON email_outbox FOR INSERT WITH CHECK (app_role() <> 'none')")
    op.execute("CREATE POLICY email_outbox_select ON email_outbox FOR SELECT USING (app_role() IN ('system','admin'))")
    op.execute("CREATE POLICY email_outbox_update ON email_outbox FOR UPDATE USING (app_role() IN ('system','admin')) WITH CHECK (app_role() IN ('system','admin'))")
    op.execute("CREATE POLICY email_outbox_delete ON email_outbox FOR DELETE USING (app_role() IN ('system','admin'))")
    # tokens: only the unauthenticated sign-in/reset code (role 'auth'), the system and admins (invites) touch them
    op.execute("CREATE POLICY auth_tokens_all ON auth_tokens FOR ALL USING (app_role() IN ('auth','system','admin')) WITH CHECK (app_role() IN ('auth','system','admin'))")
    op.execute("CREATE POLICY job_runs_all ON job_runs FOR ALL USING (app_role() IN ('system','admin')) WITH CHECK (app_role() IN ('system','admin'))")


def downgrade():
    for t in ("job_runs", "auth_tokens", "email_outbox"): op.drop_table(t)
    with op.batch_alter_table("users") as b:
        b.drop_column("email_muted"); b.drop_column("email_notifications")
