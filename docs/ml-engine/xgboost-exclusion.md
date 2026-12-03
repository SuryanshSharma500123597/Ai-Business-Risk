# XGBoost exclusion record (Stage 3 M6)

Recorded 2026-12-03 for roadmap item 3.5.

**XGBoost is not part of the application.** Decision 15 (revision of 2026-12-02 in the
[progress log](../PROJECT_DEVELOPMENT_PROGRESS.md)) puts it out of the current implementation scope: not
installed, not benchmarked, not integrated. The deterministic risk engine produces the risk score, and nothing
about it depends on XGBoost.

## No results exist

XGBoost has never been installed or evaluated in this project. There are therefore **no XGBoost results** to
keep or compare, good or bad. Its exclusion is a scope decision, not a finding about how it would perform.

| Evidence | What it shows |
|---|---|
| Decision 15 and the verified-facts table beside it | "Never evaluated: no result exists" |
| `data/processed/uci-bankruptcy/phase_c_model_comparison.json`, entry `not_evaluated` | The UCI comparison records that XGBoost and LightGBM were not evaluated because they were not installed |
| [Model comparison](model-comparison.md) | States the same |
| `pyproject.toml` and `requirements-lock.txt` | XGBoost is not listed; a search of the Git history of both files found no change that added or removed it (checked 2026-12-03) |
| The project environment | The `xgboost` package was not installed when checked on 2026-12-03 |

## Existing references stay

XGBoost is still mentioned in research text, in one docstring (`backend/external_data/uci_benchmark.py`), in the
recorded Phase C evidence under `docs/evidence/` and `data/processed/`, and in the project's status documents.
These are dated records and are kept unchanged. The Phase C recommendation not to install it was made without
any XGBoost run.

## How the exclusion is checked

`backend/tests/unit/test_xgboost_not_in_application.py`:

| Check | How |
|---|---|
| No code imports or names it | Reads the syntax tree of every Python file under `backend/` (not tests) and `scripts/`, looking at imports, names and strings other than docstrings |
| Not a declared dependency | Parses `pyproject.toml` (including optional groups and build requirements), `requirements-lock.txt` and the frontend's `package.json` and `package-lock.json` |
| The risk score cannot use it | Follows the imports from the risk engine, simulation and scoring nodes: no machine-learning library, `ml_engine` or `external_data` is reachable. The aggregator node reads only the run status and the validated data |
| The running application never asks for it | In a fresh interpreter that records and refuses any import of XGBoost, runs the analysis graph with anomaly detection on and off and compares the risk score |

**Limits.** The source check would not see a package name assembled at run time. The import trace is static and
covers the project's own modules, not what third-party packages import internally. The run follows one path
(synthetic company, no language model, no scenario) and calls no HTTP endpoint.

## Reconsidering

Reconsideration needs its own explicit approval and, before anything is installed or run, an evaluation plan
that fixes at least the dataset and its licence, the features and label, the splits, the metrics and the rule
for deciding. Adding the dependency would be a separate approval, and the exclusion test would then be replaced
on purpose.
