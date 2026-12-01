"""Sensitivity Analysis Module (Spec §1, §17.2, §23, §24; risk-engine.md §1).

Perturbs each dimension weight by +/-20% (one at a time, the others
renormalized), recomputes the composite, and reports the composite range plus
four **independent** rank-stability measures. None is derived from another and
they are never combined into one score.

Method (approved decision D1, recorded in docs/PROJECT_DEVELOPMENT_PROGRESS.md):

- Rankings use **weighted contributions** C_d = w'_d x S_d (effective weight x
  dimension score). The earlier version ranked raw dimension scores, which do
  not depend on the weights, so its Spearman value was 1.0 by construction.
- Valid scenarios: every available dimension with a configured weight > 0 is
  perturbed by 1.2x and 0.8x. A scenario is valid only if renormalization is
  possible (the other weights sum to > 0 and 1 - perturbed weight > 0);
  invalid ones are excluded and counted, never computed with stale weights.
- Ties are scale-relative: two contributions tie when
  |C_i - C_j| <= RANK_TIE_REL_TOL * max(|C_i|, |C_j|). Values are grouped
  deterministically after a descending sort (a value joins the current group if
  it ties with the group's maximum). Tied dimensions share an average rank.
  Multiplying every score by k > 0 leaves all four measures unchanged.
- Measures (each ``None`` when undefined, including when fewer than two
  dimensions are available):
  1. ``rank_spearman_mean`` and 2. ``rank_spearman_min``: Spearman correlation
     (Pearson on tie-averaged ranks) between the baseline and perturbed
     contribution rankings, over valid scenarios. Undefined when the baseline
     ranking has no variance (all tied); a scenario whose own ranking has no
     variance is left out of the mean and minimum.
  3. ``top_driver_consistency``: share of valid scenarios whose top tie group
     (the dimensions tied with the largest contribution) equals the baseline's.
     Undefined when the baseline top group contains every available dimension.
  4. ``severity_band_consistency``: share of valid scenarios whose composite
     severity label (``get_severity_label``) equals the baseline label.

Limitations: one weight perturbed at a time (joint perturbations not covered);
+/-20% is the frozen magnitude, not a calibrated uncertainty; with 7 ranked items
the correlation moves in coarse steps. It measures sensitivity to the weight
choice, not to data uncertainty.
"""

from __future__ import annotations

from backend.risk_engine.contracts import (
    CompositeResult,
    DimensionResult,
    SensitivityResult,
    SensitivityScenario,
    get_severity_label,
)
from backend.risk_engine.registry import DEFAULT_DIMENSION_WEIGHTS
from backend.risk_engine.scoring import aggregate_composite

#: Scale-relative tie tolerance for contribution rankings. A contribution is at
#: most 7 multiply-adds, so float64 rounding is ~1e-15 relative; 1e-9 sits far
#: above that noise and far below any meaningful score difference.
RANK_TIE_REL_TOL = 1e-9

#: Frozen perturbation magnitude (risk-engine.md §1).
PERTURBATION_PCT = 0.20


def _ties(a: float, b: float) -> bool:
    return abs(a - b) <= RANK_TIE_REL_TOL * max(abs(a), abs(b))


def tie_groups(values: dict[str, float]) -> list[list[str]]:
    """Keys grouped by tied value, highest group first (deterministic).

    Members of a group are listed by name: tied values count as equal, so their
    order must not depend on differences below the tolerance.
    """
    ordered = sorted(values, key=lambda key: (-values[key], key))
    groups: list[list[str]] = []
    for key in ordered:
        if groups and _ties(values[groups[-1][0]], values[key]):
            groups[-1].append(key)
        else:
            groups.append([key])
    return [sorted(group) for group in groups]


def top_driver_group(values: dict[str, float]) -> list[str] | None:
    """The keys tied with the largest value, or ``None`` if indistinguishable.

    ``None`` when fewer than two values are given or when every value ties.
    """
    if len(values) < 2:
        return None
    top = tie_groups(values)[0]
    return None if len(top) == len(values) else sorted(top)


def _average_ranks(values: dict[str, float]) -> dict[str, float]:
    ranks: dict[str, float] = {}
    position = 1
    for group in tie_groups(values):
        average = position + (len(group) - 1) / 2.0
        for key in group:
            ranks[key] = average
        position += len(group)
    return ranks


def tie_aware_spearman(first: dict[str, float], second: dict[str, float]) -> float | None:
    """Spearman correlation on tie-averaged ranks; ``None`` when undefined."""
    keys = sorted(first)
    if len(keys) < 2 or set(keys) != set(second):
        return None
    ranks_a = _average_ranks(first)
    ranks_b = _average_ranks(second)
    xs = [ranks_a[k] for k in keys]
    ys = [ranks_b[k] for k in keys]
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    cov = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True))
    var_x = sum((x - mean_x) ** 2 for x in xs)
    var_y = sum((y - mean_y) ** 2 for y in ys)
    if var_x == 0.0 or var_y == 0.0:
        return None
    rho = cov / (var_x * var_y) ** 0.5
    return max(-1.0, min(1.0, rho))


