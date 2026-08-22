The pg suite couldn't run locally (corporate proxy blocks the testcontainers image pull) — that's reflected in the evidence grades below. Everything else was verified directly against code and a live test run.

---

# Executive Summary

AIOffice today is a **small, deterministic, well-guarded module-1/2/3 core** — roughly 1 500 lines of runtime code (`models.py`, `services/`, `roles/purchaser.py`, `api.py`), 4 Alembic revisions, and ~2 700 lines of tests. Measured against `docs/architecture-vnext.md` v2.0, the picture is unusually clean:

1. **The bottom of the vNext stack is real.** Business State, money/tenant/`NULL≠0` invariants, signals-as-facts, ledger discipline, owner-confirmation-before-restock and audit logging exist in code and are covered by tests. These map to vNext §4, §5.2, §25.1 with almost no friction.
2. **The middle and top of the vNext stack do not exist at all** — no workflows, no Digital Professions, no product Skills, no AgentRuntime, no ACB, no CDE, no verification lifecycle, no DAL, no reasoning budget, no policy engine, no Action Layer, no connectors, no evidence registry. Critically, **their absence is compliant**, not a violation: vNext §28 forbids building most of them without a SPEC.
3. **Zero LLM code exists anywhere in `src/`.** There is no `llm/`, `consulting/`, or `connectors/` package. The system is 100 % DAL-0 today. AO-P01/P02/P07/P10/P11 are therefore satisfied trivially — but also **untested**, because there is nothing probabilistic to constrain.
4. **The single largest structural gap is provenance/evidence** (vNext §4.2 "критический факт имеет provenance", §12.4, §12.5, M1 Evidence Registry). `audit_log` records actor/action/entity but no source, no evidence ref, no freshness, no verification status. This is vNext Phase 2 and it is the true prerequisite for everything above it.
5. **The first hard collision is iteration 4** (`закупщик — дозаказ`). Per `dev-kickoff.md` §4 it is next-but-one; per vNext it requires Action Layer, Policy/Approval, Verification Gate and side-effect idempotency — none of which exist. Two roadmaps (`dev-kickoff.md` §4 iterations 0–8 and vNext §27 Phases 0–10) run in parallel with no mapping between them. **That, not the code, is the thing to fix first.**
6. **Nothing premature was found in the runtime.** No swarm, no forum, no self-modification, no vendor runtime, no Kafka/Temporal. The discipline of §28 has been held.

Verdict: the codebase is **compatible-by-construction and far behind vNext in scope** — which is the intended state at Phase 1. There is no emergency. There is one sequencing decision the architect must make before iteration 4.

---

# Evidence Quality

Classification legend used throughout:

| Grade | Meaning |
|---|---|
| **DOCUMENTED** | Stated in a canon/SPEC document only |
| **IMPLEMENTED** | Code exists and was read in this audit |
| **TESTED** | A test asserts it and passed in this audit |
| **PROVEN** | Verified against the real target substrate (PostgreSQL) and/or proven by fix-removal |
| **UNKNOWN** | Could not be established read-only in this session |

What I actually did:

- Read in full: `docs/architecture-vnext.md` (1 904 lines), `docs/aioffice-canon-index.yaml`, `docs/state.md`, `ITERATION`, `CLAUDE.md`, `AGENTS.md`, `docs/core-roles.md`, `docs/workflow.md`, `docs/foundation.md` (§5–8), `docs/dev-kickoff.md`, `pyproject.toml`, all of `src/aioffice/**`, `tests/conftest.py`, `tests/test_architecture.py`, `tests/test_harness_sync.py`, `.claude/hooks/check_edit.py`, `.claude/settings.json`, `.claude/rules/*`, `.github/workflows/ci.yml`, `.codex/agents/reviewer.toml`, `.claude/skills/*`, migration revision chain 0001→0004.
- Skimmed with targeted greps: `SPEC-iter3.md`, `SPEC-iter3.2.md`, `SPEC-iter3.3.md`, `REVIEW-iter3.md` (§"Адресный долг" read in full), `docs/entry-layer.md` headings.
- **Ran** `pytest -m "not pg"` → **92 passed, 24 deselected, exit 0** (~3.9 s). This is live evidence, not a claim.
- **Attempted** `pytest -m pg` → **24 skipped**. Docker daemon is up, but the testcontainers ryuk image pull fails: `Proxy Authentication Required` from `registry-1.docker.io`. Consistent with the proxy note in `state.md`.

Consequences for grading:

- **Everything DB-constraint-level is at best PROVEN-by-CI, not reproduced here.** The 21 pg tests (`uq_movement_deal_product_kind` across transactions, lock discipline, cross-tenant composite FKs, enum CHECKs, READ COMMITTED dependence, `alembic upgrade head` == `create_all`) exist in `tests/test_postgres_invariants.py` and CI enforces `skipped == 0`, but I did not see them green in this session. Where I write PROVEN below for DB invariants, read it as **"proven in CI per `ci.yml` + `state.md`; not independently reproduced in this audit."**
- **The "guard proven by fix-removal" discipline** (`state.md` "Уроки процесса") was **not** re-verified. Read-only audit cannot remove a fix. Every test I call TESTED passed — but "passes" is not "would fail if the fix were removed."
- **`docs/state.md` is stale and should not be used as an evidence source without re-checking.** It says "Тестов 108: 84 обычных … 24 pg" and "Последняя работа над кодом: 2026-07-29, коммит `c6197ad`". Actual: 92 non-pg + 24 pg = 116, and `src/`/`tests/` were last touched at `098f9da` (2026-08-17) and `34d1cc7` (2026-08-14). It also says "Открытая итерация: 3.2 (не начата)", which matches `ITERATION`, but the surrounding numbers do not. Per vNext §0.2, `state.md` is priority #2 — a stale #2 is an architectural hazard, not a cosmetic one.
- **No claim below is derived from documentation alone unless explicitly marked DOCUMENTED.**

