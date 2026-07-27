"""Итерация 3 — закупщик, счёт. SPEC-iter3, FR-12…FR-17 (+FR-7/FR-9 на новых сигналах)."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from aioffice.models import (
    AuditLog,
    Business,
    DealStatus,
    Question,
    Signal,
    SignalUrgency,
    StockMovement,
    utcnow,
)
from aioffice.roles import purchaser
from aioffice.services import stock
from aioffice.services.deals import create_deal_with_product, transition
from aioffice.services.signals import ConclusionInSignalError, emit


def _sale(session, business, *, name="Кеды", qty=1, price=500_000, days_ago=0, **kwargs):
    """Продажа через реальный поток логиста; движение при нужде уводится в прошлое."""
    result = create_deal_with_product(
        session, business, product_name=name, qty=qty, unit_price_minor=price, **kwargs
    )
    if days_ago:
        movement = session.scalars(
            select(StockMovement).where(
                StockMovement.deal_id == result.deal.id, StockMovement.kind == "sale"
            )
        ).one()
        movement.at = utcnow() - timedelta(days=days_ago)
        session.flush()
    return result


def _signals(session, business, type_):
    return session.scalars(
        select(Signal).where(Signal.business_id == business.id, Signal.type == type_)
    ).all()


def _movements(session, business, kind):
    return session.scalars(
        select(StockMovement).where(
            StockMovement.business_id == business.id, StockMovement.kind == kind
        )
    ).all()


def _audit_actions(session, business):
    return [
        a.action
        for a in session.scalars(select(AuditLog).where(AuditLog.business_id == business.id)).all()
    ]


# ---------- FR-12: приход и коррекция ----------


def test_fr12_receive_stock_increases_stock_and_audits(session, business):
    result = _sale(session, business, initial_stock=5, qty=1)
    product = result.product
    purchaser.receive_stock(session, business.id, product.id, 10)
    assert stock.get_stock(session, business.id, product.id) == 14
    assert "stock_received" in _audit_actions(session, business)


def test_fr12_correction_movement_recorded(session, business):
    result = _sale(session, business, initial_stock=5, qty=1)
    product = result.product
    purchaser.set_actual_stock(session, business.id, product.id, 3)
    corrections = _movements(session, business, "correction")
    assert len(corrections) == 1 and corrections[0].qty_delta == -1
    assert "stock_inventory" in _audit_actions(session, business)


def test_fr12_receive_stock_rejects_non_positive_qty(session, business):
    result = _sale(session, business, initial_stock=5, qty=1)
    for bad_qty in (0, -3):
        with pytest.raises(ValueError):
            purchaser.receive_stock(session, business.id, result.product.id, bad_qty)
    assert _movements(session, business, "purchase") == []


# ---------- FR-13: отмена и возврат ----------


def test_fr13_cancel_restores_stock_automatically(session, business):
    result = _sale(session, business, initial_stock=5, qty=2)
    assert result.stock_after == 3
    transition(session, result.deal, DealStatus.cancelled)
    assert stock.get_stock(session, business.id, result.product.id) == 5
    assert len(_movements(session, business, "cancel_restock")) == 1
    [signal] = _signals(session, business, "deal_cancelled")
    assert signal.urgency is SignalUrgency.consulting
    assert signal.fact["qty"] == 2


def test_fr13_return_asks_owner_and_restocks_on_confirm(session, business):
    result = _sale(session, business, initial_stock=5, qty=2)
    deal = result.deal
    transition(session, deal, DealStatus.paid)
    transition(session, deal, DealStatus.shipped)
    transition(session, deal, DealStatus.returned)
    # Остаток не тронут без подтверждения владельца (правило 7).
    assert stock.get_stock(session, business.id, result.product.id) == 3
    [signal] = _signals(session, business, "deal_returned")
    assert signal.urgency is SignalUrgency.consulting
    question = session.scalars(
        select(Question).where(
            Question.business_id == business.id,
            Question.author_role == "purchaser",
            Question.priority == 2,
        )
    ).first()
    assert question is not None and "оприходовать" in question.text.lower()
    purchaser.confirm_return_restock(session, business.id, deal.id)
    assert stock.get_stock(session, business.id, result.product.id) == 5
    assert len(_movements(session, business, "return_restock")) == 1


def test_fr13_confirm_return_rejects_wrong_status_and_double_restock(session, business):
    result = _sale(session, business, initial_stock=5, qty=1)
    deal = result.deal
    with pytest.raises(ValueError, match="не returned|статусе"):
        purchaser.confirm_return_restock(session, business.id, deal.id)
    transition(session, deal, DealStatus.paid)
    transition(session, deal, DealStatus.shipped)
    transition(session, deal, DealStatus.returned)
    purchaser.confirm_return_restock(session, business.id, deal.id)
    with pytest.raises(ValueError, match="уже оприходован"):
        purchaser.confirm_return_restock(session, business.id, deal.id)
    assert len(_movements(session, business, "return_restock")) == 1


# ---------- FR-14: скорость продаж ----------


def test_fr14_velocity_known_after_min_sales(session, business):
    result = _sale(session, business, initial_stock=100, qty=2, days_ago=5)
    for days in (3, 1):
        _sale(session, business, qty=1, days_ago=days)
    velocity = purchaser.sales_velocity(session, business.id, result.product.id)
    assert velocity.per_day_known is True
    assert velocity.qty_net_window == 4
    assert velocity.sales_count == 3
    assert velocity.window_days == purchaser.VELOCITY_WINDOW_DAYS


def test_fr14_velocity_unknown_below_min_sales_not_zero(session, business):
    result = _sale(session, business, initial_stock=100, qty=3, days_ago=2)
    _sale(session, business, qty=1, days_ago=1)
    velocity = purchaser.sales_velocity(session, business.id, result.product.id)
    # Двух продаж мало: скорость НЕИЗВЕСТНА («наблюдаю»), а не ноль (правило 4).
    assert velocity.per_day_known is False
    assert velocity.qty_net_window == 4  # факты при этом честно посчитаны


# ---------- FR-15: отсечка и упущенная выгода ----------


def test_fr15_stockout_signal_emitted_on_depletion_with_lost_revenue(session, business):
    price = 500_000
    _sale(session, business, initial_stock=3, qty=1, price=price)
    _sale(session, business, qty=1, price=price)
    _sale(session, business, qty=1, price=price)
    [signal] = _signals(session, business, "stockout")
    assert signal.source_role == "purchaser"
    assert signal.fact["stock"] == 0
    expected = 3 * price // purchaser.VELOCITY_WINDOW_DAYS
    assert signal.fact["lost_revenue_minor_per_day"] == expected
    # До нуля не доходили — критики «продано отсутствующее» быть не должно.
    assert _signals(session, business, "sold_missing_stock") == []


# ---------- FR-16: идемпотентный review() ----------


def test_fr16_review_idempotent_within_24h(session, business):
    _sale(session, business, initial_stock=1, qty=1)  # отсечка: сигнал stockout уже есть
    assert len(_signals(session, business, "stockout")) == 1
    purchaser.review(session, business)
    purchaser.review(session, business)
    assert len(_signals(session, business, "stockout")) == 1  # не задвоился
    later = utcnow() + timedelta(hours=25)
    emitted = purchaser.review(session, business, now=later)
    assert [s.type for s in emitted] == ["stockout"]
    assert len(_signals(session, business, "stockout")) == 2


def test_fr16_stale_position_signal_fact_only(session, business):
    result = _sale(session, business, initial_stock=10, qty=1, days_ago=20)
    emitted = purchaser.review(session, business)
    [signal] = [s for s in emitted if s.type == "stale_position"]
    assert signal.fact["product_id"] == result.product.id
    assert signal.fact["stock"] == 9
    assert signal.fact["days_without_sales"] >= purchaser.STALE_DAYS
    # Факт без вывода: никаких «деньги заморожены» (FR-7).
    assert not {"conclusion", "verdict", "recommendation", "advice"} & set(signal.fact)


def test_fr16_velocity_change_signal_integer_math(session, business):
    result = _sale(session, business, initial_stock=100, qty=2, days_ago=20)
    _sale(session, business, qty=1, days_ago=18)
    _sale(session, business, qty=1, days_ago=16)  # предыдущее окно: 4 шт, 3 сделки
    _sale(session, business, qty=4, days_ago=6)
    _sale(session, business, qty=3, days_ago=4)
    _sale(session, business, qty=3, days_ago=2)  # текущее окно: 10 шт, 3 сделки
    emitted = purchaser.review(session, business)
    [signal] = [s for s in emitted if s.type == "velocity_change"]
    assert signal.fact["qty_window_current"] == 10
    assert signal.fact["qty_window_previous"] == 4
    assert result.product.id == signal.fact["product_id"]


# ---------- FR-17: инвентаризация ----------


def test_fr17_inventory_mismatch_correction_and_critical_signal(session, business):
    result = _sale(session, business, initial_stock=8, qty=1)  # известный остаток 7
    purchaser.set_actual_stock(session, business.id, result.product.id, 5)
    assert stock.get_stock(session, business.id, result.product.id) == 5
    [signal] = _signals(session, business, "stock_mismatch")
    assert signal.urgency is SignalUrgency.critical
    assert signal.fact == {
        "product_id": result.product.id,
        "product_name": result.product.name,
        "expected": 7,
        "actual": 5,
        "diff": -2,
    }


def test_fr17_inventory_on_unknown_stock_closes_blind_spot_silently(session, business):
    result = _sale(session, business, qty=1)  # без initial_stock — остаток неизвестен
    signals_before = session.scalars(select(Signal).where(Signal.business_id == business.id)).all()
    movement = purchaser.set_actual_stock(session, business.id, result.product.id, 5)
    assert movement is not None and movement.kind == "initial"
    assert stock.get_stock(session, business.id, result.product.id) == 5
    signals_after = session.scalars(select(Signal).where(Signal.business_id == business.id)).all()
    assert len(signals_after) == len(signals_before)  # слепая зона закрыта молча


# ---------- Негативные: FR-7 и FR-9 на новых сигналах ----------


def test_fr7_purchaser_signals_reject_conclusion_keys(session, business):
    with pytest.raises(ConclusionInSignalError):
        emit(
            session,
            business.id,
            "purchaser",
            "stockout",
            {"product_id": 1, "recommendation": "срочно дозаказать"},
        )


def test_fr9_review_isolated_between_businesses(session, business):
    _sale(session, business, initial_stock=1, qty=1)  # отсечка в бизнесе A
    other = Business(
        name="Чужой бизнес", btype="goods", country="US", currency="USD", owner_name="Bob"
    )
    session.add(other)
    session.flush()
    assert purchaser.review(session, other) == []
    assert _signals(session, other, "stockout") == []


# ---------- Критерий закрытия: сквозной сценарий SPEC-iter3 ----------


def test_e2e_iter3_stock_to_stockout_to_cancel_to_review(session, business):
    """Запас 3 → три продажи → отсечка с выгодой → отмена → остаток 1 → review без дублей."""
    first = _sale(session, business, initial_stock=3, qty=1)
    _sale(session, business, qty=1)
    last = _sale(session, business, qty=1)
    assert stock.get_stock(session, business.id, first.product.id) == 0
    [stockout] = _signals(session, business, "stockout")
    assert "lost_revenue_minor_per_day" in stockout.fact
    transition(session, last.deal, DealStatus.cancelled)
    assert stock.get_stock(session, business.id, first.product.id) == 1
    purchaser.review(session, business)
    purchaser.review(session, business)
    assert len(_signals(session, business, "stockout")) == 1  # не задвоился
    assert len(_signals(session, business, "deal_cancelled")) == 1
