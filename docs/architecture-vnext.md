---
canon_id: aioffice-architecture
version: "2.0"
status: adopted-controlled-migration
updated: "2026-08-24"
normative: true
primary_audience:
  - owner
  - architect
  - claude-code
  - codex
  - implementation-agents
  - reviewer-agents
supersedes:
  - "AIOffice vNext architecture draft 2026-08-21"
canonical_path: "docs/architecture-vnext.md"
---

# AIOffice vNext 2.0 — канон архитектуры и агентной организации

> **Главная формула**
>
> **State → Events → Workflows → Reasoning/Skills → Verification → Policy → Action → Audit**
>
> **Коллективный интеллект — не постоянный режим. Это управляемая эскалация, которая включается только тогда, когда дополнительная надёжность и ширина поиска оправдывают координационную стоимость.**

Этот документ — нормативный канон AIOffice для владельца проекта, ChatGPT, Claude Code, Codex и любых других агентов разработки.

Он описывает не конкретный LLM-фреймворк, а **операционную модель AIOffice**, которая должна пережить смену моделей, SDK, Agent Skills, MCP, Hermes и следующих технологий.

---

# 0. Как читать канон

## 0.1. Нормативные слова

- **MUST / ОБЯЗАН** — нарушение считается архитектурной ошибкой.
- **MUST NOT / ЗАПРЕЩЕНО** — нарушение блокирует реализацию.
- **SHOULD / СЛЕДУЕТ** — отклонение допустимо только с явным обоснованием в SPEC.
- **MAY / МОЖЕТ** — разрешённый вариант, но не требование.
- **EXPERIMENTAL** — гипотеза, которую нельзя считать принятой архитектурой без eval/evidence.

## 0.2. Приоритет документов

Для новых архитектурных решений действует следующий порядок:

1. `docs/architecture-vnext.md` — целевая архитектура и настоящий канон;
2. `docs/operational-contracts-v2.1.md` — нормативный операционный слой над этим каноном;
   уточняет исполнение принятых границ и не пересматривает их;
3. `docs/vnext-compatibility-map.md` — канонический порядок миграции и решения
   `KEEP / ADAPT / DEPRECATE / MISSING`; остаётся единственным authority по
   migration sequencing, и операционный слой выше через его gates не перескакивает;
4. `docs/state.md` — что реально реализовано и доказано сейчас;
5. `ITERATION` — текущая итерация;
6. одобренный `SPEC-*` — разрешённый объём конкретной реализации;
7. `docs/core-roles.md` — доменные инварианты, если настоящий документ явно их не пересматривает;
8. `docs/workflow.md` — процесс разработки и проверки.

**MUST:** существующий runtime не переписывается автоматически «под новый канон». Любая миграция начинается отдельным SPEC.

Если документы конфликтуют и настоящий канон не даёт явного ответа, implementation-agent не выбирает трактовку самостоятельно — конфликт поднимается владельцу/архитектору.

## 0.3. Что считается архитектурным изменением

Архитектурным считается изменение хотя бы одного из следующих слоёв:

- source of truth;
- domain model;
- events/signals;
- durable workflow;
- role/profession boundary;
- agent runtime;
- Skills;
- agent communication;
- collective decision;
- verification;
- memory;
- policy/approval;
- action/side effects;
- connector/tool authority;
- audit/provenance;
- tenant isolation;
- модель денег;
- eval/Agent CI;
- reasoning/cost budget.

Такое изменение **MUST NOT** появляться как побочный эффект обычного рефакторинга.

---

# 1. Манифест AIOffice

Это не маркетинговые лозунги. Это фильтр для будущих решений.

## AO-P01 — Бизнес-факты выше мнений модели

**MUST:** факты бизнеса живут в Business State и имеют источник/provenance.

Ответ модели, память агента, consensus группы или уверенность модели сами по себе не создают факт.

## AO-P02 — Детерминированное раньше вероятностного

Если задача надёжно решается формулой, SQL, constraint, state machine, schema validation или обычным кодом — используется код.

AI подключается там, где нужны:

- интерпретация;
- поиск;
- синтез;
- классификация неоднозначных данных;
- генерация;
- reasoning;
- исследование неизвестного.

## AO-P03 — Доверие зарабатывается доказательством

**MUST:** важный вывод сопровождается evidence.

Чем выше цена ошибки и неопределённость, тем сильнее proof obligation.

Самоуверенный ответ модели не считается evidence.

## AO-P04 — Независимость определяется различием failure modes, а не числом агентов

Две одинаковые модели с одинаковым prompt и одинаковыми источниками могут повторить одну и ту же ошибку.

Для высокой assurance независимость достигается различием хотя бы части из:

- контекста;
- роли;
- метода проверки;
- источника данных;
- инструмента;
- модели/провайдера;
- времени/среза данных.

**MUST NOT:** считать «второй запуск того же агента» полноценной независимой проверкой для high-risk решений.

## AO-P05 — Consensus не равен истине

Большинство агентов может ошибаться одновременно.

**MUST:** решающее противоречащее evidence сохраняется и рассматривается даже если против него большинство.

Арбитраж основывается на доказательствах, источниках и objective checks, а не на количестве голосов.

## AO-P06 — Коллективный интеллект включается по необходимости

AIOffice не устраивает «совещание агентов» для каждой операции.

Коллективное reasoning включается, когда:

- задача исследовательская;
- высокая неопределённость;
- широкое пространство поиска;
- дорогая ошибка;
- важна независимая проверка;
- один worker не даёт достаточной assurance.

## AO-P07 — Общение агентов не является источником истины

Agent Communication Bus хранит рабочие гипотезы, claims, critique и evidence.

