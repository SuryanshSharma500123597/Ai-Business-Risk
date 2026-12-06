"""The metric definitions sent as explanation evidence."""

from __future__ import annotations

import re

from backend.agents.nodes.numeric_verifier import _extract_numbers
from backend.app.services.intelligence import EvidenceItem
from backend.app.services.metric_glossary import DEFINITIONS, definition, scoring_direction
from backend.risk_engine.registry import build_default_registry

METRICS = build_default_registry().list_metrics()
_IDS = [metric.metric_id for metric in METRICS]


def test_every_registry_metric_has_a_definition_and_a_direction() -> None:
    assert sorted(DEFINITIONS) == sorted(_IDS) and len(_IDS) == 40
    assert all(scoring_direction(metric_id) for metric_id in _IDS)
    assert definition("unknown") == "" and scoring_direction("unknown") == ""


def test_definitions_add_no_number_and_no_threshold() -> None:
    for text in DEFINITIONS.values():
        assert not re.search(r"\d", text), text
        assert not re.search(r"\b(below|above one|benchmark|threshold|industry)\b", text), text


def test_directions_follow_the_engine_anchors() -> None:
    assert scoring_direction("dso") == "a higher value is scored as riskier"
    assert scoring_direction("current_ratio") == "a higher value is scored as safer"
    assert scoring_direction("dpo").startswith("both unusually low")


def test_an_evidence_id_adds_no_allowed_number() -> None:
    item = EvidenceItem("I7", "dso", "credit", "Days Sales Outstanding", "observed")
    assert _extract_numbers(str(item.payload())) == []


def test_an_unrecorded_basis_is_never_called_observed() -> None:
    item = EvidenceItem("I1", "", "credit", "Days Sales Outstanding", "unknown")
    assert item.payload()["basis"] .startswith("unknown: provenance was not recorded")


def test_runs_before_registry_three_keep_their_own_wording() -> None:
    for metric_id in ("quick_ratio", "dscr", "cash_runway_months"):
        assert "counted as zero" not in definition(metric_id)
        assert "counted as zero" in definition(metric_id, zero_fill=True)
        assert "counted as zero" in definition(metric_id, period_flows=True)
    assert definition("current_ratio", zero_fill=True) == definition("current_ratio")
