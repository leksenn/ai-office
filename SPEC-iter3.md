# Итерация 3 — Закупщик, счёт

Источники требований: `docs/dev-kickoff.md` раздел 4 (строка «3. Закупщик, счёт: остатки,
движение, скорость продаж, отсечки, упущенная выгода»), `docs/core-roles.md` раздел 4
(роль «Закупщик»), `docs/spec-module1.md` раздел 4 (долг: Postgres до итерации 3).
Отдельного документа ТЗ на модуль 2 нет — FR-12…FR-18 определяются этим SPEC
(нумерация продолжает FR-1…FR-11 из `docs/spec-module1.md`).

Решения интервью (2026-07-27):
- `cancelled` → автоматический возврат остатка; `returned` → вопрос владельцу «оприходовать?».
- Запуск: событийные проверки при движениях + идемпотентная `review()`, вызываемая извне.
- Скорость: окно 14 дней, минимум 3 продажи, иначе скорость неизвестна («наблюдаю»).
- В скоуп входит закрытие Postgres-долга (testcontainers + alembic). Справочник
  поставщиков (`supplier`/`supplier_product`) — НЕ в этой итерации, уходит в итерацию 4.

## Требования

- **FR-12. Приход и коррекция.** Закупщик фиксирует приход партии (`purchase`) и
  коррекцию (`correction`); обе операции пишут `stock_movement` и `audit_log`
  (core-roles §4 «фиксирует приходы и списания»).
- **FR-13. Откат сделки и остаток.** Переход `→ cancelled`: если по сделке было
  списание (`sale`), автоматически создаётся обратное движение `kind="cancel_restock"`
  на тот же объём. Переход `→ returned`: авто-движения НЕТ; создаётся вопрос владельцу
  «оприходовать возврат?» (от роли purchaser, `priority=2`); подтверждение владельца
  создаёт движение `kind="return_restock"`. Оба перехода дополнительно эмитят сигналы
  уровня `consulting`: `deal_cancelled` / `deal_returned` с фактом (сделка, позиция,
  количество) — по канону core-roles §3 («Возвраты по позиции Z: k штук за период»
  консалтинг сможет сопоставить только из таких фактов). Оба пути — с аудитом.
- **FR-14. Скорость продаж.** Скорость по позиции = чистые продажи (движения
  `sale` + компенсации `cancel_restock`) за окно 14 дней. Меньше 3 сделок-продаж в окне →
  скорость неизвестна (`None`, не ноль) — «наблюдаю, прогноз через N продаж»
  (core-roles §4, edge case). Констан­ты в коде: `VELOCITY_WINDOW_DAYS = 14`,
  `MIN_SALES_FOR_VELOCITY = 3`.
- **FR-15. Отсечка и упущенная выгода.** Известный остаток стал ≤ 0 → сигнал
  `stockout` (urgency `consulting`) с фактом: позиция, остаток, продажи за окно,
  упущенная выгода в минорных единицах/день = `qty_net_за_окно * sale_price_minor
  // VELOCITY_WINDOW_DAYS` (целочисленно; при неизвестной скорости или цене — поле
  отсутствует, не ноль). Срабатывает событийно в момент обнуления и учитывается в `review()`.
- **FR-16. Идемпотентный `review()`.** `purchaser.review(session, business)` проходит
  по позициям и эмитит: `stockout` (продолжающаяся отсечка), `stale_position`
  (продаж нет ≥ 14 дней при известном остатке > 0 — факт без вывода «деньги заморожены»),
  `velocity_change` (чистые продажи текущего окна ≥ 2× или ≤ ½ предыдущего окна —
  сравнение целочисленное, без float). Повторный вызов не дублирует: сигнал типа T по
  позиции P не эмитится, если такой сигнал уже существует моложе 24 часов.
  Реализация проверки — без SQL-операторов по JSON (переносимость SQLite/PG):
  выборка по типу и времени в SQL, фильтр по `product_id` из факта — в Python.
  Константы: `STALE_DAYS = 14`, `VELOCITY_CHANGE_FACTOR = 2` (стартовые гипотезы).
- **FR-17. Инвентаризация.** `set_actual_stock(...)` принимает фактический остаток:
  создаёт `correction` на разницу + аудит. Если остаток был известен и расхождение ≠ 0 —
  сигнал `stock_mismatch`, urgency `critical` («остаток не бьётся» — из закрытого списка
  критики, core-roles §6). Если остаток был неизвестен — это `initial`-подобное закрытие
  слепой зоны: движение `correction` от нуля не создаётся, создаётся `initial`; сигналов нет.
