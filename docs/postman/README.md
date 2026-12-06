# Postman collection - AI Business Risk API (M8 P1 step 8)

End-to-end HTTP tests of every implemented `/api/v1` operation (44 operations, 146 requests,
361 assertions). Files in this folder:

| File | Purpose |
|---|---|
| `AI_Business_Risk_M8.postman_collection.json` | The collection (15 ordered folders) |
| `AI_Business_Risk_M8.postman_environment.json` | Environment template: `base_url` and polling settings; every other variable is empty and filled at run time |

Both files are **generated** by `scripts/build_postman_collection.py`; edit the builder, then
run `python scripts/build_postman_collection.py`. `backend/tests/integration/test_postman_collection.py`
fails when the committed JSON and the builder differ, when an API operation is not exercised,
or when a token, credential or fixed id appears in the files.

## Safety

- Run it only against an **isolated test server**. The collection registers throw-away users,
  creates its own companies, analyses, policies and stress tests, and deletes them at the end.
- `scripts/run_postman.ps1` uses a scratch SQLite file under `.tmp\postman_run\` or a scratch
  database on the throwaway PostgreSQL cluster (`127.0.0.1:55432`), and refuses any other
  database URL. It never uses the default `DATABASE_URL` (`localhost:5432`) or port 5432.
- It never tests a server it did not start:
  - before starting anything it checks that the API port (8765) and the fake-LLM port (8766)
    on 127.0.0.1 are free; if either is in use it aborts, naming the port, and starts, stops
    or changes nothing;
  - after the health check it verifies that the exact uvicorn and fake-LLM processes it started
    are still alive and are the only listeners on their ports (a healthy HTTP answer alone is
    not accepted as proof);
  - it stops only the processes it started.
- No credentials are stored in the committed files: the setup requests generate a random
  email and a strong random password per run and keep them, with the tokens, only in the run's
  environment. After the run, the saved report (`.tmp\postman_run\<run>\newman.json`) is
  redacted: generated passwords, tokens and `Authorization` values are replaced by
  `[REDACTED]` (also inside saved response bodies) and the result is verified. Test names,
  assertions, status codes and other response details are kept.

## The TEST-ONLY fake LLM

The AI paths (supervisor plan, specialist findings, text scenarios, pause / confirm / cancel,
LLM calls in `/trace`) need an LLM. `scripts/fake_llm_server.py` is a deterministic,
standard-library stand-in that speaks the OpenAI-compatible `POST /chat/completions` protocol on
`127.0.0.1` only. **It is not a model and must never be used outside local tests.**

- Answers are fixed per prompt kind: a plan with all four specialists, an `ok` finding, and the
  scenario candidate `revenue_change_pct = -12` with the mapping note
  "fake test provider: fixed translation (revenue -12%)".
- `usage` is a deterministic count (characters / 4), not a real tokenizer.
- It is wired through the existing `ollama` setting (`LLM_PROVIDER=ollama`,
  `OLLAMA_BASE_URL=http://127.0.0.1:8766`), so `/trace` reports provider `ollama` and model
  `llama3.1` for these calls; they are the fake server's answers.

## Run everything with one command (Newman)

Requirements: the project's `.venv`, Node.js with `npx` (Newman 6.2.1 is fetched by `npx` into
`.tmp\npm-cache`; no `package.json` and no project dependency is added).

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_postman.ps1
```

For PostgreSQL, start the throwaway cluster first (port 55432, user `abr_test`), then:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_postman.ps1 -Database postgres
```

The script checks that ports 8765 and 8766 are free, migrates the scratch database to head,
starts the fake LLM (port 8766) and the API (uvicorn, port 8765) with a random JWT secret, waits
for `/api/v1/health`, verifies that its own two processes own those ports, runs Newman, redacts
the saved report, stops both servers and drops the PostgreSQL scratch database. Logs and the
redacted Newman JSON report are in `.tmp\postman_run\<timestamp>_<database>\`. The exit code is
Newman's (1 when a safeguard stops the run). Use `-ApiPort`/`-LlmPort` if the defaults are
taken.

## Run it in the Postman app

1. Start a test server as the script does (scratch database, fake LLM, uvicorn). Do not point
   it at a real database.
2. Import both JSON files (File > Import).
3. Select the environment "AI Business Risk M8 (local test)" and set `base_url`
   (default `http://127.0.0.1:8000`).
4. Run the whole collection with the Collection Runner, in order. Requests depend on earlier
   ones (ids and tokens are passed through environment variables), and the polling requests
   repeat themselves with `postman.setNextRequest` until the analysis finishes or pauses.

