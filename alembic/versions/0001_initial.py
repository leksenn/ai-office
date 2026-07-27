"""Схема ядра: итерации 1-3 (модуль 1 + закупщик).

Revision ID: 0001
Revises:
Create Date: 2026-07-27

Зеркало aioffice.models; согласованность с Base.metadata.create_all доказывает
tests/test_postgres_invariants.py::test_fr18_alembic_upgrade_head_matches_create_all_schema.
Миграции задним числом не редактируются — только новая ревизия сверху.
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

DEAL_STATUS = sa.Enum(
    "created",
    "paid",
    "shipped",
    "delivered",
    "closed",
    "cancelled",
    "returned",
    name="dealstatus",
    native_enum=False,
)
SIGNAL_URGENCY = sa.Enum("info", "consulting", "critical", name="signalurgency", native_enum=False)
QUESTION_STATUS = sa.Enum(
    "pending", "active", "answered", "digested", name="questionstatus", native_enum=False
)


def upgrade() -> None:
    op.create_table(
        "business",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("btype", sa.String(20), nullable=False),
        sa.Column("country", sa.String(2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("language", sa.String(5), nullable=False),
        sa.Column("address_form", sa.String(2), nullable=False),
        sa.Column("owner_name", sa.String(100), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "product",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("business_id", sa.Integer(), sa.ForeignKey("business.id"), nullable=False),
        sa.Column("name", sa.String(300), nullable=False),
        sa.Column("sale_price_minor", sa.Integer(), nullable=True),
        sa.Column("cost_price_minor", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("business_id", "name", name="uq_product_business_name"),
    )
    op.create_index(op.f("ix_product_business_id"), "product", ["business_id"])
    op.create_table(
        "deal",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("business_id", sa.Integer(), sa.ForeignKey("business.id"), nullable=False),
        sa.Column("status", DEAL_STATUS, nullable=False),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(op.f("ix_deal_business_id"), "deal", ["business_id"])
    op.create_table(
        "deal_line",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("business_id", sa.Integer(), sa.ForeignKey("business.id"), nullable=False),
        sa.Column("deal_id", sa.Integer(), sa.ForeignKey("deal.id"), nullable=False),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("product.id"), nullable=False),
        sa.Column("qty", sa.Integer(), nullable=False),
        sa.Column("unit_price_minor", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
    )
    op.create_index(op.f("ix_deal_line_business_id"), "deal_line", ["business_id"])
    op.create_index(op.f("ix_deal_line_deal_id"), "deal_line", ["deal_id"])
    op.create_index(op.f("ix_deal_line_product_id"), "deal_line", ["product_id"])
    op.create_table(
        "stock_movement",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("business_id", sa.Integer(), sa.ForeignKey("business.id"), nullable=False),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("product.id"), nullable=False),
        sa.Column("qty_delta", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("deal_id", sa.Integer(), sa.ForeignKey("deal.id"), nullable=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(op.f("ix_stock_movement_business_id"), "stock_movement", ["business_id"])
    op.create_index(op.f("ix_stock_movement_product_id"), "stock_movement", ["product_id"])
    op.create_table(
        "signal",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("business_id", sa.Integer(), sa.ForeignKey("business.id"), nullable=False),
        sa.Column("source_role", sa.String(20), nullable=False),
        sa.Column("type", sa.String(50), nullable=False),
        sa.Column("fact", sa.JSON(), nullable=False),
        sa.Column("urgency", SIGNAL_URGENCY, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(op.f("ix_signal_business_id"), "signal", ["business_id"])
    op.create_table(
        "question",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("business_id", sa.Integer(), sa.ForeignKey("business.id"), nullable=False),
        sa.Column("author_role", sa.String(20), nullable=False),
        sa.Column("text", sa.String(500), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("status", QUESTION_STATUS, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(op.f("ix_question_business_id"), "question", ["business_id"])
    op.create_table(
        "audit_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("business_id", sa.Integer(), sa.ForeignKey("business.id"), nullable=False),
        sa.Column("actor", sa.String(50), nullable=False),
        sa.Column("action", sa.String(50), nullable=False),
        sa.Column("entity", sa.String(50), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(op.f("ix_audit_log_business_id"), "audit_log", ["business_id"])


def downgrade() -> None:
    for table in (
        "audit_log",
        "question",
        "signal",
        "stock_movement",
        "deal_line",
        "deal",
        "product",
        "business",
    ):
        op.drop_table(table)
