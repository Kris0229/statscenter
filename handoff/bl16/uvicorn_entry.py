"""BL16 真實 uvicorn 啟動包裝腳本（不改任何產品程式）。

用途：
- 基準組 A（核心單獨）與組 B（核心＋遊戲）：傳入 --disable-report-image，將背景戰報產圖
  generate_report_image_job 替換為 no-op，以乾淨隔離並對照 T31 戰報產圖的延遲與記憶體開銷。
- 基準組 C（核心＋遊戲＋戰報產圖）：不傳 --disable-report-image，完整執行真實 Playwright Chromium 背景產圖。
"""
from __future__ import annotations

import argparse
import sys

sys.dont_write_bytecode = True

import uvicorn  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--disable-report-image", action="store_true")
    args = parser.parse_args()

    from app.main import app

    if args.disable_report_image:
        from app.services import report_image

        report_image.generate_report_image_job = lambda _game_id: None  # type: ignore[assignment]

    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        log_level="warning",
        access_log=False,
    )


if __name__ == "__main__":
    main()
