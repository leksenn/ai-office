# Executive Summary

The repository is a compatible deterministic foundation for AIOffice vNext 2.0, but it is not yet a vNext runtime.

At current HEAD `603a3e0a600596bb190f2abf2d96f318e868bf3c`:

- The Business State Core, transactional stock ledger, status state machine, tenant-scoped foreign keys, facts-only signals, owner confirmation for returns, and deterministic role logic are worth preserving.
- The main genuine conflicts are already concentrated in the monetary semantics:
  - historical margin uses mutable `Product.cost_price_minor`;
  - commercial-sales metrics use stock movements;
  - some monetary API/audit payloads lack adjacent currency.
- Most vNext mechanisms—durable workflows, professions, workers, verification lifecycle, DAL, reasoning budgets, memory planes, Action Layer, ACB, CDE, and Agent CI—are target-versus-current-state differences, not regressions.
- ACB, CDE, Hermes integration, swarms, broad Skill libraries, custom runtimes, Kafka/Temporal, and Owner Cockpit work would be premature now.
- No repository files were modified. No prior AI audit or report artifact was inspected.

Classification totals:

- `KEEP`: 2 architectural foundations
- `ADAPT`: 9 partially compatible areas
- `DEPRECATE`: 4 specific legacy mechanisms or doctrines
- `MISSING`: 13 vNext mechanisms

# Evidence Quality

Evidence labels used:

| Label | Meaning |
|---|---|
| `DOCUMENTED` | Stated in canon, SPEC, contract, or project documentation only |
| `IMPLEMENTED` | Runtime, schema, migration, CI, hook, or configuration exists |
| `TESTED` | A relevant automated test exists |
| `PROVEN` | The relevant check passed during this audit |
| `UNKNOWN` | Current trustworthy validation was unavailable or evidence was insufficient |

Current verification:

- `14 passed`: architecture and Claude/Codex harness tests.
- `74 passed`: deal, status, question, stock, and purchaser domain tests.
- `24/116` PostgreSQL tests collected; not executed.
- `4` API tests collected; the first `TestClient` health check did not complete before a 15-second sandbox timeout. It is neither passed nor failed.
- Ruff: `All checks passed!`
- Format: `19 files already formatted`
- Mypy: not executed successfully because mypy attempted to write `.mypy_cache/missing_stubs` in the read-only workspace.
- Alembic: one linear head, `0004`.
- Worktree remained clean.

Therefore:

- Deterministic architecture, harness, and domain behavior covered by the 88 executed tests is `PROVEN` within the SQLite/in-process scope.
- PostgreSQL constraints and concurrency are `TESTED`, but not `PROVEN` in this audit.
- Current remote GitHub CI status is `UNKNOWN`.
- Runtime API behavior outside this sandbox is `UNKNOWN`.

The current test inventory is 116, not the 108 recorded in [docs/state.md](</home/leksenn/AIOffise "New Generation"/ai-office/docs/state.md:30>).

# Compatibility Matrix

| Area | Evidence state | Classification | Migration risk |
|---|---|---:|---:|
| Business State Core | DOCUMENTED, IMPLEMENTED, TESTED, PROVEN | KEEP | LOW |
| Deterministic enforcement pattern | DOCUMENTED, IMPLEMENTED, TESTED, PROVEN | KEEP | LOW |
| Money / ledger / tenant invariants | IMPLEMENTED, TESTED, partly PROVEN | ADAPT | HIGH |
| Provenance / evidence | minimally IMPLEMENTED and PROVEN | ADAPT | MEDIUM |
| Events and Signals | IMPLEMENTED, TESTED, PROVEN | ADAPT | HIGH |
| Durable Workflows | target DOCUMENTED; implementation absent | MISSING | HIGH |
| Operational roles | IMPLEMENTED, TESTED, PROVEN | ADAPT | MEDIUM |
| Digital Professions | target DOCUMENTED; implementation absent | MISSING | MEDIUM |
| Skills | development Skills PROVEN; product contract absent | ADAPT | MEDIUM |
| Bounded reasoning workers | target DOCUMENTED; implementation absent | MISSING | MEDIUM |
| LLM boundary | guard PROVEN; runtime absent | ADAPT | MEDIUM |
| Hermes / AgentRuntime boundary | target DOCUMENTED; implementation absent | MISSING | MEDIUM |
| Agent Communication Bus | target DOCUMENTED; implementation absent | MISSING | MEDIUM |
| Collective Decision Engine | target DOCUMENTED; implementation absent | MISSING | HIGH |
| Verification & Trust Pipeline | target DOCUMENTED; runtime lifecycle absent | MISSING | HIGH |
| Decision Assurance Levels | target DOCUMENTED; implementation absent | MISSING | MEDIUM |
| Reasoning Budget | target DOCUMENTED; implementation absent | MISSING | MEDIUM |
| Memory architecture | M0 exists; M1–M5 absent | MISSING | HIGH |
| Policy / Approval | minimal owner gate IMPLEMENTED and PROVEN | ADAPT | HIGH |
| Action Layer | target DOCUMENTED; implementation absent | MISSING | HIGH |
| Connectors / MCP boundary | manual precursor exists; boundary absent | MISSING | HIGH |
| Audit / Explainability | minimal audit IMPLEMENTED and PROVEN | ADAPT | MEDIUM |
| Agent CI / Evals | deterministic CI exists; agent evals absent | MISSING | MEDIUM |
| Claude Code / Codex harness | IMPLEMENTED, TESTED, PROVEN in part | ADAPT | MEDIUM |
| Mutable catalog cost as historical truth | IMPLEMENTED and TESTED legacy behavior | DEPRECATE | HIGH |
| Stock movements as commercial-sales truth | IMPLEMENTED and TESTED legacy behavior | DEPRECATE | HIGH |
| Fixed-three-point LLM doctrine | DOCUMENTED only | DEPRECATE | MEDIUM |
| Consulting-only analysis monopoly | DOCUMENTED only | DEPRECATE | MEDIUM |

