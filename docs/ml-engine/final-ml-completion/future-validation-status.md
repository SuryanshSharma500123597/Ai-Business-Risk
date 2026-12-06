# Independent future validation: status

## **PENDING. Not run, not passed.**

The outcome windows of the reserved reports close on 31 March 2027. The test may run from **1 June
2027**.

## Four kinds of evidence, kept apart

| Kind | Data | What it can support |
|---|---|---|
| Development validation | filings 2015-2021, each year predicted from earlier ones | choosing models and thresholds; optimistic |
| Previously examined temporal evaluation | 2022 to March 2025 | a description of later behaviour; **not independent** |
| Company-separated diagnostic | all years, five folds by company | unseen companies; ignores time |
| **Future independent evaluation** | 3,317 reports filed April 2025 to March 2026 | the only independent test; **not yet available** |

The audit of this milestone adds diagnostics of the second and third kinds only. No later test result
has been reused as independent evidence.

## Verified on 2026-12-06 (no outcomes used)

| Check | Result |
|---|---|
| Reports / companies | 3,317 / 3,313; four companies have two reports |
| Report identifiers unique and identical across prediction files | yes |
| Filing dates | 1 April 2025 to 31 March 2026 |
| Predictions present, between 0 and 1 | yes: full CatBoost and four application models |
| Predictions reproduce from the saved models | yes |
| Outcome columns in any cohort file | none |
| Label-matching code reproduces every development label | yes |
| Fingerprints of predictions, models, plan and application criteria | `preregistration.json` |

Alerts at the saved 5% level: full CatBoost 294, application CatBoost 281.

## Not entirely unseen

While reconciling labels, some 2025 and 2026 petitions were read and the event lists contain dates in
the window. No outcome has been joined to the cohort or compared with its predictions.

## Rules

- **Unit:** one report. Companies with two reports count twice; intervals resample companies, and
  criterion 4 counts bankrupt companies.
- **Outcome window:** 365 days after the filing date.
- **Labels:** the petition definition and claim classes of the label register; unknown and competing
  cases are excluded. Every cohort company needs a checked row; unchecked is not healthy.
- **Duplicates:** report identifiers are unique; the cohort holds the first filing per company and
  period.
- **Criteria:** unchanged from the [plan](../supervised-research/final-model/future-test-plan.md). The
  warning-sign baseline is the four-sign count saved with the full model's predictions. Full CatBoost
  and application CatBoost are judged; the other application models are reported only.

## How to run it

1. From June 2027, build `labels.csv` (`cik, petition_date, claim_class, evidence`) for all 3,313
   companies from SEC filings, **without opening any prediction file**, using at least one source that
   does not rely only on 8-K Item 1.03.
2. Run:

```
.venv\Scripts\python.exe -B docs\ml-engine\final-ml-completion\evaluate_future.py evaluate labels.csv
```

It refuses to run earlier, to run twice, or if any fingerprinted file has changed. `verify` can be run
at any time; `selftest` exercises the code on random fake labels and keeps nothing.

The data folders are not in Git. **If they are lost, the test cannot be run.**