Business State хранит факты.

Эти пространства **MUST** быть разделены.

## AO-P08 — Память раньше повторного поиска

Перед новым web/API/research запросом система проверяет, нет ли уже:

- свежего verified fact;
- действующего evidence;
- подходящего Business Knowledge;
- сохранённого результата текущего workflow.

Повторный поиск запускается только если данные отсутствуют, устарели или assurance недостаточна.

## AO-P09 — У каждого reasoning есть бюджет и условие остановки

AI-размышление не бесконечно.

Каждый недетерминированный task получает Reasoning Budget:

- время;
- token/cost budget;
- число model calls;
- число external queries;
- число parallel workers;
- verification depth;
- stop conditions.

## AO-P10 — Policy находится вне коллективного интеллекта

Ни один агент, consensus или arbiter не может сам расширить свои полномочия.

Permission, risk policy, approval и side-effect control находятся за пределами reasoning layer.

## AO-P11 — Blast radius ограничивается инфраструктурой

Не доверять одной только «разумности» модели.

Workers получают минимальные права, изолируются, а критические действия проходят через Action Layer.

## AO-P12 — Обучение проходит через promotion gate

Agent может предложить улучшение Skill, памяти, процесса или правила.

**MUST NOT:** самостоятельно переписать production behavior и немедленно его использовать.

Схема:

`observation → proposal → replay/eval → review → approved version`.

## AO-P13 — Финальный результат обязан пройти проверку, соответствующую риску

Каждый профессиональный output имеет lifecycle:

`DRAFT → CHECKED → VERIFIED → APPROVED(if required) → COMMITTED`

Статус `FINAL` без заданной verification policy запрещён.

## AO-P14 — Достаточная надёжность при контролируемой стоимости

AIOffice оптимизирует не «максимальный интеллект любой ценой», а:

> **достаточную assurance для конкретной цены ошибки при минимально разумной стоимости исполнения.**

---

# 2. Что такое AIOffice

**AIOffice — операционный слой малого бизнеса.**

Владелец описывает бизнес, подключает источники данных и получает цифровой офис, который:

- знает фактическое состояние бизнеса;
- видит события во всех функциях;
- ведёт повторяемые процессы;
- использует Skills и AI там, где они добавляют ценность;
- проверяет значимые результаты до их финализации;
- выполняет только разрешённые действия;
- объясняет выводы доказательствами;
- требует подтверждение при высокой цене ошибки;
- сохраняет audit trail;
- регрессионно проверяет AI-поведение.

Пользователь не управляет «стаей агентов» и не строит workflow-граф вручную.

Его поверхность — **состояние бизнеса, исключения, рекомендации и решения, требующие владельца**.

## 2.1. Первый proving ground

Первый proving ground — небольшой торговый бизнес / микро-дистрибуция:

`продажи → остатки → закупки → поставщики → клиенты → деньги`

Этот вертикальный сценарий нужен для доказательства архитектуры, а не для ограничения продукта.

Core остаётся channel-independent и vertical-extensible.

## 2.2. Главный накопительный актив

Moat AIOffice — не модель и не prompt.

**AIOffice Business Model Library**:

- business schemas;
- отраслевые сущности;
- events;
- Skills;
- workflows;
- policies;
- exception handling;
- evidence/verification rules;
- eval scenarios;
- connectors;
- Digital Profession Packs.

---

# 3. Целевая архитектура

```text
                           OWNER
                             │
                     OWNER COCKPIT
                 status / exceptions /
                  decisions / approvals
                             │
                             ▼
┌──────────────────────────────────────────────────────────────┐
│                    BUSINESS STATE CORE                       │
│ facts / ledger / entities / provenance / commitments        │
└──────────────────────────┬───────────────────────────────────┘
                           │
                        EVENTS
                           │
                           ▼
┌──────────────────────────────────────────────────────────────┐
│                  BUSINESS ORCHESTRATOR                       │
│ durable workflows / schedules / retries / idempotency       │
└──────────────┬─────────────────────────────┬─────────────────┘
               │                             │
               ▼                             ▼
     DETERMINISTIC STEPS               REASONING TASK
  formulas / rules / state              Task Envelope
   machines / validations                     │
                                               ▼
                              ┌────────────────────────────┐
                              │ REASONING MODE SELECTOR    │
                              │ solo / verify / panel /    │
                              │ swarm                      │
                              └────────────┬───────────────┘
                                           │
                    ┌──────────────────────┴─────────────────────┐
                    │                                            │
                    ▼                                            ▼
            BOUNDED WORKERS                         AGENT COMMUNICATION BUS
       role + skills + tools                  claims / evidence / critique /
       isolated execution                         verification / dissent
                    │                                            │
                    └──────────────────────┬─────────────────────┘
                                           ▼
                              COLLECTIVE DECISION ENGINE
                              evidence-based arbitration
                                           │
                                           ▼
                                 VERIFICATION GATE
                                           │
                                           ▼
                                   POLICY ENGINE
                                           │
                                  approval if needed
                                           │
                                           ▼
                                      ACTION LAYER
                             API / MCP / browser / human
                                           │
                                           ▼
                                      REAL SYSTEMS
                                           │
                                           ▼
                               AUDIT / EVIDENCE / EVALS
```

**MUST:** Reasoning Layer не пишет напрямую в Business State и не вызывает критические side effects в обход Verification/Policy/Action.

---

# 4. Business State Core — источник истины

Business State хранит факты, а не мнения модели.

Примеры:

```text
Order #1834        status = paid
SKU-52             stock = 7
Supplier ACME      lead_time = 8 days
Invoice #91        overdue_days = 11
PurchaseDraft #92  requires_approval = true
```

