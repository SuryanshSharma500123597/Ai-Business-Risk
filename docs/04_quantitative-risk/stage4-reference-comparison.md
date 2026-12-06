# Stage 4: reference results before and after period-aware calculation

Generated 2026-12-06 from `stage4-reference-before.json` (engine 1.2.0) and
`stage4-reference-after.json` (engine 2.0.0), both made by `docs/research/stage4_snapshot.py`
from the same synthetic cases. Cells in the metric table are value / risk score.
Anomaly-detection feature fingerprints are identical before and after.

## Composite score by case

| Case | Before | After | Metrics changed |
|---|---|---|---|
| reference 1001 monthly 24 | 42.48 Moderate | 33.10 Moderate | 11 |
| 1001 monthly 36 | 42.69 Moderate | 33.03 Moderate | 11 |
| 1001 quarterly from 36 months | 41.22 Moderate | 33.33 Moderate | 12 |
| 1001 annual from 36 months | 33.34 Moderate | 33.34 Moderate | 0 |
| reference 1002 monthly 24 | 42.48 Moderate | 33.74 Moderate | 11 |
| 1002 monthly 36 | 42.65 Moderate | 33.10 Moderate | 11 |
| 1002 quarterly from 36 months | 41.08 Moderate | 33.84 Moderate | 12 |
| 1002 annual from 36 months | 33.83 Moderate | 33.83 Moderate | 0 |
| reference 1003 monthly 24 | 44.13 Moderate | 35.76 Moderate | 11 |
| 1003 monthly 36 | 42.82 Moderate | 34.52 Moderate | 11 |
| 1003 quarterly from 36 months | 40.79 Moderate | 34.50 Moderate | 12 |
| 1003 annual from 36 months | 34.54 Moderate | 34.54 Moderate | 0 |
| reference 1004 monthly 24 | 42.56 Moderate | 34.54 Moderate | 11 |
| 1004 monthly 36 | 42.93 Moderate | 34.58 Moderate | 11 |
| 1004 quarterly from 36 months | 40.81 Moderate | 34.60 Moderate | 12 |
| 1004 annual from 36 months | 34.47 Moderate | 34.47 Moderate | 0 |
| reference 1005 monthly 24 | 43.29 Moderate | 36.01 Moderate | 11 |
| 1005 monthly 36 | 42.92 Moderate | 35.14 Moderate | 11 |
| 1005 quarterly from 36 months | 40.88 Moderate | 35.03 Moderate | 12 |
| 1005 annual from 36 months | 35.04 Moderate | 35.04 Moderate | 0 |
| 1002 only 8 months | 42.56 Moderate | 30.94 Moderate | 12 |
| 1002 only 11 months | 42.59 Moderate | 30.94 Moderate | 12 |
| 1002 exactly 12 months | 42.56 Moderate | 33.92 Moderate | 12 |
| 1002 month missing inside last 12 | 42.48 Moderate | 30.30 Moderate | 12 |
| 1002 revenue blank in one of last 12 | 42.48 Moderate | 30.98 Moderate | 12 |
| 1002 annual 10 years generated | 33.33 Moderate | 33.66 Moderate | 2 |
| burning cash monthly | 37.00 Moderate | 32.98 Moderate | 2 |
| burning cash quarterly | 50.67 High | 34.95 Moderate | 2 |
| burning cash annual | 34.95 Moderate | 34.95 Moderate | 0 |

## Five reference companies: dimension scores (before → after)

| Dimension | 1001 | 1002 | 1003 | 1004 | 1005 |
|---|---|---|---|---|---|
| concentration | 22.96 → 22.96 | 24.30 → 24.30 | 32.07 → 32.07 | 23.45 → 23.45 | 28.91 → 28.91 |
| credit | 49.67 → 26.63 | 50.86 → 29.79 | 53.03 → 34.14 | 49.99 → 30.38 | 54.40 → 35.38 |
| financial_strength | 68.32 → 57.53 | 63.91 → 50.38 | 65.30 → 52.70 | 66.67 → 56.27 | 68.82 → 59.32 |
| liquidity | 13.86 → 13.86 | 17.55 → 17.55 | 13.15 → 13.15 | 13.82 → 13.82 | 13.15 → 13.15 |
| macro | 55.00 → 55.00 | 55.00 → 55.00 | 55.00 → 55.00 | 55.00 → 55.00 | 55.00 → 55.00 |
| market | 39.55 → 23.30 | 38.07 → 23.82 | 42.98 → 26.73 | 41.46 → 25.21 | 34.48 → 21.46 |
| operational | 48.02 → 32.44 | 47.69 → 35.33 | 47.39 → 36.50 | 47.56 → 37.62 | 48.29 → 38.85 |

## Five reference companies: every changed metric

