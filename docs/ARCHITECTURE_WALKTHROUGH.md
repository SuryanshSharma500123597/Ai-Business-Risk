# Architecture walkthrough

*Diagrams of how AI Business Risk fits together, each followed by a plain-English reading. Verified
against the source on 2026-12-02. For concepts and vocabulary read [PROJECT_GUIDE.md](PROJECT_GUIDE.md); for
completion status read [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md). The formal contracts are in
[01_architecture/](01_architecture/api.md) (written at Phase 1 and updated where behaviour changed).*

## Contents

1. [High-level architecture](#1-high-level-architecture)
2. [Frontend to backend flow](#2-frontend-to-backend-flow)
3. [Analysis lifecycle](#3-analysis-lifecycle)
4. [Agent orchestration](#4-agent-orchestration)
5. [Risk calculation](#5-risk-calculation)
6. [ML integration](#6-ml-integration)
7. [Database interaction](#7-database-interaction)
8. [Scenario confirmation](#8-scenario-confirmation)
9. [Stress testing](#9-stress-testing)
10. [Progress streaming](#10-progress-streaming)
11. [Important constraints](#11-important-constraints)

## 1. High-level architecture

```mermaid
flowchart TB
    subgraph Browser
        SPA[React single-page app]
    end
    subgraph Backend["FastAPI backend (one process)"]
        API[Routes + schemas]
        SEC[Auth, ownership, rate limits]
        SVC[Services]
        RUN[AnalysisRunner<br/>background threads<br/>+ paused-run memory]
        WF[LangGraph workflow]
        RE[Risk engine]
        SIM[Scenario + digital twin]
        OBS[Recorder + progress journal]
    end
    DB[(Database<br/>PostgreSQL or SQLite)]
    LLM[(LLM provider<br/>optional)]
    SPA -- "REST + SSE" --> API
    API --> SEC --> SVC
    SVC --> RUN --> WF
    WF --> RE
    WF --> SIM
    WF --> LLM
    WF --> OBS
    SVC --> DB
    OBS --> DB
    RUN --> DB
```

**Reading it.** There is one backend process. The browser only talks to the routes. Routes check who you
are, then hand work to services. The expensive work (an analysis) runs on a background thread inside the
same process, driven by a LangGraph workflow that calls the deterministic engines and, optionally, a language
model. Everything durable goes to the database. The "paused-run memory" is why the process count must be one.

## 2. Frontend to backend flow

```mermaid
sequenceDiagram
    participant B as Browser (React)
    participant C as api/client.ts
    participant A as FastAPI route
    participant D as get_current_user
    participant S as Service
    participant DB as Database
    B->>C: request("/analyses/123")
    C->>A: GET /api/v1/analyses/123 + Bearer token
    A->>D: validate JWT, load user
    D-->>A: user (or 401)
    A->>S: owned_analysis(id, user)
    S->>DB: SELECT ... (owner-scoped)
    DB-->>S: row or none
    S-->>A: analysis (or 404 NOT_FOUND)
    A-->>C: JSON or error envelope
    C-->>B: data, or sign-out on 401
```

**Reading it.** Every call carries the token. `get_current_user` rejects bad or expired tokens with 401.
The service looks the record up *through the owner*, so a record that exists but belongs to someone else is
reported exactly like one that does not exist (404). The client turns any 401 into a sign-out. In development
Vite forwards `/api` to the backend, so the browser sees a single origin.

## 3. Analysis lifecycle

```mermaid
stateDiagram-v2
    [*] --> pending: POST analyses (202)
    pending --> running: start
    pending --> cancelled: cancel
    pending --> failed: rejected at start / recovery
    running --> running: paused for scenario confirmation
    running --> completed: finalize ok
    running --> needs_review: guardrail or human-review trigger
    running --> failed: error, budget stop, recovery
    running --> cancelled: cancel while paused
    completed --> [*]
    needs_review --> [*]
    failed --> [*]
    cancelled --> [*]
```

**Reading it.** Statuses only ever move forward. **`awaiting_confirmation` is not an analysis status.** While a
run waits for you the analysis stays `running`; the *run* and the *scenario* are the things marked
`awaiting_confirmation`. Each arrow into a final state is a conditional database update with the final
progress event written in the same transaction, so the first transition wins and a finished analysis can
never be overwritten. A running analysis (not paused) cannot be cancelled; that is not implemented. On server
restart, recovery fails every unfinished analysis in one transaction per analysis, cancelling its own
run scenario in the same transaction.

## 4. Agent orchestration

```mermaid
flowchart TD
    V[validate_data] --> S[supervisor]
    S --> F[financial] --> M[market] --> O[operational] --> MA[macro]
    MA --> ML[ml_anomaly]
    ML --> AG[aggregator]
    AG --> G{supervisor_gate}
    G -- "replan once if findings missing" --> S
    G -- "no scenario" --> FIN[finalize]
    G -- "scenario" --> T[scenario_translator]
    T --> GB[guardrail_scenario_bounds]
    GB -- ok --> SE[stress_engine]
    GB -- blocked --> R
    SE --> MI[mitigation] --> R[report] --> NV[numeric_verifier] --> FIN
```

**Reading it.** The path is fixed in code: data check, supervisor, four specialists in order, optional anomaly
detection, the deterministic aggregation, then a gate. Only the supervisor, specialists and the translator
use a language model. The gate can send the run back to the supervisor **once** if a finding is missing. With
no scenario the run ends at `finalize`; with one it continues through translation, bounds checking, stress,
mitigation, report and numeric verification. A blocked scenario skips stress and mitigation but still reports.
Every node is wrapped so that it can only write the fields it owns, and every node writes one audit event.

## 5. Risk calculation

```mermaid
flowchart LR
    DATA[Financial periods] --> COV{coverage >= 70%?}
    COV -- no --> BLOCK[DATA_COVERAGE_LOW]
    COV -- yes --> MET[40 metrics]
    MET --> SC[score each 0-100<br/>anchor interpolation]
    SC --> DIM[7 dimension scores]
    DIM --> W[weights: equal by default<br/>or your saved set]
    W --> COMP[composite 0-100]
    COMP --> SEV[Low / Moderate / High / Critical]
    DIM --> SENS[weight sensitivity ±20%]
```

**Reading it.** A hard gate comes first. Each metric has a fixed table of anchor points; the engine looks up
your value and interpolates a risk score. Scores are grouped into dimensions and combined with weights
(default 1/7 each). Severity bands are 25 / 50 / 75. Sensitivity shows how fragile the composite is to the weight
choice. Nothing here uses AI or randomness.

## 6. ML integration

```mermaid
flowchart LR
    CFG{include_ml?} -- "false (default)" --> OFF[step skipped<br/>ml = none]
    CFG -- true --> ROWS{>= 10 usable rows?}
    ROWS -- no --> SKIP[skipped + degrade event]
    ROWS -- yes --> FIT[fit Isolation Forest on this company]
    FIT --> FLAG[flag the most unusual periods]
    FLAG --> SHAP[SHAP drivers for flagged periods]
    SHAP --> OUT[shown as findings and explanation layer 2]
    OUT -. "never feeds" .-> COMP[composite score]
```

**Reading it.** Anomaly detection is a side channel. It only runs when requested and only if there is enough
history. The model is fitted on the spot and discarded. Its output is displayed and explained but is
never an input to the composite. The HGB and XGBoost items from the research work are not on this path at all.

## 7. Database interaction

```mermaid
flowchart TB
    subgraph Request["Request session (per HTTP request)"]
        R1[create analysis, scenarios, stress tests]
        R2[read results]
    end
    subgraph Background["Own sessions (per background step)"]
        B1[start: pending to running + run row]
        B2[journal flushes at node boundaries]
        B3[finish: results + trace + terminal event, one transaction]
    end
    DB[(analyses, agent_runs, risk_*, explanations,<br/>scenarios, run_events, ...)]
    R1 --> DB
    R2 --> DB
    B1 --> DB
    B2 --> DB
    B3 --> DB
```

**Reading it.** Web requests use one short session each. Background work opens its own short sessions so
nothing holds a connection while a model call is in flight. The important writes are single transactions:
finishing an analysis writes the results, the trace rows and the terminal event together or not at all. Progress
events are written in small batches during the run; if the database is briefly unavailable they are
retried and, in the worst case, written with the final transaction. SQLite uses one connection per session with
write-ahead logging; PostgreSQL uses a normal connection pool. Sequence numbers for events are allocated
under a lock on the analysis row so concurrent writers cannot clash.

## 8. Scenario confirmation

```mermaid
sequenceDiagram
    participant U as You
    participant API
    participant WF as Workflow thread
    participant LLM
    participant DB
    U->>API: scenario text (with the analysis)
    API->>WF: run starts
    WF->>LLM: translate text to parameters
    LLM-->>WF: proposed parameters
    WF->>WF: validate / clamp (code)
    WF->>DB: scenario = awaiting_confirmation; run paused; "paused" event
    U->>API: GET scenarios (see proposed values)
    U->>API: POST confirm (or cancel)
    API->>DB: scenario validated (one conditional update)
    API->>WF: resume with your decision
    WF->>DB: "resumed" event, run continues
```

**Reading it.** The model only *proposes* numbers; code validates them; you confirm. The pause is real: the
workflow thread stops at an interrupt and its state is kept in memory. Confirm, scenario-cancel and
analysis-cancel race through one claim on that paused run, so exactly one wins. The same confirmation also
applies to text scenarios added later in the Scenario Lab, which are stored as separate ("standalone")
scenarios and do not pause any run.

## 9. Stress testing

```mermaid
flowchart LR
    SC[validated scenario] --> B[baseline twin run]
    SC --> S[stressed twin run]
    B --> CMP[compare]
    S --> CMP
    POL[breach policy] --> CMP
    CMP --> RES[trajectories, KPIs, EBITDA bridge,<br/>dimension deltas, breaches, hash]
    RES --> STORE[(stress_comparisons + simulation_runs)]
```

**Reading it.** The same digital twin is run twice, once untouched and once with the scenario's shocks. The
comparison and any breaches of your policy (runway, debt service, interest cover) are stored, so the history
page can show them later. A result hash lets a repeat of the same input be proven identical. This runs inside
the web request and returns directly.

## 10. Progress streaming

```mermaid
sequenceDiagram
    participant W as Workflow thread
    participant J as Journal (run_events)
    participant S as /events (SSE)
    participant P as /progress (polling)
    participant UI as Browser
    W->>J: node_started, llm_call, node_completed (batched)
    UI->>S: GET /events (Bearer, Last-Event-ID?)
    S->>J: read after cursor (short session, ~0.5 s)
    S-->>UI: id: n / event / data ... plus ": ping" every 15 s
    Note over UI,S: connection drops
    UI->>S: reconnect with Last-Event-ID = n
    S-->>UI: replays n+1, n+2, ...
    UI->>P: (if streaming keeps failing) GET /progress?after=n every 2 s
    W->>J: terminal event + final status (one transaction)
    S-->>UI: terminal event, stream ends
```

**Reading it.** Events are written to the database first and read from it afterwards, so the stream does
not depend on shared memory and replay is simple: "give me everything after number n". The stream never holds
a database connection while waiting, ends after the terminal event or when your token expires (it then sends
`auth_expired`), and is limited to 5 streams per user per process. Polling uses the same events and the same
cursor, so both paths show the same timeline. Events buffered in memory are lost if the process crashes before
they are written; the permanent trace is separate and unaffected.

## 11. Important constraints

- **One backend process.** Paused runs, rate limits and the stream limit live in memory. Several workers or
  overlapping deployments would break confirmation and make restart recovery unsafe.
- **Deterministic authority.** No path lets a model or the anomaly detector change a score.
- **No cancellation of a running (non-paused) analysis.**
- **Specialist tools are not connected**, so agents only comment.
- **Progress is a view, the trace is the record.** If they ever differ, trust the trace and the results tables.
