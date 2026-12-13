"""Single sign-on (OpenID Connect): providers, pending sign-ins, linked identities.

Revision ID: 0021
Revises: 0020
"""
from alembic import op
import sqlalchemy as sa

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("sso_providers", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("name", sa.String()), sa.Column("issuer", sa.String()), sa.Column("client_id", sa.String()),
        sa.Column("client_secret_enc", sa.String()), sa.Column("scopes", sa.String()), sa.Column("allowed_domains", sa.JSON()),
        sa.Column("org_id", sa.Integer(), sa.ForeignKey("orgs.id", name="fk_sso_providers_org_id_orgs"), nullable=True),
        sa.Column("auto_create", sa.Boolean(), nullable=False, server_default="0"), sa.Column("default_role", sa.String()),
        sa.Column("allow_privileged", sa.Boolean(), nullable=False, server_default="0"), sa.Column("trust_idp_mfa", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default="1"), sa.Column("created", sa.DateTime()), sa.UniqueConstraint("name"))
    op.create_table("sso_states", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("provider_id", sa.Integer(), sa.ForeignKey("sso_providers.id", name="fk_sso_states_provider_id_sso_providers")), sa.Column("state_hash", sa.String()),
        sa.Column("nonce", sa.String()), sa.Column("verifier", sa.String()), sa.Column("expires", sa.DateTime()), sa.Column("created", sa.DateTime()), sa.UniqueConstraint("state_hash"))
    op.create_table("sso_identities", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("provider_id", sa.Integer(), sa.ForeignKey("sso_providers.id", name="fk_sso_identities_provider_id_sso_providers")), sa.Column("subject", sa.String()),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", name="fk_sso_identities_user_id_users")), sa.Column("linked", sa.DateTime()), sa.Column("last_login", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("provider_id", "subject", name="uq_sso_identities_provider_subject"))
    op.create_index("ix_sso_identities_user_id", "sso_identities", ["user_id"])
    if op.get_bind().dialect.name != "postgresql": return
    for t in ("sso_providers", "sso_states", "sso_identities"):
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        # the unauthenticated sign-in code runs as 'auth'/'system'; only admins manage providers and see links
        op.execute(f"CREATE POLICY {t}_all ON {t} FOR ALL USING (app_role() IN ('auth','system','admin')) WITH CHECK (app_role() IN ('auth','system','admin'))")


def downgrade():
    op.drop_table("sso_identities"); op.drop_table("sso_states"); op.drop_table("sso_providers")