# KEEP

## K1. Business State Core

- **Current implementation:** SQLAlchemy entities for Business, Product, Deal, DealLine, StockMovement, Signal, Question, and AuditLog. Stock is derived from movements; deal status has an explicit state machine.
- **Evidence:** [models.py](</home/leksenn/AIOffise "New Generation"/ai-office/src/aioffice/models.py:54>), [stock.py](</home/leksenn/AIOffise "New Generation"/ai-office/src/aioffice/services/stock.py:56>), [test_architecture.py](</home/leksenn/AIOffise "New Generation"/ai-office/tests/test_architecture.py:20>).
- **vNext target:** factual Business State independent of model opinion and specific agent runtime; minimal entities are added only when justified. See [architecture-vnext.md §4](</home/leksenn/AIOffise "New Generation"/ai-office/docs/architecture-vnext.md:346>).
- **Classification / risk:** `KEEP`, LOW.
- **Dependencies:** future entities should depend on approved business SPECs, evidence contracts, and tenant rules.
- **Must not change yet:** do not rewrite the current state model merely to mirror the complete vNext entity list; do not move factual authority into agent memory, prompts, or forum messages.

## K2. Deterministic enforcement pattern

- **Current implementation:** formulas, status transitions, locks, narrow integrity-error classification, unique constraints, composite tenant FKs, and deterministic signal generation.
- **Evidence:** [models.py transition matrix](</home/leksenn/AIOffise "New Generation"/ai-office/src/aioffice/models.py:95>), [deals.py](</home/leksenn/AIOffise "New Generation"/ai-office/src/aioffice/services/deals.py:389>), [questions.py](</home/leksenn/AIOffise "New Generation"/ai-office/src/aioffice/services/questions.py:148>), [PostgreSQL test design](</home/leksenn/AIOffise "New Generation"/ai-office/tests/test_postgres_invariants.py:268>).
- **vNext target:** AO-P02 and DAL-0—use code, SQL, schemas, constraints, and state machines before AI.
- **Classification / risk:** `KEEP`, LOW.
- **Dependencies:** none; higher vNext layers should wrap these primitives rather than replace them.
- **Must not change yet:** do not convert stock arithmetic, state transitions, validation, or queue serialization into LLM reasoning.

# ADAPT

## A1. Money / ledger / tenant invariants

- **Current implementation:** integer money columns; DealLine currency; append-style stock movements; `NULL ≠ 0`; composite tenant FKs; tenant-filtered service queries.
- **Gaps:** `DealOut.margin_minor` lacks currency; `deal_created` audit contains `unit_price_minor` without currency; Product reference prices have no adjacent per-value currency; tenant identity is client-supplied `business_id`; `stock_movement.kind` lacks a database CHECK.
- **Evidence:** [models.py](</home/leksenn/AIOffise "New Generation"/ai-office/src/aioffice/models.py:70>), [api.py](</home/leksenn/AIOffise "New Generation"/ai-office/src/aioffice/api.py:26>), [deals.py audit payload](</home/leksenn/AIOffise "New Generation"/ai-office/src/aioffice/services/deals.py:297>), [migration 0003](</home/leksenn/AIOffise "New Generation"/ai-office/alembic/versions/0003_tenant_fk_and_one_active_question.py:35>).
- **vNext target:** integer money plus currency, ledger discipline, authenticated tenant context, source-backed facts.
- **Classification / risk:** `ADAPT`, HIGH.
- **Dependencies:** FR-20/FR-22, PostgreSQL migration proof, and a separate pre-public authentication/tenant-context SPEC.
- **Must not change yet:** preserve stock movements, composite FKs, `NULL ≠ 0`, and READ COMMITTED lock ordering. Do not add unrelated constraints to iteration 3.2.