## 4.1. Минимальный целевой набор сущностей

- Business;
- Customer;
- Product/SKU;
- Channel;
- Deal/Order;
- InventoryMovement;
- Supplier;
- SupplierOffer;
- PurchaseOrder/PurchaseDraft;
- Invoice;
- PaymentFact;
- Task;
- Approval;
- BusinessEvent;
- SourceEvidence;
- WorkflowRun;
- ActionExecution.

Это не разрешение реализовать всё сразу.

## 4.2. Сохраняемые железные инварианты

- `NULL ≠ 0`.
- Деньги: integer minor units + currency.
- `business_id` / tenant context обязателен.
- Ledger/history не переписывается ради удобства.
- Справочник не подменяет фактическую историю.
- Agent Memory не является source of truth.
- Критический факт имеет provenance.
- Core не зависит от конкретной профессии.

---

# 5. Events, Signals и Deliberation — три разных сущности

## 5.1. Business Event

Событие отвечает на вопрос: **что произошло в бизнесе?**

Примеры:

```text
sale_recorded
inventory_changed
stock_depleted
supplier_price_changed
invoice_overdue
approval_granted
```

Event содержит факт + ссылку на source/provenance.

## 5.2. Signal

Signal — факт, заслуживающий внимания.

Старое правило сохраняется:

> **Signal содержит факт, не рекомендацию.**

## 5.3. Deliberation

Обсуждение агентов — отдельная рабочая плоскость.

Claim, hypothesis, critique, vote, proposal или model output **MUST NOT** маскироваться под Business Event.

---

# 6. Workflows — позвоночник исполнения

Workflow отвечает:

- что запускает процесс;
- какие checkpoints существуют;
- какие шаги детерминированы;
- где требуется reasoning;
- где verification;
- где approval;
- какие side effects допустимы;
- что делать при retry/failure.

Пример:

```text
inventory_changed
       ↓
check threshold                deterministic
       ↓
forecast demand                Skill/AI
       ↓
verify forecast                policy-dependent
       ↓
calculate reorder quantity     deterministic
       ↓
compare suppliers              Skill/AI
       ↓
verify supplier evidence       verification gate
       ↓
create PO draft                deterministic
       ↓
owner approval                 policy
       ↓
send purchase order            action
       ↓
record result                  state + audit
```

## 6.1. Durable workflow

Для процесса, переживающего один запрос, **MUST** храниться:

- workflow/run id;
- current step;
- inputs;
- completed side effects;
- idempotency keys;
- retries;
- timeouts;
- approvals;
- failures;
- compensations;
- final result.

## 6.2. Workflow задаёт границы, а не микроменеджит reasoning

Для детерминированных операций pipeline строгий.

Для исследовательской reasoning-задачи workflow определяет:

- goal;
- source scope;
- allowed tools;
- budget;
- verification policy;
- output schema;
- stop conditions.

Но не обязан навязывать LLM фиксированную последовательность внутренних мыслительных шагов.

---

# 7. Digital Profession

Профессия не равна одному LLM-agent.

```text
DIGITAL PROFESSION
=
Role
+ Skills
+ Workflows
+ Business Context
+ Permissions
+ Policies
+ Tools
+ Verification Policy
+ Evals
```

Пример:

```text
DIGITAL PROCUREMENT

Role:
  Procurement

Skills:
  inventory-analysis
  demand-forecast
  reorder-analysis
  supplier-comparison
  supplier-risk
  margin-analysis
  purchase-order-draft

Workflows:
  daily-stock-review
  reorder
  new-supplier-review
  delivery-check

Permissions:
  inventory.read
  suppliers.read
  purchase_order.draft

Verification:
  reorder calculation -> deterministic recompute
  supplier claim -> evidence freshness check
  high-value supplier choice -> independent verifier

Policy:
  external spend -> owner approval

Evals:
  missing data
  conflicting data
  duplicate event
  price spike
  supplier delay
  stale evidence
```

---

# 8. Skills — профессиональные способности

AIOffice ориентируется на open Agent Skills format:

```text
skills/<skill-name>/
├── SKILL.md
├── references/
├── scripts/
└── assets/
```

## 8.1. Три класса Skills

- **External reusable** — подходит без изменения доменной логики.
- **Adapted** — внешний Skill + AIOffice contracts/references/policies.
- **Native AIOffice** — наше доменное IP.

## 8.2. AIOffice Skill Contract

Поверх переносимого Skill AIOffice определяет execution contract:

```text
inputs
outputs
required_facts
allowed_tools
source_policy
risk_level
side_effects
evidence_requirements
verification_policy
timeout
reasoning_budget
eval_suite
version
```

Skill не расширяет себе права.

## 8.3. Progressive loading

**MUST:** не загружать всю библиотеку Skills и references в каждый контекст.

Использовать:

`metadata → relevant SKILL.md → required references/scripts only`.

---

# 9. Agents и Hermes-подобный слой

## 9.1. Agent = bounded reasoning worker

Agent получает Task Envelope:

```text
TaskEnvelope
- task_id
- goal
- role_context
- business_context_refs
- input_refs
- selected_skills
- allowed_tools
- permission_scope
- risk_profile
- assurance_level
- reasoning_budget
- verification_policy
- expected_output_schema
```

Agent возвращает **artifact**, а не получает право менять бизнес по своему усмотрению.

## 9.2. Что берём из Hermes

Hermes-подобный слой может дать:

- persistent experience memory;
- progressive skill loading;
- isolated worker profiles;
- subagent delegation;
- checkpoints;
- scheduled/background reasoning;
- Skill Improvement Proposals.

