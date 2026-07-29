"""Значения перечислений проверяет СУБД, а не только Python-энум.

Revision ID: 0004
Revises: 0003
Create Date: 2026-07-29

Итерация 3.1, находка из ревью 0003. Все три перечисления объявлены
`native_enum=False`, а SQLAlchemy 2.0 по умолчанию ставит `create_constraint=False` —
значит колонки были обычным VARCHAR без единой проверки. Замерено на живой БД:
`INSERT ... status='ЧУШЬ'` проходил. Инвариант держался только тем кодом, который
идёт через ORM.

Для `deal.status` это не косметика: статус управляет складскими движениями
(`deals._on_cancelled`, `purchaser.confirm_return_restock`). Мусор в нём не
«выглядит странно в отчёте» — он ломает восстановление остатков молча: ветка
отмены/возврата просто не срабатывает, товар остаётся списанным, и никто об этом
не узнает.

Переноса данных не требуется: продовых баз нет, а всё, что писалось через ORM,
валидно по построению. Но «валидно по построению» — про ORM, не про базу: ровно
потому, что проверки не было, в dev/staging могла осесть строка, записанная
скриптом или руками (при разборе находки такая вставка и делалась, чтобы доказать
дыру). На такой базе `upgrade` оборвётся сырой ошибкой PostgreSQL посреди ревизии.
Предварительная проверка данных с внятным сообщением — общий долг ревизий 0003 и
0004, записан в REVIEW-iter3.md; до первого боевого развёртывания он обязан быть
закрыт.

Списки значений зафиксированы здесь текстом намеренно — миграция обязана описывать
схему на момент ревизии, а не следовать за моделями, которые завтра поменяются
(правило: миграции задним числом не редактируются, только новая ревизия сверху).
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

#: (имя ограничения, таблица, колонка, допустимые значения на момент ревизии 0004)
ENUM_CHECKS = (
    (
        "ck_deal_status",
        "deal",
        "status",
        ("created", "paid", "shipped", "delivered", "closed", "cancelled", "returned"),
    ),
    ("ck_signal_urgency", "signal", "urgency", ("info", "consulting", "critical")),
    (
        "ck_question_status",
        "question",
        "status",
        ("pending", "active", "answered", "digested"),
    ),
)


def upgrade() -> None:
    for name, table, column, values in ENUM_CHECKS:
        allowed = ", ".join(f"'{value}'" for value in values)
        op.create_check_constraint(name, table, sa.text(f"{column} IN ({allowed})"))


def downgrade() -> None:
    for name, table, _column, _values in ENUM_CHECKS:
        op.drop_constraint(name, table, type_="check")
