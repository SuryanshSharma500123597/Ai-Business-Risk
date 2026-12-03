# Database Schema — AI Business Risk (Phase 1 freeze)

**Status:** Frozen at Phase 1. PostgreSQL 16 (prod/demo) / SQLite (tests) via SQLAlchemy 2.0 + Alembic.
Types below are Postgres; SQLite fallbacks: `UUID→CHAR(32)`, `JSONB→JSON`, `NUMERIC→FLOAT`,
`TIMESTAMPTZ→TIMESTAMP`.

## 1. Conventions (frozen)

- **Primary keys:** `UUID` (gen_random_uuid()) for entity tables; `BIGINT GENERATED ALWAYS AS IDENTITY`
  for high-volume append-only tables (`agent_steps`, `llm_calls`, `guardrail_events`, `audit_log`,
  `source_fetch_log`).
- **Timestamps:** `TIMESTAMPTZ` UTC; `created_at TIMESTAMPSTZ NOT NULL DEFAULT now()`; `updated_at`
  where mutable. All application timestamps UTC.
- **Naming:** snake_case; tables plural; FKs `<entity>_id`; indexes on every FK; JSONB columns have
  GIN indexes only where queried (marked ◇).
- **Money:** `DOUBLE PRECISION` (float64 — consistent with engine; no arithmetic in SQL beyond sums).
- **Migrations:** Alembic only; no runtime DDL; `alembic upgrade head` in backend entrypoint.

## 2. Entity tables

**companies** — `id UUID PK` · `name TEXT NOT NULL` · `sector TEXT NOT NULL CHECK (in registry)` ·
`currency TEXT NOT NULL DEFAULT 'INR'` · `description TEXT` · `data_origin TEXT NOT NULL
CHECK (synthetic|manual|edgar)` · `generator_config JSONB ◇` (null unless synthetic) · `edgar_cik TEXT`
· timestamps.

**financial_periods** — `id UUID PK` · `company_id UUID FK→companies ON DELETE CASCADE` ·
`period_start DATE NOT NULL` · `period_end DATE NOT NULL` · `fiscal_year INT` · `quarter INT NULL` ·
`frequency TEXT NOT NULL CHECK (monthly|quarterly|annual)` · `source TEXT NOT NULL` ·
`UNIQUE(company_id, period_end, source)`.

**financials** — `id UUID PK` · `period_id UUID FK→financial_periods UNIQUE` · income statement:
`revenue, cogs, gross_profit, opex, ebitda, da, ebit, interest_expense, tax, net_income`
(`DOUBLE PRECISION`, nullable unless marked required in the coverage matrix) · balance sheet: `cash,
receivables, inventory, payables, current_assets, current_liabilities, total_assets, total_liabilities,
equity, total_debt, st_debt, lt_debt` · cash flow: `capex, ocf, fcf, dividends` · JSONB:
`customers JSONB` = `[{name_hash, share}]` · `suppliers JSONB` (same) · `products JSONB =
[{name, share}]` · `regions JSONB` (same) · `fx_exposure JSONB` = `{foreign_revenue_share,
import_cost_share}` · `commodity_exposure JSONB` = `{input, cost_share}` · `rate_exposure JSONB` =
`{floating_debt_share}` · `debt_schedule JSONB` = `[{bucket, amount}]` · `quality_flags JSONB`.

**Caches & provenance**

**market_cache** — `symbol TEXT` · `date DATE` · `close DOUBLE PRECISION` · `source TEXT` ·
`license_tag TEXT` · `PK (symbol, date, source)`.
**macro_cache** — `series_id TEXT` · `date DATE` · `value DOUBLE PRECISION` · `source TEXT` ·
`license_tag TEXT` · `PK (series_id, date, source)`.
**source_fetch_log** *(BIGINT id)* — `url TEXT` · `source TEXT` · `license_tag TEXT` · `fetched_at
TIMESTAMPTZ` · `checksum TEXT` · `status TEXT` · `detail JSONB`.

**aggregation_weights** — `id UUID PK` · `name TEXT NOT NULL` · `weights JSONB NOT NULL
CHECK (7 keys, each 0..1, sum=1)` · `is_default BOOLEAN` · `created_by UUID NULL` · timestamps.

## 3. Run & results tables

