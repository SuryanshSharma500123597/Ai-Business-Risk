# API Specification — AI Business Risk (Phase 1 freeze)

**Status:** Frozen at Phase 1. REST under `/api/v1`, FastAPI (OpenAPI auto-docs at `/docs`).

> **Implementation status (verified 2026-12-02; counts updated 2026-12-03).** The running API has **44 operations**, counted from its
> OpenAPI document; every one is in this document. Described here but **not implemented** (deferred by
> decision): `POST /companies/{id}/edgar-import`, `POST /scenarios/{id}/simulate`,
> `GET /simulations/{id}` and `GET /metrics`. Corrections to the original text: `POST /analyses/{id}/stress-tests`
> runs synchronously and returns `200` with the full result (not `202`); cancelling is allowed only for a
> `pending` analysis or one paused for scenario confirmation (section 4). Additions since Phase 1: list and
> history endpoints, breach policies, weights, `/progress` and `/events` (section 3). Where this document and
> the code differ, the code and the generated `/openapi.json` are authoritative. See also
> [../DEVELOPMENT_STATUS.md](../DEVELOPMENT_STATUS.md).
Auth arrives in Phase 12; every endpoint below already reserves the header contract.

## 1. Conventions (frozen)

- **Versioning:** path-prefixed `/api/v1`. Breaking changes ⇒ `/api/v2` (v1 kept for the project's life).
- **Errors:** always the envelope below; `code` values are stable and documented.

```json
{ "error": { "code": "SCENARIO_OUT_OF_BOUNDS", "message": "human-readable", "details": { "...": "..." } } }
```

| Code | HTTP | Meaning |
|---|---|---|
| `VALIDATION_ERROR` | 422 | request/schema validation failure (Pydantic details in `details`) |
| `NOT_FOUND` | 404 | unknown resource |
| `DATA_COVERAGE_LOW` | 409 | required-concept coverage < 70% |
| `SCENARIO_OUT_OF_BOUNDS` | 422 | scenario rejected (beyond clamp tolerance) |
| `SCENARIO_PENDING_CONFIRM` | 409 | AI-translated scenario awaiting `/confirm` |
| `RUN_STATE_INVALID` | 409 | operation not valid for the run's current state |
| `GUARDRAIL_BLOCKED` | 422 | guardrail `block` severity (details name the rule) |
| `UNAUTHORIZED` / `FORBIDDEN` | 401 / 403 | Phase 12 |
| `RATE_LIMITED` | 429 | throttled (Phase 12) |
| `INTERNAL_ERROR` | 500 | unexpected (correlation id in details) |

- **IDs:** UUID strings. **Timestamps:** ISO-8601 UTC.
- **Pagination:** `?limit=` (default 50, max 200) + `?offset=`; responses carry `total`.
- **Auth (Phase 12):** `Authorization: Bearer <JWT>`; roles `analyst`, `admin` (admin manages weights
  defaults and users). All docs/examples carry the header from Phase 12.

## 2. Endpoints (frozen)

### Companies

`POST /api/v1/companies` (request corrected 2026-12-03 to match the running API; the original text showed
`origin`, `generator` and `financials`)
```json
// request — one of:
{ "name": "string", "sector": "manufacturing", "currency": "INR", "data_origin": "synthetic",
  "generator_config": { "size": "medium", "health": "stable", "periods": 24, "frequency": "monthly",
    "concentration": "moderate", "seed": 1001 } }
{ "name": "string", "sector": "retail", "currency": "INR", "data_origin": "manual" }
// sector: manufacturing | retail | services_saas; currency: INR | USD | EUR (otherwise 422)
// response 201
{ "id": "uuid", "name": "string", "sector": "manufacturing", "currency": "INR",
  "data_origin": "synthetic", "coverage_report": { "required_pct": 100.0, "optional_pct": 92.0,
  "missing_required": [], "warnings": [] } }
```

`GET /api/v1/companies` → `{ "total": int, "items": [CompanySummary] }`
`GET /api/v1/companies/{id}` → company + periods list + latest coverage report.
`POST /api/v1/companies/{id}/edgar-import` *(Phase 3, feature-flagged)* `{ "cik": "0000320193" }` → 202 import job. **Not implemented (deferred).**

#### Manual financial periods

`POST /api/v1/companies/{id}/financials` `{ "periods": [ ... ], "currency": "INR|USD|EUR", "unit": "units" }`
→ `201 { company_id, periods_added, period_count, coverage_report }`. Each period has `period_start`,
`period_end`, `frequency`, `source` (for example `"manual"`) and the financial figures; at most 120 per request.
`currency` and `unit` are optional confirmations (added 2026-12-03). Nothing is converted or rescaled.

- **Invalid** (`VALIDATION_ERROR`, nothing stored): a currency other than the company's; a source named `synthetic`
  or `edgar`; a period ending after today; a duration far from its frequency; a period with no values; negative
  revenue, cash, receivables, inventory, payables, assets, liabilities or debt; mixed frequencies; overlapping
  periods. Rule failures are listed in `error.details.errors` as `{severity, code, detail, period_index}`.
  Messages name fields, not values.
- **Suspicious** (stored as supplied; listed in `coverage_report.warnings`): unusual duration; negative COGS, opex,
  interest expense or D&A; a period with low coverage; zero revenue or total assets; a part larger than its total;
  a fiscal year far from the period end; a gap between periods; a more than 10x change in revenue or total assets.
- Negative net income, equity, EBIT, EBITDA, gross profit, tax and cash flows are accepted without a finding.
- Without `currency` or `unit`, the response adds `CURRENCY_UNCONFIRMED` or `UNIT_UNCONFIRMED`. The confirmation is
  not stored, so later coverage reports do not carry it.

### Analyses

`POST /api/v1/companies/{id}/analyses`
```json
{ "include_ml": true, "weights_id": "uuid|null", "seed": 42,
  "scenario": { "mode": "none" }   // or {"mode":"text","text":"..."} | {"mode":"params","params":{...}} | {"mode":"preset","preset_id":"rate_shock"} }
// 202
{ "analysis_id": "uuid", "status": "pending", "scenario_confirmation_required": false }
```
`scenario_confirmation_required = true` iff mode `text` (AI-translated). Params/preset run directly (FD-3).

`GET /api/v1/analyses/{id}` → `{ "id", "company_id", "status": "pending|running|completed|failed|needs_review|cancelled", "composite_score": float|null, "severity": str|null, "engine_version", "registry_version", "graph_version", "started_at", "finished_at", "error": {...}|null }`
Also `"indicators_missing_history": int|null` *(added 2026-12-06)*: indicators left out for lack of history; `null` for runs made before registry 2.0.0. And `"indicators_missing_input": int|null`: left out because an amount was not entered; `null` before registry 3.0.0.
And *(2026-12-06)* `"possible_range": { "low", "high", "low_category", "high_category", "category_determined", "indicators_left_out" }|null` (`null` before registry 3.0.0); `severity` is `null` when the category is not determined. `/risks` carries the same object on `composite` and on each dimension, with `severity` `""` when not determined. See risk-engine.md §1c.

`GET /api/v1/analyses/{id}/risks`
→ `{ "dimensions": { "<name>": { "score", "severity", "metrics": [{ "formula_id", "value", "score", "band_source" }] } }, "composite": { "score", "weights_used", "weights_version", "contributions", "sensitivity": { "per_weight": [{ "dimension", "minus20", "plus20" }] } }, "factors": [RiskFactor] }`
Also `"coverage": { "<dimension>": { "scored", "total", "insufficient_history": [ { "formula_id", "name", "reason" } ] } }|null` *(added 2026-12-06; `null` for runs made before registry 2.0.0)*. From registry 3.0.0 each entry also has `"missing_input": [ { "formula_id", "name", "reason" } ]` (`null` for earlier runs).

`GET /api/v1/analyses/{id}/explanations`
→ `{ "layers": [ { "layer": "deterministic|shap|counterfactual|narrative", "payload": {...}, "caveats": [str] } ] }`

`GET /api/v1/analyses/{id}/findings`  *(added 2026-12-03)*
→ `{ "items": [ { "agent", "dimensions": [str], "data_status": "analysed|unavailable|not_recorded", "severity", "data_coverage", "summary", "ai_commentary", "ai_commentary_note", "evidence": [ { "metric_id", "name", "dimension", "value", "unit", "score", "severity", "basis": "observed|partly_assumed|assumption|unknown", "basis_note" } ], "unavailable": [ { "metric_id", "name", "dimension", "reason" } ] } ] }`

`POST /api/v1/analyses/{id}/ai-explanation`  *(added 2026-12-03; no body; nothing is stored; audited)*
→ `{ "source": "ai|deterministic", "fallback_reason", "facts": [str], "sections": [ { "key", "title", "body" } ], "items": [ { "id", "name", "dimension", "evidence", "basis", "basis_note", "reading_note", "written_by": "ai|application", "implication", "investigate" } ], "omitted_items", "unavailable": [str], "unavailable_omitted", "disclaimer" }`
The model writes only a possible implication and an area to investigate for each High or Critical indicator; all other text is the application's. Each item is checked by word rules (no number, threshold wording, dimension or other indicator) and replaced by text marked "application text" when it fails. A provider failure, an unreadable reply or no accepted item returns `200` with `source: "deterministic"`.

**What-if (added 2026-12-03; simulated, nothing is stored).** All three need a finished analysis whose data is
unchanged (`409` otherwise) and enough data for the digital twin (`422` otherwise).
`GET /api/v1/analyses/{id}/counterfactuals` → permitted `levers` (with ranges), `targets`, horizon limits and the
unchanged simulation's `baseline_breaches` and `baseline_summary`.
`POST /api/v1/analyses/{id}/counterfactuals` `{ "changes": { "<field>": number }, "horizon_months": 12, "ramp_months": 3 }`
→ `{ "label", "score_note", "horizon_months", "ramp_months", "currency", "changes", "indicators": [ { "metric", "scope", "unit", "baseline", "simulated", "difference" } ], "warnings": [ { "rule", "threshold", "baseline_status", "simulated_status", "baseline_months", "simulated_months" } ] }`
`POST /api/v1/analyses/{id}/minimum-intervention` `{ "goal": { "type": "clear_breaches|target", "rules": [], "metric", "value" }, "levers": [str]|null, "horizon_months": 12, "ramp_months": 3 }`
→ `{ "status": "found|already_met|not_feasible", "goal", "explanation", "method_note", "label", "changes", "tried", "unmet_at_maximum", "comparison" }`

`GET /api/v1/analyses/{id}/mitigations`
→ `{ "items": [ { "id", "risk_addressed", "library_id", "action", "expected_effect", "assumptions": [], "trade_offs": [], "confidence", "verified_numbers": true } ] }`

`GET /api/v1/analyses/{id}/trace`
→ `{ "run": { "id", "graph_version", "started_at", "ended_at" },
     "steps": [ { "seq", "node", "agent", "status", "input_summary", "output_summary", "tool_calls": [ { "name", "args_sha", "latency_ms", "ok" } ], "latency_ms" } ],
     "llm_calls": [ { "provider", "model", "purpose", "tokens_in", "tokens_out", "latency_ms" } ],
     "guardrail_events": [ { "seq", "rule", "severity", "action", "detail" } ] }`

`GET /api/v1/analyses/{id}/progress?after=<seq>&limit=<n>` — the progress journal after a cursor
(polling fallback for the SSE stream, §3). `after` is the last `seq` already received (default `-1`:
from the start; it is a **cursor, not an offset**), `limit` default 50, max 200 (`422
VALIDATION_ERROR` outside the bounds).
→ `{ "events": [ <event> ], "last_seq": int, "status": "<analysis status>"|null, "terminal": bool }`.
`events` are in `seq` order, each the same object the SSE stream sends in `data` (§3); `last_seq` is
the cursor to pass as `after` next (`after` itself when nothing is newer); `terminal` is `true` when
the analysis is over **and** this page reaches its end, so nothing will ever follow. Read-only; owner
only (`404` otherwise).

`GET /api/v1/analyses/{id}/events` — the same journal as a Server-Sent Events stream (§3).

### Scenarios & stress

`GET /api/v1/scenarios/presets` → `[ { "preset_id", "name", "params", "description" } ]`

`POST /api/v1/analyses/{id}/scenarios` — body `{ "mode": "text", "text": "..." }` or `{ "mode": "params", "params": {...} }`
→ params: `201 { "scenario_id", "validated_params", "clamped": [str] }` (runs per FD-3)
→ text: `201 { "scenario_id", "translated_params", "mapping_notes": [...], "status": "awaiting_confirmation" }` then:

`POST /api/v1/scenarios/{id}/confirm` → `200 { "scenario_id", "validated_params", "clamped": [] }` ·
`POST /api/v1/scenarios/{id}/cancel` → `200`.

`POST /api/v1/scenarios/{id}/simulate` → `202 { "simulation_id" }` (twin run for that scenario alone)
→ `GET /api/v1/simulations/{id}` → trajectories + KPIs. **Not implemented (deferred); stress tests below cover the
use case.**

`POST /api/v1/analyses/{id}/stress-tests` `{ "scenario_id": "uuid" }` → **`200` with the full stress-test result
(it runs synchronously; the original text said `202 { "stress_test_id" }`)**
Added 2026-12-03: `422 VALIDATION_ERROR` when the company's data cannot drive the twin (fewer than 12 periods,
or revenue, COGS, opex, cash or total debt missing where needed). An analysis run with a scenario on such data
completes without the stress step and records a `stress skipped` guardrail event.
`GET /api/v1/stress-tests/{id}` → baseline/stressed trajectories, KPI comparison, breaches, waterfall,
dimension deltas.

