"""Закупщик: остатки, приходы, скорость продаж, отсечки, упущенная выгода.

SPEC-iter3, FR-12…FR-17. Миссия (core-roles §4): товар всегда на полке,
склад не забит, деньги не заморожены. Журнал сделок логиста закупщик
только читает — чтение, не команда (железное правило 1).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from aioffice.models import (
    AuditLog,
    Business,
    Deal,
    DealStatus,
    Product,
    Signal,
    SignalUrgency,
    StockMovement,
    utcnow,
)
from aioffice.services import audit, questions, signals, stock

#: Развороты списания: товар вернулся на полку, продажа не состоялась.
#: Возврат без оприходования (брак) движения не создаёт — продажа остаётся продажей.
REVERSAL_KINDS = ("cancel_restock", "return_restock")

#: Стартовые константы (интервью SPEC-iter3); настройка по бизнесу — позже.
VELOCITY_WINDOW_DAYS = 14
MIN_SALES_FOR_VELOCITY = 3
STALE_DAYS = 14
VELOCITY_CHANGE_FACTOR = 2
SIGNAL_DEDUP_HOURS = 24


class BlindStockError(ValueError):
    """Операция требует известного остатка, а остаток неизвестен (правило 4 / FR-2)."""


class AlreadyRestockedError(ValueError):
    """Возврат по сделке уже подтверждён: прикладной проверкой или ограничением СУБД."""


#: Ограничение из models.StockMovement, за которым стоит «уже оприходовано».
#: Единственное нарушение целостности, которое закупщик вправе переводить в домен.
RESTOCK_CONSTRAINT = "uq_movement_deal_product_kind"
#: Колонки того же ограничения: SQLite имени не сообщает, только их.
RESTOCK_CONSTRAINT_COLUMNS = ("deal_id", "product_id", "kind")


def _is_double_restock(exc: IntegrityError) -> bool:
    """Это именно двойное оприходование, а не любое нарушение целостности.

    Широкий `except IntegrityError` выдавал бы за «уже оприходовано» и обрыв FK, и
    любую будущую уникальность — то есть врал бы владельцу о причине и прятал
    настоящую поломку. PostgreSQL называет ограничение в диагностике драйвера,
    SQLite — только колонки, поэтому спрашиваем сначала имя, потом колонки.
    """
    orig = exc.orig
    name = getattr(getattr(orig, "diag", None), "constraint_name", None)
    if name:
        return bool(name == RESTOCK_CONSTRAINT)
    text = str(orig)
    if RESTOCK_CONSTRAINT in text:
        return True
    return all(f"stock_movement.{column}" in text for column in RESTOCK_CONSTRAINT_COLUMNS)


def _restock_confirmed(session: Session, business_id: int, deal_id: int) -> bool:
    """След подтверждения в аудите. Единственный признак, когда движений не было."""
    return (
        session.scalars(
            select(AuditLog.id).where(
                AuditLog.business_id == business_id,
                AuditLog.action == "return_restocked",
                AuditLog.entity == "deal",
                AuditLog.entity_id == deal_id,
            )
        ).first()
        is not None
    )


@dataclass
class Velocity:
    """Скорость продаж без float: qty за окно + окно (правило 3 — деньги считаем целыми).

    per_day_known=False — позиция в режиме «наблюдаю, прогноз через N продаж» (FR-14).
    """

    qty_net_window: int
    sales_count: int
    window_days: int
    per_day_known: bool


def _aware(dt: datetime) -> datetime:
    """SQLite возвращает naive datetime; выравниваем к UTC для арифметики."""
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _get_product(session: Session, business_id: int, product_id: int) -> Product:
    product = session.get(Product, product_id)
    if product is None or product.business_id != business_id:
        raise ValueError(f"Позиция {product_id} не принадлежит бизнесу {business_id}")
    return product


def _window_sales(
    session: Session, business_id: int, product_id: int, start: datetime, end: datetime
) -> tuple[int, int]:
    """Чистые продажи (qty) и число несостоявшихся-исключённых сделок за (start, end].

    Окно полуоткрытое: соседние окна стыкуются, и движение ровно на границе
    попадает в одно из них, а не в оба сразу.

    Продажа относится к окну по дате продажи, а компенсация — к окну своей продажи,
    а не своей даты. Отменённая сегодня сделка исчезает из того окна, где продавали,
    и не превращается в фантомный минус в текущем: иначе qty и число сделок в одном
    факте описывают разные периоды, и консалтинг увидит обвал, которого не было.
    Компенсацией считается любой разворот списания — отмена или оприходованный
    возврат: товар вернулся на полку, значит продажа не состоялась.
    """
    sales = session.scalars(
        select(StockMovement).where(
            StockMovement.business_id == business_id,
            StockMovement.product_id == product_id,
            StockMovement.kind == "sale",
            StockMovement.at > start,
            StockMovement.at <= end,
        )
    ).all()
    deal_ids = {m.deal_id for m in sales if m.deal_id is not None}
    reversed_deals: set[int] = set()
    if deal_ids:
        reversed_deals = {
            deal_id
            for deal_id in session.scalars(
                select(StockMovement.deal_id).where(
                    StockMovement.business_id == business_id,
                    StockMovement.product_id == product_id,  # чужая строка сделки не в счёт
                    StockMovement.kind.in_(REVERSAL_KINDS),
                    StockMovement.deal_id.in_(deal_ids),
                )
            )
            if deal_id is not None
        }
    live = [m for m in sales if m.deal_id is None or m.deal_id not in reversed_deals]
    qty_net = -sum(m.qty_delta for m in live)
    return qty_net, len({m.deal_id for m in live if m.deal_id is not None})


def sales_velocity(
    session: Session, business_id: int, product_id: int, *, now: datetime | None = None
) -> Velocity:
    """FR-14: чистые продажи за окно; меньше MIN продаж — скорость неизвестна, не ноль."""
    now = now or utcnow()
    start = now - timedelta(days=VELOCITY_WINDOW_DAYS)
    qty_net, sales_count = _window_sales(session, business_id, product_id, start, now)
    return Velocity(
        qty_net_window=qty_net,
        sales_count=sales_count,
        window_days=VELOCITY_WINDOW_DAYS,
        per_day_known=sales_count >= MIN_SALES_FOR_VELOCITY,
    )


def receive_stock(
    session: Session, business_id: int, product_id: int, qty: int, *, actor: str = "owner"
) -> StockMovement:
    """FR-12: приход партии — движение purchase + аудит.

    Требует известного остатка: при слепой зоне приход сделал бы остаток «известным»
    и заведомо неверным (непрописанные продажи не учтены), а дальше на этой лжи
    считались бы отсечка и скорость. Сначала инвентаризация — правило 4 / FR-2.
    """
    if qty <= 0:
        raise ValueError("Приход должен быть положительным количеством")
    _get_product(session, business_id, product_id)
    stock.lock_product(session, business_id, product_id)  # читаем остаток и пишем движение
    if stock.get_stock(session, business_id, product_id) is None:
        raise BlindStockError(
            f"Остаток позиции {product_id} неизвестен: приход не с чем складывать. "
            "Сначала инвентаризация — set_actual_stock(...)"
        )
    movement = stock.add_movement(session, business_id, product_id, qty, "purchase")
    audit.record(session, business_id, actor, "stock_received", "product", product_id, {"qty": qty})
    session.flush()
    return movement


def set_actual_stock(
    session: Session,
    business_id: int,
    product_id: int,
    actual_qty: int,
    *,
    actor: str = "owner",
) -> StockMovement | None:
    """FR-17: инвентаризация.

    Остаток был неизвестен — закрытие слепой зоны (initial, без сигналов).
    Известен и расходится — correction + сигнал stock_mismatch (критика:
    «остаток не бьётся» — из закрытого списка, core-roles §6). Совпал — ничего.
    """
    if actual_qty < 0:
        raise ValueError("Фактический остаток не может быть отрицательным")
    product = _get_product(session, business_id, product_id)
    # Инвентаризация считает поправку от прочитанного остатка: продажа, вклинившаяся
    # между чтением и записью, сделала бы поправку неверной ровно на свой объём.
    stock.lock_product(session, business_id, product_id)
    current = stock.get_stock(session, business_id, product_id)
    # Инвентаризация — это и есть ответ на вопрос «сколько осталось?». Дальше все
    # ветки успешны, поэтому закрываем один раз здесь (FR-8: иначе слот занят навсегда).
    questions.close_for(session, business_id, "product_stock", product_id)
    if current is None:
        movement = stock.add_movement(session, business_id, product_id, actual_qty, "initial")
        audit.record(
            session,
            business_id,
            actor,
            "stock_inventory",
            "product",
            product_id,
            {"was": None, "actual": actual_qty},
        )
        session.flush()
        return movement
    diff = actual_qty - current
    if diff == 0:
        # Сверка сошлась — движения нет, но след есть: «не считали» и «посчитали,
        # всё сошлось» это разные факты (FR-17, FR-10).
        audit.record(
            session,
            business_id,
            actor,
            "stock_inventory",
            "product",
            product_id,
            {"was": current, "actual": actual_qty, "diff": 0},
        )
        session.flush()
        return None
    movement = stock.add_movement(session, business_id, product_id, diff, "correction")
    signals.emit(
        session,
        business_id,
        "purchaser",
        "stock_mismatch",
        {
            "product_id": product.id,
            "product_name": product.name,
            "expected": current,
            "actual": actual_qty,
            "diff": diff,
        },
        SignalUrgency.critical,
    )
    audit.record(
        session,
        business_id,
        actor,
        "stock_inventory",
        "product",
        product_id,
        {"was": current, "actual": actual_qty, "diff": diff},
    )
    session.flush()
    return movement


def confirm_return_restock(
    session: Session, business_id: int, deal_id: int, *, actor: str = "owner"
) -> list[StockMovement]:
    """FR-13: владелец подтвердил оприходование возврата (правило 7 — без него движения нет).

    Строка сделки берётся под блокировку, затем строки позиций (порядок «сделка →
    позиция», stock.lock_product): два одновременных подтверждения сериализуются, а
    не раздувают остаток вдвое. На SQLite FOR UPDATE — no-op, поэтому вторая
    страховка живёт в СУБД: uq_movement_deal_product_kind. Гонку, которую прикладная
    проверка не ловит (обе транзакции видят «ещё не оприходовано»), ловит
    ограничение — наружу и в этом случае идёт `AlreadyRestockedError`, а не сырое
    исключение драйвера; чужое нарушение целостности при этом уходит наверх как
    есть. Транзакция после него аборчена: откат за вызывающим.
    """
    deal = session.get(Deal, deal_id, with_for_update=True)
    if deal is None or deal.business_id != business_id:
        raise ValueError(f"Сделка {deal_id} не принадлежит бизнесу {business_id}")
    if deal.status is not DealStatus.returned:
        raise ValueError(f"Сделка {deal_id} в статусе {deal.status.value}, а не returned")
    already = session.scalars(
        select(StockMovement).where(
            StockMovement.business_id == business_id,
            StockMovement.deal_id == deal_id,
            StockMovement.kind == "return_restock",
        )
    ).first()
    if already is not None:
        raise AlreadyRestockedError(f"Возврат по сделке {deal_id} уже оприходован")
    # Подтверждение по сделке из слепой зоны движения не создаёт, поэтому от повтора
    # его защищает не движение, а собственный след в аудите (FR-13, FR-10).
    if _restock_confirmed(session, business_id, deal_id):
        raise AlreadyRestockedError(f"Возврат по сделке {deal_id} уже подтверждён")
    # Приходуем разворот реальных списаний, а не строки сделки: если остаток был
    # неизвестен в момент продажи, sale-движения нет — восстанавливать нечего
    # (core-roles §4, правило восстановления остатка). Симметрично deals._on_cancelled.
    sale_movements = session.scalars(
        select(StockMovement).where(
            StockMovement.business_id == business_id,
            StockMovement.deal_id == deal_id,
            StockMovement.kind == "sale",
        )
    ).all()
    # Оприходование пишет в счётчик позиции — значит берёт его блокировку, как и
    # отмена (stock.lock_product). Сделка уже заблокирована, позиции идут по
    # возрастанию id: порядок «сделка → позиция» и внутри позиций — единый.
    for product_id in sorted({sale.product_id for sale in sale_movements}):
        stock.lock_product(session, business_id, product_id)
    try:
        movements = [
            stock.add_movement(
                session,
                business_id,
                sale.product_id,
                -sale.qty_delta,
                "return_restock",
                deal_id=deal_id,
            )
            for sale in sale_movements
        ]
    except IntegrityError as exc:
        if not _is_double_restock(exc):
            raise  # чужое нарушение целостности — не наша ошибка и не наша легенда
        raise AlreadyRestockedError(f"Возврат по сделке {deal_id} уже оприходован") from exc
    payload: dict = {"qty": sum(m.qty_delta for m in movements)}
    if not movements:
        payload["skipped"] = "no_sale_movement"  # продажа шла при неизвестном остатке
        # Владелец ответил «да», а остаток не изменился — молчать об этом нельзя
        # (core-roles: тихая ошибка хуже явного незнания). Факт, вывод — консалтингу.
        signals.emit(
            session,
            business_id,
            "purchaser",
            "return_not_restocked",
            {"deal_id": deal_id, "restocked_qty": 0, "reason": "no_sale_movement"},
            SignalUrgency.consulting,
        )
    audit.record(session, business_id, actor, "return_restocked", "deal", deal_id, payload)
    # На вопрос «оприходовать возврат?» ответили действием — снимаем его с очереди,
    # иначе он навсегда занимает единственный активный слот (FR-8).
    questions.close_for(session, business_id, "deal", deal_id)
    session.flush()
    return movements


#: Свежие сигналы обхода: пары «тип сигнала + позиция» моложе SIGNAL_DEDUP_HOURS.
RecentSignals = set[tuple[str, int]]

#: Факт ядра об обнулении остатка. Ядро о ролях не знает и кладёт его в шину;
#: разбирает — закупщик в review() (core-roles §1).
DEPLETION_FACT = "stock_depleted"


def _product_of(signal: Signal) -> int | None:
    """Позиция, о которой сигнал: факт — всегда dict, но шина принимает любой."""
    if not isinstance(signal.fact, dict):
        return None
    product_id = signal.fact.get("product_id")
    return product_id if isinstance(product_id, int) else None


def _unhandled_depletions(
    session: Session, business_id: int, recent: RecentSignals
) -> list[Signal]:
    """Факты отсечки из шины, на которые закупщик ещё не ответил сигналом stockout.

    Опрашивать текущий остаток недостаточно: полку могли пополнить до обхода —
    остаток снова положительный, а отсечка была, и упущенная выгода за неё наша.

    Окном дедупликации выборка НЕ ограничена, и это главное. Отметки «обработан»
    у факта в шине нет; пока обработанность выводилась из возраста, факт старше
    SIGNAL_DEDUP_HOURS не разбирался никогда — пауза между обходами дольше суток
    съедала отсечку молча, тем вернее, чем реже зовут review(). Каденс обхода
    нигде не задан, так что на «зовут часто» опираться нельзя.

    Признак ответа — сам ответ: факт разобран, если по этой позиции есть stockout,
    выданный позже него. Отметка не истекает, поэтому обход через месяц отсечку
    ни теряет, ни задваивает, а stockout, выданный этим же обходом, закрывает
    все более ранние факты по позиции разом (несколько отсечек подряд — одна
    отсечка с точки зрения владельца: полка пуста).
    """
    rows = session.scalars(
        select(Signal)
        .where(
            Signal.business_id == business_id,
            Signal.type.in_((DEPLETION_FACT, "stockout")),
        )
        .order_by(Signal.created_at.asc())
    ).all()
    answered_at: dict[int, datetime] = {}  # позиция -> последний ответ закупщика
    facts: list[tuple[Signal, int]] = []
    for signal in rows:
        product_id = _product_of(signal)
        if product_id is None:
            continue
        if signal.type == DEPLETION_FACT:
            facts.append((signal, product_id))
        else:
            answered_at[product_id] = _aware(signal.created_at)  # rows отсортированы: последний
    unhandled = []
    for fact, product_id in facts:
        if ("stockout", product_id) in recent:
            continue  # ответ выдан прямо сейчас, в этом же обходе
        answered = answered_at.get(product_id)
        if answered is None or _aware(fact.created_at) > answered:
            unhandled.append(fact)
    return unhandled


def _recent_signals(
    session: Session, business_id: int, now: datetime, type_: str | None = None
) -> RecentSignals:
    """Индекс дедупликации. Один запрос на весь обход вместо запроса на позицию.

    Без SQL-операторов по JSON — переносимость SQLite/PG (SPEC-iter3):
    время и (для точечной проверки) тип фильтруем в SQL, product_id из факта — в Python.
    """
    since = now - timedelta(hours=SIGNAL_DEDUP_HOURS)
    query = select(Signal).where(
        Signal.business_id == business_id,
        Signal.created_at >= since,
    )
    if type_ is not None:
        query = query.where(Signal.type == type_)
    return {
        (signal.type, signal.fact["product_id"])
        for signal in session.scalars(query)
        if isinstance(signal.fact, dict) and isinstance(signal.fact.get("product_id"), int)
    }


def on_stock_depleted(
    session: Session,
    business: Business,
    product: Product,
    *,
    now: datetime | None = None,
    recent: RecentSignals | None = None,
    depleted: Signal | None = None,
) -> Signal | None:
    """FR-15: отсечка — сигнал stockout с упущенной выгодой (целые минорные единицы/день).

    Обработчик факта `stock_depleted`: ядро его только эмитит, вызывает закупщик
    сам из своего обхода (core-roles §1 — ядро о ролях не знает).
    При неизвестной скорости или цене поле выгоды отсутствует, не ноль (правило 4).
    `recent` — готовый индекс дедупликации от review(); отдельный вызов строит свой.
    `depleted` — разбираемый факт из шины: отсечка была, но полку могли уже пополнить.

    Два остатка в факте — два разных числа, и путать их нельзя:
    `stock_now` — текущий, есть всегда (отсечки при неизвестном остатке не бывает);
    `stock_at_depletion` — остаток на момент обнуления, есть только при разборе факта
    из шины и только если сам факт его несёт. Не несёт — ключа нет: неизвестное это
    не ноль (правило 4). Обоих полей вместе без `depleted` не бывает — отсечка идёт
    прямо сейчас, и `stock_now` и есть остаток отсечки.
    """
    now = now or utcnow()
    if recent is None:
        recent = _recent_signals(session, business.id, now, "stockout")
    if ("stockout", product.id) in recent:
        return None
    current = stock.get_stock(session, business.id, product.id)
    if current is None:
        # Отсечки при неизвестном остатке не бывает: обнулиться может только то,
        # что считали. Внутри review() ветка отсечена, снаружи — говорим прямо,
        # а не эмитим сигнал с «stock_now»: null (правило 4 / FR-2).
        raise BlindStockError(
            f"Остаток позиции {product.id} неизвестен — отсечку фиксировать не от чего"
        )
    velocity = sales_velocity(session, business.id, product.id, now=now)
    fact: dict = {
        "product_id": product.id,
        "product_name": product.name,
        # Текущий остаток. Полку могли пополнить до обхода — это факт, а не
        # основание сказать «отсечки не было».
        "stock_now": current,
        "qty_sold_window": velocity.qty_net_window,
        "window_days": velocity.window_days,
    }
    if depleted is not None:
        at_depletion = depleted.fact.get("stock")
        if isinstance(at_depletion, int):
            fact["stock_at_depletion"] = at_depletion
        fact["depleted_at"] = _aware(depleted.created_at).isoformat()
    # qty_net_window неотрицателен по построению: компенсированные продажи выпадают
    # из окна целиком, а не уходят в минус — поэтому гейта на знак здесь нет.
    if velocity.per_day_known and product.sale_price_minor is not None:
        fact["lost_revenue_minor_per_day"] = (
            velocity.qty_net_window * product.sale_price_minor // velocity.window_days
        )
        # Правило 3: сумма без валюты — не сумма. Бизнесы разновалютные.
        fact["currency"] = business.currency
    return signals.emit(
        session, business.id, "purchaser", "stockout", fact, SignalUrgency.consulting
    )


def review(session: Session, business: Business, *, now: datetime | None = None) -> list[Signal]:
    """FR-16: идемпотентный обход позиций — stockout / stale_position / velocity_change.

    Плюс разбор фактов `stock_depleted` из шины (FR-15): отсечка, закрытая до обхода,
    всё равно попадает в сигнал — иначе она теряется тем аккуратнее, чем быстрее
    владелец пополняет полку. Задержка обхода на разбор не влияет: неразобранный
    факт ждёт в шине столько, сколько нужно (см. `_unhandled_depletions`).
    Повторный вызов внутри SIGNAL_DEDUP_HOURS сигналы не дублирует.
    Все сигналы — факты без выводов (FR-7): «деньги заморожены» скажет консалтинг.
    """
    now = now or utcnow()
    emitted: list[Signal] = []
    # Индекс дедупликации на весь обход: один запрос вместо трёх на каждую позицию.
    # Пополняем его по ходу — сигнал, выданный в этом же обходе, тоже считается свежим.
    recent = _recent_signals(session, business.id, now)
    products = session.scalars(select(Product).where(Product.business_id == business.id)).all()
    by_id = {product.id: product for product in products}
    for product in products:
        current = stock.get_stock(session, business.id, product.id)
        if current is None:
            continue  # слепая зона — сигнал уже был при сделке (FR-6)
        if current <= 0:
            signal = on_stock_depleted(session, business, product, now=now, recent=recent)
            if signal is not None:
                emitted.append(signal)
                recent.add(("stockout", product.id))
            continue
        # stale_position: продаж нет дольше порога при остатке на полке.
        last_sale_at = session.scalars(
            select(StockMovement.at)
            .where(
                StockMovement.business_id == business.id,
                StockMovement.product_id == product.id,
                StockMovement.kind == "sale",
            )
            .order_by(StockMovement.at.desc())
        ).first()
        anchor = _aware(last_sale_at) if last_sale_at is not None else _aware(product.created_at)
        days_without_sales = (now - anchor).days
        if days_without_sales >= STALE_DAYS and ("stale_position", product.id) not in recent:
            recent.add(("stale_position", product.id))
            emitted.append(
                signals.emit(
                    session,
                    business.id,
                    "purchaser",
                    "stale_position",
                    {
                        "product_id": product.id,
                        "product_name": product.name,
                        "stock": current,
                        "days_without_sales": days_without_sales,
                    },
                    SignalUrgency.consulting,
                )
            )
        # velocity_change: сравнение окон целочисленно, без float (правило 3).
        window = timedelta(days=VELOCITY_WINDOW_DAYS)
        cur_qty, cur_cnt = _window_sales(session, business.id, product.id, now - window, now)
        prev_qty, prev_cnt = _window_sales(
            session, business.id, product.id, now - 2 * window, now - window
        )
        # База сравнения — предыдущее окно: в нём должно быть достаточно продаж.
        # Текущее окно не гейтим по числу сделок: обвал (10 → 1 или → 0) как раз
        # и означает, что сделок в нём мало — самый ценный случай нельзя терять,
        # а stale_position ждёт полных STALE_DAYS тишины.
        if (
            prev_cnt >= MIN_SALES_FOR_VELOCITY
            and prev_qty > 0
            and (
                cur_qty >= prev_qty * VELOCITY_CHANGE_FACTOR
                or cur_qty * VELOCITY_CHANGE_FACTOR <= prev_qty
            )
            and ("velocity_change", product.id) not in recent
        ):
            recent.add(("velocity_change", product.id))
            emitted.append(
                signals.emit(
                    session,
                    business.id,
                    "purchaser",
                    "velocity_change",
                    {
                        "product_id": product.id,
                        "product_name": product.name,
                        "qty_window_current": cur_qty,
                        "qty_window_previous": prev_qty,
                        "sales_count_current": cur_cnt,
                        "sales_count_previous": prev_cnt,
                        "window_days": VELOCITY_WINDOW_DAYS,
                    },
                    SignalUrgency.consulting,
                )
            )
    # Отсечки, закрытые до обхода: остаток уже положительный, но факт в шине есть.
    # Продолжающиеся сюда не попадают — их разобрал цикл выше и пометил в recent.
    # Возраст факта роли не играет: разобранность выводится из ответа, а не из часов.
    for depleted in _unhandled_depletions(session, business.id, recent):
        depleted_product = by_id.get(depleted.fact["product_id"])
        if depleted_product is None:
            continue  # позиция чужого бизнеса или удалена — не наше дело (правило 5)
        if stock.get_stock(session, business.id, depleted_product.id) is None:
            # Отсечка при неизвестном остатке — противоречие: обнулиться может только
            # то, что считали. Ядро таких фактов не эмитит, но шина открыта, и один
            # чужой факт не имеет права ронять весь обход `BlindStockError`: тогда
            # молчат все позиции бизнеса, и молчат навсегда — факт остаётся
            # неразобранным, следующий обход умрёт на нём же. Слепая зона уже
            # названа своим сигналом при сделке (FR-6).
            continue
        signal = on_stock_depleted(
            session, business, depleted_product, now=now, recent=recent, depleted=depleted
        )
        if signal is not None:
            emitted.append(signal)
            recent.add(("stockout", depleted_product.id))
    session.flush()
    return emitted
