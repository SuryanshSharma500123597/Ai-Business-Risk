# Feature compatibility

Reference: OpenFundex raw columns. "Zane" is the US Bankruptcy Dataset, which publishes **ratios**,
the XBRL concept of each, log total assets and revenue; not most raw amounts.

## Measured agreement (OpenFundex annual rows against Zane, same company and balance-sheet date)

| Zane feature | Rows compared | Within 1% |
|---|---|---|
| log total assets | 15,623 | 100.0% |
| total liabilities / assets | 15,623 | 99.99% |
| cash / assets | 14,126 | 99.99% |
| current ratio | 15,113 | 99.99% |
| parent equity / assets | 11,056 | 100.0% |

Both draw on SEC XBRL, so this shows consistent extraction, not independent truth. Income and cash
flow items were **not** compared: Zane takes them from the latest annual report as of a month.

## Mapping

| Variable | OpenFundex | Zane (XBRL concept) | sowide | UK accounts | Class |
|---|---|---|---|---|---|
| Total assets | `total_assets` | `Assets` | X10 (unreliable) | fixed + current assets | exact (US); definition work (UK) |
| Current assets | `current_assets` | `AssetsCurrent` | X1 | tagged | exact (US); likely (UK) |
| Current liabilities | `current_liabilities` | `LiabilitiesCurrent` | X14 | creditors due within one year | exact (US); **reconcile** (UK) |
| Total liabilities | `total_liabilities` | `Liabilities` | X17 | often not one tag | exact (US); **reconcile** (UK) |
| Equity | `stockholders_equity` | parent only, excludes noncontrolling | none | net assets / shareholders' funds | agrees where compared; **reconcile** (UK) |
| Revenue | `revenue` | one of three concepts by rule | X9, X16 | turnover, often absent for small firms | **reconcile**: tag choice |
| Net income | `net_income` | `NetIncomeLoss` (parent) | X6 | often absent for small firms | unverified for OpenFundex |
| Operating income | `operating_income` | `OperatingIncomeLoss`, as margin only | X12 EBIT | operating profit | not EBIT; do not merge |
| Operating cash flow | `operating_cash_flow` | as ratio | none | usually absent | US annual only |
| Cash | `cash_and_equivalents` | excludes restricted cash | none | cash at bank | confirm restricted cash |
| Short-term debt | **absent** | absent | absent | partly | unavailable |
| Long-term debt | `long_term_debt` (62% blank in the audit) | absent | X11 | creditors after one year (broader) | **do not combine** |
| Total debt | equals long-term debt: wrong | absent | absent | absent | **do not use** |

## Units

- OpenFundex amounts appear to be USD (no currency column). Zane states USD. UK amounts are GBP.
- Ratios remove currency scale; size (log assets) does not. Converting would need dated exchange
  rates, not approved.

## Safe to combine

- **Within SEC data:** total assets, current assets and liabilities, total liabilities, cash, parent
  equity. Revenue, net income and operating cash flow need a tag-level check first.
- **Across countries:** nothing yet. Accounting standards, filing exemptions and small-company
  formats differ. Use another country only as a separate population.
- Recalculate every ratio from amounts. Do not mix Zane's ratios with ratios computed here: their
  income items and observation dates differ.
