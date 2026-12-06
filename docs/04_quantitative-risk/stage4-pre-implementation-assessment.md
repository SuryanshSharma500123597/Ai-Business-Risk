# Stage 4 pre-implementation assessment: period basis of the risk indicators

Date: 2026-12-06. **Assessment only. No formula, weight, threshold, code, API, database or screen was
changed, and nothing here is approved for implementation.** Stage 4 is in progress; its gate has not
been audited.

Statements are marked **[V]** verified in code or by running it, **[R]** recommendation, **[A]**
assumption or judgement.

**Later on 2026-12-06:** the owner approved D1 to D6 and they were implemented as registry 2.0.0
([risk-engine.md §1a](../01_architecture/risk-engine.md), [before and after](stage4-reference-comparison.md)).
The text below describes the engine as it was before that change.

## Summary

- **[V]** The eleven metrics already listed are confirmed. They set a balance, a yearly amount or a
  yearly-calibrated model against **one period's flow**, on monthly and quarterly data.
- **[V]** The list is **not complete**. Found additionally: cash runway on quarterly data, revenue
  volatility on quarterly and annual data, receivable trend on annual data, and an unused-today
  inflation input that counts periods instead of months.
- **[V]** So annual data is **not** wholly unaffected, and the on-screen warning (eleven metrics,
  monthly and quarterly only) is incomplete.
- **[R]** Fix it in a new period-basis step inside the engine, using trailing twelve months, leaving
  the ratio calculators unchanged so the anomaly detector and digital twin are not disturbed.
- **[R]** Do not implement until the six decisions at the end are made.

## How this was checked

Code read: `backend/risk_engine/` (all metric modules, registry, engine), `backend/ml_engine/features.py`,
`backend/simulation/`, `backend/agents/`, `backend/data_engine/`, the frozen specification
[risk-engine.md](../01_architecture/risk-engine.md). The earlier
[period-length study](../research/period-length-impact-study.md) was rerun and reproduced (150 of 810
synthetic companies change category). New probes: [`stage4_period_probe.py`](../research/stage4_period_probe.py);
its current-engine scores equal the golden files. All data is synthetic.

**[V]** The frozen specification describes inputs only as "period". It does not say monthly or annual.
**[A]** That annual flows were intended is an inference (digital twin uses a 30-day month; generator
sizes debt on annualised EBITDA).

## 1. Audit of the affected indicators

`k` = periods per year (12, 4, 1). **Stock** = balance at a date. **Flow** = amount over a period.
M = monthly, Q = quarterly, A = annual. Score impact: mean metric score (0-100, higher is riskier)
for 810 synthetic monthly companies, current → period-consistent, and the part of the mean composite
change of −8.33 points it causes.

