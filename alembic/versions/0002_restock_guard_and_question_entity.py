"""Защита от двойного восстановления остатка и привязка вопроса к объекту.

Revision ID: 0002
Revises: 0001
Create Date: 2026-07-28

Фиксы ревью итерации 3:
- major 3 (гонка двойного restock): уникальность (deal_id, product_id, kind) —
  проверка «уже оприходовано?» в коде не спасает от двух параллельных транзакций,
  спасает СУБД. Движения без сделки не задеты: deal_id там NULL.
- minor 2: индекс на stock_movement.deal_id — фильтр по сделке горячий.
- minor 5: question.entity/entity_id — вопрос, на который ответили действием,
  можно закрыть, иначе он занимает единственный активный слот навсегда (FR-8).
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_movement_deal_product_kind",
        "stock_movement",
        ["deal_id", "product_id", "kind"],
    )
    op.create_index(op.f("ix_stock_movement_deal_id"), "stock_movement", ["deal_id"])
    op.add_column("question", sa.Column("entity", sa.String(50), nullable=True))
    op.add_column("question", sa.Column("entity_id", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("question", "entity_id")
    op.drop_column("question", "entity")
    op.drop_index(op.f("ix_stock_movement_deal_id"), "stock_movement")
    op.drop_constraint("uq_movement_deal_product_kind", "stock_movement", type_="unique")
