# AIOffice vNext — Canonical Compatibility Map

**Status:** CANONICAL MIGRATION MAP  
**Date:** 2026-08-22  
**Basis:** independent Claude Code + Codex audits  
**Parent canon:** `docs/architecture-vnext.md` v2.0

---

# 1. Executive Decision

The two independent audits agree on the central conclusion:

> **The existing deterministic transactional core must be preserved. It is the strongest proven part of AIOffice and is compatible with vNext.**

The apparent disagreement is about sequencing:

- Claude Code identified **provenance / Evidence Registry** as the keystone missing vNext layer.
- Codex identified **current monetary and commercial source-of-truth semantics** as the first thing that must be corrected.

The canonical arbitration is:

```text
CURRENT SOURCE-OF-TRUTH CORRECTIONS
        ↓
PROVENANCE / EVIDENCE CONTRACT
        ↓
ONE VERIFIED PROCUREMENT OUTPUT
        ↓
MINIMAL DURABLE WORKFLOW
        ↓
POLICY / APPROVAL / ACTION BOUNDARY
        ↓
DIGITAL PROCUREMENT PACK + EVALS
        ↓
ONE CONNECTOR
        ↓
OPTIONAL ACB / CDE EXPERIMENT
        ↓
RUNTIME / MEMORY EXPANSION ONLY IF EVIDENCE JUSTIFIES IT
```

This is now the default migration sequence.

---

# 2. Arbitration Principles

## P1 — Existing proof outranks architectural fashion

Anything already demonstrated through deterministic code, DB constraints, tests, concurrency proofs, tenant isolation, ledger discipline, or invariants is treated as an asset.

## P2 — Missing vNext functionality is not automatically a defect

Most vNext layers are intentionally absent today. That is compatible with controlled migration.

## P3 — Correct fact semantics come before verification

Verification cannot repair an ambiguous source of truth.

Before building verification, DAL, multi-agent reasoning, or evidence promotion, the underlying commercial facts must be unambiguous.

## P4 — Provenance must appear before the domain widens further

Once current monetary and sale semantics are corrected, provenance/evidence becomes the first new vNext foundation.

## P5 — Collective intelligence is an escalation mode

ACB/CDE/swarm work begins only after a single-worker verified baseline exists and can be measured against cost, latency, and correctness.

---

# 3. Canonical Compatibility Matrix

| Area | Status | Risk | Canonical decision |
|---|---|---:|---|
| Business State Core | KEEP | LOW | Preserve factual structured core |
| Integer money model | KEEP | LOW | Keep integer amounts |
| Currency completeness | ADAPT | MEDIUM | Finish currency-beside-amount work |
| Historical purchase cost / margin | ADAPT | HIGH | Snapshot transactional cost; mutable catalog values must not rewrite history |
| Commercial-sale definition | ADAPT | HIGH | One authoritative definition before forecasting/verification |
| NULL ≠ 0 | KEEP | LOW | Preserve exactly |
| Stock ledger | KEEP | LOW | Preserve append/compensation model |
| Tenant isolation | KEEP | LOW | Preserve `business_id` and composite-FK discipline |
| Concurrency / lock discipline | KEEP | HIGH if changed | Treat lock order/isolation as migration constraints |
| Signal = fact | KEEP | LOW | Preserve facts-only contract |
| Business Events vs Signals | ADAPT | HIGH | Split only after explicit handled/processed semantics exist |
| AuditLog | ADAPT | MEDIUM | Keep audit; stop using it as long-term substitute for missing business facts |
| Provenance / Evidence Registry | MISSING → EARLY BUILD | MEDIUM | First new vNext foundation after current source-of-truth fixes |
| Durable Workflows | MISSING | HIGH | Build only for a proven long-lived process |
| Operational roles | KEEP / ADAPT | MEDIUM | Preserve deterministic behavior; compose into professions later |
| Digital Professions | MISSING | MEDIUM | First pack: Procurement only |
| Product Skills | MISSING | MEDIUM | Inventory only Skills required by one output |
| LLM boundary | ADAPT | MEDIUM | Existing tripwire stays; real adapter appears with first reasoning task |
| Hermes / AgentRuntime | MISSING | MEDIUM | Do not abstract until a real portability need exists |
| Verification & Trust | MISSING | HIGH | Prototype on one professional output after evidence contract |
| Decision Assurance Levels | MISSING | MEDIUM | Start manual/static |
| Reasoning Budget | MISSING | MEDIUM | Introduce with first bounded reasoning task |
| Policy / Approval | ADAPT | HIGH | Generalize before a second bespoke external/financial approval flow |
| Action Layer | MISSING | HIGH | Introduce with first external side effect |
| Connectors / MCP | MISSING | HIGH | One connector only after idempotency/evidence/policy/action |
| Agent CI / Evals | MISSING | MEDIUM | Start with first AI Skill/output |
| Agent Communication Bus | MISSING / EXPERIMENTAL | MEDIUM | Experiment after single-worker baseline |
| Collective Decision Engine | MISSING / EXPERIMENTAL | HIGH | Evidence-based arbitration only |
| Owner Cockpit | DEFER | MEDIUM | Build after end-to-end operational loop |
| Development harness | KEEP / ADAPT | MEDIUM | Preserve dual-agent review; improve canon drift checks |