#### Extension (Stage 4A, additive; not part of the frozen set above): scenario and stress history

Read-only lists of what the existing workflow already stores (no new table or migration). Both answer
`{ "total", "items" }`, newest first (`created_at` descending, `id` as tie-break), with `limit` (1..200,
default 50) and `offset` (>= 0). The analysis must belong to the caller's company; anything else is
`404 NOT_FOUND`, as for every other `/analyses/{id}` route. They work in any analysis state, including a
run paused for confirmation.

`GET /api/v1/analyses/{id}/scenarios` → every stored scenario of the analysis, from both origins:

```text
{ "id", "name", "type": "preset|form|ai", "origin": "run|standalone",
  "status": "validated|awaiting_confirmation|cancelled",
  "params": {...}, "clamped": [str], "mapping_notes": [str], "source_text": str|null,
  "created_at", "updated_at" }
```

- `origin = run`: sent with the analysis request (`preset`/`params`) or created by the run's confirmation
  pause (`text`); `standalone`: added later with `POST /analyses/{id}/scenarios`.
- `status = awaiting_confirmation`: `params` and `mapping_notes` are the **translated** values to review
  before `POST /scenarios/{id}/confirm`. After a confirmation the same row is `validated` with the
  confirmed `params`; an `ai` scenario that is `validated` has therefore been confirmed.
