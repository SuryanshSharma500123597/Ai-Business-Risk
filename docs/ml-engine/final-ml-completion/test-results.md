# Test results

Run on 2026-12-06 on this machine (Windows, Python 3.12.10), on the working tree as it stands,
including earlier uncommitted work.

| Suite | Command | Result |
|---|---|---|
| Backend, full | `.venv\Scripts\python.exe -m pytest` | **2,033 passed, 2 skipped, 0 failed**, 5 warnings, 8 subtests passed |
| Frontend tests | `npm test` | **142 passed** (11 files) |
| Frontend type check | `npm run typecheck` | passed |
| Frontend lint | `npm run lint` | passed |
| Full-feature research tests | `pytest docs\ml-engine\supervised-research\final-model --no-cov` | 8 passed |
| App-compatible research tests | `pytest docs\ml-engine\supervised-research\application-compatible --no-cov` | 6 passed |
| This milestone's tests | `pytest docs\ml-engine\final-ml-completion --no-cov` | 13 passed |
| Full-feature reproduction | `final-model\reproduce.py` | dataset, predictions and thresholds identical |
| App-compatible reproduction | `application-compatible\reproduce.py` | dataset and four models identical |
| Future cohort | `evaluate_future.py verify` | complete and reproducible; status **pending** |
| Future test code | `evaluate_future.py selftest` (random fake labels) | runs; not a result |
| Early evaluation refused | `evaluate_future.py evaluate` | refused: not before 2027-06-01 |
| Lint of new research code | `ruff check` | passed |

**Skipped (backend):** LightGBM is not installed in the project environment; one V4FinBench test needs
its own interpreter.

**Included in the backend run:** deterministic risk regression (114 tests in the risk and golden-risk
files), anomaly and ML-engine tests including Isolation Forest (109 in the `test_ml_*` and anomaly
files) and API and authentication tests (333). Provider keys are blanked by the test setup.

**This milestone's tests cover:** statement-date currency conversion with no fallback; scaling amounts
changes only the size feature; removing inputs; 12-month aggregation (no later months, no gap filling,
agreement with the app's aggregation); outcome matching; refusal to evaluate early; cohort
completeness and reproduction; models accepting blank inputs and rejecting a missing column; and that
the application imports no research model.

**Not run, and why:** no API or interface tests for a supervised feature, because none was built. The
frontend production build and a live browser check were not run: no frontend code changed.

`audit.py` was run once for the recorded results, after a `quick` code check with temporary output.
