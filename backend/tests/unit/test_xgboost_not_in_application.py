"""Stage 3 M6: XGBoost is not imported, selected or depended on, and cannot affect the risk score.

XGBoost is out of scope (project decision 15). See ``docs/ml-engine/xgboost-exclusion.md``;
replace these tests on purpose if that decision changes. Nothing here installs or imports it.
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from backend.agents.nodes.deterministic import make_aggregator_node
from backend.agents.state import ValidatedData
from backend.risk_engine.engine import QuantitativeRiskEngine
from backend.tests.agents.test_ml_anomaly_node import _dataset

ROOT = Path(__file__).resolve().parents[3]
XGB = re.compile(r"xgb", re.IGNORECASE)

#: Roots of the code that computes the risk score and its scenario variants.
SCORING_PACKAGES = ("backend/risk_engine", "backend/simulation")
SCORING_NODES = ("backend.agents.nodes.deterministic", "backend.agents.nodes.stress_engine")


def _application_files() -> list[Path]:
    files = [*(ROOT / "backend").rglob("*.py"), *(ROOT / "scripts").rglob("*.py")]
    return sorted(p for p in files if "tests" not in p.relative_to(ROOT).parts)


def _parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def _docstrings(tree: ast.AST) -> set[ast.AST]:
    found: set[ast.AST] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            first = node.body[0] if node.body else None
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                found.add(first.value)
    return found


def _xgboost_references(tree: ast.AST) -> set[str]:
    """Imports, names and non-docstring strings that mention XGBoost."""
    skip = _docstrings(tree)
    found: set[str] = set()
    for node in ast.walk(tree):
        names: list[str | None] = []
        if isinstance(node, ast.Name):
            names = [node.id]
        elif isinstance(node, ast.Attribute):
            names = [node.attr]
        elif isinstance(node, ast.alias):
            names = [node.name, node.asname]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module]
        elif isinstance(node, (ast.keyword, ast.arg)):
            names = [node.arg]
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names = [node.name]
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node not in skip:
            names = [node.value]
        found.update(name for name in names if name and XGB.search(name))
    return found


@pytest.mark.parametrize(
    "source",
    [
        "import xgboost",
        "from xgboost import XGBClassifier as Model",
        "def f():\n    try:\n        import xgboost as xgb\n    except ImportError:\n        pass",
        "importlib.import_module('xgboost')",
        "run(model='xgb')",
        "MODELS = {'XGBoost': None}",
    ],
)
def test_the_source_check_detects_each_way_of_using_xgboost(source: str) -> None:
    assert _xgboost_references(ast.parse(source))


def test_a_docstring_mention_is_not_a_use() -> None:
    assert not _xgboost_references(ast.parse('def f():\n    """No XGBoost here."""\n'))


def test_no_application_code_imports_or_names_xgboost() -> None:
    files = _application_files()
    scanned = {p.relative_to(ROOT).as_posix() for p in files}
    assert {
        "backend/app/main.py",
        "backend/agents/graph.py",
        "backend/risk_engine/engine.py",
        "backend/external_data/uci_benchmark.py",
        "scripts/seed_db.py",
    } <= scanned
    found = {
        (p.relative_to(ROOT).as_posix(), name)
        for p in files
        for name in _xgboost_references(_parse(p))
    }
    assert found == set()


def _declared_python_packages() -> set[str]:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    requirements = [
        *project["build-system"]["requires"],
        *project["project"]["dependencies"],
        *(r for group in project["project"]["optional-dependencies"].values() for r in group),
        *(ROOT / "requirements-lock.txt").read_text(encoding="utf-8").splitlines(),
    ]
    matches = (re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", line) for line in requirements)
    return {m.group(1).lower() for m in matches if m}


def test_xgboost_is_not_a_declared_python_dependency() -> None:
    declared = _declared_python_packages()
    assert {"scikit-learn", "shap", "fastapi", "setuptools"} <= declared  # the parse worked
    assert {name for name in declared if XGB.search(name)} == set()


def test_xgboost_is_not_a_frontend_dependency() -> None:
    frontend = ROOT / "frontend"
    manifest = json.loads((frontend / "package.json").read_text(encoding="utf-8"))
    lock = json.loads((frontend / "package-lock.json").read_text(encoding="utf-8"))
    names = {
        *manifest.get("dependencies", {}),
        *manifest.get("devDependencies", {}),
        *(key.rsplit("node_modules/", 1)[-1] for key in lock["packages"]),
    }
    assert "react" in names
    assert {name for name in names if XGB.search(name)} == set()


# --- the risk score ------------------------------------------------------------


def _module_path(module: str) -> Path | None:
    base = ROOT.joinpath(*module.split("."))
    for candidate in (base.with_suffix(".py"), base / "__init__.py"):
        if candidate.is_file():
            return candidate
    return None


def _imported(tree: ast.AST) -> Iterator[str]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "relative import: the trace below would miss it"
            assert node.module
            yield node.module
            yield from (f"{node.module}.{alias.name}" for alias in node.names)


def _import_closure(starts: list[str]) -> tuple[set[str], set[str]]:
    """Project modules reachable from ``starts``, and the third-party roots they import."""
    modules: set[str] = set()
    external: set[str] = set()
    pending = list(starts)
    while pending:
        module = pending.pop()
        path = _module_path(module)
        if module in modules or path is None:
            continue
        modules.add(module)
        pending.append(module.rpartition(".")[0])  # importing a module runs its packages
        for name in _imported(_parse(path)):
            if name.split(".")[0] == "backend":
                pending.append(name)
            else:
                external.add(name.split(".")[0])
    return modules, external - set(sys.stdlib_module_names)


def test_the_scoring_code_can_reach_no_machine_learning_code() -> None:
    starts = [*SCORING_NODES]
    for package in SCORING_PACKAGES:
        starts += [
            ".".join(p.relative_to(ROOT).with_suffix("").parts)
            for p in (ROOT / package).rglob("*.py")
            if p.name != "__init__.py"
        ]
    modules, external = _import_closure(starts)
    assert {"backend.risk_engine.engine", "backend.risk_engine.scoring", *SCORING_NODES} <= modules
    assert not {m for m in modules if m.startswith(("backend.ml_engine", "backend.external_data"))}
    # An exact list: any new third-party import in the scoring path has to be looked at.
    assert external == {"langgraph", "pydantic"}
    dynamic = {
        module
        for module in modules
        for node in ast.walk(_parse(_module_path(module)))  # type: ignore[arg-type]
        if isinstance(node, (ast.Name, ast.Attribute))
        and getattr(node, "id", getattr(node, "attr", "")) in {"import_module", "__import__"}
    }
    assert dynamic == set()


def test_the_aggregator_reads_only_status_and_validated_data() -> None:
    read: set[str] = set()

    class Recording(dict[str, Any]):
        def get(self, key: str, default: Any = None) -> Any:
            read.add(key)
            return super().get(key, default)

        def __getitem__(self, key: str) -> Any:
            read.add(key)
            return super().__getitem__(key)

    dataset = _dataset()
    data = ValidatedData(
        financials=dataset.model_dump(mode="json"), currency=str(dataset.profile.currency)
    )
    node = make_aggregator_node(QuantitativeRiskEngine())
    result = node(Recording(status="running", data=data))  # type: ignore[arg-type]
    assert result["composite"].score is not None
    assert read == {"status", "data"}


_PROBE = """
import json, sys
from uuid import uuid4