- Only `validated` scenarios can be used by `POST /analyses/{id}/stress-tests`.

`GET /api/v1/analyses/{id}/stress-tests` → every stored stress test of the analysis, as a summary
(trajectories, KPIs and the waterfall stay at `GET /stress-tests/{id}`):

```text
{ "id", "analysis_id", "scenario_id", "scenario_name", "horizon_months", "breach_policy_id": str|null,
  "breached_rules": [str], "rules_evaluated": int, "result_hash", "created_at" }
```

### Weights, audit, health

`GET /api/v1/weights` → list · `POST /api/v1/weights` `{ "name", "weights": {"<dimension>": float} }`
(Σ=1 validated) · `PUT /api/v1/weights/{id}` (new version row).
`GET /api/v1/audit?object_type=&object_id=&limit=&offset=` → audit entries.
`GET /api/v1/health` → `{ "status": "ok", "db": true, "llm": "configured|not_configured", "version" }`.
`GET /metrics` — Prometheus (Phase 12), unauthenticated, internal network only. **Not implemented (deferred).**

## 3. Progress journal: polling and SSE stream (implemented in Stage 4C)

This section replaces the Phase 1 draft of the stream with what is implemented. Every analysis has an
append-only **journal** of progress events (`run_events`, see database.md §4). It is a *live view*: the
canonical record of a run stays `/trace` (steps, LLM calls, guardrail events) and the results endpoints;
the journal never changes a score or a result.