---

# Compatibility Matrix

| # | Area | Current implementation | Grade | Class |
|---|---|---|---|---|
| 1 | Business State (entities) | 8 tables: `business, product, deal, deal_line, stock_movement, signal, question, audit_log` (`models.py`) | TESTED / PROVEN-CI | **KEEP** |
| 2 | Money invariant | int minor units + `currency` on `deal_line`; `business.currency`; arch test bans Float/Numeric; hook blocks at edit | TESTED | **KEEP** |
| 3 | Currency-beside-amount, completeness | `DealOut.margin_minor` and `audit_log` `deal_created` payload carry **no** currency; `product.*_price_minor` carry none | IMPLEMENTED (gap) | **ADAPT** (FR-22, in flight) |
| 4 | `NULL ≠ 0` | `cost_price_minor`/stock nullable; `get_stock` returns `None` at zero movements | TESTED | **KEEP** |
| 5 | Ledger discipline | Stock derived from movements; compensating entries only (`cancel_restock`, `return_restock`) | TESTED / PROVEN-CI | **KEEP** |
| 6 | Tenant isolation | `business_id` everywhere + composite FKs `(business_id, product_id)`/`(business_id, deal_id)` | TESTED / PROVEN-CI | **KEEP** |
| 7 | Provenance / SourceEvidence | **Nothing.** No source, no evidence ref, no freshness, no verification status | — | **MISSING** |
| 8 | Business Event vs Signal | One `signal` table serves both; `stock_depleted` is a core event consumed by a role | IMPLEMENTED | **ADAPT** |
| 9 | Signal = fact, not conclusion | `FORBIDDEN_FACT_KEYS` in `signals.emit` + hook + no column in schema | TESTED | **KEEP** |
| 10 | Deliberation plane | Does not exist | — | **MISSING** (correctly) |
| 11 | Durable workflows | **Nothing.** `purchaser.review()` is a manual in-process sweep: no run id, no checkpoint, no retry, no scheduler | — | **MISSING** |
| 12 | Idempotency | Product get-or-create via savepoint (`_get_or_create_product`); **deal idempotency SPEC'd, not implemented** | IMPLEMENTED / DOCUMENTED | **ADAPT** (FR-19) |
| 13 | Roles | `roles/purchaser.py` only; logist logic lives in `services/deals.py`; direction guarded by 2 arch tests + hook | TESTED | **KEEP** + naming **ADAPT** |
| 14 | Digital Professions | Concept absent from code | DOCUMENTED | **MISSING** |
| 15 | Skills (product) | Absent | DOCUMENTED | **MISSING** |
| 16 | Skills (dev harness) | 3 skills × 2 dirs (`.claude/skills`, `.agents/skills`), drift-guarded by `test_harness_sync.py` | TESTED | **KEEP** |
| 17 | LLM / AgentRuntime / Hermes | **No LLM code at all.** Boundary enforced negatively by arch test + hook naming `src/aioffice/llm/` | TESTED (vacuously) | **MISSING** (adapter) |
| 18 | Agent Communication Bus | Absent | — | **MISSING** (correctly) |
| 19 | Collective Decision Engine | Absent | — | **MISSING** (correctly) |
| 20 | Verification & Trust lifecycle | Absent. No DRAFT→CHECKED→VERIFIED→APPROVED→COMMITTED anywhere | — | **MISSING** |
| 21 | Decision Assurance Levels | Absent as a concept; system is de-facto uniformly DAL-0 | — | **MISSING** (compliant) |
| 22 | Reasoning Budget | Absent in code; cost-accounting model pre-decided in `state.md` | DOCUMENTED | **MISSING** |
| 23 | Memory M0 | Postgres/SQLAlchemy business tables | TESTED | **KEEP** |
| 24 | Memory M1–M5 | Evidence Registry, Task Memory, Business Knowledge, Experience, Skill Library — none exist | DOCUMENTED | **MISSING** |
| 25 | Policy / Approval | Owner-confirmation implemented concretely (`confirm_return_restock`, question queue); **no policy engine, no risk levels, no `Approval` entity** | IMPLEMENTED (partial) | **ADAPT** |
| 26 | Action Layer / blast radius | **No external side effects exist.** All effects are DB writes in one transaction | — | **MISSING** (compliant today) |
| 27 | Connectors | None. `deal.channel` is a `String(20)` defaulting to `"manual"`, no CHECK | IMPLEMENTED (stub) | **ADAPT** |
| 28 | Audit / explainability | `audit_log` written on deal create, status change, receive, inventory, restock. **Also read as business state** by `purchaser._restock_confirmed` | TESTED | **ADAPT** |
| 29 | Evals / Agent CI | pytest + arch tests + hooks + CI (ruff/format/mypy/split pg job/gitleaks). **No AI evals** (nothing AI to eval) | TESTED | **KEEP** + **MISSING** (AI evals) |
| 30 | Owner Cockpit | 3 endpoints: `/health`, `/businesses`, `/deals`. No status-change endpoint, no auth, no tenant context | IMPLEMENTED (minimal) | **ADAPT** |
| 31 | Business Compiler / onboarding | Fully specified in `docs/entry-layer.md`, zero code | DOCUMENTED | **MISSING** |

---

# KEEP

Each entry: evidence → vNext target → why it survives → what must not change.

