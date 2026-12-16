"""Пакеты занятий, валюты, ревью напоминаний

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-17
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # batch: SQLite не умеет ALTER COLUMN — Alembic пересоздаст таблицу с данными
    with op.batch_alter_table("students") as b:
        b.alter_column("price", type_=sa.Numeric(12, 2), existing_type=sa.Integer(),
                       existing_nullable=False)  # fmt: skip
        b.add_column(
            sa.Column("lessons_per_package", sa.Integer(), nullable=False, server_default="8")
        )
        b.add_column(sa.Column("currency", sa.String(3), nullable=False, server_default="RUB"))
        b.add_column(sa.Column("review_sent_for", sa.Date()))
        b.add_column(sa.Column("reminded_at", sa.DateTime(timezone=True)))

    with op.batch_alter_table("payments") as b:
        b.alter_column("amount", type_=sa.Numeric(12, 2), existing_type=sa.Integer(),
                       existing_nullable=False)  # fmt: skip
        b.add_column(sa.Column("currency", sa.String(3), nullable=False, server_default="RUB"))
        b.add_column(sa.Column("lessons", sa.Integer()))


def downgrade() -> None:
    with op.batch_alter_table("payments") as b:
        b.drop_column("lessons")
        b.drop_column("currency")
        b.alter_column("amount", type_=sa.Integer(), existing_type=sa.Numeric(12, 2))

    with op.batch_alter_table("students") as b:
        b.drop_column("reminded_at")
        b.drop_column("review_sent_for")
        b.drop_column("currency")
        b.drop_column("lessons_per_package")
        b.alter_column("price", type_=sa.Integer(), existing_type=sa.Numeric(12, 2))
