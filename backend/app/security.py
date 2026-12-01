"""Authentication security: password hashing, JWT tokens, and token validation.

Standard library only (no extra dependencies).

* Passwords: salted scrypt (memory-hard) with parameters embedded in the stored hash, so
  the cost can be raised later and old hashes are upgraded on the next successful login
  (``needs_rehash``). Legacy single-round ``sha256:salt:digest`` hashes created by earlier
  versions still verify, and are rehashed on login.
* Tokens: HS256 JWT signed with ``JWT_SECRET_KEY``. There is **no default secret**: a missing
  or short secret raises ``SecurityConfigError`` instead of falling back to a known value.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any

from backend.core.config import get_settings

JWT_ALGORITHM = "HS256"
MIN_JWT_SECRET_LENGTH = 32

PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 128

# scrypt: block size and parallelism are fixed; the CPU/memory cost (N) is configurable.
_SCRYPT_R = 8
_SCRYPT_P = 2
_SCRYPT_DKLEN = 32
_SCRYPT_PREFIX = "scrypt"
_LEGACY_PREFIX = "sha256"
# Accepted bounds for parameters read back from storage (current default: log2 N = 16).
_MIN_LOG_N = 10
_MAX_LOG_N = 17
_MAX_P = 4


class SecurityConfigError(RuntimeError):
    """Raised when authentication is not configured safely (e.g. missing JWT secret)."""


# ----------------------------------------------------------------------------------
# Configuration
# ----------------------------------------------------------------------------------


def get_jwt_secret() -> str:
    """Return the JWT signing key; raise if it is missing or too short. No fallback."""
    secret = get_settings().jwt_secret_key.get_secret_value()
    if len(secret.strip()) < MIN_JWT_SECRET_LENGTH:
        raise SecurityConfigError(
            f"JWT_SECRET_KEY must be set to a random value of at least "
            f"{MIN_JWT_SECRET_LENGTH} characters"
        )
    return secret


def require_jwt_secret() -> None:
    """Fail fast at startup when the signing key is not configured."""
    get_jwt_secret()


def access_token_ttl_seconds() -> int:
    return get_settings().jwt_access_token_expire_minutes * 60


# ----------------------------------------------------------------------------------
# Passwords
# ----------------------------------------------------------------------------------


def validate_password_strength(value: str) -> str:
    """Return ``value`` if it meets the password policy, else raise ``ValueError``."""
    if len(value) < PASSWORD_MIN_LENGTH:
        raise ValueError(f"password must be at least {PASSWORD_MIN_LENGTH} characters")
    if len(value) > PASSWORD_MAX_LENGTH:
        raise ValueError(f"password must be at most {PASSWORD_MAX_LENGTH} characters")
    if not any(ch.isupper() for ch in value):
        raise ValueError("password must contain at least one uppercase letter")
    if not any(ch.islower() for ch in value):
        raise ValueError("password must contain at least one lowercase letter")
    if not any(ch.isdigit() for ch in value):
        raise ValueError("password must contain at least one digit")
    return value


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _scrypt(password: str, salt: bytes, log_n: int, r: int, p: int) -> bytes:
    n = 1 << log_n
    # OpenSSL needs maxmem >= 128 * r * (N + p + 2); allow 2x headroom.
    maxmem = 2 * 128 * r * (n + p + 2)
    return hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=maxmem, dklen=_SCRYPT_DKLEN
    )


def hash_password(password: str) -> str:
    """Hash a password with salted scrypt. Format: ``scrypt$logN$r$p$salt_b64$hash_b64``."""
    log_n = get_settings().password_scrypt_log_n
    salt = secrets.token_bytes(16)
    digest = _scrypt(password, salt, log_n, _SCRYPT_R, _SCRYPT_P)
    return f"{_SCRYPT_PREFIX}${log_n}${_SCRYPT_R}${_SCRYPT_P}${_b64(salt)}${_b64(digest)}"


def _parse_scrypt(hashed: str) -> tuple[int, int, int, bytes, bytes] | None:
    parts = hashed.split("$")
    if len(parts) != 6 or parts[0] != _SCRYPT_PREFIX:
        return None
    try:
        log_n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        salt = base64.b64decode(parts[4], validate=True)
        digest = base64.b64decode(parts[5], validate=True)
    except ValueError:
        return None
    # Refuse absurd stored parameters so a corrupted/hostile row cannot exhaust memory or CPU.
    if not (
        _MIN_LOG_N <= log_n <= _MAX_LOG_N
        and r == _SCRYPT_R
        and 1 <= p <= _MAX_P
        and salt
        and len(digest) == _SCRYPT_DKLEN
    ):
        return None
    return log_n, r, p, salt, digest


def _verify_legacy_sha256(plain: str, hashed: str) -> bool:
    parts = hashed.split(":")
    if len(parts) != 3 or parts[0] != _LEGACY_PREFIX:
        return False
    salt, digest = parts[1], parts[2]
    expected = hashlib.sha256((salt + plain).encode("utf-8")).hexdigest()
    return hmac.compare_digest(expected, digest)


def verify_password(plain: str, hashed: str) -> bool:
    """Verify a password against a stored hash (scrypt, or legacy sha256).

    Every failing path costs about one scrypt hash, including legacy, unusable and corrupt
    hashes, so response time does not reveal which kind of hash an account has.
    """
    did_kdf = False
    try:
        if hashed.startswith(f"{_SCRYPT_PREFIX}$"):
            parsed = _parse_scrypt(hashed)
            if parsed is not None:
                log_n, r, p, salt, digest = parsed
                did_kdf = True
                candidate = _scrypt(plain, salt, log_n, r, p)
                return hmac.compare_digest(candidate, digest)
        elif hashed.startswith(f"{_LEGACY_PREFIX}:") and _verify_legacy_sha256(plain, hashed):
            return True  # the caller upgrades the hash, which costs a full hash anyway
    except (AttributeError, ValueError, TypeError):
        pass
    if not did_kdf:
        spend_dummy_verify(plain)
    return False


def needs_rehash(hashed: str) -> bool:
    """True for legacy hashes and scrypt hashes using weaker-than-current parameters."""
    if hashed.startswith(f"{_LEGACY_PREFIX}:"):
        return True
    parsed = _parse_scrypt(hashed)
    if parsed is None:
        return False  # unusable/unknown placeholder: never "upgraded" into a usable hash
    log_n, r, p, _salt, _digest = parsed
    return (log_n, r, p) != (get_settings().password_scrypt_log_n, _SCRYPT_R, _SCRYPT_P)


@lru_cache
def _dummy_salt() -> bytes:
    return secrets.token_bytes(16)


def spend_dummy_verify(plain: str) -> None:
    """Burn one hash's worth of time so unknown-email logins are not faster than real ones."""
    _scrypt(
        plain, _dummy_salt(), get_settings().password_scrypt_log_n, _SCRYPT_R, _SCRYPT_P
    )


