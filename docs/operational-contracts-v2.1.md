---
contract_set_id: aioffice-operational-contracts
version: "2.1"
status: approved
updated: "2026-08-24"
normative: true
intended_normative: true
parent_canon: "docs/architecture-vnext.md@2.0"
migration_sequence: "docs/vnext-compatibility-map.md"
approval:
  independent_review:
    reviewer: "Codex (independent reviewer)"
    review_date: "2026-08-24"
    reviewed_head: "f7745954279f5eee1a3df1f67911041c07fcc39c"
    verdict: APPROVE
    review_ref: "docs/reviews/operational-contracts-v2.1-review.md"
  owner_approval:
    role: owner
    verdict: APPROVE
    date: "2026-08-24"
---

# AIOffice Operational Contracts v2.1

Короткий исполнимый слой над принятым каноном v2.0. Документ не добавляет новый
продукт, профессию, runtime-компонент или migration phase. Он формализует уже
принятые границы так, чтобы их одинаково читали SPEC, runtime, reviewer и будущий
Canon CI.

Нормативные слова `MUST`, `MUST NOT`, `SHOULD` и `MAY` имеют смысл из
`architecture-vnext.md` §0.1.

# 0. Граница документа

- `architecture-vnext.md` v2.0 остаётся родительским архитектурным source of truth.
- `vnext-compatibility-map.md` остаётся единственным migration-sequencing; v2.1 не
  разрешает перескочить через его gates.
- Иерархия памяти M0–M5 из v2.0 §15 сохраняется без переименования и перенумерации.
- E0–E4 ниже — task-scoped views для исполнения, а не новые tiers памяти.
- Этот milestone не утверждает, что runtime уже реализует контракты. Отсутствующая
  или не запущенная проверка получает `UNPROVEN`, а не `PASS`.

Каждый контракт задаёт typed boundary и инварианты. Конкретная реализация по-прежнему
требует отдельного одобренного SPEC.

# 1. Authority & State Mutation

Business State изменяется только через авторизованную детерминированную границу
домена. Reasoning artifact, ACB message, CDE result и model output не являются
командой на запись.

Минимальный mutation envelope:

```text
StateMutationCommand
- command_id
- business_id / tenant_context
- target
- operation
- fact_inputs[]
- evidence_refs[]
- decision_artifact_ref?
- verification_ref?
- policy_decision_ref?
- approval_ref?
- idempotency_key?
- expected_version?
- actor
- issued_at
```

Для авторитетного source-of-record допустим короткий путь:

`source → schema/invariant validation → provenance → authorized mutation`.

Для reasoning-derived результата обязателен путь:

`artifact → verification → policy → approval if required → authorized mutation`.

Инварианты:

- **AO-A01 — State mutation has one authority boundary.** Business State `MUST`
  изменяться только доменным mutator/transaction boundary, который проверяет tenant,
  schema/invariants, применимую policy и idempotency там, где возможны retry/replay.
- **AO-A02 — Reasoning has no direct state authority.** Reasoning, ACB и CDE
  `MUST NOT` напрямую писать Business State или выполнять side effect.
- **AO-A03 — Authority is explicit and non-transitive.** Доступ к evidence, context,
  tool или чужому artifact `MUST NOT` неявно расширять permission scope.

Severity для AO-A01–A03: `BLOCKER`. Минимальная проверка: dependency/static boundary,
runtime authorization trace и negative test запретного пути.

# 2. Agent Communication

ACB — task-scoped append-only deliberation plane, а не второй Business State.

```text
AgentMessage
- message_id
- coordination_id
- workflow_id?
- task_id
- author_worker
- audience
- type
- claim_ref?
- content
- evidence_refs[]
- source_refs[]
- assumptions[]
- dissent_refs[]
- confidence?
- created_at
- expires_at?
- reply_to?
- provenance
```

`type` — закрытый enum v2.0:

```text
CLAIM | EVIDENCE | HYPOTHESIS | CHALLENGE | REPRODUCTION | VERIFICATION |
COUNTEREXAMPLE | DUPLICATE | BLOCKER | PROPOSAL | DISSENT
```