### K1. Money as integer minor units + currency
- **Evidence:** `models.py:90-91,166-167` (`sale_price_minor`, `cost_price_minor`, `unit_price_minor`, `currency: String(3)`); `tests/test_architecture.py:40-57` (`test_money_columns_are_integers`, `test_no_float_or_numeric_columns_in_core` — `Numeric` catches `Float` by inheritance); `.claude/hooks/check_edit.py:check_money` blocks at edit time; `deals.py:176-180` `CurrencyMismatchError`.
- **vNext target:** §4.2, §25.1 — unchanged, explicitly preserved.
- **Grade:** TESTED (ran green).
- **Risk:** none. **Must not change:** §28 forbids touching money invariants without SPEC.

### K2. `NULL ≠ 0`
- **Evidence:** `stock.get_stock()` returns `None` when `count == 0` (`stock.py:56-68`) — *deliberately distinct from a zero sum*; `purchaser.receive_stock` raises `BlindStockError` rather than materialising a stock figure (`purchaser.py:174-195`); `Velocity.per_day_known` (`purchaser.py:90-100`); `on_stock_depleted` omits `lost_revenue_minor_per_day` entirely when unknown rather than emitting 0.
- **vNext target:** §4.2, §25.1.
- **Grade:** TESTED.
- **Note:** this is the single most vNext-aligned decision in the codebase — it is AO-P01/AO-P03 expressed in a type.

### K3. Ledger discipline / stock derived from movements
- **Evidence:** no `stock_qty` column on `Product` (docstring `models.py:71-79` states this explicitly); compensations only, kinds whitelisted in `stock.add_movement` (`stock.py:79-87`); `uq_movement_deal_product_kind` (`models.py:187`).
- **vNext target:** §4.2 "Ledger/history не переписывается", "Справочник не подменяет фактическую историю".
- **Grade:** TESTED; PROVEN-CI for the cross-transaction guard.

### K4. Tenant isolation via composite foreign keys
- **Evidence:** `models.py:148-159, 186-198` — `ForeignKeyConstraint(["business_id","product_id"], ["product.business_id","product.id"])`. A row whose `business_id` points at tenant A and `product_id` at tenant B is impossible at DB level, not by query discipline. Backed by `uq_product_business_scoped_id` / `uq_deal_business_scoped_id` as FK targets. `tests/test_architecture.py:26-32` asserts every table has `business_id`.
- **vNext target:** §4.2, §25.1.
- **Grade:** TESTED (schema) / PROVEN-CI (`test_fr9_deal_line_cannot_point_at_foreign_product_on_postgres`, `test_fr9_movement_cannot_point_at_foreign_product_or_deal_on_postgres`).
- **This is stronger than vNext requires and should be treated as a template** for every new table.

### K5. Signal = fact, not conclusion
- **Evidence:** `signals.py:10` `FORBIDDEN_FACT_KEYS = {"conclusion","verdict","recommendation","advice"}` raising `ConclusionInSignalError`; no conclusion column in `models.Signal`; hook `check_signal_purity` scans role files for those keys.
- **vNext target:** §5.2 — explicitly preserved ("signals остаются facts-only", §25.2).
- **Grade:** TESTED.

### K6. Dependency direction: roles → core, never back
- **Evidence:** `tests/test_architecture.py:95-111` (`test_core_does_not_import_roles`) and `:77-92` (`test_roles_do_not_import_each_other`); duplicated in the hook (`check_core_independence`, `check_role_isolation`); the design pays for it — core emits `stock_depleted` into the bus and `purchaser.review()` picks it up (`deals.py:255-271` ← `purchaser.py:_unhandled_depletions`), rather than core calling the role.
- **vNext target:** §4.2 "Core не зависит от конкретной профессии", §25.1 "role does not command role".
- **Grade:** TESTED.

### K7. Owner has the last word on irreversible stock effects
- **Evidence:** `deals._on_returned` asks rather than acts (`deals.py:361-386`); `purchaser.confirm_return_restock` requires explicit owner action and is double-guarded (application check + `uq_movement_deal_product_kind` + audit-trail check for the no-movement case) (`purchaser.py:278-359`).
- **vNext target:** §16 LEVEL 5, §25.1 "human approval for expensive/irreversible actions".
- **Grade:** TESTED / PROVEN-CI (`test_fr13_concurrent_confirm_returns_domain_error_on_postgres`).
- **Caveat:** this is one hardcoded approval, not a policy mechanism — see A5.

### K8. Deterministic-first execution (AO-P02)
- **Evidence:** zero probabilistic code paths. Integer-only velocity math (`purchaser.py:_window_sales`, `sales_velocity`), integer division for lost revenue (`purchaser.py:503-505`), no float anywhere in `src/`.
- **vNext target:** AO-P02, DAL-0.
- **Grade:** TESTED.

### K9. Development harness (CI, hooks, arch tests, skills, dual review agents)
- **Evidence:** `.github/workflows/ci.yml` — ruff, `ruff format --check`, `mypy src`, split pytest jobs, `AIOFFICE_REQUIRE_PG=1` **plus** an independent junit-XML check that fails on `total == 0 or skipped > 0`, gitleaks pinned to 8.24.3 scanning full history with a written rationale for why a range scan is a liar. `.claude/hooks/check_edit.py` blocks invariant violations at edit time. `tests/test_harness_sync.py` fails on drift between `.claude/skills/` and `.agents/skills/`.
- **vNext target:** §20, §26.
- **Grade:** TESTED (harness sync ran green); CI itself not re-run here.
- **This is genuinely ahead of most projects at this stage and should not be diluted during migration.**

---

# ADAPT

