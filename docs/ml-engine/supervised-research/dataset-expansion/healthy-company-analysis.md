# Healthy-company recognition

The target stays binary: a bankruptcy filing within a year. **No validated "healthy", "medium" or
"high risk" labels exist in any source examined**, so none are created.

## What the finished experiment showed (CatBoost, test years, 5% threshold)

| Group | Rows | Bankrupt | False-positive rate |
|---|---|---|---|
| No warning signs | 4,526 | 2 | 0% (both bankruptcies missed) |
| One sign | 2,856 | 12 | 4% |
| Two or more | 5,943 | 98 | 17% |
| Three signs | 883 | 29 | 37% |

Source: [results tables](../openfundex-experiment/results-tables.md). Overall precision was 0.049.

The false alerts are mostly **distressed companies that did not file**, not healthy ones. In the
audit 46% of non-bankrupt rows had a loss and 14% negative equity.

## Hard cases to measure separately

| Case | Definition (from raw values) | Why |
|---|---|---|
| Temporary loss | loss this year, profit in the previous two | not distress by itself |
| Persistent loss with cash | repeated loss, cash above a year of operating outflow | early-stage firms, common in drugs and software |
| Negative equity, profitable | negative equity with positive income and cash flow | buybacks and leverage |
| Liquidity shortfall, cash positive | current liabilities above current assets, positive operating cash flow | subscription and retail models |
| Distressed, not bankrupt | two or more signs, no filing for two years | the main false-alert pool |
| Other exit | stopped filing without a petition | outcome unknown: keep apart |

These are descriptive groups for reporting, not labels and not inputs.

## Ideas that need testing in a new protocol

- Two-year trend features (change in cash, equity, revenue) may separate temporary from persistent
  trouble. They need two consecutive annual statements and remove first-year rows.
- Years of cash left (cash / operating outflow).
- Industry-relative values, computed from training years only. Sector rates differ (oil and gas far
  above services).
- Report false-positive rate per sector and per hard case, with a fixed alert budget.

None of these is shown to help. More data of the same kind will not by itself cut false alerts: the
available sources add no new companies.
