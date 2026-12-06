"""Document extraction: propose monthly figures from an uploaded CSV or Excel file.

POST /api/v1/companies/{id}/documents/extract  (multipart ``file``)

Stateless: the file is read in memory, nothing is stored and no financial rows are written. The
caller reviews the proposal and submits it through the existing financials endpoint.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, File, UploadFile
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_user
from backend.app.services.companies import CompanyService
from backend.core.errors import AppError, ErrorCode
from backend.data_engine.ingest.document_extract import MAX_BYTES, ExtractionError, extract
from backend.database.models import User
from backend.database.session import get_db

router = APIRouter(prefix="", tags=["documents"])
standalone_router = APIRouter(prefix="", tags=["documents"])


class MatchedLabel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str
    field: str


class ExtractionResult(BaseModel):
    """Proposed monthly values; a month or field that is absent is "not found", never zero."""

    model_config = ConfigDict(extra="forbid")

    file_type: str
    months: list[str]
    values: dict[str, dict[str, float]]
    matched: list[MatchedLabel]
    unmapped: list[str]
    warnings: list[str]


@router.post(
    "/{company_id}/documents/extract", response_model=ExtractionResult, status_code=200
)
async def extract_document(
    company_id: str,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> Any:
    company = CompanyService(session).get_company(company_id, owner_id=current_user.id)
    if company is None:
        raise AppError(ErrorCode.NOT_FOUND, "company not found")
    if company.data_origin != "manual":
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            "files can only be used for a company created for manual data",
        )
    data = await file.read(MAX_BYTES + 1)
    try:
        return extract(data, file.filename or "")
    except ExtractionError as exc:
        raise AppError(ErrorCode.VALIDATION_ERROR, str(exc)) from None


@standalone_router.post("/extract", response_model=ExtractionResult, status_code=200)
async def extract_document_standalone(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
) -> Any:
    """Same as the company route, before a company exists (used to create one from a file)."""
    data = await file.read(MAX_BYTES + 1)
    try:
        return extract(data, file.filename or "")
    except ExtractionError as exc:
        raise AppError(ErrorCode.VALIDATION_ERROR, str(exc)) from None
