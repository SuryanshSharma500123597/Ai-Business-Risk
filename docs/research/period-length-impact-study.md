# Period-length impact study (diagnostic)

**Date:** 2026-12-03. **Code studied:** risk engine and synthetic generator as committed at `d5f1057`.

> **This is a diagnostic comparison only. The current frozen application formulas remain unchanged. This study
> authorises no implementation, formula, threshold, weight or architecture decision.** The "alternative" values
> below are research calculations; the application does not produce them.

## Summary

- Several formulas divide a **balance** (or an annual amount) by **one period's flow**, or use a one-period flow in
  a model calibrated on annual statements. That is consistent for annual data and not for monthly data.
- **Eleven metrics are affected, not eight.** Phase 2 listed DSO, DIO, DPO, cash conversion cycle, debt/EBITDA, ROA,
  ROE and rate sensitivity. Code reading for this study adds **DSCR, the Altman Z-score and the receivable trend**.
- On 810 synthetic monthly companies, the period-consistent calculation lowered **every** composite score (median
  change -8.6 points) and changed the overall risk category of **150 companies (18.5%)**.
- Under the current calculation, several metrics give almost every company the same score.
- The ordering of companies is largely preserved (rank correlation 0.98). **Absolute values, categories and
  metric-level statements on monthly data are materially affected.**

## 1. Formulas

`k` = periods per year (monthly 12, quarterly 4, annual 1). `x_P` = a flow of the latest period. Balances are
closing balances in both calculations.

| Metric (dimension) | Current (frozen) | Period-consistent alternative | Why |
|---|---|---|---|
| DSO (credit) | receivables / revenue_P x 365 | receivables / (revenue_P x k) x 365 | 365 days needs a year of revenue |
| DIO (operational) | inventory / cogs_P x 365 | inventory / (cogs_P x k) x 365 | same |
| DPO (operational) | payables / cogs_P x 365 | payables / (cogs_P x k) x 365 | same |
| Cash conversion cycle (operational) | DSO + DIO - DPO | same, from the corrected parts | inherits the parts |
| Debt/EBITDA (financial strength) | total_debt / EBITDA_P | total_debt / (EBITDA_P x k) | debt is a balance; the usual convention is annual EBITDA |
| ROA (financial strength) | net_income_P / total_assets | net_income_P x k / total_assets | return is per year |
| ROE (financial strength) | net_income_P / equity | net_income_P x k / equity | same |
| Rate sensitivity (market) | total_debt x floating_share x 0.01 / EBITDA_P | same numerator / (EBITDA_P x k) | numerator is already **a year's** extra interest |
| DSCR (financial strength) | EBITDA_P / (interest_P + st_debt) | EBITDA_P x k / (interest_P x k + st_debt) | st_debt is a balance, taken as principal due within a year |
| Altman Z (credit) | X2 = NI_P/TA, X3 = EBIT_P/TA, X5 = revenue_P/TA | the same three with k x flows; X1 and X4 unchanged | the coefficients were estimated on annual statements |
| Receivable trend (credit) | slope of (receivables/revenue_P x 365) per period, x 12 | slope of the corrected DSO per period, x 12 | the x 12 is right for monthly data; the DSO level is not |

**The effect is not a uniform factor of 12.** For monthly data, days metrics and debt/EBITDA divide by 12 and ROA and
ROE multiply by 12, but DSCR changes non-linearly (its denominator mixes a flow and a balance) and Altman Z changes
only in three of its terms.

**Not affected on monthly data:** gross, operating and net margin and interest coverage (flow over flow from the same
period); debt/equity and the liquidity ratios (balance over balance); cash runway (monthly burn); revenue volatility
(annualised with the square root of 12); concentration, exposure, opex and macro metrics.

**Evidence that annual flows are the intended basis** (not stated in the frozen specification, which says only
"period"): the digital twin computes working-capital days with a 30-day month; the synthetic generator sizes debt
as a multiple of *annualised* EBITDA; and a comment in `backend/simulation/twin.py` calls the engine's DSCR proxy
correct "for a historical annual period".

## 2. Method, assumptions and incomplete periods

**Population.** 810 synthetic companies, 24 monthly periods each: 3 sectors x 3 health states x 3 concentration
profiles x 30 seeds, medium size, no injected anomalies, seeds 30001-30811. Seed 30079 was replaced (see
section 7). The five canonical fixtures (seeds 1001-1005) were also run; three are shown in section 6. All data was generated in memory.

