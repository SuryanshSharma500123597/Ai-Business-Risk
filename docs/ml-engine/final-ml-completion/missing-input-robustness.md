# Missing-input robustness

**The application-compatible model is fragile when values are left out.** Walk-forward models, 2022 to
March 2025 (13,353 company-years, 114 bankruptcies), thresholds unchanged. A previously examined
period: diagnostic only.

Three different things are kept apart:

| Kind | Meaning | Here |
|---|---|---|
| Blank in the source | the filing data has no value (it may mean "none") | measured as it is |
| Not stored by the application | retained earnings, fixed assets, goodwill, intangibles, share count | excluded from the app models altogether |
| Deliberately removed | a value that existed, blanked for this test | the scenarios below |

Nothing was filled in or invented.

## Deliberate removal, application CatBoost

Removed for this year and the previous one. "Tolerable" is the definition fixed in the
[audit rules](audit-protocol.md).

| Removed | PR-AUC | Recall | Alert rate | Previous alerts lost | Tolerable |
|---|---|---|---|---|---|
| nothing | 0.054 | 0.41 | 7.5% | | |
| inventory | 0.053 | 0.40 | 7.2% | 6% | **yes** |
| payables | 0.053 | 0.43 | 7.2% | 8% | **yes** |
| receivables | 0.058 | 0.46 | 8.5% | 2% | no (alert rate up 1.0 point) |
| capex | 0.047 | 0.39 | 8.0% | 10% | no |
| long-term debt | 0.064 | 0.38 | 6.1% | 19% | no |
| operating cash flow | 0.041 | 0.43 | 7.6% | 27% | no |
| interest expense | 0.050 | 0.34 | 5.6% | 24% | no |
| total liabilities | 0.053 | 0.32 | 4.9% | 34% | no |
| whole previous year | 0.041 | 0.39 | 7.5% | 29% | no |
| cash flow, capex, receivables, long-term debt | 0.049 | 0.39 | 6.3% | 36% | no |
| all six fields the app does not require | 0.048 | 0.39 | 6.0% | 40% | no |
| required fields only, no previous year | 0.033 | **0.21** | 4.4% | **67%** | no |

A flat alert rate can hide change: without cash flow the rate barely moves, but 27% of the original
alerts disappear and others replace them.

## Random removal (average of 5 seeds)

| Share of inputs removed | App CatBoost: PR-AUC / recall / alerts lost | Full CatBoost |
|---|---|---|
| 20% | 0.043 / 0.27 / 48% | 0.051 / 0.43 / 30% |
| 40% | 0.032 / 0.13 / 78% | 0.044 / 0.27 / 53% |
| 60% | 0.023 / 0.04 / 93% | 0.034 / 0.15 / 74% |

The other application models are no better: at 20% removal Random Forest loses 47% of its alerts,
HistGradientBoosting 49% and Logistic Regression 62%. **Emptier statements make the model go quiet,
which a user could read as reassurance.**

## Misleading direction: cash flow

| True operating cash flow | Alert rate with it | Alert rate with it blanked |
|---|---|---|
| negative (5,718 rows, 94 bankruptcies) | 13.6% | 10.8% |
| positive (7,374 rows, 18 bankruptcies) | 2.6% | 5.1% |

Leaving it out makes weak companies look safer and healthy ones look riskier. One cause is the
`years_of_cash` feature, which is blank both when cash flow is positive and when it is unknown.

## Blanks that are already in the source

| Inputs present (of 14) | Rows | Bankruptcies | Alert rate | Recall |
|---|---|---|---|---|
| 9 or fewer | 1,976 | 11 | 2.4% | **0 of 11** |
| 10 to 11 | 4,130 | 27 | 6.0% | 0.26 |
| 12 to 13 | 6,283 | 69 | 9.3% | 0.55 |
| all 14 | 964 | 7 | 11.7% | 0.29 (too few to judge) |

Groups differ in kind as well as completeness, so this shows association, not cause.

## The full-feature model fed from the application

Without the five things the application does not store, the full model's recall falls from 0.53 to
0.40 and it loses 36% of its alerts. **It must not be fed from the application.**

## The deterministic score, for comparison

Same removals, scored with the research threshold: without cash flow its recall falls from 0.19 to
0.14, and without the four optional fields no company reaches the threshold. This concerns using that
score to rank bankruptcy, not the application's own risk bands, which were not examined.

## Conclusions

- Tolerable to omit: **inventory and payables** only.
- Cash flow, total liabilities, interest, long-term debt and the previous year matter materially.
- The model cannot tell "this company has none" from "the user did not enter it". Source data blanks
  long-term debt in 62% and interest in 45% of rows, so requiring them is not straightforward either.
- The saved models score any statement, even an empty one. Integration would need an input guard that
  does not exist.