---

# 4. KEEP — Protected Assets

The following are migration constraints and MUST NOT be casually refactored.

## 4.1 Business State Core

Operational truth remains in structured business state, not model memory, prompts, or agent forums.

## 4.2 Money discipline

Business money remains integer-based and currency-aware.

## 4.3 NULL semantics

Unknown remains unknown. Unknown price, stock, or other business fact MUST NOT silently become zero.

## 4.4 Ledger discipline

Inventory is derived from movements. Corrections use compensating records rather than rewriting history.

## 4.5 Tenant isolation

`business_id`, scoped FKs, and DB-level tenant constraints remain mandatory for future entities.

## 4.6 Signals as facts

Signals remain factual observations. Recommendations and conclusions belong in typed analysis/decision artifacts.

## 4.7 Deterministic-first execution

Arithmetic, state transitions, validation, identity, idempotency, constraints, and policy checks remain deterministic where possible.

## 4.8 Concurrency proofs

Existing lock order, isolation assumptions, and PostgreSQL race-condition protections are load-bearing. Every new writer must declare where it sits in the lock graph.

## 4.9 Development harness

Architecture tests, hooks, split PostgreSQL CI, harness sync, and independent reviewer practice remain protected infrastructure.

---

# 5. ADAPT — Existing Areas That Evolve

## 5.1 Monetary and commercial source of truth

Before new vNext layers:

1. finish deal idempotency;
2. snapshot historical purchase cost on the transactional fact;
3. attach currency consistently to monetary outputs;
4. define one authoritative commercial-sale event/anchor;
5. calculate sales-value analytics from business-sale facts, not inventory movement proxies.

This is foundational source-of-truth work, not cosmetic cleanup.

## 5.2 Events and Signals

The current mixed bus may remain temporarily.

Do not split it until an explicit durable processed/handled marker exists. A time-window heuristic MUST NOT substitute for processing state.

## 5.3 Audit

AuditLog remains an audit trail, but should not become the permanent place where missing domain state is hidden.

Important approvals/confirmations should eventually receive explicit domain representation.

## 5.4 Approval

Current owner-confirmation logic is valid but bespoke.

Before a second materially different approval path appears, introduce the smallest general Approval/Policy model rather than duplicating hardcoded gates.

## 5.5 Roles

Do not mass-convert roles into LLM agents.

Current deterministic role logic remains valid. Later it becomes part of:

`Role + Skills + Workflows + Context + Permissions + Policies + Verification + Evals`.

---

# 6. DEPRECATE — Controlled Supersession

No current runtime subsystem requires wholesale deletion.

The following doctrines/semantics are superseded for future architecture:

