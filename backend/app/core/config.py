from functools import lru_cache

from pydantic import Field, field_validator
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

    # 野球人生全域開關（BASEBALL_LIFE_DESIGN §1.4）。false 時 /api/v1/life 全部回 404。
    LIFE_ENABLED: bool = False
    # 野球人生試辦名單（§1.4）：逗號分隔的聯盟 id；空白＝沒有任何聯盟獲准。格式錯誤時啟動即失敗。
    LIFE_PILOT_LEAGUE_IDS: str = ""
    # 野球人生背景結算 worker 設定（BL10，設計文件 §7.3–§7.4）
    LIFE_WORKER_POLL_SECONDS: int = 5
    LIFE_WORKER_LEASE_SECONDS: int = 120
    LIFE_WORKER_RECONCILE_INTERVAL_SECONDS: int = 3600
    LIFE_WORKER_BATCH_GAMES: int = 40
    LIFE_WORKER_LOCK_TIMEOUT_MS: int = 5000

    @field_validator("LIFE_PILOT_LEAGUE_IDS")
    @classmethod
    def _check_life_pilot_league_ids(cls, v: str) -> str:
        if v.strip():
            for part in v.split(","):
                if not (part.strip().isascii() and part.strip().isdigit()):
                    raise ValueError(
                        f"LIFE_PILOT_LEAGUE_IDS must be comma-separated integer league ids, got {part.strip()!r}",
                    )
        return v

    @property
    def life_pilot_league_ids(self) -> frozenset[int]:
        raw = self.LIFE_PILOT_LEAGUE_IDS.strip()
        return frozenset(int(p) for p in raw.split(",")) if raw else frozenset()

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
