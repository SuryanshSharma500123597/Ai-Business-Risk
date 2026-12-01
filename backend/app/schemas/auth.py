"""Pydantic request/response schemas for authentication.

Security requirements enforced by schema level validators:
- Email must be RFC-conformant (uniqueness is enforced by the service).
- Password must meet strength requirements.
- Passwords are never exported in responses.
- Registration accepts no ``role``: ``extra="forbid"`` rejects it, so public sign-up can
  never self-assign privileges.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from backend.app.security import (
    PASSWORD_MAX_LENGTH,
    PASSWORD_MIN_LENGTH,
    validate_password_strength,
)


class UserCreate(BaseModel):
    """Request body for user registration."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=PASSWORD_MIN_LENGTH, max_length=PASSWORD_MAX_LENGTH)

    @field_validator("password")
    @classmethod
    def password_strength(cls, value: str) -> str:
        return validate_password_strength(value)


class UserLogin(BaseModel):
    """Request body for user login."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(max_length=PASSWORD_MAX_LENGTH)


class TokenResponse(BaseModel):
    """Response body for successful login."""

    model_config = ConfigDict(extra="forbid")

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse


class UserResponse(BaseModel):
    """Public user representation (password hash is never returned)."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: UUID
    email: str
    role: str
    created_at: datetime

    @classmethod
    def from_orm(cls, obj: Any) -> UserResponse:
        # Explicit field projection prevents accidental password_hash exposure.
        return cls(
            id=obj.id,
            email=obj.email,
            role=obj.role,
            created_at=obj.created_at,
        )


# Resolve forward references
TokenResponse.model_rebuild()