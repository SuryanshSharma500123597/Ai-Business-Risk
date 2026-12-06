# UCI Polish Companies Bankruptcy: acquisition and audit

Date: 2026-12-04. Downloaded with the owner's approval. **Research only.**

**Status: closed (owner's decision, 2026-12-04).** Kept as a research comparison. No Polish model is integrated into
the application; the [diagnostic](#why-the-64-ratio-hgb-is-so-far-ahead-diagnostic-2026-12-04) gives the reason.

## Acquisition

| Item | Value |
|---|---|
| Source | [UCI dataset 365](https://archive.ics.uci.edu/dataset/365/polish+companies+bankruptcy+data), DOI 10.24432/C5F600 |
| Licence shown | CC BY 4.0 (read 2026-12-04). Credit: Tomczak, S. (2016), Polish Companies Bankruptcy, UCI Machine Learning Repository |
| Underlying source | EMIS, according to the page. EMIS terms are **not** established |
| Local folder | `data/raw/uci-polish/` (Git-ignored; do not redistribute) |
| Zip | 8,834,471 bytes, SHA-256 `17377929aa0b204bbf957e56462cf827c19fe4e2ce89f27dfbc77f9ea2bb16c9` |

| File | Horizon | Rows x columns | Bankrupt | Duplicate rows | Missing cells | SHA-256 |
|---|---|---|---|---|---|---|
| `1year.arff` | 5 years | 7,027 x 65 | 271 (3.86%) | 82 | 1.30% | `978ce71a4809e964dda43d46a368c27a1a36df1e0b6345f215473ec9c3b12add` |
| `2year.arff` | 4 years | 10,173 x 65 | 400 (3.93%) | 90 | 1.87% | `ec67460055735857b84a73d961193e2b7313147c1b93d900f08400e4071bdb7c` |
| `3year.arff` | 3 years | 10,503 x 65 | 495 (4.71%) | 87 | 1.47% | `662617d2f90bfd17223595e50a0ac7007f9ee7915cfb519dee0422b31dd13ebc` |
| `4year.arff` | 2 years | 9,792 x 65 | 515 (5.26%) | 82 | 1.40% | `ae11434f0823d6208142ac5a4e83b4f3d7bcf4e827b330a798fdd6590bd9f5cb` |
| `5year.arff` | 1 year | 5,910 x 65 | 410 (6.94%) | 60 | 1.23% | `cb3f6f250ac46bd8d18e9a222f489fe8ee3e396fcec18959f5a0ef8e8169b2fc` |

64 numeric ratios plus `class`. Duplicate rows never carry conflicting labels, and no feature vector appears in two
files. No infinite values or constant columns. `Attr37` is missing in 39-45% of rows; `Attr21` in 23% and 31% of
the first two files.

## Findings that affect modelling

- **No company identifier and no date.** Company-grouped and out-of-time validation are impossible.
- **Duplicates must be removed before splitting**, or copies can fall in both training and test.
- The file headers say rows missing `Attr20` were removed before publication, so the sample is filtered.
- **"Gross profit" is not revenue minus cost of goods.** `Attr18` (gross profit / total assets) equals `Attr7`
  (EBIT / total assets) within 1% on every comparable row, and `Attr56` rarely equals `Attr19`.
- `Attr48`, labelled EBITDA, is below operating profit (`Attr22`) in 94% of rows, consistent with the page's
  formula that subtracts depreciation.
- "Total sales" (`Attr36`) differs from "sales" (`Attr9`) in 37% of rows.
- Ratios have extreme values (up to about 3e7 in absolute size).

## What the application could compute

Compared by definition with `PeriodFinancials`; not yet tested on application data.

| Group | Attributes |
|---|---|
| **Computable (25)** | 1, 2, 3, 4, 7, 8, 9, 10, 17, 20, 21 (needs the previous year), 23, 32, 40, 44, 46, 47, 50, 51, 52, 56, 60, 61, 62, 63 |
| Needs a field the application lacks (8) | 5, 6, 25, 28, 38, 53, 54, 64 |
| Currency-dependent, leave out (2) | 29, 55 |
| Definition to confirm first (29) | the rest: "gross profit", "profit on operating activities", "profit on sales", "operating expenses", "total sales", non-current liabilities |

Application `revenue`, `cogs`, `ebit`, `current_liabilities` and `equity` stand for "sales", "cost of products
sold", "EBIT", "short-term liabilities" and "equity". Those correspondences are assumptions about Polish reporting
terms. Inputs must be annual.

## Model comparison (2026-12-04)

`python -m backend.external_data.supervised.run uci_polish_5year[_app25] --models HGB_default
RandomForest_balanced_subsample LogisticRegression_balanced`, for each of the five files. Exact duplicates removed
first (on all 64 ratios, so both feature sets use the same rows and folds). Repeated stratified 5x5
cross-validation; threshold chosen inside training folds; default settings, no tuning. Raw probabilities.

Average precision (no-skill value = bankruptcy rate):

| File | Ahead | Rows / bankrupt | No skill | HGB 64 | HGB 25 | RF 64 | RF 25 | LogReg 64 | LogReg 25 |
|---|---|---|---|---|---|---|---|---|---|
| `5year` | 1 year | 5,850 / 408 | 0.070 | 0.806 | 0.556 | 0.509 | 0.408 | 0.331 | 0.300 |
| `4year` | 2 years | 9,710 / 513 | 0.053 | 0.731 | 0.422 | 0.383 | 0.226 | 0.151 | 0.128 |
| `3year` | 3 years | 10,416 / 493 | 0.047 | 0.675 | 0.284 | 0.388 | 0.177 | 0.113 | 0.095 |
| `2year` | 4 years | 10,083 / 398 | 0.040 | 0.696 | 0.266 | 0.394 | 0.169 | 0.092 | 0.070 |
| `1year` | 5 years | 6,945 / 271 | 0.039 | 0.782 | 0.210 | 0.526 | 0.146 | 0.124 | 0.106 |

HGB, the best model in every case:

| File | Features | ROC-AUC | Precision | Recall | F1 | False-positive rate |
|---|---|---|---|---|---|---|
| `5year` | 64 | 0.959 | 0.786 | 0.667 | 0.719 | 0.014 |
| `5year` | 25 | 0.868 | 0.521 | 0.495 | 0.502 | 0.036 |
| `4year` | 64 | 0.944 | 0.734 | 0.611 | 0.664 | 0.013 |
| `4year` | 25 | 0.829 | 0.449 | 0.396 | 0.417 | 0.028 |
| `3year` | 64 | 0.935 | 0.695 | 0.557 | 0.615 | 0.013 |
| `3year` | 25 | 0.789 | 0.306 | 0.348 | 0.320 | 0.041 |
| `2year` | 64 | 0.932 | 0.806 | 0.574 | 0.667 | 0.006 |
| `2year` | 25 | 0.768 | 0.318 | 0.288 | 0.300 | 0.026 |
| `1year` | 64 | 0.957 | 0.843 | 0.653 | 0.734 | 0.005 |
| `1year` | 25 | 0.734 | 0.260 | 0.256 | 0.245 | 0.033 |

The 64-ratio set beats the 25-ratio set for HGB in 25 of 25 folds at every horizon (corrected p below 1e-12; tests
are not corrected for multiplicity). Logistic Regression is poor, and was not given any treatment of the extreme
values. Full results, including calibrated variants and timing: `data/processed/supervised/uci-polish-*/`.

## Why the 64-ratio HGB is so far ahead (diagnostic, 2026-12-04)

`python -m backend.external_data.supervised.diagnose_polish` (full output:
`data/processed/supervised/uci-polish-diagnostic.json`). HGB default, mean average precision over one stratified
5-fold run, so values differ slightly from the 5x5 table above. No tuning, nothing saved as a model. The extra
variants were chosen after seeing the first results: this is exploratory, not a confirmatory test.

| Variant (file, years ahead) | `5year`, 1 | `4year`, 2 | `3year`, 3 | `2year`, 4 | `1year`, 5 |
|---|---|---|---|---|---|
| All 64 ratios | .803 | .732 | .679 | .698 | .787 |
| Only "is this value missing" flags | .459 | .380 | .230 | .224 | .474 |
| Missing flags of `Attr27` and `Attr21` only | .384 | .282 | .149 | .162 | .251 |
| Without `Attr27` | .666 | .520 | .357 | .355 | .394 |
| Without `Attr27` and `Attr21` | .569 | .381 | .362 | .348 | .386 |
| The 25 application ratios | .549 | .433 | .280 | .256 | .219 |
| The 25 without `Attr21` (24) | .414 | .298 | .282 | .255 | .194 |
| The other 39 ratios | .689 | .562 | .568 | .618 | .729 |
| Values rounded to 2 significant figures | .803 | .738 | .675 | .693 | .777 |
| Near-copy rows kept in the same fold | .804 | .740 | .683 | .711 | .785 |
| Median-imputed | .781 | .691 | .644 | .679 | .744 |

- **Missing values carry much of the signal.** Which values are missing, without any value, scores far above the
  no-skill rate (.04-.07). `Attr27` (operating profit / financial expenses) is missing far more often for bankrupt
  companies (25 to 41 percentage points) and is the most important feature in all five files. `Attr21` (sales
  growth) behaves the same way in a weaker form (7 to 24 points).
- Removing the `Attr27` column lowers AP by .14 to .39. This removes its values as well as its missingness.
- **Rounding and near-copy rows do not explain the score.** Near-copies were detected only by shared identical
  values (136-228 rows linked); without company identifiers, other rows from one company cannot be ruled out.
- Median imputation barely lowers the score, but it does not remove the signal: the model can split on the median.
- **Complete rows only:** AP is .465, .298, .410, .353, .099 (64 ratios) and .290, .181, .256, .143, .077 (25). The
  bankruptcy rate also falls (3.4% to 1.0%) and few bankrupt rows remain (30-119), so these are not directly
  comparable with the figures above.
- **The 25-ratio model is affected too.** It includes `Attr21`, which the application cannot compute without a
  previous year; a missing value could then be read as a sign of bankruptcy. Without `Attr21`, AP is .414 at one
  year and .19 to .30 further ahead.

**Not established:** why the values are missing (a zero or absent denominator in `Attr27` is only a hypothesis), and
whether the pattern reflects the companies or how the file was assembled. **Do not quote the 64-ratio figures as the
ability to predict bankruptcy from financial values, and do not integrate a Polish model on this evidence.**
