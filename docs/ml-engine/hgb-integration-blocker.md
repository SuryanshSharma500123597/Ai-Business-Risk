# HGB integration blocker (Stage 3 M5)

**Status: blocker accepted by the owner on 2026-12-03. HGB is not integrated.** Roadmap item 3.4 needs either
an HGB integration or a documented, explicitly approved blocker; this is the second option. Accepting the
blocker resolves none of the items below, authorises no training or experiment (PF-8 stays unauthorised) and
does not mean the Stage 3 completion gate has passed.

This is not a decision to drop HGB. Decision 15 (revision of 2026-12-02 in the
[progress log](../PROJECT_DEVELOPMENT_PROGRESS.md)) keeps HGB for eventual integration, and the blocker is
open, not resolved.

## What exists

A research `HistGradientBoostingClassifier` trained on UCI 572 *Taiwanese Bankruptcy Prediction*, with a
loader and an inference function (`backend/ml_engine/hist_gradient_boosting.py`). Its metadata is tracked and
its model file is local only ([artifact notes](../../data/models/hgb_uci/README.md)). Its measured results are
research results and do not establish production readiness ([model comparison](model-comparison.md)).

## Why it cannot be integrated now

| # | Blocker | Evidence |
|---|---|---|
| 1 | The model takes 94 features of Taiwanese companies; the application builds 27 | `HIST_GRADIENT_BOOSTING_N_FEATURES = 94` in `backend/ml_engine/models.py`; 94 `feature_names` in `data/models/hgb_uci/hist_gradient_boosting_metadata.json`; 27 `FEATURE_NAMES` in `backend/ml_engine/features.py` |
| 2 | No mapping between the two is established: 0 of the 94 columns is shown to equal an application quantity | [Feature compatibility](feature-compatibility.md): definitions, units and scaling are undocumented; only 70 of 94 columns lie in [0, 1] and 24 reach 1e6 to 1e10. Two names match after ignoring case and punctuation (current ratio, quick ratio); a matching name is not evidence of a matching definition (UCI Current Ratio has median 0.0106) |
| 3 | No labelled dataset that the application can compute features for | [Dataset register](../DATASET_REGISTER.md): outcome labels exist only in UCI 572 and V4FinBench, neither usable inside the application; synthetic and manually entered companies carry no bankruptcy label |
| 4 | The V4FinBench experiment is not authorised (PF-8) | [Dataset register](../DATASET_REGISTER.md) and [processing plan](../V4FINBENCH_PROCESSING_PLAN.md). Only data preparation has been run; no model has been fitted or scored. No mapping from its columns to the 27 application features is recorded, and EMIS terms and other questions in the register are unresolved |
| 5 | The loader unpickles the model file without checking its hash | `load_hist_gradient_boosting_artifact` checks that both files exist, that the metadata parses and that the threshold is in [0, 1], then calls `joblib.load`. It compares no hash of the model file. Unpickling an untrusted file can run arbitrary code |

Blockers 1 to 4 concern whether a prediction would mean anything. Blocker 5 is a safety condition to fix
before any application code loads the file.

The application must not work around these by zero-filling missing features, inventing a mapping or changing
a frozen research protocol.

## The application does not use HGB

- The only machine-learning choice in a request is `include_ml` (on or off; default off). There is no model
  selection.
- The `ml_anomaly` node fits an Isolation Forest on the company's own periods. It loads no saved model.
- `backend/ml_engine/models.py` defines both the Isolation Forest the application imports and HGB helpers, so
  an import check alone would not show that HGB is unused.

`backend/tests/unit/test_hgb_not_in_application.py` checks this:

| Check | How |
|---|---|
| No application source refers to HGB | Reads the syntax tree of every Python file under `backend/`, apart from tests, `external_data/` and the loader module, and looks for HGB names in code and strings (not comments). In `models.py` they may appear only in the HGB definitions and their import |
| No application source imports the research package | The same files are checked for any import of `backend.external_data`, which holds the HGB training and benchmark code |
| Starting the application loads neither the loader nor the research package | Imports `backend.app.main` in a fresh interpreter and inspects the loaded modules |
| No selectable model | The ML-related fields of the request and run configuration are exactly `include_ml` |
| An analysis with ML on does not call HGB | Runs the whole graph offline on a synthetic company while recording calls into HGB code and `joblib.load` |

One reference is allowed: `ModelMetadata` in `backend/ml_engine/contracts.py` has a field named
`hist_gradient_boosting_model_type`. It is a text default and calls nothing.

**Limits of the test.** It would not see a name assembled at run time (for example `"hist_" + "gradient"`),
HGB reached through a separate process, service or plug-in, or code under `scripts/` and `frontend/`. The graph
run follows one path (synthetic company, no language model, no scenario); the other paths rest on the source
check. It does not call HTTP endpoints.

## What would be needed to reconsider

All of the following, with the owner's approval where the step changes data, methodology or the specification:

1. A labelled dataset, with usable licence terms, whose features the application can compute from documented
   definitions, units and periods.
2. An approved feature mapping or retraining method, validated with company-aware and time-aware splits. Any
   change to a frozen protocol is approved first.
3. Authorisation to run the training and evaluation. For V4FinBench this is PF-8; PF-8 alone would not remove
   blockers 1 to 3 or show production suitability.
4. A specification change (decision 15, point 8) for the agent state contract, API and related documents.
5. Verification of the model file's hash before it is unpickled.
6. Implementation with model metadata, persistence and tests, verified with real inference through the main
   analysis workflow, then acceptance testing. `include_ml` stays off by default unless decided separately.

When integration is approved, the exclusion test above is expected to fail and should be replaced on purpose.
