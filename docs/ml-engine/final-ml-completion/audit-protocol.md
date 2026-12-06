# Final audit: rules fixed before running

2026-12-06. Diagnostic only. The two earlier experiments, their models, data and saved predictions
are read, never changed. No setting is re-tuned.

## Known before running

- Every period up to March 2025 has already been examined. Nothing here is independent evidence.
- The independent test cannot run before 1 June 2027, so **this audit cannot end in integration**.
  Both candidate models also failed their own frozen outcome rules. The audit establishes how
  fragile they are, what the application would need, and what is left.

## Integration gate (taken from the existing rules; no new performance threshold)

Integration needs all four: (1) the independent test passed under the existing
[plan](../supervised-research/final-model/future-test-plan.md); (2) the model passed its
experiment's frozen rules; (3) the application can supply its inputs, annually; (4) evidence for the
application's user population. Conclusion wording: failing (2) means "insufficiently reliable, keep
research-only"; passing (2) with (1) pending would mean "promising, requires validation".

## How scenarios are scored

Walk-forward models are refitted exactly as before for 2022 to March 2025 (13,353 company-years, 114
bankruptcies), checked against the saved scores, and applied to altered copies of the test rows.
Calibrators and 5% thresholds come from 2015-2021 and are not moved.

## A. Missing inputs

- Remove each of: operating cash flow, capex, receivables, long-term debt, inventory, payables,
  total liabilities, interest expense, the whole previous year.
- Combinations: the four optional fields named in the brief; all six fields the application does not
  require; required fields only with no previous year.
- Random removal of each current input except total assets with probability 20, 40, 60% (5 seeds).
- Natural blanks in the source are reported separately from deliberate removal and from fields the
  application does not store.
- **Tolerable** removal means, for the application CatBoost: PR-AUC loss under 10%, recall loss under
  5 points, alert-rate change under 1 point, and under 10% of previous alerts lost.

## B. Currency

- Compare the application CatBoost with and without `ln(total assets in USD)`: selection years, later
  years, companies apart. Same setting, no tuning.
- **Size helps** only if the paired 95% interval of the PR-AUC gain is above zero both in the later
  years and companies apart. Only then is a size model saved as a second candidate and the reserved
  reports scored with it (no outcomes).
- Unit handling is tested on amounts restated into INR and EUR with month-end Federal Reserve rates
  at the statement date. This tests arithmetic, **not** performance on Indian or European companies.

## C. Periods

Measure what happens if monthly or quarterly amounts are fed as annual; define and test a
12-month aggregation that uses only months ended by the prediction date. No monthly data with
outcomes exists, so aggregation cannot be validated against bankruptcies.

## D. Groups

Out-of-time predictions by size, industry, year, completeness, year-end month and history. A group is
assessed only with 20 or more bankruptcies. Two stress tests: train without one industry and test on
it; train without companies under USD 100m and test on them.

## Not done

No new dataset search: no compatible labelled set for Indian or private companies is known from the
earlier [dataset work](../supervised-research/dataset-expansion/README.md), and one with a different
insolvency definition could not be merged.
