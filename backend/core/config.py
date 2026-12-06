"""Application settings.

The environment-variable contract is frozen in docs/01_architecture/architecture.md §6.
Values never appear in code or docs; secrets only via environment (NFR6).
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ProviderName = Literal["glm", "openai", "gemini", "anthropic", "ollama", "openrouter"]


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

    llm_provider: ProviderName = "gemini"
    # Gemini (default provider) is reached through Google's OpenAI-compatible endpoint, so no SDK
    # is needed. The model id is deliberately NOT defaulted: set GEMINI_MODEL to an id that your
    # key can use. The key is a SecretStr so it never appears in a repr or a log line.
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = ""
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai"
    # OpenRouter (selected with LLM_PROVIDER=openrouter): OpenAI-compatible, reasoning enabled.
    openrouter_api_key: SecretStr = SecretStr("")
    openrouter_model: str = "nvidia/nemotron-3-ultra-550b-a55b:free"
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    # Legacy GLM settings, kept only so an existing .env with LLM_PROVIDER=glm still starts.
    glm_api_key: str = ""
    glm_model: str = "glm-5.3-flash"
    glm_base_url: str = "https://api.z.ai/api/paas/v4"
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    # The supervisor and the four specialists write commentary that is stored with the run but
    # shown by no page or endpoint, so it is OFF by default: with a provider configured, only
    # scenario translation calls the LLM. LLM_AGENT_COMMENTARY=true restores the 5 extra calls.
    llm_agent_commentary: bool = False
    ollama_base_url: str = ""
    # One LLM request: its timeout, and how often a transient failure (timeout, dropped
    # connection, HTTP 408/429/500/502/503/504) is retried. The wait quadruples after each
    # attempt, starting at llm_retry_backoff_seconds and never above 8 s.
    llm_timeout_seconds: float = Field(default=30.0, ge=1, le=120)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    llm_retry_backoff_seconds: float = Field(default=2.0, ge=0, le=8)

    fred_api_key: str = ""

    # EDGAR secondary ingestion (frozen data.md FD-2: feature-flagged, off by default)
    enable_edgar: bool = False
    edgar_user_agent: str = "AI-Business-Risk-Research contact@example.com"

    data_cache_dir: str = "data/raw"

    # Guardrail 13 limits (spec section 24): a positive token budget and execution time in seconds.
    run_budget_tokens: int = Field(default=200_000, ge=1)
    run_timeout_seconds: int = Field(default=600, ge=1)

    log_level: str = "INFO"
    run_live_smoke: bool = False

    @property
    def llm_configured(self) -> bool:
        """True when the SELECTED provider has everything it needs to build a client."""
        provider = self.llm_provider
        if provider == "gemini":
            has_key = bool(self.gemini_api_key.get_secret_value())
            return has_key and bool(self.gemini_model) and bool(self.gemini_base_url)
        if provider == "openrouter":
            has_key = bool(self.openrouter_api_key.get_secret_value())
            return has_key and bool(self.openrouter_model) and bool(self.openrouter_base_url)
        if provider == "glm":
            return bool(self.glm_api_key)
        if provider == "openai":
            return bool(self.openai_api_key)
        if provider == "ollama":
            return bool(self.ollama_base_url)
        return False  # anthropic: no client is implemented (get_chat_model returns None)


@lru_cache
def get_settings() -> Settings:
    return Settings()
