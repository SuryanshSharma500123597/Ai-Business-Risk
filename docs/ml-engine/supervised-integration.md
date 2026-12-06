# Supervised bankruptcy models in the application (experimental)

2026-12-06. Integrated **at the owner's instruction**, against the research recommendation
([feasibility review](integration-feasibility-review.md): do not integrate). That recommendation and its
reasons still stand; integration changes none of the evidence.

## What is integrated

| Model | Trained on | Later-period recall / precision (previously examined data) |
|---|---|---|
| CatBoost (pre-selected by the research rule) | `openfundex-application-compatible-v1` | 0.41 / 0.047 |
| Random Forest | same | 0.32 / 0.041 |
| Histogram Gradient Boosting | same | 0.54 / 0.042 |
| Logistic Regression | same | 0.32 / 0.039 |

Isolation Forest was already integrated (anomaly detection, off by default; tick the box when starting an
analysis).

**Not integrated:** the 41-feature US models (need retained earnings and other fields the application does
not store), UCI Polish (missing values carry the label), UCI Taiwanese (no field mapping), XGBoost, and the
UCI Histogram Gradient Boosting blocked in Stage 3.

## Prediction

- Task: a US Chapter 7 or 11 filing within 365 days of an annual report.
- Output per model: flag or no flag at the saved 5% alert threshold, the calibrated model score and that
  threshold. The score is **not** a dependable probability. The four are never combined.
- Separate from the risk score and the anomaly detector; nothing is stored; the AI explanation never sees
  it.

## Inputs

From the company's own periods: one year and, if present, the year before. Monthly and quarterly data are
turned into a year (revenue, interest, operating cash flow and capex summed; balances at the end). **The
research did not validate this**; the screen says so.

Required, else no prediction: total assets, current assets, cash, receivables, total liabilities, current
liabilities, long-term debt, equity, revenue, interest expense, operating cash flow, capex. Optional:
inventory, payables. A flow blank in any period counts as missing. The previous year is optional, with a
warning.

## Code and files

| Item | Where |
|---|---|
| Inference, input rules, hashes | `backend/ml_engine/supervised/` |
| Endpoint | `GET /api/v1/analyses/{id}/bankruptcy-models` |
| Website | card "Bankruptcy filing models" on the analysis page |
| Android | screen "Bankruptcy models" under an assessment's results (`mobile/lib/features/analysis/ml_screen.dart`) |
| Model files (copies, not in Git) | `data/models/application/bankruptcy-v1/` |
| Tests | `backend/tests/unit/test_bankruptcy_models.py`, including identical features and scores to the research code |

`joblib` files run code when loaded: only files matching the recorded SHA-256 are loaded. A missing
file, a hash mismatch or a missing library makes that model report itself unavailable; the rest of the
application is unaffected.

## API response

`GET /api/v1/analyses/{id}/bankruptcy-models` (signed in, own analysis only). Shape:
[API specification](../01_architecture/api.md).

| `status` | Meaning |
|---|---|
| `scored` | At least one model ran; each model also carries its own `status` |
| `insufficient_inputs` | No prediction; `reason` and `missing_inputs` say why; `models` is empty |
| `unavailable` | Inputs were complete but no model could be loaded or run |

`404`: no such analysis for this user. `409`: the analysis has no results yet, or the company's data
changed after it. Website and Android show these states and never fill in a value.

## Dependencies and model files

The four files were saved with these versions (Python 3.12.10), which the optional extra pins:

| Library | Version |
|---|---|
| scikit-learn | 1.9.1 |
| numpy | 2.5.3 |
| pandas | 3.0.6 |
| joblib | 1.6.0 |
| catboost | 1.2.10 |

```powershell
python -m pip install -e ".[bankruptcy]"
```

Place the files in `data/models/application/bankruptcy-v1/`:

| File | SHA-256 |
|---|---|
| `CatBoost.joblib` | `2a05e7e93d6e2d49b9a636f4ad555d4d44a4e9edc6c2d890c0844bee9c037fc7` |
| `RandomForest.joblib` | `d89519212a738dcd2c243e2f4c58e155f9ad2d4e0d0363df183f20d8294be8ae` |
| `HGB.joblib` | `acf064f5f8653845d0997181dd613c7fb2cc958b5f5e7ca70d4ecc3fd034694a` |
| `LogisticRegression.joblib` | `109fa87a78d604d12fa1bb855dfe1784f481bb13461413fe3474f5a69df450f0` |

**The files are not distributed**, so a fresh clone cannot make these predictions: it reports each
model as unavailable. They were trained mainly on OpenFundex, whose displayed licence (CC BY 4.0) has
not been independently verified, and whether a trained model may be redistributed under it has not been
established. Training data, prepared rows and model metadata are withheld for the same reason. Only
the project owner's own copy can be used. The research scripts
([application-compatible](supervised-research/application-compatible/README.md)) show how the models
were built, but need source data you obtain yourself under its own terms, and files rebuilt elsewhere
may not match the hashes above, which the application would refuse. Reproduction on another machine
has not been tested.

## Limitations

US public non-financial companies only; no independent test (earliest June 2027); about 19 of 20 flags
wrong and many filings missed; monthly or quarterly records turned into a year were never validated;
labels rest largely on one automated or AI reading; the missing-value-flags leakage check failed
([feasibility review](integration-feasibility-review.md)); synthetic companies test that the software
works, not that it predicts; synthetic or manually entered companies are unlike the training data; licence of the main source
unverified, so do not distribute the model files. Not for any real decision.

## Effect on earlier records

Stage 3 passed with Isolation Forest off by default (unchanged) and recorded HGB as a blocker. That blocker
concerns the UCI model and still holds; the Histogram Gradient Boosting model here is a different one. Stage
3 was **not** re-audited for this addition.
