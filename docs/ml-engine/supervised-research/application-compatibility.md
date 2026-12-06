# Supervised research: application feature compatibility

Date: 2026-12-04. **Assessment only.** No mapping was implemented, no application data was scored, and no application
code changed. Application fields are those of `PeriodFinancials` (`backend/data_engine/contracts.py`). Amounts are
whole currency units in INR, USD or EUR; periods may be monthly, quarterly or annual.

## Verdict per shortlisted model

| Model | Needs | Available | Missing or mismatched | Reliable prediction without inventing data? |
|---|---|---|---|---|
| Taiwanese HGB or CatBoost (shortlist on that data) | 94 rescaled, undocumented columns | 0 established mappings ([blocker](../hgb-integration-blocker.md)) | all 94 | **No** |
| Polish 64-ratio HGB, LightGBM or CatBoost | 64 ratios | 25 expressible, 8 need absent fields, 2 depend on currency, 29 need definitions confirmed ([audit](../uci-polish-audit.md)) | 39 | **No** |
| Polish 25-ratio HGB, LightGBM or CatBoost | 25 ratios | arithmetic possible from annual statements when every field is present | definitions, one unit, two "sales" variants, previous year, population | **No, not on this evidence** |
| Any Kaggle or Financial Statements model | - | - | no model exists | **No** |

## The 25 ratios

**Source of the definitions:** the attribute meanings below are the UCI Polish attribute list **as known to the
assistant that wrote this report; the project holds no copy**, and they were not re-read from UCI for this program.
Confirm them against the UCI page before relying on them. "Check" is what the local data shows: an identity between
attributes (share of rows within 1%, range over the five files) tests internal consistency only, never that a
Polish accounting line equals an application field. "Opt." marks an application field that is not among the
required ones, so it may be absent.

| Attr | Meaning | Application expression | Check on the data | Concern |
|---|---|---|---|---|
| 1 | net profit / total assets | `net_income / total_assets` | `23 = 1/9` only 57-69% | opt. `net_income`; see "sales" |
| 2 | total liabilities / total assets | `total_liabilities / total_assets` | `17 = 1/2` ~100% | - |
| 3 | working capital / total assets | `(current_assets - current_liabilities) / total_assets` | `3 = (4-1)*51` 99.8-99.9% | "short-term liabilities" assumed equal to `current_liabilities` (applies to all rows using it) |
| 4 | current assets / short-term liabilities | `current_assets / current_liabilities` | as above | - |
| 7 | EBIT / total assets | `ebit / total_assets` | none | opt. `ebit` |
| 8 | book equity / total liabilities | `equity / total_liabilities` | `8 = 10/2` 100% | - |
| 9 | sales / total assets | `revenue / total_assets` | conflicts with 23 and 63 | which "sales" |
| 10 | equity / total assets | `equity / total_assets` | `10 = 1-2` only 65-76% | the dataset's liabilities and equity often do not add to total assets; the application checks that they do |
| 17 | total assets / total liabilities | `total_assets / total_liabilities` | `17 = 1/2` | - |
| 20 | inventory days on sales | `inventory * 365 / revenue` | `60 = 365/20` 100% | opt. `inventory`; annual only; **not** the application's inventory days, which use `cogs` |
| 21 | sales this year / previous year | `revenue(t) / revenue(t-1)` | none | needs two consecutive annual periods; **carries missingness leakage** |
| 23 | net profit / sales | `net_income / revenue` | `23 = 1/9` 57-69% | which "sales" |
| 32 | current liabilities days on cost | `current_liabilities * 365 / cogs` | `32 = 62/(1-56)` ~100% | annual only |
| 40 | (current assets - inventory - receivables) / short-term liabilities | same names | `46-40 = 63/61` 96-98% | opt. `inventory`, `receivables` |
| 44 | receivable days | `receivables * 365 / revenue` | `61 = 365/44` 100% | opt. `receivables`; annual only |
| 46 | (current assets - inventory) / short-term liabilities | same names | `46 = 4 - 63/60` 96-98% | **do not reuse the application's quick ratio**: it treats a missing inventory as zero |
| 47 | inventory days on cost | `inventory * 365 / cogs` | `47 = 20/(1-56)` 94-96% | opt. `inventory`; annual only |
| 50 | current assets / total liabilities | `current_assets / total_liabilities` | `50 = 4*51/2` 100% | - |
| 51 | short-term liabilities / total assets | `current_liabilities / total_assets` | `3 = (4-1)*51` | - |
| 52 | listed as short-term liabilities days on cost | **`current_liabilities / cogs`** (years) | `52 = 32/365` 95-96%; `52 = 32` 0% | **unit differs from the listed formula** |
| 56 | gross margin | `(revenue - cogs) / revenue` | used in 32 and 47 | "cost of products sold" assumed equal to `cogs` |
| 60 | sales / inventory | `revenue / inventory` | `60 = 365/20` | opt. `inventory` |
| 61 | sales / receivables | `revenue / receivables` | `61 = 365/44` | opt. `receivables` |
| 62 | short-term liabilities days on sales | `current_liabilities * 365 / revenue` | `62 = 365/63` 100% | annual only |
| 63 | sales / short-term liabilities | `revenue / current_liabilities` | `63 = 9/51` 57-69%, `63 = 36/51` 70-77% | which "sales" |

## Mismatches that block use

1. **"Sales" is not one quantity.** `Attr9` and `Attr63` disagree on 31-43% of rows although both are listed as
   using sales; where `Attr9` equals "total sales" (`Attr36`) they agree on more than 99%. The application has one
   `revenue` field.
2. **Unit.** `Attr52` behaves as years, not days. A mapping that follows the listed formula would be wrong by 365.
3. **Period.** The ratios are annual. Flow-based ratios from a monthly or quarterly period would differ by a factor
   of about 12 or 4, and the project's period-length finding is still open. Annualising is not approved.
4. **Previous year.** `Attr21` cannot be computed for a company's first year.
5. **Absent fields.** Ten of the 25 use `net_income`, `ebit`, `inventory` or `receivables`, which the application
   does not require. A model that treats "missing" as a signal would turn an incomplete upload into a risk finding.
   Any future service must answer "insufficient features" instead.
6. **Fields the application lacks** (needed for the other 39): retained earnings, share capital, fixed assets,
   long-term liabilities, financial expenses as defined, several profit levels and others. `lt_debt` is not
   long-term liabilities and `interest_expense` is not confirmed to be financial expenses: neither may be substituted.
7. **Population.** Polish companies, about 2000-2013, a filtered sample. Nothing shows the relationships hold for the
   application's users, currencies or sectors. Predicted probabilities reflect the training file's bankruptcy rate.

## Output separation (unchanged and required)

The deterministic risk score, the Isolation Forest anomaly findings and any future supervised prediction stay three
separate outputs. Nothing in this program combines them, and no methodology for combining them is approved.