## A2. Provenance / evidence

- **Current implementation:** AuditLog records actor/action/entity/entity_id/payload/time; many signals contain product/deal references; stock and status history give partial internal provenance.
- **Gap:** no SourceEvidence, source type, freshness, retrieval time, hash/ref, verification status, or claim-promotion lifecycle.
- **Evidence:** [AuditLog](</home/leksenn/AIOffise "New Generation"/ai-office/src/aioffice/models.py:279>), [audit.record](</home/leksenn/AIOffise "New Generation"/ai-office/src/aioffice/services/audit.py:10>), [architecture target](</home/leksenn/AIOffise "New Generation"/ai-office/docs/architecture-vnext.md:846>).
- **vNext target:** SourceEvidence and Evidence Registry with freshness, scope, verification, and fact promotion.
- **Classification / risk:** `ADAPT`, MEDIUM.
- **Dependencies:** formal event/source contract and DecisionArtifact schema.
- **Must not change yet:** do not reinterpret AuditLog as a complete Evidence Registry; do not fabricate evidence records for historical rows whose source is unknown.

## A3. Events and Signals

- **Current implementation:** persisted facts-only Signal rows; urgency routing; `stock_depleted` is emitted by the core and consumed later by `purchaser.review()`.
- **Gap:** Business Events and attention Signals share one table and API; no dedicated BusinessEvent, provenance reference, delivery state, durable processing marker, or deliberation plane.
- **Evidence:** [Signal model](</home/leksenn/AIOffise "New Generation"/ai-office/src/aioffice/models.py:209>), [signals.emit](</home/leksenn/AIOffise "New Generation"/ai-office/src/aioffice/services/signals.py:17>), [depletion flow](</home/leksenn/AIOffise "New Generation"/ai-office/src/aioffice/roles/purchaser.py:378>), [tests](</home/leksenn/AIOffise "New Generation"/ai-office/tests/test_purchaser.py:442>).
- **vNext target:** separate Business Event, Signal, and Deliberation planes.
- **Classification / risk:** `ADAPT`, HIGH.
- **Dependencies:** provenance contract, compatibility/replay plan, and durable workflow consumer semantics.
- **Must not change yet:** keep facts-only Signal enforcement and existing event history; do not split tables without a migration SPEC and consumer compatibility plan.

## A4. Operational roles

- **Current implementation:** purchaser is deterministic code; logistics behavior lives mainly in `services/deals.py`; roles read shared state and communicate with factual signals.
- **Gap:** the core does not import role modules, but core services hardcode `"logist"` and `"purchaser"` attribution. That is weaker than vNext’s requirement that the core not depend on a specific profession.
- **Evidence:** [purchaser.py](</home/leksenn/AIOffise "New Generation"/ai-office/src/aioffice/roles/purchaser.py:1>), [deals.py hardcoded role attribution](</home/leksenn/AIOffise "New Generation"/ai-office/src/aioffice/services/deals.py:217>), [architecture dependency tests](</home/leksenn/AIOffise "New Generation"/ai-office/tests/test_architecture.py:77>).
- **vNext target:** deterministic domain steps plus Digital Profession composition outside factual core.
- **Classification / risk:** `ADAPT`, MEDIUM.
- **Dependencies:** event contract and first profession-pack design.
- **Must not change yet:** do not mass-convert roles into agents or relocate logistics code before a migration SPEC.

## A5. Skills

- **Current implementation:** `iteration`, `preflight`, and `security-pass` development Skills in both Claude and Codex directories; synchronization and explicit-invocation tests pass.
- **Gap:** these are development-harness Skills, not business/profession Skills. They lack the vNext execution contract: required facts, allowed tools, evidence, verification, risk, budget, eval suite, and version.
- **Evidence:** [.agents Skills](</home/leksenn/AIOffise "New Generation"/ai-office/.agents/skills/preflight/SKILL.md:1>), [harness tests](</home/leksenn/AIOffise "New Generation"/ai-office/tests/test_harness_sync.py:36>), [vNext Skill contract](</home/leksenn/AIOffise "New Generation"/ai-office/docs/architecture-vnext.md:568>).
- **vNext target:** progressively loaded, versioned professional Skills with AIOffice contracts.
- **Classification / risk:** `ADAPT`, MEDIUM.
- **Dependencies:** Procurement inventory and evidence/verification contracts.
- **Must not change yet:** do not create a broad Skill library before one Procurement output and its acceptance criteria exist.

## A6. LLM boundary

