# Supervised bankruptcy model: final research report (final-v1)

2026-12-06. **Status: research-only.** Not integrated, not production-ready, not validated on unseen
outcomes.

Question: will a company itself file, or have filed against it, a US Chapter 7 or 11 petition within
365 days after filing its annual report?

Related files: [initial audit](00-initial-audit.md) · [data corrections](data-corrections.md) ·
[feature dictionary](feature-dictionary.md) · [frozen protocol](protocol.md) ·
[all results tables](results-tables.md) · [future test plan](future-test-plan.md)

## Summary

- The model ranks companies far better than every baseline, in both periods and on unseen companies.
- At the working threshold it finds about **half** the bankruptcies and about **19 of every 20 alerts
  are wrong**.
- It failed two of the checks fixed before training, so the verdict is **research-only**.
- A serious defect in the source data was found and removed. **The earlier OpenFundex experiment used
  the defective fields; do not rely on its figures.**

## 1. Sources and provenance

| Source | Use | Licence as stated |
|---|---|---|
| OpenFundex (local copy; SEC EDGAR extraction by a third party) | statements and company IDs | CC BY 4.0 per its card, not independently verified |
| [US Bankruptcy Dataset](../dataset-expansion/sources-and-licensing.md) | petition cross-check | CC0 data |
| SEC EDGAR filings and indexes | label reading and value checks | public |

SEC pages were read in the built-in browser; only company IDs and filing addresses were requested.

## 2. Dataset corrections

Details in [data corrections](data-corrections.md).

- Net income and operating income removed: fourth-quarter amounts appear in annual rows (net income
  wrong in 14.5% of matched filings, 35% of bankrupt-company rows).
- Three petitions added after reading filings, one of which (Abakan) had been wrongly rejected.
- Rejected claims now remove only the affected company-years, not the whole company.
- 1,021 negative companies and 105 rejected-claim companies checked for 8-K Item 1.03: no missed
  petition found.
- Co-registrant duplicates removed; impossible values blanked.
- **Correction to the previous report:** the change was not "9 removed, 6 added". Against the
  original experiment it is now 331 − 10 + 13 = 334.

## 3. Final counts

| Quantity | Count |
|---|---|
| Modelled company-years (filings 2010 to March 2025) | 50,975 |
| Companies / company families | 8,588 / 8,582 |
| Bankrupt companies = petitions = positive company-years | 334 |
| Negative company-years | 50,641 |
| Competing-event company-years (sensitivity only) | 16 |
| Reserved future cohort (April 2025 to March 2026, no outcomes) | 3,317 reports |
| Register: companies with at least one accepted petition | 765 |

## 4. Inclusion and exclusion

**In:** annual report, filed 0 to 183 days after period end, first filing per company and period,
non-financial SIC code, positive total assets, one-year outcome complete.

**Out:** filings on or after a known petition (806); unverified or unresolved claim in the history
(186); after a receivership, assignment or foreign proceeding (10); identical co-registrant copies
(19). A negative means "no qualifying petition found", not "healthy".

## 5. Features

41 retained: 23 current-year ratios, 10 changes against the previous year, 8 sector flags
([dictionary](feature-dictionary.md)). Excluded: net income, operating income and all ratios from
them; debt totals not available; identifiers, dates, ticker, outcome columns and stored scores.

## 6. Leakage prevention

| Check | Result |
|---|---|
| Training outcomes complete before each test year | enforced and tested |
| Previous-year statement filed before the current one | enforced and tested |
| Shuffled training labels | PR-AUC 0.0079, about the prevalence 0.0085: pass |
| Missing-value flags alone | ROC-AUC **0.687**, above the 0.60 limit: **fail** |
| Same without the `years_of_cash` flag (added afterwards) | 0.582 |
| Clipping, imputation, calibration, thresholds | learned from earlier data only |

`years_of_cash` is blank whenever operating cash flow is positive, so its flag carries the sign of
cash flow. That is a design flaw in the check rather than evidence of future information, but the
rule was fixed beforehand and stays failed.

## 7. Splitting

- **Primary (forward in time):** for each filing year, train on reports filed over a year before that
  year starts. Selection, calibration and thresholds use 2015 to 2021 only.
- **Later blocks 2022 to March 2025:** reporting only. Previously examined: **not independent.**
- **Secondary (companies apart):** five folds by company family. It asks about unseen companies, not
  about the future.
- **Untouched test:** none exists today. The April 2025 to March 2026 filings are reserved.

