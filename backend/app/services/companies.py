"""Company service layer.

Owns all company-centric business logic and database access. Encapsulates
ownership checks so API handlers never need to repeat them.

Data ingestion (Phase E):

- a ``synthetic`` company created with a ``generator_config`` gets its financial
  periods generated deterministically (``generate_company``) and stored through
  ``save_company`` (full validation + coverage gate) in the same transaction;
- a ``manual`` company receives periods through ``add_financials``
  (``append_periods``: the combined dataset is validated and gated);
- a company without periods can be created (as before), but an analysis of it
  fails at the coverage gate.
"""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.services.analyses import delete_company_analyses
from backend.app.services.audit import record_audit
from backend.core.errors import AppError, ErrorCode
from backend.data_engine.contracts import (
    CompanyDataset,
    CompanyProfile,
    DataOrigin,
    PeriodFinancials,
    SyntheticCompanyConfig,
    ValidationReport,
)
from backend.data_engine.ingest.synthetic import generate_company
from backend.data_engine.storage import append_periods, load_company, save_company
from backend.data_engine.validate.manual_input import check_manual_periods
from backend.data_engine.validate.schema_checks import validate_dataset
from backend.database.models import Company, FinancialPeriod


def coverage_summary(report: ValidationReport) -> dict[str, Any]:
    """The api.md ``coverage_report`` shape."""
    return {
        "required_pct": report.required_pct,
        "optional_pct": report.optional_pct,
        "missing_required": [issue.concept for issue in report.missing_required],
        "warnings": list(report.warnings),
    }


def _manual_findings(periods: list[PeriodFinancials]) -> list[str]:
    """Manual-input findings on stored periods, for disclosure (nothing is blocked here)."""
    ends = [period.period_end for period in periods]
    return [
        f"{issue.code} (period ending {ends[issue.period_index or 0]}): {issue.detail}"
        for issue in check_manual_periods(periods, today=date.today())
    ]


def _check_profile(**fields: Any) -> None:
    """Refuse company metadata that stored data could never be loaded with.

    Analyses and period uploads load a ``CompanyProfile``; a company that cannot form one
    would be created and then fail with a server error.
    """
    try:
        CompanyProfile.model_validate(fields)
    except ValidationError as exc:
        raise _validation_error(exc, "company profile") from None


def _validation_error(exc: ValidationError, what: str) -> AppError:
    errors = [
        {k: v for k, v in dict(e).items() if k not in ("input", "url", "ctx")}
        for e in exc.errors()
    ]
    return AppError(ErrorCode.VALIDATION_ERROR, f"invalid {what}", {"errors": errors})


