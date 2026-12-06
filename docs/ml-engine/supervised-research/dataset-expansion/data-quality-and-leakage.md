# Data quality and leakage

## Label problems that remain

| Problem | Evidence |
|---|---|
| Publisher labels in OpenFundex are unreliable | our review: 37 of 368 not confirmed, plus 3 errors found now (40, 10.9%), plus 4 foreign-law cases |
| Our own review was imperfect | 3 of 331 "confirmed" were subsidiary or affiliate filings; they had passed as confirmed |
| Missed bankruptcies | 69 event companies in OpenFundex without a date; 6 "negative" rows with an event within a year |
| All three lists rely on 8-K Item 1.03 | petitions reported otherwise, or after a company stopped filing, can be missed by all. Zane reports two such misses found later |
| No court-docket check | by anyone |
| Negative does not mean healthy | and OpenFundex negatives include companies that stopped filing (6.7% in the audit) |
| Definition | US Bankruptcy Code only, or any insolvency law? Four companies depend on this |

**Unknown stays unknown:** a company with no confirmed event and a doubtful flag (143 companies here)
is excluded, not treated as negative. Rows without an observable year after filing are excluded.

## Leakage controls

Never model inputs: bankruptcy dates and chapter, `is_bankrupt`, any event ID, all `target_*`
columns, `ticker` or its absence, company and filing identifiers, dates and timestamps, split labels,
`first_seen_in_test`, `in_final_refit`, quality flags, source file names, composite scores, and the
company snapshot table of the new dataset.

| Risk | Source | Control |
|---|---|---|
| Company-level "ever failed" label | sowide | rejected |
| Filings made after the petition | OpenFundex | stop at the first known petition |
| Present-day ticker, name, SIC | OpenFundex, Zane snapshot | ticker excluded; SIC use must be noted as current |
| Missingness carrying the label | UCI Polish; ticker | test flags-only score each experiment |
| Restated or amended values | all XBRL builds | take the first filing; not verified for OpenFundex |
| Repeated rows per company | Zane monthly (up to 12 positives per company) | count companies; do not append monthly rows to annual data |
| Outcome windows crossing splits | OpenFundex published splits | gaps of more than a year |
| Duplicates between sources | OpenFundex and Zane | same companies: **never concatenate** |
| Survivorship | XBRL-only panels | stated; cannot be fixed |

## Quality notes

- New dataset: ratios are raw with extreme values; coverage uneven (251 companies in 2010, over 2,000
  from 2022); its early years hold few bankruptcies (stated).
- OpenFundex: unchanged from the [deeper audit](../deeper-audit/README.md) (balance sheets off in 13%
  of rows, unusable stored ratios, `total_debt` mislabelled).
- Synthetic data: none used, none proposed beyond optional robustness probes that never enter
  training or evaluation.
