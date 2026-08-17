"""Логист: сделка с товаром на лету, статусная цепочка. FR-1/3/4/5/6/10."""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from aioffice.models import (
    ALLOWED_TRANSITIONS,
    Business,
    Deal,
    DealLine,
    DealStatus,
    Product,
    SignalUrgency,
    StockMovement,
)
from aioffice.services import audit, questions, signals, stock


class CurrencyMismatchError(ValueError):
    """Валюта сделки не совпадает с валютой бизнеса (ограничение MVP, FR-3)."""


class InvalidTransition(ValueError):
    """Переход статуса вне матрицы логиста (FR-4)."""


@dataclass
class DealResult:
    deal: Deal
    product: Product
    margin_minor: int | None  # None — закупочная цена неизвестна (FR-2)
    stock_after: int | None  # None — остаток неизвестен (FR-2)
    blind_spots: list[str] = field(default_factory=list)
    critical: list[str] = field(default_factory=list)


#: Уникальность имени позиции внутри бизнеса (models.Product). Единственное
#: нарушение целостности, за которым для логиста стоит «товар уже создан».
PRODUCT_NAME_CONSTRAINT = "uq_product_business_name"
#: Колонки того же ограничения: SQLite имени не сообщает, только их.
PRODUCT_NAME_CONSTRAINT_COLUMNS = ("business_id", "name")


def _locked_product(session: Session, business_id: int, name: str) -> Product | None:
    """Позиция бизнеса под блокировкой строки — точка сериализации её счётчика.

    Блокировка берётся сразу при чтении: ниже по коду остаток читается и списывается,
    а между чтением и записью не должна протиснуться вторая продажа той же позиции
    (см. `stock.lock_product`).
    """
    return session.scalars(
        select(Product)
        .where(Product.business_id == business_id, Product.name == name)
        .with_for_update()
    ).first()


def _is_duplicate_product_name(exc: IntegrityError) -> bool:
    """Это именно дубль имени позиции, а не любое нарушение целостности.

    Ловить «любой IntegrityError» нельзя: под ту же ветку попало бы, например,
    `uq_movement_deal_product_kind` — заслон от двойного восстановления остатка
    (FR-13), — и настоящий дефект подменился бы пустым перечитыванием.

    PostgreSQL называет ограничение в диагностике драйвера, SQLite — только колонки,
    поэтому спрашиваем сначала имя, потом колонки (симметрично
    `purchaser._is_double_restock`).
    """
    orig = exc.orig
    name = getattr(getattr(orig, "diag", None), "constraint_name", None)
    if name:
        return bool(name == PRODUCT_NAME_CONSTRAINT)
    text = str(orig)
    if PRODUCT_NAME_CONSTRAINT in text:
        return True
    return all(f"product.{column}" in text for column in PRODUCT_NAME_CONSTRAINT_COLUMNS)


def _get_or_create_product(
    session: Session,
    business: Business,
    *,
    product_name: str,
    unit_price_minor: int,
    cost_price_minor: int | None,
) -> Product:
    """Товар рождается внутри сделки (FR-1), по одному на бизнес (FR-9).

    Чужая незафиксированная вставка в `SELECT` не видна, поэтому две первые сделки
    с одинаковым названием обе решат, что позиции нет, и обе пойдут вставлять.
    Опоздавшую останавливает уникальный индекс — но «товар уже создан» это штатный
    исход get-or-create, а не отказ: наружу такое ушло бы 500-й из слоя входа
    (`api.py` переводит в 422 только `ValueError`) на ровном месте.

    Поэтому вставка идёт под точкой сохранения: нарушение отменяет её одну, и
    победитель перечитывается под `FOR UPDATE` — так же, как если бы он нашёлся
    сразу. Всё, что накопил вызывающий, дописывается ДО точки сохранения: откат
    к ней обязан отменить нашу вставку и только её.

    Предусловие — READ COMMITTED (умолчание PostgreSQL и режим всего кода, кроме
    одного помеченного pg-теста; см. `stock.lock_product`): перечитывание после
    нарушения обязано увидеть чужую зафиксированную строку. Под снимком
    (REPEATABLE READ) она осталась бы невидимой, перечитывание вернуло бы `None`
    и наружу ушёл бы сырой `IntegrityError` — восстановление молча перестало бы
    работать. Уровень изоляции здесь не косметика, а условие корректности.

    Точка сохранения намеренно содержит ровно одну вставку — `Product`. Поэтому
    чужое нарушение целостности прикладным путём внутрь неё не попадает, но
    опознаётся оно всё равно по имени констрейнта: заслон должен пережить день,
    когда под точку сохранения зайдёт что-то ещё.
    """
    product = _locked_product(session, business.id, product_name)
    if product is None:
        session.flush()
        try:
            with session.begin_nested():
                product = Product(
                    business_id=business.id,
                    name=product_name,
                    sale_price_minor=unit_price_minor,
                    cost_price_minor=cost_price_minor,
                )
                session.add(product)
                session.flush()
            return product
        except IntegrityError as exc:
            if not _is_duplicate_product_name(exc):
                raise
            product = _locked_product(session, business.id, product_name)
            if product is None:
                # Раз нарушение случилось, победитель уже зафиксирован — иначе мы
                # ждали бы на индексе, а не падали (см. предусловие в докстринге).
                # Пусто здесь означает не гонку, а что-то другое: молчать нельзя.
                raise
    if cost_price_minor is not None and product.cost_price_minor is None:
        product.cost_price_minor = cost_price_minor  # слепая зона закрыта задним числом
        # Вопрос «почём закупаешь?» получил ответ действием — снимаем его с очереди.
        questions.close_for(session, business.id, "product_cost", product.id)
    return product


