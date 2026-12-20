from functools import lru_cache

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: str = Field(
        default="postgresql+psycopg://postgres:postgres@localhost:5432/statscenter",
    )
    # 網頁行程的 SQLAlchemy 連線池（T32）。每個網頁行程最多同時持有
    # DB_POOL_SIZE + DB_MAX_OVERFLOW 條連線；總數加上結算程序與其他用途，
    # 不可超過資料庫（Supabase 方案）的連線上限。舊行為為 5、10、30。
    DB_POOL_SIZE: int = Field(default=10, ge=1, le=100)
    DB_MAX_OVERFLOW: int = Field(default=30, ge=0, le=200)
    # 等不到連線時多久放棄（秒）；放棄的請求回 500，連線池之後自行恢復。
    DB_POOL_TIMEOUT: float = Field(default=10.0, gt=0, le=300)
    # 資料庫名額閘門（T32，app/core/db_gate.py）：同時在處理中的請求數不超過
    # DB_POOL_SIZE + DB_MAX_OVERFLOW - DB_GATE_RESERVED_CONNECTIONS，避免「持有連線等執行緒、
    # 執行緒等連線」互相卡死。拿不到名額的請求在事件迴圈上排隊，最多等 DB_GATE_WAIT_TIMEOUT
    # 秒，之後回 503。DB_GATE_ENABLED=false 時不掛閘門（回到原行為）。
    DB_GATE_ENABLED: bool = True
    # 保留給不經過閘門的連線：定稿後的背景產圖工作（同一請求暫時多用一條）等。
    DB_GATE_RESERVED_CONNECTIONS: int = Field(default=2, ge=0, le=100)
    DB_GATE_WAIT_TIMEOUT: float = Field(default=10.0, gt=0, le=120)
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

    @model_validator(mode="after")
    def _check_db_gate_limit(self) -> "Settings":
        if self.DB_GATE_ENABLED and self.db_gate_limit < 1:
            raise ValueError(
                "DB_POOL_SIZE + DB_MAX_OVERFLOW - DB_GATE_RESERVED_CONNECTIONS must be at least 1",
            )
        return self

    @property
    def db_gate_limit(self) -> int:
        """閘門名額：同時在處理中的請求數上限。"""
        return self.DB_POOL_SIZE + self.DB_MAX_OVERFLOW - self.DB_GATE_RESERVED_CONNECTIONS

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