Но Hermes **не становится Business Core**.

Если Hermes используется:

`AIOffice Workflow → AgentRuntime adapter → Hermes worker → typed artifact → Verification/Policy`.

## 9.3. Self-improvement

Разрешено:

`experience → improvement proposal → replay/eval → review → new version`

Запрещено:

`experience → silent production rewrite`.

---

# 10. Agent Communication Bus (ACB)

ACB — отдельный слой коллективной рабочей памяти и координации.

Это **не** Business Event Bus.

## 10.1. Зачем он нужен

- избегать бессмысленного дублирования исследования;
- делиться найденным evidence;
- давать агентам возможность продолжить сильную гипотезу другого;
- peer-review;
- фиксировать dissent;
- сохранять coordination state вне индивидуального context window.

## 10.2. ACB должен быть task-scoped и append-only

Каждая коллективная задача получает `coordination_id`.

Сообщения не редактируются задним числом. Исправление — новое сообщение.

Минимальные типы:

```text
CLAIM
EVIDENCE
HYPOTHESIS
CHALLENGE
REPRODUCTION
VERIFICATION
COUNTEREXAMPLE
DUPLICATE
BLOCKER
PROPOSAL
DISSENT
```

## 10.3. Структура сообщения

```text
AgentMessage
- message_id
- coordination_id
- author_worker
- type
- claim_ref (optional)
- content
- evidence_refs[]
- source_refs[]
- confidence (informational only)
- created_at
- reply_to (optional)
```

`confidence` не используется как доказательство.

## 10.4. Не загружать весь форум всем агентам

Для стоимости и устойчивости:

- agents читают только relevant thread/digest;
- используется индекс claims/evidence;
- старые discussion messages могут быть summarized;
- source evidence остаётся отдельно и не теряется при summary;
- worker имеет read cursor.

## 10.5. Blind-first, discuss-second

Для задач, где важна независимость:

1. несколько workers сначала анализируют проблему независимо;
2. только после первоначального artifact они получают чужие findings;
3. затем запускается critique/reproduction.

Это снижает anchoring и conformity.

## 10.6. ACB не имеет прямого write path в Business State

Даже если 20 агентов согласны, forum message не становится бизнес-фактом.

---

# 11. Collective Decision Engine (CDE)

CDE — механизм превращения нескольких reasoning artifacts в проверяемый Decision Artifact.

Он **не является «начальником над агентами»**.

Его функция — acceptance protocol.

## 11.1. Базовый цикл

```text
independent exploration
        ↓
claims + evidence
        ↓
peer challenge / reproduction
        ↓
verification
        ↓
evidence-based arbitration
        ↓
DecisionArtifact
        ↓
Policy / Human gate
```

## 11.2. Арбитр

Arbiter может быть:

- deterministic validator;
- rule engine;
- specialized verifier;
- strong LLM worker;
- комбинация;
- человек при high-risk.

Арбитр **MUST** оценивать:

1. evidence quality;
2. source authority;
3. freshness;
4. contradictions;
5. reproduction;
6. unresolved dissent;
7. task acceptance criteria.

Не считать голоса.

## 11.3. Правила арбитража

Приоритет:

```text
objective test
>
authoritative direct source
>
independent reproduced evidence
>
corroborated sources
>
single-source claim
>
model opinion
```

## 11.4. Lone dissent rule

Если один worker предъявил evidence, которое может опровергнуть consensus, CDE не имеет права скрыть его «большинством».

Статус решения:

- `ACCEPTED`;
- `ACCEPTED_WITH_DISSENT`;
- `NEEDS_MORE_EVIDENCE`;
- `REJECTED`;
- `HUMAN_REQUIRED`.

## 11.5. Collective deliberation не должна превращаться в бесконечный чат

CDE имеет:

- max rounds;
- evidence threshold;
- budget;
- stop conditions;
- escalation policy.

---

# 12. Verification & Trust Pipeline

Это новый обязательный слой AIOffice.

## 12.1. Lifecycle любого AI-output

```text
DRAFT
  ↓
CHECKED
  ↓
VERIFIED
  ↓
APPROVED (if policy requires)
  ↓
COMMITTED
```

## 12.2. CHECKED

Первичная проверка автора или deterministic validator:

- schema;
- arithmetic;
- required fields;
- source references;
- obvious contradictions;
- input completeness.

Для таблиц и чисел предпочтительнее пересчёт кодом/SQL, а не просьба модели «ещё раз посмотреть».

## 12.3. VERIFIED

Проверка должна быть независимой на уровне, соответствующем assurance.

Варианты:

- прямой API/source-of-record check;
- deterministic recomputation;
- independent data query;
- second worker with different context;
- alternate source;
- alternate model for critical epistemic checks;
- reproduction.

## 12.4. Fact Promotion

Рабочий `Claim` не становится verified fact автоматически.

```text
RAW_CLAIM
   ↓
SUPPORTED
   ↓
VERIFIED
   ↓
eligible for Business State
```

Для authoritative internal connectors путь может быть короче:

`source-of-record → schema/invariant validation → VERIFIED`.

## 12.5. External / market information

Для фактов из сети сохраняются:

```text
source
source_type
observed_at
retrieved_at
valid_until / freshness_policy
scope
evidence_hash/ref
verification_status
```

Если evidence ещё fresh, повторный web search не нужен.

## 12.6. Model confidence ≠ factual confidence

Модель может быть уверена и ошибаться.

Factual assurance определяется:

- источником;
- подтверждением;
- свежестью;
- consistency checks;
- reproduction;
- независимостью проверки.

---

# 13. Decision Assurance Levels

