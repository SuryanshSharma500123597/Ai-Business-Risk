"""Stage 3 M5: the application's analysis neither calls nor selects the blocked UCI HGB.

2026-12-06: the owner approved integrating the application-compatible bankruptcy models, one of
which is a HistGradientBoosting model trained on different data. They live only in
``ml_engine/supervised`` and run only from their own endpoint; the checks below still hold for
everything else, including the analysis run.

An import check is not enough: ``ml_engine/models.py`` defines both the Isolation Forest the
application imports and the HGB helpers. Nothing here fits HGB or loads its artifact.
See ``docs/ml-engine/hgb-integration-blocker.md``; replace these tests on purpose if HGB
integration is ever approved.
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from types import FrameType
from typing import Any
from uuid import uuid4

import joblib
import numpy as np
import pytest

from backend.agents.graph import build_orchestration_graph
from backend.agents.runner import run_graph_compact
from backend.agents.state import RunConfig
from backend.app.schemas.analyses import AnalysisCreate
from backend.ml_engine import models
from backend.tests.agents.test_ml_anomaly_node import _dataset

BACKEND_DIR = Path(__file__).resolve().parents[2]
HGB_NAME = re.compile(r"hgb|hist(?:oric)?_?gradient", re.IGNORECASE)

#: Not application code: tests, offline research, and the HGB module itself.
EXCLUDED = (
    "tests/",
    "external_data/",
    "ml_engine/hist_gradient_boosting.py",
    "ml_engine/supervised/",  # approved experimental models, separate endpoint
)
MODELS = "ml_engine/models.py"
#: The only reference allowed elsewhere: a text field of the shared model-metadata contract.
ALLOWED = {("ml_engine/contracts.py", "hist_gradient_boosting_model_type")}
ALLOWED |= {("ml_engine/contracts.py", "hist_gradient_boosting")}


def _identifiers(node: ast.AST) -> Iterator[str]:
    """Names and string constants used by one syntax-tree node (comments are not in the tree)."""
    if isinstance(node, ast.Name):
        yield node.id
    elif isinstance(node, ast.Attribute):
        yield node.attr
    elif isinstance(node, ast.alias):
        yield node.name
        yield node.asname or ""
    elif isinstance(node, ast.ImportFrom):
        yield node.module or ""
    elif isinstance(node, ast.keyword):
        yield node.arg or ""
    elif isinstance(node, ast.arg):
        yield node.arg
    elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        yield node.name
    elif isinstance(node, ast.Constant) and isinstance(node.value, str):
        yield node.value


def _hgb_references(tree: ast.AST) -> set[str]:
    return {
        name for node in ast.walk(tree) for name in _identifiers(node) if HGB_NAME.search(name)
    }


def _application_files() -> list[tuple[str, Path]]:
    found = []
    for path in sorted(BACKEND_DIR.rglob("*.py")):
        relative = path.relative_to(BACKEND_DIR).as_posix()
        if not relative.startswith(EXCLUDED):
            found.append((relative, path))
    return found


def _parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "source",
    [
        "from backend.ml_engine.models import predict_historic_gradient_boosting as p",
        "from backend.ml_engine import hist_gradient_boosting",
        "models.predict_historic_gradient_boosting(m, x, threshold=0.5)",
        "from sklearn.ensemble import HistGradientBoostingClassifier",
        "run(model='hgb')",
        "importlib.import_module('backend.ml_engine.hist_gradient_boosting')",
    ],
)
def test_the_source_check_detects_each_way_of_referring_to_hgb(source: str) -> None:
    assert _hgb_references(ast.parse(source))


def test_no_application_source_refers_to_hgb() -> None:
    files = _application_files()
    scanned = {relative for relative, _ in files}
    assert {"app/main.py", "agents/graph.py", "agents/nodes/orchestration.py", MODELS} <= scanned
    found = {
        (relative, name)
        for relative, path in files
        if relative != MODELS
        for name in _hgb_references(_parse(path))
    }
    assert found - ALLOWED == set()


def test_no_application_source_imports_the_research_package() -> None:
    """``external_data`` trains and benchmarks HGB, in modules whose names do not say so."""
    importing = {
        relative
        for relative, path in _application_files()
        for node in ast.walk(_parse(path))
        for name in _identifiers(node)
        if isinstance(node, (ast.alias, ast.ImportFrom))
        and "external_data" in name.split(".")
    }
    assert importing == set()


def test_in_the_shared_models_module_hgb_stays_inside_its_own_definitions() -> None:
    """The Isolation Forest code beside it must not reach the HGB helpers."""
    outside: set[str] = set()
    defined: set[str] = set()
    for statement in _parse(BACKEND_DIR / MODELS).body:
        if isinstance(statement, (ast.FunctionDef, ast.ClassDef)):
            names = [statement.name]
        elif isinstance(statement, ast.Assign):
            names = [t.id for t in statement.targets if isinstance(t, ast.Name)]
        else:
            names = []
        if any(HGB_NAME.search(name) for name in names):
            defined.update(names)
        elif not (
            isinstance(statement, ast.ImportFrom) and statement.module == "sklearn.ensemble"
        ):
            outside |= _hgb_references(statement)
    assert {"FittedHistGradientBoosting", "predict_historic_gradient_boosting"} <= defined
    assert outside == set()


def test_starting_the_application_loads_no_hgb_or_research_module() -> None:
    code = (
        "import sys, backend.app.main\n"
        "print('\\n'.join(m for m in sys.modules if m.startswith('backend.')))"
    )
    result = subprocess.run(
        [sys.executable, "-B", "-c", code],
        cwd=BACKEND_DIR.parent,
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    loaded = set(result.stdout.split())
    assert "backend.ml_engine.models" in loaded
    assert "backend.ml_engine.hist_gradient_boosting" not in loaded
    assert not {name for name in loaded if name.startswith("backend.external_data")}


@pytest.mark.parametrize("contract", [AnalysisCreate, RunConfig])
def test_the_only_ml_choice_is_on_or_off(contract: type[AnalysisCreate | RunConfig]) -> None:
    fields = contract.model_fields
    assert {name for name in fields if re.search(r"(^|_)(ml|model)", name)} == {"include_ml"}
    assert fields["include_ml"].annotation is bool
    assert fields["include_ml"].default is False


def _calls_into_hgb(action: Callable[[], Any]) -> tuple[Any, set[str]]:
    """Run ``action`` and name every Python function it enters that belongs to HGB.

    Covers this thread and threads started during the call (the graph may use them).
    """
    seen: set[str] = set()

    def record(frame: FrameType, event: str, _: Any) -> None:
        if event == "call":
            code = frame.f_code
            # This file's own name contains "hgb": its functions are not HGB.
            if code.co_filename == __file__:
                return
            if HGB_NAME.search(code.co_filename) or HGB_NAME.search(code.co_name):
                seen.add(code.co_name)

    previous = sys.getprofile()
    threading.setprofile(record)
    sys.setprofile(record)
    try:
        value = action()
    finally:
        sys.setprofile(previous)
        threading.setprofile(None)
    return value, seen


def test_the_call_recorder_sees_an_hgb_call() -> None:
    class Stub:
        def predict_proba(self, rows: np.ndarray) -> np.ndarray:
            return np.array([[0.9, 0.1]])

    _, seen = _calls_into_hgb(
        lambda: models.predict_historic_gradient_boosting(
            Stub(),
            np.zeros(2),
            threshold=0.5,
        )
    )
    assert "predict_historic_gradient_boosting" in seen


def test_an_analysis_with_ml_on_runs_isolation_forest_and_never_hgb(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    loads: list[str] = []
    monkeypatch.setattr(joblib, "load", lambda *a, **k: loads.append("joblib.load"))
    graph = build_orchestration_graph(dataset_factory=_dataset, model=None)

    result, seen = _calls_into_hgb(
        lambda: run_graph_compact(
            graph,
            config=RunConfig(include_ml=True, seed=1001),
            run_id=uuid4(),
            analysis_id=uuid4(),
            company_id=uuid4(),
        )
    )

    assert result.status == "completed" and result.state is not None
    # The anomaly step really ran, so an empty record below is not a skipped step.
    assert result.state.ml is not None and result.state.ml.run is not None
    assert result.state.ml.run.model == "isolation_forest"
    assert seen == set()
    assert loads == []
