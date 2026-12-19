#!/usr/bin/env bash
# BL16 — 野球人生 M1 Migration 20261219_0022 <-> 20261208_0017 真實回退與還原腳本
# 本檔為 handoff/bl16/README.md §6.3 與 §9.2 的唯一真實指令來源，
# handoff/bl16/recovery_drill.py 演練 3 直接執行本腳本驗證每一條指令（含未開開關時的反向防呆）。
#
# 執行前提：
# - 應於本機 repo 執行（Render 容器內無 backend/.venv），並連向目標資料庫。
# - 本機 pg_dump / psql 主版本不可低於目標 PostgreSQL（Supabase）伺服器主版本。
# - 連 Supabase 須使用直連或 session pooler（不可使用 6543 埠 transaction pooler），且帳號須具備 DDL 權限。
# - 止血與降版／還原階段，線上 Web 服務應維持 LIFE_ENABLED=false；
#   僅於最後執行 replay-and-restore-prefs 單一指令時，臨時傳入 LIFE_ENABLED=true 與 LIFE_PILOT_LEAGUE_IDS。
set -euo pipefail

if [[ -z "${DATABASE_URL:-}" ]]; then
  echo "ERROR: 請先設定 DATABASE_URL" >&2
  exit 2
fi

REPO_ROOT="${REPO_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
BACKUP_DIR="${BACKUP_DIR:-$PWD/bl16_backup}"
ALEMBIC_BIN="${ALEMBIC_BIN:-$REPO_ROOT/backend/.venv/bin/alembic}"
PYTHON_BIN="${PYTHON_BIN:-$REPO_ROOT/backend/.venv/bin/python}"