| # | Indicator (dimension) | Current formula **[V]** | Inputs: stock / flow | Why wrong off its period | Affected | Score impact (monthly) |
|---|---|---|---|---|---|---|
| 1 | DSO (credit) | receivables / revenue × 365 | receivables S; revenue F | 365 days against one period's sales | M, Q | 84.6 → 30.5; −1.93 |
| 2 | DIO (operational) | inventory / cogs × 365 | inventory S; cogs F | same | M, Q | 57.8 → 34.9; −0.55 |
| 3 | DPO (operational) | payables / cogs × 365 | payables S; cogs F | same; U-shaped bands | M, Q | 50.0 → 32.7; −0.41 |
| 4 | Cash conversion cycle (operational) | DSO + DIO − DPO | from 1-3 | inherits all three | M, Q | 88.9 → 40.2; −1.16 |
| 5 | Debt/EBITDA (financial strength) | total_debt / ebitda | debt S; EBITDA F | debt against one month's earnings | M, Q | 85.5 → 38.8; −0.74 |
| 6 | ROA (financial strength) | net_income / total_assets | income F; assets S | one period's return judged on yearly bands | M, Q | 77.0 → 52.3; −0.39 |
| 7 | ROE (financial strength) | net_income / equity | income F; equity S | same | M, Q | 77.1 → 56.0; −0.34 |
| 8 | Rate sensitivity (market) | total_debt × floating share × 1% / ebitda | debt S; EBITDA F | a **year's** extra interest over one period's EBITDA | M, Q | 72.8 → 25.3; −1.70 |
| 9 | DSCR (financial strength) | ebitda / (interest_expense + st_debt) | EBITDA, interest F; short-term debt S | one period's earnings against all debt due | M, Q; non-linear | 95.0 → 64.0; −0.49 |
| 10 | Altman Z (credit) | X2 = net_income/TA, X3 = EBIT/TA, X5 = revenue/TA, plus balance ratios | mixed | coefficients estimated on annual statements | M, Q | 45.0 → 27.4; −0.63 |
| 11 | Receivable trend (credit) | slope of per-period DSO × **12** | history | DSO level inflated; ×12 assumes monthly steps | M, Q (level); **Q, A (slope)** | unchanged in synthetic data (flat); changes with injected receivable shocks; annual probe: 0.74 vs 0.06 days/year |
| 12 | **Cash runway** (liquidity) | cash / burn; burn divided by 12 only if `annual` | cash S; operating cash flow F | quarterly burn read as monthly | **Q only** | probe: 4 months shown instead of 12 |
| 13 | **Revenue volatility** (market) | σ of period-to-period growth × **√12** | history of F | assumes monthly steps | **Q, A** | annual probe: 2.01 vs 0.58 (score unchanged there, both in lowest band) |
| 14 | **Inflation pass-through** (macro) | gross-margin change over the last 24 **periods** against 24-**month** CPI | history | 24 periods is 6 or 24 years | Q, A | none today: no macro series is connected |

Other observations **[V]**, outside this issue but relevant to Stage 4:

| Observation | Detail |
|---|---|
| Revenue volatility minimum | specification says ≥ 24 periods; code accepts 8 |
| Receivable trend window | specification says "12-mo slope"; code uses the whole history |
| Short-term obligation coverage | specification: cash / current liabilities; code uses short-term debt when present (balances, no period issue) |
| Altman X2 | net income stands in for retained earnings, which is a balance and is not stored |
| Margins, interest coverage | flow over flow of the same period: units are right, but one month can be seasonal or one-off |
| Not period-sensitive | liquidity ratios, debt/equity, concentration, exposures, opex rigidity, listed-market metrics |

**[V]** The same synthetic company scores differently by reporting frequency (seed 1002: monthly 42.6,
quarterly 41.1, annual 33.8; DSO 609, 203 and 51 days).

## 2. Options compared

| Option | What it does | Advantages | Disadvantages and limits |
|---|---|---|---|
| **A. Annualise the latest period (× k)** | latest flows × 12 or × 4 | needs one period; simple; fixes units | one-off or seasonal month is multiplied by 12; wrong for part periods; a run-rate, not a year |
| **B. Trailing twelve months (TTM)** | sum of the last k periods' flows | real amounts; smooths season; **[V]** equals the engine on annual statements to 1e-9 for the same companies | needs 12 months / 4 quarters with no gaps and the field in each; lags a sudden change |
| **C. Annual data only** | compute these only when frequency is annual | no assumption at all | removes eleven indicators for every manual user (entry is monthly) |
| **D. Period-aware constants** | keep one period but use 30.4 or 91 days, rescale bands | no summing | for ratios equals option A; rescaled bands would change frozen thresholds; hardest to explain |
| **E. Unavailable when data is insufficient** | no value, with the reason | never invents | **[V]** removal is not neutral: golden fixtures fall further (e.g. 42.5 → 29.9 against 33.9 with A) because the remaining metrics are lower, so risk can look smaller |

**[V]** Golden fixtures (monthly), composite: current / A / B / E-for-all-eleven
1001 42.5 / 32.9 / 33.1 / 30.8 · 1002 42.5 / 33.9 / 33.7 / 29.9 · 1003 44.1 / 35.2 / 35.8 / 33.1 ·
1004 42.6 / 34.3 / 34.5 / 30.8 · 1005 43.3 / 35.9 / 36.0 / 34.1. All stay Moderate.