- **Current implementation:** architecture test and Claude hook reject direct provider-SDK imports outside `src/aioffice/llm/`.
- **Gap:** the adapter package itself, task profiles, provider routing, usage facts, model-cost accounting, typed artifacts, and fake adapter are absent. The passing guard is currently partly vacuous.
- **Evidence:** [architecture guard](</home/leksenn/AIOffise "New Generation"/ai-office/tests/test_architecture.py:114>), [Claude hook](</home/leksenn/AIOffise "New Generation"/ai-office/.claude/hooks/check_edit.py:231>), [state target](</home/leksenn/AIOffise "New Generation"/ai-office/docs/state.md:138>).
- **vNext target:** explicit reasoning steps behind an adapter; verification and policy outside the model.
- **Classification / risk:** `ADAPT`, MEDIUM.
- **Dependencies:** LLM-layer SPEC, task classes, usage/evidence model, fake adapter, and eval policy.
- **Must not change yet:** do not add LLM calls before the planned LLM iteration; preserve the provider isolation guard.

## A7. Policy / Approval

- **Current implementation:** return restocking requires a distinct owner-confirmation service call; questions record pending owner decisions; money/irreversible actions are documented as owner-controlled.
- **Gap:** no Approval entity, authenticated approver, risk scale, policy evaluation record, threshold policy, or durable approval checkpoint.
- **Evidence:** [confirm_return_restock](</home/leksenn/AIOffise "New Generation"/ai-office/src/aioffice/roles/purchaser.py:278>), [owner confirmation test](</home/leksenn/AIOffise "New Generation"/ai-office/tests/test_purchaser.py:145>), [vNext policy](</home/leksenn/AIOffise "New Generation"/ai-office/docs/architecture-vnext.md:1117>).
- **vNext target:** Action Risk independent of DAL, with external policy and durable approval.
- **Classification / risk:** `ADAPT`, HIGH.
- **Dependencies:** identity, durable workflow, Approval model, and Action Layer.
- **Must not change yet:** do not weaken the existing owner gate or pretend `actor="owner"` proves identity.

## A8. Audit / Explainability

- **Current implementation:** creation, status, inventory, receipt, and restock actions write AuditLog; factual signals provide some explanatory detail.
- **Gap:** no task/workflow, input facts, sources, Skills, workers/models, dissent, verification, DAL, policy, approval identity, reasoning cost, or result-validation record.
- **Evidence:** [audit.py](</home/leksenn/AIOffise "New Generation"/ai-office/src/aioffice/services/audit.py:1>), [audit tests](</home/leksenn/AIOffise "New Generation"/ai-office/tests/test_status_stock_questions.py:126>), [DecisionArtifact target](</home/leksenn/AIOffise "New Generation"/ai-office/docs/architecture-vnext.md:1207>).
- **vNext target:** DecisionArtifact plus end-to-end action/provenance audit.
- **Classification / risk:** `ADAPT`, MEDIUM.
- **Dependencies:** task IDs, evidence, verification, policy, and ActionExecution.
- **Must not change yet:** do not overload the present AuditLog payload with unverifiable synthesized fields; do not clean or archive history while planned idempotent replay may depend on it.

## A9. Claude Code / Codex development harness

- **Current implementation:** canonical-read instructions, hooks, explicit development Skills, separate reviewer/security-agent profiles, CI, architecture tests, and cross-harness Skill synchronization.
- **Gaps:** reviewer instructions remain centered on legacy FRs rather than the full vNext task format; no Agent CI; Claude agents have Bash access rather than infrastructure-enforced read-only isolation; review state fingerprinting is documented but not automated; `docs/state.md` and AGENTS trust text have drifted.
- **Evidence:** [CLAUDE.md](</home/leksenn/AIOffise "New Generation"/ai-office/CLAUDE.md:70>), [.codex reviewer](</home/leksenn/AIOffise "New Generation"/ai-office/.codex/agents/reviewer.toml:1>), [.claude reviewer](</home/leksenn/AIOffise "New Generation"/ai-office/.claude/agents/reviewer.md:1>), [CI](</home/leksenn/AIOffise "New Generation"/ai-office/.github/workflows/ci.yml:1>).
- **vNext target:** mandatory task envelope, risk/DAL/budget/verification fields, independent review, and evidence-bearing Definition of Done.
- **Classification / risk:** `ADAPT`, MEDIUM.
- **Dependencies:** harness SPEC and a stable minimal vNext artifact vocabulary.
- **Must not change yet:** preserve current Skill synchronization and explicit invocation; do not claim Claude Bash access is read-only merely because the prompt says so.

# DEPRECATE

## D1. Mutable Product cost as historical margin truth

- **Current implementation:** margin is calculated from current `product.cost_price_minor`.
- **Evidence:** [deals.py](</home/leksenn/AIOffise "New Generation"/ai-office/src/aioffice/services/deals.py:273>), [SPEC-iter3.2 conflict record](</home/leksenn/AIOffise "New Generation"/ai-office/SPEC-iter3.2.md:284>).
- **vNext target:** immutable transaction-line facts or sourced purchase facts; catalog values must not rewrite history.
- **Classification / risk:** `DEPRECATE`, HIGH.
- **Dependencies:** FR-20 DealLine cost snapshot and migration `0005`.
- **Must not change yet:** implement only within iteration 3.2; do not mix the separate 3.3 sales-semantic work into that patch.