# ----------------------------------------------------------------------------------
# JWT
# ----------------------------------------------------------------------------------


def _b64url(data: bytes) -> str:
    """Base64url-encode without padding."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    """Base64url-decode with padding restoration. Padding characters are not accepted."""
    if "=" in data:
        raise ValueError("invalid_base64url")
    padding = 4 - len(data) % 4
    if padding != 4:
        data += "=" * padding
    return base64.urlsafe_b64decode(data)


def create_access_token(subject: str | uuid.UUID, expires_delta: timedelta | None = None) -> str:
    """Create a signed JWT access token (HS256, hand-rolled, no external deps)."""
    if expires_delta is None:
        expires_delta = timedelta(seconds=access_token_ttl_seconds())
    now = datetime.now(UTC)
    expire = now + expires_delta

    header = {"alg": JWT_ALGORITHM, "typ": "JWT"}
    payload = {
        "sub": str(subject),
        "exp": int(expire.timestamp()),
        "iat": int(now.timestamp()),
        "type": "access",
        "jti": str(uuid.uuid4()),
    }

    header_b64 = _b64url(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    signature = hmac.new(get_jwt_secret().encode("utf-8"), signing_input, hashlib.sha256).digest()

    return f"{header_b64}.{payload_b64}.{_b64url(signature)}"


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate a JWT access token.

    Raises ``ValueError`` for any malformed, forged, wrong-algorithm, wrong-type or expired
    token, and ``SecurityConfigError`` when the server has no usable signing key.
    """
    secret = get_jwt_secret()  # misconfiguration must not look like a bad token
    try:
        parts = token.split(".")
        if len(parts) != 3:
            raise ValueError("invalid_token_structure")
        header_b64, payload_b64, sig_b64 = parts
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
        if not hmac.compare_digest(expected_sig, _b64url_decode(sig_b64)):
            raise ValueError("invalid_signature")
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        if not isinstance(header, dict) or header.get("alg") != JWT_ALGORITHM:
            raise ValueError("invalid_algorithm")
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("invalid_payload")
        if payload.get("type") != "access":
            raise ValueError("invalid_token_type")
        subject = payload.get("sub")
        if not isinstance(subject, str) or not subject:
            raise ValueError("invalid_subject")
        exp = payload.get("exp")
        if isinstance(exp, bool) or not isinstance(exp, (int, float)) or not math.isfinite(exp):
            raise ValueError("invalid_expiry")
        if exp <= datetime.now(UTC).timestamp():
            raise ValueError("token_expired")
        return payload
    except (ValueError, TypeError, AttributeError, UnicodeError, RecursionError) as exc:
        raise ValueError(f"invalid_token: {exc}") from exc