# 1. 將 SQLAlchemy 連線字串（postgresql+psycopg://）轉為 pg_dump / psql 認可的 libpq 格式（postgresql://）
PG_URL="${DATABASE_URL/postgresql+psycopg:\/\//postgresql://}"
if [[ "$PG_URL" != postgresql://* && "$PG_URL" != postgres://* ]]; then
  echo "ERROR: 無法識別的 PostgreSQL 連線字串格式" >&2
  exit 2
fi

# 外鍵拓撲順序的 7 張不可重算表（無外鍵指向衍生表，不需 superuser --disable-triggers）
IRREPLACEABLE_TABLES=(
  life_league_settings
  life_rulesets
  life_characters
  life_audit
  life_challenge_choices
  life_ref_players
  life_season_closures
)

# 全部含 id sequence 需重設的不可重算／保留歷史表
SEQUENCE_TABLES=(
  life_rulesets
  life_characters
  life_audit
  life_challenge_choices
  life_ref_players
  life_season_closures
  life_season_summaries
)

cmd="${1:-}"
case "$cmd" in
  backup)
    mkdir -p "$BACKUP_DIR"
    for tbl in "${IRREPLACEABLE_TABLES[@]}"; do
      pg_dump "$PG_URL" --data-only --no-owner --no-privileges -t "$tbl" > "$BACKUP_DIR/${tbl}.sql"
    done
    # 備份年度報告完整歷史（所有版本與原始 generated_at/content），並將 batch_id 設為 NULL 以免還原時撞 life_batches 外鍵
    psql "$PG_URL" -v ON_ERROR_STOP=1 -c \
      "\copy (SELECT id, league_id, season_id, character_id, version, generated_at, content, content_hash, algorithm_version, sample_size, trigger_reason, NULL::bigint AS batch_id, created_at FROM life_season_summaries ORDER BY id) TO '$BACKUP_DIR/life_season_summaries.csv' WITH (FORMAT csv, HEADER true)"
    # 備份使用者置頂與已讀狀態（不可重算之互動偏好）
    psql "$PG_URL" -v ON_ERROR_STOP=1 -c \
      "\copy (SELECT character_id, game_id, pinned, seen_at FROM life_game_results WHERE pinned = true OR seen_at IS NOT NULL ORDER BY character_id, game_id) TO '$BACKUP_DIR/card_prefs.csv' WITH (FORMAT csv, HEADER true)"
    ;;

  downgrade-step)
    target_rev="${2:?請提供降版目標版本，例如 20261219_0021}"
    # 必須先切進 backend/，alembic.ini 的 script_location=app/migrations 才會生效
    (
      cd "$REPO_ROOT/backend"
      PGOPTIONS="-c lock_timeout=5000" "$ALEMBIC_BIN" -c alembic.ini downgrade "$target_rev"
    )
    ;;

  upgrade-head)
    (
      cd "$REPO_ROOT/backend"
      PGOPTIONS="-c lock_timeout=5000" "$ALEMBIC_BIN" -c alembic.ini upgrade 20261219_0022
    )
    ;;

  restore)
    # 依外鍵順序還原 7 張不可重算表
    for tbl in "${IRREPLACEABLE_TABLES[@]}"; do
      psql "$PG_URL" -v ON_ERROR_STOP=1 -f "$BACKUP_DIR/${tbl}.sql"
    done
    # 還原年度報告完整多版歷史（batch_id 已於備份時置為 NULL）
    psql "$PG_URL" -v ON_ERROR_STOP=1 -c \
      "\copy life_season_summaries (id, league_id, season_id, character_id, version, generated_at, content, content_hash, algorithm_version, sample_size, trigger_reason, batch_id, created_at) FROM '$BACKUP_DIR/life_season_summaries.csv' WITH (FORMAT csv, HEADER true)"
    # 對全部 7 張含 id sequence 的 life 表重設 sequence，避免後續新增撞主鍵
    for tbl in "${SEQUENCE_TABLES[@]}"; do
      psql "$PG_URL" -v ON_ERROR_STOP=1 -c \
        "SELECT CASE WHEN EXISTS (SELECT 1 FROM ${tbl}) THEN setval(pg_get_serial_sequence('${tbl}', 'id'), (SELECT MAX(id) FROM ${tbl}), true) ELSE setval(pg_get_serial_sequence('${tbl}', 'id'), 1, false) END;"
    done
    ;;

  replay-and-restore-prefs)
    # 防呆 1：重播必須臨時設定 LIFE_ENABLED=true 與 LIFE_PILOT_LEAGUE_IDS（只影響本指令，線上 Web 服務仍可維持 LIFE_ENABLED=false）
    life_enabled_lc="$(printf '%s' "${LIFE_ENABLED:-}" | tr '[:upper:]' '[:lower:]')"
    if [[ "$life_enabled_lc" != "true" && "$life_enabled_lc" != "1" ]]; then
      echo "ERROR: replay-and-restore-prefs 必須臨時設定 LIFE_ENABLED=true（目前為 '${LIFE_ENABLED:-<未設定>}'），否則 worker --once 不會執行重播。請改以：LIFE_ENABLED=true LIFE_PILOT_LEAGUE_IDS=<聯盟ID> bash $0 replay-and-restore-prefs" >&2
      exit 3
    fi
    if [[ -z "${LIFE_PILOT_LEAGUE_IDS:-}" ]]; then
      echo "ERROR: replay-and-restore-prefs 必須臨時設定 LIFE_PILOT_LEAGUE_IDS（包含要重建的聯盟 ID），否則 worker --once 不會掃描任何聯盟。" >&2
      exit 3
    fi

    # 防呆 2：確認資料庫中至少有 1 個聯盟的 life_league_settings.enabled=true（worker 三層開關皆須通過）
    enabled_leagues_cnt="$(psql "$PG_URL" -v ON_ERROR_STOP=1 -tAc "SELECT COUNT(*) FROM life_league_settings WHERE enabled = true")"
    if [[ "${enabled_leagues_cnt:-0}" -le 0 ]]; then
      echo "ERROR: 資料庫中沒有任何聯盟開啟 life_league_settings.enabled=true，worker --once 不會掃描任何聯盟。請在線上 Web 維持 LIFE_ENABLED=false 的前提下，先暫時將目標聯盟的 life_league_settings.enabled 設為 true 跑完重播再關回。" >&2
      exit 4
    fi

    # 記錄重播前已完成工作數，供重播後檢核是否真的處理了工作
    done_jobs_before="$(psql "$PG_URL" -v ON_ERROR_STOP=1 -tAc "SELECT COUNT(*) FROM life_jobs WHERE state = 'done'")"

    # 執行真實結算程序重建衍生表（因報告內容雜湊不變，既有歷史版本保留且不多出新版本）
    "$PYTHON_BIN" -m app.life.worker --once

    done_jobs_after="$(psql "$PG_URL" -v ON_ERROR_STOP=1 -tAc "SELECT COUNT(*) FROM life_jobs WHERE state = 'done'")"
    jobs_processed=$(( done_jobs_after - done_jobs_before ))
    card_count="$(psql "$PG_URL" -v ON_ERROR_STOP=1 -tAc "SELECT COUNT(*) FROM life_game_results")"

    # 防呆 3：不可靜默成功 — 若未處理任何工作或卡片數為 0，立即以非 0 結束並提示
    if [[ "$jobs_processed" -le 0 ]]; then
      echo "ERROR: worker --once 未處理任何結算工作（done_jobs_before=${done_jobs_before}, done_jobs_after=${done_jobs_after}）。請檢查 LIFE_PILOT_LEAGUE_IDS 是否包含目標聯盟 ID、以及目標聯盟於 life_league_settings.enabled 是否為 true。" >&2
      exit 5
    fi
    if [[ "${card_count:-0}" -le 0 ]]; then
      echo "ERROR: 重播後 life_game_results 卡片數仍為 0，無法回寫置頂與已讀，請檢查工作狀態（SELECT state, COUNT(*) FROM life_jobs GROUP BY state）。" >&2
      exit 6
    fi

    # 計算 card_prefs.csv 預期回寫筆數（扣除首行 header）
    prefs_csv="$BACKUP_DIR/card_prefs.csv"
    if [[ ! -f "$prefs_csv" ]]; then
      echo "ERROR: 找不到偏好備份檔：$prefs_csv" >&2
      exit 7
    fi
    total_csv_lines="$(wc -l < "$prefs_csv" | tr -d ' ')"
    expected_prefs=$(( total_csv_lines > 0 ? total_csv_lines - 1 : 0 ))

    # 以可執行 SQL 回寫置頂（pinned）與已讀（seen_at），並取得實際 UPDATE 筆數
    update_out="$(psql "$PG_URL" -v ON_ERROR_STOP=1 -tA <<SQL
