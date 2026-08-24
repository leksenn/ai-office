# Независимое ревью: Operational Contracts v2.1

Durable evidence для повышения статуса `docs/operational-contracts-v2.1.md`
из `proposed-for-review` / `normative: false` в `approved` / `normative: true`.

Документ записывает результат уже состоявшегося ревью. Новых выводов он не добавляет,
вердикт не усиливает и caveats не сокращает.

## Предмет и обстоятельства

| Поле | Значение |
|---|---|
| reviewed_document | `docs/operational-contracts-v2.1.md` |
| reviewed_head | `f7745954279f5eee1a3df1f67911041c07fcc39c` |
| reviewer | Codex (independent reviewer) |
| review_date | 2026-08-24 |
| verdict | **APPROVE** |

## Evidence basis

- все обязательные документы читались через `git show f7745954279f5eee1a3df1f67911041c07fcc39c:<path>`;
- commit подтверждён через `git cat-file -t` и `git rev-parse`;
- blob review target: `afb3321f7b34ea98d72e5e6899d5901cf5e973b4`;
- проверены commit diff, `ITERATION`, committed `SPEC-iter3.2.md` и релевантные
  runtime-инварианты `docs/core-roles.md`;
- проекции `architecture-vnext.md` §31 и `aioffice-canon-index.yaml` совпали;
- подтверждены 9 contract sections и 21 уникальный invariant ID.

## Rationale

- `architecture-vNext` v2.0 остаётся parent authority;
- compatibility map остаётся единственным authority по migration sequencing;
- M0–M5 не переопределены;
- E0–E4 остаются task-scoped views;
- Execution Context не получает authority;
- reasoning/model output/ACB/CDE не получают direct mutation authority;
- State/Event/Signal/Verification/Policy/Action/Audit boundaries согласованы;
- документ сам по себе не вводит runtime component или migration phase;
- скрытых конфликтов с money/currency/NULL/tenant/ledger/facts-only Signal/owner
  authority/deterministic-first не найдено;
- внутренних блокирующих противоречий не найдено.

## Caveats (неблокирующие)

Записаны полностью; ни один из них не является основанием отложить повышение статуса,
и ни один не снимается фактом APPROVE.

- review не доказывает runtime enforcement;
- `InvariantRecord` пока не полный machine inventory;
- Canon CI не должен давать vacuous `PASS` при пустом applicable scope;
- повышение metadata должно синхронно обновить документ и canon-index.

## Owner approval

Ревью — независимое суждение, повышение статуса — решение владельца. Это разные
основания, и они записаны раздельно намеренно: APPROVE ревьюера сам по себе документ
не повышает, а решение владельца не превращает caveats в снятые.

| Поле | Значение |
|---|---|
| role | owner |
| verdict | **APPROVE** |
| date | 2026-08-24 |
| approved_promotion | `docs/operational-contracts-v2.1.md` → нормативный operational layer |

Имя владельца здесь не записано, потому что его нет в durable evidence: роль `owner`
достаточна, а придуманное имя было бы хуже, чем его отсутствие.

Владелец сохраняет без изменений:

- `docs/architecture-vnext.md` v2.0 как parent authority;
- `docs/vnext-compatibility-map.md` как единственный authority по migration sequencing;
- caveats независимого ревью выше — полностью, без сокращений и без снятия.

Машинно-читаемая запись того же решения — во front matter повышаемого документа,
блок `approval.owner_approval`; independent review лежит там же отдельным блоком
`approval.independent_review`.

## Автоматический review artifact

`review_artifact: none` — ревьюер отдельного артефакта не создавал. Настоящий файл
является записью его результата, сделанной после ревью, а не выводом самого ревьюера;
именно поэтому он не добавляет ничего сверх перечисленного выше.

## Изоляция ревью

- review выполнен по committed snapshot `f774595`;
- незакоммиченные изменения Gate 3.2-C не использовались как source of truth;
- файлы не изменялись;
- commit/push не выполнялись;
- worktree fingerprint до и после ревью одинаков:
  `de900ae2ac160bf8984beff28ceee739f01bcc0c7319fb7b379363e112bc7b56`.