## D2. Stock movements as commercial-sales and money truth

- **Current implementation:** `_window_sales`, velocity, lost revenue, and stale-position anchoring derive commercial meaning from `StockMovement.kind == "sale"`.
- **Evidence:** [purchaser.py window logic](</home/leksenn/AIOffise "New Generation"/ai-office/src/aioffice/roles/purchaser.py:115>), [stale anchor](</home/leksenn/AIOffise "New Generation"/ai-office/src/aioffice/roles/purchaser.py:540>), [draft SPEC-iter3.3](</home/leksenn/AIOffise "New Generation"/ai-office/SPEC-iter3.3.md:143>).
- **Conflict:** sales made while stock is unknown create Deal/DealLine but no sale movement, so commercial facts disappear from metrics.
- **vNext target:** stock movements remain inventory truth; commercial sales use one explicit Deal/DealLine definition; payments later form their own truth.
- **Classification / risk:** `DEPRECATE`, HIGH.
- **Dependencies:** FR-23 reachability, owner decision on sale statuses, then FR-21 and FR-24.
- **Must not change yet:** `SPEC-iter3.3.md` is explicitly a draft with an open owner decision. Do not patch one consumer independently or create a third definition.

## D3. Fixed-three-point LLM doctrine

- **Current implementation:** documented rule limiting LLM use to onboarding classification, phrasing, and consulting; no runtime LLM exists.
- **Evidence:** [AGENTS.md](</home/leksenn/AIOffise "New Generation"/ai-office/AGENTS.md:36>), [vNext revision](</home/leksenn/AIOffise "New Generation"/ai-office/docs/architecture-vnext.md:1453>).
- **vNext target:** deterministic first, with bounded AI permitted at explicit reasoning steps.
- **Classification / risk:** `DEPRECATE`, MEDIUM, as future architectural doctrine.
- **Dependencies:** Task Envelope, verification, policy, budgets, and evals.
- **Must not change yet:** vNext explicitly says the old runtime rule remains until a migration SPEC. Do not relax it now.

## D4. “All conclusions only in consulting” as the future acceptance protocol

- **Current implementation:** documented legacy doctrine; current signals correctly remain facts-only. Consulting runtime is absent.
- **Evidence:** [core-roles.md](</home/leksenn/AIOffise "New Generation"/ai-office/docs/core-roles.md:91>), [vNext revision](</home/leksenn/AIOffise "New Generation"/ai-office/docs/architecture-vnext.md:1471>).
- **vNext target:** workers may produce Analysis/Decision Artifacts; cross-functional decisions pass CDE/Verification/Policy. Signals remain factual.
- **Classification / risk:** `DEPRECATE`, MEDIUM, for the monopoly doctrine—not for facts-only signals.
- **Dependencies:** typed artifacts and verification pipeline.
- **Must not change yet:** do not add recommendations to Signal or bypass current consulting boundary before the replacement mechanism exists.

# MISSING

## M1. Durable Workflows

- **Current:** Deal has a state machine and `review()` has deduplication, but there is no WorkflowRun, current step, retry, timeout, compensation, approval checkpoint, or idempotent side-effect ledger.
- **Target:** [vNext §6](</home/leksenn/AIOffise "New Generation"/ai-office/docs/architecture-vnext.md:430>).
- **Classification / risk:** `MISSING`, HIGH.
- **Dependencies:** event identity, evidence, approval, and ActionExecution.
- **Must not change yet:** do not adopt Temporal/Kafka or build a generic workflow framework before one durable reorder workflow requires it.

## M2. Digital Professions

- **Current:** one purchaser module and documented logistics/consulting roles.
- **Target:** Role + Skills + Workflows + context + permissions + policies + tools + verification + evals.
- **Evidence:** [vNext §7](</home/leksenn/AIOffise "New Generation"/ai-office/docs/architecture-vnext.md:503>).
- **Classification / risk:** `MISSING`, MEDIUM.
- **Dependencies:** Procurement Skills, workflow, policy, verification, evals.
- **Must not change yet:** do not create empty profession-pack scaffolding before those components exist.

## M3. Bounded reasoning workers

- **Current:** no TaskEnvelope, worker profile, permission scope, typed artifact, or reasoning execution.
- **Target:** [vNext §9.1](</home/leksenn/AIOffise "New Generation"/ai-office/docs/architecture-vnext.md:618>).
- **Classification / risk:** `MISSING`, MEDIUM.
- **Dependencies:** LLM adapter, Skills, evidence, DAL, and budgets.
- **Must not change yet:** do not turn deterministic core roles into workers.

## M4. Hermes / AgentRuntime boundary

