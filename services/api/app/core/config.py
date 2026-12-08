from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.chains import DEFAULT_TESTNET_CHAIN_ID, ChainConfig, get_chain_config


def _resolve_env_files() -> tuple[str, ...]:
    candidates: list[str] = []
    for parent in Path(__file__).resolve().parents:
        env_path = parent / ".env"
        if env_path.is_file():
            candidates.append(str(env_path))
    candidates.append(".env")
    return tuple(dict.fromkeys(candidates))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_resolve_env_files(),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "AgentChain"
    app_env: str = "development"
    app_version: str = "0.2.0"
    app_debug: bool = True
    log_level: str = "INFO"

    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Session & SIWE Authentication
    session_secret: str = "dev-session-secret-change-in-production-min-32-chars"
    session_cookie_name: str = "agentchain_session"
    session_cookie_secure: bool = False
    session_cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    session_ttl_hours: int = Field(default=24, ge=1, le=168)
    siwe_allowed_domains: str = "localhost:3000,127.0.0.1:3000,localhost,127.0.0.1"
    siwe_nonce_ttl_minutes: int = Field(default=5, ge=1, le=30)

    database_url: str = (
        "postgresql+psycopg://agentchain:agentchain_dev_password@localhost:5432/agentchain"
    )

    # Centralized Single EVM Testnet Lock (MVP Default: Base Sepolia 84532)
    active_chain_id: int = DEFAULT_TESTNET_CHAIN_ID
    active_rpc_url: str = ""
    mainnet_write_enabled: bool = False
    demo_registry_address: str = ""
    tx_draft_ttl_minutes: int = Field(default=10, ge=1, le=60)
    rpc_timeout_seconds: float = Field(default=8.0, gt=0.5, le=60.0)
    rpc_max_retries: int = Field(default=2, ge=0, le=5)
    rpc_retry_backoff_seconds: float = Field(default=0.4, ge=0.05, le=5.0)
    system_hard_max_tx_eth: float = Field(default=0.5, gt=0)

    # LLM settings (DashScope / OpenAI compatible)
    llm_provider: str = "dashscope"
    llm_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    llm_api_key: str = ""
    llm_model: str = "qwen-plus"
    llm_allowed_models: str = "qwen-plus,qwen-max,gpt-4o-mini"
    llm_timeout_seconds: float = Field(default=30.0, gt=1.0, le=120.0)

    # API Rate Limiting (per IP, sliding 60s window)
    rate_limit_enabled: bool = True
    rate_limit_auth_per_minute: int = Field(default=30, ge=1, le=1000)
    rate_limit_chat_per_minute: int = Field(default=20, ge=1, le=1000)
    rate_limit_tx_draft_per_minute: int = Field(default=20, ge=1, le=1000)
    rate_limit_blockchain_per_minute: int = Field(default=60, ge=1, le=2000)
    rate_limit_default_per_minute: int = Field(default=180, ge=1, le=5000)

    @field_validator("active_chain_id")
    @classmethod
    def enforce_supported_testnet(cls, v: int) -> int:
        get_chain_config(v)
        return v

    def validate_production_safety(self) -> None:
        """Fail fast on insecure misconfigurations across environments and production."""
        if self.mainnet_write_enabled:
            raise ValueError("MAINNET_WRITE_ENABLED must remain false in MVP.")
        if self.session_cookie_samesite == "none" and not self.session_cookie_secure:
            raise ValueError("SESSION_COOKIE_SAMESITE=none requires SESSION_COOKIE_SECURE=true.")
        if self.app_env.strip().lower() != "production":
            return
        sec = self.session_secret.strip()
        if (
            len(sec) < 32
            or sec.startswith("dev-session-secret")
            or sec.startswith("replace-with-")
        ):
            raise ValueError("Production requires a strong random SESSION_SECRET (>= 32 chars).")
        if not self.session_cookie_secure:
            raise ValueError("Production requires SESSION_COOKIE_SECURE=true (HTTPS).")
        if not self.cors_origin_list or any(origin == "*" for origin in self.cors_origin_list):
            raise ValueError("Production CORS_ORIGINS must be explicit and not contain wildcard '*'.")
        if not self.siwe_allowed_domain_set or "*" in self.siwe_allowed_domain_set:
            raise ValueError("Production SIWE_ALLOWED_DOMAINS must be explicit and not contain '*'.")

    @property
    def active_chain(self) -> ChainConfig:
        return get_chain_config(self.active_chain_id)

    @property
    def active_chain_name(self) -> str:
        return self.active_chain.name

    @property
    def block_explorer_url(self) -> str:
        return self.active_chain.explorer_url

    @property
    def rpc_configured(self) -> bool:
        return bool(self.active_rpc_url.strip())

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def siwe_allowed_domain_set(self) -> set[str]:
        return {d.strip().lower() for d in self.siwe_allowed_domains.split(",") if d.strip()}

    @property
    def llm_default_model(self) -> str:
        return self.llm_model

    @property
    def allowed_model_list(self) -> list[str]:
        return [m.strip() for m in self.llm_allowed_models.split(",") if m.strip()]

    @property
    def llm_configured(self) -> bool:
        key = self.llm_api_key.strip()
        return bool(key) and not key.startswith("your_")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
