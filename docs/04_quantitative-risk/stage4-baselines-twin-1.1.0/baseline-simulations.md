# Stage 4 baseline simulation reports

**All companies are SYNTHETIC** (generator seeds 1001–1005, 24 monthly periods). These are
software baselines, not forecasts and not validation against any real company. Amounts are
in each synthetic company's currency; horizon 12 months. Made by
`docs/research/stage4_baseline_simulations.py`; full figures in `baseline-simulations.json`.

- Versions on every result: registry 3.0.0, twin 1.1.0, stress 1.0.0, scenario 1.0.0.
- Runs: 40; repeated in the same process with identical output: 40; identical in a second process with another hash seed: all.
- Company input unchanged after the run: 40/40.
- All twin invariants held: 40/40.
- Largest relative gap between the twin's cash and a second implementation of the equations: 1.51e-16.
- Assumption fallbacks used on company 1002: base_rate.

## Normal operating conditions

Changes: `no changes`

| Company | Final cash: baseline | Final cash: stressed | Lowest cash | Lowest DSCR: baseline → stressed | Revolver draws | Funding-gap months | Breaches |
|---|---|---|---|---|---|---|---|
| 1001 | 12,758,916 | 12,758,916 | 12,687,848 | 0.70 → 0.70 | 0 | 0 | dscr_below_1_2 |
| 1002 | 14,660,697 | 14,660,697 | 14,107,653 | 0.60 → 0.60 | 0 | 0 | dscr_below_1_2 |
| 1003 | 15,691,267 | 15,691,267 | 14,777,927 | 0.78 → 0.78 | 0 | 0 | dscr_below_1_2 |
| 1004 | 11,733,504 | 11,733,504 | 11,733,504 | 0.55 → 0.55 | 0 | 0 | dscr_below_1_2 |
| 1005 | 17,348,240 | 17,348,240 | 17,348,240 | 0.59 → 0.59 | 0 | 0 | dscr_below_1_2 |

## Revenue decline

Changes: `{'revenue_change_pct': -20}`

| Company | Final cash: baseline | Final cash: stressed | Lowest cash | Lowest DSCR: baseline → stressed | Revolver draws | Funding-gap months | Breaches |
|---|---|---|---|---|---|---|---|
| 1001 | 12,758,916 | 13,726,215 | 13,726,215 | 0.70 → -1.77 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |
| 1002 | 14,660,697 | 20,595,768 | 19,285,403 | 0.60 → 0.11 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |
| 1003 | 15,691,267 | 19,281,604 | 19,114,325 | 0.78 → -1.15 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |
| 1004 | 11,733,504 | 22,136,192 | 17,693,423 | 0.55 → 0.11 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |
| 1005 | 17,348,240 | 24,853,764 | 24,351,921 | 0.59 → -1.09 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |

## Cost increases

Changes: `{'cogs_change_pct': 12, 'opex_change_pct': 8}`

| Company | Final cash: baseline | Final cash: stressed | Lowest cash | Lowest DSCR: baseline → stressed | Revolver draws | Funding-gap months | Breaches |
|---|---|---|---|---|---|---|---|
| 1001 | 12,758,916 | 5,599,438 | 5,599,438 | 0.70 → -0.18 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |
| 1002 | 14,660,697 | 8,140,405 | 8,140,405 | 0.60 → 0.28 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |
| 1003 | 15,691,267 | 8,219,456 | 8,219,456 | 0.78 → 0.23 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |
| 1004 | 11,733,504 | 4,079,892 | 4,079,892 | 0.55 → 0.06 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |
| 1005 | 17,348,240 | 7,603,162 | 7,603,162 | 0.59 → 0.09 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |

## Cash-flow deterioration

Changes: `{'ar_days_change': 45, 'revenue_change_pct': -10}`

