# OpenFundex: SEC review of all 368 positive labels

Date: 2026-12-05. Research only; nothing was trained. Table:
[`sec-verification-all.csv`](sec-verification-all.csv) (made by [`sec_verdicts.py`](sec_verdicts.py)).

## Result

| Verdict | Companies | Meaning |
|---|---|---|
| Confirmed | 331 | the filing reports a bankruptcy of the company itself |
| Not the company's bankruptcy | 28 | subsidiary only, receivership, assignment for creditors, or a mislabelled 8-K item |
| Wrong date | 4 | the company filed, but months or years before the dataset date |
| Unresolved | 5 | could not be settled |

**At least 32 of 368 positive labels (8.7%) are wrong for "bankruptcy filing within 365 days"**, up to
37 (10.1%) with the unresolved ones. The first random sample of 16 had found only one.

AT&T and WSI Industries are labelled bankrupt because their 8-K used item number 1.03 for an
agreement matter. This suggests the publisher's labels come from item numbers without reading the text.

## Method

- Public SEC EDGAR pages were read in the built-in browser by a script on the SEC site, a few requests
  per second at most. Only company ID numbers were sent. No file was downloaded.
- The first 16 companies were read individually ([`sec-verification.csv`](sec-verification.csv)).
- For the other 352: the company's 8-K list up to ten days after the dataset date, then the text of
  the Item 1.03 filing. A pattern screen flagged cases without a clear filing by the company.
  Flagged cases, late dates, subsidiary wording and a random sample of 30 passes were then read.
- **155 filings were read** (mostly an excerpt around the filing sentence). **213 passed the screen
  only.**
- The random sample of passes found one error (a subsidiary filing), which led to the subsidiary
  sweep. Some errors may remain among the 213.

## Limits

- One person-equivalent reading by an AI assistant; no second review.
- Court dockets were not consulted. Involuntary petitions are counted as filings whether or not relief
  was ordered; one disputed filing is counted.
- Confirmed dates are the 8-K dates, usually within days of the petition; the largest gap seen was
  53 days (one 8-K announced the filing 15 days before it was made).
- Only positives were reviewed. **Missed bankruptcies and negatives were not.**

## Effect

Removing every row of the 37 non-confirmed companies leaves 50,950 rows, 8,581 companies and 331
positives. Test positives fall from 130 to 112 in the time split and to 19 in the company split.
