# OpenFundex controlled experiment: results

Date: 2026-12-05. **Experimental research findings. Not production-ready, not integrated, and no
evidence about private or non-US companies.**

Protocol: [frozen](protocol-frozen.md) before training (hashes in [`freeze.json`](freeze.json)).
Code: [`experiment.py`](experiment.py). All figures: [results tables](results-tables.md).

## Verdict under the frozen criteria

CatBoost was chosen on validation (PR-AUC 0.186 against 0.132 for HGB). **All four criteria were
met, so the protocol's verdict is "worth further research".**

| # | Criterion | Result | Outcome |
|---|---|---|---|
| 1 | PR-AUC above every baseline, intervals above zero | 0.055; lead of 0.031 over the best baseline, interval 0.018 to 0.055 | met |
| 2 | Recall at least 0.40 at the 5% alert-rate threshold | 0.509 (interval 0.417 to 0.599) | met, see below |
| 3 | Missing-value flags alone: ROC-AUC below 0.60 | 0.500 | met |
| 4 | Unseen companies: PR-AUC not below any baseline | 0.056 against at most 0.023 | met |

## Why this is a weak result despite passing

1. **The 5% threshold alerted 8.8% of test rows**, not 5%. Criterion 2 was met as frozen, but at a
   higher alert load than its name suggests. Recall at an exact 5% on test was not computed.
2. **About 95% of alerts are wrong.** Precision 0.049: some 21 alerts per bankruptcy found, and 55 of
   112 bankruptcies missed.
3. **Probabilities are not usable.** Brier score 0.0087 is worse than a constant at the base rate
   (0.0083). Mean predicted 1.6% against 0.8% observed; the top group predicts 9.8%, observed 4.7%.
4. **Large fall from validation to test**: PR-AUC 0.186 to 0.055. Validation was used for selection,
   calibration and thresholds, and covers 2019-2020; the cause of the fall was not established.
5. **Two baselines are very weak** (size only and Logistic Regression, PR-AUC about 0.01), so beating
   them says little. The warning-sign count (0.024) is the meaningful comparison.

## Models on the test years

| Model | PR-AUC | ROC-AUC | Recall | Precision | FPR | Specificity | Alert rate |
|---|---|---|---|---|---|---|---|
| CatBoost | 0.055 | 0.881 | 0.509 | 0.049 | 0.084 | 0.916 | 0.088 |
| HGB | 0.045 | 0.842 | 0.455 | 0.050 | 0.074 | 0.926 | 0.077 |
| Warning signs | 0.024 | 0.786 | 0.000 | 0.000 | 0.000 | 1.000 | 0.000 |
| Logistic Regression | 0.012 | 0.607 | 0.098 | 0.018 | 0.045 | 0.955 | 0.046 |
| Size only | 0.011 | 0.624 | 0.000 | 0.000 | 0.029 | 0.971 | 0.029 |

Recall onward is at each model's 5% threshold; realised alert rates differ, so recalls are not
like-for-like. The warning-sign count has only five values and no level that alerts 5% or fewer
except "none". At its 10% threshold it reaches recall 0.214 with 5.5% alerted.

Both HGB and CatBoost have PR-AUC above all three baselines on the main test, intervals above zero.
CatBoost against HGB was not tested for significance.

## Healthy-company recognition

- No warning signs: 4,526 rows, no alerts, so both bankruptcies in that group were missed.
- Two or more signs: false-positive rate 17%; three signs: 37%.
- This is "low bankruptcy risk within a year", not a finding that a company is healthy.

## Secondary diagnostic: companies separated (19 bankruptcies)

CatBoost: PR-AUC 0.048 (0.026 to 0.097), recall 0.42. Its lead over the warning-sign count has an
interval that includes zero (-0.001 to +0.065), and HGB (0.018) fell below that count (0.027). This is
**not conclusive validation** and does not confirm the main result.

## Other observations

- Size is the largest feature, then equity, profitability and current liabilities. Removing size or
  equity lowers test PR-AUC from 0.055 to about 0.04.
- The smallest and largest size groups are rarely alerted (under 20 bankruptcies in each).
- No missing-value leakage was detected; this does not rule out other leakage.
- Fit time: CatBoost 4.6 s, HGB 0.1 s, Logistic Regression 0.1 s. HGB's very short fit suggests its
  default early stopping ended early; this was not examined and nothing was changed.

## Limitations

- **The test years are not unseen data**: distributions, rates and labels there were inspected during
  research, and label removals included test years ([disclosure](protocol-frozen.md)).
- Only positive labels were reviewed; 213 of those passed an automated screen only. Missed
  bankruptcies are unmeasured.
- Companies recur across the time split. US SEC filers, annual statements only. Column-to-XBRL
  mapping unverified. Licence and provenance rest on the dataset card.
- Intervals cover company sampling only, not fitting or label uncertainty.

## Artifacts

`data/processed/supervised/openfundex/` (`selection.json`, `test-results.json`) and
`data/models/supervised/openfundex/` (research-only `joblib` models and metadata). Model files are
ignored by Git; the JSON files are not.

## Recommendation

Do not integrate. Any further work is a new protocol, and these test years can no longer serve as its
test: new later data or another source would be needed.