| Company | Final cash: baseline | Final cash: stressed | Lowest cash | Lowest DSCR: baseline → stressed | Revolver draws | Funding-gap months | Breaches |
|---|---|---|---|---|---|---|---|
| 1001 | 12,758,916 | 11,842,589 | 6,141,433 | 0.70 → -0.90 | 0 | 0 | runway_below_6_months, dscr_below_1_2, interest_coverage_below_1_5 |
| 1002 | 14,660,697 | 17,408,721 | 8,499,438 | 0.60 → 0.44 | 0 | 0 | runway_below_6_months, dscr_below_1_2, interest_coverage_below_1_5 |
| 1003 | 15,691,267 | 16,755,840 | 8,016,873 | 0.78 → -0.37 | 0 | 0 | runway_below_6_months, dscr_below_1_2, interest_coverage_below_1_5 |
| 1004 | 11,733,504 | 17,360,536 | 6,959,284 | 0.55 → 0.41 | 0 | 0 | runway_below_6_months, dscr_below_1_2, interest_coverage_below_1_5 |
| 1005 | 17,348,240 | 20,952,551 | 10,893,969 | 0.59 → -0.43 | 0 | 0 | runway_below_6_months, dscr_below_1_2, interest_coverage_below_1_5 |

## Liquidity stress

Changes: `{'supplier_disruption_pct': 60, 'ar_days_change': 30}`

| Company | Final cash: baseline | Final cash: stressed | Lowest cash | Lowest DSCR: baseline → stressed | Revolver draws | Funding-gap months | Breaches |
|---|---|---|---|---|---|---|---|
| 1001 | 12,758,916 | 8,784,608 | 8,784,608 | 0.70 → -0.49 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |
| 1002 | 14,660,697 | 14,121,750 | 14,121,750 | 0.60 → 0.24 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |
| 1003 | 15,691,267 | 12,535,181 | 12,535,181 | 0.78 → -0.03 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |
| 1004 | 11,733,504 | 14,717,880 | 14,717,880 | 0.55 → 0.22 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |
| 1005 | 17,348,240 | 15,866,831 | 15,866,831 | 0.59 → -0.10 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |

## Debt-service pressure

Changes: `{'interest_rate_change_pp': 5, 'revenue_change_pct': -15}`

| Company | Final cash: baseline | Final cash: stressed | Lowest cash | Lowest DSCR: baseline → stressed | Revolver draws | Funding-gap months | Breaches |
|---|---|---|---|---|---|---|---|
| 1001 | 12,758,916 | 13,859,687 | 13,859,687 | 0.70 → -1.33 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |
| 1002 | 14,660,697 | 20,178,498 | 18,528,937 | 0.60 → 0.22 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |
| 1003 | 15,691,267 | 19,204,642 | 18,276,482 | 0.78 → -0.80 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |
| 1004 | 11,733,504 | 21,234,025 | 16,838,988 | 0.55 → 0.21 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |
| 1005 | 17,348,240 | 24,728,525 | 23,275,441 | 0.59 → -0.82 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |

## Combined stress

Changes: `{'revenue_change_pct': -20, 'cogs_change_pct': 10, 'interest_rate_change_pp': 2, 'commodity_price_change_pct': 15, 'ar_days_change': 10}`

| Company | Final cash: baseline | Final cash: stressed | Lowest cash | Lowest DSCR: baseline → stressed | Revolver draws | Funding-gap months | Breaches |
|---|---|---|---|---|---|---|---|
| 1001 | 12,758,916 | 11,165,824 | 11,165,824 | 0.70 → -1.83 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |
| 1002 | 14,660,697 | 17,962,299 | 16,615,262 | 0.60 → 0.05 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |
| 1003 | 15,691,267 | 16,469,131 | 16,314,621 | 0.78 → -1.20 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |
| 1004 | 11,733,504 | 19,442,389 | 14,921,267 | 0.55 → 0.02 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |
| 1005 | 17,348,240 | 21,876,403 | 20,976,988 | 0.59 → -1.14 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |

## Severe combined stress

Changes: `{'revenue_change_pct': -50, 'cogs_change_pct': 50, 'opex_change_pct': 50, 'interest_rate_change_pp': 5, 'ar_days_change': 60}`

