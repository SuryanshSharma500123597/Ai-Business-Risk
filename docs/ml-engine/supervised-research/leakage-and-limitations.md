# Supervised research: leakage, validation concerns and limitations

Date: 2026-12-05. Research only. Figures are in [results tables](results-tables.md) and
[analysis tables](analysis-tables.md).

## UCI Polish: scores are not accepted

**Missing values carry the label.** Share of rows with the value missing, bankrupt against other:

| File | `Attr27` | `Attr21` |
|---|---|---|
| `5year` | 30% against 5% | 24% against 0% |
| `4year` | 30% against 5% | 22% against 1% |
| `3year` | 34% against 6% | 28% against 7% |
| `2year` | 38% against 6% | 38% against 31% |
| `1year` | 44% against 3% | 40% against 23% |

`Attr27` has a second asymmetry: about 7% of non-bankrupt rows are exactly zero and no bankrupt row is.

**What that does to the scores** (mean AP, one 5-fold run, CatBoost):

| File | All 64 | Without `Attr27`, `Attr21` | Missing flags only | No-skill (bankruptcy rate) |
|---|---|---|---|---|
| `5year` | 0.811 | 0.572 | 0.459 | 0.070 |
| `4year` | 0.748 | 0.428 | 0.374 | 0.053 |
| `3year` | 0.699 | 0.412 | 0.228 | 0.047 |
| `2year` | 0.709 | 0.361 | 0.224 | 0.039 |
| `1year` | 0.802 | 0.403 | 0.465 | 0.039 |

- Knowing only which values are missing scores far above no-skill, and in `1year` above the model that
  is denied the two columns.
- `Attr27` is the largest permutation importance for the tree models on every 64-ratio file.
- HGB, LightGBM and CatBoost all handle missing values natively, so all three can use this. A better
  AP from one of them may be better use of the artifact, and cannot be read as a better model.
- Removing the two columns does not make the rest clean: other missingness remains in the data.

**The 25-ratio sets are affected too.** `Attr21` is among them. Removing it lowers CatBoost from 0.591
to 0.450 (`5year`) and from 0.462 to 0.339 (`4year`), and by 0.02 or less on the other three files.
Missing flags alone still score above no-skill on all five (0.30, 0.23, 0.09, 0.06, 0.06).

`Attr46` (quick assets to short-term liabilities) is often the largest importance in the 25-ratio
models. Its missing and zero rates are nearly equal between classes, so it does not show the pattern
above; its values were not otherwise checked.

## UCI Taiwanese

- No missing values, duplicates, conflicting labels or near-copies were found, and no single column
  reproduces the label (highest single-column ROC-AUC 0.889).
- **No observation date or forecast horizon per row.** Whether a column was measured after the outcome
  was already visible cannot be checked, and no time-ordered validation is possible.
- No company identifier: repeated years of one company across folds cannot be ruled out.
- Formulas, units and the rescaling of the 94 columns are undocumented.
- 220 positives. AP intervals are about 0.15 wide, so the models are hard to separate.

## Validation of this program

- Default parameters, no tuning. Thresholds and calibrators were chosen inside training folds.
- Repeated 5x5 cross-validation on one dataset is not an external test. No dataset here has one.
- Paired p-values use the Nadeau-Bengio correction and are **not adjusted for the number of
  comparisons**.
- The analysis tables come from one 5-fold run, and their operating points are read from the scored
  predictions. They describe threshold behaviour; they are not performance estimates.
- Permutation importance splits or hides credit between correlated columns and says nothing about
  cause.
- LightGBM ran in Python 3.10 with scikit-learn 1.7.2, the rest in the project environment (3.12,
  1.9.1). Outer folds were verified identical. The HGB control moved by up to 0.013 AP between the two,
  which is larger than most LightGBM-minus-HGB differences.
- Fit times were measured with different parallelism and are indicative only.
- GPU: no study result was trained on it ([hardware comparison](hardware-comparison.md)).

## What none of this shows

- That any model predicts failure for the application's users, sectors, currencies or period.
- That predicted probabilities are real-world failure probabilities: they reflect each file's
  bankruptcy rate and sampling.
- Production readiness.