Инварианты:

- **AO-C01 — Messages carry claims, not authority.** Никакое `AgentMessage`, включая
  сообщение о решении или consensus, само по себе не создаёт business fact,
  permission, approval или side effect.
- **AO-C04 — Deliberation is scoped and append-only.** Сообщение `MUST` принадлежать
  одному `coordination_id`; исправление публикуется новым сообщением, а evidence
  остаётся отдельной адресуемой записью.

Severity: AO-C01 `BLOCKER`, AO-C04 `HIGH`. Проверка: schema/enum validation,
append-only storage test и forbidden-write trace.

# 3. CDE / Evidence Arbitration

CDE — acceptance protocol над artifacts и evidence, не постоянный совет агентов и
не механизм голосования.

```text
DecisionCase
- question
- decision_type
- candidate_options[]
- claims[]
- evidence_refs[]
- contradictions[]
- dissent[]
- assurance_required
- reasoning_budget_remaining
- policy_context

DecisionResult
- selected_option?
- disposition
- supporting_evidence[]
- contradicting_evidence[]
- unresolved_uncertainties[]
- assurance_achieved
- dissent[]
- escalation_required
- rationale
```

`disposition` использует принятые v2.0 состояния:

```text
ACCEPTED | ACCEPTED_WITH_DISSENT | NEEDS_MORE_EVIDENCE | REJECTED |
HUMAN_REQUIRED
```

Инварианты:

- **AO-C02 — Abstention is a valid decision.** Если proof obligation не выполнен,
  CDE `MUST NOT` угадывать или производить consensus. Результат — без выбранной
  опции, со статусом `NEEDS_MORE_EVIDENCE` или `HUMAN_REQUIRED`.
- **AO-C03 — Evidence dominates votes.** Один material deterministic
  counterexample или более авторитетный источник `MUST` иметь возможность отменить
  consensus; dissent сохраняется в результате.

Арбитраж следует приоритету v2.0 §11.3:

```text
objective test > authoritative direct source > independent reproduced evidence >
corroborated sources > single-source claim > model opinion
```

Severity AO-C02–C03: `BLOCKER`. Проверка: arbitration evals с lone dissent,
contradiction и insufficient-evidence cases.

# 4. DAL Selection

DAL выбирает требуемую assurance для результата; Action Risk отдельно определяет
право на действие. Одна ось не заменяет другую.

```text
AssuranceProfile
- impact
- uncertainty
- reversibility
- source_quality
- novelty
- objective_checks_available
- external_side_effect
- financial_exposure
- legal_or_safety_scope
- minimum_dal
- selection_rationale
- selected_before_execution_at
```

Первый selector `MAY` быть rule-based. Он `MUST` сохранять входы и объяснение, а не
выводить DAL из уверенности модели.

Инварианты:

- **AO-V01 — Verification depth is determined before execution.** `minimum_dal` и
  verification policy фиксируются до reasoning; worker `MUST NOT` понизить их после
  получения удобного ответа.
- **AO-V02 — Action Risk and DAL are orthogonal.** Низкая сложность расчёта
  `MUST NOT` снижать approval для дорогого действия; высокий DAL `MUST NOT` сам
  давать permission на side effect.

Во время выполнения DAL может быть только повышен при новом risk, uncertainty или
dissent. Понижение требует нового внешнего policy decision и записанного evidence.

Severity AO-V01–V02: `HIGH`. Проверка: selector table/eval, pre-execution trace и
policy/action separation test.

# 5. Verification Independence

Независимость доказывается различием failure modes, а не количеством запусков.

```text
VerificationPlan
- artifact_ref
- required_dal
- verifier_identity
- method
- context_scope
- source_scope
- tools
- model_or_provider?
- deterministic_checks[]
- failure_mode_difference
- acceptance_criteria
- verification_budget_ref
```

Инварианты:

- **AO-V03 — Independence is an evidenced property.** Для DAL-2+ verification record
  `MUST` назвать, чем verifier отличается по методу, источнику, контексту,
  инструменту, модели/provider или времени/срезу данных.
