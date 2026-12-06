# Application-compatible bankruptcy model: research report

2026-12-06. **Research only. Not integrated, not production-ready, not validated on unseen outcomes.**

Question: how well can the 12-month US Chapter 7/11 filing be predicted using only what the
application stores today?

## Outcome

**2. The application-compatible model has some predictive signal but is not reliable enough.**

- It clearly beats the warning-sign count and prevalence, including on companies never seen.
- Compared with the full-feature model it keeps about 83% of PR-AUC in the later years, 70% in the
  selection years and **66% on unseen companies**.
- About 19 of 20 alerts are wrong and it misses 59% of bankruptcies at its working threshold.

Frozen [protocol](protocol.md) and hashes (`freeze.json`) were written before fitting. The full-feature
experiment and its model are unchanged.

## 1. Application field inventory

Read from `backend/database/models.py`, `backend/data_engine/contracts.py`,
`backend/app/schemas/companies.py`, `backend/data_engine/validate/manual_input.py` and
`frontend/src/lib/financials.ts`.

| Group | Stored per period | Used by this model |
|---|---|---|
| Income | revenue, cogs, gross_profit, opex, ebitda, da, ebit, interest_expense, tax, net_income | revenue, interest_expense |
| Balance sheet | cash, receivables, inventory, payables, current_assets, current_liabilities, total_assets, total_liabilities, equity, total_debt, st_debt, lt_debt | all except total_debt and st_debt |
| Cash flow | capex, ocf, fcf, dividends | capex, ocf |
| Company | sector (manufacturing, retail, services_saas), currency (INR, USD, EUR; default INR) | sector |
| Period | period_start, period_end, frequency (monthly, quarterly, annual), source | previous annual period |

**Not stored:** retained earnings, property and equipment, goodwill, intangibles, share count,
industry code, filing or availability date.

Stored but not used: `net_income` and `ebit`, because the research source holds fourth-quarter
amounts for them in some annual rows; total and short-term debt and EBITDA, which the research data
cannot supply; the other fields, which the earlier work did not verify.

**How data gets in, and what that means for prediction:**

| Route | Can it feed this model? |
|---|---|
| Manual entry form | **No as it stands:** it submits monthly periods only; the model needs annual ones |
| Financials API | Yes, it accepts annual periods |
| Synthetic companies | Annual possible, but invented data cannot validate anything |
| EDGAR adapter in `data_engine/ingest` | present and disabled by default; no service was found that calls it |

- Adding up 12 months into a year is possible in principle; it is not built or tested here.
- Required for the application's coverage gate are only revenue, cogs, cash, current assets and
  liabilities, total assets and liabilities, equity and interest. **Operating cash flow, capex,
  receivables, inventory, payables and long-term debt are optional**, so real entries may be far
  emptier than the research data.
- The model was built on "365 days after the annual report was filed". The application records no
  such date.

## 2. Feature mapping and retained / excluded

Application field → research column: `cash`→`cash_and_equivalents`, `receivables`→
`accounts_receivable`, `payables`→`accounts_payable`, `lt_debt`→`long_term_debt`,
`equity`→`stockholders_equity`, `ocf`→`operating_cash_flow`; `total_assets`, `current_assets`,
`current_liabilities`, `total_liabilities`, `inventory`, `revenue`, `interest_expense`, `capex` keep
their names. Matching is by meaning; the application's definitions were not compared filing by
filing.

**Retained (30 of the 41, counting 3 sector flags):**

| Set | Features |
|---|---|
| Current period (19) | current_ratio, cash_to_assets, cash_to_current_liabilities, working_capital_to_assets, equity_to_assets, negative_equity, liabilities_to_assets, current_liabilities_to_assets, long_term_debt_to_assets, interest_to_assets, ocf_margin, asset_turnover, ocf_to_assets, ocf_to_current_liabilities, free_cash_flow_to_assets, years_of_cash, receivables_to_assets, inventory_to_assets, payables_to_assets |
| Against previous year (8) | assets_growth, revenue_growth, equity_change_to_assets, cash_change_to_assets, ocf_change_to_assets, current_ratio_change, cash_burn_two_years, has_previous_year |
| Sector (3) | manufacturing, retail, services_saas |

**Excluded (11):**

| Feature | Reason |
|---|---|
| retained_earnings_to_assets, retained_earnings_change_to_assets | retained earnings not stored |
| fixed_assets_to_assets | property and equipment not stored |
| goodwill_intangibles_to_assets | not stored |
| share_count_growth | share count not stored |
| size_log_assets | needs US dollars; no exchange rate is stored with a period |
| 5 sector flags (agriculture, mining and oil, construction, transport and utilities, wholesale) | the application cannot express these sectors |

Sector is mapped from SIC codes (2000-3999 manufacturing, 5200-5999 retail, 7000-8999 services). The
last is much broader than "software as a service". 23% of research rows fit none of the three.

## 3. Dataset

`data/processed/supervised/application-compatible-v1/`, built by `build_app_dataset.py` from
`final-v1` (read only). Unavailable columns are not written at all.

