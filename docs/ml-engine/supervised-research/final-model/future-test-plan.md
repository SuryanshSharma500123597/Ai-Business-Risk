# Independent test of the saved model: plan fixed in advance

Written 2026-12-06, **before** the outcomes are complete.

## What is already fixed

- Model: `data/models/supervised/final-v1/model.joblib`
  (SHA-256 `79b312a724e86f618f92ce2ff0f02b94cd2d76cedea389c409ea66fe94f6403d`).
- Cohort: 3,317 annual reports filed 1 April 2025 to 31 March 2026.
- Predictions: `data/processed/supervised/final-v1/future-cohort-predictions.csv`
  (SHA-256 `40d09e6e9bf16f51f071d5aadaa196d4ef374af502f1459cbf7825dc3a6671cf`); 294 alerts at the 5%
  level. The model was trained only on reports filed before April 2024.

## Not entirely unseen

Some petitions inside this window have already been read while reconciling labels, and the event
lists in use contain 2025 and 2026 dates. No outcome has been joined to this cohort or compared with
its predictions. Whoever runs the test should not change the model, thresholds or this plan.

## When and how

1. Not before **1 June 2027** (windows close 31 March 2027, plus time for filings to appear).
2. Rebuild petition labels from SEC filings under the same definition, for every cohort company,
   without looking at the predictions; read every candidate filing. Use at least one source that does
   not rely only on 8-K Item 1.03.
3. Join once.

## Pass criteria

| # | Criterion |
|---|---|
| 1 | PR-AUC above the warning-sign count and the application's risk score, paired 95% intervals above zero |
| 2 | Recall at least 0.40 at the saved 5% threshold, with a realised alert rate at most 10% |
| 3 | Brier score below that of a constant at the cohort's own rate |
| 4 | At least 20 bankruptcies; with fewer, the result is inconclusive whatever the numbers |

The warning-sign scores are in the predictions file; the application's score is computed from the
saved cohort inputs with the same code as in `train.py`.

Passing would support a **controlled, clearly labelled trial**, not production use.
