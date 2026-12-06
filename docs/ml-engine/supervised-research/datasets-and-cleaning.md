# Supervised research: dataset inventory and cleaning

Date: 2026-12-04. Research only. Measurements come from
`python -m backend.external_data.supervised.audit_datasets`
([full output](../../../data/processed/supervised/research/dataset-audit.json)): read-only, aggregate counts only,
no raw values, no label inferred. All local file hashes match the [dataset register](../../DATASET_REGISTER.md)
or the pinned values in `datasets.py`. No data file was changed.

## Inventory

| | UCI Taiwanese | UCI Polish (5 files) | Kaggle Bankruptcy | Kaggle Financial Statements | Slovak SME | V4FinBench |
|---|---|---|---|---|---|---|
| Local path (under `data/raw/`) | `uci/data.csv` | `uci-polish/{1..5}year.arff` | `kaggle/bankruptcy/Bankruptcy.csv` | `kaggle/financial statements/Financial Statements.csv` | **none found** | excluded, not opened |
| Source | UCI 572 | UCI 365 | Kaggle `lupitaastari/bankruptcy` | Kaggle `rish59/...2009-2023` | - | - |
| Records | 6,819 | 43,405 (43,004 after de-duplication) | 5,000 | 161 (12 companies) | - | - |
| Features | 95 (94 used) | 64 | 64 + `ID` | 20 numeric + year, company, category | - | - |
| Target | `Bankrupt?` | `class` | **none** | **none** | - | - |
| Positive / negative | 220 / 6,599 | see below | - | - | - | - |
| Missing cells | 0% | 1.23% to 1.87% | 0% | 0.03% | - | - |
| Exact duplicate rows | 0 | 401 in all | 0 (14 repeated feature vectors) | 0 | - | - |
| Licence | CC BY 4.0 | CC BY 4.0; EMIS terms not established | "Unknown": do not redistribute | DbCL/ODbL shown; review pending | - | unresolved |
| Task and horizon | Bankruptcy; **no horizon documented** | Bankruptcy 1 to 5 years ahead | none possible | none possible | - | - |
| Earlier experiments | UCI benchmark, Phase C comparison, HGB artifact, [pipeline](../supervised-pipeline.md) | [30 configurations and a leakage diagnostic](../uci-polish-audit.md) | anomaly research | anomaly and risk-mapping research | none | data preparation only |
| Used for supervised training | Yes | Yes, research only | **No** | **No** | **No** | **No** |

### Polish horizon files (after removing exact duplicates)

| File | Years ahead | Rows in file | Duplicates removed | Bankrupt / other | Rate | Rows with a missing value | Missing among the 25 application ratios |
|---|---|---|---|---|---|---|---|
| `5year` | 1 | 5,910 | 60 | 408 / 5,442 | 6.97% | 2,855 | 414 |
| `4year` | 2 | 9,792 | 82 | 513 / 9,197 | 5.28% | 4,990 | 823 |
| `3year` | 3 | 10,503 | 87 | 493 / 9,923 | 4.73% | 5,581 | 1,394 |
| `2year` | 4 | 10,173 | 90 | 398 / 9,685 | 3.95% | 6,047 | 3,342 |
| `1year` | 5 | 7,027 | 82 | 271 / 6,674 | 3.90% | 3,794 | 1,737 |

### Feature definitions

| Dataset | What is held |
|---|---|
| UCI Taiwanese | Column names only (`feature_names` in the audit output). Formulas, units and the rescaling are undocumented |
| UCI Polish | `Attr1`-`Attr64`. The files carry no definitions; they are on the UCI page. Those used for compatibility are listed in [application compatibility](application-compatibility.md) |
| Kaggle Bankruptcy | `Attr1`-`Attr64`; meanings not recorded |
| Financial Statements | Column names; units not uniform (market capitalisation in USD billions) |

### Label definitions

| Dataset | Status |
|---|---|
| UCI Taiwanese | 0/1 flag. The exchange rule behind it is not recorded in this project; no observation date or horizon per row |
| UCI Polish | 0/1 bankruptcy status after the file's forecasting period. The exact legal criterion and observation dates are not in the files |

## Cleaning, per dataset

"Cleaning" here means checks plus the minimum changes applied in memory. Source files are never rewritten. No
outlier was removed, no class was resampled and no value was imputed before splitting.

### UCI Taiwanese

| Check | Result | Action |
|---|---|---|
| Integrity | SHA-256 matches | - |
| Exact duplicates, conflicting labels | none | none |
| Near-copies (rows sharing 10 or more uncommon identical values) | 0 rows linked | none; this cannot rule out repeated rows of one company |
| Missing, infinite | none | no imputation needed |
| Constant columns | `Net Income Flag` | dropped (94 features) |
| Outliers (over 10 IQR from the median) | 1.31% of cells, 57% of rows have at least one; 24 columns exceed 1e6 in size | kept; they look like undocumented scaling but that is not established |
| Single-feature ROC-AUC | highest 0.889 (`Persistent EPS in the Last Four Seasons`), then profitability ratios near 0.88 | no single column reproduces the label; see leakage report |
| Horizon consistency | cannot be checked | stated as a limitation |

### UCI Polish

| Check | Result | Action |
|---|---|---|
| Integrity | all five SHA-256 match | - |
| Exact duplicates | 60 to 90 per file | removed before any split, judged on all 64 ratios |
| Conflicting labels among identical feature vectors | none | none |
| Identical vectors across files | none | horizons are never pooled |
| Near-copies | 136 to 228 rows linked per file | kept; the earlier diagnostic found keeping them in one fold does not explain the score |
| Missing | `Attr37` over 10% in every file, `Attr21` in two | native handling (HGB, LightGBM); median imputer fitted on training folds (Random Forest, Logistic Regression) |
| **Suspicious missingness** | `Attr27` missing 25 to 41 points more often for bankrupt rows, `Attr21` 7 to 24 | **not corrected**; reported as leakage, and the scores are not accepted |
| Outliers | 1.3% to 2.0% of cells; values up to about 3e7 | kept; Logistic Regression is affected |
| Internal consistency | several ratio identities hold almost everywhere, two "sales" definitions disagree, `Attr52` is not in days | recorded for compatibility |
| Filtering before publication | file headers show rows missing `Attr20` were removed | cannot be reversed; limitation |

### Kaggle Bankruptcy

Hash, shape and quality checks only: no missing or infinite values, no constant columns, 14 repeated feature vectors,
74 rows linked as near-copies. No row matches any Polish row when all 64 values are compared to four significant
figures (counts only; no label was read across). That does not establish where the file came from or that it is
independent of the Polish data. **No target, so no supervised cleaning or training.**

### Kaggle Financial Statements

Hash, shape and quality checks only: one missing value, no duplicates, 12 companies over 2009-2023. **No target, and
12 companies, so no supervised cleaning or training.** No label was invented from losses, ratios or prices.

### Slovak SME

No file under `data/raw/` and no entry in the dataset register. Nothing was processed.