Identical to the full experiment: 50,975 company-years, 8,588 companies, 334 bankruptcies, labels,
prediction dates, exclusions and the 3,317-report reserved cohort. Blank shares matter: long-term
debt 62%, interest 45%, inventory 44%, total liabilities 26%, receivables 23%, operating cash flow
17%. Blanks are never filled when features are built.

## 4. Validation

As in the full experiment: each filing year predicted from earlier, completed outcomes; 2015-2021 for
choosing, calibrating and thresholds; 2022 to March 2025 reported only; a companies-apart run on
identical folds. **Every period has been examined before; none is an independent test.**

Chosen by the fixed rule: **CatBoost**, depth 6, 300 iterations, all 30 features.

## 5 and 6. Comparison

Rows, labels and splits are identical, so these figures are directly comparable. They would not be
for real application data, which will have different companies and more blanks.

### Later years, 2022 to March 2025 (13,353 company-years, 114 bankruptcies)

Thresholds are each model's own, fixed at a 5% alert rate on 2015-2021.

| Model | PR-AUC | ROC-AUC | Brier | ECE | Recall | Precision | Alert rate | False-positive rate | Missed |
|---|---|---|---|---|---|---|---|---|---|
| **A. Full CatBoost (41)** | 0.065 | 0.881 | 0.00827 | 0.0022 | 0.53 | 0.053 | 8.4% | 8.1% | 54 |
| **B. App CatBoost (30)** | 0.054 | 0.866 | 0.00829 | 0.0020 | 0.41 | 0.047 | 7.5% | 7.2% | 67 |
| C. App Random Forest | 0.056 | 0.837 | 0.00831 | 0.0014 | 0.32 | 0.041 | 6.5% | 6.3% | 78 |
| C. App HistGradientBoosting | 0.051 | 0.866 | 0.00829 | 0.0044 | 0.54 | 0.042 | 10.8% | 10.4% | 53 |
| C. App Logistic Regression | 0.043 | 0.778 | 0.00834 | 0.0022 | 0.32 | 0.039 | 7.0% | 6.8% | 77 |
| Application risk score | 0.032 | 0.698 | 0.00842 | 0.0018 | 0.19 | 0.035 | 4.7% | 4.6% | 92 |
| Warning signs (3) | 0.023 | 0.755 | 0.00840 | 0.0030 | cannot alert 5% or fewer | | | | |
| Size only | 0.011 | 0.629 | 0.00847 | 0.0047 | 0.00 | 0.000 | 6.3% | 6.4% | 114 |
| Constant | | | 0.00846 | | | | | | |

The recall figures are at **different alert rates**. At the same workload (top 5% of each year): full
0.39 recall / 0.066 precision, app 0.34 / 0.058.

### Selection years, 2015-2021 (24,361 company-years, 168 bankruptcies)

| Model | PR-AUC | ROC-AUC | Brier | Recall | Precision | Alert rate | Missed |
|---|---|---|---|---|---|---|---|
| Full CatBoost | 0.084 | 0.875 | 0.00657 | 0.42 | 0.057 | 5.0% | 98 |
| App CatBoost | 0.059 | 0.861 | 0.00667 | 0.37 | 0.051 | 5.0% | 106 |
| App HistGradientBoosting | 0.052 | 0.815 | 0.00671 | 0.33 | 0.046 | 5.0% | 112 |
| App Random Forest | 0.048 | 0.845 | 0.00671 | 0.35 | 0.048 | 5.0% | 109 |
| App Logistic Regression | 0.034 | 0.766 | 0.00676 | 0.29 | 0.039 | 5.0% | 120 |

### Companies never seen in training (50,975 rows, 334 bankruptcies; not a forecast)

| Model | PR-AUC full | PR-AUC app | ROC-AUC app | App recall / precision, top 5% |
|---|---|---|---|---|
| CatBoost | 0.126 | 0.083 | 0.891 | 0.45 / 0.059 |
| HistGradientBoosting | 0.098 | 0.084 | 0.880 | 0.43 / 0.056 |
| Random Forest | 0.097 | 0.070 | 0.876 | 0.40 / 0.052 |
| Logistic Regression | 0.057 | 0.043 | 0.833 | 0.34 / 0.045 |
| Warning signs | | 0.014 | 0.726 | 0.14 / 0.018 |

## 7. How much is lost

App CatBoost against full CatBoost, paired intervals:

| Data | PR-AUC difference | 95% | Share kept |
|---|---|---|---|
| Selection years | −0.025 | −0.052 to −0.009 | 70% |
| Later years | −0.011 | −0.032 to +0.002 | 83% (loss not clearly different from zero) |
| Unseen companies | −0.043 | −0.063 to −0.023 | 66% |

- **Size may be much of the gap.** Adding size in US dollars (informational, not selectable) gave
  later PR-AUC 0.067 against 0.054; the difference, +0.013 (−0.001 to +0.039), is not conclusive.