**analyses** — `id UUID PK` · `company_id FK` · `status TEXT NOT NULL CHECK (pending|running|
completed|failed|needs_review|cancelled)` · `config JSONB NOT NULL` (include_ml, scenario request,
budgets, seed) · `weights_id UUID FK NULL` · `seed INT` · `engine_version TEXT` ·
`registry_version TEXT` · `graph_version TEXT` · `input_snapshot JSONB` (reproducibility) ·
`started_at`, `finished_at TIMESTAMPTZ` · `error JSONB` · `INDEX (company_id, created_at)`.

**risk_assessments** — `id UUID PK` · `analysis_id FK` · `dimension TEXT NOT NULL` · `score DOUBLE
PRECISION NOT NULL` · `metric_scores JSONB` · `method_version TEXT` · `UNIQUE(analysis_id, dimension)`.

**risk_factors** — *(BIGINT id)* · `analysis_id FK` · `dimension TEXT` · `factor TEXT` · `value DOUBLE
PRECISION` · `score` · `severity TEXT` · `explanation TEXT` · `formula_id TEXT` · `INDEX (analysis_id)`.

**explanations** — `id UUID PK` · `analysis_id FK` · `layer TEXT CHECK (deterministic|shap|
counterfactual|narrative)` · `payload JSONB` · `caveats JSONB` · `INDEX (analysis_id, layer)`.

**scenarios** — `id UUID PK` · `analysis_id FK` · `name TEXT` · `type TEXT CHECK (preset|form|ai)` ·
`source_text TEXT` (AI mode) · `params JSONB NOT NULL` (validated) · `translation JSONB` (mapping
notes) · `status TEXT CHECK (validated|awaiting_confirmation|cancelled)` · `clamped JSONB` ·
timestamps.

**simulation_runs** — `id UUID PK` · `analysis_id FK NULL` · `scenario_id FK NULL` (null ⇒ baseline) ·
`is_baseline BOOLEAN` · `horizon_months INT` · `trajectories JSONB NOT NULL` (per-series arrays) ·
`kpis JSONB NOT NULL` · `params_snapshot JSONB NOT NULL` · `INDEX (analysis_id)`.

**stress_comparisons** — `id UUID PK` · `analysis_id FK` · `scenario_id FK` · `baseline_run_id FK →
simulation_runs` · `stressed_run_id FK` · `kpi_deltas JSONB` · `breaches JSONB` · `waterfall JSONB` ·
`dimension_deltas JSONB`.

**mitigations** — `id UUID PK` · `analysis_id FK` · `risk_factor_ref TEXT` · `library_id TEXT NOT
NULL` · `action TEXT` · `expected_effect JSONB` · `assumptions JSONB` · `trade_offs JSONB` ·
`confidence TEXT CHECK (low|medium|high)` · `verified_numbers BOOLEAN` · `status TEXT`.

**ml_artifacts** — `id UUID PK` · `company_id FK` · `model_version TEXT` · `model_type TEXT
(isolation_forest)` · `params JSONB` · `features JSONB` (feature list + ordering) · `metrics JSONB` ·
`trained_at TIMESTAMPTZ` · `artifact_path TEXT`.

## 4. Observability tables (append-only; BIGINT ids)

**agent_runs** — `id UUID PK` · `analysis_id FK` · `graph_version TEXT` · `started_at`, `ended_at` ·
`final_state JSONB` · `status TEXT`.

**agent_steps** — `id BIGINT PK` · `agent_run_id FK` · `seq INT NOT NULL` · `node TEXT` · `agent TEXT`
· `status TEXT` · `input_summary JSONB` · `output_summary JSONB` · `tool_calls JSONB` · `latency_ms
INT` · `error JSONB` · `INDEX (agent_run_id, seq)`.

**llm_calls** — `id BIGINT PK` · `agent_run_id FK` · `seq INT` · `provider TEXT` · `model TEXT` ·
`purpose TEXT` · `prompt_sha TEXT` · `response_sha TEXT` · `tokens_in INT` · `tokens_out INT` ·
`latency_ms INT` · `cost_estimate NUMERIC(10,6)` · `INDEX (agent_run_id, seq)`.

**guardrail_events** — `id BIGINT PK` · `agent_run_id FK` · `seq INT` · `rule TEXT` · `severity TEXT
CHECK (info|degrade|block)` · `action TEXT CHECK (allow|clamp|degrade|block|human_review)` · `detail
JSONB` · `INDEX (agent_run_id, seq)`.

