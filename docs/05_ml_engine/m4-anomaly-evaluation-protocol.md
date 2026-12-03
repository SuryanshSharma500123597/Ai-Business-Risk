# Stage 3 M4: anomaly-method evaluation protocol

**Status: FROZEN on 2026-12-03. Nothing in this document has been run.** Freezing does not authorise a run,
which needs a separate approval. The fingerprint is in [m4-protocol-freeze-record.md](m4-protocol-freeze-record.md).

## 1. Question

On new synthetic company series, how do the application's Isolation Forest and the rolling z-score / IQR
rule compare at finding injected anomalies, and how often does each flag a series that has none?

This measures behaviour on synthetic data only. It cannot show that either method finds real financial
problems, and an anomaly is not financial distress.

## 2. What was already known when this was written

The protocol is not blind. Before writing it we had seen:

- one in-sample result on a single 24-period company (phase report §10): Isolation Forest PR-AUC 0.525 and
  F1 0.727, rule PR-AUC 0.830 and F1 0.533;
- the rule flagging 83% of eligible periods on independent random numbers with 27 columns (phase report §6).

The series below use seeds that no earlier fixture or test uses.

## 3. Methods, unchanged

Neither method is tuned. No setting may change after results are seen.

| | Isolation Forest | Rolling rule |
|---|---|---|
| Code | `_impute_undefined_leverage`, `fit_isolation_forest`, `threshold_from_expected_rate` | `rolling_rule_baseline` |
| Settings | 200 trees, seed 42, expected flag rate 4/24 | window 12, minimum 8, z 3.0, IQR multiplier 1.5 |
| Input | the 27-feature frame after the application's leverage substitution | the same frame |
| Flag | negated decision value at or above the threshold | the rule's own flag |
| Ranking score | negated decision value | largest absolute z |

**The two methods do not see the same information.** Isolation Forest is fitted on the whole series, as in the
application, so it uses later periods when judging earlier ones. The rule uses earlier periods only. The
comparison therefore describes review of a finished series, not detection as data arrives.

## 4. Series

Generator: `generate_company`, monthly, medium size, default growth, concentration and seasonality.

- **Companies:** 3 sectors × 3 health states × 10 replicates = 90. Seeds 20001 to 20090, assigned in the order
  sector (manufacturing, retail, services_saas), then health (healthy, stable, stressed), then replicate.
- **Scenarios:** each company is generated 7 times with the same seed.

| Scenario | Injection | Magnitude |
|---|---|---|
| `clean` | none | none |
| `margin_mild`, `margin_strong` | `margin_collapse` | 0.2, 0.5 |
| `receivable_mild`, `receivable_strong` | `receivable_spike` | 0.4, 0.8 |
| `cost_mild`, `cost_strong` | `cost_explosion` | 0.2, 0.5 |

- **One clean series per company:** all seven scenarios share the identical underlying clean company series
  (same seed and settings, same random draws in the same order; an injection draws no random numbers). The
  generator does not edit a finished series: it applies the injection while building each affected month, to
  that month's margin, receivable days or operating-cost ratio, and the values derived from it follow. Every
  month outside the injection window is therefore identical in raw values to the `clean` scenario. Change and
  volatility features after the window can still differ, because they look back at injected months.
- Each injection lasts 3 months. One scenario has exactly one injection.
- **Lengths:** 36 months is the primary analysis. 24 months (the application default) is a secondary one.
- **Start month** (1-based): `13 + (seed mod 18)` for 36 months, `13 + (seed mod 7)` for 24 months.

That is 630 series for each length.

## 5. Which periods count

Both methods are measured on the same periods: month 9 onwards, with a complete feature row.

- A **complete feature row** is a row in which all 27 feature columns hold a value (none is missing), in the
  frame returned by `build_feature_frame` after the application's leverage substitution. A substituted
  `debt_to_ebitda` counts as a value.
- A period is **eligible** when it is month 9 or later in period order (month 1 is the first) **and** its row
  is complete.