- **AO-V04 — Repetition is not independent verification.** Повтор того же worker с
  тем же prompt, контекстом и sources `MUST NOT` закрывать independent-verification
  obligation.

Deterministic recomputation, source-of-record check и независимый data query
предпочтительнее второго LLM-review, когда они доступны.

Severity AO-V03–V04: `HIGH`. Проверка: verification-plan validator и eval на
correlated verifier.

# 6. Reasoning Budget

Каждый недетерминированный task получает два отдельных лимита: execution и
зарезервированную verification.

```text
ReasoningBudget
- execution:
    max_wall_time
    max_model_calls
    max_tokens
    max_external_queries
    max_parallel_workers
    max_iterations
    max_cost?
- verification:
    reserved_wall_time
    reserved_model_calls
    reserved_tokens
    reserved_external_queries
    reserved_cost?
- max_debate_rounds
- stop_when[]
- escalation_allowed
- accounting_unit
```

Если cost выражен деньгами, он следует отдельной шкале AI usage cost из текущего
канона: integer + currency + явный scale. Этот документ не выбирает scale за будущий
SPEC.

Инварианты:

- **AO-R01 — Verification budget is reserved, not residual.** Execution `MUST NOT`
  расходовать verification reserve. Проверка не питается только остатком после
  генерации.
- **AO-R02 — Budget exhaustion never upgrades assurance.** Исчерпание budget
  `MUST NOT` превращать incomplete result в verified. Допустимы stop, abstain или
  разрешённая escalation.
- **AO-R03 — Budget use is auditable.** Фактические calls, queries, time, tokens и
  cost `MUST` сопоставляться task и выбранному budget.

Severity: AO-R01–R02 `BLOCKER` для первого reasoning SPEC, AO-R03 `HIGH`. Проверка:
budget-enforcement evals, reserve test и exhaustion-state test.

# 7. Memory vs Execution Context

Принятая memory hierarchy v2.0 сохраняется дословно:

```text
M0 — Business State
M1 — Evidence Registry
M2 — Workflow / Task Memory
M3 — Business Knowledge
M4 — Experience Memory
M5 — Skill/Profession Library
```

Execution Context — отдельная плоскость проекций:

```text
E0 Ephemeral Context
  текущие сообщения и промежуточные model state

E1 Workflow View
  нужные этому шагу refs, checkpoints и открытые вопросы из M2

E2 Profession View
  выбранные Role/Skill/permission/eval refs, главным образом из M5

E3 Retrieved Knowledge View
  task-relevant facts/evidence/knowledge/experience refs из M0/M1/M3/M4

E4 Canon / Policy View
  применимые canon, SPEC, policy и approval constraints
```

E0–E4 не являются новыми stores и не меняют retrieval order v2.0 §15.1. Они
описывают только то, что materialized в bounded context конкретного исполнения.

Инварианты:

- **AO-M01 — Memory has no implicit authority escalation.** Перемещение или
  summarization между memory planes и execution views `MUST NOT` автоматически
  повышать claim до fact, evidence до verified или experience до policy.
- **AO-M02 — Execution Context is a view, never authority.** Ни один E-layer
  `MUST NOT` считаться source of truth или самостоятельно мутировать M0–M5. Promotion
  проходит через evidence, validation и соответствующий policy gate.

Severity AO-M01–M02: `BLOCKER`. Проверка: provenance/promotion tests, context
assembly trace и forbidden-authority dependency check.

# 8. Machine Invariant Schema

Каждый operational `MUST / MUST NOT`, который претендует на enforcement, получает
одну canonical record. Минимальная схема:

```yaml
InvariantRecord:
  required:
    - id
    - contract
    - level
    - scope
    - severity
    - rule
    - rationale
    - applicability
    - verification
  properties:
    id:
      pattern: "^AO-[A-Z]+[0-9]{2}$"
    contract:
      type: string
    level:
      enum: [MUST, MUST_NOT]
    scope:
      type: array
      min_items: 1
    severity:
      enum: [BLOCKER, HIGH, MEDIUM, LOW]
    rule:
      required: [type, statement]
      type_enum:
        - forbidden_dependency
        - required_path
        - required_field
        - enum_membership
        - state_transition
        - separation_of_duties
        - evidence_requirement
        - budget_reservation
    rationale:
      required: [principles]
    applicability:
      required: [when, not_applicable_when]
    verification:
      type: array
      item_required: [kind, mechanism, evidence_required]
      kind_enum: [static, runtime, eval, manual]
```