BEGIN;
CREATE TEMP TABLE _bl16_card_prefs (
  character_id bigint NOT NULL,
  game_id bigint NOT NULL,
  pinned boolean NOT NULL,
  seen_at timestamptz
) ON COMMIT DROP;
\copy _bl16_card_prefs FROM '$prefs_csv' WITH (FORMAT csv, HEADER true)
WITH updated AS (
  UPDATE life_game_results AS r
  SET pinned = p.pinned,
      seen_at = p.seen_at
  FROM _bl16_card_prefs AS p
  WHERE r.character_id = p.character_id
    AND r.game_id = p.game_id
  RETURNING 1
)
SELECT COUNT(*) FROM updated;
COMMIT;
SQL
)"
    updated_prefs="$(printf '%s\n' "$update_out" | grep -E '^[0-9]+$' | tail -n 1)"
    updated_prefs="${updated_prefs:-0}"

    # 防呆 4：實際 UPDATE 筆數少於 card_prefs.csv 列數時必須以非 0 退出並提示
    if [[ "$updated_prefs" -lt "$expected_prefs" ]]; then
      echo "ERROR: 卡片偏好回寫不完整：預期回寫 ${expected_prefs} 筆，實際僅更新 ${updated_prefs} 筆（card_count=${card_count}）。請保留 ${prefs_csv} 並檢查是否有遺漏重播的場次或聯盟。" >&2
      exit 8
    fi
    echo "[rollback_0022_to_0017] replay-and-restore-prefs OK: jobs_processed=${jobs_processed}, cards=${card_count}, prefs_restored=${updated_prefs}/${expected_prefs}"
    ;;

  *)
    echo "用法: $0 {backup|downgrade-step <rev>|upgrade-head|restore|replay-and-restore-prefs}" >&2
    exit 2
    ;;
esac