- **FR-18. Postgres-долг закрыт.** Тесты инвариантов СУБД (уникальность
  `uq_product_business_name`, NOT NULL валюты, FK) выполняются на реальном PostgreSQL
  через testcontainers; alembic инициализирован, первая ревизия автогенерирована.
  Тест согласованности: `alembic upgrade head` на чистой базе даёт ту же схему, что
  `Base.metadata.create_all` — расхождение это провал теста. Без Docker pg-тесты
  автоматически пропускаются (локальный прогон не краснеет); в CI прогон обязателен.

## Затрагиваемые файлы и интерфейсы

- `src/aioffice/roles/__init__.py`, `src/aioffice/roles/purchaser.py` — НОВЫЕ
  (CLAUDE.md: роли ядра живут в `src/aioffice/roles/` с итерации 3):
  - `sales_velocity(session, business_id, product_id, *, now=None) -> Velocity` —
    датакласс: `qty_net_window: int`, `sales_count: int`, `window_days: int`,
    `per_day_known: bool` (наружу не отдаём float; выгода считается целочисленно).
  - `receive_stock(session, business_id, product_id, qty, *, actor="owner") -> StockMovement` (FR-12)
  - `set_actual_stock(session, business_id, product_id, actual_qty, *, actor="owner") -> StockMovement` (FR-17)
  - `confirm_return_restock(session, business_id, deal_id) -> StockMovement` (FR-13)
  - `review(session, business) -> list[Signal]` (FR-15/16)
  - `on_stock_depleted(session, business, product)` — событийный хук отсечки (FR-15)
- `src/aioffice/services/stock.py` — расширить допустимые `kind`:
  `{"initial", "sale", "purchase", "correction", "cancel_restock", "return_restock"}`.
- `src/aioffice/services/deals.py` — `transition()`: при `cancelled` — обратное
  движение `cancel_restock` + сигнал `deal_cancelled` (FR-13); при `returned` —
  вопрос владельцу (`priority=2`) + сигнал `deal_returned` (FR-13); при уходе
  известного остатка в ≤ 0 внутри `create_deal_with_product` — вызов событийной
  отсечки `on_stock_depleted` (FR-15), у вызова комментарий «при втором подписчике —
  через шину». Существующее поведение FR-1…FR-11 не менять.
- `src/aioffice/models.py` — БЕЗ новых таблиц (поставщики — итерация 4).
- `alembic/` — НОВОЕ: `alembic init`, `env.py` на `aioffice.models.Base`,
  первая ревизия. Миграции задним числом не редактируются (rules/data-model.md).
- `pyproject.toml` — dev-зависимости: `testcontainers[postgres]`, `psycopg`; alembic.
- `tests/test_purchaser.py`, `tests/test_postgres_invariants.py` — НОВЫЕ;
  `tests/conftest.py` — фикстура Postgres-контейнера. Маркер `pg` +
  `pytest.mark.skipif(not docker_available(), ...)`: локальный прогон у владельца
  без Docker остаётся зелёным (skip, не fail); в CI Docker есть всегда — прогон
  обязателен, и CI-джоба падает, если pg-тесты оказались пропущены
  (проверка «skipped == 0» для маркера `pg`).

## Поведение

1. Приход партии: `receive_stock(qty=10)` → движение `purchase +10`, аудит; остаток
   вырос на 10 (FR-12).
2. Отмена: сделка `created → cancelled` → движение `cancel_restock +qty` привязано
   к сделке, остаток восстановлен, сигнал `deal_cancelled` (consulting), аудит
   содержит оба события (FR-13).
3. Возврат: сделка `shipped → returned` → остаток НЕ меняется; сигнал `deal_returned`
   (consulting); в очереди вопрос «оприходовать возврат?» с `priority=2`;
   `confirm_return_restock(deal_id)` → движение `return_restock +qty` (FR-13).
4. Скорость: 5 продаж за последние 14 дней → `qty_net_window` = сумма, `per_day_known=True`;
   2 продажи → `per_day_known=False` («наблюдаю») (FR-14).
5. Отсечка событийно: продажа опускает известный остаток с 1 до 0 → немедленный сигнал
   `stockout` с упущенной выгодой/день, если скорость и цена известны (FR-15).
6. `review()` при продолжающейся отсечке: сигнал `stockout` есть, повторный вызов
   через минуту сигнал не дублирует; вызов через 25 часов — эмитит новый (FR-16).
7. `review()`: позиция с остатком 5 и последней продажей 15 дней назад → `stale_position`
   с фактом {позиция, остаток, дней без продаж} — никаких «деньги заморожены» (FR-16, FR-7).
