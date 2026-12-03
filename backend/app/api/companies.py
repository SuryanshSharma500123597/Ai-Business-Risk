"""Company management routes.

Endpoints:
- POST   /api/v1/companies                    create company (synthetic: data generated)
- GET    /api/v1/companies                    list the user's companies ({total, items})
- GET    /api/v1/companies/{id}               company + stored periods + coverage
- PUT    /api/v1/companies/{id}               update company metadata
- DELETE /api/v1/companies/{id}               delete company
- POST   /api/v1/companies/{id}/financials    add manual financial periods

Every endpoint enforces that the authenticated user owns the company being
accessed; another user's company is reported as 404 (its existence is not
disclosed).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_user
from backend.app.schemas.companies import (
    CompanyCreate,
    CompanyDetail,
    CompanyList,
    CompanySummary,
    CompanyUpdate,
    CoverageReport,
    FinancialsIngest,
    FinancialsIngestResult,
)
from backend.app.services.companies import CompanyService
from backend.core.errors import AppError, ErrorCode
from backend.database.models import Company, User
from backend.database.session import get_db

router = APIRouter(prefix="", tags=["companies"])


def get_company_service(session: Session = Depends(get_db)) -> CompanyService:
    return CompanyService(session)


def _not_found() -> AppError:
    return AppError(ErrorCode.NOT_FOUND, "company not found")


def _detail(service: CompanyService, company: Company) -> CompanyDetail:
    return CompanyDetail.from_orm(
        company,
        periods=service.periods(company),
        coverage_report=service.coverage(company),
    )


@router.post("", response_model=CompanyDetail, status_code=status.HTTP_201_CREATED)
def create_company(
    payload: CompanyCreate,
    current_user: User = Depends(get_current_user),
    service: CompanyService = Depends(get_company_service),
) -> CompanyDetail:
    company = service.create_company(
        payload.name,
        payload.sector,
        currency=payload.currency,
        description=payload.description,
        data_origin=payload.data_origin,
        generator_config=payload.generator_config,
        owner_id=current_user.id,
    )
    return _detail(service, company)


@router.get("", response_model=CompanyList)
def list_companies(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    service: CompanyService = Depends(get_company_service),
) -> CompanyList:
    total, companies = service.list_companies(current_user.id, limit=limit, offset=offset)
    return CompanyList(total=total, items=[CompanySummary.from_orm(c) for c in companies])


@router.get("/{company_id}", response_model=CompanyDetail)
def get_company(
    company_id: str,
    current_user: User = Depends(get_current_user),
    service: CompanyService = Depends(get_company_service),
) -> CompanyDetail:
    company = service.get_company(company_id, owner_id=current_user.id)
    if company is None:
        raise _not_found()
    return _detail(service, company)


@router.put("/{company_id}", response_model=CompanyDetail)
def update_company(
    company_id: str,
    payload: CompanyUpdate,
    current_user: User = Depends(get_current_user),
    service: CompanyService = Depends(get_company_service),
) -> CompanyDetail:
    company = service.update_company(company_id, payload, owner_id=current_user.id)
    if company is None:
        raise _not_found()
    return _detail(service, company)


@router.delete("/{company_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_company(
    company_id: str,
    current_user: User = Depends(get_current_user),
    service: CompanyService = Depends(get_company_service),
) -> None:
    if service.delete_company(company_id, owner_id=current_user.id) is False:
        raise _not_found()


@router.post(
    "/{company_id}/financials",
    response_model=FinancialsIngestResult,
    status_code=status.HTTP_201_CREATED,
)
def add_financials(
    company_id: str,
    payload: FinancialsIngest,
    current_user: User = Depends(get_current_user),
    service: CompanyService = Depends(get_company_service),
) -> FinancialsIngestResult:
    company = service.get_company(company_id, owner_id=current_user.id)
    if company is None:
        raise _not_found()
    added, coverage = service.add_financials(
        company, payload.periods, currency=payload.currency, unit=payload.unit
    )
    return FinancialsIngestResult(
        company_id=str(company.id),
        periods_added=added,
        period_count=service.period_count(company),
        coverage_report=CoverageReport(**coverage),
    )