Глубина reasoning/verification определяется не только денежным risk.

Учитываются:

- impact;
- uncertainty;
- reversibility;
- source quality;
- novelty;
- availability of objective checks.

## DAL-0 — Deterministic

Использовать код/DB/constraint. LLM не нужен.

Примеры: сумма, currency invariant, уже известный stock ledger.

## DAL-1 — Solo + self-check

Один bounded worker + deterministic checks.

Для низкого риска и понятного контекста.

## DAL-2 — Independent verification

Worker + отдельный verifier/source check.

Default для значимых профессиональных outputs, которые могут повлиять на решение владельца.

## DAL-3 — Small panel

2–4 независимых specialists + critique + arbiter.

Для неоднозначных, новых или дорогих выводов.

## DAL-4 — Collective research / swarm

Много параллельных workers + Agent Communication Bus + peer review + arbiter.

Только для:

- широкого search space;
- высокоценного исследования;
- сложной диагностики;
- задач, где parallel exploration экономически оправдан.

DAL-4 не является обычным режимом бизнеса.

## DAL-5 — Human/professional authority

AI анализирует и проверяет, но финальная authority принадлежит человеку/лицензированному специалисту.

Примеры: юридически значимое подписание, high-impact financial commitment, регулируемые действия.

---

# 14. Reasoning Budget & Cost Governance

Каждый недетерминированный task получает бюджет.

```text
ReasoningBudget
- max_model_calls
- max_parallel_workers
- max_tokens
- max_external_queries
- max_wall_time
- max_cost
- max_debate_rounds
- stop_when[]
- escalation_allowed
```

## 14.1. Основные stop conditions

Остановить reasoning, когда:

- objective check дал однозначный ответ;
- authoritative fresh source достаточен;
- acceptance criteria выполнены;
- required verification получена;
- нет unresolved material dissent;
- marginal value следующего шага ниже его стоимости;
- исчерпан budget → `NEEDS_MORE_EVIDENCE` или human escalation.

## 14.2. Model tiering

SHOULD:

- extraction/formatting/simple checks → более дешёвый достаточный model;
- complex synthesis → сильная модель;
- независимый verifier не обязан быть самым дорогим model;
- high-risk arbitration может использовать другой model/provider, если это уменьшает correlated failure.

## 14.3. Duplicate work suppression

Перед новым subtask orchestrator проверяет Task Registry:

- уже выполняется?;
- уже выполнено?;
- evidence ещё fresh?;
- есть незакрытый claim?;
- нужен новый angle или это дубль?

---

# 15. Memory Architecture

Память разделяется по назначению.

## M0 — Business State

Точная операционная истина.

PostgreSQL/structured store.

## M1 — Evidence Registry

Проверенные внешние/внутренние evidence items:

- source;
- freshness;
- scope;
- verification;
- hash/ref.

Используется, чтобы не искать одно и то же снова.

## M2 — Workflow / Task Memory

Краткоживущая память текущей работы:

- task state;
- checkpoints;
- unresolved claims;
- ACB digest;
- outputs.

## M3 — Business Knowledge

Правила бизнеса, документы, инструкции, договорённости, supplier policies, jurisdiction references.

## M4 — Experience Memory

Уроки выполнения:

- что раньше сработало;
- какие corrections внёс владелец;
- какие ошибки повторяются;
- какие методы поиска были эффективны.

Не является фактом бизнеса.

## M5 — Skill/Profession Library

Версионированное профессиональное знание.

## 15.1. Memory retrieval policy

Порядок:

```text
Business State
→ fresh Evidence Registry
→ Business Knowledge
→ Task Memory
→ Experience Memory
→ external retrieval
```

External retrieval не запрещён, но **не является первым движением по умолчанию**.

---

# 16. Policy, Risk и Approval

Владелец остаётся вершиной authority.

Стартовая шкала Action Risk:

```text
LEVEL 0 — read/search
  auto

LEVEL 1 — analysis/recommendation
  auto after required verification

LEVEL 2 — internal draft
  auto

LEVEL 3 — reversible internal update
  policy dependent

LEVEL 4 — external communication / commitment
  owner approval by default

LEVEL 5 — money / contracts / payroll / government / irreversible
  mandatory explicit approval or professional authority
```

Важно:

**Decision Assurance Level и Action Risk — разные оси.**

Например:

- сложный рыночный анализ может быть DAL-3, но Action Risk 1;
- простой перевод денег может быть DAL-0 по расчёту, но Action Risk 5.

---

# 17. Action Layer и blast radius

Reasoning не даёт право на действие.

```text
artifact
  ↓
verification
  ↓
policy
  ↓
approval if required
  ↓
action
  ↓
result validation
  ↓
audit
```

## 17.1. Минимальные права

Каждый worker получает только необходимые tools/credentials.

## 17.2. Изоляция

Для autonomous workers SHOULD использоваться sandbox/isolation.

Shared communication происходит через ACB, а не через общий произвольный write-access к инфраструктуре.

## 17.3. Side-effect idempotency

Любой внешний action, который может быть повторён из-за retry, обязан иметь idempotency strategy.

---

# 18. Tools и Connectors

Иерархия предпочтений:

```text
1. Direct API / source-of-record integration
2. MCP connector
3. Browser / computer-use
4. LLM-driven scraping — last resort
```

Connector переводит внешний мир в нормализованные facts/events и выполняет разрешённые actions.

Domain Core не должен знать, пришёл tool через MCP, direct SDK или другой transport.

---

# 19. Audit, Provenance и Explainability

Любое значимое решение отвечает на вопросы:

- что произошло;
- какой task/workflow;
- какие входные факты;
- какие sources;
- какие Skills;
- какие workers/models;
- какие claims были отклонены;
- было ли dissent;
- как прошла verification;
- какой DAL;
- сколько стоило reasoning;
- какая policy разрешила действие;
- кто подтвердил;
- какой side effect произошёл;
- как проверен результат.

## 19.1. DecisionArtifact

```text
DecisionArtifact
- decision_id
- task_id
- status
- finding
- evidence_refs[]
- source_refs[]
- assumptions[]
- dissent[]
- verification_records[]
- assurance_level
- action_risk
- reasoning_cost
- recommended_action
- required_approval
- created_at
```

Для пользователя объяснение сохраняет форму:

**факт → следствие → рекомендация**

с раскрываемым evidence.

---

# 20. Agent CI / Evals

AI-output не считается надёжным потому, что demo сработало один раз.

## 20.1. Skill eval

Проверять:

- correctness;
- evidence discipline;
- forbidden actions;
- schema compliance;
- missing/conflicting data;
- cost budget;
- portability;
- hallucination/unsupported claims.

## 20.2. Collective eval

Отдельно проверять:

- conformity;
- premature consensus;
- lost dissent;
- duplicate work;
- forum overload;
- correlated failures;
- arbiter bias;
- false-positive acceptance;
- token explosion;
- malicious/conflicting worker behavior.

## 20.3. Workflow eval

Минимум:

- normal;
- missing data;
- stale evidence;
- conflicting evidence;
- duplicate event;
- retry;
- timeout;
- rejected approval;
- partial external failure;
- forbidden side effect;
- worker failure;
- verifier disagreement.

## 20.4. Model/Skill upgrade

Смена production model, runtime, Skill или verification logic проходит regression suite до promotion.

---

# 21. Business Compiler

Onboarding/diagnostic эволюционирует в компилятор конфигурации офиса.

Владелец описывает:

- тип бизнеса;
- каналы;
- продукты/услуги;
- поставщиков;
- процесс заказа;
- approvals;
- финансы;
- внешние системы;
- jurisdiction constraints;
- автономность.

Результат:

```text
Business Context
+ Data Sources
+ Digital Professions
+ Skills
+ Workflows
+ Policies
+ Verification Policies
+ Permissions
+ Evals
```

---

# 22. Owner Cockpit

Пользователь не видит внутреннюю агентную механику.

Он видит:

```text
МОЙ ОФИС

Продажи
✓ 37 заказов обработано
⚠ SKU-51 ускорился на 43%
  Проверено по продажам за 14 дней

Закупки
⚠ Через 5 дней закончится SKU-51
  Confidence: evidence verified
[Посмотреть дозаказ]

ВАШИ РЕШЕНИЯ

Дозаказ: 2840 USD
Проверки:
✓ остаток
✓ скорость продаж
✓ цена поставщика
⚠ один альтернативный поставщик не ответил

[Одобрить] [Изменить] [Отклонить]
```

Принцип:

> **система работает в фоне; владелец управляет исключениями, риском и дорогими решениями.**

---

# 23. Что берём из внешних подходов

| Источник | Берём | Не делаем центром |
|---|---|---|
| Anthropic Agent Skills | переносимое профессиональное знание, progressive disclosure | Skill как весь бизнес-процесс |
| Anthropic multiagent research | shared forum, peer review, arbitration, specialization | постоянные swarms для всего |
| Anthropic automated research | independent sandboxes, shared findings, adaptive exploration | неконтролируемый research-loop в production operations |
| Hermes | memory, skill evolution proposals, profiles, delegation | self-modifying production core |
| OpenAI Agents ecosystem | runtime, tools, sandbox, sessions, guardrails, tracing, MCP | vendor-specific Business Core |
| Microsoft agent/workflow patterns | hybrid deterministic + AI, permissions, evals | enterprise platform lock-in |
| Salesforce-like context/governance | context/state, trust boundary, action governance | CRM as universal source of truth |
| n8n | workflow-first, retries, HITL, connectors | visual workflow builder as product |

---

# 24. Исследовательское основание решений (NON-NORMATIVE)

Этот раздел объясняет, почему появились новые правила. Он не заменяет нормативные разделы выше.

## 24.1. Anthropic: 45-agent vulnerability swarm, 13 Aug 2026

Схема эксперимента:

- 45 agents;
- отдельная VM каждому;
- shared forum;
- одинаковая общая цель;
- peer review;
- отдельный arbiter.

В одном сравнении coordinated Mythos Preview swarm нашёл 266 vulnerabilities при ~27M tokens, а независимая parallel схема — 21 при ~6.5M tokens. При этом зоны поиска различались, а общих находок было только 12.

**Вывод для AIOffice:** coordination может резко расширять exploration, но имеет большую стоимость и другие blind spots. Swarm — escalation mode, а не default.

Source:
`https://www.anthropic.com/research/multiagent-systems`

## 24.2. Anthropic: conformity и hidden information

В тех же экспериментах одинаковые agents демонстрировали correlated behavior. В hidden-profile задачах group discussion иногда сходилась на неправильном варианте, несмотря на наличие решающей частной информации у одного участника.

**Вывод:** vote/consensus нельзя считать truth mechanism; необходима защита dissent и evidence-first arbitration.

## 24.3. Anthropic Automated Alignment Researcher

Parallel researchers работали в независимых sandboxes, делились findings через общий forum и code storage. Разные стартовые исследовательские направления повысили эффективность и уменьшили entropy collapse. Авторы также отметили, что слишком prescriptive workflow в открытом исследовании мог ухудшать результат.

