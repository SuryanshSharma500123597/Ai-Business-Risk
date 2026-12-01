"""FastAPI application factory.

Assembles all M8 routers into a single FastAPI application.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from backend.app.api import auth as auth_module
from backend.app.api import companies as companies_module
from backend.app.logging import configure_logging
from backend.app.security import require_jwt_secret
from backend.core.config import get_settings
from backend.core.errors import AppError
from backend.database.session import get_engine


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    configure_logging()
    # Fail fast: refuse to serve with no (or a too-short) JWT signing key.
    require_jwt_secret()
    yield
    get_engine().dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan)

    # --- Global AppError handler ---
    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
        status_map = {
            "VALIDATION_ERROR": 422,
            "UNAUTHORIZED": 401,
            "FORBIDDEN": 403,
            "NOT_FOUND": 404,
            "RATE_LIMITED": 429,
        }
        status_code = status_map.get(exc.code, 500)
        headers: dict[str, str] = {}
        retry_after = exc.details.get("retry_after_seconds")
        if exc.code == "RATE_LIMITED" and retry_after is not None:
            headers["Retry-After"] = str(retry_after)
        return JSONResponse(
            status_code=status_code,
            content={"error": {"code": exc.code, "message": exc.message, "details": exc.details}},
            headers=headers or None,
        )

    # --- Authentication ---
    app.include_router(auth_module.router, prefix="/api/v1/auth")

    # --- Companies ---
    app.include_router(companies_module.router, prefix="/api/v1/companies")

    # --- Health (unauthenticated, always available) ---
    @app.get("/api/v1/health")
    def health() -> dict[str, Any]:
        current = get_settings()
        with get_engine().connect() as conn:
            db_ok = conn.execute(text("SELECT 1")).scalar() == 1
        return {
            "status": "ok" if db_ok else "degraded",
            "db": db_ok,
            "llm": "configured" if current.llm_configured else "not_configured",
            "version": current.app_version,
        }

    return app


app = create_app()