- Eligibility is decided once for each generated series, from that frame alone, before either method's output
  is looked at. The identical set of eligible periods is then used for both methods and for every measure,
  including labels and clean-series shares. It can differ between a company's scenarios.
- Eligibility only limits what is measured. Each method still receives its input as in §3: Isolation Forest
  is fitted on all complete rows, including any before month 9, and the rule's history includes whatever
  values earlier rows hold.

Month 9 is the
first month at which the rule can flag anything. At first it can use only the base ratios: the change columns
join at month 10 and the volatility columns at month 16, once each has 8 earlier values.

A period is labelled anomalous when the injection is active in that month. Periods just after an injection
are labelled normal, even though change features can still react there.

Any period removed for an incomplete feature row is counted and reported, with how many were labelled. A
series that raises an error is reported and never dropped silently. If any series errors, the verdict in §8
is not given until the cause is understood and recorded. An injected series in which no injected month is
eligible has no defined recall or PR-AUC: it is treated in the same way as a series that raises an error.

## 6. Measures

**Injected series**, per series, then averaged with equal weight per series:

- precision, recall, F1 and false-positive rate at each method's own flag;
- PR-AUC of the ranking score;
- event detected: at least one flag inside the injection window;
- delay: months from the start of the injection to the first flag inside it, over detected events;
- share of false flags that fall in the 2 months after the injection.

**What PR-AUC covers for the rule:** its ranking score is the largest absolute Z-score of the period, and
nothing from the IQR test. PR-AUC therefore does not fully represent IQR-only flags: such a period has a score
below the Z threshold of 3.0 and can rank below a period the rule did not flag. Those flags do count in the
measures taken at the rule's own flag. This also applies to the PR-AUC difference used in §8.

**Clean series:**

- share of eligible periods flagged;
- share of series with at least one flag.

**Reference point:** the share of labelled periods is reported beside precision and PR-AUC. A method that flags
at random has about that precision.

Results are given overall and by scenario, sector and health. Only the overall figures in §8 decide anything;
the breakdowns are descriptive.

Isolation Forest flags about one sixth of the periods it is fitted on, whether or not anything is wrong. Its
clean-series result is therefore expected to be near that share and is reported as a property of the design.

## 7. Uncertainty

For each difference (Isolation Forest minus rule): a 95% percentile interval from 10,000 bootstrap resamples
of the **90 companies**, keeping all of a company's scenarios together, with random seed 42.

Resampling is **paired by company ID** (the company's seed, 20001 to 20090). A drawn company brings all seven
of its scenarios, with both methods' results for each, so the two methods are always compared on the same
series. Scenarios and methods are never resampled separately.

## 8. Verdict, fixed in advance

Primary analysis: 36 months, the six injected scenarios pooled.

| Verdict | Condition |
|---|---|
| Isolation Forest better | the intervals for the F1 difference **and** the PR-AUC difference are both entirely above 0, and its share of flagged periods on clean series is not higher than the rule's |
| Rule better | both intervals are entirely below 0, and the rule's clean-series share is not higher than Isolation Forest's |
| No clear winner | anything else |

No verdict changes the application automatically. Isolation Forest stays the main detector, labelled
experimental and off by default, until the owner decides otherwise after reading the report. A good result
here is not a reason to remove the experimental label, because the data are synthetic.

## 9. Limitations that will be stated in the report

- The anomalies are simple step changes made by this project's own generator.
- Three anomaly types, one at a time, one length of 3 months.
- No real company data, so no claim about real-world detection.
- The unequal information described in §3.

## 10. Running it (after separate approval)

1. Add `scripts/evaluate_anomaly_methods.py` and tests that use seeds outside 20001 to 20090.
2. Record the commit, library versions and SHA-256 of `baseline.py`, `models.py`, `features.py`,
   `synthetic.py` and the script.
3. Run once. No database, network or language-model use.
4. Write `m4-results.json` and `m4-evaluation-report.md` in this folder, reporting every measure above
   whatever the outcome.

Any change after freezing is written down as a deviation, with its reason, and shown in the report. A rerun
after seeing results is reported as a rerun, with both results.
