# Stage 3 M4: post-hoc notes

**Written after the results were seen (2026-12-03). Not part of the frozen protocol.** Nothing here changes
the [report](m4-evaluation-report.md), its figures or its verdict. The evaluation was not rerun.

## Some feature columns vary only by rounding error

The generator sets several ratios exactly: receivables, inventory and payables are fixed numbers of days of
revenue or cost, gross margin is fixed outside an injection, and total debt is a fixed multiple of annualised
EBITDA (except where that figure is held at its floor). The matching ratios therefore differ between months
only by floating-point rounding.

### How this was checked

Nine clean 36-month series, one per sector and health state, from seeds 30001 to 30009 (not the protocol's
seeds), prepared as in the protocol. A column counted as rounding-only when its largest value minus its
smallest was at most 1e-9 times the larger of 1 and its largest absolute value. Eligible periods: 249.

### What was found

| Column | Rounding-only in |
|---|---|
| `gross_margin`, `dso`, `dio`, `dpo`, `ccc`, `gross_margin_delta`, `dso_delta`, `gross_margin_rollvol`, `dso_rollvol` | 9 of 9 series |
| `debt_to_ebitda` | 6 of 9 series |

For the rolling rule, which treats any non-zero spread as real:

| Figure on these nine series | Value |
|---|---|
| Share of eligible periods flagged | 0.631 |
| Share of flagged periods flagged **only** by rounding-only columns | 0.204 |
| Share of all column breaches that came from rounding-only columns | 0.248 |
| Share of eligible periods flagged if those breaches are ignored | 0.502 |

## What this means for reading the result

- Part of the rule's false flags on this generator's data are rounding noise. Even without them it would
  flag far more than the 0.164 that Isolation Forest flagged on the protocol's clean series (a different set
  of series). Isolation Forest's figure is close to one sixth by design.
- The effect on F1 and PR-AUC, for either method, **was not measured**. Isolation Forest's own handling of
  these columns was not examined.
- It is not known whether the verdict would be the same on data without such columns.
- The gap between the methods should not be read as how they would compare on real company data.

**Detection of the injections.** `margin_collapse` and `receivable_spike` change a ratio that is otherwise
flat, which could make them unrealistically easy to find. The results do not show this: at 36 months
`cost_explosion` was found about as well as `margin_collapse`, and at 24 months the receivable scenarios were
the hardest for Isolation Forest. That both methods caught every injection in its first month at 36 months
is therefore not evidence about the flat columns.

## The application

The same applies to synthetic companies in the application, which uses Isolation Forest. In the Stage 3 M2
browser check (seed 1001, 24 months, no injection), the first flagged period listed `ccc`, `dso`,
`dso_rollvol`, `operating_margin_rollvol` and `debt_to_ebitda` as its top drivers. In data generated directly
with the same seed and settings, all of these except `operating_margin_rollvol` are rounding-only. The
application's stored copy of that company was not examined. Until this is resolved, an anomaly explanation
for a synthetic company can name differences that are only rounding.

This was not checked on real or manually entered data.

## Not done

No change was made to the generator, either method, the application or the protocol. Changing the generator
or a method and measuring again would need a new protocol, frozen before its run.
