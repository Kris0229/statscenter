"""T32：網頁行程連線池設定（DB_POOL_SIZE / DB_MAX_OVERFLOW / DB_POOL_TIMEOUT）。"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.db.session import engine

BACKEND_DIR = Path(__file__).resolve().parent.parent

_POOL_ENV = ("DB_POOL_SIZE", "DB_MAX_OVERFLOW", "DB_POOL_TIMEOUT")


@pytest.fixture
def clean_pool_env(monkeypatch):
    for name in _POOL_ENV:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_defaults(clean_pool_env):
    s = Settings(_env_file=None)
    assert (s.DB_POOL_SIZE, s.DB_MAX_OVERFLOW, s.DB_POOL_TIMEOUT) == (10, 30, 10.0)


def test_env_overrides(clean_pool_env):
    clean_pool_env.setenv("DB_POOL_SIZE", "5")
    clean_pool_env.setenv("DB_MAX_OVERFLOW", "10")
    clean_pool_env.setenv("DB_POOL_TIMEOUT", "30")
    s = Settings(_env_file=None)
    assert (s.DB_POOL_SIZE, s.DB_MAX_OVERFLOW, s.DB_POOL_TIMEOUT) == (5, 10, 30.0)


def test_max_overflow_zero_allowed(clean_pool_env):
    clean_pool_env.setenv("DB_MAX_OVERFLOW", "0")
    assert Settings(_env_file=None).DB_MAX_OVERFLOW == 0


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("DB_POOL_SIZE", "0"),
        ("DB_POOL_SIZE", "-1"),
        ("DB_POOL_SIZE", "101"),
        ("DB_POOL_SIZE", "abc"),
        ("DB_MAX_OVERFLOW", "-1"),
        ("DB_MAX_OVERFLOW", "201"),
        ("DB_POOL_TIMEOUT", "0"),
        ("DB_POOL_TIMEOUT", "-5"),
        ("DB_POOL_TIMEOUT", "301"),
        ("DB_POOL_TIMEOUT", "ten"),
    ],
)
def test_invalid_values_rejected(clean_pool_env, name, value):
    clean_pool_env.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_app_engine_matches_settings():
    s = get_settings()
    pool = engine.pool
    assert pool.size() == s.DB_POOL_SIZE
    assert pool._max_overflow == s.DB_MAX_OVERFLOW
    assert pool._timeout == s.DB_POOL_TIMEOUT
    assert pool._pre_ping is True


def test_env_reaches_engine_in_fresh_process(tmp_path):
    """在沒有 .env 的目錄另起行程：環境變數一路生效到 app.db.session.engine。

    create_engine 不會建立連線，所以這裡不碰任何資料庫。"""
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "PYTHONPATH": str(BACKEND_DIR),
        "PYTHONDONTWRITEBYTECODE": "1",
        "DATABASE_URL": "postgresql+psycopg://u:p@127.0.0.1:1/not_used",
        "DB_POOL_SIZE": "3",
        "DB_MAX_OVERFLOW": "7",
        "DB_POOL_TIMEOUT": "2.5",
    }
    code = (
        "import json; from app.db.session import engine as e; p = e.pool; "
        "print(json.dumps([type(p).__name__, p.size(), p._max_overflow, p._timeout]))"
    )
    out = subprocess.run(
        [sys.executable, "-c", code],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    assert json.loads(out.stdout.strip().splitlines()[-1]) == ["QueuePool", 3, 7, 2.5]
