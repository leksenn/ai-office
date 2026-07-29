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
  (core-roles §4 «фиксирует приходы и списания»). Приход требует известного остатка:
  при слепой зоне — `BlindStockError`, движения нет; сначала инвентаризация
  (core-roles §4, «Приход при слепой зоне»; правило 4 / FR-2).
- **FR-13. Откат сделки и остаток.** Переход `→ cancelled`: если по сделке было
  списание (`sale`), автоматически создаётся обратное движение `kind="cancel_restock"`
  на тот же объём. Переход `→ returned`: авто-движения НЕТ; создаётся вопрос владельцу
  «оприходовать возврат?» (от роли purchaser, `priority=2`); подтверждение владельца
  создаёт движение `kind="return_restock"` — разворот реальных `sale`-движений сделки,
  а не строк сделки: не было списания (остаток был неизвестен) — восстанавливать нечего.
  Двойное восстановление невозможно на уровне СУБД: уникальность
  `(deal_id, product_id, kind)`. Прикладная проверка «уже оприходовано?» гонку двух
  транзакций не ловит — обе её проходят; строка сделки берётся `FOR UPDATE`, но
  единственная настоящая гарантия — ограничение. Наружу в любом случае идёт доменная
  `AlreadyRestockedError`, а не сырой `IntegrityError` драйвера (транзакция после
  него аборчена — откат за вызывающим). Подтверждение по сделке из слепой зоны
  движения не создаёт, поэтому от повтора его защищает след в аудите, и владелец
  узнаёт, что остаток не изменился, из сигнала `return_not_restocked` (consulting).
  Подтверждение закрывает вопрос
  владельца по привязке `entity="deal"` — иначе он навсегда занимает слот FR-8. Оба перехода дополнительно эмитят сигналы
  уровня `consulting`: `deal_cancelled` / `deal_returned` с фактом (сделка, позиция,
  количество) — по канону core-roles §3 («Возвраты по позиции Z: k штук за период»
  консалтинг сможет сопоставить только из таких фактов). Оба пути — с аудитом.
- **FR-14. Скорость продаж.** Скорость по позиции = состоявшиеся продажи за окно
  14 дней: движения `sale`, у сделок которых нет разворота (`cancel_restock` или
  `return_restock` по этой же позиции — товар вернулся на полку, продажа не
  состоялась; возврат без оприходования, то есть брак, продажу не отменяет).
  Окно полуоткрытое `(start, end]`: движение ровно на стыке принадлежит одному окну,
  а не обоим. **Компенсация относится к окну своей продажи, а не своей даты**:
  отменённая сегодня сделка исчезает из того окна, где продавали, и не создаёт
  фантомного минуса в текущем. Иначе qty и число сделок в одном факте описывают
  разные периоды, и падение вдвое выглядит как обвал вчетверо. Как следствие,
  чистые продажи неотрицательны по построению. Меньше 3 сделок-продаж в окне →
  скорость неизвестна (`None`, не ноль) — «наблюдаю, прогноз через N продаж»
  (core-roles §4, edge case). Констан­ты в коде: `VELOCITY_WINDOW_DAYS = 14`,
  `MIN_SALES_FOR_VELOCITY = 3`.
