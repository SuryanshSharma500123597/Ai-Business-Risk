# Initial audit

Findings gathered from the files before the experiment (2026-12-05).

## What existed

| Item | State |
|---|---|
| Source data | `data/raw/openfundex`: 357,510 rows, 14,886 companies, 120 columns |
| Labels as published | unreliable; reviewed in [the deeper audit](../deeper-audit/README.md) |
| Event register | [event table](../event-table/README.md): 1,107 rows, 762 companies with a usable petition |
| Original experiment data | 50,950 company-years, 8,581 companies, 331 bankrupt |
| Original features | 14 ratios; included net income and operating income |
| Original splits | filings 2010-17 train, 2019-20 validation, 2022 to March 2025 test; a company-separated diagnostic |
| Original result | CatBoost test PR-AUC 0.055, ROC-AUC 0.881, recall 0.51 at an 8.8% alert rate, precision 0.049, calibration worse than a constant |
| Earlier research | HGB, CatBoost, LightGBM, Random Forest, Logistic Regression on UCI Taiwanese and Polish data |
| Environment | project `.venv`: Python 3.12, scikit-learn 1.9.1, CatBoost 1.2.10, SHAP; no LightGBM |
| Reproducibility pattern | frozen protocol with hashes, seed 42, outputs never overwritten |

## Problems found before training

1. **Source defect, not known until now.** Some annual rows hold fourth-quarter values for net income
   and operating income. See [data corrections](data-corrections.md). The original experiment used
   both.
2. **The count in the last report was wrong.** It said 331 to 333 through 9 removals and 6 additions.
   The files show 10 removals and 12 additions (Williams Industrial was the unreported removal, and
   only half the additions were counted).
3. **Company-level exclusion used the future.** A company whose claim was rejected lost all of its
   earlier years.
4. **A confirmed petition had been rejected.** Abakan had an involuntary chapter 11 petition filed
   against it; the earlier review recorded only a receivership.
5. **Negative labels had never been checked.**
6. **No untouched test period exists.** 2022 to March 2025 has been examined repeatedly.

## Leakage exclusions carried forward

Never model inputs: bankruptcy dates, chapters and flags, every `target_*` column, ticker, identifiers,
filing dates, split labels, quality flags, source file names, stored composite scores and ratios, and
`total_debt` (it duplicates long-term debt).
