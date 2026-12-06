# Data corrections and label audit (dataset `final-v1`)

Original data and earlier reports are unchanged. Everything here is a new version.

## 1. Source defect: fourth-quarter amounts in annual rows

Compared with the second SEC-derived dataset on **15,507 rows built from the same filing**:

| Field | Rows disagreeing by more than 1% |
|---|---|
| total assets, equity, cash, liabilities, current ratio | 0.00% |
| revenue, capital spending, interest expense | 0.00% |
| operating cash flow | 0.05% |
| operating margin | 7.7% |
| **net income** | **14.5%** (25 to 31% for filings of 2013 to 2020; 1 to 6% otherwise) |

- The error is **more common in bankrupt companies** (34.7% of positive rows against 14.3% of
  negative), so a model could learn from the error itself.
- Checked against SEC's own XBRL facts: in 40 sampled rows, net income was wrong in 4 of 39 and
  operating income in 6 of 33. The wrong values examined equal the **three-month fourth-quarter**
  figure of the same filing.
- The same sample and a second one of 30 rows matched exactly on assets, liabilities, equity, cash,
  revenue, operating cash flow, retained earnings, receivables, inventory, payables, fixed assets,
  goodwill, intangibles, long-term debt, interest and capital spending. Shares outstanding differed
  in 2 of 26.
- **Action:** net income and operating income are removed from the features. They are kept in the
  dataset as `unreliable_*` columns only to measure the effect. Profitability is measured by
  operating cash flow, retained earnings and their change.
- **Consequence:** the earlier OpenFundex experiment used the defective fields in three features and
  in its warning-sign baseline. Treat its figures as unreliable.

## 2. Label register version 2

`data/processed/supervised/final-v1/label-register-v2.csv`: one row per company and claimed petition,
with `status`, `claim_class`, the version 1 status and an `evidence` link.

Definition unchanged: a US Chapter 7 or 11 petition by or against the company itself.

| Change from the event table | Basis |
|---|---|
| Abakan: now a petition (2015-11-05, involuntary) | [8-K](https://www.sec.gov/Archives/edgar/data/1400000/000121152415000161/f8kbankruptcy.htm) |
| CEC Entertainment: now a petition (2020-06-25) | [8-K](https://www.sec.gov/Archives/edgar/data/813920/000081392020000047/0000813920-20-000047-index.htm) |
| Southcross Energy Partners: now a petition (2019-04-01) | [8-K](https://www.sec.gov/Archives/edgar/data/1547638/000119312519102654/0001193125-19-102654-index.htm) |

| Claim class | Meaning | Treatment of a company-year |
|---|---|---|
| accepted | petition meeting the definition | positive if within 365 days after filing; filings on or after it are removed |
| unknown | one unverified source, or unresolved | removed if the claim falls in its window or before it |
| competing | receivership, assignment for creditors, foreign proceeding | in the window: not trained or scored (one sensitivity only); after it: removed |
| not_an_event | subsidiary, parent or sponsor filing; mislabelled item; wrong date | ordinary row |

This replaces the earlier rule that removed a whole company when its claim was rejected, which used
later information to choose earlier rows. The bankruptcy definition itself did not change.

## 3. How 331 became 334 bankrupt companies

331 − 10 + 13 = 334.

- **Removed (10):** FirstEnergy, Town Sports, Atlas Energy Group (subsidiary or affiliate filed); Mad
  Catz, Vantage Drilling Co, Aralez, Li-Cycle, Gamida Cell (foreign or chapter 15); Foresight Energy
  (petition more than a year after the filing); Williams Industrial (an unverified 2006 petition makes
  its history unknown).
- **Added (13):** Aceto, Diamondhead Casino, BroadVision, ShiftPixy, Fisker (excluded before as wrong
  date or unresolved); Positron, SG Blocks, Illinois Power Generating, EP Energy, Baudax Bio,
  AgileThought (previously negative); Abakan, CEC Entertainment (new in this version).

Companies, petitions and positive rows are all 334: each bankrupt company has one qualifying petition
and one positive company-year.

**Effect on the earlier experiment's observations** (details in `label-corrections.csv`):

| Split | Positives before | No longer positive | Negative now positive | Rows now removed |
|---|---|---|---|---|
| Train 2010-17 | 130 | 3 | 3 | 126 |
| Validation 2019-20 | 69 | 2 | 2 | 30 |
| Test 2022 to March 2025 | 112 | 3 | 2 | 42 |
| Company-separated train / validation / test | 70 / 14 / 19 | 2 / 0 / 1 | 2 / 0 / 1 | 91 / 5 / 11 |

Rows removed are mostly filings after a petition that only the new event list knows about, including
companies that emerged years before the statements begin.

## 4. Check of negative labels

SEC filing indexes (`data.sec.gov` submissions) were searched for 8-K Item 1.03, which marks
bankruptcy or receivership:

| Group | Companies | 1.03 filings found | Missed petitions |
|---|---|---|---|
| No claim anywhere, stopped filing, 2+ warning signs, assets of USD 10m or more | 871 | 2 across both groups | 0 |
| Random other no-claim companies that stopped filing | 150 | | 0 |
| Companies whose claims were all rejected | 105 | read where later than the claim | 0 |

The two hits were an officer resignation under the wrong item number and a subsidiary's insolvency.
Known bankruptcies were detected by the same code as controls.

**What this cannot see:** a petition reported without Item 1.03, or filed after the company stopped
filing with the SEC. Negatives that continued filing, and companies outside these groups, were not
checked. Absence of a 1.03 filing is not proof of survival.

## 5. Other cleaning

- Eligibility: annual report filed 0 to 183 days after period end, first filing per company and
  period, non-financial SIC code, positive total assets.
- 19 rows that repeat another company's identical statements (parent and co-registrant) are removed;
  related companies share one `family` for grouping and resampling.
- Impossible values are blanked, never filled: parts of assets above total assets; negative revenue,
  liabilities or interest (534 negative interest values); non-positive share counts. Counts are in
  `dataset-manifest.json`.
- Tiny companies are kept (about 3,700 company-years under USD 1m); a sensitivity removes them.
- Nothing synthetic, nothing duplicated, no resampling.

## 6. Residual bias

- Only companies that file XBRL with the SEC; coverage before 2012 is thin.
- The SIC code is the present-day code.
- 186 company-years have an unverified petition in their history and are left out.
- 320 of the 334 positives rest on the earlier SEC review, of which many passed an automated text
  screen only; the other 14 filings were read. No court docket was consulted.
- Filings are the first filing for each period; later amendments are not substituted.
