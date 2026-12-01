"""Company management routes.

Endpoints:
- POST   /api/v1/companies            create company
- GET    /api/v1/companies            list user's companies
- GET    /api/v1/companies/{id}       retrieve company
- PUT    /api/v1/companies/{id}       update company
- DELETE /api/v1/companies/{id}       delete company

Every endpoint enforces that the authenticated user owns the company being accessed.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_user
from backend.app.schemas.companies import (
    CompanyCreate,
    CompanyDetail,
    CompanySummary,
    CompanyUpdate,
)
from backend.app.services.companies import CompanyService
from backend.database.models import User
from backend.database.session import get_db

router = APIRouter(prefix="", tags=["companies"])


def get_company_service(session: Session = Depends(get_db)) -> CompanyService:
    return CompanyService(session)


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
    return CompanyDetail.from_orm(company)


@router.get("", response_model=list[CompanySummary])
def list_companies(
    current_user: User = Depends(get_current_user),
    service: CompanyService = Depends(get_company_service),
) -> list[CompanySummary]:
    return [CompanySummary.from_orm(c) for c in service.list_companies(current_user.id)]


@router.get("/{company_id}", response_model=CompanyDetail)
def get_company(
    company_id: str,
    current_user: User = Depends(get_current_user),
    service: CompanyService = Depends(get_company_service),
) -> CompanyDetail:
    company = service.get_company(company_id, owner_id=current_user.id)
    if company is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found")
    return CompanyDetail.from_orm(company)


@router.put("/{company_id}", response_model=CompanyDetail)
def update_company(
    company_id: str,
    payload: CompanyUpdate,
    current_user: User = Depends(get_current_user),
    service: CompanyService = Depends(get_company_service),
) -> CompanyDetail:
    company = service.update_company(company_id, payload, owner_id=current_user.id)
    if company is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found")
    return CompanyDetail.from_orm(company)


@router.delete("/{company_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_company(
    company_id: str,
    current_user: User = Depends(get_current_user),
    service: CompanyService = Depends(get_company_service),
) -> None:
    if service.delete_company(company_id, owner_id=current_user.id) is False:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found")
