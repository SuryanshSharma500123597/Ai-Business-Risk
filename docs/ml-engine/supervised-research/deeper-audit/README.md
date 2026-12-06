# OpenFundex: deeper audit

Date: 2026-12-05. Research only. **No model was trained or evaluated. Integration is not approved.**

## Verdict

**Suitable for a future controlled training experiment, as research only, under the conditions below.**
It is not suitable for integration, and it supports no claim about private companies or non-US users.
The experiment itself needs separate approval.

Conditions:

1. Use the point-in-time subset defined here, never the published splits or labels as they are.
2. Predict "bankruptcy filing within 365 days of the filing date". Do not call a negative "healthy".
3. Use temporal splits with gaps as the main design, report company overlap, and add the
   company-grouped result as a sensitivity check.
4. Exclude `ticker` and the columns listed below. Compute ratios from raw values.
5. Report results by sector and year, and a size-only and signal-count baseline beside any model.
6. Check more positive labels first, in particular for subsidiary-only events.

## Method

- Script: [`audit_openfundex.py`](audit_openfundex.py). Output: [`audit-results.json`](audit-results.json)
  (file hashes included), [`sec-sample.csv`](sec-sample.csv), [`sec-verification.csv`](sec-verification.csv).
- Input: the four full (not "clean") files, read only. The publisher's quality filter was not applied.
- Decision date = `filing_date`. Positive = `bankruptcy_date` 1 to 365 days after it.
- Rank AUC figures below describe one raw quantity; nothing was fitted.

## 1. Point-in-time annual subset

| Step | Rows | Removed | Companies |
|---|---|---|---|
| All full rows | 357,510 | - | 14,886 |
| Annual (`FY`) only | 78,449 | 279,061 | 12,920 |
| Filed 0 to 183 days after period end | 77,420 | 1,029 | 12,704 |
| First filing per company and period | 77,420 | 0 | 12,704 |
| Filed before any known bankruptcy | 76,327 | 1,093 | 12,620 |
| Full 365 days observable (data to 2026-03-31) | 71,438 | 4,889 | 12,164 |
| Non-financial with a SIC code | 51,857 | 19,581 | 8,769 |
| Total assets positive | **51,117** | 740 | **8,618** |

**368 positives (0.72%), one per company.** Moving the horizon from period end to filing date turns 88
rows the publisher labels negative into positives.

Not handled: a company that emerged from bankruptcy is dropped from its filing date onward; only one
bankruptcy date per company is held; 2,514 rows from companies that later fail, more than 365 days
ahead, are negatives by definition.

## 2. Splits

Filing-date windows, with more than 365 days between periods so no outcome window crosses over.
A: train 2010-2016, validation 2018-2019, test 2021 to March 2025.
B: train 2010-2017, validation 2019-2020, test 2022 to March 2025.
Company-grouped: each company is assigned 60/20/20 by a hash of its ID, then the same windows apply.

| Design | Train rows / positives | Validation | Test | Companies shared by train and test |
|---|---|---|---|---|
| A temporal | 20,921 / 127 | 6,535 / 53 | 16,739 / 133 | 2,673 |
| A grouped | 12,813 / 68 | 1,234 / 15 | 3,428 / 24 | 0 |
| B temporal | 24,492 / 142 | 6,587 / 72 | 13,361 / 130 | 2,650 |
| B grouped | 14,995 / 78 | 1,225 / 15 | 2,734 / 23 | 0 |

- Temporal-only: no outcome-window leakage, but the same companies appear on both sides. Since a
  company has at most one positive row and rows after bankruptcy are gone, a failed company's earlier
  train rows are negatives; a model could still learn company-specific traits.
- Grouped: no overlap, but 23 or 24 test positives. At a recall of 0.7, the 95% interval is roughly
  plus or minus 0.19, against 0.08 with 130. Too small to compare models.
- **Recommended:** B temporal as primary (more recent training data, 130 test positives), grouped as a
  check. Fix the choice before any training.

## 3. Healthy-company recognition and false positives

39,626 rows (295 positives) have all four signals: loss, negative equity, current liabilities above
current assets, negative operating cash flow.

| Signals present | Rows | Positives | Bankruptcy rate | Share of negatives |
|---|---|---|---|---|
| 0 | 16,058 | 6 | 0.04% | 41% |
| 1 | 8,406 | 45 | 0.54% | 21% |
| 2 | 10,038 | 109 | 1.09% | 25% |
| 3 | 2,253 | 77 | 3.42% | 6% |
| 4 | 2,871 | 58 | 2.02% | 7% |

- Companies with none of the signals very rarely file (2% of positives). That supports learning to
  recognise low-risk statements.
- 59% of negatives show at least one signal, so most "distressed-looking" companies do not file. Among
  negatives 46% have a loss and 14% negative equity.
- 6.7% of negatives old enough to check have no filing 270 or more days later. Their outcome is not
  established: acquired, deregistered, or a missed bankruptcy.
- **False positives dominate at a 0.72% base rate.** Hypothetically, at 70% recall the precision is
  about 5% with a 10% false-positive rate, 9% with 5%, and 34% with 1%. These are arithmetic, not
  model results.

## 4. Do missing values or sector reveal the target?

| Quantity | Rank AUC (0.5 = nothing) |
|---|---|
| Number of missing financial inputs | 0.51 |
| Small total assets | 0.54 |
| **`ticker` missing** | **0.74** |

- Missing counts reveal almost nothing in this subset, unlike UCI Polish. Rows missing core fields
  have a **lower** rate (0.56% against 0.83% when all seven are present).