**Scoring.** The frozen engine, anchors, weights (1/7) and severity bands (25 / 50 / 75) were used unchanged, with no
market or macro inputs, as the application runs it. Only the eleven affected metric results were replaced; each
dimension and the composite were then re-aggregated with the engine's own functions. Re-aggregating the unchanged
metrics reproduced the official composite for every company.

| Variant | Definition |
|---|---|
| **A, period-scaled** (primary) | latest period's flows x 12. Changes only the time basis |
| **B, trailing 12 months** | flows summed over the last 12 months (receivable trend as in A) |
| D, calendar days | flows x 365 / days in that period, instead of x 12 |
| E, Altman X2 unscaled | as A, but net income stays monthly inside Altman, where the code uses it as a stand-in for retained earnings (a balance) |
| A8, Phase 2 list only | as A, but only the eight metrics Phase 2 listed |

**Incomplete periods.**

- A needs only the latest period, and assumes it is a **complete** month. It is not valid for a part month.
- B needs 12 months with the field present. If not, it is not computed: nothing is filled in or extrapolated. All
  810 companies had 24 consecutive months; the study script does not itself check for calendar gaps.
- A missing field stays missing in every variant.
- Zero and negative flows keep the frozen edge-case scores. Summing 12 months can change the sign of a flow compared
  with the latest month alone.

## 3. Metric results (810 companies)

Median value, mean 0-100 score, and share of companies scored High or Critical (50 or more).

| Metric | Median: current / A / B | Mean score: current / A / B | High or above: current / A / B |
|---|---|---|---|
| DSO (days) | 455.6 / 38.0 / 38.9 | 84.6 / 30.5 / 31.3 | 100% / 1.7% / 4.9% |
| DIO (days) | 700.2 / 58.4 / 63.0 | 57.8 / 34.9 / 37.1 | 66.7% / 2.0% / 13.6% |
| DPO (days) | 495.6 / 41.3 / 44.6 | 50.0 / 32.7 / 31.0 | 100% / 6.9% / 5.1% |
| Cash conversion cycle (days) | 364.7 / 30.4 / 34.4 | 88.9 / 40.2 / 41.9 | 99.5% / 33.2% / 34.6% |
| Debt/EBITDA | 31.2 / 2.60 / 2.68 | 85.5 / 38.8 / 40.1 | 100% / 34.8% / 35.1% |
| ROA (%) | 0.28 / 3.38 / 3.24 | 77.0 / 52.3 / 53.2 | 100% / 53.1% / 56.5% |
| ROE (%) | 0.58 / 6.91 / 6.46 | 77.1 / 56.0 / 56.6 | 99.0% / 62.6% / 63.6% |
| Rate sensitivity (% of EBITDA) | 15.94 / 1.33 / 1.43 | 72.8 / 25.3 / 25.6 | 85.3% / 5.3% / 5.9% |
| DSCR | 0.10 / 0.95 / 0.90 | 95.0 / 64.0 / 65.5 | 100% / 65.9% / 66.8% |
| Altman Z | 1.71 / 2.73 / 2.67 | 45.0 / 27.4 / 27.7 | 44.4% / 17.7% / 17.8% |
| Receivable trend (days/year) | 0.0 / 0.0 / 0.0 | 25.0 / 25.0 / 25.0 | 0% / 0% / 0% |

The receivable trend is flat here because the generator holds collection days constant; the population cannot test it.
It does change in the fixture with an injected receivables spike (section 6).

**Loss of discrimination under the current calculation** (share of companies on the single most common score):

| Metric | Current | A |
|---|---|---|
| DSCR | 100% score 95 | 37.2% score 95 |
| DPO | 100% score 50 | 2.0% |
| Debt/EBITDA | 96.5% score 85 | 33.1% |
| Cash conversion cycle | 93.1% score 90 | 18.8% |
| DSO | 91.4% score 85 | 33.3% |
| DIO | 66.7% score 75 | 33.3% |
| Rate sensitivity | 49.5% score 85 | **72.1% score 20** |

The last row runs the other way: after correction most companies sit at the lowest rate-sensitivity score.

