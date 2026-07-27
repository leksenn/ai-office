"""Закупщик: остатки, приходы, скорость продаж, отсечки, упущенная выгода.

SPEC-iter3, FR-12…FR-17. Миссия (core-roles §4): товар всегда на полке,
склад не забит, деньги не заморожены. Журнал сделок логиста закупщик
только читает — чтение, не команда (железное правило 1).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from aioffice.models import (
    Business,
    Deal,
    DealLine,
    DealStatus,
    Product,
    Signal,
    SignalUrgency,
    StockMovement,
    utcnow,
)
from aioffice.services import audit, signals, stock

#: Стартовые константы (интервью SPEC-iter3); настройка по бизнесу — позже.
VELOCITY_WINDOW_DAYS = 14
MIN_SALES_FOR_VELOCITY = 3
STALE_DAYS = 14
VELOCITY_CHANGE_FACTOR = 2
SIGNAL_DEDUP_HOURS = 24


@dataclass
class Velocity:
    """Скорость продаж без float: qty за окно + окно (правило 3 — деньги считаем целыми).

    per_day_known=False — позиция в режиме «наблюдаю, прогноз через N продаж» (FR-14).
    """

    qty_net_window: int
    sales_count: int
    window_days: int
    per_day_known: bool


def _aware(dt: datetime) -> datetime:
    """SQLite возвращает naive datetime; выравниваем к UTC для арифметики."""
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _get_product(session: Session, business_id: int, product_id: int) -> Product:
    product = session.get(Product, product_id)
    if product is None or product.business_id != business_id:
        raise ValueError(f"Позиция {product_id} не принадлежит бизнесу {business_id}")
    return product


def _window_sales(
    session: Session, business_id: int, product_id: int, start: datetime, end: datetime
) -> tuple[int, int]:
    """Чистые продажи (qty) и число некомпенсированных сделок-продаж за [start, end]."""
    movements = session.scalars(
        select(StockMovement).where(
            StockMovement.business_id == business_id,
            StockMovement.product_id == product_id,
            StockMovement.kind.in_(("sale", "cancel_restock")),
            StockMovement.at >= start,
            StockMovement.at <= end,
        )
    ).all()
    qty_net = -sum(m.qty_delta for m in movements)
    sale_deals = {m.deal_id for m in movements if m.kind == "sale" and m.deal_id is not None}
    cancelled: set[int] = set()
    if sale_deals:
        cancelled = {
            deal_id
            for deal_id in session.scalars(
                select(StockMovement.deal_id).where(
                    StockMovement.business_id == business_id,
                    StockMovement.kind == "cancel_restock",
                    StockMovement.deal_id.in_(sale_deals),
                )
            )
            if deal_id is not None
        }
    return max(0, qty_net), len(sale_deals - cancelled)


def sales_velocity(
    session: Session, business_id: int, product_id: int, *, now: datetime | None = None
) -> Velocity:
    """FR-14: чистые продажи за окно; меньше MIN продаж — скорость неизвестна, не ноль."""
    now = now or utcnow()
    start = now - timedelta(days=VELOCITY_WINDOW_DAYS)
    qty_net, sales_count = _window_sales(session, business_id, product_id, start, now)
    return Velocity(
        qty_net_window=qty_net,
        sales_count=sales_count,
        window_days=VELOCITY_WINDOW_DAYS,
        per_day_known=sales_count >= MIN_SALES_FOR_VELOCITY,
    )


def receive_stock(
    session: Session, business_id: int, product_id: int, qty: int, *, actor: str = "owner"
) -> StockMovement:
    """FR-12: приход партии — движение purchase + аудит."""
    if qty <= 0:
        raise ValueError("Приход должен быть положительным количеством")
    _get_product(session, business_id, product_id)
    movement = stock.add_movement(session, business_id, product_id, qty, "purchase")
    audit.record(session, business_id, actor, "stock_received", "product", product_id, {"qty": qty})
    session.flush()
    return movement


def set_actual_stock(
    session: Session,
    business_id: int,
    product_id: int,
    actual_qty: int,
    *,
    actor: str = "owner",
) -> StockMovement | None:
    """FR-17: инвентаризация.

    Остаток был неизвестен — закрытие слепой зоны (initial, без сигналов).
    Известен и расходится — correction + сигнал stock_mismatch (критика:
    «остаток не бьётся» — из закрытого списка, core-roles §6). Совпал — ничего.
    """
    if actual_qty < 0:
        raise ValueError("Фактический остаток не может быть отрицательным")
    product = _get_product(session, business_id, product_id)
    current = stock.get_stock(session, business_id, product_id)
    if current is None:
        movement = stock.add_movement(session, business_id, product_id, actual_qty, "initial")
        audit.record(
            session,
            business_id,
            actor,
            "stock_inventory",
            "product",
            product_id,
            {"was": None, "actual": actual_qty},
        )
        session.flush()
        return movement
    diff = actual_qty - current
    if diff == 0:
        return None
    movement = stock.add_movement(session, business_id, product_id, diff, "correction")
    signals.emit(
        session,
        business_id,
        "purchaser",
        "stock_mismatch",
        {
            "product_id": product.id,
            "product_name": product.name,
            "expected": current,
            "actual": actual_qty,
            "diff": diff,
        },
        SignalUrgency.critical,
    )
    audit.record(
        session,
        business_id,
        actor,
        "stock_inventory",
        "product",
        product_id,
        {"was": current, "actual": actual_qty, "diff": diff},
    )
    session.flush()
    return movement


def confirm_return_restock(
    session: Session, business_id: int, deal_id: int, *, actor: str = "owner"
) -> list[StockMovement]:
    """FR-13: владелец подтвердил оприходование возврата (правило 7 — без него движения нет)."""
    deal = session.get(Deal, deal_id)
    if deal is None or deal.business_id != business_id:
        raise ValueError(f"Сделка {deal_id} не принадлежит бизнесу {business_id}")
    if deal.status is not DealStatus.returned:
        raise ValueError(f"Сделка {deal_id} в статусе {deal.status.value}, а не returned")
    already = session.scalars(
        select(StockMovement).where(
            StockMovement.business_id == business_id,
            StockMovement.deal_id == deal_id,
            StockMovement.kind == "return_restock",
        )
    ).first()
    if already is not None:
        raise ValueError(f"Возврат по сделке {deal_id} уже оприходован")
    lines = session.scalars(select(DealLine).where(DealLine.deal_id == deal_id)).all()
    movements = [
        stock.add_movement(
            session, business_id, line.product_id, line.qty, "return_restock", deal_id=deal_id
        )
        for line in lines
    ]
    audit.record(
        session,
        business_id,
        actor,
        "return_restocked",
        "deal",
        deal_id,
        {"qty": sum(line.qty for line in lines)},
    )
    session.flush()
    return movements


def _recent_signal_exists(
    session: Session, business_id: int, type_: str, product_id: int, now: datetime
) -> bool:
    """Дедупликация сигналов review(). Без SQL-операторов по JSON — переносимость
    SQLite/PG (SPEC-iter3): тип и время фильтруем в SQL, product_id из факта — в Python."""
    since = now - timedelta(hours=SIGNAL_DEDUP_HOURS)
    candidates = session.scalars(
        select(Signal).where(
            Signal.business_id == business_id,
            Signal.type == type_,
            Signal.created_at >= since,
        )
    ).all()
    return any(s.fact.get("product_id") == product_id for s in candidates)


def on_stock_depleted(
    session: Session, business: Business, product: Product, *, now: datetime | None = None
) -> Signal | None:
    """FR-15: отсечка — сигнал stockout с упущенной выгодой (целые минорные единицы/день).

    При неизвестной скорости или цене поле выгоды отсутствует, не ноль (правило 4).
    """
    now = now or utcnow()
    if _recent_signal_exists(session, business.id, "stockout", product.id, now):
        return None
    current = stock.get_stock(session, business.id, product.id)
    velocity = sales_velocity(session, business.id, product.id, now=now)
    fact: dict = {
        "product_id": product.id,
        "product_name": product.name,
        "stock": current,
        "qty_sold_window": velocity.qty_net_window,
        "window_days": velocity.window_days,
    }
    if velocity.per_day_known and product.sale_price_minor is not None:
        fact["lost_revenue_minor_per_day"] = (
            velocity.qty_net_window * product.sale_price_minor // velocity.window_days
        )
    return signals.emit(
        session, business.id, "purchaser", "stockout", fact, SignalUrgency.consulting
    )


def review(session: Session, business: Business, *, now: datetime | None = None) -> list[Signal]:
    """FR-16: идемпотентный обход позиций — stockout / stale_position / velocity_change.

    Повторный вызов внутри SIGNAL_DEDUP_HOURS сигналы не дублирует.
    Все сигналы — факты без выводов (FR-7): «деньги заморожены» скажет консалтинг.
    """
    now = now or utcnow()
    emitted: list[Signal] = []
    products = session.scalars(select(Product).where(Product.business_id == business.id)).all()
    for product in products:
        current = stock.get_stock(session, business.id, product.id)
        if current is None:
            continue  # слепая зона — сигнал уже был при сделке (FR-6)
        if current <= 0:
            signal = on_stock_depleted(session, business, product, now=now)
            if signal is not None:
                emitted.append(signal)
            continue
        # stale_position: продаж нет дольше порога при остатке на полке.
        last_sale_at = session.scalars(
            select(StockMovement.at)
            .where(
                StockMovement.business_id == business.id,
                StockMovement.product_id == product.id,
                StockMovement.kind == "sale",
            )
            .order_by(StockMovement.at.desc())
        ).first()
        anchor = _aware(last_sale_at) if last_sale_at is not None else _aware(product.created_at)
        days_without_sales = (now - anchor).days
        if days_without_sales >= STALE_DAYS and not _recent_signal_exists(
            session, business.id, "stale_position", product.id, now
        ):
            emitted.append(
                signals.emit(
                    session,
                    business.id,
                    "purchaser",
                    "stale_position",
                    {
                        "product_id": product.id,
                        "product_name": product.name,
                        "stock": current,
                        "days_without_sales": days_without_sales,
                    },
                    SignalUrgency.consulting,
                )
            )
        # velocity_change: сравнение окон целочисленно, без float (правило 3).
        window = timedelta(days=VELOCITY_WINDOW_DAYS)
        cur_qty, cur_cnt = _window_sales(session, business.id, product.id, now - window, now)
        prev_qty, prev_cnt = _window_sales(
            session, business.id, product.id, now - 2 * window, now - window
        )
        if (
            cur_cnt >= MIN_SALES_FOR_VELOCITY
            and prev_cnt >= MIN_SALES_FOR_VELOCITY
            and prev_qty > 0
            and (
                cur_qty >= prev_qty * VELOCITY_CHANGE_FACTOR
                or cur_qty * VELOCITY_CHANGE_FACTOR <= prev_qty
            )
            and not _recent_signal_exists(session, business.id, "velocity_change", product.id, now)
        ):
            emitted.append(
                signals.emit(
                    session,
                    business.id,
                    "purchaser",
                    "velocity_change",
                    {
                        "product_id": product.id,
                        "product_name": product.name,
                        "qty_window_current": cur_qty,
                        "qty_window_previous": prev_qty,
                        "window_days": VELOCITY_WINDOW_DAYS,
                    },
                    SignalUrgency.consulting,
                )
            )
    session.flush()
    return emitted
