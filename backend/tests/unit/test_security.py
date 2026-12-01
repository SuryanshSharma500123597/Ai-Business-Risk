"""Unit tests for password hashing, password policy and JWT handling (Phase B)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from datetime import timedelta
from typing import Any

import pytest

from backend.app import security as sec
from backend.core.config import get_settings

PASSWORD = "Str0ngPassw0rd"


def _set_env(monkeypatch: pytest.MonkeyPatch, name: str, value: str) -> None:
    monkeypatch.setenv(name, value)
    get_settings.cache_clear()


def _sign(header: dict[str, Any], payload: dict[str, Any], secret: str | None = None) -> str:
    """Build a JWT with arbitrary header/payload, signed with the real (or given) secret."""
    secret = secret or sec.get_jwt_secret()
    h = sec._b64url(json.dumps(header, separators=(",", ":")).encode())
    p = sec._b64url(json.dumps(payload, separators=(",", ":")).encode())
    sig = hmac.new(secret.encode(), f"{h}.{p}".encode("ascii"), hashlib.sha256).digest()
    return f"{h}.{p}.{sec._b64url(sig)}"


def _payload(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {"sub": "user-1", "exp": 4_102_444_800, "type": "access"}
    base.update(overrides)
    return {k: v for k, v in base.items() if v is not ...}


# --- Password hashing ----------------------------------------------------------------


def test_hash_is_scrypt_with_embedded_parameters() -> None:
    hashed = sec.hash_password(PASSWORD)
    log_n = get_settings().password_scrypt_log_n
    assert hashed.startswith(f"scrypt${log_n}$8$2$")
    assert PASSWORD not in hashed


def test_hash_verifies_and_rejects_wrong_password() -> None:
    hashed = sec.hash_password(PASSWORD)
    assert sec.verify_password(PASSWORD, hashed) is True
    assert sec.verify_password(PASSWORD + "x", hashed) is False
    assert sec.verify_password("", hashed) is False


def test_hashes_are_salted() -> None:
    assert sec.hash_password(PASSWORD) != sec.hash_password(PASSWORD)


def test_unicode_password_roundtrip() -> None:
    password = "Pässwörd-密码-1Aa"
    assert sec.verify_password(password, sec.hash_password(password)) is True


def test_fresh_hash_does_not_need_rehash() -> None:
    assert sec.needs_rehash(sec.hash_password(PASSWORD)) is False


def test_hash_with_weaker_cost_needs_rehash(monkeypatch: pytest.MonkeyPatch) -> None:
    weak = sec.hash_password(PASSWORD)  # cost from the test environment (log2 N = 10)
    _set_env(monkeypatch, "PASSWORD_SCRYPT_LOG_N", "11")
    assert sec.needs_rehash(weak) is True
    assert sec.verify_password(PASSWORD, weak) is True  # still verifies with its own params


def _legacy_hash(password: str, salt: str = "abc123") -> str:
    digest = hashlib.sha256((salt + password).encode("utf-8")).hexdigest()
    return f"sha256:{salt}:{digest}"


def test_legacy_sha256_hash_still_verifies_and_is_flagged() -> None:
    legacy = _legacy_hash(PASSWORD)
    assert sec.verify_password(PASSWORD, legacy) is True
    assert sec.verify_password("Wrong-Passw0rd", legacy) is False
    assert sec.needs_rehash(legacy) is True


@pytest.mark.parametrize(
    "stored",
    [
        "",
        "!unusable",
        "plaintext",
        "scrypt$10$8$2$only-five-parts",
        "scrypt$x$8$2$AAAA$AAAA",
        "scrypt$10$8$2$$",
        "sha256:onlytwo",
        "$2b$12$bcryptlookalike",
    ],
)
def test_garbage_or_unusable_hashes_never_verify(stored: str) -> None:
    assert sec.verify_password(PASSWORD, stored) is False
    assert sec.needs_rehash(stored) is False or stored.startswith("sha256:")


@pytest.mark.parametrize(
    ("password", "message"),
    [
        ("Sh0rt", "at least 8"),
        ("alllowercase1", "uppercase"),
        ("ALLUPPERCASE1", "lowercase"),
        ("NoDigitsHere", "digit"),
        ("A1" + "a" * 200, "at most 128"),
    ],
)
def test_password_policy_rejects_weak_passwords(password: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        sec.validate_password_strength(password)


def test_password_policy_accepts_strong_password() -> None:
    assert sec.validate_password_strength(PASSWORD) == PASSWORD


# --- JWT secret configuration ---------------------------------------------------------


def test_missing_jwt_secret_is_an_error_not_a_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_env(monkeypatch, "JWT_SECRET_KEY", "")
    with pytest.raises(sec.SecurityConfigError):
        sec.get_jwt_secret()
    with pytest.raises(sec.SecurityConfigError):
        sec.require_jwt_secret()
    with pytest.raises(sec.SecurityConfigError):
        sec.create_access_token("user-1")


def test_short_jwt_secret_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_env(monkeypatch, "JWT_SECRET_KEY", "x" * (sec.MIN_JWT_SECRET_LENGTH - 1))
    with pytest.raises(sec.SecurityConfigError):
        sec.get_jwt_secret()
    _set_env(monkeypatch, "JWT_SECRET_KEY", "x" * sec.MIN_JWT_SECRET_LENGTH)
    assert sec.get_jwt_secret() == "x" * sec.MIN_JWT_SECRET_LENGTH


def test_secret_is_not_exposed_in_settings_repr() -> None:
    secret = sec.get_jwt_secret()
    assert secret not in repr(get_settings())
    assert secret not in str(get_settings())


def test_decode_with_missing_secret_is_config_error_not_invalid_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = sec.create_access_token("user-1")
    _set_env(monkeypatch, "JWT_SECRET_KEY", "")
    with pytest.raises(sec.SecurityConfigError):
        sec.decode_access_token(token)


# --- JWT validation --------------------------------------------------------------------


def test_token_roundtrip() -> None:
    token = sec.create_access_token("user-1")
    payload = sec.decode_access_token(token)
    assert payload["sub"] == "user-1"
    assert payload["type"] == "access"
    assert payload["exp"] > payload["iat"]


def test_token_lifetime_follows_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_env(monkeypatch, "JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "5")
    assert sec.access_token_ttl_seconds() == 300
    payload = sec.decode_access_token(sec.create_access_token("user-1"))
    assert payload["exp"] - payload["iat"] == 300


def test_expired_token_is_rejected() -> None:
    token = sec.create_access_token("user-1", expires_delta=timedelta(seconds=-5))
    with pytest.raises(ValueError, match="token_expired"):
        sec.decode_access_token(token)


def test_tampered_payload_is_rejected() -> None:
    header, payload, signature = sec.create_access_token("user-1").split(".")
    forged_payload = sec._b64url(
        json.dumps(_payload(sub="someone-else"), separators=(",", ":")).encode()
    )
    with pytest.raises(ValueError, match="invalid_signature"):
        sec.decode_access_token(f"{header}.{forged_payload}.{signature}")


def test_token_signed_with_another_secret_is_rejected() -> None:
    token = _sign({"alg": "HS256", "typ": "JWT"}, _payload(), secret="y" * 40)
    with pytest.raises(ValueError, match="invalid_signature"):
        sec.decode_access_token(token)


def test_valid_signature_with_wrong_algorithm_header_is_rejected() -> None:
    token = _sign({"alg": "none", "typ": "JWT"}, _payload())
    with pytest.raises(ValueError, match="invalid_algorithm"):
        sec.decode_access_token(token)


def test_non_access_token_type_is_rejected() -> None:
    token = _sign({"alg": "HS256"}, _payload(type="refresh"))
    with pytest.raises(ValueError, match="invalid_token_type"):
        sec.decode_access_token(token)


@pytest.mark.parametrize(
    "overrides",
    [
        {"sub": ...},
        {"sub": ""},
        {"sub": 123},
        {"exp": ...},
        {"exp": "4102444800"},
        {"exp": True},
        {"exp": None},
    ],
)
def test_signed_token_with_malformed_claims_is_rejected(overrides: dict[str, Any]) -> None:
    token = _sign({"alg": "HS256"}, _payload(**overrides))
    with pytest.raises(ValueError):
        sec.decode_access_token(token)


def test_signed_token_with_non_object_payload_is_rejected() -> None:
    secret = sec.get_jwt_secret()
    h = sec._b64url(b'{"alg":"HS256"}')
    p = sec._b64url(b'["not","an","object"]')
    sig = hmac.new(secret.encode(), f"{h}.{p}".encode("ascii"), hashlib.sha256).digest()
    with pytest.raises(ValueError, match="invalid_payload"):
        sec.decode_access_token(f"{h}.{p}.{sec._b64url(sig)}")


@pytest.mark.parametrize(
    "token",
    [
        "",
        "garbage",
        "a.b",
        "a.b.c.d",
        "...",
        "é.é.é",
        "e30.e30.!!!not-base64!!!",
        base64.urlsafe_b64encode(b"{}").decode() + ".e30.e30",
    ],
)
def test_malformed_tokens_raise_value_error_not_other_exceptions(token: str) -> None:
    with pytest.raises(ValueError):
        sec.decode_access_token(token)


# --- Reviewer-driven hardening ---------------------------------------------------------------

_GOOD_SALT = base64.b64encode(b"0123456789abcdef").decode()
_GOOD_DIGEST = base64.b64encode(b"d" * 32).decode()


def _forbid_scrypt(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, ...]]:
    """Replace the KDF with a recorder that fails the test if called with the given params."""
    calls: list[tuple[Any, ...]] = []

    def fake(password: str, salt: bytes, log_n: int, r: int, p: int) -> bytes:
        calls.append((log_n, r, p))
        return b"x" * 32

    monkeypatch.setattr(sec, "_scrypt", fake)
    return calls


@pytest.mark.parametrize(
    ("log_n", "r", "p"),
    [
        (18, 8, 2),
        (20, 8, 2),
        (31, 8, 2),
        (9, 8, 2),
        (16, 9, 2),
        (16, 16, 16),
        (16, 8, 5),
        (16, 8, 0),
    ],
)
def test_out_of_bounds_stored_parameters_are_refused_without_hashing(
    monkeypatch: pytest.MonkeyPatch, log_n: int, r: int, p: int
) -> None:
    stored = f"scrypt${log_n}${r}${p}${_GOOD_SALT}${_GOOD_DIGEST}"
    assert sec._parse_scrypt(stored) is None
    calls = _forbid_scrypt(monkeypatch)
    assert sec.verify_password(PASSWORD, stored) is False
    # The only KDF work allowed is the constant-cost dummy at the *configured* parameters.
    configured = (get_settings().password_scrypt_log_n, 8, 2)
    assert calls == [configured]


def test_configured_cost_is_capped_at_the_accepted_stored_maximum() -> None:
    from pydantic import ValidationError

    from backend.core.config import Settings

    with pytest.raises(ValidationError):
        Settings(password_scrypt_log_n=18)


@pytest.mark.parametrize(
    "stored",
    ["!unusable", "", "garbage", "sha256:salt:" + "0" * 64, "scrypt$bad", "sha256:s:é"],
)
def test_every_failing_verification_costs_one_hash(
    monkeypatch: pytest.MonkeyPatch, stored: str
) -> None:
    """Legacy / unusable / corrupt hashes must not be measurably faster than scrypt ones."""
    calls = _forbid_scrypt(monkeypatch)
    assert sec.verify_password("Wrong-Passw0rd", stored) is False
    assert len(calls) == 1


def test_scrypt_wrong_password_costs_exactly_one_hash(monkeypatch: pytest.MonkeyPatch) -> None:
    stored = sec.hash_password(PASSWORD)
    calls = _forbid_scrypt(monkeypatch)
    assert sec.verify_password("Wrong-Passw0rd", stored) is False
    assert len(calls) == 1  # verification only; no extra dummy on top


def test_legacy_hash_with_non_ascii_digest_does_not_raise() -> None:
    assert sec.verify_password(PASSWORD, "sha256:salt:\u00e9\u00e9") is False


def test_whitespace_only_secret_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_env(monkeypatch, "JWT_SECRET_KEY", " " * 40)
    with pytest.raises(sec.SecurityConfigError):
        sec.get_jwt_secret()


def test_padded_base64url_parts_are_rejected() -> None:
    token = sec.create_access_token("user-1")
    with pytest.raises(ValueError):
        sec.decode_access_token(token + "=")


@pytest.mark.parametrize("exp", [float("nan"), float("inf")])
def test_non_finite_expiry_is_rejected(exp: float) -> None:
    token = _sign({"alg": "HS256"}, _payload(exp=exp))
    with pytest.raises(ValueError):
        sec.decode_access_token(token)


def test_deeply_nested_signed_payload_is_a_value_error() -> None:
    secret = sec.get_jwt_secret()
    h = sec._b64url(b'{"alg":"HS256"}')
    p = sec._b64url(b"[" * 50_000 + b"]" * 50_000)
    sig = hmac.new(secret.encode(), f"{h}.{p}".encode("ascii"), hashlib.sha256).digest()
    with pytest.raises(ValueError):
        sec.decode_access_token(f"{h}.{p}.{sec._b64url(sig)}")