8. `review()`: чистые продажи 14-дневного окна = 10, предыдущего окна = 4 →
   `velocity_change` (10 ≥ 2×4, целочисленно) (FR-16).
9. Инвентаризация при известном остатке 7, фактически 5 → `correction −2` +
   сигнал `stock_mismatch` critical (FR-17).
10. Инвентаризация при неизвестном остатке → движение `initial`, сигналов нет —
    слепая зона закрыта (FR-17, FR-2).

Ошибочные:

11. `receive_stock(qty=0)` или отрицательное → `ValueError`, движения нет (FR-12).
12. `confirm_return_restock` по сделке не в статусе `returned` или уже оприходованной →
    `ValueError`, повторного движения нет (FR-13).
13. `stock.add_movement(kind="чушь")` → `ValueError` (как сейчас).
14. Попытка эмитить сигнал закупщика с ключом `recommendation` в факте →
    `ConclusionInSignalError` (FR-7 — защита уже есть, тест на новые сигналы).
15. Чужой `business_id`: `review(business_A)` не видит и не трогает позиции бизнеса B (FR-9).

## Инварианты, которые нельзя нарушить

- Правило 1: закупщик не командует логистом. Обратные движения при отмене пишет
  `transition()` логиста как следствие собственной операции (симметрично `sale` при
  создании сделки); закупщик только читает и сигналит.
- Правило 2 / FR-7: все новые сигналы — факты; ключей вывода нет; «деньги заморожены»,
  «недозаказ» — не наши слова, это консалтинг (итерация 8).
- Правило 3: упущенная выгода — целочисленные минорные единицы; float в деньгах
  запрещён (в скорости наружу тоже не отдаём float — qty за окно + окно).
- Правило 4 / FR-2: нет движений — остаток `None`; меньше 3 продаж — скорость
  неизвестна, не ноль.
- Правило 5 / FR-9: каждый новый запрос фильтрует по `business_id`.
- Правило 6: закупщик — детерминированный код в `src/aioffice/roles/`, ни одного вызова LLM.
- Правило 7: `returned` не приходуется без подтверждения владельца.

## Тесты

`tests/test_purchaser.py` (SQLite, как модуль 1):

- `test_fr12_receive_stock_increases_stock_and_audits`
- `test_fr12_correction_movement_recorded`
- `test_fr13_cancel_restores_stock_automatically`
- `test_fr13_return_asks_owner_and_restocks_on_confirm`
- `test_fr14_velocity_known_after_min_sales`
- `test_fr14_velocity_unknown_below_min_sales_not_zero`
- `test_fr15_stockout_signal_emitted_on_depletion_with_lost_revenue`
- `test_fr16_review_idempotent_within_24h`
- `test_fr16_stale_position_signal_fact_only`
- `test_fr16_velocity_change_signal_integer_math`
- `test_fr17_inventory_mismatch_correction_and_critical_signal`
- `test_fr17_inventory_on_unknown_stock_closes_blind_spot_silently`

Негативные:

- `test_fr12_receive_stock_rejects_non_positive_qty`
- `test_fr13_confirm_return_rejects_wrong_status_and_double_restock`
- `test_fr7_purchaser_signals_reject_conclusion_keys`
- `test_fr9_review_isolated_between_businesses`

`tests/test_postgres_invariants.py` (testcontainers, маркер `pg`, skipif без Docker):

- `test_fr18_alembic_upgrade_head_matches_create_all_schema` — тест согласованности:
  на чистой базе №1 `alembic upgrade head`, на чистой базе №2 `Base.metadata.create_all`;
  сравнение отражённых схем (таблицы, колонки, типы, nullable, уникальные ограничения,
  FK) — любое расхождение это провал: миграции и модели разъехались молча
- `test_fr18_unique_product_name_per_business_on_postgres`
- `test_fr18_currency_not_null_on_postgres`
- `test_fr9_business_isolation_on_postgres`

## Критерий закрытия

```
pytest              # всё зелёное; pg-тесты testcontainers поднимает контейнер сам,
                    # без Docker локально — автоматический skip, в CI — обязательны
ruff check . && mypy src
```

End-to-end сценарий (проверяется последним тестом или руками через API-сессию):
бизнес → приход 3 шт → три продажи → остаток 0 → сигнал `stockout` с упущенной
выгодой → отмена одной сделки → остаток 1 → `review()` дважды → сигналы не задвоены.
После закрытия — `/security-pass` (процесс CLAUDE.md).
