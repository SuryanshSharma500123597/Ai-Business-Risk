"""Explanation routes (M8 P1 step 7).

- GET /api/v1/analyses/{analysis_id}/explanations   layered explanations of a finished analysis

Read-only: never writes, never calls an LLM. Owner only (404 otherwise); the analysis
must be ``completed`` or ``needs_review`` (409 ``RUN_STATE_INVALID`` otherwise).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_user
from backend.app.schemas.explanations import ExplanationLayerOut, ExplanationsOut
from backend.app.services.analyses import AnalysisService
from backend.app.services.explanations import EXPLAINABLE_STATUSES, read_explanations
from backend.core.errors import AppError, ErrorCode
from backend.database.models import User
from backend.database.session import get_db

router = APIRouter(tags=["explanations"])


@router.get("/{analysis_id}/explanations", response_model=ExplanationsOut)
def get_explanations(
    analysis_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> ExplanationsOut:
    service = AnalysisService(session)
    analysis = service.owned_analysis(analysis_id, current_user.id)
    state = service.final_state(analysis) if analysis.status in EXPLAINABLE_STATUSES else None
    if state is None:
        raise AppError(
            ErrorCode.RUN_STATE_INVALID,
            "explanations are available once the analysis has finished",
            {"status": analysis.status},
        )
    return ExplanationsOut(
        layers=[
            ExplanationLayerOut(layer=layer.layer, payload=layer.payload, caveats=layer.caveats)
            for layer in read_explanations(session, analysis, state)
        ]
    )
