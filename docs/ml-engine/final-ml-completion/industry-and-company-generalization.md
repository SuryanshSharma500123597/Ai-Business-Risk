# Industry and company generalization

Application CatBoost, predictions made from earlier data only. "Pooled" is 2015 to March 2025 (282
bankruptcies; includes the years used to choose the model). "Later" is 2022 to March 2025 (114). Both
were examined before. A group is assessed only with at least 20 bankruptcies. Full tables, including
the full-feature model, are in `audit-results.json`.

ROC-AUC: chance a bankrupt company ranks above another. Lift: PR-AUC divided by the group's rate.

## Size (total assets, USD), pooled

| Group | Rows | Bankruptcies | ROC-AUC (95%) | Lift | Recall | Precision | False-positive rate |
|---|---|---|---|---|---|---|---|
| under 10m | 4,771 | 22 | **0.68** (0.58-0.77) | **1.8** | 0.14 | **0.7%** | 9.5% |
| 10-100m | 6,545 | 65 | 0.80 (0.75-0.84) | 3.8 | 0.37 | 3.9% | 9.1% |
| 100m-1bn | 10,979 | 103 | 0.89 (0.86-0.91) | 8.9 | 0.43 | 6.6% | 5.7% |
| 1-10bn | 11,136 | 81 | 0.92 (0.89-0.94) | 12.7 | 0.42 | 8.7% | 3.2% |
| 10bn and over | 4,283 | 11 | not assessed | | | | |

**The model is weakest for the smallest companies**, the group closest to a typical small business.

## Industry, pooled

| Group | Bankruptcies | ROC-AUC (95%) | Lift | Recall | Precision |
|---|---|---|---|---|---|
| manufacturing | 117 | 0.88 (0.85-0.90) | 7.0 | 0.43 | 4.0% |
| mining, oil and gas | 72 | 0.83 (0.78-0.87) | 5.3 | 0.43 | 13.7% |
| services | 38 | 0.82 (0.76-0.87) | 9.2 | 0.21 | 3.6% |
| retail | 25 | 0.85 (0.78-0.90) | 6.1 | 0.36 | 4.7% |
| transport and utilities | 20 | 0.85 (0.75-0.92) | 8.3 | 0.40 | 3.5% |
| agriculture, construction, wholesale | 1, 2, 7 | not assessed | | | |

Performance is concentrated: oil and gas (SIC 13) and chemicals including drugs (SIC 28) give 45% of
all bankruptcies found. Oil and gas precision reflects a high base rate in particular years.

## Year, completeness, history, year-end

- **Year:** ROC-AUC 0.85 to 0.88 wherever assessable, but lift ranges from 4.2 (2023) to 13.6 (2022).
  The later alert rate rose from 5.3% (2022) to 10.0% (early 2025) at a fixed threshold.
- **Completeness:** with 9 or fewer of 14 inputs, pooled recall is 0.12; with 12 or 13, 0.52.
- **No previous year:** ROC-AUC 0.76 against 0.88.
- **Year-end other than December:** recall 0.23 against 0.41 (35 bankruptcies; an observation only).

## Stress tests: a population left out of training (later years)

| Trained without | Tested on | PR-AUC, left out → included | Difference, 95% |
|---|---|---|---|
| manufacturing | manufacturing (65 bankruptcies) | 0.049 vs 0.056 | −0.007 (−0.026 to 0.009) |
| services | services (24) | 0.137 vs 0.110 | +0.027 (−0.051 to 0.075) |
| companies under USD 100m | companies under 100m (43) | **0.024 vs 0.039** | **−0.015 (−0.035 to −0.004)** |

An unseen industry did not clearly matter. **A model that learned from larger companies loses about
40% of its precision-recall performance on smaller ones.**

## Which populations can it reasonably cover?

| Population | Evidence |
|---|---|
| US SEC-registered, non-financial, annual statements, assets USD 10m to 10bn, in the five assessed industries | ranking better than chance, previously examined data; most alerts still wrong |
| Assets under USD 10m | weak |
| Assets over USD 10bn; agriculture, construction, wholesale | too few bankruptcies to say |
| Financial companies | excluded |
| Companies with an earlier bankruptcy | excluded |
| **Indian, European, private or unlisted businesses** | **none. US public-company results do not carry over** |

India's insolvency law, reporting rules, company mix and rupee-sized accounts differ, and the
application's sector list does not match the training industries closely. No dataset for these
populations was searched for in this milestone.
