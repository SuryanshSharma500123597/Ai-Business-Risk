# Final ML completion

2026-12-06. Status:

## **COMPLETED — RESEARCH ONLY; INTEGRATION NOT JUSTIFIED**

The planned ML development is finished. No supervised model was integrated. One thing remains: the
independent test, not before June 2027.

## Answers

1. **Generalization tests:** missing inputs (deliberate and natural), currency and units, monthly and
   quarterly input, company size, industry, year, completeness, history, year-end, and training with a
   population left out.
2. **Currency normalization:** adding size in US dollars helped on 2015-2021 and on unseen companies
   (PR-AUC 0.083 to 0.120). Later years improved 0.054 to 0.067, but the interval reaches −0.001, so
   under the rule fixed beforehand it is **not established** and was not adopted.
3. **Missing inputs:** fragile. Only inventory and payables can be omitted harmlessly. Removing 20% of
   inputs at random loses 48% of alerts.
4. **Monthly and annual:** annual yes (API only); monthly not reliably. Aggregation can be done
   without leakage but cannot be validated.
5. **Populations:** only US public non-financial companies with annual statements, as research;
   weakest under USD 10m in assets. Nothing for Indian, European or private businesses.
6. **Candidate:** none for the application. Application CatBoost and full CatBoost stay registered for
   the 2027 test.
7. **Controlled integration:** no.
8. **Application code changed:** none.
9. **Safeguards:** research models are not imported by the app; hashes and fingerprints; guarded future
   test. Monitoring is designed, not built.
10. **Tests:** backend 2,033 passed, 2 skipped; frontend 142 passed; research tests 8, 6 and 13 passed.
11. **Where:** below.
12. **Complete:** development yes; validation no.
13. **Pending:** the independent test.

## Documents

| Document | Content |
|---|---|
| [Audit rules](audit-protocol.md) | fixed before running |
| [Generalization audit](generalization-audit.md) | summary of findings and field needs |
| [Missing inputs](missing-input-robustness.md) | |
| [Currency](currency-normalization.md) | |
| [Periods](period-compatibility.md) | |
| [Industry and company](industry-and-company-generalization.md) | |
| [Future validation status](future-validation-status.md) | pending; how to run in 2027 |
| [Model selection](final-model-selection.md) | comparison and false-alert cost |
| [Integration decision](integration-decision.md) | |
| [Monitoring and maintenance](monitoring-and-maintenance.md) | |
| [Test results](test-results.md) | |

## Code, data and models

| What | Where |
|---|---|
| Audit, helpers, tests | `audit.py`, `inputs.py`, `test_final_completion.py` (this folder) |
| Future evaluation and fingerprints | `evaluate_future.py`, `preregistration.json` |
| Exchange rates | `fx-month-end.csv`, `fx_month_end.py` |
| Audit results | `data/processed/supervised/final-completion-v1/audit-results.json` |
| Full-feature experiment | [report](../supervised-research/final-model/README.md); `data/models/supervised/final-v1/` |
| App-compatible experiment | [report](../supervised-research/application-compatible/README.md); `data/models/supervised/application-compatible-v1/` |

No new model was saved.

## Keep safe until 2027

Model files and `.parquet` data are **not in Git**, and nothing from this work is committed. The test
needs the `data/models/supervised/` and `data/processed/supervised/` folders as they are. Back up the
project folder. Re-running everything from scratch also needs `data/raw/openfundex` and
`dataset-expansion/candidate-data/`.
