"""Rules of the second SHAP check, tested without running it on its companies.

See ``docs/05_ml_engine/shap-check-2-protocol.md``.
"""

from __future__ import annotations

from typing import Any

import pytest

from scripts import check_shap_attributions as first
from scripts import check_shap_attributions_v2 as second


def test_same_design_on_unused_seeds() -> None:
    new, old = second.cases(), first.cases()
    assert len(new) == len(old) == 18
    assert {seed for seed, _, _ in new} == set(range(50001, 50010))
    assert not set(second.SEEDS) & set(first.SEEDS)
    assert not set(second.SEEDS) & set(range(20001, 20091))  # M4's reserved seeds
    for (seed, variant, config), (_, old_variant, old_config) in zip(new, old, strict=True):
        assert config.seed == seed and variant == old_variant
        assert config.model_dump(exclude={"seed"}) == old_config.model_dump(exclude={"seed"})


def test_verdict_needs_enough_months_all_passing_and_no_error() -> None:
    good = [{"passed": True}] * second.MIN_MONTHS
    assert second.verdict(good, []) == "PASS"
    assert second.verdict(good[:-1], []) == "FAIL"
    assert second.verdict([*good, {"passed": False}], []) == "FAIL"
    assert second.verdict(good, ["50001 clean: boom"]) == "FAIL"


@pytest.mark.parametrize(
    ("message", "rows", "is_skip"),
    [
        (second.SKIPPED, 9, True),
        (second.SKIPPED, 10, False),
        ("the node's drivers differ from attribute_row", 9, False),
    ],
)
def test_only_a_confirmed_short_series_counts_as_skipped(
    monkeypatch: pytest.MonkeyPatch, message: str, rows: int, is_skip: bool
) -> None:
    def failing(*_: Any) -> list[dict[str, Any]]:
        raise RuntimeError(message)

    monkeypatch.setattr(first, "check_series", failing)
    monkeypatch.setattr(first, "_provenance", lambda: {"hashed_files_uncommitted": []})
    monkeypatch.setattr(second, "complete_rows", lambda _config: rows)
    summary = second.run()["summary"]
    assert len(summary["series_skipped_by_design"]) == (18 if is_skip else 0)
    assert len(summary["errors"]) == (0 if is_skip else 18)
    assert summary["verdict"] == "FAIL"  # no month was compared
