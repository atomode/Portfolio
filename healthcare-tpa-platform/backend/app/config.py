"""Runtime settings, loaded from environment variables (prefix TPA_)."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TPA_", env_file=".env", extra="ignore")

    env: str = "dev"
    database_url: str = "postgresql+psycopg://tpa:tpa@localhost:5432/tpa"
    redis_url: str = "redis://localhost:6379/0"

    # JWT access tokens (short-lived) and opaque refresh tokens (rotated on every use)
    jwt_secret: str = Field(min_length=32)
    jwt_issuer: str = "tpa-platform"
    access_token_ttl_seconds: int = 900
    refresh_token_ttl_seconds: int = 60 * 60 * 24 * 7
    refresh_cookie_secure: bool = False

    # Field-level encryption. Comma-separated "key_id:base64(32 bytes)" pairs.
    # The FIRST key encrypts new values; all listed keys can decrypt (key rotation).
    encryption_keys: str
    # Separate HMAC key for blind indexes (exact-match search on encrypted fields).
    blind_index_key: str

    # Login throttling (Redis)
    login_max_attempts: int = 5
    login_lockout_seconds: int = 900

    # Object storage (MinIO / any S3-compatible store)
    s3_endpoint: str = "localhost:9000"
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = "minioadmin"  # noqa: S105 (local dev default)
    s3_bucket: str = "member-documents"
    s3_secure: bool = False
    max_upload_bytes: int = 10 * 1024 * 1024

    cors_origins: list[str] = ["http://localhost:3000"]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