- Single fields still differ: `dividends_paid` is missing for 89% of positives and 71% of negatives
  (rate 0.27% when present, 0.91% when missing). A blank may mean "none paid"; this cannot be told
  apart. `operating_income`, `cost_of_revenue`, `long_term_debt`, `interest_expense` differ by 5 to 9
  points. Combinations of missing fields were not tested.
- `ticker` is missing for 89% of positives against 40% of negatives. It appears to reflect present-day
  listing, not knowledge at filing time. **Exclude.**
- **Sector matters.** Mining and oil: 2.14%; services: 0.43%. SIC 13 (oil and gas) alone holds 69 of
  368 positives at 2.72%.
- **Time matters.** 0.09% for 2021 filings, 1.43% for 2023, 0% for 2010 (early coverage).

## 5. SEC verification of bankruptcy dates

16 positive companies drawn at random (seed 42). SEC EDGAR public pages were read in the browser on
2026-12-05; only company IDs were sent and no file was downloaded.

- All 16 dataset dates equal the filing date of the company's first 8-K listing Item 1.03.
- **15 of 16** are a bankruptcy petition by the registrant. The dataset date is the **8-K date**, 0 to
  5 days after the petition (the README speaks of the petition).
- **1 of 16 is wrong for this target:** DarkPulse. The 8-K reports a UK winding-up order against a
  subsidiary, not a bankruptcy of the company.
- Limits: 16 of 368 is a small sample (the true error rate could well be above 15%). Only positives
  were checked; **missed bankruptcies were not**. The publisher reports that 21.4% of large
  bankruptcies in its comparison are absent; unverified here.

## 6. Accounting consistency and unreliable features

| Check (share of rows where checkable) | Result |
|---|---|
| Assets differ from liabilities plus equity by over 1% / over 10% | 13.2% / 4.8% |
| Gross profit differs from revenue minus cost by over 1% | 2.9% |
| `total_debt` equal to `long_term_debt` | 100% |
| Total assets under USD 100,000 | 3.9% |
| Total assets change 100 times or more in a year | 0.72% |
| Zero / negative revenue | 2.1% / 0.04% |
| Negative capital spending (sign convention mixed) | 0.7% |
| Current assets above total assets; cash above current assets | 0.01% each |

- The balance-sheet gap may come from minority interests or temporary equity; **not verified**.
- Stored ratios are unusable as they stand: `roa` reaches 288,197 in absolute value, `net_margin`
  82,133, `current_ratio` 98,882. Small denominators are the likely cause.
- `total_liabilities` is blank in about a quarter of rows.
- Only 31,013 rows (61%), with 256 positives, have all seven core fields.
- Decide before training how to treat tiny companies and scale jumps; nothing was removed for them here.

**Exclude:** every `target_*` column, `is_bankrupt`, `bankruptcy_date`, `bankruptcy_chapter`, `ticker`,
`total_debt`, the stored ratios and per-share, score and composite columns, `is_distressed`,
`z_prime_*`, identifiers, dates, timestamps, `split`, `qa_*`, `source_file`.

## 7. Mapping to application inputs

Names and meanings are matched on column names; the publisher's XBRL tag mapping was not inspected, so
**no mapping is verified**. Missing = share blank in the subset's negatives.

| Application field | OpenFundex | Missing | Assessment |
|---|---|---|---|
| `total_assets` | `total_assets` | 0% | usable |
| `net_income` | `net_income` | 1% | usable |
| `equity` | `stockholders_equity` | 3% | usable; minority-interest treatment unknown |
| `current_assets`, `current_liabilities` | same | 3-4% | usable |
| `cash` | `cash_and_equivalents` | 3% | usable |
| `revenue` | `revenue` | 13% | usable; tag choice unknown |
| `ebit` | `operating_income` | 11% | **not the same thing**; confirm |
| `da` | `depreciation_amortization` | 13% | usable |
| `receivables`, `payables` | `accounts_receivable`, `accounts_payable` | 23%, 11% | usable |
| `total_liabilities` | `total_liabilities` | 26% | usable when present; do not derive without approval |
| `ocf`, `capex`, `fcf` | same (`operating_cash_flow`) | 17-32% | usable annually; fix `capex` sign |
| `inventory` | `inventory` | 44% | blank may mean none |
| `interest_expense` | `interest_expense` | 44% | weak |
| `cogs`, `gross_profit` | `cost_of_revenue`, `gross_profit` | 40%, 54% | weak |
| `tax`, `dividends` | `income_tax_expense`, `dividends_paid` | 22%, 71% | weak |
| `lt_debt` | `long_term_debt` | 62% | weak |
| `total_debt`, `st_debt`, `ebitda`, `opex` | none usable | - | **unavailable** |

- Application periods may be monthly or quarterly; this subset is annual only. A model from it could
  accept annual periods only.
- Ratios avoid currency scale but not differences in accounting rules, size or market. No currency
  column is held; USD is assumed, not verified.
- Application users' companies are not shown to resemble US SEC filers.

## Licence and provenance

The dataset card states CC BY 4.0, author Luke Danielson, source SEC EDGAR. No separate licence file
is held. The publisher's page and pipeline code were not checked, and the dropout-cause file the card
mentions is not in the download.

## Unresolved questions

1. How many positives are subsidiary-only or otherwise not a registrant bankruptcy?
2. How many bankruptcies are missing, and are they different from those held?
3. Which XBRL tags feed each column, and are amended filings substituted for originals?
4. Why do balance sheets fail to add up in 13% of rows?
5. Do blanks in debt, inventory and dividends mean zero?
6. Does anything here transfer to private or non-US companies?