## 8 and 9. Models and results

| Model | Search score 2015-21* | PR-AUC 2015-21 pooled | PR-AUC later | ROC-AUC later | Brier later | PR-AUC companies apart | Later: recall / precision / alert rate |
|---|---|---|---|---|---|---|---|
| **CatBoost** | **0.145** | **0.084** | 0.065 | **0.881** | 0.00827 | **0.126** | 0.53 / 0.053 / 8.4% |
| Random Forest | 0.140 | 0.077 | 0.068 | 0.853 | 0.00825 | 0.097 | 0.40 / 0.053 / 6.5% |
| HistGradientBoosting | 0.119 | 0.078 | **0.068** | 0.875 | **0.00820** | 0.098 | 0.47 / 0.055 / 7.4% |
| Logistic Regression | 0.062 | 0.039 | 0.045 | 0.778 | 0.00833 | 0.057 | 0.32 / 0.034 / 7.9% |
| Application risk score | | 0.020 | 0.032 | 0.698 | 0.00842 | 0.019 | 0.19 / 0.035 / 4.7% |
| Warning-sign count | | 0.014 | 0.023 | 0.766 | 0.00839 | 0.016 | cannot alert 5% or fewer |
| Size only | | 0.006 | 0.011 | 0.629 | 0.00847 | 0.006 | 0.00 / 0.000 / 6.3% |
| Prevalence | | 0.006 | 0.007 | 0.413 | 0.00847 | | |

\* Mean of yearly PR-AUC weighted by bankruptcies; 2021 has only 2, so single years are noisy.
Later threshold figures use the level that alerted 5% on 2015-2021.

**Reading the metrics** (bankruptcies are under 1% of rows):

- **PR-AUC:** average share of alerts that are right, across recall levels. Random ordering gives
  about the prevalence (0.0085), so 0.065 is roughly 7.6 times random, and still low in absolute terms.
- **ROC-AUC:** chance a bankrupt company is ranked above a non-bankrupt one. It looks flattering when
  positives are rare.
- **Recall:** share of bankruptcies flagged. **Precision:** share of flags that are bankruptcies.
  **F1:** their combination (0.097).
- **False-positive rate:** share of non-bankrupt companies flagged. **Alert rate:** share of all
  companies flagged.
- **Brier:** error of the probabilities. A constant guess scores 0.00846; the model 0.00827, only
  slightly better.

The application's risk score is not designed to predict bankruptcy and was run without net income
and operating income, so it is handicapped here. It is not a verdict on the application.

CatBoost's later PR-AUC is 0.065 (95% 0.045 to 0.104), ROC-AUC 0.881 (0.858 to 0.904). Calibration
is reasonable overall but the highest group is overconfident (12.7% predicted, 7.8% observed).

## 10. Threshold

Probability **0.0281**, the value that alerted 5% of company-years in the 2015-2021 predictions.
It does **not** hold that rate later:

| Data | Alert rate | Recall | Precision | False-positive rate |
|---|---|---|---|---|
| 2015-2021 (where it was set) | 5.0% | 0.42 | 0.057 | 4.7% |
| 2022 to March 2025, walk-forward | 8.4% | 0.53 (0.43 to 0.62) | 0.053 | 8.1% |
| Saved model, April 2024 to March 2025 | 11.1% | 0.80 (20 of 25) | 0.053 | 10.6% |
| Saved model, future cohort | 8.9% (294 reports) | unknown | unknown | unknown |

Other saved levels: 1% (0.0768), 2% (0.0532), 10% (0.0160). If a fixed review workload matters, flag
the top share of each year instead: top 5% gave recall 0.39 and precision 0.066 in the later blocks.

## 11. Errors (later blocks)

- **Missed:** 54 of 114. Their petitions came later (median 266 days against 183) and 7% showed no
  warning sign.
- **False alerts:** 1,067, about 19 alerts per bankruptcy found. 93% showed two or more warning signs:
  distressed companies that did not file within a year. 6.7% filed later than that.
- **False-positive rate by group:** three warning signs 44%; assets USD 10-100m 15%; mining, oil and
  gas 14%; services 6%; above USD 10bn 1%.
- Groups with few bankruptcies (most sectors, very large and very small firms) cannot be assessed.

Strongest inputs (SHAP): change in retained earnings, equity to assets, change in equity, size,
liabilities to assets, asset growth, retained earnings to assets.

## 12. Model selection

**CatBoost**, depth 6, 300 iterations, all 41 features, chosen by the rule fixed beforehand.