Authentication: "00 Setup" registers the owner and an "intruder" user and stores
`access_token` and `intruder_token`; every protected request sends
`Authorization: Bearer {{access_token}}` (or the intruder token for ownership tests).

## What the folders test

| Folder | Covers |
|---|---|
| 00 Setup | health (`llm: configured`), register and log in (token shape, no password echo), `/auth/me` |
| 01 Auth negatives | no token / invalid token (401), wrong password (401), weak password, duplicate email, missing fields (422) |
| 02 Companies | synthetic (24 generated periods) and manual companies, list, get, update, validation (422), intruder (404), malformed id |
| 03 Weights | create, list, new version (201, new id), missing dimensions (422) |
| 04 Analyses | ML, custom-weights and params-scenario analyses (202, polled to `completed`); company without data (409 `DATA_COVERAGE_LOW`); unknown weights or preset (404); intruder; cancel a finished analysis (409); three text-scenario analyses polled until paused |
| 05 Pause, confirm, cancel | while paused: explanations, stress test and new scenario are 409; confirm (fake translation -12%), resume to `completed`, confirm again (409); cancel a scenario; cancel a paused analysis |
| 06 Risk results | `/risks` (score, severity, weights sum to 1, composite = sum of contributions, metrics, sensitivity and D1 rank stability); custom weights; `/anomalies` with ML on/off; `/mitigations`; `/report` (scenario runs only; 404 otherwise) |
| 07 Breach policies | create (defaults resolved), get, list, new version (`previous_id`), version a superseded one (409), validation (422), intruder (404) |
| 08 Scenarios | presets; params and text scenarios on a finished analysis; unconfirmed AI scenario cannot be stress-tested (409); confirm; out of bounds (422 `SCENARIO_OUT_OF_BOUNDS`); body/mode mismatch; intruder |
| 09 Stress tests | run with a policy: trajectories, KPI comparison (trough/end), breach statuses, waterfall closes within 0.5%, policy thresholds applied; GET equals POST; confirmed AI scenario; unknown scenario, superseded policy, another analysis's scenario, missing field, intruder, malformed id |
| 10 Trace | ordered steps, usage equals the listed calls, no prompt or response text; translator `interrupted` then `ok` across a confirmation, both translation calls recorded; intruder, no token |
| 11 Explanations | specialist findings, grounded explanation (AI or labelled fallback), what-if options, comparison, range check and minimum intervention; four layers in order; counterfactual and narrative `unavailable` (deferred in M8 P1); deterministic layer equals `/risks` and is exactly additive; SHAP layer equals `/anomalies`; SHAP unavailable without ML; cancelled analysis (409); intruder, no token, malformed id |
| 12 Audit | the stress test's `stress_test.create` entry; latest entries |
| 13 Cleanup | delete a superseded policy version (409), delete the policy (204), stored stress result unchanged, delete the companies (204) and confirm their analyses and stress tests are gone |

## Limitations

- **Not reachable over HTTP on demand:** a `failed` or `needs_review` analysis (an analysis of a
  company without data is rejected at creation instead), and a crashing run. These states are
  covered by the pytest suite.
- **Successful manual financials upload** is not exercised (it needs a full set of periods);
  the collection tests its validation. The pytest suite covers ingestion.
- **Not implemented, so not in the collection:** SSE `/events`, `/metrics`, standalone
  simulations, EDGAR import, the counterfactual and narrative explanation layers (deferred in
  M8 P1), a stress-test list endpoint and a report-by-id endpoint.
- The in-memory auth rate limits (20 registrations per IP per 15 minutes) allow a few runs per
  server process; the runner starts a fresh server each time.

## Execution status (added 2026-12-02)

The collection and environment are generated by `scripts/build_postman_collection.py` (never edit the JSON by
hand) and now hold **15 folders, 146 requests and 361 assertions**. Folder `10a Progress journal` covers the
progress journal: `/progress` paging by cursor, SSE replay, `Last-Event-ID`, ownership and authentication, and
the paused and cancelled run journals.

- **Executed:** an earlier version of the collection ran clean with Newman on 2026-12-01 against SQLite and
  PostgreSQL scratch servers (281 assertions, 0 failures); the redacted reports are kept in `.tmp\postman_run\`.
- **Not executed:** the Stage 4A history requests, the 15 progress requests and the intelligence requests added on
  2026-12-03 have never been run through Newman
  (the runner fetches Newman 6.2.1 on demand with `npx`, which was not done in the 2026-12-02 verification). Their
  scripts passed a Node syntax check, the generator tests pass, and the same behaviour is covered by backend tests.
