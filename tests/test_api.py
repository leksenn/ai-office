"""API-слой: health, создание бизнеса и сделки через HTTP."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from aioffice.api import create_app


@pytest.fixture()
def client(session_factory):
    return TestClient(create_app(session_factory))


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_create_business_and_deal(client):
    biz = client.post(
        "/businesses",
        json={
            "name": "Кроссовки от Лёхи",
            "btype": "goods",
            "country": "RU",
            "currency": "RUB",
            "owner_name": "Лёха",
        },
    )
    assert biz.status_code == 201
    business_id = biz.json()["business_id"]

    deal = client.post(
        "/deals",
        json={
            "business_id": business_id,
            "product_name": "Кроссовки Nike 42",
            "qty": 1,
            "unit_price_minor": 500_000,
            "cost_price_minor": 350_000,
            "initial_stock": 10,
        },
    )
    assert deal.status_code == 201
    body = deal.json()
    assert body["margin_minor"] == 150_000
    assert body["stock_after"] == 9
    assert body["blind_spots"] == []


def test_deal_unknown_business_404(client):
    r = client.post(
        "/deals",
        json={"business_id": 999, "product_name": "X", "qty": 1, "unit_price_minor": 100},
    )
    assert r.status_code == 404


def test_deal_validation_422(client):
    biz = client.post(
        "/businesses",
        json={
            "name": "Б",
            "btype": "goods",
            "country": "RU",
            "currency": "RUB",
            "owner_name": "Б",
        },
    ).json()
    r = client.post(
        "/deals",
        json={
            "business_id": biz["business_id"],
            "product_name": "X",
            "qty": 0,
            "unit_price_minor": 100,
        },
    )
    assert r.status_code == 422