| Company | Final cash: baseline | Final cash: stressed | Lowest cash | Lowest DSCR: baseline → stressed | Revolver draws | Funding-gap months | Breaches |
|---|---|---|---|---|---|---|---|
| 1001 | 12,758,916 | 4,284,794 | 4,284,794 | 0.70 → -2.90 | 0 | 0 | runway_below_6_months, dscr_below_1_2, interest_coverage_below_1_5 |
| 1002 | 14,660,697 | 14,948,924 | 14,201,979 | 0.60 → -0.41 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |
| 1003 | 15,691,267 | 8,700,686 | 8,700,686 | 0.78 → -1.97 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |
| 1004 | 11,733,504 | 17,841,589 | 13,115,929 | 0.55 → -0.81 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |
| 1005 | 17,348,240 | 13,071,721 | 13,071,721 | 0.59 → -1.93 | 0 | 0 | dscr_below_1_2, interest_coverage_below_1_5 |

## Boundary and invalid input (synthetic company 1002)

| Case | Outcome |
|---|---|
| exactly 12 months | accepted: 12 months, final cash 14,660,697, funding-gap months 0 |
| 11 months | rejected: InsufficientHistoryError - twin derivation needs >= 12 monthly periods (simulation.md §1 trailing-window rules); got 11. Annual and quarterly sources are not monthlyized by Phase 6. |
| 12 quarters | rejected: InsufficientHistoryError - stress testing needs monthly periods; the latest periods are quarterly |
| annual periods | rejected: InsufficientHistoryError - stress testing needs monthly periods; the latest periods are annual |
| one quarter among months | rejected: InsufficientHistoryError - stress testing needs monthly periods; the latest periods are monthly, quarterly |
| a month missing in the last 12 | rejected: InsufficientHistoryError - stress testing needs 12 consecutive months; there is a gap, overlap or part month among the latest periods |
| revenue blank in one month | rejected: ValueError - twin derivation requires 'revenue' for every trailing period; missing in period ending 2024-08-31 |
| total debt missing in latest month | rejected: ValueError - twin initial state requires total_debt in the period ending 2024-12-31; missing inputs are never imputed |
| cash missing in latest month | rejected: ValueError - twin initial state requires cash in the period ending 2024-12-31; missing inputs are never imputed |
| negative opening cash | rejected: ValidationError - 1 validation error for SimulationInitialState |
| zero debt | accepted: 12 months, final cash 26,887,188, funding-gap months 0 |
| no D&A, capex, tax, schedule or working capital | accepted: 12 months, final cash 26,796,870, funding-gap months 0 |
| revenue -50% (limit) | accepted: 12 months, final cash 18,473,186, funding-gap months 0 |
| revenue -60% (within 1.25x, clamped) | accepted: 12 months, final cash 18,473,186, funding-gap months 0 |
| revenue -70% (beyond 1.25x) | rejected: SCENARIO_OUT_OF_BOUNDS - scenario field 'revenue_change_pct' below allowed range |
| one-off cost far above cash | accepted: 12 months, final cash -999,940,572,260, funding-gap months 12 |
| negative one-off cost | rejected: SCENARIO_OUT_OF_BOUNDS - scenario field 'one_off_cost' below allowed range |
| not-a-number shock | rejected: VALIDATION_ERROR - scenario field 'revenue_change_pct' must be finite |
| unknown parameter | rejected: VALIDATION_ERROR - scenario schema violation: 1 validation error for ScenarioParams surprise_pct   Extra inputs are not permitted [type=extra_forbidden, input_value=5, input_type=int]     For further information visit https://errors.pydantic.dev/2.13/v/extra_forbidden |
| horizon 36 | accepted: 36 months, final cash 21,768,569, funding-gap months 0 |
| horizon 37 | rejected: VALIDATION_ERROR - scenario schema violation: 1 validation error for ScenarioParams horizon_months   Input should be less than or equal to 36 [type=less_than_equal, input_value=37, input_type=int]     For further information visit https://errors.pydantic.dev/2.13/v/less_than_equal |
| horizon 0 | rejected: VALIDATION_ERROR - scenario schema violation: 1 validation error for ScenarioParams horizon_months   Input should be greater than or equal to 1 [type=greater_than_equal, input_value=0, input_type=int]     For further information visit https://errors.pydantic.dev/2.13/v/greater_than_equal |
