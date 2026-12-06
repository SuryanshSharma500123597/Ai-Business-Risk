# Supervised ML integration: feasibility review

2026-12-06. **Review only.** Nothing was trained, integrated, deployed or exposed. No outcome was joined to
the reserved cohort. Figures are those recorded by the earlier research, not re-run here, except where
stated.

## Recommendation: do not integrate

Integration is **not justified** today. The conclusion of the
[final ML completion](final-ml-completion/integration-decision.md) still holds, and nothing found since
changes it. Defer the integration request; revisit after the independent test (not before June 2027) and
only if the other blockers are also removed.

| Requirement | State |
|---|---|
| Independent test passed | **Not met:** none exists yet |
| A model passed its own pre-fixed rules | **Not met:** full model "research-only"; application-compatible model "some signal, not reliable enough" |
| The application can supply the inputs | **Partly:** annual periods through the API only; the manual form is monthly; no filing date |
| Evidence for this application's users | **Not met:** US public non-financial companies only; nothing for Indian, European or private businesses |

## Models that exist

| Model family | Data | Verdict recorded |
|---|---|---|
| CatBoost, Random Forest, HistGradientBoosting, Logistic Regression (full, 41 features) | US filings (`final-v1`) | Research-only; needs retained earnings and other fields the application does not store |
| The same four, application-compatible | US filings (`application-compatible-v1`) | Not reliable enough; CatBoost registered for the 2027 test |
| HGB, CatBoost, LightGBM | UCI Taiwanese | 94 undocumented columns, no mapping to application fields |
| HGB, CatBoost, LightGBM | UCI Polish | Closed: missing values carry the label. **Must not be integrated** |
| Any model | Kaggle sets | No usable labelled model |

## Dataset and label suitability

- Question answered: will a US company file, or have filed against it, a Chapter 7 or 11 petition within
  365 days after filing its annual report? That is bankruptcy filing under US law, not "financial
  distress", and not the application's risk score.
- 50,975 company-years (filings 2010 to March 2025), 8,588 companies, **334 positives**.
- Labels: most positives rest on one AI reading or an automated text screen, with no court dockets and no
  second reviewer. A negative means "no qualifying petition found". Petitions after deregistration are
  invisible.
- Source: a third-party extraction of SEC data; one serious defect (fourth-quarter income in annual rows)
  was found by sampling and net and operating income were removed.
- Population mismatch: the application records INR, USD or EUR and three sectors, with no filing date.

## Licensing and redistribution

| Source | Terms as recorded | Position |
|---|---|---|
| OpenFundex (main statements) | CC BY 4.0 per its card, **not independently verified** | Do not redistribute data or a model built on it until confirmed |
| US Bankruptcy Dataset (label cross-check) | CC0 for data | Usable |
| SEC EDGAR | Public; cite sec.gov; automated access limit | Usable |
| UCI Taiwanese, Polish | CC BY 4.0; Polish underlying EMIS terms not established | Research only, attribution |
| Kaggle Bankruptcy | "Unknown" | No permission to reuse or redistribute |
| Kaggle Financial Statements | DbCL/ODbL shown; review pending | Not cleared |
| V4FinBench | Unresolved | Excluded |
| sowide | Rejected (labels contradict documentation) | Not used |

Not established: whether a trained model file may be distributed under these terms. See also the open
repository clean-up items in the [dataset register](../DATASET_REGISTER.md). This is not legal advice.

## Leakage

| Risk | Finding |
|---|---|
| Training on outcomes not yet known | Enforced and tested |
| Previous-year statement published after the current one | Enforced and tested |
| Shuffled labels | Pass (PR-AUC at prevalence) |
| Missing-value flags alone | **Fail:** ROC-AUC 0.687 against a fixed limit of 0.60. Largely the `years_of_cash` flag, which carries the sign of cash flow (0.582 without it) |
| UCI Polish | **Severe:** missingness predicts the label. Closed |
| UCI Taiwanese | Cannot be checked: no dates or company identifiers |
| Reserved cohort | Not entirely unseen: some 2025–2026 petitions were read while reconciling labels; no outcome joined to predictions |

## Class imbalance

Positives are 0.66% of company-years (0.85% in the later period). Accuracy and ROC-AUC flatter the models.
A random ordering has PR-AUC about 0.0085. At the working threshold about **19 of 20 alerts are wrong**,
and with 334 events subgroup and yearly figures are very uncertain.

## Validation methodology

| Kind | Data | Supports |
|---|---|---|
| Forward-in-time development | 2015–2021 | Choosing models and thresholds; optimistic |
| Later temporal blocks | 2022 to March 2025 | Description only; **already examined** |
| Company-separated folds | All years | Unseen companies; ignores time |
| **Independent test** | 3,317 reports filed April 2025 to March 2026 | **Pending** until June 2027 |

The method is sound as research. It has no independent evidence yet. The alert rate also drifts upward
(5.0% where the threshold was set, 8.4% to 11.1% later).

## Baselines

Prevalence, company size, a four-sign warning count, and the application's risk score. The risk score is
not a bankruptcy predictor and was run without net and operating income, so beating it says little. The
warning count and Logistic Regression are the meaningful simple comparisons. For which engine version the
score baseline must use, see the [Stage 4 audit](../audits/STAGE4_GATE_AUDIT.md), follow-up point 3.

## Metrics and what they showed (later period, previously examined)

| | App CatBoost | Application risk score | Warning count |
|---|---|---|---|
| PR-AUC | 0.054 | 0.032 | 0.023 |
| Recall | 0.41 | 0.19 | cannot alert 5% |
| Precision | 0.047 | 0.035 | |
| Brier (a constant scores 0.00846) | 0.00829 | 0.00842 | 0.00839 |

Required for any future claim: PR-AUC with company-level bootstrap intervals, recall and precision at a
fixed alert rate, false-positive rate, Brier against a constant, calibration, and at least 20 events.
Probabilities are barely better than a constant and must not be shown as bankruptcy probabilities.

## Operational blockers

- Fragile to missing inputs: removing 20% at random loses 48% of the application model's alerts, and an
  emptier statement makes it quieter, which reads as reassurance. No input guard exists.
- Retained earnings, which drive the strongest inputs, are not stored.
- No monitoring, feature switch or load-failure handling has been built.
- Model files and prepared data are not in Git. **If lost, the 2027 test cannot run.**

## What can usefully be done before June 2027 (each needs approval)

1. Back up `data/models/supervised/` and `data/processed/supervised/`.
2. Write an addendum pinning the engine version of the score baseline, before any outcome is collected.
3. Confirm the OpenFundex licence.

No further model development is proposed.

## Backup (2026-12-06)

Item 1 above was done: a private copy of the research datasets, model files, research code and the 1.2.0
engine is on the other physical disk, outside Git, verified by SHA-256 (`scripts/backup_research.py`).
V4FinBench and `.env` are excluded. It must not be shared: see the licensing section.