- **FR-15. Отсечка и упущенная выгода.** Известный остаток стал ≤ 0 → факт
  `stock_depleted` от логиста в шину, а из него в ближайшем `review()` закупщика —
  сигнал `stockout` (urgency `consulting`). Два шага и два разных типа, немедленного
  `stockout` при продаже нет (путь события — ниже). Факт `stockout`: позиция, остаток, продажи за окно,
  упущенная выгода в минорных единицах/день = `qty_net_за_окно * sale_price_minor
  // VELOCITY_WINDOW_DAYS` (целочисленно; при неизвестной скорости или цене — поле
  отсутствует, не ноль). Рядом с суммой обязательна валюта: поле `currency` из
  `business.currency` присутствует ровно тогда, когда есть сумма (правило 3).
  Путь события (изменён по ревью, core-roles §1): в момент обнуления ядро эмитит
  факт `stock_depleted` от логиста (позиция, остаток, продано) — и на этом
  заканчивает; ядро о ролях не знает и никого не вызывает. Обогащённый `stockout`
  с упущенной выгодой появляется в ближайшем `review()` закупщика. Потребителю
  сигналов: сразу после продажи в шине лежит `stock_depleted`, а не `stockout`.
  Противоречивый факт (отсечка по позиции с неизвестным остатком) обходом
  пропускается: ядро таких не эмитит, но шина открыта, а один чужой факт не вправе
  ронять весь обход — иначе молчат все позиции бизнеса и молчат навсегда, потому что
  факт остаётся неразобранным. Прямой вызов `on_stock_depleted` при этом по-прежнему
  говорит `BlindStockError`: публичная точка входа обязана отвечать прямо.
  `review()` **разбирает факты `stock_depleted` из шины**, а не опрашивает текущий
  остаток: отсечка, закрытая приходом до обхода, обязана попасть в сигнал (иначе
  теряется тем вернее, чем быстрее владелец пополняет полку). Два остатка в факте
  различены и не смешиваются: `stock_now` — текущий, есть всегда (отсечки при
  неизвестном остатке не бывает); `stock_at_depletion` — остаток на момент
  обнуления, есть только при разборе факта из шины и только если сам факт его несёт.
  Не несёт — ключа нет: неизвестное это не ноль (правило 4). Рядом — `depleted_at`.
  Без разбора факта (отсечка идёт прямо сейчас) `stock_now` и есть остаток отсечки,
  отдельного ключа нет.
  **Разобранность факта — не его возраст.** Отбор неразобранных фактов окном
  дедупликации не ограничен: отметки «обработан» у факта в шине нет, а каденс
  `review()` нигде не задан, поэтому пауза между обходами дольше `SIGNAL_DEDUP_HOURS`
  съедала бы отсечку молча. Признак ответа — сам ответ: факт разобран, если по этой
  позиции есть `stockout`, выданный позже него. Отметка не истекает — обход через
  месяц отсечку ни теряет, ни задваивает; `stockout` этого обхода закрывает все
  более ранние факты по позиции разом (полка пуста — это одна отсечка, сколько бы
  фактов ни накопилось).
  Выгода считается только по состоявшимся продажам: отменённая или оприходованная
  обратно сделка в счёт не идёт (FR-14) — иначе выгода назначается за товар,
  который вернулся на полку.
- **FR-16. Идемпотентный `review()`.** `purchaser.review(session, business)` проходит
  по позициям и эмитит: `stockout` (продолжающаяся отсечка), `stale_position`
  (продаж нет ≥ 14 дней при известном остатке > 0 — факт без вывода «деньги заморожены»),
  `velocity_change` (чистые продажи текущего окна ≥ 2× или ≤ ½ предыдущего окна —
  сравнение целочисленное, без float). Надёжность сравнения обеспечивает база —
  предыдущее окно (≥ `MIN_SALES_FOR_VELOCITY` сделок); текущее окно по числу сделок
  НЕ гейтится, иначе обвал продаж (10 → 1 → 0) не сигналится вовсе: мало сделок в
  текущем окне — это и есть обвал. Факт несёт счётчики сделок обоих окон
  (`sales_count_current` / `sales_count_previous`) — судить о надёжности будет консалтинг.
  Повторный вызов не дублирует: сигнал типа T по
  позиции P не эмитится, если такой сигнал уже существует моложе 24 часов (дедуп по
  паре «тип + позиция»: вторая позиция того же типа не глушится).
  Реализация проверки — без SQL-операторов по JSON (переносимость SQLite/PG):
  выборка по типу и времени в SQL, фильтр по `product_id` из факта — в Python.
  Константы: `STALE_DAYS = 14`, `VELOCITY_CHANGE_FACTOR = 2` (стартовые гипотезы).
