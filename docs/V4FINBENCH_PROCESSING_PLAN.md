# V4FinBench processing implementation: plan

**Status (2026-12-03): steps A, B and C done.** The script ran once on the real files with status `VERIFIED`; the
result is in the [dataset register](DATASET_REGISTER.md#4-v4finbench). A further run needs approval. Required by Stage 2 decision D2.
The governing document is the frozen [Draft 5 protocol](external-evaluation/WP2_V4FinBench_Protocol_Freeze_Proposal_draft5.md)
with its [freeze record](external-evaluation/WP2_V4FinBench_Protocol_FREEZE_RECORD_draft5.md). This plan changes neither.
Where this plan and the protocol differ, the protocol applies. Section numbers below are the protocol's.
**PF-8 (execution authorization) stays NOT AUTHORIZED.**

## 1. Scope

| In scope (data processing) | Out of scope (PF-8 and later) |
|---|---|
| Interpreter, version and thread checks (3) | Any estimator, fit, prediction or score |
| Input size and SHA-256 checks (1.1) | Hyperparameter search and selection (7, 8) |
| Join, report timeline, gap (1.2) | Baselines, including AP of the three-ratio rule (9) |
| Time blocks, eligibility, censoring, purge (1.3, 2) | Metrics, bootstrap, top-k (10) |
| Three-ratio rule flag (1.4) and D-3 subset | Calibration, thresholds, model files |
| Feature sets D-0, D-1, D-2, D-3 (4) and preprocessing (5) | |
| Outer and inner fold assignment and checks (6, 6a) | |
| Aggregate verification report (11, 12) | |

## 2. Minimum deliverables

1. `scripts/v4finbench_hgb_distress.py`: one self-contained script with no local imports (3.1, Option A), preparation and
   verification only. Approved modelling code would later be added to this file, so the preparation logic exists once.
2. `backend/tests/unit/test_v4finbench_processing.py`: tests on made-up data only.

No new dependency, no installation, no application change, no database change, and no change to the protocol or datasets.

## 3. Script design

Module level imports the standard library only; numerical libraries are imported inside functions after the checks, as
3.4 requires. This also lets tests load the file without starting a run.

| Step | Does | Stops when (12) |
|---|---|---|
| 1. Environment | Checks 3.3, then the thread gate 3.4 (items 1-5) and records the metadata (item 6) | Any check differs |
| 2. Project root and inputs | Root found by `pyproject.toml` from the script's folder; both files' size and SHA-256 | Missing or mismatched |
| 3. Load | h2: the 60 feature columns, `emis_id`, `year`, `main_label`, `country`. Base: `emis_id`, `year` only | A column is missing; a key is not unique |
| 4. Timeline | Sort base by `(emis_id, year)`; next-report year, gap, prior-report year; join to h2 | An h2 row does not match exactly one base row |
| 5. Population | Eligibility, labels, blocks, purge | Label missing or not 0/1; any count in section 2 differs |
| 6. Folds | Outer and inner assignment exactly as written in 6 | Any 6a check fails; an inner validation fold has no positive (8, item 5, applied early) |
| 7. Feature sets | float64, missing values kept; D-0 52, D-1 49, D-2 per rotation from training rows only, D-3 57 | A column count differs |
| 8. Report | Writes aggregates | Any exception: status INCOMPLETE with the last completed step |

**Exact command** (3.1), run from the project root:

```powershell
& "$env:LOCALAPPDATA\Programs\Python\Python310\python.exe" -I -X utf8 "scripts\v4finbench_hgb_distress.py"
```

**Output:** one JSON summary and one text log in a new timestamped folder under `data/processed/v4finbench_runs/`;
earlier runs are never overwritten (the protocol does not specify this; freeze record limitation 7). Contents:
environment values, verified hashes, expected and actual counts, the fold and rotation tables, inner-fold sizes,
feature-set column names, warning categories, fixed research notes and status. Both files are rewritten after every
completed step with status INCOMPLETE until the run ends, so a killed process leaves its last completed step.
**No prepared dataset, row, identifier, fold mapping or run-time index is saved.** Prepared data exists in memory only.

**Identifier safety (11):** company names, `link` and `num` are never read. Messages contain step names and counts only.
Exceptions are caught at the top level and reported by type and step, never with their message or traceback, because
library error messages can quote cell values.

## 4. Figures the real-data run would be compared with

| Figure | Expected | On mismatch |
|---|---|---|
| Rows in h2 / base | 996,500 / 1,106,879 | Stop (input) |
| Eligible rows / positives | 811,749 / 3,054 | Stop |
| Block counts before and after purge | Table in section 2 | Stop |
| Outer-fold and rotation tables | 6a (65 and 55 cells) | Stop |
| Companies; positive / other | 153,356; 3,054 / 150,302 | Stop |
| h2 last rows / next report in 2021 | 93,521 / 91,230 | Report |
| Base rows not in h2; of them dated 2021 | 110,379; 106,792 | Report |
| Positives with gap of 2 years or more | 518 | Report |
| Post-purge gapped positives, train / test | 180 / 89 | Report |
| D-3 rows and positives, train / validation / test | 281,209 and 632; 31,435 and 119; 155,765 and 786 | Report |
| Whole-file columns missing more than 10% | The three named for D-2 | Report |

**Owner interpretation (2026-12-03): "whole-file" means all rows of the task file** (`company_years_h2.parquet`,
996,500 rows, censored rows included). Section 4 of the protocol calls the three columns a "whole-file reference list"
without naming the file or the rows, so this is a clarification recorded here, not protocol text; Draft 5 is unchanged.
It affects only this comparison figure. The columns D-2 uses are still chosen per rotation from training rows only. If
the figure differs, the difference is reported and no other reading is substituted.

"Stop" repeats the protocol's stop conditions. "Report" figures are recorded in the protocol but are not among its stop
conditions: a difference is shown in the summary, marks the run as not verified, and needs your review. Nothing is
adjusted to make a figure match.

## 5. Validation tests (made-up data only)

| # | Test |
|---|---|
| T1 | Timeline: next-report year, gap and prior-report year, including gaps, last rows and single-report companies |
| T2 | Eligibility, censoring and purge at the 2014, 2016, 2020 and 2021 boundaries; censored rows never become negatives |
| T3 | Three-ratio rule, including missing values and the 0.6 boundary |
| T4 | Feature lists: sizes 49, 52, 57; names equal to the protocol text; excluded columns absent; no identifier among features |
| T5 | D-2 uses training rows only: changing validation or test values does not change the list |
| T6 | Outer folds equal an independent write-out of 6; no company in two folds; independent of input row order |
| T7 | Inner folds: seeds 8800 + r and 8900 + r; no overlap; empty-positive fold stops |
| T8 | Each stop condition triggers: wrong hash or size, duplicate key, unmatched row, bad label, count mismatch |
| T9 | Output and error text contain no identifier from the made-up data, including when a library error is forced |
| T10 | No estimator: the source has no `fit(`, `predict` or `HistGradientBoosting` use |
| T11 | End to end on a tiny made-up Parquet pair with test-supplied expected counts |

The tests are written with `unittest` so they run under both interpreters. The project environment has **no pyarrow**
(T11 is skipped there) and the system Python has **no pytest**, so both runs are needed:

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests/unit/test_v4finbench_processing.py
```

```powershell
& "$env:LOCALAPPDATA\Programs\Python\Python310\python.exe" -I -X utf8 "backend\tests\unit\test_v4finbench_processing.py"
```

The project targets Python 3.11 or later and the protocol uses 3.10.0: the script must avoid 3.11-only features, and the
second command verifies that. The application's test suite still passes without the data, since no test reads it.

## 6. Steps and approvals

Each needs its own explicit approval. Approving one does not approve the next.

| Step | Action | Touches real data | Models |
|---|---|---|---|
| A | Write the script and tests; run the tests under both interpreters; Ruff | No | None |
| B | Run the preparation once on the two Parquet files, after checking by hand that the output folder is Git-ignored | **Yes** (read only) | None |
| C | Record the result in the dataset register (processing procedure for dataset 4) | No | None |

The freeze record (section 9) lists writing the experiment script and dataset operations, including the input check, as
needing separate approval. Steps A and B are those approvals and **are not PF-8**. If you consider B to be part of
PF-8, the Stage 2 gate can only be met by code verified on made-up data, which does not show that it reproduces the
protocol's counts.

## 7. Done means

- Step A: all tests pass under both interpreters; Ruff clean. This is an implementation, **not yet a verified procedure**.
- Step B: status complete, every "Stop" and "Report" figure matches, no identifier in the outputs.
- Step C: the register names the command, inputs, checks and limits.

## 8. Limits that remain afterwards

- Not reproducible from a fresh clone: the data and evidence are local only, and the machine setup is specific (freeze
  record 7 and 8).
- EMIS terms, identifier redistribution, the country-code conflict and the unexplained label cases stay unresolved.
- The thread gate checks configured limits, not actual thread use.
- Run time and memory use of step B are not known; exhaustion produces an INCOMPLETE status, with no reduction of data.
- Nothing about model quality is learned: no model is fitted or scored.