### A1. `signal` table conflates Business Event and Signal
- **Current:** one table, one bus. `stock_depleted` is emitted by the *core* (`deals.py:259-271`) and consumed by the *purchaser role* (`purchaser.py:_unhandled_depletions`) — that is a Business Event in vNext terms. `stockout`, `stale_position`, `velocity_change`, `stock_mismatch` are Signals. They are distinguished only by `type` string.
- **Evidence:** `models.py:215-228`; `REVIEW-iter3.md` §"Адресный долг" item 5 already names this ("Шина сегодня одна на всех… потребителю приходится знать наизусть, какие типы его") and defers it to iteration 4.
- **vNext target:** §5.1 vs §5.2 — separate planes.
- **Migration risk:** MEDIUM. Splitting the table breaks `_unhandled_depletions`, whose correctness argument (fact is "handled" iff a later `stockout` exists for that product) depends on both types living in one ordered query (`purchaser.py:398-405`).
- **Dependencies:** must come **after** an explicit "fact handled" marker (debt item 2), not before.
- **Do not change yet:** the single-table read in `_unhandled_depletions`, and above all **do not add a lower time bound to that scan** — that exact optimisation was a closed defect.

### A2. Deal idempotency — specified, not implemented
- **Current:** `create_deal_with_product` has **no** `idempotency_key` parameter (`deals.py:147-158`). There is no `deal.idempotency_key` column and no revision 0005. A code comment at `deals.py:167-172` already reasons about FR-19 ordering — the *precondition* was landed (`initial_stock < 0` moved into the argument-validation block, commit `098f9da`, covered by `test_fr19_negative_initial_stock_rejected_before_any_side_effect`, proven by fix-removal per SPEC), the feature was not.
- **Evidence:** `SPEC-iter3.2.md:191-283` (FR-19) and `:370-382` (revision 0005 schema) vs actual `models.py` and `alembic/versions/` (head = 0004).
- **vNext target:** §6.1 durable workflow idempotency keys; §17.3 side-effect idempotency.
- **Grade:** DOCUMENTED (feature) / IMPLEMENTED+TESTED (precondition only).
- **Migration risk:** LOW-MEDIUM, and it is the **correct next step** — it is the only vNext-required mechanism that iteration 3.2 already has an approved SPEC for.
- **Dependency:** SPEC-iter3.2 correctly refuses to expose `channel` to clients until a channel enum exists, because `channel` participates in the unique key. Honour that ordering.

### A3. Currency does not accompany every amount
- **Current:** `DealOut.margin_minor` has no currency field (`api.py:35-41`); `audit_log` payload for `deal_created` carries `unit_price_minor` bare (`deals.py:297-305`); `product.sale_price_minor`/`cost_price_minor` carry none. By contrast `stockout` signals **do** attach `"currency": business.currency` (`purchaser.py:506-507`) — the discipline exists, unevenly.
- **vNext target:** §4.2 money invariant.
- **Grade:** IMPLEMENTED gap, already scoped as FR-22 in `SPEC-iter3.2.md:323-348`.
- **Risk:** LOW. Additive.

### A4. `audit_log` doubles as a business-state source
- **Current:** `purchaser._restock_confirmed` (`purchaser.py:75-87`) queries `audit_log` for `action == "return_restocked"` to decide whether a return was already confirmed — because in the blind-stock case no movement exists to check. So the audit journal is load-bearing state, and `SPEC-iter3.2.md:382-388` adds an index on it precisely because it became a hot path.
- **vNext target:** §19 audit is explanation and trail; §4 Business State is the fact store. These should not be the same object.
- **Migration risk:** MEDIUM. The current behaviour is *correct* and defended in the docstring; changing it means introducing an explicit "return confirmed" fact. Do not touch it opportunistically — it is exactly the kind of thing §28 calls an architecture change.
- **Also relevant to provenance (M2 below):** when a real provenance/evidence model lands, this is the natural place to re-home this fact.

### A5. Approval is hardcoded, not policy-driven
- **Current:** exactly one approval gate exists, expressed as a question in the queue plus a service function the owner must call (`deals._on_returned` → `purchaser.confirm_return_restock`). Actor is a free string defaulting to `"owner"` (`purchaser.py:175, 204, 279`) — there is no identity, no authorization, no risk level, no `Approval` row.
- **vNext target:** §16 Action Risk scale LEVEL 0–5; §4.1 `Approval` entity; AO-P10 policy outside reasoning.
- **Migration risk:** HIGH at iteration 4, LOW today. `dev-kickoff.md` §4 iteration 4 is "готовит сам → владелец подтверждает" — a *second* approval gate. Building it ad-hoc a second time is how "policy in code" becomes permanent.
- **Recommendation:** iteration 4 is the natural, cheap moment to introduce a minimal `Approval` entity + risk level instead of a second bespoke gate. **This requires a SPEC** (§0.3 lists policy/approval as an architectural layer).

