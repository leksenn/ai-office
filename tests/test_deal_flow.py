"""FR-1, FR-2, FR-3, FR-5, FR-6: сделка с товаром на лету, слепые зоны, критика."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from aioffice.models import Product, Signal, SignalUrgency
from aioffice.services import deals, stock


def test_full_data_deal(session, business):
    """Ветка А слоя входа: полные данные — маржа и остаток посчитаны, слепых зон нет."""
    r = deals.create_deal_with_product(
        session,
        business,
        product_name="Кроссовки Nike 42",
        qty=1,
        unit_price_minor=500_000,
        cost_price_minor=350_000,
        initial_stock=10,
    )
    assert r.margin_minor == 150_000  # (5000 - 3500) руб в копейках
    assert r.stock_after == 9
    assert r.blind_spots == []
    assert r.critical == []


def test_product_created_on_the_fly_and_reused(session, business):
    """FR-1: товар рождается в сделке; вторая продажа — та же позиция."""
    r1 = deals.create_deal_with_product(
        session,
        business,
        product_name="Ремень",
        qty=1,
        unit_price_minor=100_000,
        initial_stock=5,
    )
    r2 = deals.create_deal_with_product(
        session,
        business,
        product_name="Ремень",
        qty=2,
        unit_price_minor=100_000,
    )
    assert r1.product.id == r2.product.id
    assert stock.get_stock(session, business.id, r1.product.id) == 2  # 5 - 1 - 2
    assert session.scalars(select(Product)).all().__len__() == 1


def test_blind_spots_missing_cost_and_stock(session, business):
    """Ветки Б и В слоя входа: пропуски — слепые зоны + сигналы consulting (FR-6)."""
    r = deals.create_deal_with_product(
        session,
        business,
        product_name="Шапка",
        qty=1,
        unit_price_minor=50_000,
    )
    assert r.margin_minor is None  # NULL != 0: маржа неизвестна, не нулевая (FR-2)
    assert r.stock_after is None
    assert set(r.blind_spots) == {"stock_unknown", "cost_price_unknown"}
    sig_types = set(
        session.scalars(select(Signal.type).where(Signal.business_id == business.id)).all()
    )
    assert {"stock_unknown", "cost_price_unknown"} <= sig_types


def test_cost_price_closed_later(session, business):
    """Слепая зона закрывается задним числом: закупка появилась во второй сделке."""
    deals.create_deal_with_product(
        session,
        business,
        product_name="Носки",
        qty=1,
        unit_price_minor=20_000,
    )
    r2 = deals.create_deal_with_product(
        session,
        business,
        product_name="Носки",
        qty=1,
        unit_price_minor=20_000,
        cost_price_minor=8_000,
    )
    assert r2.margin_minor == 12_000
    assert "cost_price_unknown" not in r2.blind_spots


def test_oversell_records_fact_and_criticals(session, business):
    """FR-5: продажа сверх остатка фиксируется, остаток в минусе, сигнал critical."""
    r = deals.create_deal_with_product(
        session,
        business,
        product_name="Кепка",
        qty=5,
        unit_price_minor=90_000,
        initial_stock=2,
    )
    assert r.stock_after == -3  # факт продажи важнее красоты остатка
    assert "sold_missing_stock" in r.critical
    critical = session.scalars(
        select(Signal).where(
            Signal.business_id == business.id,
            Signal.urgency == SignalUrgency.critical,
        )
    ).all()
    assert len(critical) == 1
    assert critical[0].fact["stock_before"] == 2
    assert critical[0].fact["qty_sold"] == 5


def test_currency_mismatch_rejected(session, business):
    """FR-3: валюта сделки обязана совпадать с валютой бизнеса в MVP."""
    with pytest.raises(deals.CurrencyMismatchError):
        deals.create_deal_with_product(
            session,
            business,
            product_name="Шарф",
            qty=1,
            unit_price_minor=10_000,
            currency="USD",
        )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"qty": 0, "unit_price_minor": 100},
        {"qty": -1, "unit_price_minor": 100},
        {"qty": 1, "unit_price_minor": -5},
        {"qty": 1, "unit_price_minor": 100, "cost_price_minor": -1},
        {"qty": 1, "unit_price_minor": 100, "initial_stock": -2},
    ],
)
def test_invalid_inputs_rejected(session, business, kwargs):
    """Граничные случаи входа: нули и отрицательные значения."""
    with pytest.raises(ValueError):
        deals.create_deal_with_product(session, business, product_name="X", **kwargs)
