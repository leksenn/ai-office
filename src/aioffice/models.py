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
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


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
    """

    __tablename__ = "product"
    __table_args__ = (UniqueConstraint("business_id", "name", name="uq_product_business_name"),)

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
    __tablename__ = "deal"

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("business.id"), index=True)
    status: Mapped[DealStatus] = mapped_column(
        Enum(DealStatus, native_enum=False), default=DealStatus.created
    )
    channel: Mapped[str] = mapped_column(String(20), default="manual")  # коннектор-источник
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class DealLine(Base):
    __tablename__ = "deal_line"

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("business.id"), index=True)
    deal_id: Mapped[int] = mapped_column(ForeignKey("deal.id"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("product.id"), index=True)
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
    """

    __tablename__ = "stock_movement"
    __table_args__ = (
        UniqueConstraint("deal_id", "product_id", "kind", name="uq_movement_deal_product_kind"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("business.id"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("product.id"), index=True)
    qty_delta: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))
    deal_id: Mapped[int | None] = mapped_column(ForeignKey("deal.id"), nullable=True, index=True)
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
        Enum(SignalUrgency, native_enum=False), default=SignalUrgency.info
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
    """

    __tablename__ = "question"

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("business.id"), index=True)
    author_role: Mapped[str] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(String(500))
    entity: Mapped[str | None] = mapped_column(String(50), nullable=True)
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    priority: Mapped[int] = mapped_column(Integer, default=5)  # меньше = важнее
    status: Mapped[QuestionStatus] = mapped_column(
        Enum(QuestionStatus, native_enum=False), default=QuestionStatus.pending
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
