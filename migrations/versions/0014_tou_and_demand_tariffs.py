"""Time-of-use and demand-charge tariffs; per-meter sample interval.

Revision ID: 0014
Revises: 0013
"""
from alembic import op
import sqlalchemy as sa

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("tariffs") as b:
        b.add_column(sa.Column("tou_periods", sa.JSON()))
        b.add_column(sa.Column("demand_rate", sa.Float()))
        b.add_column(sa.Column("demand_interval_minutes", sa.Integer()))
        b.add_column(sa.Column("utc_offset_minutes", sa.Integer(), server_default="0"))
    with op.batch_alter_table("meters") as b:
        b.add_column(sa.Column("interval_minutes", sa.Integer()))


def downgrade():
    with op.batch_alter_table("meters") as b: b.drop_column("interval_minutes")
    with op.batch_alter_table("tariffs") as b:
        for c in ("utc_offset_minutes", "demand_interval_minutes", "demand_rate", "tou_periods"): b.drop_column(c)