def _calculate_spearman_rank(rank1: list[str], rank2: list[str]) -> float:
    """Spearman correlation of two strict (tie-free) orderings of the same items.

    Kept as the reference for tie-free orderings; the sensitivity analysis uses
    ``tie_aware_spearman`` because contributions can tie.
    """
    if len(rank1) <= 1 or len(rank1) != len(rank2):
        return 1.0

    pos1 = {item: i for i, item in enumerate(rank1)}
    pos2 = {item: i for i, item in enumerate(rank2)}

    n = len(rank1)
    d_sq_sum = sum((pos1[item] - pos2[item]) ** 2 for item in rank1)
    # Spearman's rho without ties: 1 - 6*sum(d^2) / (n*(n^2 - 1)). The denominator used to be
    # n*(n^3 - n), a factor n too large, which compressed every value toward 1.
    return 1.0 - (6.0 * d_sq_sum) / (n * (n**2 - 1))


def _snapshot(
    dimension_results: dict[str, DimensionResult],
) -> dict[str, DimensionResult]:
    """Independent copies of the dimension results.

    ``aggregate_composite`` populates ``effective_weight``/``contribution`` by
    mutating the ``DimensionResult`` objects it is given. Sensitivity re-runs
    aggregation once per perturbed scenario, so it must never hand the caller's
    objects to it — otherwise the final scenario's perturbed weights would
    overwrite the baseline contributions already published in the report and
    break the frozen exact-additivity invariant (``sum(C_d) == S_composite``,
    risk-engine.md §1, spec §22 L1).
    """
    return {dim_id: result.model_copy(deep=True) for dim_id, result in dimension_results.items()}


def _perturbed_weights(
    weights: dict[str, float], dimension: str, direction: float
) -> dict[str, float] | None:
    """Weights with ``dimension`` scaled by (1 + direction), others renormalized.

    ``None`` when renormalization is impossible (the scenario is then excluded).
    """
    perturbed = weights.get(dimension, 0.0) * (1.0 + direction)
    other_sum = sum(w for key, w in weights.items() if key != dimension)
    target_other_sum = 1.0 - perturbed
    if perturbed <= 0.0 or other_sum <= 0.0 or target_other_sum <= 0.0:
        return None
    return {
        key: (w * target_other_sum / other_sum if key != dimension else perturbed)
        for key, w in weights.items()
    }


def run_sensitivity_analysis(
    dimension_results: dict[str, DimensionResult],
    base_weights: dict[str, float] | None = None,
    perturbation_pct: float = PERTURBATION_PCT,
) -> SensitivityResult:
    """Composite range and four rank-stability measures under +/-20% weight changes."""
    baseline = aggregate_composite(_snapshot(dimension_results), custom_weights=base_weights)
    baseline_score = baseline.score
    weights = (
        dict(base_weights)
        if base_weights is not None
        else {k: DEFAULT_DIMENSION_WEIGHTS.get(k, 1.0 / 7.0) for k in dimension_results}
    )
    available = sorted(k for k, v in dimension_results.items() if v.score is not None)
    if not available or baseline_score is None:
        return SensitivityResult(
            baseline_score=baseline_score,
            min_score=baseline_score,
            max_score=baseline_score,
            score_range=0.0,
        )

    def contributions(result: CompositeResult) -> dict[str, float]:
        return {k: float(result.dimensions[k].contribution) for k in available}

    base_contrib = contributions(baseline)
    base_top = top_driver_group(base_contrib)
    base_band = get_severity_label(baseline_score)

    scenarios: list[SensitivityScenario] = []
    scores: list[float] = [baseline_score]
    rhos: list[float] = []
    top_same = 0
    band_same = 0
    excluded = 0
    for dim_id in available:
        if weights.get(dim_id, 0.0) <= 0.0:
            continue  # a zero weight scaled by 1.2 or 0.8 changes nothing
        for direction in (+perturbation_pct, -perturbation_pct):
            new_weights = _perturbed_weights(weights, dim_id, direction)
            if new_weights is None:
                excluded += 1
                continue
            result = aggregate_composite(_snapshot(dimension_results), custom_weights=new_weights)
            score = result.score
            if score is None:  # unreachable: at least one dimension is available
                excluded += 1
                continue
            scores.append(score)
            contrib = contributions(result)
            rho = tie_aware_spearman(base_contrib, contrib)
            if rho is not None:
                rhos.append(rho)
            if base_top is not None and top_driver_group(contrib) == base_top:
                top_same += 1
            if get_severity_label(score) == base_band:
                band_same += 1
            scenarios.append(
                SensitivityScenario(
                    perturbed_dimension=dim_id,
                    direction=direction,
                    weights=new_weights,
                    composite_score=score,
                    dimension_ranks=sorted(available, key=lambda k: (-contrib[k], k)),
                )
            )

    evaluated = len(scenarios)
    defined = len(available) >= 2 and evaluated > 0
    rank_defined = defined and tie_aware_spearman(base_contrib, base_contrib) is not None
    return SensitivityResult(
        baseline_score=baseline_score,
        min_score=min(scores),
        max_score=max(scores),
        score_range=max(scores) - min(scores),
        scenarios=scenarios,
        rank_spearman_mean=sum(rhos) / len(rhos) if rank_defined and rhos else None,
        rank_spearman_min=min(rhos) if rank_defined and rhos else None,
        top_driver_consistency=top_same / evaluated if defined and base_top is not None else None,
        severity_band_consistency=band_same / evaluated if defined else None,
        scenarios_evaluated=evaluated,
        scenarios_excluded=excluded,
    )
