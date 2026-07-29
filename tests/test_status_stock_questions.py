"""FR-4 (статусы), FR-7 (сигнал без вывода), FR-8 (один активный вопрос),
FR-9 (мультитенантность), FR-10 (аудит)."""

from __future__ import annotations

import pytest
from sqlalchemy import select, text

from aioffice.models import AuditLog, Business, DealStatus, QuestionStatus
from aioffice.services import deals, questions, signals, stock


def _deal(session, business, **kw):
    defaults = {
        "product_name": "Товар",
        "qty": 1,
        "unit_price_minor": 100_000,
        "initial_stock": 10,
    }
    defaults.update(kw)
    return deals.create_deal_with_product(session, business, **defaults)


# ---------- FR-4: статусная цепочка ----------


def test_happy_path_statuses(session, business):
    d = _deal(session, business).deal
    for status in (DealStatus.paid, DealStatus.shipped, DealStatus.delivered, DealStatus.closed):
        deals.transition(session, d, status)
    assert d.status == DealStatus.closed


def test_forbidden_jump_rejected(session, business):
    d = _deal(session, business).deal
    with pytest.raises(deals.InvalidTransition):
        deals.transition(session, d, DealStatus.delivered)  # created -> delivered


def test_terminal_status_is_final(session, business):
    d = _deal(session, business).deal
    deals.transition(session, d, DealStatus.cancelled)
    with pytest.raises(deals.InvalidTransition):
        deals.transition(session, d, DealStatus.paid)


def test_fr4_matrix_checks_status_from_db_not_from_memory(session, business):
    """Матрица проверяется по свежей строке, а не по объекту в памяти.

    Иначе две транзакции проходят проверку обе: `created -> paid` и
    `created -> cancelled` дают оплаченную сделку с товаром на полке. Здесь чужой
    коммит имитируется прямым UPDATE мимо ORM — объект в памяти остаётся устаревшим.
    """
    d = _deal(session, business).deal
    session.connection().execute(
        text("UPDATE deal SET status = 'cancelled' WHERE id = :id"), {"id": d.id}
    )
    assert d.status is DealStatus.created  # объект не знает о чужой записи
    with pytest.raises(deals.InvalidTransition):
        deals.transition(session, d, DealStatus.paid)
    assert d.status is DealStatus.cancelled  # статус перечитан из БД


def test_return_branch(session, business):
    d = _deal(session, business).deal
    deals.transition(session, d, DealStatus.paid)
    deals.transition(session, d, DealStatus.shipped)
    deals.transition(session, d, DealStatus.returned)
    assert d.status == DealStatus.returned


# ---------- FR-7: сигнал без вывода ----------


def test_signal_with_conclusion_rejected(session, business):
    with pytest.raises(signals.ConclusionInSignalError):
        signals.emit(
            session,
            business.id,
            "purchaser",
            "slow_sales",
            {"product_id": 1, "conclusion": "деньги заморожены"},
        )


# ---------- FR-8: один активный вопрос ----------


def test_single_active_question(session, business):
    questions.ask(session, business.id, "purchaser", "Вопрос А?", priority=5)
    questions.ask(session, business.id, "logist", "Вопрос Б?", priority=1)
    first = questions.activate_next(session, business.id)
    assert first is not None and first.text == "Вопрос Б?"  # приоритетнее
    second = questions.activate_next(session, business.id)
    assert second.id == first.id  # активный уже есть — новый не активируется
    questions.answer(session, first)
    third = questions.activate_next(session, business.id)
    assert third is not None and third.text == "Вопрос А?"
    assert third.status == QuestionStatus.active


# ---------- FR-9: мультитенантность ----------


def test_business_isolation(session, business):
    other = Business(
        name="Салон Веры", btype="services", country="US", currency="USD", owner_name="Вера"
    )
    session.add(other)
    session.flush()
    r1 = _deal(session, business, product_name="Кроссовки")
    r2 = deals.create_deal_with_product(
        session,
        other,
        product_name="Кроссовки",
        qty=1,
        unit_price_minor=4_000,
        initial_stock=3,
    )
    assert r1.product.id != r2.product.id  # одно имя — разные позиции у разных бизнесов
    assert stock.get_stock(session, business.id, r1.product.id) == 9
    assert stock.get_stock(session, other.id, r2.product.id) == 2


# ---------- FR-10: аудит ----------


def test_audit_written(session, business):
    d = _deal(session, business).deal
    deals.transition(session, d, DealStatus.paid)
    actions = session.scalars(
        select(AuditLog.action).where(AuditLog.business_id == business.id)
    ).all()
    assert "deal_created" in actions
    assert "status_changed" in actions


# ---------- FR-2: остаток из движений ----------


def test_stock_unknown_vs_zero(session, business):
    r = deals.create_deal_with_product(
        session,
        business,
        product_name="Пояс",
        qty=1,
        unit_price_minor=10_000,
    )
    assert stock.get_stock(session, business.id, r.product.id) is None  # неизвестен
    stock.add_movement(session, business.id, r.product.id, 0, "initial")
    assert stock.get_stock(session, business.id, r.product.id) == 0  # известен и равен нулю


def test_unknown_movement_kind_rejected(session, business):
    r = _deal(session, business)
    with pytest.raises(ValueError):
        stock.add_movement(session, business.id, r.product.id, 1, "teleport")
