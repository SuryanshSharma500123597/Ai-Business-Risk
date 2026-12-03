# Data ingestion: current status and strategy

Verified against the code on **2026-12-03**. **Real-data ingestion is not complete**: the application cannot fetch or
import any external data today. Datasets and their provenance are listed in the [dataset register](DATASET_REGISTER.md).

## What is connected

| Path | Status |
|---|---|
| Synthetic generator (`data_engine/ingest/synthetic.py`) | Connected: company creation, scripts |
| Manual periods (`POST /api/v1/companies/{id}/financials`) | Connected: validated, stored, analysed |
| Validation (`data_engine/validate/`) | Connected: coverage and identities for all data; manual-input rules for manual submissions |

## What exists but is not used by the application

| Component | State |
|---|---|
| Adapters `ingest/fred.py`, `world_bank.py`, `edgar.py`, `stooq.py`, `yahoo.py` | Tested offline against fixtures; no application or workflow code calls them |
| Cache and fetch log (`source_fetch_log`) | Reached only through the adapters |
| `save_macro_series`, `save_market_series` and the `market_cache` / `macro_cache` tables | No callers write real series |
| `data_engine/normalize/currency.py` | No importer: nothing converts currency |
| `data_engine/normalize/periods.py` | Used by `scripts/seed_db.py` and the unused currency module only |
| `data_engine/risk_inputs.py`, `data_engine/features` | No importer |
| Tool names `get_market_series`, `get_macro_series` | Listed in the agent tool registry; not implemented |
| `data_origin = edgar` | A company can be created with it, but **no import path exists** and manual periods are refused for it, so it can never receive data |

Consequences for results are listed under "Data limits" in the [README](../README.md).

## Source terms as tagged in the code

These tags are what the adapters record. They have **not** been checked against the providers' current terms.

| Adapter | Tag | Configuration |
|---|---|---|
| SEC EDGAR | `public-domain` | `ENABLE_EDGAR` (off by default); a real contact in `EDGAR_USER_AGENT` is needed before any request |
| FRED | `attribution-required` | `FRED_API_KEY`, with a CSV fallback |
| World Bank | `CC-BY-4.0` | none |
| Stooq | `personal-use-flagged` | none |
| Yahoo | `tos-restricted-flagged` | fallback only |

## Strategy for the next implementation step

A proposal, not approved work. Each step needs its own approval before external calls are made.

1. **Decide the first source.** Recommended: one macro source (World Bank or FRED), because macro series need no
   company identifier and have clearer reuse terms. Read the provider's current terms and record them first.
2. **Fetch deliberately, not during an analysis.** An administrator script fetches named series, writes them with
   `save_macro_series` (source, licence tag, fetch time) and logs the fetch. No new dependency and no schema change
   are expected; confirm both when planning.
3. **Read from the database only.** Analyses use stored series, so runs stay reproducible and work offline. A missing
   or stale series stays a disclosed gap; no default or substitute value is invented.
4. **Record provenance in the analysis.** The input snapshot names each series, its fetch time and licence tag.
5. **Tests.** Offline fixtures for parsing, cache miss, stale data and storage round trip. No test calls a network.
6. **Later, separately:** market series (terms for Stooq and Yahoo restrict use and must be resolved first), then
   EDGAR company import, which also needs currency and unit normalization and either an import endpoint or removal of
   the `edgar` origin option.

Changing which inputs the risk engine receives changes application results, so step 3 onward needs approval beyond
data engineering.

## Stage 2 decision D3 (owner, 2026-12-03): live connection deferred

No live external source is to be connected solely to pass Stage 2 unless the authoritative roadmap explicitly
requires a live connection. The roadmap's Stage 2 tasks say to **verify** real-data ingestion, external adapters and
caching; they do not state that a live source must be connected.

Still required for Stage 2: inspect and verify the existing adapters, normalization, caching and related code with
deterministic test responses (no network), and record here what works and what remains unused. **That verification
is recorded below** (done the same day, after this decision). Live ingestion is **not implemented** and must not be
described as implemented.

## Offline verification (2026-12-03)

