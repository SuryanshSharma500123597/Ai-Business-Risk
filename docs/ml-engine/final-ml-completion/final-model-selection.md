# Final model selection

## Conclusion: **3. Insufficiently reliable; keep research-only.**

No candidate is recommended for the application. For the 2027 test, the two pre-registered models stay
as they are: **application-compatible CatBoost** (the only form the application could ever feed) and
full-feature CatBoost (the reference).

## Comparison

2022 to March 2025 (13,353 company-years, 114 bankruptcies; previously examined). Each model uses its
own threshold fixed at a 5% alert rate on 2015-2021.

| | Full CatBoost | App CatBoost | App Random Forest | App HistGB | App Logistic | App risk score | Warning signs |
|---|---|---|---|---|---|---|---|
| PR-AUC | 0.065 | 0.054 | 0.056 | 0.051 | 0.043 | 0.032 | 0.023 |
| ROC-AUC | 0.881 | 0.866 | 0.837 | 0.866 | 0.778 | 0.698 | 0.766 |
| Recall | 0.53 | 0.41 | 0.32 | 0.54 | 0.32 | 0.19 | cannot alert 5% |
| Precision | 0.053 | 0.047 | 0.041 | 0.042 | 0.039 | 0.035 | |
| Brier (constant 0.00846) | 0.00827 | 0.00829 | 0.00831 | 0.00829 | 0.00834 | 0.00842 | 0.00839 |
| Calibration error | 0.0022 | 0.0020 | 0.0014 | 0.0044 | 0.0022 | 0.0018 | |
| Alert rate | 8.4% | 7.5% | 6.5% | 10.8% | 7.0% | 4.7% | |
| False-positive rate | 8.1% | 7.2% | 6.3% | 10.4% | 6.8% | 4.6% | |
| Missed of 114 | 54 | 67 | 78 | 53 | 77 | 92 | |
| False alerts per true alert | 18 | 20 | 23 | 23 | 24 | 27 | |
| PR-AUC, companies apart | 0.126 | 0.083 | 0.070 | 0.084 | 0.043 | 0.019 | 0.016 |
| Alerts lost, 20% of inputs removed | 30% | 48% | 47% | 49% | 62% | | |
| Currency | depends on size: needs correct conversion | unaffected | unaffected | unaffected | unaffected | ratios | ratios |
| One company, median ms | 27 | 23 | 67 | 30 | 23 | in the app | trivial |
| Model file | 0.19 MB | 0.19 MB | 4.8 MB | 0.34 MB | 0.01 MB | none | none |
| Application can supply inputs | **no** | annual only | annual only | annual only | annual only | yes | yes |
| Frozen rules of its experiment | research-only | some signal, not reliable | not the chosen one | not the chosen one | not the chosen one | baseline | baseline |

The risk score and warning signs are comparisons, not bankruptcy predictors; the score ran without net
income and EBIT. The application figures come from `application-compatible/`, the full ones from
`final-model/`.

## Why the higher PR-AUC does not make the full model the choice

It needs retained earnings and other values the application does not store, and loses recall (0.53 to
0.40) without them. It also depends on company size in US dollars.

## Why application CatBoost rather than another application model

It was chosen by the rule fixed before training. Its lead over Random Forest and HistGradientBoosting
over time is not established, and HistGradientBoosting finds more bankruptcies only by alerting far
more (10.8%). Cost does not separate them.

## The cost of false alerts

Per 1,000 company-years in the later period:

| | Alerts | True | False | Missed |
|---|---|---|---|---|
| Full CatBoost | 84 | 4.5 | 80 | 4.0 |
| App CatBoost | 75 | 3.5 | 71 | 5.0 |

Acting on the application model's alerts pays off only if **catching one bankruptcy is worth more than
about 20 false alarms** (full model: 18). Net benefit per 1,000 for app CatBoost: −3.6 if it is worth
10 false alarms, 0.0 at 20, +1.5 at 35, +2.1 at 50. No cost figures for this application or its users
exist, so no value can be claimed.

Calibration is only slightly better than a constant guess, and the top group overstates risk. A shown
probability would not be dependable.
