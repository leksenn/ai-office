"""Логист: сделка с товаром на лету, статусная цепочка. FR-1/3/4/5/6/10."""
from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from aioffice.models import (
    ALLOWED_TRANSITIONS,
    AuditLog,
    Business,
    Deal,
    DealLine,
    DealStatus,
    Product,
    SignalUrgency,
)
from aioffice.services import questions, signals, stock


class CurrencyMismatchError(ValueError):
    """Валюта сделки не совпадает с валютой бизнеса (ограничение MVP, FR-3)."""


class InvalidTransition(ValueError):
    """Переход статуса вне матрицы логиста (FR-4)."""


@dataclass
class DealResult:
    deal: Deal
    product: Product
    margin_minor: int | None  # None — закупочная цена неизвестна (FR-2)
    stock_after: int | None  # None — остаток неизвестен (FR-2)
    blind_spots: list[str] = field(default_factory=list)
    critical: list[str] = field(default_factory=list)


def _audit(
    session: Session, business_id: int, actor: str, action: str, entity: str, entity_id: int,
    payload: dict | None = None,
) -> None:
    session.add(
        AuditLog(
            business_id=business_id, actor=actor, action=action,
            entity=entity, entity_id=entity_id, payload=payload or {},
        )
    )


def create_deal_with_product(
    session: Session,
    business: Business,
    *,
    product_name: str,
    qty: int,
    unit_price_minor: int,
    cost_price_minor: int | None = None,
    initial_stock: int | None = None,
    currency: str | None = None,
    channel: str = "manual",
) -> DealResult:
    """Диалог первой сделки из слоя входа: товар рождается внутри сделки (FR-1)."""
    if qty <= 0:
        raise ValueError("Количество должно быть положительным")
    if unit_price_minor < 0:
        raise ValueError("Цена не может быть отрицательной")
    if cost_price_minor is not None and cost_price_minor < 0:
        raise ValueError("Закупочная цена не может быть отрицательной")

    currency = currency or business.currency
    if currency != business.currency:
        raise CurrencyMismatchError(
            f"Валюта сделки {currency} != валюты бизнеса {business.currency} (MVP)"
        )

    # Товар: get-or-create в рамках бизнеса (FR-1, FR-9).
    product = session.scalars(
        select(Product).where(
            Product.business_id == business.id, Product.name == product_name
        )
    ).first()
    if product is None:
        product = Product(
            business_id=business.id,
            name=product_name,
            sale_price_minor=unit_price_minor,
            cost_price_minor=cost_price_minor,
        )
        session.add(product)
        session.flush()
    elif cost_price_minor is not None and product.cost_price_minor is None:
        product.cost_price_minor = cost_price_minor  # слепая зона закрыта задним числом

    # Начальный остаток — только если остаток ещё неизвестен (FR-2).
    if initial_stock is not None:
        if initial_stock < 0:
            raise ValueError("Начальный остаток не может быть отрицательным")
        if stock.get_stock(session, business.id, product.id) is None:
            stock.add_movement(session, business.id, product.id, initial_stock, "initial")

    deal = Deal(business_id=business.id, channel=channel)
    session.add(deal)
    session.flush()
    session.add(
        DealLine(
            business_id=business.id,
            deal_id=deal.id,
            product_id=product.id,
            qty=qty,
            unit_price_minor=unit_price_minor,
            currency=currency,
        )
    )

    result = DealResult(deal=deal, product=product, margin_minor=None, stock_after=None)

    # Списание остатка. Факт продажи фиксируется всегда (FR-5).
    current = stock.get_stock(session, business.id, product.id)
    if current is None:
        result.blind_spots.append("stock_unknown")
        signals.emit(
            session, business.id, "purchaser", "stock_unknown",
            {"product_id": product.id, "product_name": product.name},
            SignalUrgency.consulting,
        )
        questions.ask(
            session, business.id, "purchaser",
            f"Сколько осталось «{product.name}» на складе?", priority=3,
        )
    else:
        stock.add_movement(session, business.id, product.id, -qty, "sale", deal_id=deal.id)
        result.stock_after = current - qty
        if result.stock_after < 0:
            result.critical.append("sold_missing_stock")
            signals.emit(
                session, business.id, "logist", "sold_missing_stock",
                {
                    "product_id": product.id,
                    "product_name": product.name,
                    "stock_before": current,
                    "qty_sold": qty,
                },
                SignalUrgency.critical,
            )

    # Маржа: только при известной закупке (FR-2, FR-6).
    if product.cost_price_minor is None:
        result.blind_spots.append("cost_price_unknown")
        signals.emit(
            session, business.id, "purchaser", "cost_price_unknown",
            {"product_id": product.id, "product_name": product.name},
            SignalUrgency.consulting,
        )
        questions.ask(
            session, business.id, "purchaser",
            f"Почём закупаешь «{product.name}»? Без этого не посчитаю маржу.", priority=4,
        )
    else:
        result.margin_minor = (unit_price_minor - product.cost_price_minor) * qty

    _audit(
        session, business.id, "logist", "deal_created", "deal", deal.id,
        {"product_id": product.id, "qty": qty, "unit_price_minor": unit_price_minor},
    )
    session.flush()
    return result


def transition(session: Session, deal: Deal, new_status: DealStatus) -> Deal:
    """Смена статуса строго по матрице логиста (FR-4) + аудит (FR-10)."""
    allowed = ALLOWED_TRANSITIONS[deal.status]
    if new_status not in allowed:
        raise InvalidTransition(
            f"{deal.status.value} -> {new_status.value} запрещён; допустимо: "
            f"{sorted(s.value for s in allowed) or 'ничего (терминальный статус)'}"
        )
    old = deal.status
    deal.status = new_status
    _audit(
        session, deal.business_id, "logist", "status_changed", "deal", deal.id,
        {"from": old.value, "to": new_status.value},
    )
    session.flush()
    return deal