**run_events** *(migration 0006, Stage 4C)* — the analysis' progress journal, append-only. `id BIGINT PK`
(`INTEGER` on SQLite) · `analysis_id UUID FK → analyses ON DELETE CASCADE NOT NULL` · `seq INT NOT NULL`
(per analysis, from 0) · `type TEXT NOT NULL` (validated in code, no CHECK, so a new type needs no
migration) · `ts TIMESTAMPTZ NOT NULL DEFAULT now()` · `payload JSONB NOT NULL` (names, counts and statuses
only) · `source_key TEXT NULL` (idempotency key) · `UNIQUE INDEX (analysis_id, seq)` · `UNIQUE INDEX
(analysis_id, source_key)` (NULLs are distinct on PostgreSQL and SQLite). The terminal event always has
`source_key = 'terminal'`, so an analysis holds at most one. `seq` is allocated as `MAX(seq)+1` inside the
analysis row's lock (`SELECT … FOR UPDATE` on PostgreSQL; a no-op `UPDATE` that takes the write lock on
SQLite), so numbers are unique, gapless and committed in order. Deletion: the foreign key cascades on
PostgreSQL; `delete_company_analyses` also deletes the rows explicitly because SQLite does not enforce the
cascade. There is no retention pruning: a journal lives and dies with its analysis (about 100 small rows
per run). The downgrade drops only this table.

**audit_log** — `id BIGINT PK` · `ts TIMESTAMPTZ NOT NULL DEFAULT now()` · `actor TEXT` · `action
TEXT` · `object_type TEXT` · `object_id TEXT` · `payload JSONB` · `INDEX (ts)` · append-only
(no UPDATE/DELETE grants in Phase 12 hardening).

**users** *(Phase 12)* — `id UUID PK` · `email TEXT UNIQUE NOT NULL` · `password_hash TEXT NOT NULL` ·
`role TEXT CHECK (analyst|admin)` · timestamps.

## 5. JSONB payload schemas

Structured JSONB columns are validated **at the application boundary** by the Pydantic models in
`backend/guardrails/schemas.py` before write (Postgres JSONB itself is schemaless by design). The
Pydantic models are the contract; this document fixes the column list. Key payload shapes:
`weights` = `{financial_strength, liquidity, market, credit, operational, concentration, macro}` (Σ=1);
`breaches` = `[{rule, metric, threshold, observed, periods}]`; `waterfall` =
`[{component, delta_ebitda}]` (components in frozen order, [simulation.md](simulation.md) §5).

## 6. Migration plan

Phase 2: core tables (`companies`, `financial_periods`, `financials`, caches, `source_fetch_log`,
`analyses` skeleton, `aggregation_weights`, `users` stub). Phase 10: results + observability tables
complete. Each phase's changes = one Alembic revision, reviewed in the phase report. Revision `0006`
(Stage 4C) adds `run_events` only.

## 7. Implementation notes (verified 2026-12-02)

The sections above are the Phase 1 design. As built:

- **22 tables, Alembic revisions `0001` to `0006`.** `breach_policies` (migration `0004`) and `run_events`
  (`0006`) were added; `mitigations` and `ml_artifacts` were **never created** (mitigations are derived from
  the stored run state, and the Isolation Forest is fitted per run, so no artifact is stored).
- **`analyses.status`** allows only `pending`, `running`, `completed`, `failed`, `needs_review` and
  `cancelled`. A run paused for a scenario confirmation leaves the analysis `running`; `awaiting_confirmation`
  is a status of the run (`agent_runs`) and of the scenario (`scenarios`).
- **Terminal states are immutable:** every status change is a conditional update committed together with its
  `run_events` row, so the first terminal transition wins.
- **Foreign keys:** analysis-owned tables cascade on PostgreSQL. SQLite does not enforce foreign keys, so
  `delete_company_analyses` deletes every dependent table (including `run_events`) explicitly.
- **Verified on:** PostgreSQL 18.3 (the compose file pins 16, which was not tested) and SQLite.
- **Migration safety:** the `0002` downgrade is lossy (drops company ownership) and the `0006` downgrade deletes the
  progress journal; back up before downgrading.
