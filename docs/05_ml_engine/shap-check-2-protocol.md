# Stage 3: second check of the SHAP attributions

**Written and fixed on 2026-12-06, before this check was run.** The project owner chose a second run on
new synthetic companies on 2026-12-06. Nothing in this document is changed after the run.

## Why there is a second run, and what was already known

The [first check](shap-check-protocol.md) compared 50 flagged months. All 50 were within the three
limits (largest difference 3.0% against a limit of 25%). Its verdict was nevertheless **FAIL**, because
one series had 9 complete rows, the application skipped detection as designed, and the protocol counted
that as an error. **So how close the values are was already known when this rule was written.** Only the
companies are new. The first result stands and is reported with this one.

## Unchanged from the first protocol

The question, the reference estimator and its settings, the application side, the three pass limits,
the nine-company design (each sector with each health, with and without one injection rotating over the
three types, 24 monthly periods), and the checking of every flagged month. The code imports these from
`scripts/check_shap_attributions.py` without changing it.

## Changed

| Item | Rule |
|---|---|
| Seeds | 50001 to 50009, not used before |
| A series the application skips because it has fewer than 10 complete feature rows | listed as skipped; **not** a failure. The row count is recomputed to confirm the reason |
| Any other error, including a skip for any other reason | the check does not pass |
| Minimum evidence | at least 40 flagged months compared, otherwise the check does not pass |

**Verdict:** PASS only if at least 40 months are compared, every one passes, and there is no error.
Otherwise FAIL. A month explained by the fallback method does not pass.

## Running it

Run once: `python -m scripts.check_shap_attributions_v2 --run`. It writes `shap-check-2-results.json`
and refuses to overwrite it. Every month is reported whatever the outcome. A further run or any change
after seeing results would be reported as such.

## Limits

As before: synthetic data only, one model per series, the reference is itself an estimate. A pass shows
that the application's attributions agree with an independent estimate; it does not show that a named
driver is meaningful or that a flag is a real problem.
