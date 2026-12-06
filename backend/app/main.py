"""FastAPI application factory.

Assembles all M8 routers into a single FastAPI application.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from sqlalchemy import text

from backend.app.api import analyses as analyses_module
from backend.app.api import auth as auth_module
from backend.app.api import breach_policies as breach_policies_module
from backend.app.api import companies as companies_module
from backend.app.api import documents as documents_module
from backend.app.api import explanations as explanations_module
from backend.app.api import stress_tests as stress_tests_module
from backend.app.api import weights_audit as weights_audit_module
from backend.app.errors import error_responses, install_error_handlers
from backend.app.logging import configure_logging
from backend.app.security import require_jwt_secret
from backend.app.services.analyses import AnalysisRunner, recover_orphaned_analyses
from backend.core.config import get_settings
from backend.database.session import get_engine, get_session_factory


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    configure_logging()
    # Fail fast: refuse to serve with no (or a too-short) JWT signing key.
    require_jwt_secret()
    # In-process runs do not survive a restart (frozen: no cross-restart resume).
    recover_orphaned_analyses(app.state.session_factory)
    yield
    get_engine().dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan)

    # --- One error envelope for every error (api.md §1) ---
    install_error_handlers(app)
    # Documented on every authenticated router (OpenAPI).
    common = error_responses(401, 403, 404, 409, 422)

    # --- Authentication ---
    app.include_router(
        auth_module.router, prefix="/api/v1/auth", responses=error_responses(401, 422, 429)
    )

    # --- Companies ---
    app.include_router(companies_module.router, prefix="/api/v1/companies", responses=common)
    app.include_router(documents_module.router, prefix="/api/v1/companies", responses=common)
    app.include_router(
        documents_module.standalone_router, prefix="/api/v1/documents", responses=common
    )

    # --- Analyses, results, scenarios (Phase E) ---
    app.state.analysis_runner = AnalysisRunner()
    # Resolved per call, so it always uses the currently configured engine.
    app.state.session_factory = lambda: get_session_factory()()
    app.include_router(analyses_module.company_router, prefix="/api/v1/companies", responses=common)
    app.include_router(analyses_module.analysis_router, prefix="/api/v1/analyses", responses=common)
    app.include_router(
        analyses_module.scenario_router, prefix="/api/v1/scenarios", responses=common
    )

    # --- Weights and audit (Phase E3) ---
    app.include_router(
        weights_audit_module.weights_router, prefix="/api/v1/weights", responses=common
    )
    app.include_router(weights_audit_module.audit_router, prefix="/api/v1/audit", responses=common)

    # --- Breach policies (M8 P1) ---
    app.include_router(
        breach_policies_module.router, prefix="/api/v1/breach-policies", responses=common
    )

    # --- Stress tests (M8 P1) ---
    app.include_router(
        stress_tests_module.analysis_stress_router, prefix="/api/v1/analyses", responses=common
    )
    app.include_router(
        stress_tests_module.stress_router, prefix="/api/v1/stress-tests", responses=common
    )

    # --- Explanations (M8 P1) ---
    app.include_router(
        explanations_module.router, prefix="/api/v1/analyses", responses=common
    )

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