**[V]** In 810 companies, A and B differ in category for only one; mean composite 43.17 → 34.84 (A),
35.01 (B); 150 (18.5%) change category, none upwards. Ordering is largely kept (rank correlation 0.98).

**Balances are never annualised** under any option: receivables, inventory, payables, assets, equity,
debt and cash stay as the latest closing figure.

## 3. Recommendation **[R]**

**Option B as the rule, option E when 12 months are not available.** No × k fallback for ratios.

| Indicator | Approach | Balance used | If history is insufficient |
|---|---|---|---|
| DSO | TTM revenue | latest receivables | unavailable |
| DIO, DPO | TTM cogs | latest inventory, payables | unavailable |
| Cash conversion cycle | from the three | | unavailable if any is |
| Debt/EBITDA | TTM EBITDA | latest debt | unavailable |
| ROA, ROE | TTM net income | latest assets, equity | unavailable |
| Rate sensitivity | TTM EBITDA; numerator unchanged | latest debt | unavailable |
| DSCR | TTM EBITDA / (TTM interest + latest short-term debt) | latest short-term debt | unavailable |
| Altman Z | TTM net income, EBIT, revenue for X2, X3, X5 | X1, X4 unchanged | unavailable |
| Receivable trend | keep per-period steps; DSO on flow × k; slope × k instead of × 12 | each period's receivables | existing 8-period rule |
| Cash runway | burn divided by months per period (1, 3, 12) | latest cash | unchanged |
| Revenue volatility | × √k instead of × √12 | | existing minimum |
| Inflation pass-through | select 24 **months**, not 24 periods | | unavailable |
| Margins, interest coverage | **leave as they are** | | |

Why the trend, runway and volatility differ: they describe changes over time or a monthly burn, so
the correction is the time step, not a yearly sum.

**[A]** Closing rather than average balances; all short-term debt due within a year; net income as the
retained-earnings stand-in. These are existing conventions or judgements, not validated.

**What B does not fix.** The score anchors are unchanged and **not validated** on annual figures. The
change makes units consistent; it does not show the resulting scores are accurate.

## 4. Expected changes (if approved)

### Risk engine

| Change | Where |
|---|---|
| New pure function building an "annual view" of the latest period (TTM flows, closing balances, contiguity check, reasons) | new module, e.g. `backend/risk_engine/period_basis.py` |
| Engine passes the annual view to the nine single-period calculators (and CCC) | `engine.py` |
| Step factor from frequency | receivable trend, revenue volatility |
| Months per quarter in the burn | cash runway |
| Basis recorded in each result's `inputs_used` (`ttm`, months used, or why unavailable) | engine |
| `REGISTRY_VERSION` 1.2.0 → 2.0.0; specification updated | `contracts.py`, `risk-engine.md` |
| Tool layer mirrors the same routing (it is documented as engine-exact, though unconnected) | `agents/tools/financial.py` |

**Keep the nine ratio calculators unchanged. This matters [V]:**

- `ml_engine/features.py` calls `calc_dso`, `calc_dio`, `calc_dpo`, `calc_ccc`, `calc_debt_to_ebitda`,
  `calc_roa`, `calc_roe`: **11 of the Isolation Forest's features** come from them. Changing the
  calculators would change anomaly scores, ML golden files, the M4 evaluation and the SHAP checks, and
  so reopen the Stage 3 gate.
- The digital twin calls `calc_dscr` with **monthly** EBITDA, interest and principal passed as
  `st_debt`. A calculator that annualised by itself would distort the twin's DSCR and its breach rules.

Consequence to accept: anomaly drivers will still show per-period ratios (e.g. a DSO in hundreds of
days on monthly data). Within one company the basis is consistent, so detection is not distorted by it,
but the screen should say so.

### Compatibility by input frequency

