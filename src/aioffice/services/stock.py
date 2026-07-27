"""Остатки. FR-2: нет движений — остаток НЕИЗВЕСТЕН (None), не ноль."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aioffice.models import StockMovement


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