- **FR-17. Инвентаризация.** `set_actual_stock(...)` принимает фактический остаток:
  создаёт `correction` на разницу + аудит. Сверка без расхождения движения не создаёт,
  но аудит пишет: «не считали» и «посчитали, сошлось» — разные факты. Если остаток был известен и расхождение ≠ 0 —
  сигнал `stock_mismatch`, urgency `critical` («остаток не бьётся» — из закрытого списка
  критики, core-roles §6). Если остаток был неизвестен — это `initial`-подобное закрытие
  слепой зоны: движение `correction` от нуля не создаётся, создаётся `initial`; сигналов нет.
- **FR-18. Postgres-долг закрыт.** Тесты инвариантов СУБД (уникальность
  `uq_product_business_name`, NOT NULL валюты, FK) выполняются на реальном PostgreSQL
  через testcontainers; alembic инициализирован, первая ревизия автогенерирована.
  Тест согласованности: `alembic upgrade head` на чистой базе даёт ту же схему, что
  `Base.metadata.create_all` — расхождение это провал теста. Доступность PostgreSQL
  проверяется реальным стартом контейнера, а не живостью демона: демон бывает жив,
  а образ не тянется (прокси, реестр, лимиты) — тогда «skip» молча превращался в error.
  Неудача старта: локально — skip с причиной в тексте, при `AIOFFICE_REQUIRE_PG=1` —
  провал. В CI прогон обязателен и подтверждается отчётом: отдельный шаг с
  `--junitxml` проверяет «pg-тестов > 0 и пропущено 0» — страховка на случай,
  если переменную окружения когда-нибудь уберут.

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
  - `on_stock_depleted(session, business, product)` — обработчик факта `stock_depleted`;
    вызывает его сам закупщик из `review()`, ядро — никогда (FR-15). При неизвестном
    остатке — `BlindStockError`: отсечки без счёта не бывает
- `src/aioffice/services/stock.py` — расширить допустимые `kind`:
  `{"initial", "sale", "purchase", "correction", "cancel_restock", "return_restock"}`.
  По ревью: `lock_product(session, business_id, product_id)` — строка позиции как
  точка сериализации её счётчика. Остаток полем не хранится, он выводится из
  движений, поэтому «прочитал остаток → записал движение» без блокировки теряет
  запись: две продажи последней единицы читают 1, обе списывают, остаток уходит
  в −1, а каждая считает свой `stock_after = 0` — и критика `sold_missing_stock`
  (FR-6) не эмитится ни разу.

  **Правило протокола: блокировку берёт всякий, кто пишет в счётчик позиции, а не
  только тот, кто перед записью читает.** Читатель под блокировкой не стоит ничего,
  если писатель проходит мимо неё: параллельная отмена вставляет `cancel_restock`,
  продажа этого не видит, считает полку обнулённой — и наверх уходит отсечка-призрак
  с упущенной выгодой за товар, который лежал на складе. Ложный факт хуже
  пропущенного: опровергать его некому.

  Блокировку берут: продажа в `create_deal_with_product` (через `with_for_update()`
  на get-or-create позиции — строки может ещё не быть), `receive_stock`,
  `set_actual_stock`, `_on_cancelled`, `confirm_return_restock`. Порядок блокировок
  в системе один — сделка, потом позиция, несколько позиций по возрастанию
  `product_id`; обратного пути нет, поэтому цикла не образуется. Позиция чужого
  бизнеса или несуществующая — `ValueError`: «заблокировал ничего» молча означало
  бы «пишу без блокировки» (правило 5).

  Дисциплина рассчитана на **READ COMMITTED** — умолчание PostgreSQL и режим всего
  кода: отстояв очередь на строке, транзакция перечитывает зафиксированное
  состояние. Под снимком (REPEATABLE READ) она увидела бы своё старое чтение, и
  сериализацию держали бы уже не блокировки, а ограничения СУБД. Ровно один тест
  уходит в REPEATABLE READ намеренно и помечен как исключение —
  `test_fr13_concurrent_confirm_returns_domain_error_on_postgres` проверяет не
  блокировки, а заслон `uq_movement_deal_product_kind` за ними.

  Доказывается протокол пробником `FOR NO KEY UPDATE` (совместим с `FOR KEY SHARE`,
  конфликтует с `FOR UPDATE`), а не сценарной проверкой: вставка движения и так
  берёт `FOR KEY SHARE` по внешнему ключу, и сценарий «продажа ждёт отмену»
  зеленеет даже без `lock_product` — заслон там держит FK, а не протокол.
