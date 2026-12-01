"""Pydantic request/response schemas for company management.

Used by the company and financial-data APIs. Validation is strict at the
boundary so invalid data is rejected before it reaches the database.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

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
            created_at=obj.created_at.isoformat(),
        )


class CompanyDetail(BaseModel):
    """Full company representation with latest financial coverage."""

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

    @classmethod
    def from_orm(cls, obj: Any) -> CompanyDetail:
        return cls(
            id=str(obj.id),
            name=obj.name,
            sector=obj.sector,
            currency=obj.currency,
            description=obj.description,
            data_origin=obj.data_origin,
            generator_config=obj.generator_config,
            created_at=obj.created_at.isoformat(),
            updated_at=obj.updated_at.isoformat(),
        )