class CompanyService:
    """Service for company CRUD operations with ownership enforcement."""

    def __init__(self, session: Session) -> None:
        self.session = session

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------

    def create_company(
        self,
        name: str,
        sector: str,
        currency: str = "INR",
        description: str | None = None,
        data_origin: str = "synthetic",
        generator_config: dict[str, Any] | None = None,
        *,
        owner_id: UUID,
    ) -> Company:
        if generator_config is not None:
            if data_origin != "synthetic":
                raise AppError(
                    ErrorCode.VALIDATION_ERROR,
                    "generator_config is only allowed when data_origin is 'synthetic'",
                )
            return self._create_synthetic(
                name, sector, currency, description, generator_config, owner_id
            )
        _check_profile(
            name=name,
            sector=sector,
            currency=currency,
            description=description,
            data_origin=data_origin,
        )
        company = Company(
            name=name,
            sector=sector,
            currency=currency,
            description=description,
            data_origin=data_origin,
            generator_config=None,
            user_id=owner_id,
        )
        self.session.add(company)
        self.session.flush()
        self._audit(owner_id, "company.create", company, {"data_origin": data_origin})
        self.session.commit()
        self.session.refresh(company)
        return company

    def _create_synthetic(
        self,
        name: str,
        sector: str,
        currency: str,
        description: str | None,
        generator_config: dict[str, Any],
        owner_id: UUID,
    ) -> Company:
        try:
            config = SyntheticCompanyConfig.model_validate(
                {"sector": sector, "currency": currency, **generator_config}
            )
        except ValidationError as exc:
            raise _validation_error(exc, "generator_config") from None
        if config.sector.value != sector or config.currency != currency:
            raise AppError(
                ErrorCode.VALIDATION_ERROR,
                "generator_config sector/currency must match the company's",
                {"sector": sector, "currency": currency},
            )
        generated = generate_company(config)
        try:
            profile = CompanyProfile(
                name=name,
                sector=config.sector,
                currency=config.currency,
                data_origin=DataOrigin.SYNTHETIC,
                description=description,
            )
        except ValidationError as exc:
            raise _validation_error(exc, "company profile") from None
        dataset = CompanyDataset(
            profile=profile, periods=generated.periods, generator_config=config
        )
        try:
            company_id = save_company(self.session, dataset, owner_id=owner_id)
            record_audit(
                self.session,
                actor=str(owner_id),
                action="company.create",
                object_type="company",
                object_id=str(company_id),
                payload={"data_origin": "synthetic", "periods": len(dataset.periods)},
            )
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise
        company = self.session.get(Company, company_id)
        if company is None:  # pragma: no cover - just committed in this session
            raise AppError(ErrorCode.INTERNAL_ERROR, "company vanished after creation")
        return company

    def get_company(self, company_id: str, owner_id: UUID) -> Company | None:
        try:
            cid = UUID(company_id)
        except (ValueError, AttributeError):
            return None
        company = self.session.get(Company, cid)
        if company is None:
            return None
        if company.user_id != owner_id:
            return None
        return company

    def list_companies(
        self, owner_id: UUID, *, limit: int = 50, offset: int = 0
    ) -> tuple[int, list[Company]]:
        total = self.session.scalar(
            select(func.count()).select_from(Company).where(Company.user_id == owner_id)
        )
        query = (
            select(Company)
            .where(Company.user_id == owner_id)
            .order_by(Company.created_at.desc(), Company.id)
            .limit(limit)
            .offset(offset)
        )
        return int(total or 0), list(self.session.scalars(query).all())

    def update_company(
        self,
        company_id: str,
        payload: Any,
        owner_id: UUID,
    ) -> Company | None:
        company = self.get_company(company_id, owner_id)
        if company is None:
            return None
        update_data = (
            payload.model_dump(exclude_unset=True)
            if hasattr(payload, "model_dump")
            else dict(payload)
        )
        data_fields = {"data_origin", "generator_config", "sector", "currency"} & set(update_data)
        if data_fields and self.period_count(company) > 0:
            raise AppError(
                ErrorCode.VALIDATION_ERROR,
                "these fields describe stored financial data and cannot change once periods "
                "exist; create a new company instead",
                {"fields": sorted(data_fields)},
            )
        if data_fields:
            _check_profile(
                **{
                    field: update_data.get(field, getattr(company, field))
                    for field in CompanyProfile.model_fields
                }
            )
        for key, value in update_data.items():
            setattr(company, key, value)
        self._audit(owner_id, "company.update", company, {"fields": sorted(update_data)})
        self.session.commit()
        self.session.refresh(company)
        return company

    def delete_company(self, company_id: str, owner_id: UUID) -> bool:
        company = self.get_company(company_id, owner_id)
        if company is None:
            return False
        # Analyses reference the company without ON DELETE CASCADE (migration 0001).
        delete_company_analyses(self.session, company.id)
        self._audit(owner_id, "company.delete", company, None)
        self.session.delete(company)
        self.session.commit()
        return True

    def _audit(
        self, actor: UUID, action: str, company: Company, payload: dict[str, Any] | None
    ) -> None:
        record_audit(
            self.session,
            actor=str(actor),
            action=action,
            object_type="company",
            object_id=str(company.id),
            payload=payload,
        )

    # ------------------------------------------------------------------
    # Financial data
    # ------------------------------------------------------------------

    def periods(self, company: Company) -> list[FinancialPeriod]:
        """The company's stored periods, oldest first (metadata only)."""
        return list(
            self.session.scalars(
                select(FinancialPeriod)
                .where(FinancialPeriod.company_id == company.id)
                .order_by(FinancialPeriod.period_end, FinancialPeriod.source)
            )
        )

    def period_count(self, company: Company) -> int:
        count = self.session.scalar(
            select(func.count())
            .select_from(FinancialPeriod)
            .where(FinancialPeriod.company_id == company.id)
        )
        return int(count or 0)

    def coverage(self, company: Company) -> dict[str, Any] | None:
        """Coverage report of the stored dataset, or ``None`` when it has no periods."""
        if self.period_count(company) == 0:
            return None
        dataset = load_company(self.session, company.id)
        if dataset is None:  # pragma: no cover - the company row was just read
            return None
        summary = coverage_summary(validate_dataset(dataset))
        if dataset.profile.data_origin is DataOrigin.MANUAL:
            summary["warnings"] += _manual_findings(dataset.periods)
        return summary

    def add_financials(
        self,
        company: Company,
        periods: list[dict[str, Any]],
        *,
        currency: str | None = None,
        unit: str | None = None,
    ) -> tuple[int, dict[str, Any]]:
        """Validate and append manual periods; returns (periods added, coverage)."""
        if company.data_origin != "manual":
            raise AppError(
                ErrorCode.VALIDATION_ERROR,
                "financial periods can only be added to a company with data_origin 'manual'",
                {"data_origin": company.data_origin},
            )
        try:
            parsed = [PeriodFinancials.model_validate(p) for p in periods]
        except ValidationError as exc:
            raise _validation_error(exc, "financial period") from None
        if currency is not None and currency != company.currency:
            raise AppError(
                ErrorCode.VALIDATION_ERROR,
                "the supplied currency differs from the company currency; nothing is converted",
                {"company_currency": company.currency},
            )
        stored = load_company(self.session, company.id)
        findings = check_manual_periods(
            parsed, stored.periods if stored else [], today=date.today()
        )
        invalid = [issue.model_dump() for issue in findings if issue.severity == "error"]
        if invalid:
            raise AppError(
                ErrorCode.VALIDATION_ERROR, "invalid financial periods", {"errors": invalid}
            )
        try:
            append_periods(self.session, company.id, parsed)
            self._audit(
                company.user_id, "company.financials.add", company, {"periods": len(parsed)}
            )
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise
        summary = self.coverage(company)
        assert summary is not None  # periods were just stored
        if currency is None:
            summary["warnings"].append(
                f"CURRENCY_UNCONFIRMED: amounts are assumed to be in {company.currency}"
            )
        if unit is None:
            summary["warnings"].append(
                "UNIT_UNCONFIRMED: amounts are assumed to be whole currency units"
            )
        return len(parsed), summary
