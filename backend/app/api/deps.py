"""FastAPI dependencies for authentication and authorization.

Every protected route depends on ``get_current_user``, which validates the
JWT and returns the authenticated user object.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from backend.app.security import decode_access_token
from backend.app.services.auth import AuthService
from backend.core.errors import AppError
from backend.database.models import User
from backend.database.session import get_db

# OAuth2 password flow: the frontend submits username+password, we return a JWT.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)


def authenticate_user(email: str, password: str, session: Session) -> User | None:
    """Authenticate a user by email + password. Returns user or None.

    Delegates to ``AuthService.login`` so there is a single verification path (timing
    equalisation, legacy-hash upgrade). Login throttling lives in the ``/login`` route.
    """
    try:
        user, _token = AuthService(session).login(email, password)
    except AppError:
        return None
    return user


def user_from_token(token: str | None, session: Session) -> User:
    """Validate a JWT and return its user (401 ``HTTPException`` otherwise).

    The body of ``get_current_user``, usable outside a request-scoped dependency: the SSE
    endpoint authenticates in its own short session so no connection is held while streaming.
    """
    if token is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    # Only token problems (ValueError) become 401. A server misconfiguration such as a
    # missing JWT secret (SecurityConfigError) must surface as a 500, not look like a bad token.
    try:
        payload = decode_access_token(token)
        user_id = UUID(payload["sub"])
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    user = session.get(User, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def get_current_user(
    token: str | None = Depends(oauth2_scheme), session: Session = Depends(get_db)
) -> User:
    """Validate a JWT and return the authenticated user.

    Raises ``HTTPException`` with 401 if the token is missing, invalid,
    expired or the user does not exist.
    """
    return user_from_token(token, session)
