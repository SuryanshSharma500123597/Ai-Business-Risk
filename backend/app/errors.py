"""One error envelope for every API error (frozen api.md §1).

``{"error": {"code", "message", "details"}}`` with the documented stable codes, for:

- ``AppError`` raised by services and engines (status from ``STATUS_BY_CODE``);
- ``HTTPException`` raised by FastAPI/Starlette or route code (code from the
  HTTP status; headers such as ``WWW-Authenticate`` are preserved);
- request validation failures (422 ``VALIDATION_ERROR``). Pydantic's
  per-error ``input`` is dropped from ``details`` because it echoes the
  submitted value back, which for auth routes can be a password;
- any other exception (500 ``INTERNAL_ERROR`` with a correlation id; the
  exception itself is logged, never returned).
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.core.errors import AppError, ErrorCode, error_envelope

logger = logging.getLogger(__name__)

#: HTTP status per stable error code (api.md §1 table).
STATUS_BY_CODE: dict[str, int] = {
    ErrorCode.VALIDATION_ERROR: 422,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.DATA_COVERAGE_LOW: 409,
    ErrorCode.SCENARIO_OUT_OF_BOUNDS: 422,
    ErrorCode.SCENARIO_PENDING_CONFIRM: 409,
    ErrorCode.RUN_STATE_INVALID: 409,
    ErrorCode.GUARDRAIL_BLOCKED: 422,
    ErrorCode.UNAUTHORIZED: 401,
    ErrorCode.FORBIDDEN: 403,
    ErrorCode.RATE_LIMITED: 429,
    ErrorCode.INTERNAL_ERROR: 500,
}

#: Stable code for an HTTPException status. 405 (route exists, method does not)
#: has no documented code; it maps to NOT_FOUND ("no such operation").
_CODE_BY_STATUS: dict[int, str] = {
    400: ErrorCode.VALIDATION_ERROR,
    401: ErrorCode.UNAUTHORIZED,
    403: ErrorCode.FORBIDDEN,
    404: ErrorCode.NOT_FOUND,
    405: ErrorCode.NOT_FOUND,
    409: ErrorCode.RUN_STATE_INVALID,
    422: ErrorCode.VALIDATION_ERROR,
    429: ErrorCode.RATE_LIMITED,
}


class ErrorDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    details: dict[str, Any]


class ErrorResponse(BaseModel):
    """OpenAPI schema of every error body (``{"error": {code, message, details}}``)."""

    model_config = ConfigDict(extra="forbid")

    error: ErrorDetail


def error_responses(*statuses: int) -> dict[int | str, dict[str, Any]]:
    """``responses=`` entries documenting the envelope for the given statuses.

    Listing 422 here also replaces FastAPI's default ``{detail: [...]}`` schema,
    which this API never returns.
    """
    return {status: {"model": ErrorResponse} for status in statuses}


def _envelope(
    status_code: int,
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=jsonable_encoder(error_envelope(code, message, details)),
        headers=headers or None,
    )


def _validation_details(errors: list[Any]) -> dict[str, Any]:
    cleaned = []
    for err in errors:
        item = {k: v for k, v in dict(err).items() if k not in ("input", "url")}
        if "ctx" in item:  # ctx may hold exception objects; keep it printable
            item["ctx"] = {k: str(v) for k, v in dict(item["ctx"]).items()}
        cleaned.append(item)
    return {"errors": cleaned}


def install_error_handlers(app: FastAPI) -> None:
    """Register the envelope handlers on ``app``."""

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
        status_code = STATUS_BY_CODE.get(exc.code, 500)
        headers: dict[str, str] = {}
        retry_after = exc.details.get("retry_after_seconds")
        if exc.code == ErrorCode.RATE_LIMITED and retry_after is not None:
            headers["Retry-After"] = str(retry_after)
        return _envelope(status_code, exc.code, exc.message, exc.details, headers)

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _CODE_BY_STATUS.get(
            exc.status_code,
            ErrorCode.INTERNAL_ERROR if exc.status_code >= 500 else ErrorCode.VALIDATION_ERROR,
        )
        message = exc.detail if isinstance(exc.detail, str) else code.replace("_", " ").lower()
        details: dict[str, Any] = {} if isinstance(exc.detail, str) else {"detail": exc.detail}
        return _envelope(exc.status_code, code, message, details, dict(exc.headers or {}))

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return _envelope(
            422,
            ErrorCode.VALIDATION_ERROR,
            "request validation failed",
            _validation_details(list(exc.errors())),
        )

    @app.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
        correlation_id = uuid.uuid4().hex
        logger.exception("unhandled error (correlation_id=%s)", correlation_id)
        return _envelope(
            500,
            ErrorCode.INTERNAL_ERROR,
            "internal server error",
            {"correlation_id": correlation_id},
        )
