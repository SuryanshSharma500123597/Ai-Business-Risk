# Stage 4 gate audit: quantitative risk engine and digital twin

> **Stage 4 CLOSED by the owner on 2026-12-06, with recorded limitations** (registry 3.0.0, twin 1.1.0). See [closure](#closure). Everything between here and that section is the audit history and is kept as written.

Date: 2026-12-06. Engine: registry **2.0.0**, twin 1.0.0, uncommitted working tree on `d5f1057`.

> **Re-audit later on 2026-12-06 (registry 3.0.0): H1, H2 and H3 are fixed and the three failed rows now
> pass with limits.** See [the re-audit](#re-audit-registry-300) at the end. The text below is the first
> audit, of 2.0.0, kept as it was.

## Verdict: NOT READY TO PASS

- The written completion gate ("identical valid inputs produce reproducible financial calculations and
  simulation outputs") is **met**.
- The deliverable "verified quantitative risk engine" is **not met**: three High defects make some
  companies look safer than their data supports.

This audit changed no application code, formula, weight, threshold, schema or API. It is **not an
independent audit**: the assistant that implemented the period basis also ran it. All companies used are
**synthetic**.

## What "verified" means here

| Kind | Result |
|---|---|
| Software correctness (code does what it is written to do) | Supported by tests and by a second implementation, with the exceptions listed under defects |
| Mathematical correctness against the written specification | Mostly agrees; deviations listed below |
| Financial validity (are the bands and scores right about real risk) | **Not verified.** Bands are engineering thresholds; no real-company or outcome validation was done |

## Exit criteria

| Roadmap item | Result | Evidence and limits |
|---|---|---|
| Financial-ratio calculations | PASS | 1,380 values on 45 synthetic datasets (monthly, quarterly, annual; three sectors) matched a second implementation, 0 mismatches ([script](../research/stage4_gate_audit.py), [output](../04_quantitative-risk/stage4-gate-checks.json)); zero-input behaviour: H3, M1 |
| Liquidity and leverage | **FAIL** | H1, H2, H3 |
| Credit and distress | PASS with limits | Values matched; Altman edge case L1; cut-off question L4 |
| Market-risk, where applicable | PASS with limits | Exposure metrics matched. Listed-mode metrics (equity volatility, beta, VaR, ES) and series-based macro metrics have no data source in the app and were covered only by existing hand fixtures; L2 |
| Seven-dimension profile | PASS with limits | 315 dimension scores and 45 composites recomputed; M3 |
| Normalisation and severity bands | PASS (software) | 34 specification anchor rows equal the code; 1,290 interpolated scores and the 25/50/75 boundaries matched. `interest_coverage` and `dscr` have **no anchor row in the specification** (L2). Financial validity not verified |
| Deterministic calculations | PASS | Repeat evaluation identical on all 45 datasets; golden tests |
| Cash-flow propagation | **FAIL** | H1, H2. The twin's own cash recursion passes |
| Monthly simulation | PASS | 40 runs; second implementation of the cash recursion agreed to 1.5e-16 |
| Balance and consistency checks | PASS | Twin invariants 40/40; accounting identities (0.5%) block an analysis; negative cash is refused at manual entry. The twin projects no balance sheet |
| Baseline projections | PASS (software) | [Reports](../04_quantitative-risk/stage4-baselines/baseline-simulations.md) |
| Scenario propagation | PASS with limits | Shocks propagate by the written equations; reading of results: M2 |
| Output reproducibility | PASS | 40/40 identical on repeat, and identical in a second process with another hash seed |
| Deliverable: verified engine | **FAIL** | H1 to H3 open |
| Deliverable: verified twin | PASS with limits | M2, L5 |
| Deliverable: calculation tests | PASS | Backend suite below; no test covers H1 or H2 as a defect |
| Deliverable: baseline simulation reports | PASS | Produced by this audit |
| **Completion gate: reproducibility** | **PASS** | As above |
| Not verified | NOT VERIFIED | PostgreSQL, Postman/Newman, live Gemini, Docker, deployment, real-company data |

## Period basis (approved D1 to D6)

Checked against `period_basis.py`, its tests and the second implementation: monthly and quarterly flows are
summed over twelve consecutive months, annual flows are never multiplied, balances are the latest figures,
too little or gapped history gives "unavailable" with the reason, volatility needs 24 periods, receivable
trend needs 8 months within 12, and the twin accepts only 12 consecutive months. These match the decisions.

Margins and interest coverage still use the latest single period. They are ratios of two flows of the same
period, so length cancels, but one month can be unrepresentative. This was outside the approved list.

## Defects

None was fixed. "Existing" means it was there before the period-basis change.

### High

| Id | Defect | Impact | Recommended correction |
|---|---|---|---|
| H1 | `cash_runway_months` averages operating cash flow over **all** history (existing; the specification says "trend", with no window) | Probe: 30 good months, then 6 months burning 2.0m a month with 3.0m cash (about 1.5 months left) is reported as "runway not constrained", score 5 | Owner to set a window (for example the latest 12 months, consecutive); apply it in the period-basis layer |
| H2 | Operating cash flow never entered is read as zero, which gives the **safest** runway score (existing) | A company with no cash-flow data scores 5, the same as a cash-positive one. Not counted in "limited data" | Treat as unavailable |
| H3 | Other absent inputs are scored as low risk (existing): no FX or commodity data → 20; no supplier data → 10; no total debt → rate sensitivity 20; no interest and no short-term debt → DSCR 999, score 10; no inventory → overstated quick ratio | Manually entered companies get these by default. The browser check showed "FX Exposure Score 0, Low" as a factor of a company with no such data. Contradicts the safeguard that missing data must not make a company appear safer; the warnings cover only missing *history* | Treat each as unavailable and include it in coverage |

H1 to H3 change scores, so a correction needs a new registry version and regenerated reference files.

### Medium

| Id | Defect | Impact | Recommended correction |
|---|---|---|---|
| M1 | Operating loss with zero interest gives coverage 999, score 10 | A loss-making, debt-free company looks fully covered | Owner rule for negative EBIT |
| M2 | A stress can end with **more** cash than the baseline, because falling sales release working capital (recorded earlier as D-6-3) | Final cash was higher than baseline for revenue decline 5/5, debt-service pressure 5/5, cash-flow deterioration 4/5, combined 4/5. It can read as "stress helps" | Show the working-capital effect beside cash, or amend invariant 3 through change control |
| M3 | The macro dimension rests only on a fixed sector assumption | Every manufacturer scores 55 (High) on one seventh of the composite, whatever its data | Owner decision: exclude from the composite, or label it on the score itself |
| M4 | **Introduced by Stage 4.** The "Limited data" note does not wrap | At 375 px the dashboard company table scrolls sideways and the scores are pushed off screen ([screenshot](stage4-screenshots/05-phone-width-defect.jpg)). On desktop it is oversized | Let `.limited-data` wrap, in small body text |

### Low

- **L1** A company with no liabilities gets Altman Z −5, score 100 (worst). Zero COGS gives DPO 0, score 60.
- **L2** Code and specification differ: `opex_rigidity` is a fixed 0.5, not F/(F+v·Rev);
  `st_obligation_coverage` uses short-term debt before current liabilities; `equity_volatility` needs 60
  observations although §13 records 30; beta has no 252-day window; revenue volatility is the deviation of
  month-on-month changes; no anchor rows for `interest_coverage` and `dscr`; Altman uses one year's net income
  for retained earnings. For these the second implementation followed the code, so its agreement does not
  verify them against the specification.
- **L3** Concentration "double counting" wording is still awaiting an owner decision (risk-engine.md §7).
- **L4** The Z′ safe cut-off is 2.675, as specified. Published versions of the model commonly quote 2.90.
  Not checked against the source here.
- **L5** Twin: base rate is always 6%, the 200 bp revolver premium is not applied, the current-ratio breach is
  "unevaluable", dimension deltas are not computed. Negative opening cash raises an unhelpful internal
  validation error (not reachable through manual entry, which refuses it).
- **L6** Registry 2.0.0 exists only in the uncommitted working tree.

## Baseline simulation results

Synthetic seeds 1001–1005, 24 months, 12-month horizon, eight scenarios (40 runs). Full figures:
[report](../04_quantitative-risk/stage4-baselines/baseline-simulations.md).

- Versions stamped on results: registry 2.0.0, twin 1.0.0, stress 1.0.0, scenario 1.0.0. Assumptions and
  fallbacks are recorded per run.
- Company data unchanged after every run; all invariants held.
- With **no shock**, all five breach DSCR below 1.2 (lowest 0.55 to 0.78): the synthetic profiles are not a
  "healthy" reference.
- No scenario run needed a revolver draw or reached a funding gap: these companies hold much cash. The
  funding-gap path was exercised only by the extreme one-off-cost boundary case.
- Rejected as specified: 11 months, quarterly, annual, mixed, gapped, blank revenue, missing cash or debt,
  shocks beyond 1.25 times a bound, non-finite or unknown parameters, horizons 0 and 37. A shock within 1.25
  times a bound is clamped.

## Backward compatibility

| Check | Result |
|---|---|
| Stored pre-2.0 runs keep scores and warnings | PASS: test rewrites a stored run to the old shape; results are unchanged, old period notes appear |
| New analyses carry the new version | PASS: `registry_version` 2.0.0, `engine_version` `risk-engine/registry-2.0.0` |
| Old reference results reproducible | PASS: engine exported from `d5f1057` (1.2.0) reproduced all five reference composites exactly; its golden files equal the pre-change copies |
| Paused runs do not mix versions | PASS, see below |
| Future ML validation unchanged | PASS: 11 pre-registered files unchanged; `evaluate_future.py verify` still "PENDING: outcomes not mature". The engine is not among the registered files; its deterministic baseline will run on whatever engine is current, with single annual periods |

**Paused-run limitation: not a material risk. The earlier statement was wrong.** A paused run lives only in
memory (`MemorySaver`). Changing the engine needs a restart, and at startup
`recover_orphaned_analyses` marks every pending or running analysis failed. A run paused under 1.x therefore
cannot be resumed under 2.0. Covered by the existing restart tests.

One behaviour change: stress testing and what-if on an older analysis of quarterly data are now refused.
Stored stress results are not affected.

## Website check (real browser, temporary database)

Backend and frontend were run on separate ports against a new temporary SQLite database with three
synthetic companies; the owner's data was not used and no AI service was configured.

| Screen | Result |
|---|---|
| Dashboard and company list | Limited-data counts shown ([screenshot](stage4-screenshots/01-dashboard-limited-data.jpg)); M4 |
| Analysis with 8 months | Names all 11 unavailable indicators with reasons ([screenshot](stage4-screenshots/02-coverage-notice.jpg)) |
| Older run | Old warning shown ([screenshot](stage4-screenshots/03-older-run-notice-simulated.jpg)). **Simulated** by relabelling a stored run, so its "weights version" still reads 2.0.0 |
| History | Counts shown ([screenshot](stage4-screenshots/04-history-limited-data.jpg)) |
| Stress testing with 8 months | What-if refused with the reason |
| Scores against the API | Dashboard and dimension figures matched the API, to the shown precision |

Not checked in the browser: report page, comparison view, a completed stress run, other browsers.

## Tests

| Check | Result |
|---|---|
| Backend `pytest backend` | 2,125 passed, 2 skipped (`lightgbm` not installed; one test needs a special interpreter) |
| Frontend tests | 146 passed |
| TypeScript, ESLint | pass |
| Production build (temporary folder) | pass |
| Ruff check (`backend`, `scripts`, two audit scripts) | pass |
| mypy (`backend`) | pass, 286 files |
| Ruff format check | 103 files would be reformatted; not run, by instruction |

## Recommendation

Do not pass Stage 4 yet. Approve a corrective step for **H1, H2, H3 and M4**, decide M1 to M3, then re-audit
the failed rows. The remaining Low items can be accepted as recorded limitations. Stage 5 has not been started.

## Re-audit (registry 3.0.0)

The owner approved correcting H1 and the missing-input defects (H2, H3) and deferred M4: the website is not
meant for phones. M1 to M3 and the Low items were not in scope. Same caveat as above: not independent.

### Root causes

- **H1:** `period_basis` passed every period of the same frequency to the runway calculator, which takes a
  plain mean of all of them. The specification said "trend" and set no window.
- **H2, H3:** calculators substitute zero or "none" for an absent amount (`or 0.0`, `or {}`, `or []`). A
  zero exposure, debt or debt service is a favourable value, so absence scored as safety.

### Reproduced before, checked after

Synthetic seed 1002; [before](../04_quantitative-risk/stage4-defects-before-2.0.0.json),
[after](../04_quantitative-risk/stage4-defects-after-3.0.0.json),
[probe](../research/stage4_defect_probe.py). Runway shown as months / score.

| Case | 2.0.0 | 3.0.0 |
|---|---|---|
| 30 good months then 6 burning | not constrained / 5 | 1.5 / 95 |
| 10 good quarters then 2 burning | not constrained / 5 | 1.5 / 95 |
| Old burn, cash flow recovered | 3.0 / 90 | not constrained / 5 |
| Steady burn | 6.0 / 70 | 6.0 / 70 |
| Operating cash flow never entered | not constrained / 5 | not calculated |
| No FX, commodity, supplier data (composite) | 33.51 | 34.52 |
| No debt figures (composite) | 33.83 | 34.87 |
| No interest or short-term debt (composite) | 32.77 | 33.36 |
| No inventory (composite) | 32.18 | 32.09 |
| Complete data (composite) | 33.74 | 33.74 |

The five reference composites are unchanged (33.10, 33.74, 35.76, 34.54, 36.01). Of 29 earlier comparison
cases, four changed: three cash-burning companies without exposure data rose (32.98 to 44.96, 34.95 to
48.25 twice) and one with a missing month moved from 30.30 to 30.75. Anomaly features, the digital twin's
trajectories and all ratio calculators are unchanged.

### Re-audited items

| Item | Result | Evidence and limits |
|---|---|---|
| Liquidity and leverage | **PASS with limits** | Runway and absent-input regression tests ([tests](../../backend/tests/unit/test_stage4_corrections.py)); second implementation: 1,380 values, 0 mismatches ([output](../04_quantitative-risk/stage4-gate-checks-3.0.0.json)). Limits: M1, L2 |
| Cash-flow propagation | **PASS with limits** | Engine runway fixed. Twin cash recursion unchanged: 40 runs identical to 2.0.0 apart from version and hash ([baselines](../04_quantitative-risk/stage4-baselines-3.0.0/baseline-simulations.md)). Limit R1 |
| Deliverable: verified risk engine | **PASS with limits** | No High defect open; limits R1 to R5, M1, M3, L1 to L6 |
| Reproducibility (written gate) | **PASS** | 40/40 repeated and cross-process; golden files |
| Old versions reproducible | **PASS** | 1.2.0 from `d5f1057`; 2.0.0 from [the snapshot](../04_quantitative-risk/engine-snapshots/README.md), which reproduces its five reference composites |
| Stored analyses not rewritten | **PASS** | Nothing recalculates a stored run; older runs keep their definitions and notices (tests) |

Checks: backend 2,157 passed, 2 skipped; frontend 147 passed; TypeScript, ESLint, production build, Ruff
check and mypy pass. Reference files changed only in version string and result hash. The new website
wording was tested automatically and **not** re-checked in a browser.

### Remaining limits

- **R1** The twin's simulated `runway_t` still averages all earlier simulated months. It is a different
  quantity and was not changed. On the 40 baseline runs, a six-month average would have changed no
  runway-breach result.
- **R2** Leaving an indicator out is not conservative: a composite can still be lower than with complete
  data (inventory case above). Coverage lists every such indicator.
- **R3** Manual entry on the website has no fields for FX, commodity or supplier data, so such companies
  always show limited data and cannot state "no exposure" there.
- **R4** Fixed assumptions remain (floating-rate share, opex rigidity, sector sensitivity, pass-through).
- **R5** The six-month runway window is a judgement, not calibrated. A shorter, sharper fall is diluted.
- The frozen future ML test uses the application engine as its deterministic baseline. Its registered files
  are unchanged, but 3.0.0 would score rows with absent amounts differently from 1.2.0; use the preserved
  1.2.0 engine if that baseline must match the research.

### Recommendation

The previously failed items now pass with recorded limits, so Stage 4 can be put to the owner's gate
decision. It is not marked passed here. M1 to M3 remain owner decisions.

## Follow-up points before closing Stage 4 (2026-12-06)

The owner approved 3.0.0 conditionally. **Stage 4 is not closed** until point 2 is resolved or accepted.

### 1. Twin runway: aligned (twin 1.1.0)

The twin averaged **every earlier simulated month and left out the month itself**. An exception is not
justified: over 180 synthetic runs (cash reduced in two thirds of them) its six-month breach rule differed
from a six-month average in 95; in **21 it reported no breach at all** where the recent window did, and in
34 it reported it later; never the reverse ([before](../04_quantitative-risk/stage4-twin-runway-comparison.json),
[after](../04_quantitative-risk/stage4-twin-runway-after-1.1.0.json),
[probe](../research/stage4_twin_runway_probe.py)).

**Correction:** limit R1 above said a six-month average would change no breach. That rested on 40 runs of
cash-rich companies and was wrong as a general statement.

Twin 1.1.0 uses the latest six simulated months including the current one (fewer in the first five months,
which is the one documented difference from the engine; company history is not mixed into a simulation).
Cash, EBITDA, debt and DSCR trajectories are unchanged: twin reference files differ only in the version,
stress files in runway figures, version and hash. The 40 baseline runs keep every figure and breach list
([report](../04_quantitative-risk/stage4-baselines-twin-1.1.0/baseline-simulations.md)). Stored stress tests
are not recalculated; twin 1.0.0 is in the 2.0.0 snapshot.

### 2. Missing inventory lowers the composite: not resolved, needs a decision

**Cause.** A left-out indicator drops out of its dimension's mean. Seed 1002 without inventory loses
quick ratio (score 20.0), DIO (44.7) and cash conversion cycle (69.6). Operational falls from 35.3 to 24.4
because the two removed indicators were its riskiest; the composite falls from 33.74 to 32.09. This is the
frozen aggregation (risk-engine.md §1), not new in 3.0.0.

**It is general** (90 synthetic companies, one input group blanked;
[figures](../04_quantitative-risk/stage4-omission-effects.json), [probe](../research/stage4_omission_probe.py)):

| Left out | Composite lower | Higher | Category lower | Largest fall | Mean width of the possible range |
|---|---|---|---|---|---|
| Interest expense | 90 | 0 | 1 | 1.33 | 3.2 |
| Receivables | 89 | 1 | 0 | 2.00 | 9.5 |
| Payables | 76 | 14 | 0 | 1.10 | 4.8 |
| Inventory | 61 | 29 | 0 | 2.29 | 7.6 |
| All debt figures | 24 | 66 | 0 | 1.72 | 8.3 |
| FX, commodity, suppliers | 12 | 78 | 0 | 1.20 | 11.9 |

"Possible range" is the composite if each lost indicator had any score from 0 to 100; the complete score
lay inside it in every case.

**Judgement.** Acceptable as a disclosed **partial** score. **Not acceptable** as a figure to compare with a
complete one: it can be lower, and once it lowered the category. No presentation can make the number
itself conservative.

**Done now (no formula or version change):** every place that compares or explains a score now says it is
incomplete. Overview, report, dashboard, company and history lists already did; added to the **comparison
view** and the **written explanation** (and so to what the AI service is told).

**Still true:** the dashboard sorts companies by composite, and severity labels are shown on partial scores.
So "missing information is never interpreted as evidence of lower risk" **is not guaranteed**.

**Options (each changes behaviour; none implemented):**

| Option | Effect |
|---|---|
| A. Accept the disclosed partial score | Nothing changes; limit recorded |
| B. Show the possible range, and no category when the range spans two (recommended) | The score is unchanged; the reader sees what is unknown. In these tests the category was undetermined for up to 11 of 90 |
| C. Count a lost indicator at a fixed pessimistic score | Never lower, but invents values and changes the method |
| D. Withhold the composite below a coverage level | Simple; many manually entered companies would get no score |

### 3. Engine version for the future ML comparison: explained and corrected

**What it is for.** The supervised research compares its models with "the application's risk score". The
future test (June 2027) requires the model to beat that score. The baseline must be the one the research
was developed against, or the comparison changes after the fact.

**What the documents fix.** The test plan says the score is computed "with the same code as in
`train.py`". `train.py` calls whatever engine is current; neither the plan nor `preregistration.json`
pins a version.

**Measured** (all 50,991 development rows and 3,317 reserved reports, scores only, no outcomes;
[figures](../04_quantitative-risk/ml-baseline-engine-versions.json),
[script](../research/stage4_ml_baseline_versions.py)):

| Engine | Rows differing from the saved research baseline | Against 1.2.0 on the reserved reports |
|---|---|---|
| 1.2.0 | 0 | identical |
| 2.0.0 | 0 | identical |
| 3.0.0 | 50,991 (all) | all differ; largest 39.6 points; rank correlation 0.91 |

**Correction.** My earlier advice named only 1.2.0. **2.0.0 reproduces the baseline exactly too**, because
these are single annual periods, which the period basis passes through. Either preserved engine is right;
1.2.0 is in Git history, which makes it the sturdier choice until 2.0.0's snapshot is committed.

**Why not 3.0.0 as the primary baseline.** The research rows lack many inputs. 3.0.0 leaves those
indicators out, so the mean composite rises from 34.0 to 49.0 on the reserved reports (3,304 higher, 13
lower). That may well be a better or worse ranking of bankruptcy: **it has not been measured, and
measuring it against the reserved outcomes after seeing them would not be a fair test.**

**Proposed addendum (needs approval, to be written before any outcome is collected):** primary baseline
engine 1.2.0 (= 2.0.0); engine 3.0.0 reported as an additional, clearly labelled comparison that decides
nothing. The frozen plan and fingerprints are not edited.

**A side effect worth noting:** the same shift applies to any sparse company in the application. Where
many inputs are absent, 3.0.0 composites can be much higher than before, and the assumption-only macro
score carries more weight.

### Status after the follow-up

| Point | State |
|---|---|
| 1 Twin runway | Resolved (twin 1.1.0) |
| 2 Missing data and a lower composite | Explained and warned; **needs the owner to accept it or choose an option** |
| 3 ML baseline version | Explained; addendum awaits approval |
| M1 to M3 (first audit) | Owner decisions still open |

Checks after these changes: backend 2,159 passed, 2 skipped; frontend 148 passed; TypeScript, ESLint,
production build, Ruff check and mypy pass. The two new warnings were not checked in a browser.

## Point 2 resolved: Option B implemented (2026-12-06)

The owner chose **B**: show the possible range, and assign no category when it spans more than one.
Method and limits: [risk-engine.md §1c](../01_architecture/risk-engine.md). Scores, formulas, weights,
thresholds and the registry version (3.0.0) are unchanged; golden files did not move.

| Requirement | Result | Evidence |
|---|---|---|
| Calculations and engine version preserved | PASS | Golden tests pass without regeneration; a test confirms deriving a range changes nothing |
| Score shown with a defensible range | PASS | Overview, report, dashboard, company and history lists, comparison, explanation, report text, API |
| No category when the range spans several | PASS | Composite and dimensions ([screenshot](stage4-screenshots/08-ranges-category-not-determined.jpg)) |
| Incomplete results labelled, missing indicators named | PASS | [screenshot](stage4-screenshots/07-ranges-incomplete-notice.jpg) |
| Partial scores not presented as comparable | PASS with limit | Not ranked; comparison shows "Not comparable" ([screenshot](stage4-screenshots/09-ranges-comparison.jpg)). Limit: they still appear in lists with their number |
| Dashboard sorting and comparison | PASS | Complete scores ranked; others listed by name under "Not ranked"; "highest" chosen among complete only ([screenshot](stage4-screenshots/06-ranges-dashboard-unranked.jpg)) |
| Regression tests: complete, partial, extensive | PASS | [test_score_range.py](../../backend/tests/unit/test_score_range.py), API test, website tests |
| No fabricated or pessimistic values | PASS | Bounds are the ends of the scale; no value is chosen |

Checks: backend 2,173 passed, 2 skipped; frontend 154 passed; TypeScript, ESLint, production build, Ruff
check and mypy pass. Browser check on a temporary database with synthetic companies. Not checked in a
browser: explanations page, company page, a completed stress run.

**Consequences to accept**

- The ranges are wide. A manually entered company with 14 months of data scored 30.6 with a range of 20.3
  to 58.1 and no category; with 8 months, 34.8 with 15.3 to 75.7. The website's manual form has no
  exposure, supplier or customer fields, so **every manually entered company is incomplete** and never
  ranked.
- Every assessment made before 3.0.0 is listed as not ranked (completeness not recorded) until re-run.
- On the dashboard, the dimension panel of the latest assessment shows "Not determined" without the
  dimension's range; the range is on the analysis page.

## Remaining acceptance decisions before closing Stage 4

| # | Decision | Where |
|---|---|---|
| 1 | M1: operating loss with zero interest scores as fully covered | First audit |
| 2 | M2: a stress can end with more cash than the baseline | First audit |
| 3 | M3: the macro score rests only on a sector assumption (and is never in a range) | First audit |
| 4 | Accept the Low items L1 to L6 as recorded limitations (L6, uncommitted code, ends with a commit) | First audit |
| 5 | Accept limits R2 to R5 and the consequences above | Re-audit, this section |
| 6 | Phone layout deferred (M4): confirm | First audit |
| 7 | Approve the ML baseline addendum (not a Stage 4 condition) | Follow-up point 3 |
| 8 | Close Stage 4 and authorise the stage commit | Owner |

All audits here were run by the assistant that wrote the code; an independent review has not been done.

## Closure

On 2026-12-06 the owner accepted decisions 1 to 6 of the table above as recorded limitations and asked for
Stage 4 to be closed.

| # | Accepted limitation | Intended follow-up (not scheduled) |
|---|---|---|
| 1 | M1: an operating loss with zero interest scores as fully covered | Correct in a later engine version |
| 2 | M2: a stress can end with more cash than the baseline | Explain the working-capital effect on screen |
| 3 | M3: the macro score rests only on a sector assumption and no range reflects it | Revisit before composites are relied on; it affects every company |
| 4 | L1 to L5, as listed in the first audit | None |
| 5 | R2 to R5, wide ranges, and manually entered companies being incomplete and unranked | Add the missing manual-entry fields |
| 6 | M4: phone layout of the website | None; the Android app has its own interface |

**Basis of the closure.** The written gate (reproducible calculations and simulation outputs) is met, and
the items that failed the first audit pass with limits. It rests on synthetic data and on audits run by the
assistant that wrote the code: **no independent review, and no financial validation of the scoring bands.**
PostgreSQL, Postman, live AI service, Docker and deployment were not verified.

**Still open outside this gate:** the Stage 4 work is not committed (L6 ends with the commit); the future
ML baseline addendum is not approved; Stage 5 has not been started.