- The app model's lead over the application's own risk score is **not** conclusive in the later years
  (+0.022, −0.007 to +0.058). That score was not designed for this and ran without net income and EBIT.
- App CatBoost is not clearly the best app model over time; Random Forest and HistGradientBoosting
  are close.

## Thresholds

Primary: probability **0.0278** (1%: 0.0717, 2%: 0.0493, 10%: 0.0161).

| Data | Alert rate | Recall | Precision | False-positive rate |
|---|---|---|---|---|
| 2015-2021, where set | 5.0% | 0.37 (0.30 to 0.44) | 0.051 | 4.8% |
| 2022 to March 2025 | 7.5% | 0.41 (0.32 to 0.51) | 0.047 | 7.2% |
| Saved model, April 2024 to March 2025 (25 bankruptcies) | 10.5% | 0.72 (18 of 25) | 0.051 | |
| Saved model, reserved cohort | 8.5% (281 reports) | unknown | unknown | unknown |

Alert rate is the share of all companies flagged; false-positive rate is the share of non-bankrupt
companies flagged. Recall of 0.60 needs a 14% alert rate in the later years, with precision 0.036.

## False positives and errors (later years, app CatBoost)

- 47 bankruptcies found, 67 missed, **948 false alerts**: about 20 false alerts per bankruptcy found.
- Missed companies mostly looked less distressed: 33% had two or more warning signs, against 72% of
  those found. Their petitions also came later (median 231 days against 172).
- False alerts: 58% had two or more signs; 6% did file later than a year.
- False-positive rate by signs: none 1%, one 6%, two 34%, three 28%.
- By size: USD 1-10m 15%, USD 10-100m 12%, above USD 1bn 2-4%. By year it rose from 5% (2022) to 10%
  (early 2025).
- Companies absent from training in each year: PR-AUC 0.051, recall 0.41 (27 bankruptcies).

Strongest inputs (SHAP): change in equity, free cash flow, asset growth, equity to assets, interest to
assets, liabilities to assets.

## Checks against the outcome rules

| Condition for outcome 1 | Result | |
|---|---|---|
| Beats every baseline in both periods | not against the risk score later | fail |
| Later recall at least 0.40 | 0.41 | pass, narrowly |
| Realised alert rate at most 8% | 7.5% | pass |
| Missing-value flags alone ROC-AUC below 0.60 | 0.68 (0.53 without `years_of_cash`) | fail |
| Companies apart above warning signs | 0.083 vs 0.014 | pass |
| At least 75% of full PR-AUC, later / unseen | 83% / 66% | fail |
| Beats warning signs and prevalence in both periods (outcome 2) | yes | pass |

Shuffled training labels gave PR-AUC 0.008, about the prevalence. The flags failure comes mostly from
`years_of_cash`, blank exactly when operating cash flow is positive; the rule still stands.

## Limitations

- No independent test; the same years have now served two experiments.
- 334 bankruptcies; subgroup and yearly figures are very uncertain.
- Trained on US SEC registrants. The application's default currency is INR and its users are likely
  small or private businesses: **nothing here shows the model works for them.**
- Annual figures only; monthly data cannot be scored.
- Behaviour when optional fields are left empty, as application users may, was **not tested**.
- Labels and source data carry the limits listed in
  [data corrections](../final-model/data-corrections.md).
- Not for companies with an earlier bankruptcy.

## Suitable for future integration?

**No, not on this evidence.** It could be reconsidered if all of these were met:

1. An independent test on the reserved cohort, not before 1 June 2027. For the app CatBoost, the same
   four pass criteria as in the [test plan](../final-model/future-test-plan.md) are fixed here, before
   outcomes are complete. Its predictions are saved
   (`future-cohort-predictions.csv`, SHA-256 `114b58e3…1942d2`). The existing plan and predictions are
   unchanged.
2. A way to supply annual statements, and evidence on how much users leave blank.
3. Evidence on companies like the application's users.
4. An accepted plan for the false alerts.

Storing retained earnings, or converting assets to US dollars, might recover part of the loss. Neither
is shown, and both need application changes that were not authorised.

## Files and reproduction

| What | Where |
|---|---|
| Four models (features, preprocessing, calibrator, thresholds) and metadata | `data/models/supervised/application-compatible-v1/` (`.joblib` not in Git) |
| Dataset, manifest, search, evaluation, predictions | `data/processed/supervised/application-compatible-v1/` (`.parquet` not in Git) |
| Feature code and model class | `app_model.py` |
| Pipeline, tests, reproduction | `build_app_dataset.py`, `run.py`, `test_app_compatible.py`, `reproduce.py` |

```
.venv\Scripts\python.exe -B docs\ml-engine\supervised-research\application-compatible\reproduce.py
```

It rebuilds the dataset and the four models in a temporary folder and compares them; it overwrites
nothing and does not repeat the search. It needs the `final-v1` data. Full numbers, calibration tables
and confusion matrices are in `evaluation-results.json` and `final-model-results.json`. Never load a
`.joblib` file from an untrusted source.