Per company, 6.2 of the eleven metrics on average cross the "High" line (50) in one direction or the other. Counting
all metrics, the mean number scored High or above falls from 13.6 to 7.5.

## 4. Dimension and composite results

| Dimension | Mean score: current / A / B | Companies whose severity band changes (A) |
|---|---|---|
| Credit | 46.3 / 28.4 / 28.6 | 613 (75.7%) |
| Financial strength | 64.6 / 50.8 / 51.3 | 461 (56.9%) |
| Market | 39.6 / 27.8 / 27.8 | 275 (34.0%) |
| Operational | 46.1 / 31.3 / 31.7 | 246 (30.4%) |
| Liquidity, concentration, macro | unchanged | 0 |

| Composite | Mean | Range | Low / Moderate / High / Critical | Category changes |
|---|---|---|---|---|
| Current | 43.17 | 30.2 - 57.9 | 0 / 708 / 102 / 0 | - |
| A | 34.84 | 21.2 - 51.2 | 57 / 744 / 9 / 0 | **150 (18.5%)** |
| B | 35.01 | 21.2 - 51.2 | 57 / 743 / 10 / 0 | 149 (18.4%) |
| D | 34.92 | 21.2 - 51.2 | 57 / 744 / 9 / 0 | 150 (18.5%) |
| E | 34.84 | 21.2 - 50.8 | 57 / 745 / 8 / 0 | 151 (18.6%) |
| A8 | 35.96 | 22.5 - 51.9 | 45 / 753 / 12 / 0 | 135 (16.7%) |

- Under A the change per company ranges from -11.35 to -2.87 points (median -8.61).
- Transitions under A: 93 High to Moderate, 57 Moderate to Low, 9 stay High, 651 stay Moderate. **None moved up.**
- A and B give a different category for only 1 company, so the result does not depend much on which alternative is used.
- The human-review trigger (composite above 85) was not reached by any company in any variant.

| Group | n | Mean composite: current / A | Category changes (A) |
|---|---|---|---|
| Healthy | 270 | 38.3 / 29.2 | 54 (20.0%) |
| Stable | 270 | 42.2 / 33.3 | 5 (1.9%) |
| Stressed | 270 | 49.0 / 42.0 | 91 (33.7%) |
| Manufacturing | 270 | 45.3 / 36.8 | 39 (14.4%) |
| Retail | 270 | 43.4 / 35.7 | 24 (8.9%) |
| Services/SaaS | 270 | 40.9 / 32.1 | 87 (32.2%) |

**Ordering.** Spearman correlation between current and A composites is 0.981. The share of (stressed, healthy) pairs
in which the stressed company scores higher is 0.965 currently and 0.991 under A (B: 0.990).

**Where the mean change of -8.33 points comes from (A):** DSO -1.93, rate sensitivity -1.70, cash conversion cycle
-1.16, debt/EBITDA -0.74, Altman -0.63, DIO -0.55, DSCR -0.49, DPO -0.41, ROA -0.39, ROE -0.34, receivable trend 0.

## 5. Check against known values

| Health state | Debt/EBITDA multiple built into the generator | Median, current | Median, A |
|---|---|---|---|
| Healthy | 1.2 | 14.4 | 1.2 |
| Stable | 2.6 | 31.2 | 2.6 |
| Stressed | 4.8 | 57.6 | 4.8 |

This agreement is expected by construction (the generator uses annualised EBITDA), so it confirms the arithmetic and
the generator's convention, not that either matches real companies.

Other checks:

- For the same 810 companies generated over 36 months, the **current engine on annual statements** gave the same
  values as variant B on the monthly statements (to 1e-9; 8,100 values compared, 0 differences; receivable trend excluded).
  So today the affected values depend on how often a company reports, not only on its finances.
- Independent hand formulas matched the engine's values for nine metrics under current and A (14,468 values, 0
  differences; 10 companies with non-positive equity follow the frozen edge case).

## 6. Representative examples

Values are shown as current / A / B, with the 0-100 score in brackets.

**Fixture 1001 (manufacturing, healthy).** Composite 39.2 / 29.3 / 29.5, Moderate in all three.
DSO 561 days (85) / 46.8 (37) / 48.5 (38). Debt/EBITDA 14.4 (85) / 1.20 (17) / 1.24 (17). DSCR 0.26 (95) /
2.37 (12) / 2.32 (13). Currently a healthy company is shown with critical leverage and debt service.

