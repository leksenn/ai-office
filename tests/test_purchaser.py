"""Итерация 3 — закупщик, счёт. SPEC-iter3, FR-12…FR-17 (+FR-7/FR-9 на новых сигналах)."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from aioffice.models import (
    AuditLog,
    Business,
    DealStatus,
    Question,
    QuestionStatus,
    Signal,
    SignalUrgency,
    StockMovement,
    utcnow,
)
from aioffice.roles import purchaser
from aioffice.services import questions, stock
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


def _audit(session, business, action):
    return session.scalars(
        select(AuditLog).where(AuditLog.business_id == business.id, AuditLog.action == action)
    ).all()


def _audit_actions(session, business):
    return [
        a.action
        for a in session.scalars(select(AuditLog).where(AuditLog.business_id == business.id)).all()
    ]


def _other_business(session, name="Чужой бизнес"):
    other = Business(name=name, btype="goods", country="US", currency="USD", owner_name="Bob")
    session.add(other)
    session.flush()
    return other


# ---------- FR-12: приход и коррекция ----------


def test_fr12_receive_stock_increases_stock_and_audits(session, business):
    result = _sale(session, business, initial_stock=5, qty=1)
    product = result.product
    purchaser.receive_stock(session, business.id, product.id, 10)
    assert stock.get_stock(session, business.id, product.id) == 14
    assert "stock_received" in _audit_actions(session, business)


def test_fr17_correction_movement_recorded(session, business):
    """Коррекция (вторая половина FR-12) достижима только через инвентаризацию FR-17."""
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


def test_fr12_receive_stock_rejects_blind_stock(session, business):
    """Приход при неизвестном остатке запрещён: NULL нельзя молча превращать в qty (FR-2)."""
    result = _sale(session, business, qty=1)  # без initial_stock — остаток неизвестен
    assert stock.get_stock(session, business.id, result.product.id) is None
    with pytest.raises(purchaser.BlindStockError, match="неизвестен"):
        purchaser.receive_stock(session, business.id, result.product.id, 10)
    assert _movements(session, business, "purchase") == []
    assert stock.get_stock(session, business.id, result.product.id) is None
    # Путь наружу: сначала инвентаризация, потом приход.
    purchaser.set_actual_stock(session, business.id, result.product.id, 2)
    purchaser.receive_stock(session, business.id, result.product.id, 10)
    assert stock.get_stock(session, business.id, result.product.id) == 12


def test_fr12_receive_stock_isolated_between_businesses(session, business):
    """Правило 5 / FR-9: чужая позиция не приходуется даже с валидным product_id."""
    result = _sale(session, business, initial_stock=5, qty=1)
    other = _other_business(session)
    with pytest.raises(ValueError, match="не принадлежит"):
        purchaser.receive_stock(session, other.id, result.product.id, 10)
    assert _movements(session, other, "purchase") == []
    assert stock.get_stock(session, business.id, result.product.id) == 4  # остаток A не тронут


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


def test_fr13_return_restock_skipped_when_sale_was_never_recorded(session, business):
    """Продажа шла при слепой зоне — списания не было, значит восстанавливать нечего.

    Иначе возврат материализует товар из воздуха (core-roles §4, правило
    восстановления остатка; правило 4 / FR-2).
    """
    result = _sale(session, business, qty=2)  # без initial_stock — остаток неизвестен
    deal = result.deal
    assert _movements(session, business, "sale") == []
    transition(session, deal, DealStatus.paid)
    transition(session, deal, DealStatus.shipped)
    transition(session, deal, DealStatus.returned)
    assert purchaser.confirm_return_restock(session, business.id, deal.id) == []
    assert _movements(session, business, "return_restock") == []
    assert stock.get_stock(session, business.id, result.product.id) is None
    # Владелец сказал «да», а остаток не изменился — молчать об этом нельзя.
    [signal] = _signals(session, business, "return_not_restocked")
    assert signal.fact == {"deal_id": deal.id, "restocked_qty": 0, "reason": "no_sale_movement"}
    # Закрытая задним числом слепая зона тоже не воскрешает списание:
    # инвентаризация уже посчитала полку по факту, а повтор отбивается по следу
    # в аудите — движения-то нет, защищать нечем.
    purchaser.set_actual_stock(session, business.id, result.product.id, 5)
    with pytest.raises(purchaser.AlreadyRestockedError, match="уже подтверждён"):
        purchaser.confirm_return_restock(session, business.id, deal.id)
    assert _movements(session, business, "return_restock") == []
    assert len(_audit(session, business, "return_restocked")) == 1
    assert stock.get_stock(session, business.id, result.product.id) == 5


def test_fr13_double_restock_blocked_by_db_constraint(session, business):
    """Гонка двух подтверждений: проверка в коде не спасает, спасает СУБД.

    Проверка «уже оприходовано?» и запись — не атомарны; две параллельные
    транзакции проходят проверку обе. Ограничение (deal_id, product_id, kind)
    делает второе движение невозможным. Дублируется на Postgres (FR-18).
    """
    result = _sale(session, business, initial_stock=5, qty=2)
    deal = result.deal
    transition(session, deal, DealStatus.paid)
    transition(session, deal, DealStatus.shipped)
    transition(session, deal, DealStatus.returned)
    purchaser.confirm_return_restock(session, business.id, deal.id)
    # Обход прикладной проверки — ровно то, что делает вторая транзакция в гонке.
    with pytest.raises(IntegrityError):
        stock.add_movement(session, business.id, result.product.id, 2, "return_restock", deal.id)
    session.rollback()


def test_fr13_only_own_constraint_becomes_domain_error():
    """Доменной ошибкой становится своё ограничение, чужие нарушения летят наверх.

    Широкий `except IntegrityError` выдавал бы за «уже оприходовано» и обрыв FK:
    владелец получал бы уверенное объяснение вместо настоящей поломки. Драйверы
    сообщают о нарушении по-разному — PostgreSQL именем ограничения, SQLite только
    колонками, — поэтому классификатор проверяется на обеих формах.
    """

    class Diag:
        def __init__(self, constraint_name: str) -> None:
            self.constraint_name = constraint_name

    class PgError(Exception):
        """Форма psycopg: имя ограничения лежит в диагностике."""

        def __init__(self, constraint_name: str) -> None:
            super().__init__(f'duplicate key value violates unique constraint "{constraint_name}"')
            self.diag = Diag(constraint_name)

    def wrap(orig: Exception) -> IntegrityError:
        return IntegrityError("INSERT INTO stock_movement ...", {}, orig)

    sqlite_double = Exception(
        "UNIQUE constraint failed: stock_movement.deal_id, "
        "stock_movement.product_id, stock_movement.kind"
    )
    assert purchaser._is_double_restock(wrap(sqlite_double))
    assert purchaser._is_double_restock(wrap(PgError(purchaser.RESTOCK_CONSTRAINT)))
    # Чужое нарушение целостности своим не притворяется.
    assert not purchaser._is_double_restock(wrap(Exception("FOREIGN KEY constraint failed")))
    assert not purchaser._is_double_restock(wrap(PgError("uq_product_business_name")))


def test_fr9_lock_product_rejects_foreign_business(session, business):
    """Блокировка чужой позиции — ValueError, а не молчаливое «заблокировал ничего».

    Молчание здесь означало бы «пишу в счётчик без блокировки»: заслон, которого
    нет, хуже заслона, которого не обещали (правило 5).
    """
    result = _sale(session, business, initial_stock=1, qty=1)
    other = _other_business(session)
    with pytest.raises(ValueError, match="не принадлежит"):
        stock.lock_product(session, other.id, result.product.id)


def test_fr8_return_question_closed_by_confirmation(session, business):
    """Минор 5: на вопрос ответили действием — слот единственного активного свободен."""
    result = _sale(session, business, initial_stock=5, qty=1)
    deal = result.deal
    transition(session, deal, DealStatus.paid)
    transition(session, deal, DealStatus.shipped)
    transition(session, deal, DealStatus.returned)
    question = session.scalars(
        select(Question).where(Question.entity == "deal", Question.entity_id == deal.id)
    ).one()
    questions.activate_next(session, business.id)
    purchaser.confirm_return_restock(session, business.id, deal.id)
    assert question.status is QuestionStatus.answered
    assert questions.get_active(session, business.id) is None
    # Очередь пошла дальше: следующий по приоритету вопрос активируется.
    questions.ask(session, business.id, "purchaser", "Срок поставки по «Кедам»?", priority=3)
    assert questions.activate_next(session, business.id) is not None


def _question_for(session, entity, entity_id):
    return session.scalars(
        select(Question).where(Question.entity == entity, Question.entity_id == entity_id)
    ).one()


def test_fr8_stock_question_closed_by_inventory(session, business):
    """На «сколько осталось?» отвечают инвентаризацией, а не текстом.

    Вопрос без привязки к предмету занимает единственный активный слот навсегда,
    и очередь бизнеса встаёт на первой же сделке со слепой зоной — то есть на
    штатном пути нового бизнеса, а не на краю.
    """
    result = _sale(session, business, qty=1)  # без initial_stock и без закупочной цены
    question = _question_for(session, "product_stock", result.product.id)
    assert questions.activate_next(session, business.id) is question  # приоритет 3
    assert question.status is QuestionStatus.active

    purchaser.set_actual_stock(session, business.id, result.product.id, 4)
    assert question.status is QuestionStatus.answered
    # Слот свободен, очередь пошла дальше — следующим идёт вопрос про цену.
    nxt = questions.activate_next(session, business.id)
    assert nxt is not None and nxt.entity == "product_cost"


def test_fr8_cost_question_closed_when_cost_price_arrives(session, business):
    """Закупочная цена, пришедшая со следующей сделкой, — тоже ответ действием.

    И закрывает она ровно свой вопрос: инвентаризация вопрос про цену не трогает,
    иначе одна привязка «product» гасила бы оба разом.
    """
    result = _sale(session, business, qty=1)
    cost_question = _question_for(session, "product_cost", result.product.id)
    stock_question = _question_for(session, "product_stock", result.product.id)

    purchaser.set_actual_stock(session, business.id, result.product.id, 4)
    assert cost_question.status is QuestionStatus.pending  # чужой вопрос не задет

    _sale(session, business, qty=1, cost_price_minor=300_000)
    assert cost_question.status is QuestionStatus.answered
    assert stock_question.status is QuestionStatus.answered


def test_fr13_audit_records_cancel_and_return_paths(session, business):
    """FR-13: оба пути отката оставляют след — иначе движение остатка без объяснения."""
    cancelled = _sale(session, business, initial_stock=5, qty=2)
    transition(session, cancelled.deal, DealStatus.cancelled)
    statuses = [a.payload for a in _audit(session, business, "status_changed")]
    assert {"from": "created", "to": "cancelled"} in statuses

    returned = _sale(session, business, qty=1)  # та же позиция, остаток известен
    transition(session, returned.deal, DealStatus.paid)
    transition(session, returned.deal, DealStatus.shipped)
    transition(session, returned.deal, DealStatus.returned)
    purchaser.confirm_return_restock(session, business.id, returned.deal.id)
    [restocked] = _audit(session, business, "return_restocked")
    assert restocked.actor == "owner" and restocked.entity == "deal"
    assert restocked.entity_id == returned.deal.id
    assert restocked.payload == {"qty": 1}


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


def test_fr14_restocked_return_excluded_like_cancel(session, business):
    """Оприходованный возврат исключает продажу так же, как отмена: товар на полке.

    Асимметрия «отмену учитываем, возврат нет» завышала бы скорость и упущенную
    выгоду по позициям, которые чаще всего возвращают.
    """
    first = _sale(session, business, initial_stock=10, qty=2)
    returned = _sale(session, business, qty=3)
    for status in (DealStatus.paid, DealStatus.shipped, DealStatus.returned):
        transition(session, returned.deal, status)
    before = purchaser.sales_velocity(session, business.id, first.product.id)
    assert (before.qty_net_window, before.sales_count) == (5, 2)  # без движения — продажа в силе
    purchaser.confirm_return_restock(session, business.id, returned.deal.id)
    after = purchaser.sales_velocity(session, business.id, first.product.id)
    assert (after.qty_net_window, after.sales_count) == (2, 1)


def test_fr14_window_boundary_movement_counted_once(session, business):
    """Минор 3: движение ровно на стыке окон принадлежит одному окну, а не обоим."""
    now = utcnow()
    result = _sale(session, business, initial_stock=100, qty=2)
    movement = session.scalars(
        select(StockMovement).where(
            StockMovement.deal_id == result.deal.id, StockMovement.kind == "sale"
        )
    ).one()
    movement.at = now - timedelta(days=purchaser.VELOCITY_WINDOW_DAYS)  # ровно граница
    session.flush()
    window = timedelta(days=purchaser.VELOCITY_WINDOW_DAYS)
    current = purchaser._window_sales(session, business.id, result.product.id, now - window, now)
    previous = purchaser._window_sales(
        session, business.id, result.product.id, now - 2 * window, now - window
    )
    assert (current[1], previous[1]) == (0, 1)  # посчитано один раз, в предыдущем окне


def test_fr14_compensation_belongs_to_window_of_its_sale(session, business):
    """Отмена относится к окну своей продажи, а не своей даты.

    Продажа была за окном, отменили сегодня: внутри текущего окна не должно
    появиться фантомного минуса, а прошлое окно обязано потерять эту продажу —
    и в qty, и в счётчике сделок. Иначе два числа одного факта описывают разные
    периоды, и «обвал вдвое» выглядит как обвал вчетверо.
    """
    first = _sale(session, business, initial_stock=10, qty=1)
    second = _sale(session, business, qty=3, days_ago=20)  # продажа в прошлом окне
    transition(session, second.deal, DealStatus.cancelled)  # компенсация сегодня

    velocity = purchaser.sales_velocity(session, business.id, first.product.id)
    assert velocity.qty_net_window == 1  # только сегодняшняя продажа, без фантома
    assert velocity.sales_count == 1

    window = timedelta(days=purchaser.VELOCITY_WINDOW_DAYS)
    now = utcnow()
    previous = purchaser._window_sales(
        session, business.id, first.product.id, now - 2 * window, now - window
    )
    assert previous == (0, 0)  # отменённая продажа выпала из своего окна целиком


# ---------- FR-15: отсечка и упущенная выгода ----------


def test_fr15_depletion_fact_emitted_by_core_without_calling_role(session, business):
    """Ядро в момент обнуления кладёт в шину факт, а не зовёт закупщика (core-roles §1).

    Факт от логиста — без выгоды и выводов: считать упущенное — работа закупщика.
    """
    result = _sale(session, business, initial_stock=1, qty=1)
    [signal] = _signals(session, business, "stock_depleted")
    assert signal.source_role == "logist"
    assert signal.fact == {
        "product_id": result.product.id,
        "product_name": result.product.name,
        "stock": 0,
        "qty_sold": 1,
    }
    assert _signals(session, business, "stockout") == []  # обогащение — в review()


def test_fr15_stockout_signal_emitted_on_depletion_with_lost_revenue(session, business):
    price = 500_000
    _sale(session, business, initial_stock=3, qty=1, price=price)
    _sale(session, business, qty=1, price=price)
    _sale(session, business, qty=1, price=price)
    purchaser.review(session, business)
    [signal] = _signals(session, business, "stockout")
    assert signal.source_role == "purchaser"
    assert signal.fact["stock_now"] == 0
    # Отсечка идёт прямо сейчас: остатка «на момент обнуления» отдельно нет.
    assert "stock_at_depletion" not in signal.fact
    expected = 3 * price // purchaser.VELOCITY_WINDOW_DAYS
    assert signal.fact["lost_revenue_minor_per_day"] == expected
    # Правило 3: сумма всегда с валютой — бизнесы разновалютные.
    assert signal.fact["currency"] == business.currency
    # До нуля не доходили — критики «продано отсутствующее» быть не должно.
    assert _signals(session, business, "sold_missing_stock") == []


def test_fr15_stockout_recorded_even_if_shelf_refilled_before_review(session, business):
    """Отсечка, закрытая до обхода, всё равно попадает в сигнал.

    Опрос текущего остатка её теряет: полка снова полная — значит «ничего не было».
    Терялась бы она тем вернее, чем быстрее владелец пополняет склад, то есть
    ровно у аккуратных. Разбирается факт `stock_depleted` из шины (FR-15).
    """
    price = 500_000
    result = _sale(session, business, initial_stock=3, qty=1, price=price)
    _sale(session, business, qty=1, price=price)
    _sale(session, business, qty=1, price=price)  # остаток 0 — факт отсечки в шине
    purchaser.receive_stock(session, business.id, result.product.id, 5)  # полку пополнили
    assert stock.get_stock(session, business.id, result.product.id) == 5

    emitted = purchaser.review(session, business)
    [signal] = [s for s in emitted if s.type == "stockout"]
    assert signal.source_role == "purchaser"
    assert signal.fact["stock_at_depletion"] == 0  # остаток на момент обнуления
    assert signal.fact["stock_now"] == 5  # и честный текущий — «отсечки не было» не говорим
    assert "depleted_at" in signal.fact
    assert signal.fact["lost_revenue_minor_per_day"] == 3 * price // purchaser.VELOCITY_WINDOW_DAYS
    assert signal.fact["currency"] == business.currency
    # Дедуп 24 ч работает и на этом пути: повторный обход сигнал не задваивает.
    purchaser.review(session, business)
    assert len(_signals(session, business, "stockout")) == 1


def test_fr15_depletion_survives_pause_between_reviews_longer_than_dedup(session, business):
    """Факт отсечки ждёт разбора столько, сколько нужно: возраст его не отменяет.

    Пока разобранность выводилась из окна дедупликации, обход, отставший больше
    чем на SIGNAL_DEDUP_HOURS, не видел факт вовсе — отсечка пропадала молча.
    Каденс review() нигде не задан, так что «зовут часто» — не гарантия, а надежда.
    """
    price = 500_000
    result = _sale(session, business, initial_stock=3, qty=1, price=price)
    _sale(session, business, qty=1, price=price)
    _sale(session, business, qty=1, price=price)  # остаток 0 — факт отсечки в шине
    purchaser.receive_stock(session, business.id, result.product.id, 5)  # полку пополнили

    late = utcnow() + timedelta(hours=purchaser.SIGNAL_DEDUP_HOURS + 1)
    emitted = purchaser.review(session, business, now=late)
    [signal] = [s for s in emitted if s.type == "stockout"]
    assert signal.fact["stock_at_depletion"] == 0  # остаток на момент обнуления
    assert signal.fact["stock_now"] == 5
    assert "depleted_at" in signal.fact

    # И не задваивается на следующем таком же опоздании: ответ в шине уже есть.
    later = late + timedelta(hours=purchaser.SIGNAL_DEDUP_HOURS + 1)
    assert [s for s in purchaser.review(session, business, now=later) if s.type == "stockout"] == []
    assert len(_signals(session, business, "stockout")) == 1


def test_fr15_unknown_stock_at_depletion_is_absent_not_zero(session, business):
    """Факт из шины без остатка → ключа нет. Неизвестное не подменяется нулём (правило 4).

    Ноль здесь врёт дважды: он и сам факт, которого не наблюдали, и повод посчитать
    от него упущенную выгоду. Текущий остаток при этом известен и назван честно.
    """
    result = _sale(session, business, initial_stock=3, qty=1)  # остаток 2 — полка не пуста
    emit(  # факт отсечки без поля остатка: чужой источник или старая запись в шине
        session,
        business.id,
        "logist",
        "stock_depleted",
        {"product_id": result.product.id, "product_name": result.product.name},
        SignalUrgency.consulting,
    )
    [signal] = [s for s in purchaser.review(session, business) if s.type == "stockout"]
    assert "stock_at_depletion" not in signal.fact
    assert signal.fact["stock_now"] == 2
    assert "depleted_at" in signal.fact


def test_fr15_review_survives_depletion_fact_for_blind_spot_product(session, business):
    """Один противоречивый факт из шины не роняет весь обход.

    Отсечки при неизвестном остатке не бывает, но шина открыта — факт может прийти
    откуда угодно. Раньше он выбрасывал `BlindStockError` из хвоста review(), и
    молчали все позиции бизнеса разом. Молчали бы навсегда: факт остаётся
    неразобранным, следующий обход умирает на нём же.
    """
    blind = _sale(session, business, name="Куртка", qty=1)  # остаток неизвестен
    _sale(session, business, name="Кеды", initial_stock=10, qty=1, days_ago=20)
    emit(
        session,
        business.id,
        "logist",
        "stock_depleted",
        {"product_id": blind.product.id, "product_name": "Куртка", "stock": 0},
        SignalUrgency.consulting,
    )
    emitted = purchaser.review(session, business)
    assert [s.type for s in emitted] == ["stale_position"]  # обход дошёл до конца
    assert _signals(session, business, "stockout") == []  # отсечку не выдумали


def test_fr15_on_stock_depleted_rejects_unknown_stock(session, business):
    """Отсечка при неизвестном остатке — противоречие: обнулиться может только счётное.

    Внутри review() ветка отсечена, но функция публичная: снаружи она обязана
    сказать прямо, а не выдать сигнал с «stock_now»: null (правило 4 / FR-2).
    """
    result = _sale(session, business, qty=1)  # без initial_stock — остаток неизвестен
    with pytest.raises(purchaser.BlindStockError, match="неизвестен"):
        purchaser.on_stock_depleted(session, business, result.product)
    assert _signals(session, business, "stockout") == []


def test_fr15_stockout_without_velocity_has_no_lost_revenue_field(session, business):
    """Скорость неизвестна → поля выгоды нет (и валюты тоже), а не ноль (правило 4)."""
    _sale(session, business, initial_stock=1, qty=1)  # одна продажа — скорость неизвестна
    purchaser.review(session, business)
    [signal] = _signals(session, business, "stockout")
    assert signal.fact["stock_now"] == 0
    assert "lost_revenue_minor_per_day" not in signal.fact
    assert "currency" not in signal.fact


def test_fr15_lost_revenue_ignores_compensated_sales(session, business):
    """Выгода считается по состоявшимся продажам: отменённая в счёт не идёт.

    Иначе упущенная выгода назначается за товар, который вернулся на полку.
    """
    price = 500_000
    result = _sale(session, business, initial_stock=8, qty=5, days_ago=10)
    for _ in range(3):
        _sale(session, business, qty=1, price=price)  # три продажи в окне, остаток 0
    transition(session, result.deal, DealStatus.cancelled)  # крупная продажа не состоялась

    [signal] = [s for s in purchaser.review(session, business) if s.type == "stockout"]
    assert signal.fact["qty_sold_window"] == 3  # 3 живые продажи, отменённые 5 штук — мимо
    assert signal.fact["lost_revenue_minor_per_day"] == 3 * price // purchaser.VELOCITY_WINDOW_DAYS
    assert signal.fact["currency"] == business.currency


def test_fr15_stockout_without_price_has_no_lost_revenue_field(session, business):
    """Цена неизвестна → выгоду не выдумываем, факт продаж при этом честный."""
    first = _sale(session, business, initial_stock=3, qty=1)
    first.product.sale_price_minor = None  # цена ушла в слепую зону
    session.flush()
    _sale(session, business, qty=1)
    _sale(session, business, qty=1)  # остаток 0 при трёх продажах: скорость известна
    purchaser.review(session, business)
    [signal] = _signals(session, business, "stockout")
    assert signal.fact["qty_sold_window"] == 3
    assert "lost_revenue_minor_per_day" not in signal.fact
    assert "currency" not in signal.fact


# ---------- FR-16: идемпотентный review() ----------


def test_fr16_review_idempotent_within_24h(session, business):
    _sale(session, business, initial_stock=1, qty=1)  # отсечка: факт stock_depleted в шине
    purchaser.review(session, business)
    assert len(_signals(session, business, "stockout")) == 1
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


def test_fr16_velocity_change_catches_collapse(session, business):
    """Обвал продаж (10 → 1) сигналится, хотя сделок в текущем окне меньше минимума.

    Гейт по числу сделок текущего окна как раз и глушил самый ценный случай:
    «позиция встала», а stale_position ждёт полных STALE_DAYS тишины.
    """
    result = _sale(session, business, initial_stock=100, qty=4, days_ago=20)
    _sale(session, business, qty=3, days_ago=18)
    _sale(session, business, qty=3, days_ago=16)  # предыдущее окно: 10 шт, 3 сделки
    _sale(session, business, qty=1, days_ago=2)  # текущее окно: 1 шт, 1 сделка
    emitted = purchaser.review(session, business)
    [signal] = [s for s in emitted if s.type == "velocity_change"]
    assert signal.fact["product_id"] == result.product.id
    assert signal.fact["qty_window_current"] == 1
    assert signal.fact["qty_window_previous"] == 10
    assert signal.fact["sales_count_current"] == 1
    assert signal.fact["sales_count_previous"] == 3
    # Факт без вывода: «позиция умирает» скажет консалтинг (FR-7).
    assert not {"conclusion", "verdict", "recommendation", "advice"} & set(signal.fact)


def test_fr16_velocity_change_needs_solid_base_window(session, business):
    """Микробаза не сравнивается: одна продажа в прошлом окне — не тренд, а совпадение.

    Гейт по предыдущему окну — единственное, что осталось после снятия гейта по
    текущему (см. test_fr16_velocity_change_catches_collapse). Без него «была одна
    продажа, стало пять» уходит наверх как двукратный рост, и консалтинг получает
    шум вместо сигнала — тем гуще, чем меньше бизнес, то есть у всех наших.
    """
    _sale(session, business, initial_stock=100, qty=1, days_ago=20)  # база: 1 сделка, 1 шт
    for days_ago in (6, 5, 4, 3, 2):
        _sale(session, business, qty=1, days_ago=days_ago)  # текущее окно: 5 сделок, 5 шт
    emitted = purchaser.review(session, business)
    assert [s for s in emitted if s.type == "velocity_change"] == []
    assert _signals(session, business, "velocity_change") == []


def test_fr16_dedup_is_per_product_not_per_type(session, business):
    """Дедуп 24 ч режет повтор по позиции, а не гасит вторую позицию того же типа."""
    _sale(session, business, name="Кеды", initial_stock=1, qty=1)
    _sale(session, business, name="Куртка", initial_stock=1, qty=1)
    purchaser.review(session, business)
    stockouts = _signals(session, business, "stockout")
    assert len({s.fact["product_name"] for s in stockouts}) == 2
    purchaser.review(session, business)
    assert len(_signals(session, business, "stockout")) == 2  # обе позиции, без дублей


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


def test_fr17_inventory_without_diff_still_audited(session, business):
    """Минор 4: сверка сошлась — движения нет, но след есть.

    «Не считали» и «посчитали, всё сошлось» — разные факты (FR-17, FR-10).
    """
    result = _sale(session, business, initial_stock=5, qty=1)
    assert purchaser.set_actual_stock(session, business.id, result.product.id, 4) is None
    assert _movements(session, business, "correction") == []
    [entry] = _audit(session, business, "stock_inventory")
    assert entry.payload == {"was": 4, "actual": 4, "diff": 0}
    assert _signals(session, business, "stock_mismatch") == []


def test_fr17_inventory_rejects_negative_actual_stock(session, business):
    result = _sale(session, business, initial_stock=5, qty=1)
    with pytest.raises(ValueError, match="отрицательным"):
        purchaser.set_actual_stock(session, business.id, result.product.id, -1)
    assert _movements(session, business, "correction") == []
    assert stock.get_stock(session, business.id, result.product.id) == 4


def test_fr17_inventory_isolated_between_businesses(session, business):
    """Правило 5 / FR-9: инвентаризация чужой позиции невозможна."""
    result = _sale(session, business, initial_stock=5, qty=1)
    other = _other_business(session)
    with pytest.raises(ValueError, match="не принадлежит"):
        purchaser.set_actual_stock(session, other.id, result.product.id, 99)
    assert _movements(session, other, "correction") == []
    assert _movements(session, other, "initial") == []
    assert stock.get_stock(session, business.id, result.product.id) == 4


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
    other = _other_business(session)
    assert purchaser.review(session, other) == []
    assert _signals(session, other, "stockout") == []


# ---------- Критерий закрытия: сквозной сценарий SPEC-iter3 ----------


def test_e2e_iter3_stock_to_stockout_to_cancel_to_review(session, business):
    """Запас 3 → три продажи → факт отсечки → обогащение в review() → отмена → без дублей."""
    first = _sale(session, business, initial_stock=3, qty=1)
    _sale(session, business, qty=1)
    last = _sale(session, business, qty=1)
    assert stock.get_stock(session, business.id, first.product.id) == 0
    # Ядро положило в шину факт, роль его не вызывали (core-roles §1).
    [depleted] = _signals(session, business, "stock_depleted")
    assert depleted.source_role == "logist"
    # Обогащение упущенной выгодой — работа закупщика в его обходе.
    purchaser.review(session, business)
    [stockout] = _signals(session, business, "stockout")
    assert "lost_revenue_minor_per_day" in stockout.fact
    transition(session, last.deal, DealStatus.cancelled)
    assert stock.get_stock(session, business.id, first.product.id) == 1
    purchaser.review(session, business)
    purchaser.review(session, business)
    assert len(_signals(session, business, "stockout")) == 1  # не задвоился
    assert len(_signals(session, business, "deal_cancelled")) == 1