- It had the best search score. Random Forest was 0.0054 behind, just outside the 0.005 tie margin.
- **It is not consistently better.** Over time its difference from HistGradientBoosting and from
  Random Forest is indistinguishable from zero (later blocks −0.003, 95% −0.024 to +0.018), and both
  scored slightly higher in the later blocks.
- It is clearly better on companies apart (+0.028, 95% 0.012 to 0.044). These comparisons were added
  after the results.
- HistGradientBoosting would be a defensible simpler choice. Fitting any of them takes seconds on CPU.

Verdict checks: beats every baseline in both periods (pass); later recall 0.53 at least 0.40 (pass);
realised alert rate 8.4% at most 8% (**fail**); flags-only 0.687 below 0.60 (**fail**); companies
apart above warning signs (pass).

## 13. Limitations and unresolved risks

- No independent test. Every period here has been looked at.
- Most positives rest on one AI reading or an automated text screen; no court dockets, no second
  reviewer. Negatives were only partly checked, and petitions after deregistration are invisible.
- 334 bankruptcies is small; subgroup and yearly figures are very uncertain.
- Source data is a third-party extraction in which one serious defect was found by sampling. Other
  fields matched in samples, not in full.
- US SEC registrants, non-financial, annual reports, USD only. Nothing is known about private,
  small-business or non-US companies.
- Not for companies with an earlier bankruptcy: they were excluded.
- The alert rate drifts upward over time.
- Sector flags use present-day industry codes.

## 14. Reproduce

From the repository root. Verifies the dataset and saved model without overwriting anything:

```
.venv\Scripts\python.exe -B docs\ml-engine\supervised-research\final-model\reproduce.py
```

Add `search` to repeat the 48-setting search. Tests:

```
.venv\Scripts\python.exe -m pytest docs\ml-engine\supervised-research\final-model --no-cov
```

Score a table of statements (`score.py INPUT OUTPUT.csv`). To rebuild from nothing, move the two
`final-v1` data folders aside, then run `build_dataset.py`, `train.py search`, `evaluate`,
`finalize`, `register_model.py`, `posthoc.py`, `make_tables.py`. Needs `data/raw/openfundex` and
`dataset-expansion/candidate-data/`, neither in Git. Seed 42; versions are in
[`freeze.json`](freeze.json): Python 3.12.10, scikit-learn 1.9.1, CatBoost 1.2.10, numpy 2.5.3,
pandas 3.0.6.

`register_model.py` was written after the freeze: it renames the model's metadata so existing project
tooling can read it. `posthoc.py`, `make_tables.py`, `reproduce.py`, `score.py` and the tests are not
frozen and select nothing.

## Artifacts

| What | Where |
|---|---|
| Saved model (features, preprocessing, estimator, calibrator, thresholds) | `data/models/supervised/final-v1/model.joblib` (not in Git) |
| Model metadata | `data/models/supervised/final-v1/model.json` |
| Model-ready data, future cohort | `data/processed/supervised/final-v1/*.parquet` (not in Git) |
| Dataset manifest, label register v2, corrections | same folder: `dataset-manifest.json`, `label-register-v2.csv`, `label-corrections.csv` |
| Search, evaluation, confusion matrices, calibration | `search-results.json`, `evaluation-results.json`, `posthoc-results.json` |
| Predictions | `evaluation-predictions.parquet`, `future-cohort-predictions.csv` |
| Final-model check and SHAP importance | `final-model-results.json` |
| Code and documents | this folder |

Load the model only with `distress_features.py` and `distress_model.py` on the path. `joblib` files
run code when loaded: never load one from an untrusted source.

## 15. Is the supervised ML work complete?

**As a research component, yes:** a documented, versioned, reproducible model with its limits
measured. **As a validated predictor, no.**

Classification: **research-only.** Not ready for controlled integration.

Before integration could be considered:

1. **Pass the independent test** in [the plan](future-test-plan.md), not before June 2027.
2. **Close the input gap.** The application stores no retained earnings, property and equipment,
   goodwill, intangibles, share count or SIC code. Retained earnings drive the strongest inputs.
   Either the application collects them, which needs a schema change, or a reduced model is trained
   and tested separately.
3. Confirm that users' companies resemble the training population. Most small businesses will not.
4. Decide the alert workload and how the false alerts will be explained.
5. Keep it separate from the deterministic risk score and the anomaly detector, shown as an
   experimental estimate, never as a low, medium or high rating.
