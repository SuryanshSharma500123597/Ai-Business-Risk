"""Response schemas for specialist findings and the on-demand grounded explanation."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict


class EvidenceOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    metric_id: str
    name: str
    dimension: str
    value: float
    unit: str
    score: float | None
    severity: str | None
    basis: Literal["observed", "partly_assumed", "assumption", "unknown"]
    basis_note: str = ""  # what was assumed, when the basis is not "observed"


class UnavailableMetricOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    metric_id: str
    name: str
    dimension: str
    reason: str


class SpecialistFindingOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent: str
    dimensions: list[str]
    data_status: Literal["analysed", "unavailable", "not_recorded"]
    severity: str | None
    #: share of the specialist's indicators that could be evaluated from company data
    data_coverage: float | None
    summary: str
    ai_commentary: str | None
    ai_commentary_note: str | None
    evidence: list[EvidenceOut]
    unavailable: list[UnavailableMetricOut]


class FindingsOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[SpecialistFindingOut]


class ExplanationSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    title: str
    body: str


class ExplanationItemOut(BaseModel):
    """One High or Critical indicator with its interpretation and who wrote it."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    dimension: str
    evidence: str
    basis: Literal["observed", "partly_assumed", "assumption", "unknown"]
    basis_note: str = ""
    reading_note: str = ""  # set when the value is not comparable with an annual figure
    written_by: Literal["ai", "application"]
    implication: str
    investigate: str


class AiExplanationOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: "ai": at least one item of "implications" and "investigate" was written by an LLM and passed
    #: the checks; every other text, and any item marked "application text", is the application's.
    #: "deterministic": ``sections`` are built entirely by the application.
    source: Literal["ai", "deterministic"]
    fallback_reason: str | None
    facts: list[str]
    sections: list[ExplanationSection]
    #: the same content as the "implications" and "investigate" sections, one entry per indicator
    items: list[ExplanationItemOut]
    omitted_items: int  # High or Critical indicators beyond the listing limit
    unavailable: list[str]  # "indicator: reason"
    unavailable_omitted: int
    disclaimer: str