- `src/aioffice/services/deals.py` — `transition()`: при `cancelled` — обратное
  движение `cancel_restock` + сигнал `deal_cancelled` (FR-13); при `returned` —
  вопрос владельцу (`priority=2`) + сигнал `deal_returned` (FR-13). `transition()`
  перечитывает строку сделки под блокировку и сверяет матрицу с зафиксированным
  статусом, а не с объектом в памяти (FR-4 под конкуренцией: иначе транзакция,
  прочитавшая `created` до чужого коммита, разрешит себе `created -> paid` и
  оплатит сделку, товар по которой уже вернули на полку). При уходе
  известного остатка в ≤ 0 внутри `create_deal_with_product` — факт `stock_depleted`
  в шину от логиста. Импорта `aioffice.roles` в ядре нет и не будет: направление
  зависимостей охраняют `test_core_does_not_import_roles` и хук `check_edit.py`.
  Существующее поведение FR-1…FR-11 не менять.
- `src/aioffice/models.py` — БЕЗ новых таблиц (поставщики — итерация 4). По ревью
  добавлены: `uq_movement_deal_product_kind` и индекс `stock_movement.deal_id`;
  `question.entity` / `question.entity_id` (nullable) — привязка вопроса к объекту.
  По аудиту 3.1 добавлены: частичный уникальный индекс
  `uq_question_one_active_per_business` (`business_id`) `WHERE status = 'active'` —
  FR-8 держит СУБД, а не только `activate_next`; `uq_product_business_scoped_id` и
  `uq_deal_business_scoped_id` как мишени составных внешних ключей; сами составные
  ключи `(business_id, deal_id)` и `(business_id, product_id)` на `deal_line` и
  `stock_movement` вместо одиночных — строка одного арендатора не может сослаться
  на объект другого (FR-9 в схеме, а не в дисциплине запросов); CHECK на значения
  всех трёх перечислений (`ck_deal_status`, `ck_signal_urgency`, `ck_question_status`,
  ревизия `0004`) — `native_enum=False` сам по себе не проверяет ничего, а мусор в
  `deal.status` молча отключает восстановление остатка (FR-4, FR-13).
- `src/aioffice/services/questions.py` — `ask(..., entity=, entity_id=)` и
  `close_for(session, business_id, entity, entity_id)`: вопрос закрывается действием.
  Привязка — к предмету, а не к таблице: `deal` (подтверждение возврата),
  `product_stock` (инвентаризация), `product_cost` (пришедшая закупочная цена).
  Одна привязка `product` гасила бы инвентаризацией и вопрос про цену. Закрывать
  обязаны все три точки: `confirm_return_restock`, `set_actual_stock` и приход цены
  в `create_deal_with_product`. Незакрытый вопрос занимает единственный активный
  слот навсегда (FR-8), и очередь встаёт на первой же сделке со слепой зоной —
  на штатном пути нового бизнеса.
