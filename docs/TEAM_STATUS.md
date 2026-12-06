# AI Business Risk: team status (2026-12-05)

Quick overview from the project records. No tests were rerun for this note.

## What the project is

A web platform that scores a company's business risk, flags unusual periods, simulates stress scenarios and explains
the results. The scores come from fixed formulas; the LLM helps with explanations and scenarios but does not decide
the figures.

## Done

- **Data:** synthetic company generator, manual monthly data entry, dataset register.
- **Risk engine:** 40 metrics across 7 dimensions, composite score, Altman Z.
- **ML in the app:** Isolation Forest anomaly detection with SHAP drivers (experimental, off by default).
- **Simulation:** 36-month digital twin, stress tests, scenario lab, what-if and minimum-change analysis.
- **Agents and LLM:** LangGraph workflow, grounded AI explanations with checks, fallback without an LLM.
- **Backend:** FastAPI with login, companies, analyses, stress tests, history and audit.
- **Website:** React app with landing page, dashboard, company, analysis, stress, explanation, report and audit pages.
  The dashboard has a new design, approved as the visual reference.
- **Research:** supervised models on UCI Taiwanese, UCI Polish and OpenFundex. None is in the app. See
  [research datasets](RESEARCH_DATASETS.md).
- **Documents:** project report, presentation outline and viva notes in `docs/academic/`.

Last recorded full check (2026-12-03): 1943 backend tests passed (2 skipped, 2 deselected), 126 frontend tests
passed. Code has changed since.

## Roadmap (13 stages)

| Stage | State |
|---|---|
| 1 Stabilisation, 2 Data and governance | Passed their gate audits (licensing questions remain open) |
| 3 ML engine | Passed its gate on re-audit, 2026-12-06 (synthetic data only; HGB an accepted blocker) |
| 4 to 11 (risk engine, scenarios, agents, backend, frontend, database and security, testing, evaluation) | Partially complete |
| 12 Deployment | Not done |
| 13 Documentation and viva | Partially complete; slides not designed |

The stage assessment dates from 2026-12-03.

## In progress or waiting

| Item | State |
|---|---|
| Supervised ML research | A work session was still running when this was written |
| Website redesign of the other pages | Waiting for instruction; only dashboard and sidebar use the new design |
| Document upload (CSV, Excel, PDF) | Design approved, implementation on hold until ML work is finished |
| Android app (Flutter) | Not started; needs approval |

## Known open issues

- Eleven metrics use one period's figures without annualising, which distorts scores on monthly and quarterly data.
- PostgreSQL has not been migrated or verified; backups and security headers are missing.
- Postman collection not run; Docker not verified.
- Dataset licensing is unresolved. Keep the GitHub repository private.

## For teammates: the code on GitHub is behind

A large amount of work exists **only on the owner's machine**: 9 local commits not pushed, plus many uncommitted
files. Pulling from GitHub will not give you the current project.
