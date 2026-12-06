# Monitoring and maintenance

**Nothing is deployed, so nothing is monitored today.** No supervised model is loaded by the
application. This page states what exists now and what any later integration would have to include.

## What exists now

| Safeguard | How |
|---|---|
| The application cannot use the research models | nothing in `backend/`, `scripts/` or `frontend/src/` imports them; a test checks this |
| Saved models cannot change unnoticed | SHA-256 beside each model and in `preregistration.json`; checked by `evaluate_future.py verify` and the tests |
| Model version | folder name and metadata (`final-v1`, `application-compatible-v1`) |
| Future test cannot run early or twice | date guard, refusal to overwrite |
| Missing columns | scoring raises an error |
| Blank values | accepted; `feature_coverage` is returned. **There is no minimum-input guard** |

The existing application's own run tracing (`backend/observability/`) is unrelated to these models.

## Maintenance while the models stay research-only

- Before June 2027: change nothing in the saved models, predictions or test plan. Run
  `evaluate_future.py verify` after any move of the data or change of package versions.
- Keep Python 3.12, scikit-learn 1.9.1, CatBoost 1.2.10: the model files are pickles.
- Keep the data folders; they are not in Git. Back them up, or the test cannot be run.
- From June 2027: rebuild labels without looking at predictions, then run the evaluation once.

## Required before any future integration (design only, not built)

**Switch.** A setting such as `ENABLE_DISTRESS_MODEL`, off by default, read in `backend/core/config.py`
like the existing `enable_edgar`. Off means the model file is never loaded and responses are as today.
A failed load or hash mismatch must behave the same as off, and be logged. No existing score may
depend on it.

**Guards before scoring.** Refuse, with a stated reason: monthly or quarterly periods; periods
shorter or longer than the app's annual limits; financial companies; a company with an earlier
bankruptcy; mixed currencies or units between the two years. A completeness guard is also needed, but
**the evidence does not give a safe rule**: only inventory and payables could be omitted harmlessly,
while the data it learned from often leaves debt and interest blank (see
[missing inputs](missing-input-robustness.md)). Show which inputs were blank with every estimate.

**Monitoring**, from the application's own database and logs, no outside service:

| Signal | Record per prediction | Look for |
|---|---|---|
| Missing inputs | which of the inputs were blank | rise above the development shares |
| Input drift | the features | monthly median and spread against development |
| Prediction drift | probability | shift in its distribution |
| Alert rate | alert flag | outside 5 to 9%; it already drifted from 5% to 7.5% in development |
| Errors, load failures | exception type, model version | any |
| Data quality | failed validations | any |
| Latency | milliseconds | above the figure measured in [model selection](final-model-selection.md) |
| Outcomes | later petitions, entered separately | recall and precision a year later |

Alert thresholds and retraining are not to be adjusted from live data without a new test.

**What a user would have to be told:** experimental; an estimate of a US Chapter 7 or 11 filing within
a year, learned from US public companies; most alerts are wrong; a quiet result is not a sign of
safety; it is separate from the risk score and the anomaly detector.