**Fixture 1002 (manufacturing, stressed).** Composite 49.9 / 42.8 / 42.6. DSCR 0.06 / 0.52 / 0.54 stays at score 95 in all
three. Debt/EBITDA 57.6 (85) / 4.80 (58) / 4.76 (57).

**Fixture 1005 (concentrated, with injected margin and receivable shocks).** Composite 51.1 **High** / 43.2
**Moderate** / 44.9 Moderate. Receivable trend 149 days per year (70) / 12.4 (44). Here A and B differ because the
12-month window includes the shock months: ROA 0.15% (79) / 1.81% (65) / -2.97% (89); debt/EBITDA 31.2 (85) /
2.60 (31) / 5.02 (60).

**Largest fall: seed 30680 (services, stable).** Composite 43.97 / 32.62 / 32.68. ROE 4.5% (66) / 53.8% (15);
cash conversion cycle 116 days (89) / 9.7 (20).

**Smallest fall, still a category change: seed 30528 (retail, stressed).** Composite 52.64 **High** / 49.77
**Moderate**. Some metrics get **worse** after correction: ROE -3.0% (84) / -35.9% (95), Altman Z 2.28 (21) / 0.93 (66).
The large improvements in the days metrics outweigh them in the composite.

## 7. Limitations and where the comparison is not valid

- **Synthetic data only.** No real company was assessed. The 18.5% depends on this population's mix and on how close
  scores sit to the band edges at 25 and 50; it is not an estimate for real businesses.
- **Anchors are not validated.** The alternative makes the units consistent. It does not show that the frozen anchor
  points are right, or that the alternative scores are accurate measures of risk.
- **Choices that remain judgement calls:** closing rather than average balances; treating all short-term debt as due
  within a year; annualising net income as the retained-earnings stand-in in Altman (variant E tests this); x 12
  rather than trailing 12 months for seasonal businesses.
- **x 12 is not valid** for part periods, one-off items in the latest month, or strongly seasonal months.
  **Trailing 12 months is not available** with under 12 months of data.
- **Quarterly and annual data were not studied.** From code reading only: quarterly data would need k = 4 above;
  separately, cash runway converts only annual burn to monthly, and revenue volatility and the receivable trend
  assume monthly periods.
- **Not assessed:** anomaly-detection features (several of these ratios are inputs), mitigation selection, stored
  analyses, real or manually entered data, and non-default weights.
- **Stress testing** uses the digital twin's own monthly calculations and does not recompute dimension scores, so
  stress KPIs and breach rules are outside this issue.
- **Related items found, not changed:** the Phase 2 warning and the known-defect note in the application list only
  eight metrics, not DSCR, Altman Z or the receivable trend. The synthetic generator rejects some seeds (30079 here):
  rounding leaves a concentration share of -0.0001, which fails validation.

## 8. Does this materially affect academic interpretation?

**Yes, for monthly data.**

- **Not defensible as measured:** statements about the level of any of the eleven metrics, the credit,
  financial-strength, market and operational scores, the composite score and its category. A monthly company's DSO of
  hundreds of days or debt/EBITDA of 31 is an artefact of the time basis, and any specialist finding or explanation
  built on it inherits the problem.
- **Partly defensible:** comparisons *between* monthly companies of similar sector and data frequency, since the
  ordering is largely preserved. Individual metrics with identical scores for nearly all companies (DSCR, DPO) carry no
  information at all.
- **Unaffected:** liquidity, concentration and macro dimensions, margins, interest coverage, and annual data.
- **Not comparable:** monthly-reporting and annual-reporting companies against each other under the current formulas.

A project report that presents results on monthly data should state this limitation and name the eleven metrics.
Determinism and reproducibility are not affected: the current scores are repeatable, but repeatable is not the same
as correctly scaled.

## Reproducing the figures

Script: [period_length_study.py](period_length_study.py). It runs offline with network connections disabled, imports
the engine and generator unchanged, writes no files and does not load application settings or `.env`.

```powershell
$env:PYTHONDONTWRITEBYTECODE=1; .\.venv\Scripts\python.exe docs\research\period_length_study.py
```

> **Diagnostic comparison only. The frozen formulas remain unchanged, and no implementation or architecture
> decision is authorised by this study.**
