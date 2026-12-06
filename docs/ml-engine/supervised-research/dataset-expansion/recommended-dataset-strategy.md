# Recommended dataset strategy

## A (combine) or B (keep separate)?

**B, with one exception for labels.**

- Combining rows is wrong here: the compatible candidate covers the same companies, so appending it
  would duplicate them; the incompatible candidates have no dates or different accounting.
- The exception: reconcile **labels** across OpenFundex, the new event list and our SEC review, keeping
  each source's value in its own column.
- Other countries stay separate populations, for external validation only, and a US model failing
  there would be expected.

## Steps, in order (each needs your approval)

1. **Reconciled event table** (small, local): one row per company and petition with every source,
   agreement status and an explicit definition (US Bankruptcy Code petitions by the registrant).
   Read the filings for every disagreement: about 69 + 147 companies plus the 7 named.
2. **Wait for a fresh test period.** 3,320 annual filings dated April 2025 to March 2026 are already
   held, but their one-year outcomes are complete only from April 2027. At the audit's rate this
   would be a few tens of bankruptcies (an estimate): still a small test.
3. **Optional: build from SEC Company Facts / Financial Statement Data Sets.** Recovers exact tags,
   amendments and short-term debt, and may add some of the 92 event companies OpenFundex lacks. It
   improves reliability more than size. Needs approval for downloads (size not checked; expect
   gigabytes) and a declared contact for SEC automated access, which is your decision.
4. **UK feasibility study** (the only lead for many more companies, and closer to small private
   businesses). Settle first: reuse licence, whether history older than the latest month can still be
   obtained, how dissolved companies appear, linking Gazette insolvency notices to company numbers,
   and how many small-company accounts contain more than a balance sheet. **Time-sensitive:** the
   government guidance says only recent bulk files are offered, for seven days. Do not start
   collecting without approval.

## What would not help

- Adding the sowide data or UCI sets to training.
- Monthly rows from the new dataset: more rows, same bankruptcies.
- Synthetic bankruptcies.

## Is the expanded data enough for another experiment?

**Not now.** Companies do not increase, bankruptcies change from 331 to at most about 339, and no
unused test period of useful size exists.
