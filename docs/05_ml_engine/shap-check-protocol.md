# Stage 3: check of the SHAP attributions against an independent estimate

**Written and fixed on 2026-12-03, before any comparison was run.** The owner approved running this check and its
three pass limits on 2026-12-03. The limits are a judgement made for this project, not an established standard.
Nothing in this document is changed after the run.

## Question

Are the application's SHAP attributions close enough to an independently computed Shapley estimate to be called
verified? This says nothing about whether an anomaly is real, or what caused it.

## What was already known

The application uses SHAP's `PermutationExplainer` with its default evaluation budget, so its values are a
sampling estimate. Values differ between seeds by up to about 2.2e-4 ([phase report §11](phase-report.md)). Some
synthetic columns vary only by rounding ([post-hoc notes](m4-post-hoc-notes.md)). No comparison between the
application's values and another estimate had been run or seen.

## Cases

- Nine synthetic companies, monthly, 24 periods, default size and settings. Seeds 40001 to 40009, assigned by
  sector (manufacturing, retail, services_saas) then health (healthy, stable, stressed). The M4 seeds are not used.
- Each company twice: without an injection, and with one injection starting at month 16 for 3 months. The type
  rotates by company: margin collapse 0.5, receivable spike 0.8, cost explosion 0.5.
- Every month that the application flags in those 18 series is checked. None is left out.

## The two sides

**Application:** the flagged months and drivers come from the node's own scoring function; all 27 values of a month
come from `attribute_row`. Its five drivers must equal the five largest of those values.

**Reference:** written for this check in `scripts/check_shap_attributions.py`, without using SHAP. The value of a
set of features is the mean model output over the background rows, with those features taken from the explained
month. The background is the application's: the first 50 scaled complete rows. The estimate averages marginal
contributions over 2,000 permutations (1,000 random ones and their reverses), seed 12345. Its value for the empty
set must equal the application's base value within 1e-9, or the run stops.

Before the run, the reference is tested against exact enumeration on small functions
(`backend/tests/unit/test_check_shap_attributions.py`).

## Pass limits

Features are ranked by absolute value, ties in column order. A flagged month passes only if all three hold:

1. each of the application's top 3 features is among the reference's top 5;
2. each of the application's top 5 has the same sign as in the reference;
3. for every feature, the absolute difference is at most 25% of the reference's largest absolute value.

**Verdict:** PASS only if every flagged month passes. Otherwise FAIL. A month explained by the fallback method, or
an error in any series, means the check does not pass.

## Running it

Run once: `python -m scripts.check_shap_attributions --run`. It writes `shap-check-results.json` here and refuses
to overwrite it. Every month is reported whatever the outcome. A rerun, or any change after seeing results, is
reported as such with both results.

## Limits

Synthetic data only; one model per series, as in the application; the reference is itself an estimate, and its
standard error is reported for each month.
