"""FR-4 (статусы), FR-7 (сигнал без вывода), FR-8 (один активный вопрос),
FR-9 (мультитенантность), FR-10 (аудит)."""

from __future__ import annotations

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from aioffice.models import AuditLog, Business, DealStatus, Question, QuestionStatus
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


def test_fr8_second_active_question_blocked_by_database(session, business):
    """Инвариант «один активный на бизнес» держит СУБД, а не только код.

    До 3.1 `activate_next` был единственным сторожем: read-then-write без
    блокировки. Обойти его — не экзотика, а любая новая запись в обход очереди;
    и тогда FR-8 нарушался молча. Частичный уникальный индекс делает второй
    активный невозможным независимо от того, кто и как его пишет.
    """
    session.add(
        Question(
            business_id=business.id, author_role="logist", text="А?", status=QuestionStatus.active
        )
    )
    session.flush()
    session.add(
        Question(
            business_id=business.id, author_role="logist", text="Б?", status=QuestionStatus.active
        )
    )
    with pytest.raises(IntegrityError):
        session.flush()


def test_fr8_active_questions_of_different_businesses_coexist(session, business):
    """Индекс частичный и по бизнесу: у каждого арендатора свой активный слот (FR-9).

    Уникальность на всю таблицу заперла бы очередь всех бизнесов сразу — это была
    бы не защита инварианта, а его подмена.
    """
    other = Business(name="Второй", btype="goods", country="RU", currency="RUB", owner_name="Х")
    session.add(other)
    session.flush()
    session.add(
        Question(
            business_id=business.id, author_role="logist", text="А?", status=QuestionStatus.active
        )
    )
    session.add(
        Question(
            business_id=other.id, author_role="logist", text="Б?", status=QuestionStatus.active
        )
    )
    session.flush()  # разные бизнесы — не конфликт
    # ...а answered/digested не занимают слот вовсе: их сколько угодно.
    for status in (QuestionStatus.answered, QuestionStatus.digested, QuestionStatus.answered):
        session.add(
            Question(business_id=business.id, author_role="logist", text="В?", status=status)
        )
    session.flush()


def test_fr8_foreign_integrity_violation_not_taken_for_second_active_question(session, business):
    """Ветку «активный уже есть» открывает конкретный индекс, а не класс исключения.

    Широкий `except IntegrityError` выдавал бы за «активный уже есть» и обрыв FK,
    и любое будущее ограничение — врал бы о причине и прятал настоящую поломку.
    Проверяются обе формы драйверов (имя из `diag` psycopg / колонка SQLite)
    и обе стороны ответа.
    """
    session.add(
        Question(
            business_id=business.id, author_role="logist", text="А?", status=QuestionStatus.active
        )
    )
    session.flush()
    own = _integrity_error(
        session,
        Question(
            business_id=business.id, author_role="logist", text="Б?", status=QuestionStatus.active
        ),
    )
    assert questions._is_second_active_question(own)

    # Чужое нарушение — по той же таблице И по той же колонке, что у индекса:
    # самый близкий к своему случай, который классификатор обязан отвергнуть.
    # Совпадения подстроки «question.business_id» тут мало, нужен вид нарушения.
    foreign = _integrity_error(
        session,
        Question(business_id=None, author_role="logist", text="В?"),  # type: ignore[arg-type]
    )
    assert "question.business_id" in str(foreign.orig)  # колонка та же...
    assert not questions._is_second_active_question(foreign)  # ...а нарушение чужое

    # Форма psycopg: имя ограничения лежит в диагностике.
    assert questions._is_second_active_question(
        _wrap(_PgError(questions.ACTIVE_QUESTION_CONSTRAINT))
    )
    assert not questions._is_second_active_question(_wrap(_PgError("uq_product_business_name")))
    assert not questions._is_second_active_question(
        _wrap(Exception("FOREIGN KEY constraint failed"))
    )
    # Составное ограничение, начинающееся с той же колонки: список колонок сверяется
    # целиком, иначе вхождение подстроки выдало бы чужое нарушение за наше.
    assert not questions._is_second_active_question(
        _wrap(Exception("UNIQUE constraint failed: question.business_id, question.entity"))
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
    return IntegrityError("INSERT INTO question ...", {}, orig)


def _integrity_error(session, obj) -> IntegrityError:
    """Настоящее нарушение от СУБД: подделка диагностики ничего бы не доказала."""
    with pytest.raises(IntegrityError) as exc_info, session.begin_nested():
        session.add(obj)
        session.flush()
    return exc_info.value


def test_fr8_activate_next_rejects_unknown_business(session):
    """Очередь несуществующего бизнеса — ValueError, а не тихое «активировать нечего».

    Раньше возвращался `None`, неотличимый от «очередь пуста». Теперь очередь
    берётся под блокировку, и «заблокировал ничего» означало бы «пишу без
    блокировки» — та же логика, что в `stock.lock_product` (правило 5).
    """
    with pytest.raises(ValueError, match="не найден"):
        questions.activate_next(session, 10_000)


def test_fr8_foreign_integrity_violation_passes_through_activate_next(session, business):
    """Чужое нарушение целостности уходит наружу как есть, а не как «активный уже есть».

    Проверка идёт через сам `activate_next`, а не только через классификатор:
    спутай чужое нарушение с нашим — и вызывающий получит доменную ошибку вместо
    настоящей поломки, а причина потеряется навсегда.

    Автофлаш здесь выключен намеренно. С ним сломанную строку вымывает первый же
    `SELECT` внутри `lock_queue` — исключение прилетает ДО `try`, и тест зеленел бы
    даже с широким `except IntegrityError`, то есть проверял бы не ту ветку.
    Выключенный автофлаш доводит нарушение ровно до `session.flush()` в `try`.
    """
    questions.ask(session, business.id, "logist", "Вопрос?", priority=3)
    with session.no_autoflush:
        # Посторонняя сломанная строка: её подхватит флаш внутри activate_next.
        session.add(Question(business_id=None, author_role="logist", text="Битый"))  # type: ignore[arg-type]
        with pytest.raises(IntegrityError) as exc_info:  # не QuestionAlreadyActiveError
            questions.activate_next(session, business.id)
    assert not isinstance(exc_info.value, questions.QuestionAlreadyActiveError)