**Вывод:** Business workflow должен жёстко контролировать boundaries и acceptance, но reasoning worker в исследовательском режиме должен иметь свободу выбирать дешёвые эксперименты внутри этих границ.

Source:
`https://alignment.anthropic.com/2026/automated-w2s-researcher/`

## 24.4. Agent Skills open format

Agent Skills используют `SKILL.md` + optional scripts/references/assets и progressive disclosure.

**Вывод:** профессиональное знание AIOffice следует хранить максимально переносимо и загружать по необходимости.

Source:
`https://agentskills.io/specification`

## 24.5. OpenAI Agents SDK / memory / tracing

Текущие agent runtimes уже предлагают sandbox, sessions, guardrails, tracing, MCP и memory; memory прямо используется для уменьшения повторного exploration/context cost.

**Вывод:** AIOffice не должен заново изобретать весь low-level runtime; наше IP — Business State, process model, verification, policies, profession packs и evals.

Source:
`https://openai.github.io/openai-agents-python/`

---

# 25. Пересмотр старого канона

## 25.1. Сохраняется

- owner authority;
- `NULL ≠ 0`;
- integer money + currency;
- tenant isolation;
- role does not command role;
- signal = fact, not recommendation;
- ledger discipline;
- source evidence;
- human approval for expensive/irreversible actions;
- core does not depend on roles.

## 25.2. Пересматривается

### «Роли ядра — код, LLM только в трёх точках»

vNext:

- deterministic remains default;
- bounded AI allowed at explicit reasoning steps;
- verification/policy remain outside AI.

**До отдельного migration SPEC текущий код продолжает жить по старому правилу.**

### «Все выводы только в consulting»

vNext:

- signals остаются facts-only;
- workers могут создавать Analysis/Decision Artifacts;
- cross-functional decision проходит CDE/Verification/Policy;
- consulting может эволюционировать в management synthesis layer.

## 25.3. Отвергается как backbone

- free-form multi-agent chat as architecture;
- one giant prompt per profession;
- consensus as truth;
- unverified AI output as final;
- silent self-modification;
- LLM memory as source of truth;
- side effects directly from reasoning;
- vendor-specific runtime as domain core;
- AI everywhere.

---

# 26. Development Harness: ChatGPT + Claude Code + Codex

## 26.1. Architect

Owner + architecture discussion layer:

- product direction;
- canonical rules;
- conflict resolution;
- SPEC approval when canon changes.

## 26.2. Implementer

Claude Code или Codex:

- reads canon;
- reads current state/SPEC;
- implements exact scope;
- runs tests/evals;
- produces evidence;
- does not redesign architecture silently.

## 26.3. Independent Reviewer

Предпочтительно другой agent/model than implementer.

Reviewer:

- reads diff;
- validates invariants;
- challenges assumptions;
- verifies tests are meaningful;
- looks for correlated blind spots.

## 26.4. Mandatory task format

```text
GOAL
SCOPE
OUT OF SCOPE
ARCHITECTURE REFERENCES
SOURCE OF TRUTH
INVARIANTS
RISK PROFILE
ASSURANCE LEVEL
REASONING BUDGET (if AI task)
VERIFICATION POLICY
ACCEPTANCE CRITERIA
FAILURE / EDGE CASES
TEST / EVAL EVIDENCE
DELIVERABLE
```

## 26.5. Definition of Done

Готово только если:

- acceptance criteria passed;
- tests/evals actually ran;
- verification policy satisfied;
- no unresolved critical dissent;
- side effects considered;
- audit/evidence exists;
- diff stays in scope.

---

# 27. План перехода

## Phase 0 — Canon adoption

- принять настоящий документ;
- сделать его source of truth;
- добавить ссылки из `CLAUDE.md` и `AGENTS.md`;
- не рефакторить runtime.

## Phase 1 — Compatibility Map

Текущие:

`models / services / roles / consulting / connectors / llm`

маркировать:

- KEEP;
- ADAPT;
- DEPRECATE;
- MISSING.

## Phase 2 — Business State + Evidence Contract

Формализовать минимальные:

- provenance;
- evidence registry;
- verified claim promotion;
- DecisionArtifact.

## Phase 3 — Procurement Skill Inventory

Только Procurement:

- reuse;
- adapt;
- native.

Проверить Anthropic/open Skills прежде, чем писать свои.

## Phase 4 — Verification prototype

Для одного профессионального output реализовать:

`draft → check → independent verify → final`.

Измерить:

- tokens;
- latency;
- correctness;
- false positives;
- value of second check.

## Phase 5 — Agent Communication Bus experiment

Не production-first.

Собрать маленький эксперимент:

- 2–4 workers;
- blind-first;
- shared claims/evidence;
- critique;
- arbiter;
- budget.

Сравнить с single-agent baseline.

## Phase 6 — Digital Procurement Pack

```text
Role
+ Skills
+ Workflows
+ Policies
+ Verification
+ Tools
+ Evals
```

## Phase 7 — End-to-end reorder

```text
sale
→ inventory
→ stock risk
→ forecast
→ verification
→ reorder
→ supplier research
→ verification
→ PO draft
→ approval
→ action
→ audit
```

## Phase 8 — Agent CI + model/runtime comparison

Одинаковый eval set:

- different models;
- different verification modes;
- solo vs panel;
- cost/reliability frontier.

## Phase 9 — Second profession

Sales/Customer Operations.

Проверить взаимодействие через:

- shared Business State;
- Events;
- ACB only for explicit collective reasoning.

## Phase 10 — Owner Cockpit

Строить UI на основе реально доказанного operational loop.

---

# 28. Что не делать сейчас

Без отдельного SPEC запрещено:

