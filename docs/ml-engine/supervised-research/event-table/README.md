# Reconciled bankruptcy event table

Built 2026-12-05. Research only: nothing was trained, scored, integrated or frozen, and earlier
reports, datasets and the finished experiment are unchanged.

## Definition

A **bankruptcy** is a petition under US Bankruptcy Code chapter 7 or 11, voluntary or involuntary,
**by or against the company itself**. Not counted: a subsidiary's, parent's or sponsor's petition;
receivership; assignment for creditors; bank closure; foreign-law proceedings, including those with a
US chapter 15 recognition case. This definition is a choice and can be changed.

## Files

| File | Content |
|---|---|
| `bankruptcy-events.csv` | one row per company and claimed petition, with each source's date and a status |
| `event-counts.json` | status counts and the resulting labels on annual statements |
| `verdicts.py` | what was decided from the SEC filings, company by company |
| `build_table.py` | combines OpenFundex, the new event list and both reviews; will not overwrite |

## Result

1,107 rows for 1,045 companies.

| Status | Rows | Usable as a bankruptcy |
|---|---|---|
| `petition_two_sources`: both datasets agree within 60 days, filing not read by us | 377 | yes |
| `petition_earlier_review`: confirmed in the earlier SEC review | 321 | yes |
| `petition_read`: confirmed from the filing in this task | 83 | yes |
| `single_source_unverified` | 143 | no: unknown |
| `not_own_petition` | 119 | no |
| `not_a_petition_date`: the company filed, but not on the claimed date | 30 | no |
| `foreign_proceeding` | 23 | no |
| `unresolved` | 11 | no: unknown |

762 companies have at least one usable petition.

Of the 143 unverified rows, 96 are companies with no statements in OpenFundex. Of the 47 others,
9 are dated 2010 or later (their source is outside the SEC website and was not opened) and the rest
are older than the statement data.

## Labels on annual statements

Same eligibility rules as the earlier work; a company with only rejected or unresolved claims is
excluded, and a row whose one-year window holds an unverified petition is dropped as unknown.

| | Finished experiment | Reconciled |
|---|---|---|
| Rows | 50,950 | 50,743 |
| Bankrupt companies | 331 | 333 |
| Train 2010–2017 | 130 | 130 |
| Validation 2019–2020 | 69 | 69 |
| Test 2022 – March 2025 | 112 | 114 |

The totals hide movement. Against the experiment's own positive companies:

- **No longer positive (9):** FirstEnergy, Town Sports, Atlas Energy Group (affiliate or subsidiary
  filed); Mad Catz, Vantage Drilling Co, Aralez, Li-Cycle, Gamida Cell (foreign or chapter 15);
  Foresight Energy (its petition was more than a year after the labelled filing).
- **Negative rows that are now positive (6 companies):** AgileThought, Baudax Bio, EP Energy,
  Illinois Power Generating, Positron, SG Blocks.

The experiment was **not** re-run, and its reported figures still rest on its original labels.
Counts in other columns can differ from these two lists because companies excluded before are
reassessed.

## Method

- Compared the three sources and listed 216 companies where they disagreed or the earlier review was
  unresolved; a further 17 later petitions found only in the new list were also read.
- Public SEC EDGAR pages were read in the built-in browser by a script on the SEC site. Only company
  ID numbers and filing addresses on that site were requested. No file was downloaded.
- Verdicts rest on **excerpts around the filing sentence**, not whole filings.

## Limits

- One reading by an AI assistant, no second review, no court dockets.
- Three companies (Denver Parent, BioXcel, Society Pass) passed an automatic text screen only.
- The 19 Atlas drilling partnerships were rejected together: the filing names the sponsor and its
  subsidiaries as debtors.
- `petition_two_sources` rows share a weakness: both datasets search the same SEC filing item.
- Bankruptcies that **no** source lists are still missing. Negative rows were not reviewed.
- Two petition dates are placeholders: USG (month known), W. R. Grace (year known).
- Many petitions are older than the statement data. As before, rows filed after a company's first
  known petition are dropped, including companies that later emerged.
- The new list's licence and provenance are as described in
  [sources and licensing](../dataset-expansion/sources-and-licensing.md); rebuilding needs its files
  in `dataset-expansion/candidate-data/`.
- The table does not by itself justify another experiment: the 2022 – March 2025 test period is
  already used.
