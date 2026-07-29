"""Tenant-согласованность составными FK и «один активный вопрос» на уровне СУБД.

Revision ID: 0003
Revises: 0002
Create Date: 2026-07-29

Итерация 3.1, находки независимого аудита:
- AIO-03: частичный уникальный индекс (business_id) WHERE status='active'.
  Инвариант FR-8 держался только кодом `activate_next` — read-then-write без
  блокировки. Тот же класс, что был с остатками.
- AIO-02: составные внешние ключи (business_id, deal_id) и (business_id, product_id).
  Одиночный FK разрешал строку, где business_id указывает на бизнес A, а product_id —
  на позицию бизнеса B: каждое поле валидно, вместе — утечка между арендаторами.
  Мишень составного FK требует уникальности, отсюда uq_*_business_scoped_id.

Делается до итерации 4 (поставщики и дозаказы) намеренно: новых дочерних таблиц
там прибавится, и вводить правило задним числом будет дороже.

Одиночные FK, созданные ревизией 0001, автоименованы PostgreSQL по схеме
<таблица>_<колонка>_fkey — их и снимаем. Миграции задним числом не редактируются,
поэтому 0001 остаётся как был.
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

#: (таблица, колонка, ссылочная таблица, имя составного ключа)
SCOPED_FKS = (
    ("deal_line", "deal_id", "deal", "fk_deal_line_deal_within_business"),
    ("deal_line", "product_id", "product", "fk_deal_line_product_within_business"),
    ("stock_movement", "product_id", "product", "fk_movement_product_within_business"),
    ("stock_movement", "deal_id", "deal", "fk_movement_deal_within_business"),
)


def upgrade() -> None:
    # Мишени составных ключей: PostgreSQL требует уникальности на referenced-колонках.
    op.create_unique_constraint("uq_product_business_scoped_id", "product", ["business_id", "id"])
    op.create_unique_constraint("uq_deal_business_scoped_id", "deal", ["business_id", "id"])

    for table, column, referred, name in SCOPED_FKS:
        op.drop_constraint(f"{table}_{column}_fkey", table, type_="foreignkey")
        op.create_foreign_key(
            name,
            table,
            referred,
            ["business_id", column],
            ["business_id", "id"],
        )

    # FR-8 на уровне СУБД. answered/digested под индекс не попадают — их сколько угодно.
    op.create_index(
        "uq_question_one_active_per_business",
        "question",
        ["business_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
        sqlite_where=sa.text("status = 'active'"),
    )


def downgrade() -> None:
    op.drop_index("uq_question_one_active_per_business", "question")

    for table, column, referred, name in SCOPED_FKS:
        op.drop_constraint(name, table, type_="foreignkey")
        op.create_foreign_key(
            f"{table}_{column}_fkey",
            table,
            referred,
            [column],
            ["id"],
        )

    op.drop_constraint("uq_deal_business_scoped_id", "deal", type_="unique")
    op.drop_constraint("uq_product_business_scoped_id", "product", type_="unique")
