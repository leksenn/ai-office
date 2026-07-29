"""Модель данных ядра AI Office. ТЗ модуля 1, FR-2/3/4/7/9/11.

Деньги: только целые минорные единицы (копейки/центы) + валюта. FR-3.
NULL != 0: неизвестное значение — None, не ноль. FR-2.
Каждая таблица несёт business_id — мультитенантность с первого дня. FR-9.
"""

from __future__ import annotations

import enum
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def enum_column(python_enum: type[enum.Enum], constraint_name: str) -> Enum:
    """Перечисление как VARCHAR + CHECK на допустимые значения.

    `native_enum=False` — сознательный выбор (тип уровня СУБД меняется миграцией
    тяжело), но сам по себе он оставляет колонку обычной строкой. SQLAlchemy 2.0
    по умолчанию ставит `create_constraint=False`, поэтому до ревизии `0004` СУБД
    не проверяла значения ВООБЩЕ: `INSERT ... status='ЧУШЬ'` проходил, и инвариант
    держался только Python-энумом, то есть только тем кодом, который через ORM и
    идёт. Для `deal.status` это не косметика: статус управляет складскими
    движениями (`_on_cancelled`, `confirm_return_restock`), и мусор в нём ломает
    восстановление остатков молча.

    Имя ограничения задаётся явно: по умолчанию SQLAlchemy назвал бы его именем
    типа (`dealstatus`), а на имя опираются и миграции, и диагностика.
    """
    return Enum(python_enum, native_enum=False, create_constraint=True, name=constraint_name)


class Base(DeclarativeBase):
    pass