### A6. Role/service placement is asymmetric
- **Current:** `roles/purchaser.py` exists; the logist is `services/deals.py`. Both arch tests and the hook treat `services/` as core-that-must-not-import-roles. So logist logic is structurally classified as core.
- **Evidence:** `test_core_does_not_import_roles` includes `services/*.py`; `CLAUDE.md` architecture section promises `src/aioffice/roles/<роль>.py (с итерации 3)`.
- **vNext target:** §7 Digital Profession = Role + Skills + Workflows + …
- **Risk:** MEDIUM if moved. Moving `deals.py` into `roles/logist.py` would *break* the current guard semantics (a role calling `stock`/`signals`/`questions` is fine, but `purchaser` importing `logist` would then be a violation — and today's `_unhandled_depletions` design exists precisely to avoid that). **Do not move it as part of a refactor.** Resolve it when Digital Professions are actually introduced.

### A7. `deal.channel` as connector stub
- **Current:** `String(20)`, default `"manual"`, no CHECK, not exposed by the API. `REVIEW-iter3.md` debt item 4 lists it among enum-less columns; `SPEC-iter3.2.md:200-210` refuses to expose it until an enum exists.
- **vNext target:** §18 connectors normalise the outside world into facts/events; Domain Core must not know the transport.
- **Risk:** LOW now, HIGH once a real connector lands (webhooks replay → the idempotency key includes `channel`).

### A8. Entry layer / Owner Cockpit
- **Current:** three endpoints, `business_id` accepted from the request body and never verified (`api.py:1-4, 73-97` — the docstring says so plainly, as does `README.md` and `state.md` "Предусловия выхода наружу"). `transition()` exists in `services/deals.py` but **is not reachable from the API** — `SPEC-iter3.3.md:128-142` (FR-23) notes this.
- **vNext target:** §22 Owner Cockpit; tenant context from identity.
- **Risk:** the honesty here is exemplary; the gap is known, documented in three places, and gated behind an explicit "выход наружу" iteration. Nothing to fix now.

---

# DEPRECATE

**Nothing in the current runtime should be deprecated.** I looked specifically for the §25.3 anti-patterns (free-form multi-agent chat, one giant prompt per profession, consensus-as-truth, unverified AI output as final, silent self-modification, LLM memory as source of truth, side effects straight from reasoning, vendor runtime as domain core, AI everywhere) and found **zero instances in `src/`, `tests/`, or `alembic/`** — trivially, because there is no AI code at all.

Two **documentation-level** items are candidates for deprecation-by-supersession, not deletion:

1. **`CLAUDE.md`/`AGENTS.md` rule 6 as an absolute** ("Роли ядра — код, не LLM-агенты. LLM ровно в трёх точках"). vNext §25.2 explicitly revises this rule while ruling that "**до отдельного migration SPEC текущий код продолжает жить по старому правилу**". The rule is not wrong today; it is **wrong as stated permanently**. See Canon Conflicts C1.
2. **`docs/workflow.md` line 3** ("Сейчас открыта: итерация 3 — закупщик, счёт") — factually superseded by `ITERATION` (3.2). Stale, not architectural.

I am explicitly **not** recommending deprecation of: the single signal bus (adapt, A1), `audit_log`-as-state (adapt, A4), `services/deals.py` placement (adapt, A6), or the SQLite-primary test strategy (see Migration Risks R6).

---

# MISSING

Ordered by vNext dependency depth. "MISSING" here means *verified absent from code and tests*, not *should be built now*.

### M1. Provenance / SourceEvidence — the keystone gap
- **Checked:** grepped `src/`, `tests/`, `alembic/` for `provenance|evidence|source_ref|verification` → **only hits are `.claude/.agents` policy filenames in `test_harness_sync.py`**. `audit_log` has `actor/action/entity/entity_id/payload/at` — no source, no hash, no `observed_at`/`retrieved_at`, no freshness, no verification status. `signal.fact` is free-form JSON carrying `product_id` references only.
- **vNext target:** §4.2 "Критический факт имеет provenance"; §12.4 Fact Promotion; §12.5 external-evidence fields; M1 Evidence Registry; §27 Phase 2.
- **Consequence:** AO-P03 and AO-P08 cannot be satisfied at all until this exists. Every higher layer (verification, CDE, memory retrieval order, DAL) references evidence. **This is the single correct first build.**
- **Risk of building it:** LOW-MEDIUM, purely additive — new tables, no change to existing invariants.

### M2. Durable workflows
- **Checked:** no `WorkflowRun`, no run id, no checkpoint, no retry, no scheduler. `purchaser.review()` (`purchaser.py:513-628`) is a synchronous full-tenant sweep with in-sweep dedup only, and `REVIEW-iter3.md` debt item 1 states plainly that it has **no lock** and that two concurrent sweeps would emit paired duplicate signals — deferred as "предусловие итерации с планировщиком".
- **vNext target:** §6, §6.1.
- **Hard dependency:** a scheduler requires `pg_advisory_xact_lock` on `business_id` for the **whole** sweep (the debt entry is specific about this, and about *why* per-product locking is insufficient: dedup is tenant-wide). Do not introduce background execution without it.

### M3. Verification & Trust pipeline / output lifecycle / DAL
- **Checked:** no DRAFT/CHECKED/VERIFIED/APPROVED/COMMITTED anywhere. The only status machines are `DealStatus` (business domain) and `QuestionStatus` (queue) — different concepts, do not conflate.
- **vNext target:** §12, §13, AO-P13.
- **Note:** today everything is DAL-0, so `FINAL`-without-verification-policy cannot occur. The gap only becomes live at the first reasoning step.

### M4. Digital Professions, product Skills, AgentRuntime, ACB, CDE, Reasoning Budget
- **Checked:** all absent. No `skills/` directory for business capabilities; the three `SKILL.md` files that exist (`iteration`, `preflight`, `security-pass`) are **development-harness** skills for Claude Code/Codex, not AIOffice product Skills — worth stating explicitly, because the directory shape is identical and could be mistaken for Phase 3 progress.
- **vNext target:** §7, §8, §9, §10, §11, §14; §27 Phases 3–6.
- **Compliance:** §28 forbids building most of these now. Absence is correct.

### M5. LLM adapter — the guard is vacuous
- **Checked:** `src/aioffice/llm/` **does not exist**. `test_llm_sdk_only_via_adapter` (`tests/test_architecture.py:114-127`) walks `src/**/*.py`, skips anything with `llm` in its path, and asserts no `anthropic|openai|litellm|google.genai|mistralai` imports. With zero such imports repo-wide, **the test passes vacuously and would keep passing if the adapter directory were never created**. Same for the hook's `check_llm_adapter`.
- **This is not a defect** — it is a correctly-placed tripwire. But it must not be cited as evidence that "the LLM boundary is enforced/tested." It is evidence that *violations would be caught*, not that a boundary exists.
- **Relevant pre-decisions in `state.md`:** model tied to task class (not to role), region-specific profiles, self-hosted LiteLLM gateway, fake adapter only in tests, per-call cost accounting at sub-minor integer scale. These are DOCUMENTED and unusually well thought through; they land in iteration 6.

### M6. Action Layer & connectors
- **Checked:** no HTTP client, no MCP, no browser, no outbound anything. Every side effect in the codebase is a DB write inside one transaction. `connectors/` does not exist.
- **vNext target:** §17, §18.
- **First collision:** iteration 4 sends a purchase order. That is the first LEVEL 4/5 external action in the product's life.

### M7. Memory M1–M5, Business Compiler, AI evals
- **Checked:** absent. `docs/foundation.md` §7 (two stores: operational DB + experience memory) and `dev-kickoff.md` §3 (`lesson`, `recommendation`, `connector`, `supplier` tables) describe them; no code, no migration.
- **AI evals:** correctly absent — there is no AI output to evaluate. The existing eval-shaped machinery (arch tests, fix-removal discipline, gitleaks-proven-with-a-planted-key) targets deterministic code and is the right foundation to extend.

---

# Canon Conflicts

Per `CLAUDE.md` and vNext §0.2, conflicts are raised, not resolved by an implementer. These are raised.

**C1 — Rule 6 stated as absolute in `CLAUDE.md`/`AGENTS.md`, revised in vNext §25.2.**
`CLAUDE.md` "Железные правила" item 6: "Роли ядра — код, не LLM-агенты. LLM ровно в трёх точках… Нарушение любого — переделка, а не обсуждение." vNext §25.2 places this rule under "Пересматривается" (deterministic remains default; bounded AI allowed at explicit reasoning steps) with a standstill clause. An implementer reading `CLAUDE.md` alone — which is what happens in a fresh session, since it is auto-loaded — receives the un-revised form. Suggested resolution: one annotated line in `CLAUDE.md`/`AGENTS.md` pointing at §25.2. **Owner decision, not mine to make.**

**C2 — The LLM point-count differs across three canon documents.**
`CLAUDE.md`/`AGENTS.md`: "ровно в трёх точках: классификатор онбординга, формулировка реплик, консалтинг". `docs/core-roles.md` §7: "LLM используется ровно в двух местах" + "Плюс классификатор онбординга". `dev-kickoff.md` §2: three points, but the middle one is "шаблоны БЕЗ LLM; малый класс только для свободных уточнений". Same intent, three literal statements. Cosmetic today; becomes a real ambiguity at iteration 6.

**C3 — `docs/aioffice-canon-index.yaml` is a third copy of the invariant index, and it has already drifted.**
vNext §31 contains a machine-readable index and states it is "**индекс, а не второй источник истины**". `docs/aioffice-canon-index.yaml` is a *separately maintained* variant of it, and the key names already differ: `decision_engine` vs `collective_decision_engine`; `may_contain_model_opinion` vs `model_opinion_allowed`; `direct_business_state_write` vs `direct_agent_state_write`/`direct_state_write`; `requires_policy_check` vs `policy_check_required`. The YAML also adds `must_read_before` and `updated`, which §31 does not have. Note the project *already knows* this failure mode and built `test_harness_sync.py` to prevent exactly it for skills — but there is **no drift test between §31 and the YAML**. Same class of defect, unguarded. This is the most concrete, cheapest finding in this audit.

**C4 — Sub-minor money scale for LLM cost is decided in `state.md` but absent from vNext.**
`state.md` (2026-08-10 strategic decisions) rules that per-call LLM cost must **not** be rounded to minor units at write time, and may be stored in an integer scale finer than minor units with an explicit multiplier — explicitly arguing that a per-call metric "деньгами в смысле правила 3 не является". vNext §4.2 states the money invariant without this carve-out, and §28 forbids changing money invariants without a SPEC. The carve-out is well-reasoned and I am not disputing it — but it currently lives only in the priority-#2 document, and it is a **money-model decision**. It should be reflected in the canon before iteration 6, or the first implementer to read §28 will (correctly) refuse to build it.
Mechanical note: the existing guards would *not* catch this either way — `test_money_columns_are_integers` requires Integer (satisfied by a nano-scale int column) and the hook only blocks float. So the guards will silently permit whichever interpretation is coded.

**C5 — Two roadmaps, no mapping.** `dev-kickoff.md` §4 (iterations 0–8, "порядок жёсткий") and vNext §27 (Phases 0–10) are independent sequences over the same product. They agree on direction and disagree on order: dev-kickoff's iteration 4 (дозаказ) is vNext's Phase 6/7 territory and structurally requires Phase 2 (evidence), Phase 4 (verification), plus Action Layer and Policy. `CLAUDE.md` "Процесс" still cites dev-kickoff §4 as the iteration plan. **This is the decision the architect actually needs to make, and it needs to be made before iteration 4 starts, not during it.**

**C6 — `docs/state.md` is stale** while holding priority #2 in vNext §0.2 ("что реально реализовано и доказано сейчас"). Specific inaccuracies verified this session: test count (108 claimed / 116 actual, 84 non-pg claimed / 92 actual green), last code commit (`c6197ad` 2026-07-29 claimed; actually `098f9da` 2026-08-17). A document whose stated job is "what is proven" being wrong about what is proven is an evidence-integrity problem, not a typo.

**C7 — `docs/workflow.md` header says iteration 3 is open;** `ITERATION` says 3.2. Minor, same class as C6.

---

# Premature vNext Mechanisms

I looked hard for these. **In the runtime: none.** No swarm, no forum, no consensus, no self-modification, no shared agent write access, no Kafka/Temporal, no custom AgentRuntime, no speculative Skills library, no UI ahead of the operational loop. Every §28 prohibition is respected.

Three items in the **development harness** deserve mention — none is a violation, all three are worth the architect's attention:

**P1 — Reviewer independence is weaker than AO-P04 assumes.**
`.claude/agents/reviewer.md` and `.codex/agents/reviewer.toml` implement vNext §26.3 (independent reviewer). But in the Claude harness, implementer and reviewer are the same model family with the same context — AO-P04 explicitly warns that "второй запуск того же агента" is not independent verification for high-risk decisions. The Codex contour exists precisely to give a different failure mode, and **`AGENTS.md:69-98` documents that it is currently not in effect**: project-local config, hooks and exec policies (including `sandbox_mode = "read-only"` on both review agents) are disabled until the project is marked trusted, and only skills load. So the read-only review sandbox is, in the document's own words, "на бумаге есть, а в работе не включена". Fixing it requires a manual edit to `~/.codex/config.toml`, outside the repo. UNKNOWN whether it has been done on this machine — I did not read the user's global config.

**P2 — The canon index YAML** (C3 above) is arguably a premature machine-readable layer: it duplicates §31 without a consumer and without a drift guard. Either give it a drift test or generate it from §31.

**P3 — `CLAUDE.md`'s "одно ревью на одно состояние дерева" rule** is a reasoning-budget/duplicate-work-suppression mechanism (vNext §14.3) applied to the *development* process before any such mechanism exists in the product. That is the right order — noting it as a positive precedent, not a problem.

---

# Migration Risks

**R1 — Losing the concurrency proofs (HIGHEST).** The most valuable, least visible asset in this repo is a set of race conditions reproduced **deterministically, without threads or timing** (`state.md`: "дисциплина блокировок и все воспроизведённые гонки — детерминированно"). The lock order **business → deal → product**, the `FOR NO KEY UPDATE` choice on the business row (`questions.lock_queue` docstring explains it conflicts-with-`FOR UPDATE` vs implicit FK `FOR KEY SHARE` locks and would otherwise deadlock the tenant), and the READ COMMITTED dependence of `_get_or_create_product` recovery are all **correctness preconditions**, not optimisations. Any vNext layer that introduces new writers (workflow runner, action layer, approval engine) enters this lock graph. Mitigation: every migration SPEC must state where it sits in the lock order and which isolation level it assumes.

**R2 — Reintroducing closed defects via "obvious" optimisations.** Two are named with their exact shape in `REVIEW-iter3.md`: (a) adding a lower time bound to `_unhandled_depletions` before an explicit handled-marker exists — this *was* the defect ("обработанность из часов"); (b) touching `uq_movement_deal_product_kind`'s `kind` column semantics, which is the double-write barrier. A migration that splits events from signals (A1) will be tempted by both.

**R3 — Second bespoke approval gate at iteration 4** (see A5). Once two hardcoded gates exist, a policy engine becomes a rewrite instead of a generalisation.

**R4 — Provenance retrofitted late.** Adding source/evidence columns after `supplier`, `purchase_order`, `invoice`, `payment_fact` exist is the same class of mistake as retrofitting `business_id` — which this project explicitly refused to make ("прикручивать её задним числом дороже всего", dev-kickoff §3). The lesson is already in the project's own words; it applies verbatim to provenance.

**R5 — Alembic revisions 0003/0004 have no pre-flight data validation.** Documented debt item 3: a dirty dev/staging DB will abort mid-revision with a raw PostgreSQL error. Any migration wave amplifies this. Must be closed before first real deployment; not urgent while no production DB exists.

**R6 — SQLite-primary testing.** 92 of 116 tests run on SQLite in-memory, where `FOR UPDATE` is a no-op. All lock-discipline claims rest entirely on the 24 pg tests — which I could not run here (proxy). If the pg job ever silently degrades, the *entire* concurrency story becomes unverified while the suite stays green. CI has two independent guards against exactly this (`AIOFFICE_REQUIRE_PG=1` **and** the junit `skipped == 0` check), which is the correct design. Treat those two guards as load-bearing infrastructure, not CI hygiene.

**R7 — `channel` opened before an enum exists** would put unvalidated client input into a column that participates in the idempotency unique constraint. `SPEC-iter3.2.md` already forbids this; keep the ordering.

**R8 — Canon fragmentation** (C1–C7). Seven documents, three of them normative, two roadmaps, one duplicated index, one stale state file. The failure mode is an implementer picking a defensible-but-wrong reading. The project has already solved this once for skills with a drift test; the same instinct applies to canon.

---

# Dependency-Ordered Migration Sequence

Proposed order. **This is analysis, not a plan of record — each step needs its own approved SPEC per vNext §0.2/§28.**

**Step 0 — Canon hygiene (no code).** Resolve C1–C7: annotate rule 6; unify the LLM point-count; either drift-test or generate `aioffice-canon-index.yaml` from §31; land the sub-minor money carve-out (C4) in canon; refresh `state.md` and `workflow.md`; **and decide the roadmap reconciliation (C5)**. Blocks everything. Cheapest step with the highest leverage.

**Step 1 — Finish iteration 3.2 as specified.** FR-19 idempotency, FR-20 purchase snapshot on the deal line, FR-22 currency-beside-amount, revision 0005, CI supply-chain hardening. Already SPEC'd and owner-reviewed. Delivers vNext §17.3 side-effect idempotency and closes the §4.2 currency gap. **Do not expand this scope with vNext work.**

**Step 2 — Iteration 3.3 (sale semantics), owner decision still open** per `SPEC-iter3.3.md:86`. FR-21's single physical definition of a completed sale is a prerequisite for any forecasting/verification layer, because a recomputation gate is meaningless if "a sale" has two definitions. `REVIEW`/`SPEC` note this definition has diverged three times already.

**Step 3 — vNext Phase 2: provenance + evidence contract (M1).** Additive tables: `SourceEvidence`/evidence registry, fact promotion status, `DecisionArtifact` skeleton. Nothing above this is buildable without it. Lowest-risk vNext step.

**Step 4 — Explicit "fact handled" marker on the bus**, then (and only then) the event/signal plane split (A1) and the `_unhandled_depletions` scan bound. Strict order, per debt item 2.

**Step 5 — Minimal Policy/Approval before iteration 4's reorder** (A5): `Approval` entity + Action Risk level, replacing the second bespoke gate. Pairs naturally with the durable-workflow minimum (M2: run id, current step, idempotency keys, completed side effects) — because a purchase order is the first process that outlives a request.

**Step 6 — Action Layer + first connector**, with §18's preference order (direct API > MCP > browser > scraping) and mandatory idempotency strategy. Requires the `channel` enum first (R7).

**Step 7 — Verification prototype on one output** (vNext Phase 4): draft → check → independent verify → final, measuring tokens/latency/correctness/false positives. This is the first place LLM code is needed, hence the first place `src/aioffice/llm/` becomes real — which is also when the vacuous guard (M5) becomes meaningful.

**Step 8+ — Digital Procurement pack, ACB experiment, Agent CI, second profession, cockpit.** Per vNext §27 Phases 5–10. Nothing here should be started early.

---

# Explicitly Do Not Change Yet

1. **Money / ledger / tenant invariants** — §28 prohibition, and they are the project's proven core.
2. **`uq_movement_deal_product_kind`** and the `kind` whitelist in `stock.add_movement` — the double-write/double-restock barrier.
3. **Lock order business → deal → product**, the `FOR NO KEY UPDATE` mode on the business row, and the READ COMMITTED assumption in `_get_or_create_product` and `stock.lock_product`. Each is documented with the failure it prevents.
4. **`_unhandled_depletions` full scan** — no lower time bound until an explicit handled-marker exists.
5. **Alembic revisions 0001–0004** — never edited retroactively; only new revisions on top.
6. **`signals.FORBIDDEN_FACT_KEYS`** and the no-conclusion-column schema decision.
7. **Core↔role import direction** and its two arch tests + hook. Do not relocate `services/deals.py` into `roles/` as a refactor (A6).
8. **The SQLite/pg split and both CI guards** on the pg job.
9. **`purchaser.py`** — `SPEC-iter3.2.md:135` records "инвариант 9: `roles/purchaser.py` не изменялся" for the in-flight iteration.
10. **The vacuous LLM guard** — leave it in place exactly as is; it is a tripwire, not dead code.
11. **`api.py`'s unauthenticated `business_id`** — do not "fix" it piecemeal; it is gated behind the dedicated outward-facing iteration listed in `state.md`.

---

# Unknown / Requires Validation

1. **PostgreSQL invariants not reproduced in this audit.** 24 pg tests skipped: `Proxy Authentication Required` pulling `testcontainers/ryuk`. Everything DB-level is PROVEN-by-CI-per-config, not by me. Validate by reading a recent green CI run, or by setting `AIOFFICE_PG_IMAGE` with a reachable registry/mirror.
2. **Fix-removal proofs not re-verified.** `state.md` asserts every guard has been shown to go red when its fix is removed. Read-only audit cannot confirm this. It remains the project's own claim.
3. **Codex trust level on this machine.** `AGENTS.md` documents that `.codex/` project-local config (including the reviewer's read-only sandbox) is inert until the project is trusted via `~/.codex/config.toml`. I did not read that file — it is outside the repository. **If it has not been set, independent-reviewer isolation (P1) is currently not in effect.**
4. **Whether revision 0003/0004 behave on a database with existing dirty rows** — debt item 3, unvalidated by design.
5. **Behaviour under real load and data volume** — `state.md` lists this as taken on faith; unchanged.
6. **LLM cost model ($1–3/user/month, dev-kickoff §2)** — an estimate, explicitly pending validation at iteration 8.
7. **Whether `docs/entry-layer.md`'s onboarding flow still matches vNext §21 Business Compiler.** I read headings only; a full reconciliation is a separate pass.
8. **Whether the owner intends `dev-kickoff.md` §4 or vNext §27 to govern sequencing** (C5). This is a decision, not a fact — it cannot be resolved by evidence.

---

# Final Assessment

**Compatibility: HIGH. Coverage: LOW. Risk of proceeding as-is: MEDIUM, and concentrated at exactly one point.**

The existing code does not fight vNext. Every invariant vNext §25.1 promises to preserve is implemented, tested, and in most cases defended in prose by the person who wrote it. The parts of vNext that are absent are absent because §28 says not to build them yet. There is no rot to clean up and no premature machinery to tear out — which, at Phase 1, is the best outcome available.

What the codebase has that vNext cannot give it: **proven concurrency discipline, a genuine `NULL ≠ 0` type discipline, DB-enforced tenant isolation via composite keys, and a development harness that has been shown to catch things.** These should be treated as the migration's constraints, not its raw material.

What vNext has that the codebase cannot yet reach: **everything above the fact layer.** The keystone is provenance/evidence (§4.2, §12, M1) — it is the cheapest missing piece, it is purely additive, and every other missing layer depends on it. It should be built before, not after, the entity model widens to suppliers, purchase orders and invoices, for the same reason `business_id` was built on day one.

The one thing that needs a human decision now, before any code: **two roadmaps are running in parallel and they diverge at iteration 4.** `dev-kickoff.md` schedules the purchase-order flow as the next major feature; vNext makes it dependent on three layers that do not exist. Resolving that ordering — and refreshing `state.md`, whose job is to be the truth about what is proven and which is currently wrong about it — is worth more than any code change on this list.

I have written nothing to the repository. The durable copy of this report is at `/home/leksenn/.claude/plans/perform-an-independent-read-only-async-taco.md`; say the word and I'll expand that file to hold the full text rather than a pointer.
