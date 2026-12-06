# Candidate dataset comparison

"Measured" means computed from local files by the scripts here. "Stated" means the publisher's claim,
not verified. Links are in [sources and licensing](sources-and-licensing.md).

## Side by side

| | OpenFundex (held) | US Bankruptcy Dataset | sowide American | SEC Company Facts | UK Companies House |
|---|---|---|---|---|---|
| Companies | 14,886 (measured) | 3,873 (measured) | 8,971 anonymised (measured; paper says 8,262) | not counted | not counted |
| Records | 357,510 rows | 191,259 company-months; 22,080 distinct annual statements | 78,682 company-years | raw facts | raw filings |
| Positives | 884 companies with a date; 331 reviewed and usable | 270 companies, 2,352 rows | 609 companies, 5,220 rows | none: labels must be built | none: labels must be built |
| Negatives | no petition found | no petition **and** still filing afterwards | "alive" | - | - |
| Bankruptcy dates | yes | yes, with source URL, chapter, court | **no** | from 8-K | from Gazette notices |
| Period | filings 2010-2026 | 2010 to June 2025 | fiscal 1999-2018 | about 2009 on | electronic accounts only |
| Filing dates | yes | yes, with accession numbers | **no** | yes | yes |
| Identifiers | CIK | CIK | none | CIK | company number |
| Definitions | column names only | XBRL concept per column | prose; contradicted by the data | XBRL tags | XBRL tags |
| Independently verifiable | yes | yes, row by row | **no** | yes | yes |
| Overlap with OpenFundex | - | **100% of companies** | unknowable; likely large | OpenFundex derives from SEC data | none expected |

## US Bankruptcy Dataset

- Checksums of the three Parquet files match the repository's `SHA256SUMS` (measured). No duplicate
  company-month.
- 931 event rows, 898 companies, 1993-2026 (2009 onwards densest).
- Missing, stated: assets 0%, current ratio 3%, net income 24%, equity 28%, operating margin 47%,
  interest expense 62%. A blank never means zero.
- 14 features, defined strictly by one XBRL concept each.
- Inclusion needs a US exchange listing and excludes financial and shell companies, so it is
  narrower than OpenFundex.
- Weaknesses: one author, new and little used; event review stated to be AI-assisted and not checked
  against court dockets; relies on 8-K Item 1.03, **the same route as OpenFundex and our review**, so
  the three share a blind spot; its own test years have been looked at.

### Agreement with our labels (measured)

| Our SEC verdict | Companies | In its event list | Date within 60 days |
|---|---|---|---|
| confirmed | 331 | 324 | 322 |
| not the company's bankruptcy | 28 | 1 | 1 |
| wrong date | 4 | 3 | 0 (its dates match our correction) |
| unresolved | 5 | 3 | 3 |

The one disputed "not" case (Abakan) is a later petition than the receivership we saw. It settles
BroadVision, ShiftPixy and Fisker as filings. Seven confirmed companies are absent: three are our
errors and four are foreign-law proceedings ([README](README.md)).

### Against all OpenFundex files (measured)

- 806 of its event companies are in OpenFundex; 69 of those have **no** bankruptcy date there.
- 92 event companies have no OpenFundex statement (80 with an event from 2009).
- 147 companies with an OpenFundex bankruptcy date have no event in it.
- 6 rows we treated as negative have an event within 365 days.
- 102 of its 270 positive companies are not positives in our reviewed annual subset; the causes
  (monthly against annual rows, inclusion rules, missed labels) were not separated.

## sowide American dataset: rejected

- **Every company is either "failed" in all its years or "alive" in all of them** (0 companies with
  both). Failed companies have a median of 8 failed rows, up to 20. The documentation says only the
  year before filing is labelled. As shipped, the label says "this company eventually failed":
  severe future leakage.
- Under the published column meanings, current assets exceed total assets in 71.9% of rows. Values
  do not behave as documented.
- No bankruptcy dates, filing dates or identifiers; the non-anonymised data cannot be released
  "because of the license used to retrieve the dataset", so the right to license it under CC BY is
  unclear.
- No missing cells or duplicate rows: tidiness is not evidence of quality.

## Others

| Source | Finding |
|---|---|
| UCI Taiwanese (6,819 rows, 220 positive) | Undocumented rescaled ratios, no dates: separate only ([earlier audit](../datasets-and-cleaning.md)) |
| UCI Polish (43,004 rows) | Informative missingness: not accepted ([leakage](../leakage-and-limitations.md)) |
| Kaggle files held | No target |
| Other Kaggle copies of US data | Not examined; any copy of sowide inherits its faults (not verified) |
| LoPucki BRD | Large US public cases through December 2022; not downloaded |
| SEC "Public Company Bankruptcy Cases" | Chapter 11 cases from fiscal 2009 to 2011 as listed; label list only |
| Estonia e-Business Register | Free; key figures of three years only per the search; deleted companies reportedly omitted from bulk files, which would remove failures. Unassessed |
| Denmark CVR | Free XBRL accounts reported; bankruptcy status and terms not established. Unassessed |