- **Current:** no runtime adapter or Hermes dependency.
- **Target:** `Workflow → AgentRuntime adapter → worker → typed artifact → Verification/Policy`.
- **Classification / risk:** `MISSING`, MEDIUM.
- **Dependencies:** first bounded worker and evidence from a second runtime need.
- **Must not change yet:** the canon marks whether a separate abstraction is needed as experimental; do not build a custom runtime now.

## M5. Agent Communication Bus

- **Current:** no coordination ID, claims, evidence messages, dissent, read cursor, or task-scoped append-only forum.
- **Target:** [vNext §10](</home/leksenn/AIOffise "New Generation"/ai-office/docs/architecture-vnext.md:673>).
- **Classification / risk:** `MISSING`, MEDIUM.
- **Dependencies:** bounded workers, evidence registry, budget, and experiment baseline.
- **Must not change yet:** experiment only after single-worker verification; never reuse Business Signals as an agent forum.

## M6. Collective Decision Engine

- **Current:** no multi-artifact arbitration, dissent preservation, acceptance protocol, or DecisionArtifact.
- **Target:** [vNext §11](</home/leksenn/AIOffise "New Generation"/ai-office/docs/architecture-vnext.md:755>).
- **Classification / risk:** `MISSING`, HIGH.
- **Dependencies:** ACB experiment, verification methods, objective acceptance criteria, DAL, and budgets.
- **Must not change yet:** do not add voting or consensus-based truth.

## M7. Verification & Trust Pipeline

- **Current:** strong deterministic validators and development preflight exist, but no runtime `DRAFT → CHECKED → VERIFIED → APPROVED → COMMITTED` lifecycle.
- **Target:** [vNext §12](</home/leksenn/AIOffise "New Generation"/ai-office/docs/architecture-vnext.md:846>).
- **Classification / risk:** `MISSING`, HIGH.
- **Dependencies:** typed professional output, evidence, independent verifier, and policy.
- **Must not change yet:** do not label current Signals or role results `VERIFIED` merely because unit tests exist.

## M8. Decision Assurance Levels

- **Current:** no DAL field, selector, or enforcement.
- **Target:** [vNext §13](</home/leksenn/AIOffise "New Generation"/ai-office/docs/architecture-vnext.md:941>).
- **Classification / risk:** `MISSING`, MEDIUM.
- **Dependencies:** verification methods and risk/uncertainty criteria.
- **Must not change yet:** do not build an automatic DAL selector before one manual mapping has eval evidence.

## M9. Reasoning Budget

- **Current:** documents mention token/cost guardrails, but no task budget, call/query limits, debate rounds, or stop conditions exist.
- **Target:** [vNext §14](</home/leksenn/AIOffise "New Generation"/ai-office/docs/architecture-vnext.md:999>).
- **Classification / risk:** `MISSING`, MEDIUM.
- **Dependencies:** LLM usage ledger, TaskEnvelope, and DAL.
- **Must not change yet:** do not invent token limits without measured Procurement workloads.

## M10. Memory architecture

- **Current:** Business State implements part of M0. There is no Evidence Registry, task/checkpoint memory, Business Knowledge store, Experience Memory, or versioned profession library.
- **Target:** [vNext §15](</home/leksenn/AIOffise "New Generation"/ai-office/docs/architecture-vnext.md:1049>).
- **Classification / risk:** `MISSING`, HIGH.
- **Dependencies:** evidence contract, workflow/task identity, and promotion policy.
- **Must not change yet:** do not treat AuditLog, Signal rows, model context, or agent notes as verified business memory.

## M11. Action Layer

- **Current:** deterministic services directly write internal database state; there are no external business side effects yet.
- **Target:** policy-checked, idempotent actions with result validation and audit.
- **Evidence:** [vNext §17](</home/leksenn/AIOffise "New Generation"/ai-office/docs/architecture-vnext.md:1154>).
- **Classification / risk:** `MISSING`, HIGH.
- **Dependencies:** approval/policy, connector actions, ActionExecution, idempotency, and identity.
- **Must not change yet:** do not wrap ordinary internal CRUD in a decorative Action Layer before an external side effect exists.

## M12. Connectors / MCP boundary

- **Current:** manual `/deals` input and a `Deal.channel` string exist; no connector package, interface, capability declaration, normalized source evidence, MCP boundary, or external action implementation exists.
- **Evidence:** [api.py](</home/leksenn/AIOffise "New Generation"/ai-office/src/aioffice/api.py:73>), [Deal.channel](</home/leksenn/AIOffise "New Generation"/ai-office/src/aioffice/models.py:117>), [connector documentation](</home/leksenn/AIOffise "New Generation"/ai-office/docs/jurisdictions.md:43>).
- **Target:** transport-neutral domain core with Direct API → MCP → browser preference.
- **Classification / risk:** `MISSING`, HIGH.
- **Dependencies:** FR-19 idempotency, auth tenant context, evidence, Action Layer, and one selected marketplace SPEC.
- **Must not change yet:** do not create multiple marketplace connectors in parallel or expose arbitrary `channel` values.