class Business(Base):
    """Бизнес: владелец, страна, валюта, параметры тона (FR-11)."""

    __tablename__ = "business"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    btype: Mapped[str] = mapped_column(String(20))  # goods | services | mixed
    country: Mapped[str] = mapped_column(String(2))
    currency: Mapped[str] = mapped_column(String(3))
    language: Mapped[str] = mapped_column(String(5), default="ru")
    address_form: Mapped[str] = mapped_column(String(2), default="ty")  # ty | vy | en
    owner_name: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Product(Base):
    """Учётная позиция (SKU). Маркетинговая карточка — отдельная сущность, позже.

    cost_price_minor is None => закупочная цена НЕИЗВЕСТНА (слепая зона), не ноль. FR-2.
    Остаток НЕ хранится полем — выводится из движений (stock.get_stock). FR-2.

    `uq_product_business_scoped_id` не защищает от дублей — `id` и так первичный
    ключ. Это мишень для составных внешних ключей дочерних таблиц: PostgreSQL
    требует уникальности на referenced-колонках. Смысл — в них (см. DealLine).
    """

    __tablename__ = "product"
    __table_args__ = (
        UniqueConstraint("business_id", "name", name="uq_product_business_name"),
        UniqueConstraint("business_id", "id", name="uq_product_business_scoped_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("business.id"), index=True)
    name: Mapped[str] = mapped_column(String(300))
    sale_price_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_price_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DealStatus(str, enum.Enum):
    created = "created"
    paid = "paid"
    shipped = "shipped"
    delivered = "delivered"
    closed = "closed"
    cancelled = "cancelled"
    returned = "returned"


#: Матрица переходов логиста. FR-4. Терминальные: closed, cancelled, returned.
ALLOWED_TRANSITIONS: dict[DealStatus, set[DealStatus]] = {
    DealStatus.created: {DealStatus.paid, DealStatus.cancelled},
    DealStatus.paid: {DealStatus.shipped, DealStatus.cancelled},
    DealStatus.shipped: {DealStatus.delivered, DealStatus.returned},
    DealStatus.delivered: {DealStatus.closed, DealStatus.returned},
    DealStatus.closed: set(),
    DealStatus.cancelled: set(),
    DealStatus.returned: set(),
}


class Deal(Base):
    """Сделка. `uq_deal_business_scoped_id` — мишень для составных FK (см. Product)."""

    __tablename__ = "deal"
    __table_args__ = (UniqueConstraint("business_id", "id", name="uq_deal_business_scoped_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("business.id"), index=True)
    status: Mapped[DealStatus] = mapped_column(
        enum_column(DealStatus, "ck_deal_status"), default=DealStatus.created
    )
    channel: Mapped[str] = mapped_column(String(20), default="manual")  # коннектор-источник
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class DealLine(Base):
    """Строка сделки.

    Внешние ключи составные — по паре (business_id, <ссылка>), а не по одному id.
    Одиночный `FOREIGN KEY (product_id)` разрешает строку, где `business_id`
    указывает на бизнес A, а `product_id` — на позицию бизнеса B: каждое поле
    по отдельности валидно, вместе — утечка между арендаторами. Правило 5
    («business_id в каждой таблице») тогда держится только дисциплиной запросов,
    а любой недосмотр в новом коде проходит молча. Составной ключ делает такую
    строку невозможной на уровне СУБД.
    """

    __tablename__ = "deal_line"
    __table_args__ = (
        ForeignKeyConstraint(
            ["business_id", "deal_id"],
            ["deal.business_id", "deal.id"],
            name="fk_deal_line_deal_within_business",
        ),
        ForeignKeyConstraint(
            ["business_id", "product_id"],
            ["product.business_id", "product.id"],
            name="fk_deal_line_product_within_business",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("business.id"), index=True)
    deal_id: Mapped[int] = mapped_column(Integer, index=True)
    product_id: Mapped[int] = mapped_column(Integer, index=True)
    qty: Mapped[int] = mapped_column(Integer)
    unit_price_minor: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3))


class StockMovement(Base):
    """Движение остатка: initial | sale | purchase | correction. Остаток = сумма дельт.

    Уникальность (deal_id, product_id, kind): одна сделка не может списать позицию
    дважды и не может быть возвращена дважды. Гонка «проверил — записал» в двух
    параллельных транзакциях останавливается СУБД, а не удачей планировщика.
    Движения без сделки (initial/purchase/correction) под ограничение не попадают:
    deal_id там NULL, а NULL уникальности не мешает.

    Внешние ключи составные — по паре с business_id (см. DealLine). Для движений
    без сделки это ничего не ломает: при NULL в составном ключе (MATCH SIMPLE,
    умолчание) проверка не выполняется, поэтому `deal_id IS NULL` по-прежнему
    законен.
    """

    __tablename__ = "stock_movement"
    __table_args__ = (
        UniqueConstraint("deal_id", "product_id", "kind", name="uq_movement_deal_product_kind"),
        ForeignKeyConstraint(
            ["business_id", "product_id"],
            ["product.business_id", "product.id"],
            name="fk_movement_product_within_business",
        ),
        ForeignKeyConstraint(
            ["business_id", "deal_id"],
            ["deal.business_id", "deal.id"],
            name="fk_movement_deal_within_business",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("business.id"), index=True)
    product_id: Mapped[int] = mapped_column(Integer, index=True)
    qty_delta: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))
    deal_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SignalUrgency(str, enum.Enum):
    info = "info"  # лента офиса
    consulting = "consulting"  # в консалтинг на сопоставление
    critical = "critical"  # владельцу напрямую, минуя дозировку


class Signal(Base):
    """Сигнал роли: факт без вывода (FR-7). Поля «вывод» нет в схеме намеренно."""

    __tablename__ = "signal"

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("business.id"), index=True)
    source_role: Mapped[str] = mapped_column(String(20))  # logist | purchaser | system
    type: Mapped[str] = mapped_column(String(50))
    fact: Mapped[dict] = mapped_column(JSON)
    urgency: Mapped[SignalUrgency] = mapped_column(
        enum_column(SignalUrgency, "ck_signal_urgency"), default=SignalUrgency.info
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class QuestionStatus(str, enum.Enum):
    pending = "pending"
    active = "active"
    answered = "answered"
    digested = "digested"


class Question(Base):
    """Очередь вопросов владельцу: один активный на бизнес (FR-8).

    entity/entity_id — необязательная привязка к тому, чем вопрос закрывается.
    Это предмет, а не таблица: `deal` (подтверждение возврата), `product_stock`
    (инвентаризация), `product_cost` (пришедшая закупочная цена) — иначе
    инвентаризация закрывала бы заодно и вопрос про цену. Вопрос, на который
    ответили действием, снимается по этой привязке; без неё он занимает
    единственный активный слот навсегда, и очередь встаёт.

    «Один активный на бизнес» — инвариант, а не соглашение, поэтому его держит
    частичный уникальный индекс, а не только код `activate_next`. Проверка
    «активный уже есть?» с последующей записью в двух параллельных транзакциях
    проходит у обеих: класс дефекта тот же, что был с остатками. `answered` и
    `digested` под индекс не попадают — их у бизнеса сколько угодно.
    """

    __tablename__ = "question"
    __table_args__ = (
        Index(
            "uq_question_one_active_per_business",
            "business_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
            sqlite_where=text("status = 'active'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("business.id"), index=True)
    author_role: Mapped[str] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(String(500))
    entity: Mapped[str | None] = mapped_column(String(50), nullable=True)
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    priority: Mapped[int] = mapped_column(Integer, default=5)  # меньше = важнее
    status: Mapped[QuestionStatus] = mapped_column(
        enum_column(QuestionStatus, "ck_question_status"), default=QuestionStatus.pending
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditLog(Base):
    """Кто/что/над чем/когда (FR-10). Security-требование фундамента."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("business.id"), index=True)
    actor: Mapped[str] = mapped_column(String(50))  # роль или owner
    action: Mapped[str] = mapped_column(String(50))
    entity: Mapped[str] = mapped_column(String(50))
    entity_id: Mapped[int] = mapped_column(Integer)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
