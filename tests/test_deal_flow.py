"""FR-1, FR-2, FR-3, FR-5, FR-6: сделка с товаром на лету, слепые зоны, критика."""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from aioffice.models import Deal, Product, Signal, SignalUrgency, StockMovement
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


def test_fr19_negative_initial_stock_rejected_before_any_side_effect(session, business):
    """Знак `initial_stock` проверяется до первого побочного эффекта, а не у места использования.

    Предусловие FR-19: с идемпотентностью строка `Deal` вставляется первой, и повтор
    по ключу распознаётся раньше, чем дело дойдёт до начального остатка. Проверка,
    стоящая ниже, дала бы на отрицательный остаток под уже использованным ключом
    успешный повтор (200) вместо отказа (422) — два разных исхода для одного класса
    невалидного тела.

    Отказ проверяется не только фактом исключения: `test_invalid_inputs_rejected`
    ловит его и при проверке внизу. Доказывает перенос именно отсутствие следов —
    сделки нет, товара нет, движения нет, значит до побочных эффектов не дошло.

    Отсутствие `Deal` проверяется первым и это не избыточность: под FR-19 порядок
    операций меняется на «строка `Deal` вставляется первой, до товара и до движений».
    После этого проверки на `Product` и `StockMovement` станут проходить и в случае,
    когда валидация съехала между вставкой сделки и созданием товара, — то есть
    ровно в том дефекте, ради которого тест написан.
    """
    with pytest.raises(ValueError):
        deals.create_deal_with_product(
            session,
            business,
            product_name="Термос",
            qty=1,
            unit_price_minor=100_000,
            initial_stock=-2,
        )
    assert session.scalars(select(Deal)).all() == []
    assert (
        session.scalars(
            select(Product).where(Product.business_id == business.id, Product.name == "Термос")
        ).first()
        is None
    )
    assert session.scalars(select(StockMovement)).all() == []


def test_fr1_foreign_integrity_violation_not_taken_for_duplicate_product(session, business):
    """Ветку «товар уже создан» открывает конкретный констрейнт, а не класс исключения.

    Ветка проглатывает `IntegrityError` и молча перечитывает строку. Попади под неё
    чужое нарушение — например `uq_movement_deal_product_kind`, заслон от двойного
    восстановления остатка (FR-13), — настоящий дефект подменился бы пустым
    перечитыванием.

    Классификатор проверяется на обеих формах и в обе стороны: драйверы сообщают о
    нарушении по-разному (PostgreSQL — именем ограничения в диагностике, SQLite —
    только колонками), и «своё» обязано опознаваться, а «чужое» — нет.
    Проверка идёт по самому классификатору, а не через `_get_or_create_product`:
    точка сохранения там содержит ровно одну вставку — `Product`, — поэтому чужое
    нарушение внутрь неё прикладным путём не попадает. Заслон стоит на будущее,
    когда под точку сохранения зайдёт что-то ещё, и проверяется на своём уровне.
    """
    r = deals.create_deal_with_product(
        session,
        business,
        product_name="Кеды",
        qty=1,
        unit_price_minor=500_000,
        initial_stock=5,
    )

    # Форма SQLite: настоящие нарушения от СУБД, а не подделка диагностики.
    own = _integrity_error(
        session,
        Product(business_id=business.id, name="Кеды"),  # дубль имени позиции
    )
    assert deals._is_duplicate_product_name(own)

    foreign = _integrity_error(
        session,
        StockMovement(
            business_id=business.id,
            product_id=r.product.id,
            qty_delta=1,
            kind="sale",  # sale по этой сделке уже есть
            deal_id=r.deal.id,
        ),
    )
    assert not deals._is_duplicate_product_name(foreign)

    # Форма psycopg: имя ограничения лежит в диагностике. Настоящую взять неоткуда —
    # SQLite её не выдаёт, — поэтому здесь именно форма, и проверяются обе стороны.
    assert deals._is_duplicate_product_name(_wrap(_PgError(deals.PRODUCT_NAME_CONSTRAINT)))
    assert not deals._is_duplicate_product_name(_wrap(_PgError("uq_movement_deal_product_kind")))
    assert not deals._is_duplicate_product_name(_wrap(Exception("FOREIGN KEY constraint failed")))
    # Нарушение по той же таблице, но не по паре колонок: связка колонок — «и», а не
    # «или». Без этого случая `all` можно заменить на `any`, и тесты не заметят.
    assert not deals._is_duplicate_product_name(
        _wrap(Exception("NOT NULL constraint failed: product.name"))
    )


class _Diag:
    def __init__(self, constraint_name: str) -> None:
        self.constraint_name = constraint_name


class _PgError(Exception):
    """Форма psycopg: имя ограничения лежит в диагностике."""

    def __init__(self, constraint_name: str) -> None:
        super().__init__(f'duplicate key value violates unique constraint "{constraint_name}"')
        self.diag = _Diag(constraint_name)


def _wrap(orig: Exception) -> IntegrityError:
    return IntegrityError("INSERT INTO product ...", {}, orig)


def _integrity_error(session, obj) -> IntegrityError:
    """Настоящее нарушение от СУБД: подделка диагностики ничего бы не доказала."""
    with pytest.raises(IntegrityError) as exc_info, session.begin_nested():
        session.add(obj)
        session.flush()
    return exc_info.value
