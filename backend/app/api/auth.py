"""Authentication routes: registration, login, and current-user retrieval.

These endpoints establish the authentication boundary for all other APIs.
They expose no business data and return no password hashes.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_user
from backend.app.rate_limit import login_throttle, register_throttle
from backend.app.schemas.auth import TokenResponse, UserCreate, UserLogin, UserResponse
from backend.app.security import access_token_ttl_seconds, create_access_token
from backend.app.services.audit import record_audit
from backend.app.services.auth import AuthService
from backend.core.errors import AppError, ErrorCode
from backend.database.models import User
from backend.database.session import get_db

router = APIRouter(prefix="", tags=["authentication"])


def get_auth_service(session: Session = Depends(get_db)) -> AuthService:
    return AuthService(session)


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: UserCreate,
    request: Request,
    service: AuthService = Depends(get_auth_service),
) -> TokenResponse:
    retry_after = register_throttle.acquire(_client_ip(request))
    if retry_after:
        raise AppError(
            ErrorCode.RATE_LIMITED,
            "too many registration attempts; try again later",
            {"retry_after_seconds": retry_after},
        )
    user = service.register(email=payload.email, password=payload.password)
    # Audit the new account (no email or password in the payload).
    record_audit(
        service.session,
        actor=str(user.id),
        action="user.register",
        object_type="user",
        object_id=str(user.id),
    )
    service.session.commit()
    token = create_access_token(subject=user.id)
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=access_token_ttl_seconds(),
        user=UserResponse.from_orm(user),
    )


@router.post("/login", response_model=TokenResponse, status_code=status.HTTP_200_OK)
def login(
    payload: UserLogin,
    request: Request,
    service: AuthService = Depends(get_auth_service),
) -> TokenResponse:
    client_ip = _client_ip(request)
    # Reserve the attempt *before* verifying so parallel guesses cannot all pass the check.
    retry_after = login_throttle.acquire(payload.email, client_ip)
    if retry_after:
        raise AppError(
            ErrorCode.RATE_LIMITED,
            "too many failed login attempts; try again later",
            {"retry_after_seconds": retry_after},
        )
    try:
        user, token = service.login(email=payload.email, password=payload.password)
    except AppError as exc:
        if exc.code != ErrorCode.UNAUTHORIZED:
            login_throttle.abort(payload.email, client_ip)
        raise
    except Exception:
        login_throttle.abort(payload.email, client_ip)
        raise
    login_throttle.succeed(payload.email, client_ip)
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=access_token_ttl_seconds(),
        user=UserResponse.from_orm(user),
    )


@router.get("/me", response_model=UserResponse)
def me(current_user: User = Depends(get_current_user)) -> UserResponse:
    return UserResponse.from_orm(current_user)
