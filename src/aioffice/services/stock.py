"""Остатки. FR-2: нет движений — остаток НЕИЗВЕСТЕН (None), не ноль."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aioffice.models import Product, StockMovement


def lock_product(session: Session, business_id: int, product_id: int) -> None:
    """Взять строку позиции под блокировку до конца транзакции.

    Остаток не хранится полем — он выводится из движений (rules/data-model). Поэтому
    «прочитал остаток → записал движение» без блокировки это потеря записи: две
    сделки на последнюю единицу читают 1, обе списывают, остаток уходит в −1, а
    каждая считает свой `stock_after = 0` — и критика «продано отсутствующее»
    (FR-6, закрытый список core-roles §6) не эмитится ни разу. Тихая ошибка ровно
    там, где обещана громкая.

    Строка позиции — точка сериализации её счётчика. **Блокировку берёт всякий, кто
    пишет в счётчик, а не только тот, кто перед записью читает.** Читатель под
    блокировкой ничего не стоит, если писатель проходит мимо неё: параллельная
    отмена сделки вставляет `cancel_restock`, продажа этого не видит, считает остаток
    обнулённым — и наверх уходит ложная отсечка с ложной упущенной выгодой.

    Порядок блокировок в системе один: **бизнес → сделка → позиция** (строку бизнеса
    берёт `questions.lock_queue`, и берёт её слабым режимом `FOR NO KEY UPDATE`,
    чтобы не пересекаться с неявными FK-локами; см. её докстринг). Обратного пути
    нет, поэтому цикла не образуется. Несколько позиций в одной операции блокируются
    в порядке `product_id` — иначе две отмены по пересекающимся позициям встанут
    лицом к лицу.

    Дисциплина рассчитана на READ COMMITTED (умолчание PostgreSQL): после ожидания
    на строке транзакция перечитывает зафиксированное состояние и видит чужую
    запись. Под снимком (REPEATABLE READ) она увидела бы своё старое чтение, и
    сериализацию держали бы уже не блокировки, а ограничения СУБД плюс ошибка
    сериализации. Ровно один тест уходит в REPEATABLE READ намеренно — он помечен
    и проверяет не блокировки, а заслон уровня СУБД (`uq_movement_deal_product_kind`).

    На SQLite `FOR UPDATE` — no-op (запись там сериализована на уровне файла),
    на PostgreSQL — настоящая; доказывается pg-тестами, а не рассуждением.

    Позиция чужого бизнеса или несуществующая — `ValueError`: «заблокировал ничего»
    молча означало бы «пишу в счётчик без блокировки» (правило 5).
    """
    locked = session.scalars(
        select(Product.id)
        .where(Product.business_id == business_id, Product.id == product_id)
        .with_for_update()
    ).first()
    if locked is None:
        raise ValueError(f"Позиция {product_id} не принадлежит бизнесу {business_id}")


def get_stock(session: Session, business_id: int, product_id: int) -> int | None:
    """Остаток = сумма дельт движений. None, если движений не было (слепая зона)."""
    count, total = session.execute(
        select(
            func.count(StockMovement.id), func.coalesce(func.sum(StockMovement.qty_delta), 0)
        ).where(
            StockMovement.business_id == business_id,
            StockMovement.product_id == product_id,
        )
    ).one()
    if count == 0:
        return None
    return int(total)


def add_movement(
    session: Session,
    business_id: int,
    product_id: int,
    qty_delta: int,
    kind: str,
    deal_id: int | None = None,
) -> StockMovement:
    if kind not in {
        "initial",
        "sale",
        "purchase",
        "correction",
        "cancel_restock",
        "return_restock",
    }:
        raise ValueError(f"Неизвестный тип движения: {kind}")
    movement = StockMovement(
        business_id=business_id,
        product_id=product_id,
        qty_delta=qty_delta,
        kind=kind,
        deal_id=deal_id,
    )
    session.add(movement)
    session.flush()
    return movement
