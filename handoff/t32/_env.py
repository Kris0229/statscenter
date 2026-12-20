"""T32（複製自 handoff/bl16/_env.py，暫存庫前綴改為 statscenter_t32_）隔離環境、專屬暫存庫管理與行程 RSS 量測輔助工具。

安全紅線：
- 只允許連到本機 127.0.0.1 / localhost，絕不讀 backend/.env、絕不連正式環境。
- 每次新建名稱唯一的 statscenter_t32_<tag>_<ts>_<8hex> 暫存庫；若同名已存在立刻中止。
- 以 created 旗標追蹤，結束時（含例外或中斷）只 DROP 本次自己建立的暫存庫。
- 在沒有 .env 的暫存工作目錄與專屬 MEDIA_LOCAL_DIR 執行，強制 STORAGE_BACKEND=local。
"""
from __future__ import annotations

import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True

import psycopg  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402

REPO_ROOT = Path("/Users/kris/statscenter")
BACKEND_DIR = REPO_ROOT / "backend"
PYTHON_BIN = BACKEND_DIR / ".venv" / "bin" / "python"
DB_PREFIX = "statscenter_t32_"
_DB_NAME_RE = re.compile(r"^statscenter_t32_[a-zA-Z0-9_]{1,48}$")
_SAFE_DB_URL_RE = re.compile(
    r"^postgresql(\+psycopg)?://[^/\s]+@(localhost|127\.0\.0\.1)(:\d+)?/statscenter_t32_[a-zA-Z0-9_]{1,48}$"
)
_LOCAL_HOST = "127.0.0.1"
_PG_PORT = 5432


def assert_isolated_startup() -> None:
    """防呆：若 app.db.session 在隔離設定前已被 import，或外部 DATABASE_URL 非暫存庫，立刻中止。"""
    ext_url = os.environ.get("DATABASE_URL")
    if ext_url and not _SAFE_DB_URL_RE.match(ext_url):
        raise RuntimeError(
            f"拒絕啟動：環境變數 DATABASE_URL 不符暫存庫格式（僅允許本機 statscenter_t32_*）：{ext_url!r}"
        )
    if "app.db.session" in sys.modules:
        sess_mod = sys.modules["app.db.session"]
        eng = getattr(sess_mod, "engine", None)
        cur_url = str(getattr(eng, "url", "")) if eng is not None else ""
        if not _SAFE_DB_URL_RE.match(cur_url):
            raise RuntimeError(
                f"拒絕啟動：app.db.session 在建立暫存庫前已被載入且指向非暫存庫：{cur_url!r}"
            )


assert_isolated_startup()


def libpq_url(db_url: str) -> str:
    """將 SQLAlchemy URL 轉為 pg_dump / psql 認可的 libpq 連線字串。"""
    if db_url.startswith("postgresql+psycopg://"):
        return "postgresql://" + db_url[len("postgresql+psycopg://") :]
    return db_url


def admin_dsn() -> str:
    return f"postgresql://postgres:postgres@{_LOCAL_HOST}:{_PG_PORT}/postgres"


def make_db_url(db_name: str) -> str:
    if not _DB_NAME_RE.match(db_name):
        raise ValueError(f"不合法的暫存資料庫名稱：{db_name}")
    return f"postgresql+psycopg://postgres:postgres@{_LOCAL_HOST}:{_PG_PORT}/{db_name}"


