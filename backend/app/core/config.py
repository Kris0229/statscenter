from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: str = Field(
        default="postgresql+psycopg://postgres:postgres@localhost:5432/statscenter",
    )
    JWT_SECRET: str = Field(default="dev-secret-change-me")
    JWT_ACCESS_TTL: int = 900
    JWT_REFRESH_TTL: int = 1_209_600
    CORS_ORIGINS: str = "*"
    # Refresh-token cookie (SPEC §4.3). Local defaults work as-is
    # (localhost:5173 and localhost:8000 are same-site); cross-site production
    # needs COOKIE_SAMESITE=none + COOKIE_SECURE=true (SPEC §4.6).
    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: str = "lax"

    # Login rate limiting (SPEC §4.5). X-Forwarded-For IP limiting stays off
    # until proxy header stripping is verified in production.
    RATE_LIMIT_WINDOW_SECONDS: int = 900
    RATE_LIMIT_EMAIL_MAX_FAILURES: int = 10
    RATE_LIMIT_IP_MAX_FAILURES: int = 50
    RATE_LIMIT_TRUST_XFF: bool = False

    STORAGE_BACKEND: str = "local"
    SUPABASE_URL: str | None = None
    SUPABASE_SERVICE_KEY: str | None = None
    SUPABASE_STORAGE_BUCKET: str = "media"
    MEDIA_LOCAL_DIR: str = "media"
    MEDIA_MAX_BYTES: int = 8 * 1024 * 1024

    SUPERADMIN_EMAIL: str | None = None
    SUPERADMIN_PASSWORD: str | None = None

    INVITATION_TTL_DAYS: int = 7

    @property
    def cors_origins_list(self) -> list[str]:
        raw = self.CORS_ORIGINS.strip()
        if raw == "*" or not raw:
            return ["*"]
        return [o.strip() for o in raw.split(",") if o.strip()]

    @property
    def cors_allow_credentials(self) -> bool:
        """Cookies only with an explicit origin list — never "any origin +
        credentials" (SPEC §4.3)."""
        return "*" not in self.cors_origins_list


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