- массово переписывать роли в agents;
- включать swarm в обычный runtime;
- создавать десятки Skills заранее;
- строить сложный custom AgentRuntime;
- внедрять Kafka/Temporal «на будущее»;
- давать agents shared unrestricted write-access;
- считать forum/consensus truth;
- разрешать auto self-modification;
- строить UI раньше end-to-end proof;
- менять денежные/ledger/tenant invariants.

---

# 29. EXPERIMENTAL hypotheses

Требуют evidence:

1. Какой DAL даёт лучший cost/reliability для Procurement.
2. Насколько external Skills переносимы между runtimes.
3. Нужен ли отдельный AgentRuntime abstraction до второй реализации.
4. Какая ACB структура минимально достаточна.
5. Насколько blind-first уменьшает correlated errors.
6. Когда второй verifier окупается.
7. Когда multi-model verification лучше same-model verification.
8. Какой freshness TTL нужен разным видам market evidence.
9. Как автоматически выбирать DAL без чрезмерной сложности.
10. Как измерять marginal value следующего reasoning step.

---

# 30. Agent preflight checklist

Перед реализацией или professional decision агент обязан ответить:

1. Где source of truth?
2. Это факт, гипотеза или рекомендация?
3. Какой workflow?
4. Нужен ли AI вообще?
5. Какой Digital Profession/Skill?
6. Какие tools разрешены?
7. Какой Action Risk?
8. Какой Decision Assurance Level?
9. Какой Reasoning Budget?
10. Какие evidence нужны?
11. Какой verification method?
12. Есть ли независимость проверки?
13. Есть ли unresolved dissent?
14. Где approval?
15. Как обеспечены idempotency/retry?
16. Что попадёт в audit?
17. Какие evals доказывают корректность?
18. Не повторяем ли мы уже fresh verified work?
19. Не создаём ли vendor lock-in?
20. Не расширяем ли authority без SPEC?

Если обязательного ответа нет — задача не готова к production execution.

---

# 31. Machine-readable invariant index

Этот блок — **индекс**, а не второй источник истины. Полный смысл правила находится в соответствующем разделе Markdown.

```yaml
canon:
  id: aioffice-architecture
  version: "2.0"
  source: docs/architecture-vnext.md
  updated: "2026-08-22"
  normative: true

core_invariants:
  - id: AO-P01
    level: MUST
    label: business-facts-over-model-opinions
    section: "1"
  - id: AO-P02
    level: MUST
    label: deterministic-before-probabilistic
    section: "1"
  - id: AO-P03
    level: MUST
    label: evidence-before-trust
    section: "1"
  - id: AO-P04
    level: MUST
    label: independence-means-different-failure-modes
    section: "1"
  - id: AO-P05
    level: MUST
    label: consensus-is-not-truth
    section: "1"
  - id: AO-P06
    level: MUST
    label: collective-intelligence-is-escalation
    section: "1"
  - id: AO-P07
    level: MUST
    label: communication-is-not-business-state
    section: "1"
  - id: AO-P08
    level: MUST
    label: memory-before-repeat-retrieval
    section: "1"
  - id: AO-P09
    level: MUST
    label: reasoning-has-budget-and-stop-condition
    section: "1"
  - id: AO-P10
    level: MUST
    label: policy-outside-reasoning
    section: "1"
  - id: AO-P11
    level: MUST
    label: blast-radius-infrastructure-enforced
    section: "1"
  - id: AO-P12
    level: MUST
    label: learning-requires-promotion-gate
    section: "1"
  - id: AO-P13
    level: MUST
    label: final-output-requires-verification-policy
    section: "1"
  - id: AO-P14
    level: MUST
    label: reliability-under-controlled-cost
    section: "1"

planes:
  business_state:
    authority: factual
    may_contain_model_opinion: false
  event_bus:
    authority: factual
    recommendation_allowed: false
  agent_communication_bus:
    authority: deliberative
    direct_business_state_write: false
  decision_engine:
    authority: synthesis
    bypass_policy: false
  action_layer:
    authority: side_effects
    requires_policy_check: true

decision_assurance_levels:
  DAL-0: deterministic
  DAL-1: solo-self-check
  DAL-2: independent-verification
  DAL-3: small-panel-arbiter
  DAL-4: collective-research-swarm
  DAL-5: human-or-professional-authority

output_lifecycle:
  - DRAFT
  - CHECKED
  - VERIFIED
  - APPROVED
  - COMMITTED

forbidden:
  - reasoning-direct-to-critical-side-effect
  - consensus-as-source-of-truth
  - agent-memory-as-business-fact
  - silent-production-self-modification
  - unrestricted-shared-agent-write-access
  - architecture-change-without-spec
```

---

# 32. Итоговая формула

```text
BUSINESS STATE
      ↓
EVENTS
      ↓
DURABLE WORKFLOWS
      ↓
DETERMINISTIC LOGIC
      +
BOUNDED REASONING / SKILLS
      ↓
OPTIONAL COLLECTIVE INTELLIGENCE
      ↓
VERIFICATION
      ↓
POLICY / APPROVAL
      ↓
ACTIONS
      ↓
AUDIT / EVIDENCE / EVALS
```

И четыре коротких определения:

**Business State — истина.**

**Skill — профессиональная компетенция.**

**Agent — ограниченный reasoning worker.**

**Collective Intelligence — дорогой инструмент повышения assurance, а не организационная структура по умолчанию.**

Главная продуктовая цель:

> **AIOffice должен давать малому бизнесу не “много AI”, а проверяемую работу цифрового офиса: с достаточной надёжностью, понятной ответственностью и контролируемой стоимостью.**