1. **“LLM is forever allowed at exactly three hardcoded points.”**  
   This remains a current-runtime constraint until a migration SPEC, but not a permanent architectural rule.

2. **“Consulting permanently owns every conclusion.”**  
   Signals stay facts-only, but typed Analysis/Decision Artifacts may be produced by bounded workers and verification workflows.

3. **Mutable catalog price/cost as historical truth.**  
   Catalog values may remain reference values; they must not rewrite historical facts.

4. **Stock movement as universal commercial-sale truth.**  
   Inventory movement and commercial sale are distinct concepts.

---

# 7. MISSING — What Is Absent and When It Matters

## Build early

### 7.1 Provenance / Evidence Contract

Minimum useful version:

- `SourceEvidence`;
- source/source type;
- observed/retrieved timestamps;
- scope;
- evidence ref/hash;
- freshness policy;
- verification status;
- claim → verified fact promotion rule.

### 7.2 Minimal DecisionArtifact

Enough to preserve:

- finding;
- evidence refs;
- assumptions;
- verification records;
- status;
- required approval.

Do not design the full future CDE schema yet.

## Build after one verified output exists

- Verification lifecycle;
- manual/static DAL;
- Reasoning Budget;
- TaskEnvelope;
- first product Skill;
- minimal durable workflow.

## Build with the first real external side effect

- general Policy/Approval boundary;
- ActionExecution;
- connector action;
- idempotent execution;
- result validation.

## Experimental / later

- Agent Communication Bus;
- Collective Decision Engine;
- Hermes integration;
- multi-runtime AgentRuntime abstraction;
- swarms;
- experience memory;
- automatic DAL selection;
- automatic Skill promotion.

---

# 8. Canonical Dependency-Ordered Migration Sequence

## Step 0 — Canon hygiene

Documentation only.

- refresh `docs/state.md`;
- refresh stale workflow/iteration references;
- reconcile the legacy iteration roadmap with vNext phases;
- clarify legacy LLM/consulting rules as current-runtime constraints;
- prevent drift between Markdown invariant index and YAML projection;
- document any special integer scale used for AI usage cost.

No runtime changes.

## Step 1 — Complete current source-of-truth work

Finish the already-approved iteration 3.x obligations before adding new vNext architecture.

Priority:

1. deal idempotency;
2. transaction-level purchase cost snapshot;
3. currency completeness;
4. one commercial-sale definition and calculation source.

## Step 2 — Re-establish current PostgreSQL proof / pre-public substrate

Before higher layers rely on DB guarantees:

- current PostgreSQL invariant suite green;
- migration data preconditions;
- auth-derived tenant context before public exposure;
- readiness/config/logging/rate-limit safeguards when exposure begins.

This does **not** mean public deployment must precede vNext work. It means the factual substrate must have current proof.

## Step 3 — Provenance / Evidence Contract

First new vNext SPEC.

Build the smallest usable evidence model before suppliers, purchase orders, invoices, and external market facts proliferate.

## Step 4 — One verified Procurement output

Choose one concrete output, for example:

- reorder recommendation; or
- supplier comparison.

Implement:

```text
facts
→ draft
→ deterministic check
→ independent verification
→ verified artifact
```

Measure:

- correctness;
- unsupported claims;
- owner corrections;
- latency;
- token/cost.

## Step 5 — Minimal durable workflow

Only for the proven Procurement process.

Persist:

- run id;
- step;
- inputs;
- completed effects;
- idempotency;
- retries/timeouts;
- approval checkpoint;
- result.

Do not introduce Kafka, Temporal, or microservices.

## Step 6 — Policy / Approval / Action boundary

Before the first true external commitment:

```text
verified artifact
→ policy
→ owner approval where required
→ action
→ result validation
→ audit
```

## Step 7 — Digital Procurement Pack + Agent CI

Package:

`Role + Skills + Workflow + Context + Permissions + Policy + Verification + Tools + Evals`.

Freeze a single-worker baseline.