attempts = []

class Refuse:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0].lower().startswith("xgb"):
            attempts.append(name)
            raise ImportError("refused by the exclusion test")
        return None

sys.meta_path.insert(0, Refuse())
try:
    import xgboost
except ImportError:
    pass
control, attempts[:] = list(attempts), []

import backend.app.main
from backend.agents.graph import build_orchestration_graph
from backend.agents.runner import run_graph_compact
from backend.agents.state import RunConfig
from backend.tests.agents.test_ml_anomaly_node import _dataset

runs = {}
for include_ml in (False, True):
    graph = build_orchestration_graph(dataset_factory=_dataset, model=None)
    result = run_graph_compact(
        graph, config=RunConfig(include_ml=include_ml, seed=1001),
        run_id=uuid4(), analysis_id=uuid4(), company_id=uuid4())
    state = result.state
    runs[str(include_ml)] = {
        "status": result.status,
        "composite": state.composite.model_dump(mode="json"),
        "model": state.ml.run.model if state.ml else None,
    }
print("RESULT " + json.dumps({"control": control, "attempts": attempts, "runs": runs,
                              "loaded": [m for m in sys.modules if m.startswith("xgb")]}))
"""


def test_an_analysis_never_asks_for_xgboost_and_ml_does_not_change_the_score() -> None:
    process = subprocess.run(
        [sys.executable, "-B", "-c", _PROBE],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=240,
    )
    assert process.returncode == 0, process.stderr[-2000:]
    line = next(x for x in process.stdout.splitlines() if x.startswith("RESULT "))
    found = json.loads(line.removeprefix("RESULT "))
    assert found["control"] == ["xgboost"]  # the refusal is really in place
    assert found["attempts"] == [] and found["loaded"] == []
    without, with_ml = found["runs"]["False"], found["runs"]["True"]
    assert without["status"] == with_ml["status"] == "completed"
    assert (without["model"], with_ml["model"]) == (None, "isolation_forest")
    assert with_ml["composite"] == without["composite"]
    assert with_ml["composite"]["score"] is not None
