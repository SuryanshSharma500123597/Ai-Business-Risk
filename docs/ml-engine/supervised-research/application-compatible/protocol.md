# Application-compatible experiment: protocol

Written and frozen 2026-12-06, before any model was fitted to this feature set. Research only.

It follows the [full-feature protocol](../final-model/protocol.md), which stays unchanged. Only the
differences below apply.

## Disclosure

The full-feature results on these same rows and years, including 2022 to March 2025, were seen
before this experiment was designed. The decision to drop size from the main set was made with
knowledge that it was an important input there. **No period is an untouched test.**

## Question

How much predictive value remains if a model may use only what the application stores today?

## Data

Same 50,975 company-years, 334 bankruptcies, labels, dates and exclusions as `final-v1`. Only
application fields are written to the new dataset.

## Features (30)

19 current-period ratios, 8 changes against the previous annual period and 3 sector flags, as in
`app_model.py`. Removed from the 41: retained earnings (two features), fixed assets, goodwill and
intangibles, share count (the application stores none of these), five sector flags the application
cannot express, and size. Size is removed because the application holds INR, USD or EUR amounts and
no exchange rate with a period. Net income and EBIT are stored by the application but stay out, as in
`final-v1`: the research source is defective for them.

## Changes to the earlier protocol

| Item | Change |
|---|---|
| Feature sets searched | the same three names, restricted to the features above |
| Warning-sign baseline | three signs (negative operating cash flow, negative equity, current liabilities above current assets); the accumulated-deficit sign needs retained earnings |
| Comparison | full-feature models scored on identical rows, paired bootstrap; companies-apart folds are identical |
| Informational variant | the chosen model plus `size_log_assets` (US dollars), later blocks only; never selected |
| Final fits | all four models are saved, each with its own setting, calibrator and thresholds |
| Outcome | one of three, below |

Everything else is unchanged: walk-forward blocks, 2015-2021 for selection, calibration and
thresholds (total alert rates 1, 2, 5 and 10%; 5% primary), the same grids, seed 42, tie margin
0.005, 2,000 family bootstrap samples, filings before April 2024 for the final fit.

## Outcome rules

1. **Retains enough for a future integration review**, only if all hold: PR-AUC above every baseline
   (paired 95% interval above zero) in both periods; later recall at least 0.40 at the 5% threshold
   with realised alert rate at most 8%; missing-value flags alone ROC-AUC below 0.60;
   companies-apart PR-AUC above the warning-sign count; and later and companies-apart PR-AUC each at
   least 75% of the full-feature CatBoost's.
2. **Some signal, not reliable enough:** the chosen model's PR-AUC is above the warning-sign count
   and prevalence (paired interval above zero) in both periods, but rule 1 fails.
3. **Insufficient:** otherwise.

The flags-only rule is kept as before even though the `years_of_cash` blank carries the sign of cash
flow; the figure without that flag is reported for information and does not change the outcome.

## Future cohort

The saved models may score the application-compatible copy of the reserved reports. No outcome is
joined, nothing is tuned on it, and the existing predictions and
[test plan](../final-model/future-test-plan.md) are not touched.