**Ordering and ids.** `seq` is per analysis, starts at 0 and has no gaps in normal operation (a
`progress_gap` event reports known exceptions). Events commit in `seq` order. The SSE `id:` of a frame is
its `seq`. Delivery is at-least-once and in order: a client de-duplicates by `seq`.

### `GET /api/v1/analyses/{id}/events` — `text/event-stream`

- **Authentication:** the usual `Authorization: Bearer <JWT>` header. Browsers' native `EventSource`
  cannot send it, so clients use `fetch()` with a streamed body. A token in the URL is **not** accepted.
  Errors before streaming use the standard envelope: `401`, `404` (not the owner's analysis), `422` (invalid
  `Last-Event-ID`), `429 RATE_LIMITED` (more than 5 open streams for the user **in this process**).
- **Replay:** `Last-Event-ID: <seq>` resumes after that event (absent: from the start). A reconnect after
  the terminal event receives nothing and the stream ends. An analysis that finished before the journal
  existed gets one synthetic terminal frame without an `id` (`"synthetic": true`, `"ts": null`).
- **Framing:** first `retry: 3000`; then `id: <seq>`, `event: <type>`, `data: <json>`. `data` is the
  event object `{ "analysis_id", "seq", "type", "ts", ...payload }` (identical to `/progress` items).