Инварианты:

- **AO-I01 — Normative invariants are addressable.** Enforceable правило `MUST`
  иметь стабильный ID, scope, severity, machine-oriented rule и verification
  mechanism; prose остаётся полным смыслом, record — проверяемой проекцией.
- **AO-I02 — Missing proof remains visible.** Отсутствующий, не запущенный или
  неоднозначный mechanism `MUST` давать `UNPROVEN`, а не исчезать из отчёта.

Severity AO-I01–I02: `HIGH`. Проверка: schema validation, duplicate-ID check,
reference check и invariant inventory completeness review.

# 9. Canon CI Semantics

Canon CI оценивает invariant, а не «канон вообще».

```yaml
CanonCheckResult:
  required:
    - invariant_id
    - result
    - applicability_evidence
    - mechanism
    - observed_at
    - evidence_ref
  properties:
    result:
      enum:
        - PASS
        - VIOLATION
        - UNPROVEN
        - NOT_APPLICABLE
```

Смысл состояний:

- `PASS` — invariant применим; все обязательные mechanisms реально выполнены и
  оставили достаточное evidence. Если check заявляет способность ловить нарушение,
  его negative control также доказан там, где это предусмотрено verification policy.
- `VIOLATION` — найдено нарушение правила либо обязательный check завершился
  наблюдаемым failure.
- `UNPROVEN` — invariant применим, но mechanism отсутствует, не запускался,
  завершился неоднозначно, использовал stale evidence или не покрыл требуемый scope.
- `NOT_APPLICABLE` — scope действительно отсутствует в проверяемом milestone, и это
  подтверждено applicability evidence. Отсутствие checker не является основанием для
  `NOT_APPLICABLE`.

Агрегация:

```text
any VIOLATION                         → FAIL
no VIOLATION, any UNPROVEN            → INCOMPLETE
all applicable PASS, remaining N/A    → PASS
```

`VIOLATION` имеет приоритет над `UNPROVEN`; `PASS` никогда не перекрывает более
сильный результат другого обязательного mechanism.

Инварианты:

- **AO-CI01 — Green means proved in declared scope.** Repo-wide или canon-wide
  `PASS` `MUST NOT` выводиться из targeted checks.
- **AO-CI02 — Silence is not success.** Нулевое число проверенных случаев,
  skipped check, timeout и missing mechanism `MUST NOT` интерпретироваться как
  `PASS`.
- **AO-CI03 — Evidence is reproducible.** Result `MUST` сохранять точный mechanism,
  scope/input ref, observed outcome и evidence ref, достаточные для повторной
  проверки.

Severity: AO-CI01–CI02 `BLOCKER`, AO-CI03 `HIGH`.

## 9.1. Текущий честный baseline

На момент подготовки этого docs-only milestone живой автоматический guard канона
доказывает синхронность `architecture-vnext.md` §31 и
`aioffice-canon-index.yaml`. Этот документ не добавляет code/test/CI enforcement.
Поэтому остальные operational invariants не получают `PASS` только от того, что они
описаны здесь: до появления конкретного mechanism их статус `UNPROVEN` либо
`NOT_APPLICABLE` для отсутствующего runtime scope.

# 10. Definition of Done для v2.1 docs milestone

- ровно девять operational contracts выше присутствуют и не добавляют vision scope;
- v2.0 M0–M5 не переименованы и не перенумерованы;
- E0–E4 явно определены как views без authority;
- ACB/CDE не получают Business State authority;
- DAL и Action Risk остаются разными осями;
- verification reserve и exhaustion semantics определены;
- invariant records и Canon CI results имеют закрытые статусы;
- compatibility sequence и current runtime не изменены;
- independent reviewer проверил diff до architecture freeze.