- `alembic/` — НОВОЕ: `alembic init`, `env.py` на `aioffice.models.Base`,
  ревизия `0001` (схема) и `0002` (ограничение, индекс, колонки вопроса).
  Миграции задним числом не редактируются (rules/data-model.md).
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
5. Отсечка через шину, в два шага (FR-15). Продажа опускает известный остаток с 1
   до 0 → ядро (логист) эмитит **факт** `stock_depleted` и на этом заканчивает:
   о ролях оно не знает (правило 1, решение владельца в `docs/core-roles.md` §1,
   коммит 96a5fa0). Обогащённый сигнал `stockout` с упущенной выгодой/день (если
   скорость и цена известны) рождается позже, в `review()` закупщика, который
   разбирает необработанные факты из шины. **Немедленного `stockout` в момент
   продажи нет**: для потребителей сигналов это два разных типа в два разных
   момента. Отсечка, закрытая приходом до обхода, всё равно попадает в `stockout` —
   факт несёт остаток на момент обнуления, `stock_now` и `depleted_at`.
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
16. `receive_stock` при неизвестном остатке → `BlindStockError`, движения нет,
    остаток остаётся `None` (FR-12, FR-2).
17. Возврат сделки, шедшей при слепой зоне → `confirm_return_restock` возвращает
    пустой список, движения `return_restock` нет; закрытие слепой зоны задним числом
    списание не воскрешает (FR-13, FR-2).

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
- `test_fr13_cancel_restores_stock_automatically`
- `test_fr13_return_asks_owner_and_restocks_on_confirm`
- `test_fr13_audit_records_cancel_and_return_paths`
- `test_fr14_velocity_known_after_min_sales`
- `test_fr14_velocity_unknown_below_min_sales_not_zero`
- `test_fr14_window_boundary_movement_counted_once`
- `test_fr14_compensation_belongs_to_window_of_its_sale`
- `test_fr14_restocked_return_excluded_like_cancel`
- `test_fr13_double_restock_blocked_by_db_constraint`
- `test_fr13_only_own_constraint_becomes_domain_error` (чужое нарушение целостности
  не выдаётся за «уже оприходовано»: имя ограничения на PG, колонки на SQLite)
- `test_fr9_lock_product_rejects_foreign_business` (заблокировать чужую позицию
  нельзя молча — `ValueError`)
- `test_fr8_return_question_closed_by_confirmation`
- `test_fr8_stock_question_closed_by_inventory` (очередь не встаёт на первой же
  сделке со слепой зоной)
- `test_fr8_cost_question_closed_when_cost_price_arrives` (и закрывает ровно свой
  вопрос: инвентаризация вопрос про цену не трогает)
- `test_fr15_review_survives_depletion_fact_for_blind_spot_product` (один
  противоречивый факт из шины не роняет обход целиком)
- `test_fr4_matrix_checks_status_from_db_not_from_memory` (в `test_status_stock_questions.py`)
- `test_fr17_inventory_without_diff_still_audited`
- `test_fr15_depletion_fact_emitted_by_core_without_calling_role` (шина, не вызов роли)
- `test_fr15_on_stock_depleted_rejects_unknown_stock`
- `test_fr15_stockout_recorded_even_if_shelf_refilled_before_review` (разбор шины)
- `test_fr15_depletion_survives_pause_between_reviews_longer_than_dedup` (возраст факта
  разобранность не отменяет; повторное опоздание сигнал не задваивает)
- `test_fr15_unknown_stock_at_depletion_is_absent_not_zero` (правило 4 в факте:
  неизвестный остаток на момент обнуления — отсутствие ключа, а не ноль)
