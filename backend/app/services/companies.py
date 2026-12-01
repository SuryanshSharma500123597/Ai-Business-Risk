"""Company service layer.

Owns all company-centric business logic and database access. Encapsulates
ownership checks so API handlers never need to repeat them.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database.models import Company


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
        company = Company(
            name=name,
            sector=sector,
            currency=currency,
            description=description,
            data_origin=data_origin,
            generator_config=generator_config,
            user_id=owner_id,
        )
        self.session.add(company)
        self.session.commit()
        self.session.refresh(company)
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

    def list_companies(self, owner_id: UUID) -> list[Company]:
        query = (
            select(Company)
            .where(Company.user_id == owner_id)
            .order_by(Company.created_at.desc())
        )
        return list(self.session.scalars(query).all())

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
        for key, value in update_data.items():
            setattr(company, key, value)
        self.session.commit()
        self.session.refresh(company)
        return company

    def delete_company(self, company_id: str, owner_id: UUID) -> bool:
        company = self.get_company(company_id, owner_id)
        if company is None:
            return False
        self.session.delete(company)
        self.session.commit()
        return True