Existing tests for ingestion, caching, normalization, validation, synthetic generation, storage and feature code ran
with sockets blocked: **146 passed**, 89% line coverage of `backend/data_engine` and `backend/ml_engine/features.py`.
No live request was made and no model was trained. Added `backend/tests/unit/test_external_adapter_gaps.py`.
**Live ingestion is not implemented**; "works" below means works with test responses.

### What works with test responses

| Component | Verified | Used by the application |
|---|---|---|
| FRED, World Bank, Stooq, Yahoo, EDGAR adapters | Parsing of fixtures; unavailable result on offline cache miss. The shared transport reads a mock HTTP response (FRED) | No |
| Cache | Round trip, checksum mismatch, corrupt index, stale reads (existing tests) | No (only through adapters) |
| Fetch log | Success, failure and cache-hit records | No |
| Series storage | Upsert and metadata semantics | No |
| `normalize/periods.py` | Sorting, aggregation, gaps, dropped partial buckets; every numeric field is classed as flow or stock | `scripts/seed_db.py` only |
| `normalize/currency.py` | Rate lookup and conversion | No: **nothing converts currency** |
| `data_engine/features.py` | Raw values kept, missing values preserved (existing tests; code read) | No |
| `ml_engine/features.py` | Existing tests; file reviewed in the Stage 2 audit: no identifiers, dates or labels enter the features, and rolling values use only past periods. Deltas and the 12-value window skip missing periods; revisit this in Stage 3 | Yes (Isolation Forest) |
| Validation and synthetic generator | Existing tests only | Yes |

### Confirmed adapter defects (found by the verification; fixed afterwards, see below)

Reproduced with made-up responses. The table describes the behaviour **before** the fixes. None affected the application.

| # | Adapter | Behaviour | Consequence if connected |
|---|---|---|---|
| A1 | EDGAR | A quarterly and a year-to-date value ending on the same date are merged: the year-to-date value is reported as the quarter, starting 1 January | **Wrong financial values** |
| A2 | EDGAR | An invalid response is cached | The source stays unavailable until the entry expires (24 hours) |
| A3 | Stooq | Duplicate dates raise an exception and the response is cached | Repeated failures until expiry |
| A4 | Stooq | A response with no observations is reported as `fetched` | Missing data looks successful |
| A5 | Stooq | Requested start and end dates are not enforced | Out-of-range observations |
| A6 | Yahoo | Fetched data has no retrieval time | Incomplete provenance |
| A7 | Stooq to Yahoo fallback | An injected `request` argument raises `TypeError` | Affects injected transports and tests |

Observed in code but not reproduced: EDGAR replaces the metadata detail on success, which would drop a stale-cache
warning. Also reproduced, without a test: an empty EDGAR company-facts response is reported as `fetched`.

### Fixes (2026-12-03, owner approved all seven)

| # | Fixed behaviour |
|---|---|
| A1 | For each end date only balances and durations matching the period's frequency are used. A quarter with only a year-to-date value has that figure missing. The frequency is annual for a 10-K with an annual-length duration, or with balances only. Mapping version is now `us-gaap-map-2` |
| A2 | Company facts are parsed before caching; an invalid response is unavailable and not cached |
| A3, A4 | Stooq parses and checks the series before caching: duplicate dates or no observations give an unavailable result |
| A5 | Stooq applies the requested start and end dates; an empty selection is unavailable |
| A6 | Yahoo records the retrieval time for fetched and cached data |
| A7 | The fallback does not pass `request` to Yahoo |

An empty EDGAR company-facts response is now also unavailable (previously `fetched`). The seven expected-failure tests are
now ordinary tests, with four more for the period selection, empty facts and recovery after a rejected response. The
targeted ingestion, data and feature tests ran with sockets blocked: **160 passed**; Ruff and mypy clean. The full
backend suite was run later the same day, after these fixes: **1741 passed, 2 skipped**
([progress log](PROJECT_DEVELOPMENT_PROGRESS.md)). All results use test responses: no provider was contacted.

**Still open (observed in code, not reproduced):** EDGAR replaces the metadata detail on success, which would drop a
stale-cache warning.