## M13. Agent CI / Evals

- **Current:** deterministic code CI, architecture tests, PostgreSQL test job, and secret scanning exist. No Skill, workflow, collective, hallucination, evidence-discipline, cost, or model-upgrade eval suites exist.
- **Evidence:** [CI workflow](</home/leksenn/AIOffise "New Generation"/ai-office/.github/workflows/ci.yml:1>), [vNext §20](</home/leksenn/AIOffise "New Generation"/ai-office/docs/architecture-vnext.md:1256>).
- **Classification / risk:** `MISSING`, MEDIUM.
- **Dependencies:** first production Skill/worker/output and frozen eval scenarios.
- **Must not change yet:** do not call deterministic pytest “Agent CI”; establish a baseline before comparing models or multi-agent modes.

# Canon Conflicts

The following are genuine conflicts, not merely missing future layers:

1. **Mutable catalog data currently determines historical margin.**  
   [deals.py:295](</home/leksenn/AIOffise "New Generation"/ai-office/src/aioffice/services/deals.py:295>) conflicts with “catalog is not factual history” and is already scoped for FR-20.

2. **Inventory movements currently determine commercial sales and money-related outputs.**  
   [purchaser.py:115](</home/leksenn/AIOffise "New Generation"/ai-office/src/aioffice/roles/purchaser.py:115>) conflicts with the canonical separation of stock and money/business-sale facts.

3. **Some money leaves its currency behind.**  
   Current `DealOut` and `deal_created` audit payload violate the strict adjacent-currency rule. FR-22 is specified but not implemented.

4. **Core independence is enforced only at import level.**  
   Core services do not import role modules, but they hardcode profession labels and role-specific signal attribution.

5. **Legacy LLM and consulting doctrines differ from the target architecture.**  
   This is an explicitly controlled conflict: vNext §25 revises them while preserving current behavior until a migration SPEC.

Documentation/current-state conflicts:

- [docs/state.md](</home/leksenn/AIOffise "New Generation"/ai-office/docs/state.md:7>) names `c6197ad`, 108 tests, and an August 10 snapshot; current HEAD is `603a3e0` with 116 collected tests.
- [AGENTS.md](</home/leksenn/AIOffise "New Generation"/ai-office/AGENTS.md:68>) says the project is not trusted. The exact project path is currently trusted in [user config](</home/leksenn/.codex/config.toml:208>), and project reviewer agent types are available.
- `docs/dev-kickoff.md` calls the Signal table a transactional outbox, but the implementation has no outbox delivery/ack/retry state.

The absence of Workflows, ACB, CDE, professions, workers, memory planes, and Agent CI is not a canon conflict. It is the expected state before controlled migration phases.

# Premature vNext Mechanisms

The following should not be implemented now:

- production ACB or CDE;
- swarms or default multi-agent reasoning;
- Hermes or a custom AgentRuntime;
- dozens of business Skills or multiple profession packs;
- automatic DAL selection;
- automatic Skill/self-improvement promotion;
- Temporal, Kafka, RabbitMQ, graph databases, or microservices;
- shared unrestricted worker write access;
- connector actions before auth, idempotency, policy, and Action Layer;
- Owner Cockpit UI before the end-to-end reorder loop is proven;
- second profession before Digital Procurement is validated;
- generic memory infrastructure before evidence and workflow identities exist.

# Migration Risks

High-priority migration debt:

1. **Financial source-of-truth debt:** mutable cost and movement-derived commercial sales.
2. **Open owner decision:** `SPEC-iter3.3.md` has no settled definition of a completed commercial sale.
3. **Tenant exposure:** API trusts client-supplied `business_id`; no public deployment is safe.
4. **Migration preflight:** revisions `0003` and `0004` lack friendly checks for incompatible existing data.
5. **Event split:** migrating mixed Signal rows to BusinessEvent/Signal requires replay and compatibility rules.
6. **Concurrency contract:** several paths assume PostgreSQL READ COMMITTED and lock order `business → deal → product`.
7. **Review scheduling:** `purchaser.review()` has no workflow lock, cadence, durable cursor, or explicit processed marker.
8. **Unbounded scans:** signal handling and stale-sale lookup scan growing history.
9. **Audit dependence:** iteration 3.2 plans to make AuditLog part of idempotent response reconstruction, constraining archival.
10. **Proof gap:** PostgreSQL and current remote CI were not run in this audit.
11. **Harness drift:** state/trust documentation is stale; reviewer prompts do not yet express all vNext assurance fields.
12. **Supply-chain CI debt:** workflow still uses `curl | tar` and lacks the planned top-level minimal permissions.

# Dependency-Ordered Migration Sequence