- `test_fr15_lost_revenue_ignores_compensated_sales`
- `test_fr15_stockout_signal_emitted_on_depletion_with_lost_revenue` (сумма + валюта)
- `test_fr15_stockout_without_velocity_has_no_lost_revenue_field`
- `test_fr15_stockout_without_price_has_no_lost_revenue_field`
- `test_fr16_review_idempotent_within_24h`
- `test_fr16_dedup_is_per_product_not_per_type`
- `test_fr16_stale_position_signal_fact_only`
- `test_fr16_velocity_change_signal_integer_math` (рост)
- `test_fr16_velocity_change_catches_collapse` (обвал)
- `test_fr16_velocity_change_needs_solid_base_window` (микробаза не сравнивается:
  одна продажа в прошлом окне — не тренд)
- `test_fr17_correction_movement_recorded` (коррекция FR-12 достижима только через FR-17)
- `test_fr17_inventory_mismatch_correction_and_critical_signal`
- `test_fr17_inventory_on_unknown_stock_closes_blind_spot_silently`

Негативные:

- `test_fr12_receive_stock_rejects_non_positive_qty`
- `test_fr12_receive_stock_rejects_blind_stock`
- `test_fr12_receive_stock_isolated_between_businesses`
- `test_fr13_confirm_return_rejects_wrong_status_and_double_restock`
- `test_fr13_return_restock_skipped_when_sale_was_never_recorded`
- `test_fr17_inventory_rejects_negative_actual_stock`
- `test_fr17_inventory_isolated_between_businesses`
- `test_fr7_purchaser_signals_reject_conclusion_keys`
- `test_fr9_review_isolated_between_businesses`

`tests/test_postgres_invariants.py` (testcontainers, маркер `pg`, skipif без Docker):

- `test_fr18_alembic_upgrade_head_matches_create_all_schema` — тест согласованности:
  на чистой базе №1 `alembic upgrade head`, на чистой базе №2 `Base.metadata.create_all`;
  сравнение отражённых схем (таблицы, колонки, типы, nullable, уникальные ограничения,
  FK) — любое расхождение это провал: миграции и модели разъехались молча
- `test_fr18_unique_product_name_per_business_on_postgres`
- `test_fr18_currency_not_null_on_postgres`
- `test_fr13_double_restock_blocked_across_transactions_on_postgres` — гонка
  двух транзакций: вторая падает, остаток восстановлен один раз
- `test_fr4_transition_validates_against_committed_status_on_postgres` — потеря
  записи статуса: устаревшая транзакция получает `InvalidTransition`, отмена в силе
- `test_fr13_concurrent_confirm_returns_domain_error_on_postgres` — гонка через
  прикладной путь (снимок REPEATABLE READ): проигравшая получает `AlreadyRestockedError`
- `test_fr5_concurrent_sales_serialize_on_product_row_on_postgres` — две продажи
  последней единицы не считают остаток одновременно: вторая ждёт на строке позиции
  (проверяется через `lock_timeout`), после фиксации первой видит остаток 0 и
  громко говорит `sold_missing_stock`, а не молча считает нулём
- `test_fr13_reversals_take_product_lock_on_postgres[cancel|return_restock]` — обе
  ветки разворота держат строку позиции сами, а не через побочный `FOR KEY SHARE`
  от внешнего ключа: пробник `FOR NO KEY UPDATE` обязан ждать
- `test_fr15_cancel_and_sale_do_not_produce_phantom_stockout_on_postgres` — сценарий:
  продажа ждёт незафиксированную отмену, отсечки-призрака и упущенной выгоды нет
- `test_fr9_business_isolation_on_postgres`

## Критерий закрытия

```
pytest              # всё зелёное; pg-тесты testcontainers поднимает контейнер сам,
                    # без Docker локально — автоматический skip, в CI — обязательны
ruff check . && mypy src
```

End-to-end сценарий (проверяется последним тестом или руками через API-сессию):
бизнес → приход 3 шт → три продажи → остаток 0 → в шине факт `stock_depleted` →
`review()` → сигнал `stockout` с упущенной выгодой → отмена одной сделки →
остаток 1 → `review()` дважды → сигналы не задвоены.
После закрытия — `/security-pass` (процесс CLAUDE.md).
