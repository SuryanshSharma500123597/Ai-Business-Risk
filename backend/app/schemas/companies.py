"""Pydantic request/response schemas for company management.

Used by the company and financial-data APIs. Validation is strict at the
boundary so invalid data is rejected before it reaches the database.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.app.timestamps import iso_utc

# Allowed data sources (frozen in backend/database/models.py).
VALID_DATA_ORIGIN = ("synthetic", "manual", "edgar")


class CompanyCreate(BaseModel):
    """Request body for company creation."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    sector: str = Field(min_length=1, max_length=128)
    currency: str = Field(default="INR", max_length=3)
    description: str | None = Field(default=None, max_length=1000)
    data_origin: str = Field(default="synthetic", pattern=r"^(synthetic|manual|edgar)$")
    generator_config: dict[str, Any] | None = None

    @field_validator("name", "sector", "description", "currency")
    @classmethod
    def strip_strings(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip()


class CompanyUpdate(BaseModel):
    """Request body for company update (partial)."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=255)
    sector: str | None = Field(default=None, min_length=1, max_length=128)
    currency: str | None = Field(default=None, max_length=3)
    description: str | None = Field(default=None, max_length=1000)
    data_origin: str | None = Field(default=None, pattern=r"^(synthetic|manual|edgar)$")
    generator_config: dict[str, Any] | None = None

    @field_validator("name", "sector", "description", "currency")
    @classmethod
    def strip_strings(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip()


class CompanySummary(BaseModel):
    """Lightweight company representation used in list responses."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: str
    name: str
    sector: str
    currency: str
    data_origin: str
    created_at: str

    @classmethod
    def from_orm(cls, obj: Any) -> CompanySummary:
        return cls(
            id=str(obj.id),
            name=obj.name,
            sector=obj.sector,
            currency=obj.currency,
            data_origin=obj.data_origin,
            created_at=iso_utc(obj.created_at),
        )


class CompanyList(BaseModel):
    """Paginated company list (api.md §1: ``{total, items}``, limit/offset)."""

    model_config = ConfigDict(extra="forbid")

    total: int
    items: list[CompanySummary]


class CoverageReport(BaseModel):
    """Required/optional concept coverage of the stored dataset (api.md companies)."""

    model_config = ConfigDict(extra="forbid")

    required_pct: float
    optional_pct: float
    missing_required: list[str]
    warnings: list[str]


class FinancialsIngest(BaseModel):
    """Manual financial periods to add (canonical ``PeriodFinancials`` objects).

    ``currency`` and ``unit`` are optional confirmations. Nothing is converted or rescaled:
    a different currency is rejected, and only whole currency units are accepted.
    """

    model_config = ConfigDict(extra="forbid")

    periods: list[dict[str, Any]] = Field(min_length=1, max_length=120)
    currency: Literal["INR", "USD", "EUR"] | None = None
    unit: Literal["units"] | None = None


class FinancialsIngestResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_id: str
    periods_added: int
    period_count: int
    coverage_report: CoverageReport


class PeriodSummary(BaseModel):
    """One stored financial period (metadata; figures are not returned here)."""

    model_config = ConfigDict(extra="forbid")

    period_start: str
    period_end: str
    fiscal_year: int | None
    quarter: int | None
    frequency: str
    source: str


class CompanyDetail(BaseModel):
    """Full company representation: stored periods and their coverage (api.md)."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: str
    name: str
    sector: str
    currency: str
    description: str | None
    data_origin: str
    generator_config: dict[str, Any] | None
    created_at: str
    updated_at: str
    period_count: int = 0
    periods: list[PeriodSummary] = Field(default_factory=list)
    coverage_report: CoverageReport | None = None

    @classmethod
    def from_orm(
        cls,
        obj: Any,
        *,
        periods: list[Any] | None = None,
        coverage_report: dict[str, Any] | None = None,
    ) -> CompanyDetail:
        rows = periods or []
        return cls(
            period_count=len(rows),
            periods=[
                PeriodSummary(
                    period_start=p.period_start.isoformat(),
                    period_end=p.period_end.isoformat(),
                    fiscal_year=p.fiscal_year,
                    quarter=p.quarter,
                    frequency=p.frequency,
                    source=p.source,
                )
                for p in rows
            ],
            coverage_report=(
                CoverageReport(**coverage_report) if coverage_report is not None else None
            ),
            id=str(obj.id),
            name=obj.name,
            sector=obj.sector,
            currency=obj.currency,
            description=obj.description,
            data_origin=obj.data_origin,
            generator_config=obj.generator_config,
            created_at=iso_utc(obj.created_at),
            updated_at=iso_utc(obj.updated_at),
        )