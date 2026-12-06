"""The company data a what-if may run on: exactly what its analysis was computed from.

Read-only. The same guards as stress tests apply (finished analysis, unchanged data, enough data
for the digital twin); nothing is written.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from backend.app.services.analyses import dataset_sha256
from backend.core.errors import AppError, ErrorCode
from backend.data_engine.contracts import CompanyDataset
from backend.data_engine.storage import load_company
from backend.database.models import Analysis
from backend.simulation.assumptions import missing_twin_inputs


def analysis_dataset(session: Session, analysis: Analysis) -> CompanyDataset:
    if analysis.status not in ("completed", "needs_review"):
        raise AppError(
            ErrorCode.RUN_STATE_INVALID,
            "what-if comparisons need a completed or needs_review analysis",
            {"status": analysis.status},
        )
    dataset = load_company(session, analysis.company_id)
    expected = (analysis.input_snapshot or {}).get("dataset_sha256")
    if dataset is None or expected is None or dataset_sha256(dataset) != expected:
        raise AppError(
            ErrorCode.RUN_STATE_INVALID,
            "the company's financial data changed after this analysis; start a new analysis "
            "to compare the current data",
        )
    gap = missing_twin_inputs(dataset)
    if gap is not None:
        raise AppError(ErrorCode.VALIDATION_ERROR, gap)
    return dataset