## Step 8 — One connector

Implement one real transport boundary only after the controls above exist.

Preference:

`Direct API > MCP > browser/computer-use > LLM scraping`.

## Step 9 — Collective intelligence experiment

Only now compare:

- solo;
- solo + verifier;
- small panel;
- 2–4 blind-first workers + shared evidence;
- arbiter.

Promotion criterion is measurable movement on the reliability/cost frontier, not “more agents”.

## Step 10 — Memory/runtime expansion when justified

Add M2–M5 memory planes or a separate AgentRuntime abstraction only when a real workflow or second runtime creates evidence that the abstraction is necessary.

---

# 9. Explicitly Do Not Change Yet

Until an approved SPEC says otherwise:

- do not rewrite deterministic roles into agents;
- do not change money/ledger/tenant/NULL invariants;
- do not edit historical Alembic migrations;
- do not change lock order or isolation assumptions casually;
- do not split Event/Signal storage before processed-state semantics exist;
- do not add a time lower-bound hack to signal handling;
- do not treat AuditLog as Evidence Registry;
- do not add LLM calls merely to “start vNext”;
- do not build ACB/CDE/Hermes/swarm in production;
- do not create broad Skill libraries;
- do not build a custom runtime;
- do not add Kafka/Temporal/microservices for future scale;
- do not build Owner Cockpit before a proven operational loop;
- do not expose public write paths before tenant identity is trustworthy.

---

# 10. Audit Disagreement Arbitration

## A. “Evidence first” vs “money semantics first”

**Decision:** current factual semantics first, then evidence.

Reason:

A provenance system can prove where a value came from, but cannot repair an ambiguous definition of “sale”, a mutable historical cost, or currency-free money.

Therefore:

```text
correct fact semantics
→ attach provenance
→ verify outputs
```

## B. Provenance is MISSING vs ADAPT

Claude effectively classified it as MISSING.  
Codex classified it as ADAPT because AuditLog/history provide partial internal provenance.

**Decision:** classify **Provenance/Evidence Registry as MISSING**, while recognizing AuditLog/history as reusable source material.

Audit history is not the canonical evidence contract because it lacks source authority, freshness, verification status, scope, and fact-promotion semantics.

## C. DEPRECATE count

Claude: no runtime subsystem should be deprecated.  
Codex: four legacy mechanisms/doctrines should be deprecated.

**Decision:** no wholesale runtime component is deprecated now. Four **semantics/doctrines** are marked for controlled supersession.

## D. Pre-public prerequisites before evidence

Codex places pre-public safeguards before evidence; Claude puts evidence earlier.

**Decision:** treat them as two tracks.

- Public-exposure safeguards block public exposure.
- Evidence work may proceed before public deployment.

However, any vNext layer that relies on a PostgreSQL property requires current proof of that property.

---

# 11. Immediate Canon Hygiene Findings

Before implementation resumes:

1. refresh `docs/state.md` to current HEAD/test reality;
2. reconcile legacy iterations with vNext phases;
3. update stale workflow iteration references;
4. clarify legacy LLM/consulting rules as current-runtime rules;
5. eliminate or detect drift between `docs/architecture-vnext.md` §31 and `docs/aioffice-canon-index.yaml`;
6. document the AI-cost integer scale separately from business-money minor units.

This is the recommended immediate next task.

---

# 12. Final Decision

AIOffice is **not entering an agent-runtime implementation phase yet**.

The project is entering:

> **Controlled vNext migration preparation**

with this immediate order:

```text
CANON HYGIENE
→ CURRENT SOURCE-OF-TRUTH ITERATIONS
→ PROVENANCE / EVIDENCE
→ VERIFIED PROCUREMENT OUTPUT
→ WORKFLOW / POLICY / ACTION
→ DIGITAL PROFESSION
→ CONNECTOR
→ COLLECTIVE INTELLIGENCE EXPERIMENT
```

This map is the bridge between the existing proven AIOffice core and the vNext architecture.
