"""Authentication service: user registration, admin provisioning and login.

Owns all user-centric business logic. Never exposes ``password_hash``.
Uses ``backend.app.security`` for password hashing and JWT operations.

Security properties enforced here:
* Public registration can only create ``analyst`` users; admins are created out-of-band
  through ``create_admin`` (see ``scripts/create_admin.py``).
* Emails are matched case-insensitively and stored lower-cased.
* Login runs a full-cost hash check even for unknown emails and returns one generic error.
* Legacy password hashes are transparently upgraded after a successful login.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    needs_rehash,
    spend_dummy_verify,
    validate_password_strength,
    verify_password,
)
from backend.core.errors import AppError
from backend.database.models import User

DEFAULT_ROLE = "analyst"
ADMIN_ROLE = "admin"


def normalize_email(email: str) -> str:
    return email.strip().lower()


class AuthService:
    """Service for user registration, login, token validation and lookup."""

    def __init__(self, session: Session) -> None:
        self.session = session

    # ------------------------------------------------------------------
    # Lookup helpers
    # ------------------------------------------------------------------

    def get_by_id(self, user_id: UUID) -> User | None:
        return self.session.get(User, user_id)

    def get_by_email(self, email: str) -> User | None:
        return self.session.scalar(
            select(User).where(func.lower(User.email) == normalize_email(email))
        )

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------

    def _duplicate_email_error(self) -> AppError:
        # Deliberately does not echo the submitted address back, and does not say that the
        # address is the problem (no ``field`` detail): the status and code are unchanged.
        return AppError(
            "VALIDATION_ERROR",
            "registration could not be completed; if you already have an account, sign in instead",
            {},
        )

    def _create_user(self, email: str, password_hash: str, role: str) -> User:
        user = User(email=normalize_email(email), password_hash=password_hash, role=role)
        self.session.add(user)
        try:
            self.session.commit()
        except IntegrityError as exc:  # concurrent duplicate registration
            self.session.rollback()
            raise self._duplicate_email_error() from exc
        self.session.refresh(user)
        return user

    def register(self, email: str, password: str) -> User:
        """Create a new ``analyst`` user. Raises ``AppError`` on duplicate email."""
        # Hash first so a duplicate email costs the same time as a new registration.
        password_hash = hash_password(password)
        if self.get_by_email(email) is not None:
            raise self._duplicate_email_error()
        return self._create_user(email, password_hash, DEFAULT_ROLE)

    def create_admin(self, email: str, password: str, *, promote_existing: bool = False) -> User:
        """Create an admin. An existing user is promoted only with ``promote_existing=True``.

        Not reachable from the public API; used by ``scripts/create_admin.py``. Promotion is
        opt-in because anyone can pre-register an address: silently elevating that account
        (and resetting its password) would hand the attacker an admin role and their data.
        """
        try:
            validate_password_strength(password)
        except ValueError as exc:
            raise AppError("VALIDATION_ERROR", str(exc), {"field": "password"}) from exc
        existing = self.get_by_email(email)
        if existing is None:
            return self._create_user(email, hash_password(password), ADMIN_ROLE)
        if not promote_existing:
            raise AppError(
                "VALIDATION_ERROR",
                "a user with this email already exists; re-run with --promote only if you "
                "have verified that the account belongs to the intended administrator",
                {"field": "email"},
            )
        existing.role = ADMIN_ROLE
        existing.password_hash = hash_password(password)
        self.session.commit()
        self.session.refresh(existing)
        return existing

    # ------------------------------------------------------------------
    # Login
    # ------------------------------------------------------------------

    def login(self, email: str, password: str) -> tuple[User, str]:
        """Authenticate a user and return their record plus a JWT access token."""
        user = self.get_by_email(email)
        if user is None:
            spend_dummy_verify(password)
            raise AppError("UNAUTHORIZED", "invalid email or password", {"field": "email"})
        if not verify_password(password, user.password_hash):
            raise AppError("UNAUTHORIZED", "invalid email or password", {"field": "email"})
        if needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)
            self.session.commit()
        return user, create_access_token(subject=user.id)

    # ------------------------------------------------------------------
    # Token validation
    # ------------------------------------------------------------------

    def get_current_user(self, token: str) -> User:
        """Validate a JWT and return the associated user."""
        try:
            payload = decode_access_token(token)
            user_id = UUID(payload["sub"])
        except ValueError as exc:
            raise AppError("UNAUTHORIZED", "invalid or expired token") from exc
        user = self.session.get(User, user_id)
        if user is None:
            raise AppError("UNAUTHORIZED", "user not found")
        return user
