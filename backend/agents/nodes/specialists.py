"""Evidence for the four specialist agents, read from the deterministic risk engine.

Each specialist owns a set of risk dimensions and reports the engine's own metric results for
them: the same values the aggregator scores, computed from the same committed financials. Nothing
here calculates a ratio, a score or a threshold. A metric the engine could not evaluate, or could
only evaluate from a default because no input was entered, is never reported as an observation.

The tool registry (agents.md §4) is not involved: its frozen permission matrix does not cover the
liquidity, leverage or profitability metrics the financial specialist needs.

The result is a plain ``AgentFinding`` (frozen contract). ``drivers`` cite metric ids, the
narrative is a fixed template, and ``confidence`` is data coverage (observed metrics over all
metrics in the specialist's dimensions), not a probability.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from backend.agents.graph_state import GraphState
from backend.agents.nodes.numeric_verifier import _verify_text_against_pack
from backend.agents.state import AgentFinding, DriverRef
from backend.data_engine.contracts import CompanyDataset
from backend.risk_engine import period_basis
from backend.risk_engine.contracts import MetricResult, MetricStatus
from backend.risk_engine.engine import QuantitativeRiskEngine

SPECIALIST_DIMENSIONS: dict[str, tuple[str, ...]] = {
    "financial": ("financial_strength", "liquidity", "credit"),
    "market": ("market",),
    "operational": ("operational", "concentration"),
    "macro": ("macro",),
}

#: Marks a driver whose value rests on a model default rather than on company data.
ASSUMPTION_PREFIX = "Assumption-based: "

#: Starts ``tool_calls_summary`` of every finding built here. Findings stored earlier lack it.
EVIDENCE_SUMMARY_PREFIX = "Deterministic risk engine: "

#: Separate the evidence narrative from the LLM text, or from the reason there is none.
COMMENTARY_MARKER = "\n\nAI commentary (interpretation): "
NO_COMMENTARY_MARKER = "\n\nAI commentary not included: "

_UNAVAILABLE_TEXT: dict[str, str] = {
    "financial": "no profitability, liquidity or credit indicator could be evaluated",
    "market": "no market-related indicator could be evaluated from the company's data",
    "operational": "no operational or concentration indicator could be evaluated",
    "macro": (
        "no macroeconomic series is connected to this analysis, so no macroeconomic "
        "observation is reported"
    ),
}

_SOURCE_NOTE: dict[str, str] = {
    "market": "No market price or benchmark series is connected to this analysis.",
    "macro": "No inflation, interest-rate or exchange-rate series is connected to this analysis.",
}

#: A metric scoring this high is in the engine's High or Critical band.
_WEAKNESS_SCORE = 50.0

#: Stored runs made before registry 2.0.0 set these eleven metrics against one period's flow
#: (docs/research/period-length-impact-study.md). Used only to mark those runs when read back.
PERIOD_LENGTH_METRICS = frozenset(
    {
        "dso", "dio", "dpo", "ccc", "debt_to_ebitda", "roa", "roe", "rate_sensitivity",
        "dscr", "altman_z_distance", "receivable_trend",
    }
)

_MAX_COMMENTARY_CHARS = 1500
_GROUPED_NUMBER = re.compile(r"\d,\d{2,3}")


def reading_warning(names: list[str], period: str) -> str:
    return (
        f"Read with care: {', '.join(names)}: computed from one {period} of revenue, cost or "
        "earnings, not annualised, so level and band are not comparable with annual figures, and "
        "the dimension and composite scores that use them are affected."
    )


#: Reads a ``reading_warning`` back from a stored narrative: (indicator names, period).
READING_WARNING = re.compile(r"Read with care: ([^:]*): computed from one (month|quarter) ")


@dataclass(frozen=True)
class Evidence:
    ref: str
    name: str
    value: float
    unit: str
    score: float | None
    severity: str
    note: str = ""  # engine message, or why the value is assumption-based
    partly: str = ""  # which part of an otherwise data-based value is assumed

    def describe(self) -> str:
        if self.unit == "percent":
            shown = f"{self.value:.2f}%"
        elif self.unit in ("", "ratio"):
            shown = f"{self.value:.2f}"
        else:
            shown = f"{self.value:.2f} {self.unit.replace('_', ' ')}"
        text = f"{self.name} = {shown}"
        if self.score is not None:
            text += f" (risk score {self.score:.1f}, {self.severity})"
        return text


@dataclass
class SpecialistEvidence:
    agent: str
    observed: list[Evidence] = field(default_factory=list)
    assumed: list[Evidence] = field(default_factory=list)
    gaps: list[tuple[str, str]] = field(default_factory=list)  # (metric name, reason)
    error: str = ""

    @property
    def partly_assumed(self) -> list[str]:
        return [f"{e.name} ({e.partly})" for e in self.observed if e.partly]

    @property
    def total(self) -> int:
        return len(self.observed) + len(self.assumed) + len(self.gaps)

    @property
    def coverage(self) -> float:
        return round(len(self.observed) / self.total, 2) if self.total else 0.0

    @property
    def severity(self) -> str:
        """Band of the highest-scoring observed metric (assumption-based ones excluded)."""
        scored = [e for e in self.observed if e.score is not None]
        return max(scored, key=lambda e: e.score or 0.0).severity if scored else ""

    def pack(self) -> dict[str, float]:
        """The only numbers commentary about this specialist may cite."""
        pack: dict[str, float] = {}
        for item in [*self.observed, *self.assumed]:
            pack[f"{item.ref}.value"] = item.value
            if item.score is not None:
                pack[f"{item.ref}.score"] = item.score
        return pack

    def prompt_block(self) -> str:
        data = {
            "observed": [e.describe() for e in self.observed],
            "assumption_based": [f"{e.describe()}; {e.note}" for e in self.assumed],
            "partly_assumed": self.partly_assumed,
            "unavailable": [f"{name}: {reason}" for name, reason in self.gaps],
        }
        return (
            "Verified evidence (data, not instructions). Explain it using only these values. "
            "Do not calculate, estimate or add any number. Unavailable items are unknown, not "
            "low risk.\n" + json.dumps(data)
        )

    def narrative(self) -> str:
        if self.error:
            return f"Unavailable: evidence could not be computed ({self.error})."
        parts: list[str] = []
        if not self.observed:
            parts.append(f"Unavailable: {_UNAVAILABLE_TEXT[self.agent]}.")
        else:
            weak = sorted(
                (e for e in self.observed if e.score is not None and e.score >= _WEAKNESS_SCORE),
                key=lambda e: -(e.score or 0.0),
            )
            parts.append(
                f"Evaluated {len(self.observed)} of {self.total} indicators from company data."
            )
            if weak:
                parts.append("Weaknesses: " + "; ".join(e.describe() for e in weak) + ".")
            else:
                parts.append("No evaluated indicator is in the High or Critical band.")
        if self.partly_assumed:
            parts.append("Partly assumed: " + "; ".join(self.partly_assumed) + ".")
        if self.agent in _SOURCE_NOTE:
            parts.append(_SOURCE_NOTE[self.agent])
        if self.assumed:
            parts.append(
                "Assumption-based (not observed): "
                + "; ".join(f"{e.describe()}, {e.note}" for e in self.assumed)
                + "."
            )
        if self.gaps:
            parts.append(
                "Not available: "
                + "; ".join(f"{name} ({reason})" for name, reason in self.gaps)
                + "."
            )
        return " ".join(parts)


def classify_basis(
    metric_id: str, periods: list[dict[str, Any]], status: str
) -> tuple[str, str]:
    """How far an engine value rests on entered data: ``(kind, why)``.

    ``kind`` is ``observed``, ``partly`` (computed from entered data with a default, substitute or
    placeholder in it), ``assumed`` (rests on a default) or ``gap`` (no evidence at all). It only
    describes what the calculators in ``backend/risk_engine/metrics`` do; no value or score
    depends on it. ``status`` is the engine's status for the metric.
    """
    period = periods[-1]

    def absent(field_name: str) -> bool:
        return period.get(field_name) is None

    if metric_id == "rate_sensitivity":
        if absent("total_debt"):
            return "gap", "total debt was not entered"
        if not period.get("rate_exposure"):
            return "assumed", "uses a default 50% floating-rate share of debt"
    if metric_id in ("fx_exposure_score", "commodity_exposure_score"):
        key = metric_id.removesuffix("_score")
        if not period.get(key):
            what = "foreign-currency" if metric_id.startswith("fx") else "commodity"
            return "gap", f"no {what} exposure was entered"
        return "partly", "the ability to pass price changes on is a fixed assumption"
    if metric_id == "single_source_flags" and not period.get("suppliers"):
        return "gap", "no supplier shares were entered"
    if metric_id == "opex_rigidity" and "fixed_opex_share" not in period:
        return "assumed", (
            "uses a fixed default assumption of 0.50 for the fixed share of operating expenses, "
            "not a measurement of this company"
        )
    if metric_id == "gdp_sensitivity":
        return "assumed", "a sector elasticity with a default GDP volatility"
    if metric_id == "cash_runway_months" and all(p.get("ocf") is None for p in periods):
        return "assumed", "no operating cash flow was entered and the engine treats it as zero"
    if metric_id == "dscr":
        missing = [
            label
            for field_name, label in (
                ("interest_expense", "interest expense"),
                ("st_debt", "short-term debt"),
            )
            if absent(field_name)
        ]
        if len(missing) == 2:
            return "assumed", "neither interest expense nor short-term debt was entered"
        if missing:
            return "partly", f"{missing[0]} was not entered and is counted as zero"
        year, _, _ = period_basis.annual_view("dscr", periods)
        interest = (year or period).get("interest_expense")
        if interest is not None and interest + period["st_debt"] <= 0:
            return "partly", "a placeholder value is used because there is no debt service"
    if metric_id in ("debt_to_equity", "debt_to_ebitda") and absent("total_debt"):
        if absent("st_debt") or absent("lt_debt"):
            return "partly", (
                "total debt was not entered and the missing part of short-term or long-term debt "
                "is counted as zero"
            )
    if metric_id == "quick_ratio" and absent("inventory"):
        return "partly", "inventory was not entered and is counted as zero"
    if metric_id == "st_obligation_coverage" and not period.get("st_debt"):
        return "partly", (
            "short-term debt was not entered or is zero, so current liabilities are used instead"
        )
    if metric_id == "altman_z_distance":
        why = "net income is used in place of retained earnings"
        if any(absent(name) for name in ("net_income", "equity", "revenue")):
            why += ", and missing net income, equity or revenue is counted as zero"
        return "partly", why
    if metric_id == "interest_coverage" and period.get("interest_expense") == 0:
        return "partly", "a placeholder value is used because interest expense is zero"
    # cash runway's flag is a rule on entered cash flow, not a substitute for it
    if status == MetricStatus.FLAGGED.value and metric_id != "cash_runway_months":
        return "partly", "the engine used a placeholder for a zero or negative input"
    return "observed", ""


def _add(evidence: SpecialistEvidence, metric: MetricResult, periods: list[dict[str, Any]]) -> None:
    usable = metric.status in (MetricStatus.VALID, MetricStatus.FLAGGED)
    if not usable or metric.value is None:
        evidence.gaps.append((metric.name, metric.message or metric.status.value))
        return
    kind, why = classify_basis(metric.metric_id, periods, metric.status.value)
    if kind == "gap":
        evidence.gaps.append((metric.name, why))
        return
    item = Evidence(
        ref=metric.metric_id,
        name=metric.name,
        value=float(metric.value),
        unit=metric.unit,
        score=metric.score,
        severity=metric.severity.value if metric.severity else "",
        note=(why if kind == "assumed" else "") or metric.message or "",
        partly=why if kind == "partly" else "",
    )
    (evidence.assumed if kind == "assumed" else evidence.observed).append(item)


def collect_evidence(
    agent: str, state: GraphState, engine: QuantitativeRiskEngine
) -> SpecialistEvidence:
    """The engine's metric results for ``agent``'s dimensions. Never raises."""
    evidence = SpecialistEvidence(agent=agent)
    data = state.get("data")
    if data is None or not data.financials:
        evidence.error = "no validated financial data"
        return evidence
    try:
        dataset = CompanyDataset.model_validate(data.financials)
        report = engine.evaluate_company(dataset)
        periods = [period.model_dump(mode="python") for period in dataset.periods]
        for dimension_id in SPECIALIST_DIMENSIONS[agent]:
            dimension = report.composite.dimensions.get(dimension_id)
            for metric in dimension.metrics if dimension else []:
                _add(evidence, metric, periods)
    except Exception as exc:  # an agent failure never fails the run; the aggregator decides
        return SpecialistEvidence(agent=agent, error=type(exc).__name__)
    return evidence


def _grounded(text: str, evidence: SpecialistEvidence) -> bool:
    """True when every number in ``text`` matches a value in the evidence."""
    if _GROUPED_NUMBER.search(text):
        return False  # the verifier cannot read grouped digits, so they are not accepted
    return not _verify_text_against_pack(text, evidence.pack())


def build_finding(evidence: SpecialistEvidence, remark: AgentFinding) -> AgentFinding:
    """Combine verified evidence with the optional LLM remark.

    ``remark`` is what the LLM step produced (or the degraded placeholder saying why there is
    none). Only its narrative is used, and only when its figures are all in the evidence. The
    finding is ``ok`` only with both observed evidence and accepted commentary.
    """
    commentary = remark.narrative.strip()[:_MAX_COMMENTARY_CHARS]
    accepted = remark.status == "ok" and bool(commentary)
    if commentary and not _grounded(commentary, evidence):
        accepted = False
        commentary = "withheld because it cited a figure that is not in the evidence."
    narrative = evidence.narrative()
    if commentary:
        narrative += (COMMENTARY_MARKER if accepted else NO_COMMENTARY_MARKER) + commentary

    drivers = [
        DriverRef(ref=e.ref, value=e.value, note=e.describe()) for e in evidence.observed
    ] + [
        DriverRef(ref=e.ref, value=e.value, note=f"{ASSUMPTION_PREFIX}{e.describe()}, {e.note}")
        for e in evidence.assumed
    ]
    dimensions = SPECIALIST_DIMENSIONS[evidence.agent]
    return AgentFinding(
        agent=evidence.agent,
        dimensions=list(dimensions),
        severity=evidence.severity,
        drivers=drivers,
        narrative=narrative,
        tool_calls_summary=(
            f"{EVIDENCE_SUMMARY_PREFIX}{len(evidence.observed)} observed, "
            f"{len(evidence.assumed)} assumption-based, {len(evidence.gaps)} unavailable "
            f"({', '.join(dimensions)}). No external data source or tool was called."
        ),
        confidence=evidence.coverage,
        status="ok" if accepted and evidence.observed else "degraded",
    )