- **Heartbeat:** a `: ping` comment after 15 s of silence (it carries no information).
- **Polling:** the server reads the journal about every 0.5 s with a short database session per read; no
  session is held while idle, and the journal is the only source, so it does not depend on which process
  wrote an event.
- **End:** the stream ends after the terminal event has been delivered, when the client disconnects, or when
  the bearer token expires: then `event: auth_expired` (`data: {"reason":"token_expired"}`, no `id`, never
  stored) is sent first. The client must sign in again.
- **Headers:** `Cache-Control: no-cache`, `X-Accel-Buffering: no`.

### Event types

| Type | When | Payload (besides `analysis_id`, `seq`, `type`, `ts`) |
|---|---|---|
| `run_started` | the run begins (with the `pending → running` transition) | — |
| `node_started` | a graph node begins | `node`, `agent` (nullable) |
| `node_completed` | a node ends | `node`, `agent`, `status` (`ok`\|`error`), `latency_ms`, `summary` `{llm_calls, keys}` (names and counts only), `error` `{type, code?}` on `error` |
| `node_interrupted` | the node paused for a scenario confirmation | `node`, `agent`, `latency_ms` |
| `guardrail_event` | a guardrail event was recorded (the per-node `node_execution` lifecycle events are not sent) | `rule`, `severity`, `action`, `detail` |
| `llm_call` | one provider request ended | `purpose`, `provider`, `model`, `tokens_in`, `tokens_out` (`null` when the provider reported none; never estimated), `status` (`ok`\|`error`), `latency_ms`, `error_type?` |
| `paused` | the run waits for a scenario confirmation (the analysis stays `running`) | — |
| `resumed` | the run resumed after the confirmation | — |
| `progress_gap` | known progress events were discarded | `dropped`, `reasons`, `first_emit_no`, `last_emit_no` |
| `completed` | terminal | `status` (`completed`\|`needs_review`), `composite_score` (nullable), `journal` |
| `failed` | terminal | `error` `{code, message}`, `journal` |
| `cancelled` | terminal | `journal` |

Prompts, model output, scenario text and state values never appear in an event.

### Terminal event and `journal` metadata

An analysis has **exactly one** terminal event (`completed`, `failed` or `cancelled`) and it is the last
event. It is committed in the same transaction as the analysis' terminal status, so the journal and
`GET /analyses/{id}` can never disagree; the first terminal transition wins and a terminal status is never
overwritten. `journal` reports what the writing process knows about its own delivery:
`{ "recovered", "complete", "dropped", "unflushed", "flush_failures", "degraded", "last_persisted_seq" }`.
For an analysis failed by startup recovery (`"recovered": true`) everything held only in memory was lost, so
completeness cannot be known: `complete` is omitted and only `last_persisted_seq` is given.

### Contract changes from the Phase 1 draft