def make_alembic_config(db_url: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "app/migrations"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


@contextmanager
def isolated_temp_db(tag: str, *, upgrade_head: bool = True) -> Iterator[dict[str, str]]:
    """建立專屬暫存庫、無 .env 暫存工作目錄與暫存媒體目錄；離開時必清理。"""
    clean_tag = re.sub(r"[^a-z0-9]+", "", tag.lower())[:12] or "run"
    ts_str = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    db_name = f"{DB_PREFIX}{clean_tag}_{ts_str}_{secrets.token_hex(4)}"
    if not _DB_NAME_RE.match(db_name):
        raise RuntimeError(f"暫存庫名稱不符格式：{db_name}")

    db_url = make_db_url(db_name)
    work_dir = tempfile.mkdtemp(prefix=f"t32-work-{clean_tag}-")
    media_dir = tempfile.mkdtemp(prefix=f"t32-media-{clean_tag}-")
    created = False

    prev_cwd = os.getcwd()
    try:
        with psycopg.connect(admin_dsn(), autocommit=True) as conn:
            exists = conn.execute(
                "SELECT 1 FROM pg_database WHERE datname = %s", (db_name,)
            ).fetchone()
            if exists is not None:
                raise RuntimeError(f"暫存庫已存在，禁止沿用或清空：{db_name}")
            conn.execute(f'CREATE DATABASE "{db_name}"')
            created = True

        os.chdir(work_dir)
        os.environ["DATABASE_URL"] = db_url
        os.environ["STORAGE_BACKEND"] = "local"
        os.environ["MEDIA_LOCAL_DIR"] = media_dir
        # 雙重防呆：在任何 alembic 或 SQLAlchemy 呼叫前強制清快取並驗證實際生效值必為本次暫存庫
        if str(BACKEND_DIR) not in sys.path:
            sys.path.insert(0, str(BACKEND_DIR))
        from app.core import config as core_config

        core_config.get_settings.cache_clear()
        eff = core_config.get_settings()
        if eff.DATABASE_URL != db_url:
            raise RuntimeError(
                f"隔離檢查失敗：DATABASE_URL 實際為 {eff.DATABASE_URL!r}，預期 {db_url!r}"
            )
        if eff.STORAGE_BACKEND != "local":
            raise RuntimeError(f"隔離檢查失敗：STORAGE_BACKEND={eff.STORAGE_BACKEND!r}")

        # 若同一行程已載入 app.db.session，重新綁定 engine 與 SessionLocal 到本次暫存庫，
        # 避免後續暫存庫的週期日誌（log_worker_cycle）寫向已刪除的前一個暫存庫。
        if "app.db.session" in sys.modules:
            db_sess_mod = sys.modules["app.db.session"]
            old_eng = getattr(db_sess_mod, "engine", None)
            if old_eng is not None:
                old_eng.dispose()
            new_eng = create_engine(db_url, pool_pre_ping=True, future=True)
            db_sess_mod.engine = new_eng
            db_sess_mod.SessionLocal.configure(bind=new_eng)

        if upgrade_head:
            cfg = make_alembic_config(db_url)
            command.upgrade(cfg, "head")

        yield {
            "db_name": db_name,
            "db_url": db_url,
            "libpq_url": libpq_url(db_url),
            "work_dir": work_dir,
            "media_dir": media_dir,
        }
    finally:
        if "app.db.session" in sys.modules:
            eng = getattr(sys.modules["app.db.session"], "engine", None)
            if eng is not None:
                try:
                    eng.dispose()
                except Exception:
                    pass
        try:
            os.chdir(prev_cwd)
        except Exception:
            pass
        if created:
            try:
                with psycopg.connect(admin_dsn(), autocommit=True) as conn:
                    conn.execute(
                        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                        "WHERE datname = %s AND pid <> pg_backend_pid()",
                        (db_name,),
                    )
                    conn.execute(f'DROP DATABASE IF EXISTS "{db_name}"')
            except Exception as exc:
                sys.stderr.write(f"[t32] 清理暫存庫 {db_name} 失敗：{exc}\n")
        for d in (work_dir, media_dir):
            shutil.rmtree(d, ignore_errors=True)


def build_isolated_env(
    *,
    db_url: str,
    media_dir: str,
    life_enabled: bool,
    pilot_league_ids: list[int] | None = None,
    extra: dict[str, str] | None = None,
) -> dict[str, str]:
    """組裝乾淨子行程環境變數（絕不讀取 backend/.env）。"""
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", "/tmp"),
        "LANG": "en_US.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": str(BACKEND_DIR),
        "DATABASE_URL": db_url,
        "STORAGE_BACKEND": "local",
        "MEDIA_LOCAL_DIR": media_dir,
        "JWT_SECRET": "dev-secret-change-me",
        "LIFE_ENABLED": "true" if life_enabled else "false",
        "LIFE_PILOT_LEAGUE_IDS": ",".join(str(i) for i in (pilot_league_ids or ())),
        "RATE_LIMIT_ENABLED": "false",
    }
    if extra:
        env.update(extra)
    return env


def get_process_tree_rss_kb(root_pid: int) -> tuple[int, int]:
    """使用 macOS/POSIX ps 量測 root_pid 本身 RSS 與整個子行程樹（含 Chromium 等）總 RSS（KB）。"""
    try:
        out = subprocess.check_output(
            ["ps", "-axo", "pid=,ppid=,rss="],
            text=True,
            timeout=5,
        )
    except Exception:
        return (0, 0)

    children: dict[int, list[int]] = {}
    rss_by_pid: dict[int, int] = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) != 3:
            continue
        try:
            pid, ppid, rss = int(parts[0]), int(parts[1]), int(parts[2])
        except ValueError:
            continue
        rss_by_pid[pid] = rss
        children.setdefault(ppid, []).append(pid)

    if root_pid not in rss_by_pid:
        return (0, 0)

    stack = [root_pid]
    visited: set[int] = set()
    total_kb = 0
    while stack:
        p = stack.pop()
        if p in visited:
            continue
        visited.add(p)
        total_kb += rss_by_pid.get(p, 0)
        stack.extend(children.get(p, ()))
    return (rss_by_pid.get(root_pid, 0), total_kb)


class ProcessRssMonitor:
    """背景每 interval_sec 抽樣指定 PID 的本身與子行程樹 RSS 峰值（MB）。"""

    def __init__(self, pid: int, interval_sec: float = 0.05) -> None:
        self.pid = pid
        self.interval_sec = interval_sec
        self.peak_self_kb = 0
        self.peak_tree_kb = 0
        self.samples = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._sample_once()
        self._thread.start()

    def _sample_once(self) -> None:
        self_kb, tree_kb = get_process_tree_rss_kb(self.pid)
        if self_kb > 0 or tree_kb > 0:
            self.samples += 1
            if self_kb > self.peak_self_kb:
                self.peak_self_kb = self_kb
            if tree_kb > self.peak_tree_kb:
                self.peak_tree_kb = tree_kb

    def _run(self) -> None:
        while not self._stop.is_set():
            self._sample_once()
            self._stop.wait(self.interval_sec)

    def stop(self) -> dict[str, float | int]:
        self._stop.set()
        self._thread.join(timeout=3)
        self._sample_once()
        return {
            "peak_self_mb": round(self.peak_self_kb / 1024.0, 2),
            "peak_tree_mb": round(self.peak_tree_kb / 1024.0, 2),
            "samples": self.samples,
        }
