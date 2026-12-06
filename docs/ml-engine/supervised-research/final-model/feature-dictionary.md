# Feature dictionary (final-v1)

Computed by [`distress_features.py`](distress_features.py) from the annual report and the previous one as first filed. Amounts are in USD as reported.

**Missing values.** A feature is blank when an input is blank or a denominator is zero or negative. Nothing is filled when features are built. HistGradientBoosting and CatBoost use blanks directly; Logistic Regression and Random Forest fill the training median and add a "was blank" flag. Ratios are clipped to the training 1st and 99th percentiles (not flags, sector or size).

| Feature | Set | Formula | Source columns | Meaning | Blank (% of modelled rows) |
|---|---|---|---|---|---|
| `size_log_assets` | core | ln(total_assets) | total_assets | company size | 0 |
| `current_ratio` | core | current_assets / current_liabilities | current_assets, current_liabilities | liquidity | 4 |
| `cash_to_assets` | core | cash_and_equivalents / total_assets | cash_and_equivalents, total_assets | liquidity | 3 |
| `cash_to_current_liabilities` | core | cash_and_equivalents / current_liabilities | cash_and_equivalents, current_liabilities | immediate liquidity | 6 |
| `working_capital_to_assets` | core | (current_assets - current_liabilities) / total_assets | current_assets, current_liabilities, total_assets | working capital | 4 |
| `equity_to_assets` | core | stockholders_equity / total_assets | stockholders_equity, total_assets | solvency | 3 |
| `negative_equity` | core | 1 if stockholders_equity < 0 | stockholders_equity | solvency | 3 |
| `liabilities_to_assets` | core | total_liabilities / total_assets | total_liabilities, total_assets | leverage | 26 |
| `current_liabilities_to_assets` | core | current_liabilities / total_assets | current_liabilities, total_assets | short-term obligations | 4 |
| `long_term_debt_to_assets` | core | long_term_debt / total_assets | long_term_debt, total_assets | debt burden | 62 |
| `interest_to_assets` | core | interest_expense / total_assets | interest_expense, total_assets | debt service burden | 45 |
| `retained_earnings_to_assets` | core | retained_earnings / total_assets | retained_earnings, total_assets | accumulated profit or deficit | 7 |
| `ocf_margin` | core | operating_cash_flow / revenue | operating_cash_flow, revenue | cash profitability | 28 |
| `asset_turnover` | core | revenue / total_assets | revenue, total_assets | activity | 13 |
| `ocf_to_assets` | core | operating_cash_flow / total_assets | operating_cash_flow, total_assets | cash flow | 17 |
| `ocf_to_current_liabilities` | core | operating_cash_flow / current_liabilities | operating_cash_flow, current_liabilities | cash coverage of obligations | 20 |
| `free_cash_flow_to_assets` | core | (operating_cash_flow - abs(capex)) / total_assets | operating_cash_flow, capex, total_assets | cash flow after investment | 32 |
| `years_of_cash` | core | cash / -operating_cash_flow when it is negative, else blank | cash_and_equivalents, operating_cash_flow | cash runway | 71 |
| `receivables_to_assets` | core | accounts_receivable / total_assets | accounts_receivable, total_assets | asset quality | 23 |
| `inventory_to_assets` | core | inventory / total_assets | inventory, total_assets | asset quality | 44 |
| `payables_to_assets` | core | accounts_payable / total_assets | accounts_payable, total_assets | supplier funding | 11 |
| `fixed_assets_to_assets` | core | property_plant_equipment / total_assets | property_plant_equipment, total_assets | asset mix | 10 |
| `goodwill_intangibles_to_assets` | core | (goodwill + intangible_assets, blank only if both blank) / total_assets | goodwill, intangible_assets, total_assets | asset quality | 35 |
| `assets_growth` | trend | total_assets / prev_total_assets - 1 | total_assets, prev_total_assets | growth or shrinkage | 22 |
| `revenue_growth` | trend | revenue / prev_revenue - 1 | revenue, prev_revenue | sales trend | 33 |
| `equity_change_to_assets` | trend | (equity - prev_equity) / prev_total_assets | stockholders_equity, prev_stockholders_equity, prev_total_assets | capital trend | 25 |
| `cash_change_to_assets` | trend | (cash - prev_cash) / prev_total_assets | cash_and_equivalents, prev_cash_and_equivalents, prev_total_assets | cash trend | 25 |
| `retained_earnings_change_to_assets` | trend | (retained_earnings - prev_retained_earnings) / prev_total_assets | retained_earnings, prev_retained_earnings, prev_total_assets | profit less distributions over the year | 27 |
| `ocf_change_to_assets` | trend | (ocf - prev_ocf) / prev_total_assets | operating_cash_flow, prev_operating_cash_flow, prev_total_assets | operating cash trend | 39 |
| `current_ratio_change` | trend | current_ratio - previous current_ratio | current and previous current_assets, current_liabilities | liquidity trend | 25 |
| `share_count_growth` | trend | shares_outstanding / prev_shares_outstanding - 1 | shares_outstanding, prev_shares_outstanding | dilution (or reverse split) | 33 |
| `cash_burn_two_years` | trend | 1 if operating_cash_flow < 0 in both years | operating_cash_flow, prev_operating_cash_flow | persistent cash consumption | 39 |
| `has_previous_year` | trend | 1 if a previous annual statement exists | prev_total_assets | history length | 0 |
| `sector_agriculture` | sector | 1 if SIC in 0-999 | sic | industry | 0 |
| `sector_mining_oil_gas` | sector | 1 if SIC in 1000-1499 | sic | industry | 0 |
| `sector_construction` | sector | 1 if SIC in 1500-1799 | sic | industry | 0 |
| `sector_manufacturing` | sector | 1 if SIC in 2000-3999 | sic | industry | 0 |
| `sector_transport_utilities` | sector | 1 if SIC in 4000-4999 | sic | industry | 0 |
| `sector_wholesale` | sector | 1 if SIC in 5000-5199 | sic | industry | 0 |
| `sector_retail` | sector | 1 if SIC in 5200-5999 | sic | industry | 0 |
| `sector_services` | sector | 1 if SIC in 7000-8999 | sic | industry | 0 |

Feature sets: `core` 23, `core_trend` 33, `core_trend_sector` 41.

## Excluded

| Excluded | Why |
|---|---|
| net income, operating income and every ratio or flag from them | source defect: some annual rows hold fourth-quarter amounts |
| EBITDA, total debt, short-term debt | not available; `total_debt` duplicates long-term debt |
| gross profit, cost of revenue, tax, dividends, D&A, R&D, SG&A, EPS | weak coverage, or income-statement fields not verified |
| stored ratios, scores and composite columns | extreme values; built on unverified definitions |
| bankruptcy dates, chapter, flags, every `target_*` column | the outcome |
| ticker, identifiers, filing and period dates, split, quality flags, source file | reveal the present or the data source |
| industry-relative values | not built: present-day industry codes and thin industry-years |

**Caveats.** Sector flags use the present-day SIC code. Retained-earnings change is profit less dividends and other charges to retained earnings, not net income. Debt features are blank in most rows, and a blank may mean no debt.
