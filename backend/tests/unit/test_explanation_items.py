"""The per-item checks on the AI explanation. Offline: the model is a fixed string."""

from __future__ import annotations

import json

import pytest

from backend.app.services.intelligence import EvidenceItem, ExplanationFacts, explain

FACTS = ExplanationFacts(
    composite=47.1,
    severity="Moderate",
    dimensions=[("credit", 60.0, "High")],
    weak=[],
    anomalies=None,
    breaches=[],
    unavailable=[],
    warnings=[],
    items=[
        EvidenceItem(
            "I1", "dso", "credit", "Days Sales Outstanding = 90.00 days (risk score 60.0, High)",
            "observed",
        ),
        EvidenceItem(
            "I2", "current_ratio", "liquidity", "Current Ratio (risk score 55.0, High)", "unknown"
        ),
    ],
)
GOOD = "Customers may be slow to pay, so review credit terms."


class _Model:
    def __init__(self, items: list[object]) -> None:
        self.reply = json.dumps({"items": items})
        self.calls = 0

    def complete(self, *, system: str, user: str) -> str:
        self.calls += 1
        return self.reply


def _entry(item_id: str, implication: str, investigate: str = "Review invoices.") -> object:
    return {"id": item_id, "implication": implication, "investigate": investigate}


def _implications(items: list[object]) -> list[str]:
    out = explain(_Model(items), FACTS)
    return next(s.body for s in out.sections if s.key == "implications").split("\n")


@pytest.mark.parametrize(
    "text",
    [
        "Collection takes 90 days.",
        "Collection takes ninety days.",
        "A ratio of one is a concern.",
        "Roughly half of sales may be unpaid.",
        "This is below the industry benchmark.",
        "This is higher than normal.",
        "Liquidity may suffer.",
        "This adds to operational risk.",
        "The current ratio may fall.",
        "DPO may also move.",
        "",
        "long " * 80,
    ],
)
def test_a_failing_item_is_replaced_and_the_other_is_kept(text: str) -> None:
    first, second = _implications([_entry("I1", text), _entry("I2", GOOD)])
    assert first.startswith("Days Sales Outstanding (application text): ")
    assert second == f"Current Ratio (provenance not recorded): {GOOD}"


def test_an_item_may_name_its_own_indicator() -> None:
    text = "A long DSO (Days Sales Outstanding) may tie up cash."
    assert _implications([_entry("I1", text)])[0] == f"Days Sales Outstanding: {text}"


@pytest.mark.parametrize(
    "bad",
    [
        [_entry("I9", GOOD)],
        [_entry("I1", GOOD), _entry("I1", GOOD)],
        [{"id": "I1", "implication": GOOD}],
        [{"id": ["I1"], "implication": GOOD, "investigate": GOOD}],
        [_entry("I1", GOOD, "Check the 30 day terms.")],
        ["I1"],
        [],
    ],
)
def test_unknown_duplicate_or_incomplete_items_are_not_used(bad: list[object]) -> None:
    out = explain(_Model(bad), FACTS)
    assert out.source == "deterministic"
    assert out.sections == explain(None, FACTS).sections


def test_a_missing_item_gets_application_text() -> None:
    out = explain(_Model([_entry("I1", GOOD)]), FACTS)
    assert out.source == "ai"
    body = next(s.body for s in out.sections if s.key == "investigate")
    assert "Current Ratio (provenance not recorded, application text): Review " in body


def test_nothing_to_interpret_sends_no_request() -> None:
    model = _Model([])
    out = explain(model, ExplanationFacts(10.0, "Low", [], [], None, [], [], []))
    assert model.calls == 0 and out.source == "deterministic"


def test_items_say_who_wrote_them_and_match_the_sections() -> None:
    out = explain(_Model([_entry("I1", GOOD)]), FACTS)
    assert [(i.id, i.written_by, i.basis) for i in out.items] == [
        ("I1", "ai", "observed"),
        ("I2", "application", "unknown"),
    ]
    assert out.items[0].implication == GOOD
    body = next(s.body for s in out.sections if s.key == "implications")
    assert all(item.implication in body for item in out.items)
    fallback = explain(None, FACTS)
    assert {i.written_by for i in fallback.items} == {"application"}