def create_deal_with_product(
    session: Session,
    business: Business,
    *,
    product_name: str,
    qty: int,
    unit_price_minor: int,
    cost_price_minor: int | None = None,
    initial_stock: int | None = None,
    currency: str | None = None,
    channel: str = "manual",
) -> DealResult:
    """Диалог первой сделки из слоя входа: товар рождается внутри сделки (FR-1)."""
    if qty <= 0:
        raise ValueError("Количество должно быть положительным")
    if unit_price_minor < 0:
        raise ValueError("Цена не может быть отрицательной")
    if cost_price_minor is not None and cost_price_minor < 0:
        raise ValueError("Закупочная цена не может быть отрицательной")
    # Проверка стоит здесь, а не у места использования ниже, и это не косметика.
    # С идемпотентностью (FR-19) строка `Deal` вставляется первой, и распознавание
    # повтора происходит раньше, чем дело дойдёт до начального остатка. Проверка,
    # оставленная ниже, превратила бы отрицательный остаток под уже использованным
    # ключом в успешный повтор с ответом 200 вместо отказа 422 — два разных исхода
    # для одного класса невалидного тела. Валидация аргументов целиком предшествует
    # любому побочному эффекту.
    if initial_stock is not None and initial_stock < 0:
        raise ValueError("Начальный остаток не может быть отрицательным")

    currency = currency or business.currency
    if currency != business.currency:
        raise CurrencyMismatchError(
            f"Валюта сделки {currency} != валюты бизнеса {business.currency} (MVP)"
        )

    # Товар: get-or-create в рамках бизнеса (FR-1, FR-9). Только что созданную строку
    # держит сам INSERT, найденную — блокировка внутри `_locked_product`.
    product = _get_or_create_product(
        session,
        business,
        product_name=product_name,
        unit_price_minor=unit_price_minor,
        cost_price_minor=cost_price_minor,
    )

    # Начальный остаток — только если остаток ещё неизвестен (FR-2).
    # Знак проверен выше, вместе с остальными аргументами.
    if initial_stock is not None and stock.get_stock(session, business.id, product.id) is None:
        stock.add_movement(session, business.id, product.id, initial_stock, "initial")

    deal = Deal(business_id=business.id, channel=channel)
    session.add(deal)
    session.flush()
    session.add(
        DealLine(
            business_id=business.id,
            deal_id=deal.id,
            product_id=product.id,
            qty=qty,
            unit_price_minor=unit_price_minor,
            currency=currency,
        )
    )

    result = DealResult(deal=deal, product=product, margin_minor=None, stock_after=None)

    # Списание остатка. Факт продажи фиксируется всегда (FR-5).
    current = stock.get_stock(session, business.id, product.id)
    if current is None:
        result.blind_spots.append("stock_unknown")
        signals.emit(
            session,
            business.id,
            "purchaser",
            "stock_unknown",
            {"product_id": product.id, "product_name": product.name},
            SignalUrgency.consulting,
        )
        questions.ask(
            session,
            business.id,
            "purchaser",
            f"Сколько осталось «{product.name}» на складе?",
            priority=3,
            # На этот вопрос отвечают инвентаризацией, а не текстом (FR-8):
            # без привязки он занял бы единственный активный слот навсегда, и
            # очередь вставала бы на первой же сделке нового бизнеса.
            entity="product_stock",
            entity_id=product.id,
        )
    else:
        stock.add_movement(session, business.id, product.id, -qty, "sale", deal_id=deal.id)
        result.stock_after = current - qty
        if result.stock_after < 0:
            result.critical.append("sold_missing_stock")
            signals.emit(
                session,
                business.id,
                "logist",
                "sold_missing_stock",
                {
                    "product_id": product.id,
                    "product_name": product.name,
                    "stock_before": current,
                    "qty_sold": qty,
                },
                SignalUrgency.critical,
            )
        if current > 0 and result.stock_after <= 0:
            # Отсечка: ядро кладёт факт в шину и на этом заканчивает. Кто и как на
            # него ответит — не его дело: ядро о ролях не знает (core-roles §1).
            # Обогащение упущенной выгодой делает закупщик в review() (FR-15).
            signals.emit(
                session,
                business.id,
                "logist",
                "stock_depleted",
                {
                    "product_id": product.id,
                    "product_name": product.name,
                    "stock": result.stock_after,
                    "qty_sold": qty,
                },
                SignalUrgency.consulting,
            )

    # Маржа: только при известной закупке (FR-2, FR-6).
    if product.cost_price_minor is None:
        result.blind_spots.append("cost_price_unknown")
        signals.emit(
            session,
            business.id,
            "purchaser",
            "cost_price_unknown",
            {"product_id": product.id, "product_name": product.name},
            SignalUrgency.consulting,
        )
        questions.ask(
            session,
            business.id,
            "purchaser",
            f"Почём закупаешь «{product.name}»? Без этого не посчитаю маржу.",
            priority=4,
            # Закрывается ценой, пришедшей со следующей сделкой, — тоже действием.
            entity="product_cost",
            entity_id=product.id,
        )
    else:
        result.margin_minor = (unit_price_minor - product.cost_price_minor) * qty

    audit.record(
        session,
        business.id,
        "logist",
        "deal_created",
        "deal",
        deal.id,
        {"product_id": product.id, "qty": qty, "unit_price_minor": unit_price_minor},
    )
    session.flush()
    return result