1. **Restore current-state accuracy.**  
   Reconcile `docs/state.md`, test counts, HEAD references, and Codex trust documentation. Documentation only.

2. **Complete iteration 3.2 exactly as scoped.**  
   FR-19 idempotency, FR-20 cost snapshot, FR-22 currency guard, migration `0005`, and CI checksum/permissions. Do not touch purchaser calculations.

3. **Resolve iteration 3.3 with the owner.**  
   First make status transitions externally reachable, then record the owner’s sale-status decision, then implement one Deal/DealLine commercial-sale definition and sales-value calculation.

4. **Close pre-public safety prerequisites.**  
   Auth-derived tenant context, startup/configuration, database readiness, logs/metrics, request/rate limits, migration data checks, and current PostgreSQL 16 proof.

5. **Formalize the minimal evidence contract.**  
   BusinessEvent identity, SourceEvidence, verification status, and DecisionArtifact. Define compatibility with existing Signal/Audit rows.

6. **Finish the deterministic Procurement loop.**  
   Supplier facts, reorder draft, explicit owner approval, idempotent state transitions, and audit. Keep it code-first.

7. **Inventory Procurement Skills.**  
   Classify external reusable, adapted, and native Skills; define only those needed by one output.

8. **Prototype one verified professional output.**  
   Introduce a minimal TaskEnvelope, manual DAL, ReasoningBudget, typed draft, deterministic check, independent verification, and final status.

9. **Add the smallest durable workflow and policy/action boundary.**  
   Persist run/step/retry/approval/action state only for the proven reorder workflow.

10. **Create Digital Procurement and Agent CI.**  
    Package role, Skills, workflow, permissions, policy, verification, tools, and evals; freeze single-worker baselines.

11. **Introduce one connector boundary.**  
    Manual first as the normalized contract, then one marketplace connector. External actions go through Policy/Action and carry idempotency and provenance.

12. **Run ACB/CDE experiments only after baseline evidence exists.**  
    Compare 2–4 blind-first workers against the single-worker baseline; promote nothing unless cost/reliability improves.

13. **Add memory planes and runtime abstraction only when demanded by evidence.**  
    M1/M2 before M4; separate AgentRuntime only after a second runtime creates a real portability need.

# Explicitly Do Not Change Yet

- Do not modify any runtime merely because it differs from vNext.
- Do not edit historical migrations `0001`–`0004`.
- Do not change integer-money, currency, tenant, ledger, `NULL ≠ 0`, or facts-only signal invariants.
- Do not change READ COMMITTED assumptions or lock ordering without redesigning concurrency tests.
- Do not touch `roles/purchaser.py` during iteration 3.2.
- Do not implement iteration 3.3 until the owner resolves the sale-status matrix.
- Do not add a lower bound to the Signal scan before a durable processed marker exists.
- Do not archive or clean AuditLog while idempotency replay design depends on it.
- Do not add LLM calls, workers, professions, ACB, CDE, or Action Layer scaffolding without their preceding SPEC and evidence contract.
- Do not expose the service publicly before tenant identity and operational safeguards exist.
- Do not interpret this audit as authorization to implement any item.

# Unknown / Requires Validation

- Current PostgreSQL 16 execution of all 24 pg tests.
- Current GitHub Actions status at HEAD `603a3e0`.
- Real upgrade behavior of revisions `0003` and `0004` on dirty databases.
- API/TestClient behavior outside this read-only sandbox.
- Mypy result in a writable environment.
- Production load, data volume, query plans, lock contention, and signal/audit growth.
- Whether all future/direct database writers will preserve append-only ledger semantics.
- Real identity, authorization, and tenant-isolation behavior—none exists yet.
- External connector API capabilities, freshness, and marketplace approval status.
- LLM model quality, regional routing, usage cost, and provider-failure behavior.
- Appropriate DAL and verification depth for Procurement.
- Value of independent verification, multi-model checks, ACB, or CDE.
- Required evidence freshness TTLs.
- Owner’s final commercial-sale definition for iteration 3.3.
- Runtime enforcement of Claude reviewer read-only behavior; its tool declaration includes Bash, unlike the now-active Codex read-only reviewer sandbox.

# Final Assessment

AIOffice should preserve its deterministic transactional core. That is the strongest and best-evidenced part of the repository and aligns directly with vNext.

The repository’s immediate architecture problem is not “missing multi-agent infrastructure.” It is the narrower source-of-truth problem already identified by the current SPEC sequence: money, stock, and commercial-sale semantics must be separated cleanly and currency/provenance made enforceable.

Once those current iterations and pre-public safeguards are complete, the minimum credible vNext path is:

`evidence contract → one verified Procurement output → one durable workflow → policy/action boundary → profession pack/evals → connector → optional collective experiment`.

Everything beyond that remains target architecture or experimental hypothesis, not current implementation and not permission to build.
