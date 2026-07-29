"""FR-18: инварианты уровня СУБД на реальном PostgreSQL (testcontainers).

Закрытие долга модуля 1 (spec-module1 §4.1): зелёный SQLite не доказывает Postgres.
Без Docker — автоматический skip: локальный прогон владельца не краснеет.
В CI (AIOFFICE_REQUIRE_PG=1) skip отключён: без Docker тесты упадут, а не пропустятся.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import NoReturn

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from aioffice.models import (
    Base,
    Business,
    Deal,
    DealLine,
    DealStatus,
    Product,
    Question,
    QuestionStatus,
    Signal,
    StockMovement,
)
from aioffice.roles import purchaser
from aioffice.services import deals

ROOT = Path(__file__).resolve().parent.parent

_REQUIRE_PG = os.environ.get("AIOFFICE_REQUIRE_PG") == "1"

pytestmark = pytest.mark.pg


#: Целевая СУБД — PostgreSQL 16+ (dev-kickoff §1); образ переопределяем локально,
#: если 16 недоступен для pull (проверяемые инварианты одинаковы с 15).
PG_IMAGE = os.environ.get("AIOFFICE_PG_IMAGE", "postgres:16-alpine")


#: Отказы старта контейнера: docker недоступен, образ не тянется, порт занят.
#: DockerException — не OSError, поэтому перечисляем явно (ловить всё подряд нельзя).
_STARTUP_ERRORS: tuple[type[Exception], ...] = (OSError, RuntimeError)
try:
    from docker.errors import DockerException
    from testcontainers.core.exceptions import ContainerStartException

    _STARTUP_ERRORS += (DockerException, ContainerStartException)
except ImportError:  # pragma: no cover — отсутствие пакета ловит сам _unavailable
    pass


def _unavailable(reason: str) -> NoReturn:
    """Контейнер не поднялся: локально — честный skip, в CI — провал.

    Проверять живость демона бесполезно: демон бывает жив, а образ не тянется
    (прокси, реестр, лимиты) — тогда «skip» превращался в error и FR-18
    оставался недоказанным молча.
    """
    if _REQUIRE_PG:
        pytest.fail(f"AIOFFICE_REQUIRE_PG=1, но PostgreSQL недоступен: {reason}")
    pytest.skip(f"PostgreSQL недоступен ({reason}) — pg-тесты пропущены; в CI обязательны")


@pytest.fixture(scope="module")
def pg_url():
    try:
        try:
            from testcontainers.community.postgres import PostgresContainer
        except ImportError:  # testcontainers < 4.x раскладки community
            from testcontainers.postgres import PostgresContainer
    except ImportError as exc:
        _unavailable(f"testcontainers не установлен: {exc}")

    container = PostgresContainer(PG_IMAGE, driver="psycopg")
    try:
        container.start()
    except _STARTUP_ERRORS as exc:
        _unavailable(f"{PG_IMAGE} не запустился: {type(exc).__name__}: {exc}")
    try:
        yield container.get_connection_url()
    finally:
        container.stop()


@pytest.fixture()
def pg_engine(pg_url):
    engine = sa.create_engine(pg_url)
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture()
def pg_session(pg_engine):
    with Session(pg_engine) as session:
        yield session


def _business(session: Session, name: str = "Бизнес") -> Business:
    business = Business(name=name, btype="goods", country="RU", currency="RUB", owner_name="Лёха")
    session.add(business)
    session.flush()
    return business


# ---------- Согласованность миграций и моделей ----------


def _schema_snapshot(engine: sa.Engine) -> dict:
    """Отражённая схема: колонки/типы/nullable, PK, UQ, FK, индексы."""
    inspector = sa.inspect(engine)
    snapshot: dict = {}
    for table in inspector.get_table_names():
        if table == "alembic_version":
            continue
        snapshot[table] = {
            "columns": {
                c["name"]: (str(c["type"]), bool(c["nullable"]))
                for c in inspector.get_columns(table)
            },
            "pk": tuple(inspector.get_pk_constraint(table)["constrained_columns"]),
            "uq": sorted(
                tuple(sorted(u["column_names"])) for u in inspector.get_unique_constraints(table)
            ),
            "fk": sorted(
                (
                    tuple(fk["constrained_columns"]),
                    fk["referred_table"],
                    tuple(fk["referred_columns"]),
                )
                for fk in inspector.get_foreign_keys(table)
            ),
            "ix": sorted(
                (tuple(i["column_names"]), bool(i["unique"])) for i in inspector.get_indexes(table)
            ),
        }
    return snapshot


def test_fr18_alembic_upgrade_head_matches_create_all_schema(pg_url):
    """alembic upgrade head == Base.metadata.create_all — иначе разъехались молча."""
    from alembic.config import Config

    from alembic import command

    engine = sa.create_engine(pg_url)
    try:
        config = Config(str(ROOT / "alembic.ini"))
        config.set_main_option("script_location", str(ROOT / "alembic"))
        config.set_main_option("sqlalchemy.url", pg_url)

        command.upgrade(config, "head")
        migrated = _schema_snapshot(engine)
        command.downgrade(config, "base")  # заодно доказывает обратимость ревизии
        with engine.begin() as conn:
            conn.execute(sa.text("DROP TABLE IF EXISTS alembic_version"))

        Base.metadata.create_all(engine)
        created = _schema_snapshot(engine)
        Base.metadata.drop_all(engine)

        assert migrated == created, "Миграции и модели дают разные схемы"
        assert set(created) == {
            "business",
            "product",
            "deal",
            "deal_line",
            "stock_movement",
            "signal",
            "question",
            "audit_log",
        }
    finally:
        engine.dispose()


# ---------- Инварианты, которым SQLite не судья ----------


def test_fr18_unique_product_name_per_business_on_postgres(pg_session):
    business = _business(pg_session)
    pg_session.add(Product(business_id=business.id, name="Кеды"))
    pg_session.flush()
    pg_session.add(Product(business_id=business.id, name="Кеды"))
    with pytest.raises(sa.exc.IntegrityError):
        pg_session.flush()


def test_fr18_currency_not_null_on_postgres(pg_session):
    business = _business(pg_session)
    pg_session.add(
        DealLine(
            business_id=business.id,
            deal_id=1,
            product_id=1,
            qty=1,
            unit_price_minor=100,
            currency=None,  # type: ignore[arg-type]
        )
    )
    with pytest.raises(sa.exc.IntegrityError):
        pg_session.flush()


def test_fr13_double_restock_blocked_across_transactions_on_postgres(pg_engine):
    """Гонка двойного restock: транзакция-проигравшая падает, остаток не удваивается.

    Именно межтранзакционный случай SQLite не доказывает: там всё в одном
    соединении. Проверка «уже оприходовано?» в коде обе транзакции пропускает —
    держит ограничение uq_movement_deal_product_kind.
    """
    with Session(pg_engine) as setup:
        business = _business(setup)
        product = Product(business_id=business.id, name="Кеды")
        deal = Deal(business_id=business.id, channel="manual")
        setup.add_all([product, deal])
        setup.commit()
        business_id, product_id, deal_id = business.id, product.id, deal.id

    def restock(session: Session) -> None:
        session.add(
            StockMovement(
                business_id=business_id,
                product_id=product_id,
                qty_delta=2,
                kind="return_restock",
                deal_id=deal_id,
            )
        )
        session.flush()

    with Session(pg_engine) as first, Session(pg_engine) as second:
        restock(first)
        first.commit()  # первая транзакция успела
        with pytest.raises(sa.exc.IntegrityError):
            restock(second)  # вторая приходует то же самое — СУБД не даёт
        second.rollback()

    with Session(pg_engine) as check:
        total = check.scalar(
            sa.select(sa.func.coalesce(sa.func.sum(StockMovement.qty_delta), 0)).where(
                StockMovement.deal_id == deal_id
            )
        )
        assert total == 2  # остаток восстановлен один раз, а не дважды


def test_fr13_concurrent_confirm_returns_domain_error_on_postgres(pg_engine):
    """Гонка через прикладной путь: проигравшая транзакция получает доменную ошибку.

    ЕДИНСТВЕННЫЙ тест под REPEATABLE READ, и это осознанное исключение. Протокол
    блокировок (`stock.lock_product`) рассчитан на READ COMMITTED — умолчание
    PostgreSQL и режим всего остального кода: там транзакция, отстоявшая очередь на
    строке, перечитывает зафиксированное состояние. Под снимком она увидела бы своё
    старое чтение, и блокировки перестали бы быть заслоном. Здесь снимок берётся
    именно затем, чтобы блокировки убрать из уравнения и проверить то, что стоит за
    ними: заслон уровня СУБД `uq_movement_deal_product_kind`.

    Снимок воспроизводит гонку без потоков и таймингов: вторая транзакция читает
    состояние «ещё не оприходовано» и проходит прикладную проверку — как и в
    настоящей гонке. Дальше её ловит ограничение, и наружу обязана уйти
    `AlreadyRestockedError`, а не сырой `IntegrityError` драйвера: FR-13 заявляет
    «двойное восстановление невозможно», а не «падает как получится».
    """
    with Session(pg_engine) as setup:
        business = _business(setup)
        product = Product(business_id=business.id, name="Кеды")
        deal = Deal(business_id=business.id, channel="manual", status=DealStatus.returned)
        setup.add_all([product, deal])
        setup.flush()
        setup.add(
            StockMovement(
                business_id=business.id,
                product_id=product.id,
                qty_delta=-2,
                kind="sale",
                deal_id=deal.id,
            )
        )
        setup.commit()
        business_id, deal_id, product_id = business.id, deal.id, product.id

    snapshot_engine = pg_engine.execution_options(isolation_level="REPEATABLE READ")
    with Session(snapshot_engine) as loser, Session(pg_engine) as winner:
        loser.get(Deal, deal_id)  # снимок взят до чужого коммита
        purchaser.confirm_return_restock(winner, business_id, deal_id)
        winner.commit()

        with pytest.raises(purchaser.AlreadyRestockedError):
            purchaser.confirm_return_restock(loser, business_id, deal_id)
        loser.rollback()

    with Session(pg_engine) as check:
        total = check.scalar(
            sa.select(sa.func.coalesce(sa.func.sum(StockMovement.qty_delta), 0)).where(
                StockMovement.product_id == product_id
            )
        )
        assert total == 0  # −2 продажа + 2 возврат: восстановлено ровно один раз


def test_fr4_transition_validates_against_committed_status_on_postgres(pg_engine):
    """Матрица сверяется с зафиксированным статусом, а не с тем, что транзакция
    прочитала раньше.

    Сценарий потери записи: транзакция читает `created`, пока другая отменяет
    сделку и коммитит. Проверка по памяти разрешит `created -> paid`, и оплаченной
    окажется сделка, товар по которой уже вернули на полку. Блокировка строки сама
    по себе от этого не спасает: `UPDATE` и так берёт её при записи — спасает
    перечитывание статуса перед проверкой.
    """
    with Session(pg_engine) as setup:
        business = _business(setup)
        deal = Deal(business_id=business.id, channel="manual")
        setup.add(deal)
        setup.commit()
        deal_id = deal.id

    with Session(pg_engine) as stale, Session(pg_engine) as writer:
        stale_deal = stale.get(Deal, deal_id)
        assert stale_deal.status is DealStatus.created  # прочитано до чужого коммита
        deals.transition(writer, writer.get(Deal, deal_id), DealStatus.cancelled)
        writer.commit()
        with pytest.raises(deals.InvalidTransition):
            deals.transition(stale, stale_deal, DealStatus.paid)
        stale.rollback()

    with Session(pg_engine) as check:
        assert check.get(Deal, deal_id).status is DealStatus.cancelled  # запись не потеряна


def test_fr5_concurrent_sales_serialize_on_product_row_on_postgres(pg_engine):
    """Две продажи одной позиции не считают остаток одновременно.

    Без блокировки обе транзакции читают остаток 1, обе списывают: реальный остаток
    уходит в −1, но каждая считает свой `stock_after = 0` — и критика «продано
    отсутствующее» (FR-6) не эмитится ни разу. Тихая ошибка там, где обещана громкая.

    Заслон проверяем сам, а не его последствия: пока первая сделка не зафиксирована,
    вторая ждёт на строке позиции и падает по `lock_timeout`. Ожидание — это и есть
    доказательство; уберут `with_for_update()` — вторая пройдёт насквозь и тест
    покраснеет. Потоки для этого не нужны, а значит нет и плавающих таймингов.
    """
    with Session(pg_engine) as setup:
        business = _business(setup)
        product = Product(business_id=business.id, name="Кеды", sale_price_minor=500_000)
        setup.add(product)
        setup.flush()
        setup.add(
            StockMovement(
                business_id=business.id, product_id=product.id, qty_delta=1, kind="initial"
            )
        )
        setup.commit()
        business_id, product_id = business.id, product.id

    def sell(session: Session):
        return deals.create_deal_with_product(
            session,
            session.get(Business, business_id),
            product_name="Кеды",
            qty=1,
            unit_price_minor=500_000,
        )

    with Session(pg_engine) as first, Session(pg_engine) as second:
        first_result = sell(first)  # блокировка строки позиции у первой транзакции
        assert first_result.stock_after == 0

        second.execute(sa.text("SET LOCAL lock_timeout = '250ms'"))
        with pytest.raises(sa.exc.OperationalError):
            sell(second)  # остаток читать нельзя, пока первая не решила свою судьбу
        second.rollback()
        first.commit()

    # После фиксации первой вторая видит настоящий остаток и говорит о нём громко.
    with Session(pg_engine) as third:
        result = sell(third)
        assert result.stock_after == -1
        assert result.critical == ["sold_missing_stock"]
        third.commit()

    with Session(pg_engine) as check:
        total = check.scalar(
            sa.select(sa.func.coalesce(sa.func.sum(StockMovement.qty_delta), 0)).where(
                StockMovement.product_id == product_id
            )
        )
        assert total == -1  # 1 приход − 2 продажи: минус виден, а не замазан


@pytest.mark.parametrize("reversal", ["cancel", "return_restock"])
def test_fr13_reversals_take_product_lock_on_postgres(pg_engine, reversal):
    """Разворот держит строку позиции сам, а не через побочный эффект чужого механизма.

    Вставка движения и так берёт на родительской строке `FOR KEY SHARE` — этого
    требует внешний ключ. Побочно этого хватает, чтобы придержать продажу: она берёт
    `FOR UPDATE`, а он с `KEY SHARE` конфликтует. Поэтому сценарная проверка «продажа
    ждёт отмену» зеленеет и без `lock_product` — заслон держит FK, а не протокол.
    Гарантией это не является: уйдёт FK, поменяется порядок операций — и
    сериализация пропадёт молча, ровно как пропадала бы отсечка.

    Пробуем то, что отличает протокол от FK: `FOR NO KEY UPDATE` совместим с
    `KEY SHARE`, но конфликтует с `FOR UPDATE`. Ждёт — значит разворот взял строку
    эксклюзивно сам. Обе ветки разворота (FR-13) проверяются одинаково.
    """
    with Session(pg_engine) as setup:
        business = _business(setup)
        result = deals.create_deal_with_product(
            setup, business, product_name="Кеды", qty=2, unit_price_minor=500_000, initial_stock=5
        )
        deal = result.deal
        if reversal == "return_restock":
            for status in (DealStatus.paid, DealStatus.shipped, DealStatus.returned):
                deals.transition(setup, deal, status)
        setup.commit()
        business_id, deal_id, product_id = business.id, deal.id, result.product.id

    with Session(pg_engine) as writer, Session(pg_engine) as probe:
        if reversal == "cancel":
            deals.transition(writer, writer.get(Deal, deal_id), DealStatus.cancelled)
        else:
            purchaser.confirm_return_restock(writer, business_id, deal_id)

        probe.execute(sa.text("SET LOCAL lock_timeout = '250ms'"))
        with pytest.raises(sa.exc.OperationalError):
            probe.execute(
                sa.text("SELECT id FROM product WHERE id = :id FOR NO KEY UPDATE"),
                {"id": product_id},
            )
        probe.rollback()
        writer.commit()

    with Session(pg_engine) as check:
        total = check.scalar(
            sa.select(sa.func.coalesce(sa.func.sum(StockMovement.qty_delta), 0)).where(
                StockMovement.product_id == product_id
            )
        )
        assert total == 5  # 5 приход − 2 продажа + 2 разворот


def test_fr15_cancel_and_sale_do_not_produce_phantom_stockout_on_postgres(pg_engine):
    """Отмена и продажа по одной позиции не идут одновременно — иначе отсечка-призрак.

    Отмена возвращает товар на полку, но пишет она в тот же счётчик, из которого
    продажа читает остаток. Пройди отмена мимо сериализации — продажа последней
    единицы не увидела бы возвращённый товар, решила бы, что полка обнулилась, и
    в шину ушёл бы `stock_depleted`, а из него в `review()` — упущенная выгода за
    товар, который всё это время лежал на складе. Ложный факт хуже пропущенного:
    опровергать его некому.

    Тест сценарный: он фиксирует наблюдаемое поведение — продажа ждёт, отсечки нет.
    Сам протокол «кто пишет в счётчик, берёт `lock_product`» он НЕ доказывает: эту
    конкретную пару придержал бы и побочный `FOR KEY SHARE` от внешнего ключа
    движения. Доказательство протокола — в
    `test_fr13_reversals_take_product_lock_on_postgres`.
    """
    with Session(pg_engine) as setup:
        business = _business(setup)
        result = deals.create_deal_with_product(
            setup, business, product_name="Кеды", qty=4, unit_price_minor=500_000, initial_stock=5
        )
        setup.commit()  # остаток 1: четыре штуки уехали старой сделкой
        business_id, deal_id, product_id = business.id, result.deal.id, result.product.id

    with Session(pg_engine) as canceller, Session(pg_engine) as seller:
        old_deal = canceller.get(Deal, deal_id)
        deals.transition(canceller, old_deal, DealStatus.cancelled)  # +4 на полку, без коммита

        seller.execute(sa.text("SET LOCAL lock_timeout = '250ms'"))
        with pytest.raises(sa.exc.OperationalError):
            deals.create_deal_with_product(
                seller,
                seller.get(Business, business_id),
                product_name="Кеды",
                qty=1,
                unit_price_minor=500_000,
            )
        seller.rollback()
        canceller.commit()

    # Отмена зафиксирована — продажа видит полную полку и об отсечке не заикается.
    with Session(pg_engine) as seller:
        result = deals.create_deal_with_product(
            seller,
            seller.get(Business, business_id),
            product_name="Кеды",
            qty=1,
            unit_price_minor=500_000,
        )
        assert result.stock_after == 4
        seller.commit()

    with Session(pg_engine) as check:
        depletions = check.scalars(
            sa.select(Signal).where(
                Signal.business_id == business_id, Signal.type == "stock_depleted"
            )
        ).all()
        assert depletions == []  # отсечки не было — и факта о ней тоже
        assert (
            check.scalar(
                sa.select(sa.func.coalesce(sa.func.sum(StockMovement.qty_delta), 0)).where(
                    StockMovement.product_id == product_id
                )
            )
            == 4
        )


def test_fr1_concurrent_first_deals_share_one_product_on_postgres(pg_engine, monkeypatch):
    """Две первые сделки с одинаковым названием: обе проходят, позиция одна.

    Гонка get-or-create: чужая незафиксированная вставка в `SELECT` не видна, поэтому
    обе транзакции решают, что позиции нет, и обе идут вставлять. Опоздавшую
    останавливает `uq_product_business_name` — но «товар уже создан» это тот самый
    результат, которого она добивалась, а не отказ. Сырой `IntegrityError` наружу
    означал бы 500 из слоя входа (`api.py` переводит в 422 только `ValueError`)
    вместо созданной сделки.

    Гонка воспроизводится без потоков и таймингов: победитель вставляет строку и
    НЕ коммитит (его строка невидима, `SELECT ... FOR UPDATE` опоздавшей проходит
    мимо неё, не ожидая), а коммитится ровно между чтением опоздавшей и её вставкой —
    в `before_flush` её же сессии. Дальше всё настоящее: индекс, точка сохранения,
    перечитывание под `FOR UPDATE`. Проверено снятием фикса — без него `IntegrityError`.

    Ассерты на исход (одна позиция, две сделки) сошлись бы и без гонки — например,
    если однажды флаш случится раньше и опоздавшая найдёт позицию с первого раза.
    Поэтому прохождение ветки дубля проверяется явно, счётчиком на классификаторе:
    иначе тест позеленел бы, перестав проверять то, ради чего написан.

    Опоздавшая приходит с закупочной ценой — путь гонки обязан дозаполнить слепую
    зону (FR-2) на чужой строке и снять с очереди вопрос «почём закупаешь?» (FR-8)
    ровно так же, как это делает путь «нашлось сразу».
    """
    classified: list[bool] = []
    original = deals._is_duplicate_product_name
    monkeypatch.setattr(
        deals,
        "_is_duplicate_product_name",
        lambda exc: classified.append(original(exc)) or classified[-1],
    )

    with Session(pg_engine) as setup:
        business = _business(setup)
        setup.commit()
        business_id = business.id

    with Session(pg_engine) as winner, Session(pg_engine) as loser:
        winner_result = deals.create_deal_with_product(
            winner,
            winner.get(Business, business_id),
            product_name="Кеды",
            qty=1,
            unit_price_minor=500_000,
        )
        winner_product_id = winner_result.product.id
        assert winner_result.product.cost_price_minor is None  # слепая зона открыта
        winner_question_id = _open_question_id(winner, business_id, "product_cost")

        committed: list[bool] = []

        @sa.event.listens_for(loser, "before_flush")
        def _commit_winner(session, flush_context, instances):
            """Чужой коммит происходит после чтения опоздавшей и до её вставки."""
            if not committed:
                committed.append(True)
                winner.commit()

        try:
            loser_result = deals.create_deal_with_product(
                loser,
                loser.get(Business, business_id),
                product_name="Кеды",
                qty=1,
                unit_price_minor=500_000,
                cost_price_minor=300_000,
            )
        finally:
            sa.event.remove(loser, "before_flush", _commit_winner)
        assert committed, "гонка не воспроизведена: победитель не успел зафиксироваться"
        assert classified == [True], "ветка дубля не пройдена — гонки в тесте нет"
        loser.commit()

        # Опоздавшая работает с той же строкой, а не со своей.
        assert loser_result.product.id == winner_product_id
        assert loser_result.margin_minor == 200_000  # 5000 − 3000 руб в копейках

    with Session(pg_engine) as check:
        products = check.scalars(sa.select(Product).where(Product.business_id == business_id)).all()
        assert len(products) == 1  # get-or-create, а не два товара с одним именем
        # Слепая зона закрыта задним числом на чужой строке (FR-2)...
        assert products[0].cost_price_minor == 300_000
        # ...и вопрос победителя снят с очереди, а не занимает единственный слот (FR-8).
        assert check.get(Question, winner_question_id).status is QuestionStatus.answered
        deal_ids = check.scalars(sa.select(Deal.id).where(Deal.business_id == business_id)).all()
        assert len(deal_ids) == 2  # обе сделки состоялись
        lines = check.scalars(sa.select(DealLine).where(DealLine.business_id == business_id)).all()
        assert {line.product_id for line in lines} == {winner_product_id}


def test_fr1_get_or_create_recovery_requires_read_committed_on_postgres(pg_engine):
    """Восстановление после гонки опирается на READ COMMITTED — здесь это видно.

    Тест фиксирует не желаемое поведение, а ПРЕДУСЛОВИЕ: под снимком
    (REPEATABLE READ) перечитывание не видит чужую зафиксированную строку,
    возвращает `None` — и восстанавливать нечего, наружу уходит сырой
    `IntegrityError`. Тот самый 500 из слоя входа, ради устранения которого фикс
    и делался: он никуда не делся, он ушёл за границу применимости.

    Ветка «перечитал, а пусто → `raise`» иначе не исполняется ни одним тестом,
    а именно она делает уровень изоляции условием корректности, а не косметикой.
    Второй раз в наборе снимок берётся намеренно (первый —
    `test_fr13_concurrent_confirm_returns_domain_error_on_postgres`), и по той же
    причине: убрать блокировки из уравнения и посмотреть, что стоит за ними.
    Поменяют режим приложения на RR — этот тест останется зелёным, а вот
    `test_fr1_concurrent_first_deals_share_one_product_on_postgres` покраснеет,
    и разговор про изоляцию начнётся с факта, а не с воспоминания.
    """
    with Session(pg_engine) as setup:
        business = _business(setup)
        setup.commit()
        business_id = business.id

    snapshot_engine = pg_engine.execution_options(isolation_level="REPEATABLE READ")
    with Session(snapshot_engine) as loser, Session(pg_engine) as winner:
        loser_business = loser.get(Business, business_id)  # снимок взят до чужого коммита
        deals.create_deal_with_product(
            winner,
            winner.get(Business, business_id),
            product_name="Кеды",
            qty=1,
            unit_price_minor=500_000,
        )
        winner.commit()

        with pytest.raises(sa.exc.IntegrityError):
            deals.create_deal_with_product(
                loser,
                loser_business,
                product_name="Кеды",
                qty=1,
                unit_price_minor=500_000,
            )
        loser.rollback()

    with Session(pg_engine) as check:
        products = check.scalars(sa.select(Product).where(Product.business_id == business_id)).all()
        assert len(products) == 1  # уцелела строка победителя, и только она


def _open_question_id(session: Session, business_id: int, entity: str) -> int:
    question_id = session.scalar(
        sa.select(Question.id).where(
            Question.business_id == business_id,
            Question.entity == entity,
            Question.status.in_((QuestionStatus.pending, QuestionStatus.active)),
        )
    )
    assert question_id is not None
    return question_id


def test_fr9_business_isolation_on_postgres(pg_session):
    a = _business(pg_session, "A")
    b = _business(pg_session, "B")
    pg_session.add(Product(business_id=a.id, name="Кеды"))
    pg_session.add(Product(business_id=b.id, name="Кеды"))
    pg_session.flush()  # одинаковые имена у разных бизнесов — разные позиции