| Input | After the recommended change |
|---|---|
| Monthly, ≥ 12 consecutive | all computed on TTM |
| Monthly, < 12 or a gap in the last 12 | eleven unavailable; reason shown |
| Quarterly, ≥ 4 consecutive | computed on TTM; runway, volatility and trend use quarterly steps |
| Quarterly, < 4 | unavailable |
| Annual | ratios identical to today; volatility and trend change |
| Mixed frequencies | already refused for manual input **[V]**; the function should refuse them too |

### Missing historical periods

- A flow missing in any of the last k periods makes that TTM amount missing. Nothing is filled in or
  scaled up.
- A gap (non-consecutive period ends) breaks the window.
- Dimensions with removed metrics renormalise, as today. **[R]** Show how many metrics each dimension
  and the composite rest on, because a lower score may only mean less data (see option E).
- `backend/data_engine/normalize/periods.py` has gap detection to reuse; its `to_frequency` groups by
  calendar year and is **not** a trailing window.

### Backward compatibility

| Item | Effect |
|---|---|
| Stored analyses | keep their stored numbers and registry version **[V]**; **[R]** never recompute them |
| Comparing old and new | not comparable; **[R]** label the version in history and dashboard and do not draw trends across it |
| Golden risk files (5) | change; regeneration needs approval and a reviewed difference (`--regen-golden`) |
| Twin, stress and ML golden files | should not change; a test must prove it |
| API and database | no schema change expected; new reason strings and `inputs_used` content only |
| Frontend | `PeriodLengthNotice`, `TopIndicators`, glossary and specialist warnings become wrong and need rewording (separate approval) |
| Stored AI explanations | describe old values; leave as history |
| Academic documents | results and the known-defect text must be revised |
| Human-review trigger (composite > 85) | scores mostly fall; not reached in any studied case |

### Digital twin, stress tests and counterfactuals

- **[V]** None recomputes risk dimensions or the composite; the twin projects no balance sheet. With
  unchanged calculators, **stress KPIs, breach rules, counterfactual and minimum-change results do not
  change.**
- **[V]** The twin already works monthly (working-capital days with a 30-day month). After the change
  the engine's day metrics use 365 on a yearly flow (30.4 per month), about 1.4% apart. **[R]** Accept
  and document.
- **[V]** Separate defect: the twin checks only the **number** of periods, so 12 quarterly or annual
  periods are simulated as 12 months. **[R]** Refuse non-monthly input; decide with this work, since
  both are Stage 4 period handling.

### Testing requirements

1. Hand-calculated fixtures for each indicator, monthly, quarterly and annual.
2. Same company, three frequencies: TTM results equal the annual ones.
3. Boundaries: 11 vs 12 months, 3 vs 4 quarters, one gap, one missing field, mixed frequency, zero and
   negative TTM flows (sign can differ from the latest month), part periods.
4. Balances unchanged by the transformation.
5. Annual input: nine ratios identical to today.
6. Unchanged: ML features and goldens, SHAP tests, twin and stress goldens, counterfactual results.
7. Golden risk files regenerated once, difference reviewed.
8. Version labelling for old and new results; API contract and intelligence tests.
9. Rerun the 810-company study against the implementation and compare with variant B.
10. Full backend and frontend suites.

## 5. Decisions needed from the owner

| # | Decision | Recommendation |
|---|---|---|
| D1 | Basis for monthly and quarterly ratios | TTM (option B) |
| D2 | Under 12 months of data | unavailable, with coverage shown. Alternative: a labelled × k "run-rate", which keeps a number but multiplies one month |
| D3 | Include the three additional defects (runway, volatility, trend step) | yes |
| D4 | Revenue volatility minimum (24 vs 8) and trend window (12 months vs all) | align with the specification, as a separately listed change |
| D5 | New registry version, golden regeneration, no recomputation of history | yes |
| D6 | Refuse non-monthly data in the digital twin | yes |

Frontend wording changes would follow in a separately approved step.

## Not assessed

Real or manually entered company data; whether the anchors are right on any basis; non-default weights;
effects on mitigation wording or AI explanation text; PostgreSQL. The rest of Stage 4 (verifying each
ratio, the seven dimensions, cash-flow propagation, balance consistency and reproducibility of the
twin) has not been started.
