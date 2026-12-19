"""在獨立暫存資料庫 statscenter_bl16_pytest_* 中執行 pytest，並確保結束清理。"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True

BL16_DIR = Path(__file__).resolve().parent
if str(BL16_DIR) not in sys.path:
    sys.path.insert(0, str(BL16_DIR))

from _env import BACKEND_DIR, PYTHON_BIN, build_isolated_env, isolated_temp_db  # noqa: E402


def main() -> int:
    pytest_args = sys.argv[1:] or [str(BACKEND_DIR / "tests")]
    timeout_sec = int(os.environ.get("BL16_PYTEST_TIMEOUT", "420"))

    with isolated_temp_db("pytest", upgrade_head=False) as env_info:
        env = build_isolated_env(
            db_url=env_info["db_url"],
            media_dir=env_info["media_dir"],
            life_enabled=False,
        )
        cmd = [str(PYTHON_BIN), "-m", "pytest", *pytest_args]
        print(f"[bl16-pytest] db={env_info['db_name']} timeout={timeout_sec}s cmd={' '.join(cmd)}", flush=True)
        proc = subprocess.run(
            cmd,
            cwd=env_info["work_dir"],
            env=env,
            timeout=timeout_sec,
            check=False,
        )
        return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
