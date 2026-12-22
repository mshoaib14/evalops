"""Settings read once from the environment (prefix ``EVALOPS_``)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="EVALOPS_", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    database_url: str = "postgresql+asyncpg://evalops_app:evalops_app@localhost:5432/evalops"

    # People sign in through an external OAuth 2.1 / OIDC provider; automation uses project API keys.
    auth_issuer: str = "http://localhost:9000"
    auth_audience: str = "evalops-api"
    auth_jwks_url: str | None = None
    auth_algorithms: list[str] = Field(default_factory=lambda: ["RS256", "ES256"])
    auth_organization_claim: str = "org_id"
    auth_leeway_seconds: int = 30

    # Outbound calls to applications under test and trace sources.
    allow_insecure_http: bool = False
    trusted_internal_hosts: list[str] = Field(default_factory=list)
    allowed_python_targets: list[str] = Field(default_factory=list)
    credential_env_prefix: str = "EVALOPS_SECRET_"

    # Workers.
    worker_batch_size: int = 8
    worker_concurrency: int = 8
    worker_lease_seconds: int = 120
    worker_poll_seconds: float = 1.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
