# Final integration and publication report

2026-12-06. **Not fully complete:** the GitHub profile README is not published, so the laptop was not
shut down. See [Incomplete](#incomplete).

## Completed

- Android: experimental bankruptcy-model screen added; Isolation Forest opt-in and screen were already
  present and were checked.
- Model files: all four match their recorded SHA-256. The `bankruptcy` extra now pins the five
  libraries they were saved with.
- Documentation: README rewritten with screenshots and diagrams, supervised integration guide, API
  index (45 operations), dataset register (OpenFundex entry), Android guide.
- Git: the accumulated work published on the branch `feature/final-integration`.

## Android integration status

Integrated against `GET /api/v1/analyses/{id}/bankruptcy-models`. Separate screen, labelled
experimental, no risk colours, models never combined. Insufficient inputs, unavailable models, an
older server and changed data are shown as such. Checked on an Android emulator with synthetic data;
**not on a physical phone**. APKs rebuilt (debug-key signed, not in Git):

| APK | SHA-256 |
|---|---|
| `app-debug.apk` | `2a961277ba7f126d63ae4cc840ad841395b0a50fd149fbbc11fdb9dc7918713f` |
| `app-release.apk` | `d870ba79d493aa9bcd42a60703a2b2f1e864d53d1eecf7c2ceba9e9a0d2968d1` |

## Test results

| Check | Result |
|---|---|
| Backend, full suite, working folder | 2185 passed, 2 skipped (LightGBM not installed; one V4FinBench test needs its own interpreter), 0 failed |
| Backend, committed branch content only | 2156 passed, 31 skipped (unpublished data, models and documents absent), 0 failed |
| Ruff; mypy | clean; no issues in 294 files |
| Frontend tests; type check; ESLint; build | 156 passed; clean; clean; built with one chunk-size warning |
| `flutter analyze`; `flutter test` | no issues; 23 passed, 1 skipped (live test) |
| Android live contract test against a running backend | passed |
| API smoke check | 45 operations listed; GET routes with a company or analysis id returned 200 signed in and 401 signed out (health is public). `/events`, single breach policy and single stress test were not smoke-called |
| Score separation | composite identical with and without anomaly detection, and before and after requesting the models |

One Android widget test failed during development (a "not found" answer was treated as still loading);
the screen was fixed and the tests rerun. PostgreSQL, Docker, the Postman collection and a from-scratch
install were not verified in this task. Website panel and anomaly table were checked by screenshot in a
headless browser; their explanation views were covered by automated tests only.

## Git

| Item | Value |
|---|---|
| New branch, pushed and verified | `feature/final-integration`, from `feature/android-app` (`1338c2f`) |
| `87c8b55` | experimental bankruptcy models and research code |
| `baadca3` | period annualisation, score ranges, digital twin |
| `6db1e41` | manual-data workflow, explanations, what-if, specialist evidence |
| `ef3e2ba` | website redesign and new outputs |
| `8d6b551` | Android bankruptcy-model screen |
| `e88081d` | ML research, audits, engine evidence |
| `88d779e` | README, screenshots, guides |
| `bc4a479` | note on unpublished documents |
| This report | one further commit on the same branch |
| `main` (local `d5f1057`, remote `b7872c8`) | unchanged; nothing merged |
| `feature/android-app` | unchanged (`1338c2f`) |

No force push, amend, rebase, reset, clean or stash. Commits were built with a temporary index, so the
local checkout is still on `main` and still shows these files as uncommitted there. No co-author line,
following the owner's earlier instruction. Review before staging was an automated scan for secrets,
personal paths and large files plus manual inspection of data files, loose documents and screenshots;
it was **not** a line-by-line reading of every file. Intermediate commits were not tested one by one.

## Withheld from GitHub

Datasets, model files and metadata, prepared rows (`data/`); company-level research CSVs and the three
per-company verdict modules; the 10 previously held files; four internal notes (`TEAM_STATUS`,
`RESEARCH_DATASETS`, `WEBSITE_FRONTEND_UPDATE`, `DOCUMENT_UPLOAD_FEASIBILITY`);
`design-resources/.gitignore`; frozen V4FinBench documents. All remain on disk.

## Model dependencies and artifacts

Versions, file locations and hashes: [supervised integration](ml-engine/supervised-integration.md).
The files are **not distributed**; another machine reports each model as unavailable.

## Remaining limitations and licensing concerns

- Models are experimental, US-only, with no independent test (not before June 2027); about 19 of 20
  flags are wrong; monthly-to-annual inputs are unvalidated.
- OpenFundex licence unverified; redistribution of derived models unestablished.
- **The GitHub repository is public.** Files committed earlier still include raw values derived from
  Kaggle data whose licence is unknown or unreviewed (see the
  [dataset register](DATASET_REGISTER.md), "Derived artifacts"). Not changed here: removing them from
  history needs a rewrite. An owner decision is needed.

## Incomplete

1. **Profile README not published.** `SuryanshSharma500123597/SuryanshSharma500123597` does not exist
   and the built-in browser is not signed in to GitHub. The README is committed locally in
   `.tmp/github-profile/` (`4b2cf80`).
2. Repository description and topics not set. Suggested description: "Explainable business-risk and
   stress-testing platform: deterministic risk engine, FastAPI, React and Flutter, with clearly
   labelled experimental ML." Topics: `risk-analysis`, `fastapi`, `react`, `typescript`, `flutter`,
   `scikit-learn`, `explainable-ai`, `stress-testing`, `langgraph`.
3. No pull request opened:
   <https://github.com/SuryanshSharma500123597/Ai-Business-Risk/pull/new/feature/final-integration>.
   The repository front page shows the old README until `main` is updated.
4. Signed-in visual check of the GitHub pages not done (files were checked by anonymous download).
5. The 15-minute idle check and shutdown were not carried out. The backend (port 8000) and website
   preview (port 4173) that were already running were left running.
