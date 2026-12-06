# Currency normalization

## Rates

Month-end values of the Federal Reserve H.10 daily series, January 2009 to September 2026, in
`fx-month-end.csv` (made by `fx_month_end.py`, which names the source pages):
[rupees per US dollar](https://www.federalreserve.gov/releases/h10/hist/dat00_in.htm) and
[US dollars per euro](https://www.federalreserve.gov/releases/h10/hist/dat00_eu.htm).
The rate used is that of the **statement's period-end month**. A month outside the table raises an
error; no current or nearby rate is substituted (`inputs.py`).

## Does company size help?

Application CatBoost with and without `ln(total assets in USD)`, same setting, no tuning. The training
data is already in US dollars (assumed; the source has no currency column).

| Data | PR-AUC without → with | Gain, 95% | Recall | Alert rate | Brier |
|---|---|---|---|---|---|
| 2015-2021 | 0.059 → 0.077 | +0.018 (0.004 to 0.039) | 0.37 → 0.43 | 5.0% → 5.0% | 0.00667 → 0.00661 |
| 2022 to March 2025 | 0.054 → 0.067 | +0.013 (**−0.001** to 0.039) | 0.41 → 0.53 | 7.5% → 7.9% | 0.00829 → 0.00824 |
| Companies apart | 0.083 → 0.120 | +0.037 (0.020 to 0.055) | | | |

Calibration error: 0.0012 → 0.0007 (selection), 0.0020 → 0.0015 (later). The highest-risk group still
predicts more than occurs (12.2% against 9.7% later). A constant guess has Brier 0.00846 later.

**Verdict under the rule fixed beforehand: not established.** The rule needed the later-years
interval above zero as well; it reaches −0.001. No size model was saved and none was scored on the
reserved reports.

It is nonetheless the most promising single addition: with size, the application model is level with
the 41-feature model later (0.067 against 0.065) and close on unseen companies (0.120 against 0.126).
Taking it further would be a new, separately registered experiment.

## What goes wrong if units are mishandled

Amounts of the same US companies restated into rupees or euros. **This tests arithmetic only. These
are not Indian or European companies, and nothing here shows the model works for them.**
Size model, 2022 to March 2025:

| Case | PR-AUC | Alert rate | Previous alerts lost |
|---|---|---|---|
| US dollars as reported | 0.067 | 7.9% | |
| Restated and converted back at the statement-date rate | 0.067 | 7.9% | 0% |
| **Rupees fed without conversion** | 0.046 | **11.2%** | 10% |
| Rupees converted at the September 2026 rate | 0.070 | 7.6% | 5% |
| Euros fed without conversion | 0.070 | 7.8% | 2% |
| Euros converted at the September 2026 rate | 0.067 | 8.0% | 0.3% |

The first conversion row is exact by construction and checks the code. A wrong-date rate changes which
companies are alerted even where the totals look similar. The full-feature model behaves the same way
(unconverted rupees: alert rate 8.4% → 11.2%).

**The saved application-compatible models use only ratios, flags and changes, so currency does not
affect them at all.** That holds only if all amounts of a company, including the previous year, are in
one currency and unit.