| Company | Metric | Before | After |
|---|---|---|---|
| 1001 | roa | 0.18 / 78.5 | 1.99 / 63.4 |
| 1001 | roe | 0.31 / 79.0 | 3.46 / 69.2 |
| 1001 | debt_to_ebitda | 31.20 / 85.0 | 2.66 / 31.6 |
| 1001 | dscr | 0.12 / 95.0 | 1.08 / 76.2 |
| 1001 | rate_sensitivity | 18.38 / 85.0 | 1.57 / 20.0 |
| 1001 | dso | 561.41 / 85.0 | 47.87 / 37.9 |
| 1001 | receivable_trend | 0.00 / 25.0 | -0.00 / 25.0 |
| 1001 | altman_z_distance | 0.95 / 69.1 | 2.27 / 24.1 |
| 1001 | dio | 718.10 / 75.0 | 61.23 / 40.8 |
| 1001 | dpo | 601.66 / 50.0 | 51.30 / 22.9 |
| 1001 | ccc | 677.84 / 90.0 | 57.80 / 57.8 |
| 1002 | roa | 0.28 / 77.6 | 4.17 / 47.2 |
| 1002 | roe | 0.58 / 78.2 | 8.46 / 53.7 |
| 1002 | debt_to_ebitda | 31.20 / 85.0 | 2.60 / 31.0 |
| 1002 | dscr | 0.11 / 95.0 | 0.99 / 82.2 |
| 1002 | rate_sensitivity | 13.00 / 77.0 | 1.08 / 20.0 |
| 1002 | dso | 609.03 / 85.0 | 50.77 / 40.8 |
| 1002 | receivable_trend | 0.00 / 25.0 | 0.00 / 25.0 |
| 1002 | altman_z_distance | 0.69 / 77.4 | 1.88 / 37.4 |
| 1002 | dio | 804.19 / 75.0 | 67.03 / 44.7 |
| 1002 | dpo | 520.83 / 50.0 | 43.42 / 26.6 |
| 1002 | ccc | 892.38 / 90.0 | 74.39 / 69.6 |
| 1003 | roa | 0.25 / 77.9 | 2.44 / 59.7 |
| 1003 | roe | 0.48 / 78.5 | 4.64 / 65.5 |
| 1003 | debt_to_ebitda | 31.20 / 85.0 | 2.70 / 32.0 |
| 1003 | dscr | 0.14 / 95.0 | 1.19 / 65.8 |
| 1003 | rate_sensitivity | 16.08 / 85.0 | 1.39 / 20.0 |
| 1003 | dso | 684.76 / 85.0 | 59.34 / 49.3 |
| 1003 | receivable_trend | 0.00 / 25.0 | 0.00 / 25.0 |
| 1003 | altman_z_distance | 0.83 / 72.9 | 2.01 / 33.0 |
| 1003 | dio | 845.12 / 75.0 | 73.24 / 48.8 |
| 1003 | dpo | 548.80 / 50.0 | 47.56 / 24.1 |
| 1003 | ccc | 981.08 / 90.0 | 85.03 / 76.7 |
| 1004 | roa | 0.22 / 78.1 | 2.61 / 58.3 |
| 1004 | roe | 0.39 / 78.8 | 4.53 / 65.8 |
| 1004 | debt_to_ebitda | 31.20 / 85.0 | 2.70 / 32.0 |
| 1004 | dscr | 0.10 / 95.0 | 0.92 / 87.1 |
| 1004 | rate_sensitivity | 15.36 / 85.0 | 1.33 / 20.0 |
| 1004 | dso | 660.77 / 85.0 | 57.22 / 47.2 |
| 1004 | receivable_trend | 0.00 / 25.0 | -0.00 / 25.0 |
| 1004 | altman_z_distance | 0.93 / 69.7 | 2.12 / 29.0 |
| 1004 | dio | 872.86 / 75.0 | 75.59 / 50.4 |
| 1004 | dpo | 509.57 / 50.0 | 44.13 / 25.9 |
| 1004 | ccc | 1024.06 / 90.0 | 88.69 / 79.1 |
| 1005 | roa | 0.15 / 78.7 | 1.79 / 65.1 |
| 1005 | roe | 0.26 / 79.2 | 3.10 / 70.3 |
| 1005 | debt_to_ebitda | 31.20 / 85.0 | 2.65 / 31.5 |
| 1005 | dscr | 0.10 / 95.0 | 0.94 / 85.5 |
| 1005 | rate_sensitivity | 11.77 / 72.1 | 1.00 / 20.0 |
| 1005 | dso | 699.85 / 85.0 | 59.40 / 49.4 |
| 1005 | receivable_trend | 0.00 / 25.0 | 0.00 / 25.0 |
| 1005 | altman_z_distance | 0.96 / 68.8 | 2.14 / 28.3 |
| 1005 | dio | 906.84 / 75.0 | 76.96 / 51.3 |
| 1005 | dpo | 516.27 / 50.0 | 43.82 / 26.2 |
| 1005 | ccc | 1090.41 / 90.0 | 92.54 / 80.8 |