`node_completed.status` is `ok`\|`error` (was `ok`\|`degraded`, which the engine never produced);
`node_interrupted`, `paused`, `resumed`, `cancelled` and `progress_gap` are new; `ts` is on every event;
`llm_call` adds `provider`, `status`, `latency_ms`; `completed` adds `journal` and may carry
`needs_review`; `failed` adds `journal`; `/progress` is new; `auth_expired` is a stream-only notice.

### Known limitations

Progress events are buffered in memory and written in batches: events buffered when the process crashes are
lost (the in-flight node's events, and anything not yet flushed). A journal that cannot be written degrades
to flushing at the end of the run; it never fails or alters the analysis. The stream cap is per process, and
paused runs live in process memory, so running more than one worker is not supported. In-flight provider
requests cannot be interrupted.

## 4. Job lifecycle

`pending → running → completed | failed | needs_review`, or `cancelled`. While a run waits for a scenario
confirmation the **analysis stays `running`**; `awaiting_confirmation` is the status of the run and of the
scenario, not of the analysis. `POST /api/v1/analyses/{id}/cancel` is allowed only for a `pending` analysis
or one **paused for scenario confirmation** (`409 RUN_STATE_INVALID` otherwise, including for a run that is
executing: cancelling a running analysis is not implemented). Every transition is a conditional update
persisted together with its journal event: the first terminal transition wins, so a late cancel, failure or
recovery can never overwrite a finished analysis. `failed` and `cancelled` do not pass through `finalize`;
`completed` and `needs_review` are decided by it (guardrail-checked). Startup recovery fails analyses left
`pending`/`running` by a previous process (`RUN_STATE_INVALID`) and cancels their awaiting run scenarios.

### Bankruptcy models (experimental, added 2026-12-06)

`GET /api/v1/analyses/{id}/bankruptcy-models` → `{ "version", "experimental": true, "task", "horizon_days",
"status": "scored|insufficient_inputs|unavailable", "reason", "missing_inputs": [str], "basis", "period_end",
"warnings": [str], "limitations": [str], "models": [ { "name", "chosen", "status", "flagged", "model_score",
"flag_threshold", "recall", "precision", "error" } ] }`. Computed on request, nothing stored; `409` if the
company data changed after the analysis. See [supervised integration](../ml-engine/supervised-integration.md).

### Anomalies response (addition approved 2026-12-03, Stage 3 M1)

`GET /api/v1/analyses/{id}/anomalies` keeps `enabled` and `items` and adds:

- `status`: `not_requested`, `completed`, `skipped` or `failed`. `enabled` is `true` only for `completed`.
- `reason`: why a run was skipped or failed, otherwise `null`.
- `run`: how the model ran (see [agents.md](agents.md), `ml.run`), or `null` when there is none, including
  analyses stored before this addition.
- Each item also has `explainer` and `explainer_version` (added 2026-12-03, Stage 3 M2): `shap_permutation`
  (approximate SHAP), `permutation_importance` (fallback, no direction) or `null` (not recorded, or the
  explanation failed). The explanations endpoint reports `direction: "not_available"` for the last two.

## 5. Complete operation index (verified 2026-12-02; five added 2026-12-03)

All 45 operations of the running API, checked against its generated OpenAPI document. "Auth" means a
`Authorization: Bearer <JWT>` header is required; every id belongs to the caller or the response is `404`.
List endpoints take `?limit=` (default 50, max 200) and `?offset=`. Several of these were added after the Phase 1
text above and are described only here.

| Method and path | Auth | Purpose |
|---|---|---|
| `POST /api/v1/auth/register` | no | `{email, password}` → `201 {access_token, token_type, expires_in, user}`; role is always `analyst` |
| `POST /api/v1/auth/login` | no | `{email, password}` → `200` with the same token body; throttled (`429`) |
| `GET /api/v1/auth/me` | yes | The signed-in user |
| `GET /api/v1/health` | no | `{status, db, llm, version}` |
| `GET /api/v1/companies` | yes | Your companies (`{total, items}`) |
| `POST /api/v1/companies` | yes | Create a synthetic or manual company |
| `GET /api/v1/companies/{id}` | yes | Company, stored periods and coverage report |
| `PUT /api/v1/companies/{id}` | yes | Update metadata (data-describing fields are locked once periods exist) |
| `DELETE /api/v1/companies/{id}` | yes | Delete the company and everything that belongs to it (`204`) |
| `POST /api/v1/companies/{id}/financials` | yes | Add manual financial periods (up to 120 per request) |
| `GET /api/v1/companies/{id}/analyses` | yes | The company's analyses, newest first |
| `POST /api/v1/companies/{id}/analyses` | yes | Start an analysis (`202`) |
| `GET /api/v1/analyses/{id}` | yes | Status, composite score, error, `pending_scenario_id` |
| `GET /api/v1/analyses/{id}/risks` | yes | Dimension and composite scores, metrics, sensitivity |
| `GET /api/v1/analyses/{id}/anomalies` | yes | Isolation Forest findings (only when `include_ml` was set) |
| `GET /api/v1/analyses/{id}/bankruptcy-models` | yes | Experimental supervised bankruptcy-filing flags (section 4) |
| `GET /api/v1/analyses/{id}/mitigations` | yes | Library-grounded mitigation candidates |
| `GET /api/v1/analyses/{id}/report` | yes | Report, numeric verification and stress summary |
| `GET /api/v1/analyses/{id}/explanations` | yes | Explanation layers (deterministic, SHAP; counterfactual and narrative are deferred) |
| `GET /api/v1/analyses/{id}/findings` | yes | Specialist findings with evidence and missing data |
| `POST /api/v1/analyses/{id}/ai-explanation` | yes | Grounded explanation of the results, with deterministic fallback |
| `GET /api/v1/analyses/{id}/counterfactuals` | yes | Permitted what-if changes and the unchanged simulation |
| `POST /api/v1/analyses/{id}/counterfactuals` | yes | Compare hypothetical changes with the baseline |
| `POST /api/v1/analyses/{id}/minimum-intervention` | yes | Smallest permitted change that meets a goal |
| `GET /api/v1/analyses/{id}/trace` | yes | Agent steps, LLM calls, guardrail events, usage |
| `GET /api/v1/analyses/{id}/progress` | yes | Progress journal after a `seq` cursor (section 3) |
| `GET /api/v1/analyses/{id}/events` | yes | The same journal as a Server-Sent Events stream (section 3) |
| `POST /api/v1/analyses/{id}/cancel` | yes | Cancel a pending analysis or one paused for confirmation (section 4) |
| `GET /api/v1/analyses/{id}/scenarios` | yes | Stored scenarios of both origins, newest first |
| `POST /api/v1/analyses/{id}/scenarios` | yes | Add a scenario to a finished analysis (`params` mode `201`; `text` mode awaits confirmation) |
| `GET /api/v1/analyses/{id}/stress-tests` | yes | Stored stress tests (summaries) |
| `POST /api/v1/analyses/{id}/stress-tests` | yes | Run one stress test (`200`, synchronous) |
| `GET /api/v1/stress-tests/{id}` | yes | One stress test rebuilt from stored rows |
| `GET /api/v1/scenarios/presets` | yes | The 8 preset scenarios |
| `POST /api/v1/scenarios/{id}/confirm` | yes | Confirm an AI scenario (resumes a paused run) |
| `POST /api/v1/scenarios/{id}/cancel` | yes | Cancel an AI scenario (resumes a paused run without it) |
| `GET /api/v1/breach-policies` | yes | Your breach policies |
| `POST /api/v1/breach-policies` | yes | Create a policy (`runway_months`, `dscr`, `interest_coverage` thresholds) |
| `GET /api/v1/breach-policies/{id}` | yes | One policy |
| `PUT /api/v1/breach-policies/{id}` | yes | Create a new version of a policy (`409` if the policy was already superseded) |
| `DELETE /api/v1/breach-policies/{id}` | yes | Delete a policy |
| `GET /api/v1/weights` | yes | Visible weight sets (yours and shared defaults) |
| `POST /api/v1/weights` | yes | Create a weight set (7 dimensions, sum 1) |
| `PUT /api/v1/weights/{id}` | yes | New version of a weight set (creator or admin) |
| `GET /api/v1/audit` | yes | Audit entries (admins see all; others see their own) |
