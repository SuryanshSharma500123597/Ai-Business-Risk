# Project Guide: how AI Business Risk works

*Written for the person who built the project and wants to understand all of it again, and for anyone
reading it for the first time. No prior knowledge of LangGraph, SQLAlchemy, SSE, Isolation Forest or
financial risk modelling is assumed. Everything here describes the code as verified on 2026-12-02, with the language-model section updated on
2026-12-03.
For diagrams see [ARCHITECTURE_WALKTHROUGH.md](ARCHITECTURE_WALKTHROUGH.md); for what is finished and
what is not, see [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md).*

## Contents

1. [What AI Business Risk does](#1-what-ai-business-risk-does)
2. [How a user uses the website](#2-how-a-user-uses-the-website)
3. [What happens after "Start analysis"](#3-what-happens-after-start-analysis)
4. [How the backend processes the request](#4-how-the-backend-processes-the-request)
5. [How the risk engine calculates risk](#5-how-the-risk-engine-calculates-risk)
6. [How machine learning contributes](#6-how-machine-learning-contributes)
7. [How the specialist agents work](#7-how-the-specialist-agents-work)
8. [How the language model is used](#8-how-the-language-model-is-used)
9. [How guardrails work](#9-how-guardrails-work)
10. [How scenarios are translated and confirmed](#10-how-scenarios-are-translated-and-confirmed)
11. [How stress testing works](#11-how-stress-testing-works)
12. [How results are stored](#12-how-results-are-stored)
13. [How the frontend gets and shows results](#13-how-the-frontend-gets-and-shows-results)
14. [How authentication and ownership work](#14-how-authentication-and-ownership-work)
15. [Glossary](#15-glossary)

## 1. What AI Business Risk does

You give it a company's financial history (monthly or yearly statements). It tells you:

- **How risky the company is** as a score from 0 (low risk) to 100 (critical), with a breakdown.
- **Why**, by showing which of 40 financial measurements pushed the score up or down.
- **What if**, by replaying the company's finances under a shock, such as "revenue falls 12%", and
  comparing the result with the normal path. This is called a *stress test*.

The key idea is **"code decides, language models explain."** All numbers come from ordinary,
tested Python code. A *language model* (LLM, an AI text generator) is allowed to write commentary and to
translate a sentence into scenario settings, but it never produces the risk score, and anything it
suggests is checked by code.

The website creates **synthetic companies**: fictional companies generated from a seed number, so results
are reproducible and no real data is needed. You can also enter your own numbers: **Companies**, then
**Enter company data manually**, creates a *manual* company, and **Add financial data** takes monthly
figures, shows them for review and saves them. A risk profile needs most of the required figures in the
latest month; stress tests also need at least 12 months with revenue, cost of goods sold and operating
expenses, and cash and total debt in the latest one. Nothing is filled in or converted for you, and
saved months cannot be edited one by one.

## 2. How a user uses the website

1. **Register or sign in.** The first screen is a login page with a "Create an account" button.
2. **Dashboard.** Shows how many companies and analyses you have, and the latest risk of each company.
3. **Companies.** Create a synthetic company (choose sector, size, health, seed). The company page lists
   its stored periods and its past analyses.
4. **Start analysis.** On a company page, choose no scenario or one of 8 preset scenarios, optionally
   switch on anomaly detection, and press **Start analysis**.
5. **Watch it run.** The analysis page shows a live timeline: which step is running, which are done,
   safety checks, and AI calls.
6. **Read the results.** Composite score and severity, a radar chart of the 7 dimensions, every metric,
   mitigations, a report, and (if anomaly detection ran) flagged periods.
7. **Explore.** *Explanations* shows why the score is what it is. *Scenario lab* lets you build your
   own scenario (sliders or plain English). *Stress testing* runs and stores stress tests.
   *Trace* shows what the system did internally. *Audit* lists account activity.

## 3. What happens after "Start analysis"

In plain terms, from the click to the results:

1. The browser sends `POST /api/v1/companies/{id}/analyses`.
2. The server checks you are signed in and own the company, validates the request, stores a new
   analysis with status `pending`, and answers **immediately** with `202 Accepted` and an analysis id.
   It does not make you wait.
3. In the background a worker thread picks the analysis up, marks it `running`, and runs a workflow
   made of steps (the "graph", see section 7).
4. Each step writes a progress event to the database. The page reads those events live (section 13).
5. When the workflow finishes, the server saves the results and marks the analysis `completed`
   (or `needs_review` / `failed`) in one all-or-nothing database transaction, together with a final
   "terminal" event. The page then switches from the progress card to the results.

If you asked for a text scenario with the analysis (possible through the API; the website adds text
scenarios afterwards in the Scenario Lab), the workflow *pauses* after translating it, waits for you to
confirm, then continues (section 10).

## 4. How the backend processes the request

The backend is a **FastAPI** application (a Python web framework). A request goes through layers:

| Layer | Folder | Job |
|---|---|---|
| Routes | `backend/app/api/` | Receive HTTP requests, check the token, return JSON |
| Schemas | `backend/app/schemas/` | Describe and validate request and response shapes (Pydantic) |
| Services | `backend/app/services/` | Business logic: ownership checks, creating analyses, running them |
| Engines | `backend/risk_engine/`, `backend/simulation/` | The deterministic maths |
| Workflow | `backend/agents/` | The LangGraph steps, agents, guardrails |
| Database | `backend/database/` | Tables (models), sessions, migrations |
| Observability | `backend/observability/` | Trace recording and the progress journal |

*SQLAlchemy* is the library that talks to the database from Python; *Alembic* creates and updates the
tables ("migrations"; there are six, `0001` to `0006`). Errors always come back in one format,
`{"error": {"code", "message", "details"}}`, with codes like `NOT_FOUND` or `RATE_LIMITED`.

The background work is done by `AnalysisRunner` (`backend/app/services/analyses.py`). One important
limit: a run that is *paused* for confirmation lives in the memory of that one server process, so the
server must run as a **single process**. If the server restarts, startup recovery marks any analysis that
was unfinished as `failed` and cancels its pending scenario.

## 5. How the risk engine calculates risk

The risk engine (`backend/risk_engine/`) is plain Python with no AI. Steps:

1. **Validate the data.** The data must cover enough required items (revenue, costs, cash, assets,
   liabilities, and so on). If fewer than **70%** are present the analysis is blocked with
   `DATA_COVERAGE_LOW`: scoring incomplete data would be misleading.
2. **Compute 40 metrics** in a registry (version 3.0.0), for example current ratio, debt to EBITDA, interest
   coverage, margins, customer concentration (HHI). They fall into **7 dimensions**:

   | Dimension | Metrics | Dimension | Metrics |
   |---|---|---|---|
   | Financial strength | 9 | Operational | 6 |
   | Market | 8 | Credit | 5 |
   | Liquidity | 5 | Macro | 4 |
   | Concentration | 3 | | |

   **What data the live app supplies.** The app builds companies from the synthetic generator (or from periods you post
   through the API) and never downloads market or macro series. At least eight metrics need such series: equity
   volatility, beta, VaR, expected shortfall, Merton distance to default, inflation pass-through, rate environment
   and FX volatility. They are reported as unavailable, their dimensions are scored from the remaining metrics
   (on the canonical synthetic fixture: Market 4 of 8, Credit 4 of 5, Macro 1 of 4), and every dimension keeps its
   1/7 weight, so read those three scores as partial. The data adapters in `backend/data_engine/ingest/` exist
   but nothing in the app calls them.
3. **Turn each metric into a 0-100 score.** Each metric has anchor points (value to score). The engine
   interpolates between anchors, so a worse value gives a higher risk score. Undefined values (for example
   debt to EBITDA when EBITDA is negative) follow fixed edge-case rules instead of being guessed.
4. **Combine into dimension scores,** then into the **composite** with weights. By default the 7 dimensions
   are weighted equally (1/7 each). You can save your own weight set (they must add up to 1).
5. **Label severity:** 0-25 Low, 25-50 Moderate, 50-75 High, 75-100 Critical.
6. **Check sensitivity:** the engine nudges each weight by ±20% to show how much the composite moves and
   whether the ranking of dimensions is stable.

**Period basis.** From registry 2.0.0 (2026-12-06), monthly and quarterly revenue, cost and earnings are
summed over the latest twelve months before the ratios are calculated; annual amounts are used as they are. An
indicator without enough history is shown as unavailable, and the score then rests on the others
([rules](01_architecture/risk-engine.md)). Analyses made earlier keep their old scores and their notice.

Because there is no randomness, the same input always gives the same score. Tests ("golden tests") pin
exact results so any accidental change to a formula is caught. The bands are engineering thresholds, **not**
statistically calibrated probabilities of failure.

## 6. How machine learning contributes

Only one model is on the live path, and only when you ask for it.

- **Isolation Forest** is an *unsupervised* anomaly detector: it learns what "normal" looks like in a
  company's own history and flags months that are unusually easy to isolate from the rest. In this project
  it is fitted fresh for each run (nothing is saved) on 27 derived features (ratios and rolling statistics).
  It is switched on by the **"Include Isolation Forest"** option, which is **off by default**.
- **SHAP** is a method that estimates which features pushed a flagged month to look unusual. Its output
  is the second explanation layer.
- The flagged periods are shown as extra findings. **They never change the composite score.**
- If there are too few usable rows (fewer than 10), the step is skipped and the run records why.

Be aware of what this does and does not mean: the detector is told to flag roughly 1 in 6 months by
construction, so it always flags something. It has been tested on synthetic data only: a simple
rule-based baseline ranked better on one earlier test, and Isolation Forest did better on F1 and PR-AUC in a
later one in which the rule had higher recall
([evaluation report](05_ml_engine/stage3-ml-evaluation-report.md)). That is why it is optional and labelled
experimental.

**HistGradientBoosting (HGB)** and the UCI bankruptcy study are **research only**. The repository has
standalone HGB inference code and a stored research model, but nothing in the web app or the workflow uses
them. **XGBoost** is not part of the project. The HGB-Distress research protocol is frozen and has not
been run.

## 7. How the specialist agents work

An *agent* here is a workflow step with one area of responsibility. The steps are wired
together with **LangGraph**, a library that lets you define a workflow as a graph of nodes (steps) and edges
(what runs next), with the ability to *pause* and *resume* a run.

The graph, in order (`backend/agents/graph.py`):

1. **validate_data**: the coverage gate from section 5.
2. **supervisor** (LLM): drafts a short plan.
3. **financial, market, operational, macro**: four *specialists*, always in this fixed order. Each reads
   the engine's results for its area and records a structured finding; a language model may add commentary.
4. **ml_anomaly**: optional Isolation Forest.
5. **aggregator**: runs the deterministic risk engine and stores the scores.
6. **supervisor_gate**: checks all four findings arrived; if not, it may re-plan **once**.
7. If a scenario was requested: **scenario_translator**, **guardrail_scenario_bounds**, **stress_engine**,
   **mitigation**, **report**, **numeric_verifier**. Without a scenario the run skips all of these.
8. **finalize**: applies the human-review triggers and sets the final status.

What each specialist covers (`backend/agents/nodes/specialists.py`):

| Specialist | Risk dimensions it reads | When data is missing |
|---|---|---|
| Financial | Financial strength (profitability, leverage), liquidity and cash flow, credit | Each metric that cannot be computed is listed with the reason |
| Market | Market (rate, foreign-currency and commodity exposure) | No market prices or benchmark are connected; exposures that were not entered are gaps, not zero risk |
| Operational | Operational (working capital, cost rigidity), concentration | No customer or supplier shares means concentration is unavailable |
| Macro | Macro | No macroeconomic series is connected, so the finding says *unavailable*; a sector value is labelled an assumption |

Their only "tool" is the deterministic risk engine: the same call the aggregator makes, so the values
agree. A finding holds the evidence (metric name and value), the weaknesses (metrics in the High band or
above), what is unavailable, a severity from the engine and a *data coverage* share (how many of its
metrics could be computed from company data; not a probability). A specialist never calculates or changes
a score. AI commentary is added only when `LLM_AGENT_COMMENTARY=true`, and is withheld if it states a
figure that is not in the evidence. A failure inside one specialist is recorded in its finding; the run
continues.

Honest limits: the code also has a *tool registry* (permissioned calculation helpers) that is still **not
connected** to the workflow. The order is fixed, not decided by the supervisor. Mitigations and the report
are built from deterministic templates, not written by a language model.

## 8. How the language model is used

A language model can be called in four places: **translating a plain-English scenario** into numbers, **explaining
results** when you press the button on the Explanations page, the **supervisor plan** and the **specialist
commentary**. The last two run only with `LLM_AGENT_COMMENTARY=true`. It is never asked to compute a score.

**The explanation.** The application first writes a list of *facts* from stored results: the composite score,
dimension scores, the weakest indicators, anomalies (only if anomaly detection ran), scenario breaches and what
is unavailable. No company name or user data is included. The model is asked to explain only those facts. Its
answer is rejected, and application-written text is shown with the reason, if the call fails, the format is
wrong or any figure in it is not in the facts. The page shows observed facts separately from interpretation.
Limits: the check proves that a figure exists in the facts, not that the sentence attaches it to the right
indicator, and numbers written as words are not checked. The text is not saved.

- The provider is chosen by configuration (`LLM_PROVIDER`): Gemini (default; `GEMINI_API_KEY` and `GEMINI_MODEL`),
  OpenAI, Ollama or legacy GLM. Each attempt has a 30-second HTTP timeout. A timeout, a dropped
  connection or HTTP 408, 429, 500, 502, 503 or 504 is retried twice, after 2 s and then 8 s; a rejected
  key or a bad request is not retried. All three numbers can be changed (`LLM_TIMEOUT_SECONDS`,
  `LLM_MAX_RETRIES`, `LLM_RETRY_BACKOFF_SECONDS`).
- If no provider is configured or a call fails, the step **degrades** instead of crashing: the finding is
  marked unavailable and a guardrail event records it. The deterministic results are unaffected.
- Every call is recorded (provider, model, purpose, token counts when the provider reports them, latency).
  Prompts and answers are stored only as hashes, never as text. Unknown token counts stay unknown; they are
  never estimated.
- A per-run **token budget** (default 200,000) and **time limit** (default 600 seconds) stop a runaway run.

## 9. How guardrails work

A *guardrail* is an ordinary code check that limits what the AI side can do or flags when something needs a
person. The master specification lists 13; their real status is in
[DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md#guardrails). The ones you meet in practice:

| Guardrail | What it does |
|---|---|
| Coverage gate | Blocks analyses with under 70% required data |
| Scenario bounds | Clamps a scenario slightly outside its allowed range (up to 25% beyond) or rejects it |
| Human confirmation | A text scenario waits for you to confirm the translated numbers |
| Numeric verification | Re-checks every number in the report against the engine; a mismatch sets `needs_review` |
| Human-review triggers | Composite above 85, three or more genuine guardrail events, or coverage under 70% set `needs_review` |
| Run budgets | Token budget and time limit stop the run with a structured error |

Each guardrail decision is stored as a *guardrail event* (rule, severity `info` / `degrade` / `block`,
action, detail) and shown in the Trace tab. `needs_review` means "the result exists but a person should
look at it"; it is not an error.

## 10. How scenarios are translated and confirmed

A scenario is a set of "what if" changes: revenue %, cost %, interest-rate points, FX %, commodity price %,
supplier disruption %, capex %, receivable days, a one-off cost, a horizon of 1-36 months (default 12) and
an optional ramp-in of up to 12 months. Each has fixed bounds (for example revenue between -50% and +50%).

Three ways to define one:
- **Preset** (8 built in: combined stress, commodity shock, demand collapse, FX shock, inflation, rate
  shock, recession, supplier disruption).
- **Custom parameters** typed into the Scenario Lab. They are validated immediately.
- **Plain English** ("revenue drops about 12 percent"). The language model proposes parameters; code
  validates and clamps them.

Because an AI proposed the numbers, **you must confirm them**. The scenario is stored as
`awaiting_confirmation`, the page shows the proposed values, and nothing is calculated until you press
**Confirm** or **Cancel**. If the scenario was part of a running analysis, that analysis stays `running`
(paused); confirming resumes it; cancelling the scenario resumes without it. You can also cancel the whole
paused analysis. Only one of confirm and cancel can win; the loser gets a clear `409` error.

## 11. How stress testing works

The **digital twin** (`backend/simulation/twin.py`) is a simple month-by-month model of the company's
finances (revenue, costs, cash, debt, interest). A stress test runs it **twice**:

1. a **baseline** run with no changes, and
2. a **stressed** run with the validated scenario applied.

The results are compared: cash and EBITDA trajectories, a KPI comparison, an **EBITDA bridge** (a
waterfall showing which shock removed how much), changes in each risk dimension, and **breaches** of a
policy you choose (minimum runway in months, debt-service coverage, interest coverage). Results carry a
hash so an identical input provably gives an identical result. Stress tests run immediately inside the
request (they are not background jobs) and are stored, so history survives page reloads.

### What-if simulation and minimum change

Under the stress tests, you can try **hypothetical** changes. Four are permitted, only in the helpful
direction: monthly revenue growth (0 to 2%), cost of goods sold (0 to -10%), operating expenses (0 to -15%)
and customer collection days (0 to -15). The digital twin runs once unchanged and once with the changes
(6 to 36 months, default 12, phased in over 3 by default). You see both sets of indicators, the difference
and which warning rules are breached. Nothing is saved, and no composite score is shown for the hypothetical
case, because the twin does not rebuild a balance sheet.

**Minimum change.** Choose a goal (clear the breached warning rules, or reach a value such as a minimum DSCR)
and which changes are allowed. The search tries every combination of a few fixed steps (1,079 candidates when
all four are allowed), preferring fewer changes, then a smaller total share of the allowed ranges, and stops
at the first that meets the goal. If none does, it says so and lists what is still unmet at the limits. This
is the smallest option *on that grid*, not a proven optimum, and it says nothing about whether a change is
achievable in practice. Because changes phase in, a breach in the first months may be impossible to remove.

## 12. How results are stored

The database (PostgreSQL, or SQLite for tests and light local use) has 22 tables. The important groups:

| Group | Tables |
|---|---|
| Accounts and data | `users`, `companies`, `financial_periods`, `financials`, caches |
| An analysis | `analyses` (status), `risk_assessments`, `risk_factors`, `explanations`, `scenarios` |
| Stress | `simulation_runs`, `stress_comparisons`, `breach_policies` |
| What the system did | `agent_runs`, `agent_steps`, `llm_calls`, `guardrail_events`, `audit_log` |
| Live progress | `run_events` (the progress journal) |

Two ideas matter. The **trace** (`agent_*`, `llm_calls`, `guardrail_events`) is the permanent record of a
run, saved when it ends or pauses. The **progress journal** (`run_events`) is a live feed written during the
run; each event has a sequence number 0, 1, 2, ... per analysis, and the last one is always the single
terminal event, committed together with the final status. Deleting a company deletes everything belonging
to it, including its journal.

## 13. How the frontend gets and shows results

The frontend is a **React** app (TypeScript, built with Vite). Pages call the API through one small
client (`frontend/src/api/client.ts`) that adds your token to every request. **TanStack Query** caches
responses and re-fetches while an analysis is `pending` or `running` (every 2 seconds).

Live progress uses **Server-Sent Events (SSE)**: a normal web request that the server keeps open and
writes events into. The browser's built-in `EventSource` cannot send an Authorization header, so the app
uses `fetch` and reads the response as a stream. Each event has an `id` (its sequence number). If the
connection drops, the app reconnects with `Last-Event-ID` and the server replays everything after that
point, so nothing is shown twice. If streaming keeps failing, the app switches to **polling**
`GET /analyses/{id}/progress?after=<last id>` every 2 seconds and shows a small note. When the terminal
event arrives, the page refreshes the analysis and shows the results.

Charts use **ECharts**; every chart also has a table version.

## 14. How authentication and ownership work

- **Passwords** are never stored. The server stores a salted *scrypt* hash (a deliberately slow hash that
  makes guessing expensive). Rules: 8 to 128 characters with an uppercase letter, a lowercase letter and
  a digit.
- **Login** returns a **JWT** (JSON Web Token): a signed string proving who you are for 60 minutes. The
  server signs it with a secret from the `JWT_SECRET_KEY` setting; the app refuses to start without one.
  The browser keeps it in `sessionStorage` and sends it as `Authorization: Bearer ...`. There is no
  server-side logout: signing out removes it from the browser, and it simply expires.
- **Throttling:** repeated failed logins from one address for one email are blocked for a while, and
  registrations are limited per address. These counters live in memory.
- **Ownership:** every company, analysis, scenario, stress test, trace, progress event and stream belongs
  to the user who owns the company. Someone else's id returns `404 Not Found`, so its existence is not
  revealed. Weight sets you create are yours; shared defaults are visible to all. The `admin` role exists,
  can only be granted with an operator script, and can see the whole audit log; analysts see only their own.

## 15. Glossary

| Term | Meaning |
|---|---|
| Agent | A workflow step that asks a language model a focused question |
| Alembic | Tool that creates and upgrades the database tables (migrations) |
| Anomaly | A period that looks unusual compared with the company's own history |
| Composite score | The single 0-100 risk number combining the 7 dimensions |
| Digital twin | The month-by-month model of the company used for stress tests |
| FastAPI | The Python web framework used for the backend |
| Guardrail | A code check that limits or flags what the AI side does |
| Isolation Forest | An anomaly-detection algorithm that isolates unusual points quickly |
| JWT | A signed token that proves who is logged in |
| LangGraph | Library for building workflows of steps that can pause and resume |
| LLM | Large language model: an AI that generates text |
| Migration | A versioned change to the database structure |
| `needs_review` | Finished, but a person should check it |
| scrypt | A slow password-hashing function |
| SHAP | A method that estimates which inputs drove a model's output |
| SQLAlchemy | The library the backend uses to talk to the database |
| SSE | Server-Sent Events: the server streams events over one long-lived request |
| Stress test | Baseline vs shocked run of the digital twin |
| Terminal event | The one last progress event of an analysis (completed, failed or cancelled) |
