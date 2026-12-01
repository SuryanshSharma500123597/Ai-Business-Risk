"""Application settings.

The environment-variable contract is frozen in docs/01_architecture/architecture.md §6.
Values never appear in code or docs; secrets only via environment (NFR6).
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ProviderName = Literal["glm", "openai", "gemini", "anthropic", "ollama"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "AI Business Risk"
    app_version: str = "0.1.0"

    database_url: str = "postgresql+psycopg://abr:abr@localhost:5432/abr"

    # --- Authentication (no default secret: the app refuses to start without one) ---
    # JWT_SECRET_KEY must be >= 32 characters, e.g. ``python -c "import secrets;
    # print(secrets.token_urlsafe(48))"``. Never commit it.
    jwt_secret_key: SecretStr = SecretStr("")
    jwt_access_token_expire_minutes: int = Field(default=60, ge=1, le=1440)
    # scrypt cost (log2 N). 16 => 64 MiB per hash. Lowering it weakens password storage;
    # it exists so test suites can run quickly.
    password_scrypt_log_n: int = Field(default=16, ge=10, le=17)
    # Throttling (in-process; see backend/app/rate_limit.py). 0 disables a per-IP limit.
    # The per-IP limits assume the client address is real: behind Docker NAT or a proxy that
    # hides it they become global limits, so disable or tune them for such deployments.
    login_max_attempts: int = Field(default=5, ge=1)
    login_ip_max_attempts: int = Field(default=100, ge=0)
    register_ip_max_attempts: int = Field(default=20, ge=0)
    login_window_seconds: int = Field(default=900, ge=1)

    llm_provider: ProviderName = "glm"
    glm_api_key: str = ""
    glm_model: str = "glm-5.3-flash"
    glm_base_url: str = "https://api.z.ai/api/paas/v4"
    openai_api_key: str = ""
    gemini_api_key: str = ""
    anthropic_api_key: str = ""
    ollama_base_url: str = ""

    fred_api_key: str = ""

    # EDGAR secondary ingestion (frozen data.md FD-2: feature-flagged, off by default)
    enable_edgar: bool = False
    edgar_user_agent: str = "AI-Business-Risk-Research contact@example.com"

    data_cache_dir: str = "data/raw"

    run_budget_tokens: int = 200_000
    run_timeout_seconds: int = 600

    log_level: str = "INFO"
    run_live_smoke: bool = False

    @property
    def llm_configured(self) -> bool:
        """True when the selected provider has the credentials it needs."""
        if self.llm_provider == "ollama":
            return bool(self.ollama_base_url)
        return any(
            (
                self.glm_api_key,
                self.openai_api_key,
                self.gemini_api_key,
                self.anthropic_api_key,
            )
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
