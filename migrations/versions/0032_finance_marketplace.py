"""Finance programmes, marketplace listings and enquiries.

Revision ID: 0032
Revises: 0031
"""
from alembic import op
import sqlalchemy as sa

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("finance_programmes", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("name", sa.String()), sa.Column("provider", sa.String()), sa.Column("criteria", sa.JSON()),
        sa.Column("active", sa.Boolean(), nullable=False, server_default="1"), sa.Column("created_by", sa.String()), sa.Column("created", sa.DateTime()))
    op.create_table("listings", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("org_id", sa.Integer(), sa.ForeignKey("orgs.id", name="fk_listings_org_id_orgs")),
        sa.Column("kind", sa.String()), sa.Column("title", sa.String()), sa.Column("description", sa.Text()), sa.Column("tags", sa.JSON(), nullable=True), sa.Column("region", sa.String(), nullable=True),
        sa.Column("contact_email", sa.String()), sa.Column("active", sa.Boolean(), nullable=False, server_default="1"), sa.Column("created_by", sa.String()), sa.Column("created", sa.DateTime()))
    op.create_index("ix_listings_org_id", "listings", ["org_id"])
    op.create_table("enquiries", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("listing_id", sa.Integer(), sa.ForeignKey("listings.id", name="fk_enquiries_listing_id_listings")),
        sa.Column("from_user_id", sa.Integer(), sa.ForeignKey("users.id", name="fk_enquiries_from_user_id_users")), sa.Column("from_org_id", sa.Integer(), sa.ForeignKey("orgs.id", name="fk_enquiries_from_org_id_orgs")),
        sa.Column("message", sa.Text()), sa.Column("created", sa.DateTime()))
    op.create_index("ix_enquiries_listing_id", "enquiries", ["listing_id"])
    if op.get_bind().dialect.name != "postgresql": return
    SYSTEM = "app_role() = 'system'"; ADMIN = "app_role() = 'admin'"
    for t in ("finance_programmes", "listings", "enquiries"): op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"); op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY finance_programmes_select ON finance_programmes FOR SELECT USING (app_role() <> '')")
    for op_, clause in (("insert", "WITH CHECK"), ("update", "USING"), ("delete", "USING")):
        extra = " WITH CHECK (app_role() IN ('admin','system'))" if op_ == "update" else ""
        op.execute(f"CREATE POLICY finance_programmes_{op_} ON finance_programmes FOR {op_.upper()} {clause} (app_role() IN ('admin','system')){extra}")
    # the directory is readable by every signed-in role when active, and always by the owning organisation
    op.execute(f"CREATE POLICY listings_select ON listings FOR SELECT USING ({SYSTEM} OR {ADMIN} OR active OR org_id = app_org())")
    wr = f"{SYSTEM} OR {ADMIN} OR (app_role() IN ('owner','consultant') AND org_id = app_org())"
    op.execute(f"CREATE POLICY listings_insert ON listings FOR INSERT WITH CHECK ({wr})"); op.execute(f"CREATE POLICY listings_update ON listings FOR UPDATE USING ({wr}) WITH CHECK ({wr})"); op.execute(f"CREATE POLICY listings_delete ON listings FOR DELETE USING ({wr})")
    own = "EXISTS (SELECT 1 FROM listings l WHERE l.id = enquiries.listing_id AND l.org_id = app_org())"
    op.execute(f"CREATE POLICY enquiries_select ON enquiries FOR SELECT USING ({SYSTEM} OR {ADMIN} OR from_org_id = app_org() OR {own})")
    op.execute(f"CREATE POLICY enquiries_insert ON enquiries FOR INSERT WITH CHECK ({SYSTEM} OR (app_role() IN ('owner','consultant') AND from_org_id = app_org()))")
    op.execute(f"CREATE POLICY enquiries_delete ON enquiries FOR DELETE USING ({SYSTEM} OR {ADMIN})")


def downgrade():
    op.drop_table("enquiries"); op.drop_table("listings"); op.drop_table("finance_programmes")