def _lines_with_products(session: Session, deal: Deal) -> list[tuple[DealLine, Product]]:
    rows = session.execute(
        select(DealLine, Product)
        .join(Product, DealLine.product_id == Product.id)
        .where(DealLine.business_id == deal.business_id, DealLine.deal_id == deal.id)
    ).all()
    return [(line, product) for line, product in rows]


def _on_cancelled(session: Session, deal: Deal) -> None:
    """FR-13: отмена — товар не уезжал, остаток возвращается автоматически."""
    sale_movements = session.scalars(
        select(StockMovement).where(
            StockMovement.business_id == deal.business_id,
            StockMovement.deal_id == deal.id,
            StockMovement.kind == "sale",
        )
    ).all()
    # Разворот пишет в счётчик позиции — значит берёт его блокировку, хотя сам
    # ничего от остатка не считает (stock.lock_product: правило про писателей, а не
    # про читателей). Без неё параллельная продажа не увидит возвращённый товар,
    # решит, что полка обнулилась, и наверх уйдёт отсечка, которой не было.
    # Сделка уже под блокировкой — порядок «сделка → позиция» соблюдён; позиции
    # блокируются по возрастанию id, чтобы две отмены не встали лицом к лицу.
    for product_id in sorted({m.product_id for m in sale_movements}):
        stock.lock_product(session, deal.business_id, product_id)
    for movement in sale_movements:
        stock.add_movement(
            session,
            deal.business_id,
            movement.product_id,
            -movement.qty_delta,
            "cancel_restock",
            deal_id=deal.id,
        )
    for line, product in _lines_with_products(session, deal):
        signals.emit(
            session,
            deal.business_id,
            "logist",
            "deal_cancelled",
            {
                "deal_id": deal.id,
                "product_id": product.id,
                "product_name": product.name,
                "qty": line.qty,
            },
            SignalUrgency.consulting,
        )


def _on_returned(session: Session, deal: Deal) -> None:
    """FR-13: возврат может быть браком — приход только по подтверждению (правило 7)."""
    for line, product in _lines_with_products(session, deal):
        signals.emit(
            session,
            deal.business_id,
            "logist",
            "deal_returned",
            {
                "deal_id": deal.id,
                "product_id": product.id,
                "product_name": product.name,
                "qty": line.qty,
            },
            SignalUrgency.consulting,
        )
        questions.ask(
            session,
            deal.business_id,
            "purchaser",
            f"Сделка №{deal.id} вернулась. Оприходовать «{product.name}» "
            f"({line.qty} шт) обратно на склад?",
            priority=2,
            entity="deal",  # закроется подтверждением владельца, а не текстом
            entity_id=deal.id,
        )


def transition(session: Session, deal: Deal, new_status: DealStatus) -> Deal:
    """Смена статуса строго по матрице логиста (FR-4) + аудит (FR-10).

    Ветки отмены/возврата (FR-13) — следствия собственной операции логиста,
    симметрично sale-движению при создании сделки (правило 1 не нарушено).

    Строка сделки берётся под блокировку, и матрица проверяется по свежему статусу
    из БД, а не по объекту в памяти. Иначе две транзакции проходят проверку обе:
    `created -> paid` и `created -> cancelled` дают оплаченную сделку с товаром,
    возвращённым на полку. На SQLite FOR UPDATE — no-op, но перечитывание статуса
    работает и там. Развороты движений дополнительно держит СУБД
    (uq_movement_deal_product_kind).
    """
    session.refresh(deal, with_for_update=True)
    allowed = ALLOWED_TRANSITIONS[deal.status]
    if new_status not in allowed:
        raise InvalidTransition(
            f"{deal.status.value} -> {new_status.value} запрещён; допустимо: "
            f"{sorted(s.value for s in allowed) or 'ничего (терминальный статус)'}"
        )
    old = deal.status
    deal.status = new_status
    if new_status is DealStatus.cancelled:
        _on_cancelled(session, deal)
    elif new_status is DealStatus.returned:
        _on_returned(session, deal)
    audit.record(
        session,
        deal.business_id,
        "logist",
        "status_changed",
        "deal",
        deal.id,
        {"from": old.value, "to": new_status.value},
    )
    session.flush()
    return deal
