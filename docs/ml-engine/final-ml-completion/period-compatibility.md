# Monthly and annual inputs

**Annual statements: usable through the API. Monthly statements: not reliably, today.**

## What the application does

| Route | Periods |
|---|---|
| Manual entry form | monthly only |
| Financials API | monthly, quarterly or annual; one frequency per company |
| Synthetic companies | monthly by default, annual possible |
| `to_frequency` in `backend/data_engine/normalize/periods.py` | aggregates monthly to annual; tested; no service calls it |

`to_frequency` sums flows only when every month has a value, takes balances from the last month, drops
incomplete or gapped buckets, and groups by **calendar year**. A company whose year runs April to
March would be split across two buckets and dropped unless it has full calendar years.

## Feeding monthly or quarterly figures as annual

Flows divided by 12 or 4, balances unchanged (a flat-year simulation, not real monthly data). 2022 to
March 2025, application CatBoost:

| Input | PR-AUC | Recall | Alert rate | Previous alerts lost | Quiet rows newly alerted |
|---|---|---|---|---|---|
| annual | 0.054 | 0.41 | 7.5% | | |
| monthly amounts as annual | 0.050 | 0.45 | 8.4% | 16% | 2.2% |
| quarterly amounts as annual | 0.050 | 0.42 | 7.7% | 14% | 1.3% |

Totals look similar, yet about one alert in six changes. HistGradientBoosting loses 38% of its alerts
from monthly input. **This must be refused, not tolerated.**

## A leakage-safe 12-month aggregation (research helper)

`inputs.trailing_year` builds one annual statement from the latest 12 consecutive months ended by the
prediction date: later months are never read, gaps or fewer than 12 months give nothing, a flow with
a missing month stays blank. It matches `to_frequency` on a calendar year (tested). The previous year
would be the 12 months before that window.

## Dates

- The model was trained to predict from the **annual report's filing date**, which came a median 61
  days after period end (5th to 95th percentile: 43 to 90).
- The application records period end only. "Within a year" would start from an unknown point, and
  figures entered long after the period carry a different meaning.
- Application figures may be unaudited or later revised; training used first-filed values.

## What cannot be shown

No monthly data with bankruptcy outcomes exists here, so aggregated monthly input **cannot be
validated**, however carefully it is added up. Monthly management accounts also differ from audited
annual reports (accruals, year-end adjustments).
