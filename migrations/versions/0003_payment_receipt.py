"""Чек к оплате

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-17
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("payments") as b:
        b.add_column(sa.Column("receipt_message_id", sa.BigInteger()))


def downgrade() -> None:
    with op.batch_alter_table("payments") as b:
        b.drop_column("receipt_message_id")
