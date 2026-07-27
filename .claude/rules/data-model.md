---
paths:
  - "src/aioffice/models*"
  - "alembic/**"
---
# Слой данных

- Деньги: два поля — `<name>_minor: Mapped[int]` и `currency: Mapped[str]` (ISO-4217, 3 символа).
  Никакого `float`, `Float`, `Numeric` в денежных полях. В MVP валюта сделки обязана
  совпадать с валютой бизнеса — расхождение это ошибка, а не мультивалютность.
- `business_id` — в каждой таблице, с индексом. Исключение ровно одно: сама `business`.
- NULL ≠ 0: закупочная цена и остаток nullable. Отсутствие данных — слепая зона,
  а не ноль. Остаток не хранится полем — выводится из `stock_movement`.
- `signal.fact` — jsonb с фактическими данными и ссылками на записи. Поля «вывод»
  в схеме нет намеренно.
- Создание сделки и смена статуса пишут запись в `audit_log`.
- Миграции не редактируются задним числом — только новая ревизия сверху.
- Статусная матрица логиста: created → paid → shipped → delivered → closed;
  ветки cancelled (из created/paid), returned (из shipped/delivered).
  Терминальные: closed, cancelled, returned. Переход вне матрицы → `InvalidTransition`.
