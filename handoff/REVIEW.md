# handoff/REVIEW.md — 第 2 輪審查紀錄

## T01 — 審查 1

- **結果**：FAIL
- **摘要**：發現：嚴重 0、重要 1、細節 1

### 執行過的指令與結果

```bash
# 1. Lint
cd backend && .venv/bin/ruff check app tests
# 結果：All checks passed! (exit 0)

# 2. T01 指定測試（獨立 reviewer DB：statscenter_rv_agy）
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_agy && .venv/bin/pytest -q tests/test_migrations.py tests/test_constraints.py
# 結果：22 passed, 1 warning in 0.64s (exit 0)

# 3. 後端全套測試
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_agy && .venv/bin/pytest -q
# 結果：206 passed, 1 warning in 59.30s (exit 0)

# 4. 還原重產的 golden PNG
cd backend && git checkout -- ../fixtures/golden
# 結果：exit 0（工作樹只剩 T01 變更檔案）
```

### 驗收條件核對

- `20261208_0013_ghost_players.py`（revision / down_revision、`game_lineups` 與 `pitching_lines` 欄位與 3 個 CHECK、2 個部分唯一索引、`downgrade` 保護邏輯、檔頭 How to revert）：**符合**。特別是補上 `ghost_no IS NOT NULL` 避開 SQL 三值邏輯讓全 NULL 通過 CHECK，處理得很好。
- `backend/app/models/game.py`：`GameLineup` 與 `PitchingLine` 欄位可 NULL、CHECK 約束與部分唯一索引與 migration 0013 完全一致：**符合**。
- `backend/tests/test_constraints.py`：各約束拒絕測試、合法 Ghost 寫入測試、既有測試與後端全套通過：**符合**，但 `test_downgrade_0013_refuses_while_ghost_rows_exist` 有一個會在 T07 立即爆炸的必填修問題（見下）。

### 必修項目（Must-fix）

1. **[重要] `backend/tests/test_constraints.py:205`、`backend/tests/test_constraints.py:222` — `test_downgrade_0013_refuses_while_ghost_rows_exist` 在 T07 新增 migration 0014 後必定失敗**
   - **怎麼會發生**：第 205 行將資料庫升到 `"head"`，而 `backend/app/migrations/env.py:42` 以單一交易包住整段 `run_migrations()`。一旦 T07 加入 `20261208_0014`，第 219 行呼叫 `command.downgrade(cfg, "20260905_0012")` 時會先跑 `0014 -> 0013` 再因 `0013` 丟出 `RuntimeError` 而整筆 rollback，導致 `alembic_version` 停在 `20261208_0014` 而非 `20261208_0013`，第 222 行斷言必定失敗（且 T07 不可修改既有測試斷言）。
   - **建議怎麼改**：測試起頭改為 `command.upgrade(cfg, "20261208_0013")`（而非 `"head"`），並改用原始 SQL (`text("INSERT INTO ...")`) 建立測試列，避免之後 T20 在 `League` ORM model 加 `public_enabled` 時對 `0013` schema insert 報缺欄；`finally` 區塊仍恢復升至 `"head"`。

### 細節（Nit）

1. **`backend/tests/test_constraints.py:120`**：`test_valid_ghost_rows_can_be_written` 只寫入 1 名 Ghost 投手，建議順手多插 1 名同場同隊 `ghost_no=2, seq=1` 的 Ghost 投手，直接釘住既有 `uq_pitching_lines_game_roster_seq` 在 `roster_id IS NULL` 時不會互相衝突。

> 備註：本任務涉及 schema 與 migration，依 `REVIEW.md` 僅在本機驗證，正式 DB 執行前須先經 Kris 確認。


## T01 — 審查 2

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 0（沒有發現問題）

### 執行過的指令與結果

```bash
# 1. Lint
cd backend && .venv/bin/ruff check app tests
# 結果：All checks passed! (exit 0)

# 2. 後端全套測試（獨立 reviewer DB：statscenter_rv_agy）
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_agy && .venv/bin/pytest -q
# 結果：206 passed, 1 warning in 59.02s (exit 0)

# 3. 還原重產的 golden PNG
cd backend && git checkout -- ../fixtures/golden
# 結果：exit 0
```

### 複查結果

- **必修項目（已修正）**：`backend/tests/test_constraints.py:206-274` 已將 `test_downgrade_0013_refuses_while_ghost_rows_exist` 改為升至固定版本 `"20261208_0013"` 並以原始 SQL 寫入測試資料，`finally` 恢復升至 `"head"`；同時清除了未使用的 `Session` import。未來 T07（0014）與 T20（`leagues.public_enabled`）不會再觸發假失敗。
- **細節項目（已修正）**：`backend/tests/test_constraints.py:120-123` 已補上第 2 名同場同隊 `ghost_no=2, seq=1` 的 Ghost 投手，驗證 `uq_pitching_lines_game_roster_seq` 在 `roster_id IS NULL` 時不會衝突。
- **其餘檔案確認**：`backend/app/models/game.py` 與 `backend/app/migrations/versions/20261208_0013_ghost_players.py` 無未預期更動，全部驗收條件通過。


## T02 — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 0（沒有發現問題）

### 執行過的指令與結果

```bash
# 1. Lint
cd backend && .venv/bin/ruff check app tests
# 結果：All checks passed! (exit 0)

# 2. T02 指定測試（獨立 reviewer DB：statscenter_rv_agy）
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_agy && .venv/bin/pytest -q tests/test_ghost_entry.py tests/test_score_entry.py
# 結果：32 passed, 1 warning in 8.04s (exit 0)

# 3. 後端全套測試
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_agy && .venv/bin/pytest -q
# 結果：227 passed, 1 warning in 63.60s (exit 0)

# 4. 還原重產的 golden PNG
cd backend && git checkout -- ../fixtures/golden
# 結果：exit 0
```

### 驗收條件核對

1. **混合正式球員與 Ghost 打序存讀**：`backend/app/api/games.py`（`_identity_out`、`_lineup_row_out`、`put_lineup`、`get_lineup`）與 `backend/app/schemas/lineup.py` 正確輸出 `is_ghost=true`、`name="Ghost #n"`、`roster_id`/`player_id`/`number` 為 `null`；由 `backend/app/services/ghost.py` 的 `ghost_label` 單一來源產出名稱。**符合**。
2. **非法輸入 422**：`_require_number_xor_ghost` 攔截同時給、皆未給、`ghost_no < 1`；`put_lineup` 預先檢查同隊重複 `ghost_no` 且在刪除舊打序前中止，不損壞原資料。**符合**。
3. **Ghost 打擊存讀**：`put_batting_lines` / `get_batting_lines` / `_batting_line_out` / `BattingLineOut` 完整支援 Ghost 列。**符合**。
4. **Ghost 投手存讀與 6 決定旗標禁止**：`put_pitching_lines` 在刪寫資料與遞增 `data_version` 前檢查 `GHOST_FORBIDDEN_DECISIONS` 全 6 項，任一為 true 即回 422（含「Ghost 投手不記勝敗救援」訊息），資料庫與 `data_version` 皆未改動。**符合**。
5. **同隊 5 名 Ghost 無人數上限**：打序與投手皆無上限，已測。**符合**。
6. **`data_version` 樂觀鎖**：PUT 仍遞增 `data_version`，舊版回 409。**符合**。
7. **權限與隔離**：沿用聯盟 admin 權限，`power`/`user` 維持 403；Ghost 列若有 `position_id` 仍經 `_get_position_or_404` 驗證同聯盟，無資料越界。**符合**。
8. **三個 GET 端點在含 Ghost 列時回 200**：`lineups/{team}`、`batting`、`pitching` 皆通過。**符合**。
9. **範圍與回歸**：未動到 `services/boxscore.py` 等顯示層與前端，後端全套 227 passed。**符合**。


## T03 — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 0（沒有發現問題）

### 執行過的指令與結果

```bash
# 1. Lint
cd backend && .venv/bin/ruff check app tests
# 結果：All checks passed! (exit 0)

# 2. T03 指定測試（獨立 reviewer DB：statscenter_rv_agy）
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_agy && .venv/bin/pytest -q tests/test_ghost_display.py tests/test_boxscore.py tests/test_reports.py tests/test_report_image.py tests/test_exports.py tests/test_mvp.py
# 結果：28 passed, 1 warning in 14.29s (exit 0)

# 3. 後端全套測試
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_agy && .venv/bin/pytest -q
# 結果：232 passed, 1 warning in 65.55s (exit 0)

# 4. 還原重產的 golden PNG
cd backend && git checkout -- ../fixtures/golden
# 結果：exit 0
```

### 驗收條件核對

1. **三處主隊總分含 Ghost 且與逐局比分一致**：`boxscore.py`（`_batting` 改 OUTER JOIN）、`reports.py`（`_team_batting` 改 OUTER JOIN）、`report_template.py`（`_team_batting_totals` 直接由 `BattingLine` JOIN `GameLineup` 加總，本就含 Ghost）三者總分一致，已由 `test_team_scores_include_ghost_runs_everywhere` 驗證。**符合**。
2. **Boxscore 打擊／投球表 Ghost 欄位**：`backend/app/services/boxscore.py` 的 `_batting` 與 `_pitching` 均改為 OUTER JOIN，Ghost 列輸出 `name=ghost_label(n)`、`player_id=None`、`is_ghost=True`、打擊 `avg=None`、投手 `decision=None`。**符合**。
3. **全壘打／亮點含 Ghost**：`batting_notes.HR` 與 `report-highlights` 的 `home_runs`、`multi_hit_batters`、`big_strikeout_pitchers` 均正確顯示 `Ghost #n`，且 `_running_avg_as_of` 與 `player_stats.py` 維持 INNER JOIN 排除 Ghost。**符合**。
4. **戰報 HTML 與 Boxscore Excel**：`report_template.py` `_pitcher_cards` 改 OUTER JOIN、`TEMPLATE_VERSION` 升至 `"2"`、`render_report_html` 含 `Ghost #1`；`exports.py` 的 `build_boxscore_workbook` 不依賴 `player_id` 且能正常輸出含 Ghost 列之 Excel。**符合**。
5. **既有測試斷言變更查核**：`git diff -- backend/tests/` 唯一改動的既有測試為 `backend/tests/test_report_image.py:16`（`template_version` 從 `"1"` 改為 `"2"`），屬 T03／SPEC §2.4 明定「`TEMPLATE_VERSION` 加一號」之必然更新，非掩蓋問題；`test_boxscore.py` 等其餘既有測試均未修改即通過。**符合**。
6. **後端全套回歸**：232 passed；未改動 `backend/` 以外之檔案。**符合**。


## T07 — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 0（沒有發現問題）

### 執行過的指令與結果

```bash
# 1. Lint
cd backend && .venv/bin/ruff check app tests
# 結果：All checks passed! (exit 0)

# 2. T07 指定測試（獨立 reviewer DB：statscenter_rv_agy）
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_agy && .venv/bin/pytest -q tests/test_migrations.py tests/test_seed.py tests/test_memberships.py
# 結果：11 passed, 1 warning in 2.58s (exit 0)

# 3. 後端全套測試
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_agy && .venv/bin/pytest -q
# 結果：239 passed, 1 warning in 66.06s (exit 0)

# 4. 還原重產的 golden PNG
cd backend && git checkout -- ../fixtures/golden
# 結果：exit 0
```

### 驗收條件核對

1. **Migration `20261208_0014_league_memberships.py`**：`revision = "20261208_0014"`、`down_revision = "20261208_0013"`；欄位、CHECK（`role <> 'super_admin'`）、`UNIQUE (league_id, user_id)`、`idx_league_memberships_user (user_id, status)`、RLS 開啟、backfill SQL、downgrade 寫回預設聯盟角色再 drop 表、檔頭 How to revert 均與 SPEC §3.2 完全一致；未刪動 `users.league_id`／`users.role`／`ck_users_tenancy`。**符合**。
2. **Model 與輔助服務**：`LeagueMembership` 與 migration 0014 一致並於 `models/__init__.py` 匯出；`User` model 已加新語意註解；`app/services/memberships.py` 實作 SPEC §3.3 要求的全部 5 個函式（`get_active_membership`、`list_active_memberships`、`is_member`、`add_membership`、`set_role`）。未動到 `deps.py` 或任何授權邏輯。**符合**。
3. **測試工廠與 seed**：`tests/conftest.py` 的 `make_user` 對非 `super_admin` 同步建立 membership；`app/db/seed.py` 的 `_get_or_create_admin` 同步建立 admin membership 且維持冪等；`test_seed.py` 與 `test_migrations.py`（`EXPECTED_TABLES`）均已更新。**符合**。
4. **Migration 回填與降版測試**：`tests/test_migrations.py` 以固定 revision `20261208_0013` 與原始 SQL 建 1 名 `super_admin`＋2 名不同聯盟帳號（含 1 名 inactive），驗證升級回填恰 2 列且欄位一致、改角色為 `admin` 後降版至 `0013` 會寫回 `users.role` 且刪表、`super_admin` 不受影響。**符合**。
5. **約束與 RLS 測試**：`tests/test_memberships.py` 驗證 `role='super_admin'` 與重複 `(league_id, user_id)` 被 DB 拒絕、`pg_class.relrowsecurity` 為 `True`，以及 5 個服務函式行為。**符合**。
6. **後端全套回歸**：239 passed（含 T01 的 0013 降版測試在 `head = 0014` 下順利通過）。**符合**。

> 備註：本任務涉及 schema、migration 與資料回填，依 `REVIEW.md` 僅在本機驗證，正式 DB 執行前須先經 Kris 確認。


## T05 — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 2
- **審查範圍**：未 staged 的 `frontend/` 變更（`api/types.ts`、`BoxscorePage.tsx`、`ScoreEntryPage.tsx`、`scoreEntry/BattingGrid.tsx`、`PitchingGrid.tsx`、`ScoreEntryPage.css`、`validation.ts`、`validation.test.ts`）＋新檔 `frontend/src/pages/scoreEntry/ghost.test.tsx`。

### 執行過的指令與結果

```bash
# 前端（審查者：Claude）
cd frontend && npm run lint     # 0 errors、10 warnings（react-refresh/only-export-components、set-state-in-effect，皆為既有模式），exit 0
cd frontend && npm run build    # tsc + vite build 成功，exit 0
cd frontend && npm test         # 3 files / 25 tests passed（validation 20、App 2、ghost 3），exit 0

# 後端回歸（T05 未動 backend/，僅確認未受影響；獨立 DB statscenter_rv_claude）
cd backend && .venv/bin/ruff check app tests   # All checks passed!
cd backend && .venv/bin/pytest -q              # 239 passed, 1 warning
cd backend && git checkout -- ../fixtures/golden   # exit 0
```

### 驗收條件核對

1. **新增 vitest**：`ghost.test.tsx` 以完整 `ScoreEntryPage` 驗證：背號欄按 `g` 切成唯讀 `Ghost #n`、再按還原；預設 n 取打序＋投手合看的最小未用正整數（打序用 {1,2} 後投手得 3、還原後重用 1）；投手可選「沿用打序 Ghost #1」或「新的 Ghost」；送出 payload Ghost 列為 `{ghost_no}` 且無 `number` 鍵、正式球員列無 `ghost_no` 鍵；Ghost 投手列 6 個決定勾選框 disabled、先發／完投／完封仍可用。`validation.test.ts` 另補 `nextGhostNo`、`buildLineupRows`、`buildPitchingLines`、`rowIdentityKey` 單元測試。**符合**。
2. **既有 `validation.test.ts`、`App.test.tsx`**：未修改既有案例即通過。**符合**。
3. **前端全套**：lint／build／test 全過。**符合**。
4. **手動端到端（本機前後端、全鍵盤、重新整理後資料仍在）**：審查者未重做手動流程；`ghost.test.tsx` 第 3 案以 mock API 覆蓋「重新載入後 Ghost 打者／投手還原且格子顯示已儲存」。**需 coder2 在回報中附上手動操作步驟與結果**，Kris 合併前請確認。

### 正確性重點（已確認無問題）

- 載入時打擊列改以 `lineup_id` 對應（`ScoreEntryPage.tsx` 的 `battingByLineup`），避免多名 Ghost 的 `roster_id` 皆為 null 而在 Map 中互相覆蓋——這是計分資料遺失類風險，已正確處理。
- 投手列改為依隊伍各自 `fetchPitchingLines(gameId, teamId)`，不再靠 `player_id` 比對球隊（Ghost 無 `player_id`，舊寫法會讓 Ghost 投手消失）；後端 `GET /games/{id}/pitching?team_id=` 已支援。
- 儲存後 `reattach` 對 Ghost 以 `ghost_no + bat_order + sub_index` 對回 `lineup_id`，對正式球員也補上 `sub_index` 比對。
- 切成 Ghost 投手時即清掉 6 個決定旗標，畫面不會出現「已勾選但停用」的狀態。
- 儲存格仍為原生 `<input>`／`<select>`；`G` 按鈕 `tabIndex=-1`，鍵盤以 `g` 鍵操作；停用的勾選框位於列尾，不影響方向鍵導覽。
- MVP 選單（`BoxscorePage.tsx:134`、`:137`）排除 `roster_id` 為 null 的 Ghost，符合 SPEC §2.3。

### 細節（nit，不影響 PASS）

1. `frontend/src/pages/scoreEntry/validation.ts:152`：`buildPitchingLines` 對 Ghost 列一律把決定旗標強制改 false。目前 UI 已在切換時清除且停用勾選框，所以不會真的吞掉資料；但若日後 state 出錯，這層會默默修正而掩蓋 bug，與 SPEC §2.3「不要默默改成 false」的精神相反。建議改為保留原值讓後端 422 顯示錯誤，或至少只在開發模式 assert。
2. `frontend/src/pages/BoxscorePage.tsx:134`：此檔不在 T05「會動到」清單（屬 T06）。改動是 `types.ts` 把 `roster_id` 改可 null 後的必要編譯修正，內容正確；提醒 T06 開工時以此為基礎，勿重複修改。


## T04 — 審查 1

- **結果**：FAIL
- **摘要**：發現：嚴重 0、重要 1、細節 1
- **審查範圍**：`backend/tests/test_ghost_stats.py`（新檔）、`backend/tests/test_golden_dataset.py`（未 staged 差異）、`fixtures/golden/13_ghost_player/`（新目錄）、`fixtures/golden/manifest.json`。其他未 staged 的 `backend/app/` 變更屬 T08，不在本次範圍。

### 執行過的指令與結果

```bash
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_claude
.venv/bin/ruff check app tests                                     # All checks passed!
.venv/bin/pytest -q tests/test_ghost_stats.py tests/test_golden_dataset.py   # 19 passed, 1 warning
.venv/bin/pytest -q                                                # 257 passed, 1 warning
git checkout -- ../fixtures/golden                                 # exit 0
```

### 必修

1. **`fixtures/golden/manifest.json` 沒有加入情境 13**（重要）。TASKS T04「會動到」與 SPEC §2.5 都要求在 manifest 加一筆，但這個檔案沒有任何變更，`scenarios` 仍停在 `12_cross_league_read_write_attempts`（`fixtures/golden/manifest.json:17`）。manifest 是 Golden Dataset 的情境清單，漏掉這筆，之後看 manifest 的人會以為只有 12 個情境，§9.3 驗收條件 10 的範例場次也找不到。
   **建議**：在 `scenarios` 尾端加 `{ "id": "13_ghost_player", "spec_item": …, "description": "Ghost players: 2 Ghost batters + 1 Ghost pitcher; team score includes Ghost runs, leaderboards exclude Ghosts." }`，`spec_item` 依既有編號慣例填（對應 SPEC_UPDATE §9.3 第 10 項）。

### 驗收條件核對

1. **排行榜沒有 Ghost**：`test_leaderboards_exclude_ghost_batters_and_pitchers` 斷言打擊、投球排行榜的 `player_id` 集合恰好等於正式球員，主隊正式打者的 `g`、`pa` 不含 Ghost。**符合**。
2. **`qualified`／率值不受 Ghost 影響**：`test_qualified_and_rates_unchanged_with_or_without_ghosts` 建兩個聯盟、相同正式球員數據，比對 `qualified`、`avg/obp/slg/ops`、`era/whip/oppavg` 完全相同；達標與未達標兩種情況都有釘住。**符合**（見細節 1）。
3. **對手面對 Ghost 的成績照算**：`test_opponent_stats_against_ghosts_are_counted` 中，客隊投手 SO=3（其中 2 次對 Ghost）、客隊打者 H=3（其中 2 支對 Ghost 投手），都完整出現在排行榜。**符合**。
4. **戰績含 Ghost 得分**：`test_standings_boxscore_and_highlights_agree_on_ghost_runs` 讓 Ghost #1 打下 3 分中的 2 分，standings 勝負與得失分、boxscore `line_score.*_totals.r`、report highlights 比分三者一致。**符合**。
5. **含 Ghost 的四項核對**：`test_validate_four_checks_all_ok_with_ghosts` 中數字平衡，4 項都是 ok。**符合**。
6. **跨場不累積**：`test_ghost_does_not_accumulate_across_games_or_appear_in_player_apis` 讓兩場都有 Ghost #1；球隊名單、排行榜、正式球員 `/stats`、`/gamelog` 都沒有 Ghost，各場 boxscore 的 Ghost #1 只有該場數字且 `avg=None`。**符合**。
7. **Golden 13**：`test_golden_13_ghost_player` 產出 `input.json`／`expected.json`，內容含比分 4-2 與勝負、Boxscore 的 `Ghost #n`（`player_id=null`、`avg=null`、投手 `decision=null`）、排行榜沒有 Ghost、對手成績（客1 H=2、客2 SO=2）、highlights 全壘打榜上有 `Ghost #1`。數字我逐項核過，打擊與投手的 AB／H／R／SO 互相平衡，出局數 21／18 也合理。`test_golden_dataset.py` 只新增一個函式，既有 12 個測試沒動。**fixture 內容符合，但 manifest 漏加（見必修 1）**。
8. **後端全套**：257 passed；沒有修改 `backend/app/` 與 `tests/conftest.py`。**符合**。

### SPEC §2.1 規則對應（測試是否真的驗到規則）

| 規則 | 驗證的測試 |
|---|---|
| 1 Ghost 得分算進球隊得分與勝負 | standings／boxscore／highlights 三方一致測試、Golden 13 |
| 2 Boxscore／戰報顯示 `Ghost #n` | Golden 13（boxscore 名稱、highlights `home_runs`）、跨場測試 |
| 3 排除於排行榜與規定打席／局數 | 排行榜排除測試、`qualified` 比對測試 |
| 4 不記真名 | 所有顯示字串都等於 `Ghost #n`；系統沒有建立 player 列（球隊名單測試） |
| 5 對手成績照算 | 對手成績測試、Golden 13 |
| 6 人數不限 | 多個測試同隊放 2 名 Ghost（形式上有驗到，沒有測到上限邊界，但規則本來就沒有上限） |
| 7 Ghost 可當投手 | 每個測試都有 Ghost 投手，Golden 13 有驗 `decision=None` |
| 8 跨場不是同一人 | 跨場不累積測試 |

結論：測試是透過真實 API 驗證規則，不是只為了讓測試通過而寫的空殼。

### 細節（nit）

1. `backend/tests/test_ghost_stats.py:244`：`force=True` 的註解寫「Ghost-extra case 才故意不平衡」，但其實**兩邊都不平衡**：基準聯盟客隊打者 SO=2、主隊投手 SO=4；而且 1-1 和局卻標了勝敗投手。這個測試只比對兩邊的率值，所以結論不受影響，但資料自相矛盾，日後如果 finalize 對 force 加更嚴格的檢查，就容易壞掉。建議把兩邊的數字都調成平衡，或修正註解。

### 備註（不屬 T04，提醒 Kris）

- 跑 golden 測試會改寫既有 01–07、10 的 `expected.json`（新增 `"is_ghost": false`、`template_version` 1→2）與兩張 `scoreboard.png`。原因是 T03 改了輸出格式；目前 repo 裡的既有 golden 檔是舊版。測試只會寫檔、不會比對，所以不會失敗。合併 Ghost 批次時，建議一併重新產生並 commit，讓 golden 檔和程式一致。本次審查已用 `git checkout` 還原。


## T08 — 審查 1

- **結果**：FAIL
- **摘要**：發現：嚴重 0、重要 1、細節 0

### 執行過的指令與結果

```bash
# 1. Lint
cd backend && .venv/bin/ruff check app tests
# 結果：All checks passed! (exit 0)

# 2. T08 指定測試（獨立 reviewer DB：statscenter_rv_agy）
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_agy && .venv/bin/pytest -q tests/test_memberships_auth.py tests/test_auth.py tests/test_tenant_isolation.py tests/test_user_accounts.py
# 結果：35 passed, 1 warning in 10.70s (exit 0)

# 3. 後端全套測試
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_agy && .venv/bin/pytest -q
# 結果：257 passed, 1 warning in 73.33s (exit 0)

# 4. 還原重產的 golden 檔案（不動未追蹤的 fixtures/golden/13_ghost_player/）
cd backend && git checkout -- ../fixtures/golden
# 結果：exit 0
```

### 驗收條件核對

- `backend/app/api/deps.py`（`Principal` frozen dataclass、`get_current_user` 依 DB membership 取角色與聯盟、停用 membership／停用 league 回 401、`require_role`／`get_current_league_id`／`get_readable_league_id` 吃 `Principal`）：**符合**。
- 各 API 檔 `User` → `Principal` 型別替換與 `player_privacy.py`（`grep ": User = Depends(" backend/app/api/` 無殘留），以及 `admin_leagues.py`／`invitations.py`／`teams.py` 的 T08 過渡性 membership 同步寫入：**符合**。
- `backend/app/schemas/auth.py`、`schemas/user.py`、`/me`、`test_memberships_auth.py` 與既有測試回歸：**符合**，但 `backend/app/api/auth.py` 登入選聯盟與 `memberships` 清單漏了檢查聯盟狀態（見下）。

### 必修項目（Must-fix）

1. **[重要] `backend/app/api/auth.py:52-78` — `_choose_login_membership` 與 `_memberships_out` 未過濾 `leagues.status != 'active'`，會導致帳號登入後立刻 401 鎖死**
   - **怎麼會發生**：`backend/app/api/deps.py:60-62` 已規定 `league.status != "active"` 時回 401 `invalid_token`，但 `auth.py:56-68` 的 `_choose_login_membership` 只查 `league_memberships.status == "active"`、沒檢查該聯盟本身是否 active。當多聯盟帳號的預設聯盟（`users.league_id`）被停用（或使用者指定一個已停用的 `league_id` 登入）時，`POST /auth/login` 仍回 200 並簽發該停用聯盟的 token，接著前端呼叫 `GET /me` 立刻 401，使用者完全無法登入到自己其他仍 active 的聯盟；同時 `_memberships_out`（`auth.py:71-78`）也會列出停用的聯盟。
   - **建議怎麼改**：在 `_choose_login_membership` 與 `_memberships_out` 一併檢查 `league is not None and league.status == "active"`（預設聯盟已停用時退回下一個「membership 與 league 皆 active」的聯盟；指定已停用聯盟回 403 `forbidden`；完全沒有可用的 active 聯盟回 403 `no_active_membership`；`_memberships_out` 只回 active 聯盟），並在 `backend/tests/test_memberships_auth.py` 補測預設聯盟停用時的登入退回與 `memberships` 過濾。

> 備註：本任務涉及登入與權限判斷（高風險），依 `REVIEW.md` 僅在本機驗證，上線前須先經 Kris 確認。


## T08 — 審查 2

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 0（沒有發現問題）

### 執行過的指令與結果

```bash
# 1. Lint
cd backend && .venv/bin/ruff check app tests
# 結果：All checks passed! (exit 0)

# 2. 後端全套測試（獨立 reviewer DB：statscenter_rv_agy）
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_agy && .venv/bin/pytest -q
# 結果：260 passed, 1 warning in 72.69s (exit 0)

# 3. 僅還原重產的 golden PNG（不動 fixtures/golden 其餘檔案）
cd backend && git checkout -- '../fixtures/golden/*/scoreboard.png'
# 結果：exit 0
```

### 複查結果

- **必修項目（已修正）**：`backend/app/api/auth.py:52-88` 新增 `_usable_memberships` 同時過濾 `membership.status == "active"` 與 `league.status == "active"`，`_choose_login_membership` 與 `_memberships_out` 皆改由它取得可用聯盟，與 `deps.py:60-62` 規則完全一致；`backend/tests/test_memberships_auth.py:199-233` 補齊三項測試（預設聯盟停用時改選下一個 active 聯盟且 token 可用、指定停用聯盟回 403 `forbidden`、全部聯盟停用回 403 `no_active_membership`）。
- 後端全套 260 passed，T08 全部驗收條件通過。


## T04 — 審查 2

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 0（第 1 輪的必修與細節都已修好，沒有新問題）
- **範圍**：只複審第 1 輪的必修與細節（`fixtures/golden/manifest.json`、`backend/tests/test_ghost_stats.py`），另外判斷既有 golden `expected.json` 被改寫該保留還是還原。

### 執行過的指令與結果

```bash
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_claude
.venv/bin/ruff check app tests                                              # All checks passed!
.venv/bin/pytest -q tests/test_ghost_stats.py tests/test_golden_dataset.py  # 19 passed, 1 warning
.venv/bin/pytest -q                                                         # 260 passed, 1 warning
git checkout -- '../fixtures/golden/*/scoreboard.png'                       # exit 0（依指示只還原 PNG）
```

### 第 1 輪項目複審

1. **必修 1（manifest 缺情境 13）→ 已修**：`fixtures/golden/manifest.json:18` 新增 `13_ghost_player`，`spec_item: 13`，描述正確，JSON 可正常解析。差異只有這一筆加上前一行的逗號。
2. **細節 1（`force=True` 且資料自相矛盾）→ 已修**：`test_qualified_and_rates_unchanged_with_or_without_ghosts` 已拿掉 `force=True`，改走一般定稿，並由 `_enter_and_finalize_game` 斷言 `needs_confirmation is False`，所以兩組數據都必須通過四項核對。我逐項核過：
   - 基準組：主隊 2-1 勝，H 3/3、2/2，R 2/2/2、1/1/1，SO 1/1、3/3，BB 1/1、1/1，全部平衡。勝敗投手和比分一致。
   - Ghost 組：客隊多一名 Ghost 打者和一名 Ghost 投手來吸收多出的數字，主隊 5-2 勝。H 7/7、3/3，R 5/5/5、2/2/2，SO 3/3、4/4，BB 2/2、1/1，全部平衡。
   - 兩組正式球員的打擊與投手成績完全相同，所以比較 `qualified` 和各項率值仍然有效。兩隊都放了 Ghost，反而同時驗到「我方有 Ghost」與「對手有 Ghost」兩種情況。

### 既有 golden `expected.json` 被改寫：判斷與建議

- **是誰寫的檔**：`backend/tests/golden/builder.py:250` 的 `write_golden_fixture()`，每次執行都會把 API 回應原樣覆寫到 `fixtures/golden/<id>/expected.json`，只寫檔、不比對舊快照。會改到 01–07、10，是因為 `backend/tests/test_golden_dataset.py` 裡對應的這 8 支測試：`:71`、`:114`、`:173`、`:234`、`:295`、`:353`、`:416`、`:636`。08、09、11、12 的輸出不含 Boxscore 打擊／投手列，也沒有戰報模板版本，所以沒有變。
- **改了什麼**（`git diff` 統計）：只有兩類，沒有任何數字、ID 或比分改變。
  - 新增 80 處 `"is_ghost": false`：來自 T03 在 `services/boxscore.py` 的打擊、投手列加了 `is_ghost` 欄位（已 staged、已通過審查）。
  - 情境 10 有 2 處 `"template_version": "1"` 改成 `"2"`：來自 T03 依 SPEC §2.4 把 `report_template.py:33` 的 `TEMPLATE_VERSION` 加一號。
- **判斷：保留，跟 T03 一起更新快照，不要還原。** 這些檔案是「真實 API 回應的快照」（見 manifest 的 note）。T03 改了輸出格式，舊快照已經不能代表目前系統的回應；還原等於留下過時的參考資料。新的 Golden 13 本來就含 `is_ghost`，01–07 也要一致才合理。變更內容只有新欄位和版本號，成績數字一個都沒變，可以確認是格式更新，不是統計結果出錯。
- **建議 Kris**：這 8 個 `expected.json` 和 T03 的 staged 變更放在同一個 commit 或同一批合併。`scoreboard.png` 我依指示已還原；如果要讓 PNG 也跟模板 v2 同步，需要另外決定是否重新產生並 commit。


## T09 — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 0（沒有發現問題）

### 執行過的指令與結果

```bash
# 1. Lint
cd backend && .venv/bin/ruff check app tests
# 結果：All checks passed! (exit 0)

# 2. T09 舊寫法殘留查核
grep -rn "\.league_id [!=]= league_id" backend/app/api
# 結果：僅剩 Team / Game / Player / Season / Position / SeasonRoster / Report / Invitation / LeagueMembership，無任何使用者物件比對

grep -rn 'user\.role = \|\.role = "admin"' backend/app/api
# 結果：無符合項目

# 3. T09 指定測試（獨立 reviewer DB：statscenter_rv_agy）
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_agy && .venv/bin/pytest -q tests/test_admin_leagues.py tests/test_invitations.py tests/test_user_accounts.py tests/test_teams_crud.py
# 結果：52 passed, 1 warning in 20.01s (exit 0)

# 4. 後端全套測試
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_agy && .venv/bin/pytest -q
# 結果：310 passed, 1 warning in 91.82s (exit 0)

# 5. 僅還原重產的 golden PNG
cd backend && git checkout -- '../fixtures/golden/*/scoreboard.png'
# 結果：exit 0
```

### 驗收條件核對

1. **既有帳號接受第二聯盟隊長／球員邀請**：`backend/app/api/invitations.py:189-237` 先驗證密碼再判斷 `super_admin` 與是否已為成員（避免密碼錯誤時洩漏成員資訊）；密碼正確時新增目標聯盟 membership、連結 `captain_user_id`／`player.user_id`、發目標聯盟 token，不影響原聯盟角色與連結球員；密碼錯誤回 401 且邀請維持 pending；同聯盟既有成員回 409 `already_member`；`super_admin` 回 409。**符合**。
2. **`promote` 支援 `user_id`／`email` 二擇一**：`backend/app/api/admin_leagues.py:153-197` 與 `backend/app/schemas/league.py:38-45` 皆給或皆不給回 422 `invalid_input`；`email` 可跨聯盟指派既有非 `super_admin` 帳號為本聯盟 admin（原聯盟角色不變），已是本聯盟成員則改角色，已為 admin 或有 inactive membership 或 `super_admin` 回 409；`bootstrap` 遇既有 email 回 409 並提示改用 promote。**符合**。
3. **列 admin／可升級清單改用 membership**：`admin_leagues.py:84-106, 140-150` 改由 `LeagueMembership` 過濾並輸出該聯盟 membership 的 `role`／`league_id`，跨聯盟不同角色帳號會分別正確出現在兩聯盟對應清單。**符合**。
4. **`teams.py` 改用 `is_member` 與 `add_membership`**：建隊／改隊隊長檢查與 `add_player` 連結帳號檢查皆改用 `is_member`；建隊長／球員帳號同步 `add_membership` 並於 email 重複時 409 提示改用邀請連結。**符合**。
5. **既有測試調整查核**：`backend/tests/test_invitations.py:236` 調整 `test_accept_invitation_duplicate_email_is_conflict` 帶正確密碼以對應 SPEC §3.5「既有帳號先驗密碼、再判已為成員 409」，屬合理更新。**符合**。
6. **範圍與回歸**：未動到 `deps.py`、`auth.py`；後端全套 310 passed。**符合**。


## T10 — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 1
- **審查範圍**：`backend/app/api/exports.py`、`media.py`、`reports.py` 的未 staged 差異（T08 的部分已 staged，不在本次範圍），以及新檔 `backend/tests/test_super_admin_readonly.py`。T09 的檔案與 `frontend/` 不在範圍內。

### 執行過的指令與結果

```bash
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_claude
.venv/bin/ruff check app tests        # All checks passed!
.venv/bin/pytest -q tests/test_super_admin_readonly.py tests/test_media.py tests/test_reports.py tests/test_exports.py tests/test_report_image.py
                                      # 61 passed, 1 warning
.venv/bin/pytest -q                   # 310 passed, 1 warning
git checkout -- '../fixtures/golden/*/scoreboard.png'   # exit 0（只還原 PNG）
```

### 驗收條件核對

1. **6 支 GET 改用 `get_readable_league_id`**：`exports.py:23`、`media.py:120`、`reports.py:56`（report-highlights）、`:68`（report/image）、`:153`（reports 列表）、`:170`（單篇 report）。`test_super_admin_six_gets_require_valid_league_id_and_return_scoped_data` 逐支驗證：super_admin 不帶 `league_id` 回 422、帶不存在的聯盟回 404、帶 A 聯盟回 200 且內容只屬於 A（Excel 只有 Alpha 球員、media／reports 的集合精確相等、highlights 的隊名正確）。另外驗證用 B 聯盟的 `league_id` 查 A 聯盟的資源會得到 404，不會跨聯盟讀到資料。report/image 寫入的 `report_images` 快取列 `league_id` 等於目標聯盟，符合 SPEC §3.6。**符合**。
2. **一般角色帶別聯盟的 `league_id` 會被忽略**：`get_readable_league_id` 對非 super_admin 一律回傳 token 裡的聯盟。`test_regular_roles_ignore_foreign_league_id_query_param` 驗證 A 聯盟 admin 帶 `?league_id=B`：6 支都只拿到 A 聯盟資料，查 B 聯盟的資源仍是 404。**符合**（見細節 1）。
3. **super_admin 看得到草稿與已下架媒體；highlights 對 power／user 仍是 403**：`reports.py:160`、`:173` 與 `media.py:132` 把可見範圍放寬為 admin 或 super_admin；`reports.py:31` 的 `_require_admin_or_super` 只允許這兩種角色。測試涵蓋草稿詳情、已下架媒體、user 看不到草稿與下架項目、power／user 呼叫 highlights 都是 403。另外驗證 SPEC 明定不開放的 3 支 GET（邀請列表、名單範本、賽程範本）對 super_admin 仍是 403。**符合**。
4. **防寫測試**：從 `app.routes` 動態列舉。我另外比對了全部 40 支寫入路由，測試涵蓋 33 支，被排除的 7 支剛好是 `/auth/login`、`/auth/refresh`、4 支 `/admin/leagues*` 和 `/invitations/{token}/accept`，和 SPEC 允許的範圍完全一致。每支都用 super_admin 呼叫兩次（不帶與帶 `?league_id=`），都斷言 403；另有 `test_enumerated_write_routes_non_empty` 斷言路由數大於 0。因為測試不帶 body、路徑參數一律填 1，如果有寫入端點漏掉權限檢查，會回 404 或 422 而讓測試失敗，所以能真正抓到退化。**符合**。
5. **後端全套**：310 passed。沒有動到 `deps.py`、`teams.py`、`admin_leagues.py`、`invitations.py`（這幾個檔案的未 staged 差異屬 T09）。**符合**。

### REVIEW.md 重點檢查（資料越界）

- 寫入路徑完全沒有改：上傳、刪除、建立戰報仍然用 `get_current_league_id` 或 `require_role("admin")`，super_admin 會被 403，防寫測試也釘住這一點。
- super_admin 只有在明確帶 `league_id`、而且該聯盟存在時才能讀取；資源一律再用 `league_id` 過濾，所以不會因為 `game_id` 或 `report_id` 猜中別聯盟的資料而讀到。

### 細節（nit）

1. `backend/tests/test_super_admin_readonly.py:227`：在「一般角色帶 B 聯盟 `league_id`」的測試中，media、highlights、report/image、單篇 report 這 4 支只斷言 200，沒有檢查回傳內容屬於 A 聯盟。目前靠下一段「查 B 聯盟資源回 404」間接證明參數被忽略，結論沒問題；如果補上內容斷言（例如 media 的 URL 集合），測試會更直接。


## T06 — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 0（沒有發現問題）

### 執行過的指令與結果

```bash
# 1. 前端 Lint
cd frontend && npm run lint
# 結果：0 errors, 8 warnings（皆為既有 react-refresh 警告，BoxscorePage 零警告）(exit 0)

# 2. 前端型別檢查與建置
cd frontend && npm run build
# 結果：tsc -b && vite build 成功，✓ built in 904ms (exit 0)

# 3. 前端全套測試
cd frontend && npm test
# 結果：Test Files 4 passed (4), Tests 28 passed (28) (exit 0)
```

### 驗收條件核對

1. **`frontend/src/pages/BoxscorePage.tsx`**：
   - 打擊表與投球表透過 `PlayerName` 在 `player_id === null` 時輸出純文字 `<span>`（非 `<Link>`），正式球員維持連往 `/players/{id}`；打擊率欄為 `row.avg ?? "—"`。
   - React list key 改為 `${row.order}-${row.sub}`（打擊表）與 `${i}-${row.name}`（投球表），避免多名 Ghost 的 `player_id: null` 造成 key 衝突。
   - `MvpSection` 以 `row.roster_id !== null` 過濾打序與投球名單，MVP 選單不含 Ghost。
   - `frontend/src/pages/ReportPage.tsx` 僅顯示戰報標題／純文字內文與封面圖，無球員連結或打擊率欄，不需修改；未動 `types.ts`。**符合**。
2. **`frontend/src/pages/BoxscorePage.test.tsx`**：新增 3 項 vitest，驗證 Ghost 打者顯示 `Ghost #1`／非連結／打擊率「—」（正式球員維持連結與 `.250`）、Ghost 投手非連結、MVP 下拉選單不含 Ghost。**符合**。
3. **前端全套通過**：`npm run lint`（0 errors）、`npm run build`、`npm test`（28 passed）全數通過。**符合**。


## T11 — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 1
- **審查範圍**：`backend/` 底下所有未 staged／未追蹤的變更：`migrations/versions/20261208_0015_refresh_tokens.py`、`models/auth.py`、`models/__init__.py`、`services/refresh_tokens.py`、`tests/test_refresh_tokens.py`、`tests/test_migrations.py`。

### 執行過的指令與結果

```bash
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_claude
.venv/bin/ruff check app tests                                         # All checks passed!
.venv/bin/pytest -q tests/test_refresh_tokens.py tests/test_migrations.py   # 11 passed, 1 warning
.venv/bin/pytest -q                                                    # 317 passed, 1 warning
git checkout -- '../fixtures/golden/*/scoreboard.png'                  # exit 0（只還原 PNG）
```

### 驗收條件核對

1. **資料庫只存雜湊**：`refresh_tokens.py:62` 用 `secrets.token_urlsafe(48)` 產生 token，`:67` 只寫入 `hash_token()`（SHA-256 十六進位，`:46-47`）。原始 token 只回傳給呼叫端（`IssuedRefreshToken.raw_token`），不會存進資料庫。測試斷言雜湊值不等於原始 token、長度 64，且等於自行計算的 SHA-256。**符合**。
2. **rotate 有效 token**：`:165` 先把舊 token 標上 `rotated_at`，再用同一個 `family_id` 發新 token。測試驗證新舊 token 不同、family 相同、`rotated_at` 等於注入的時間、`revoked_at` 仍為 null；另外驗證 `league_id` 覆寫（給 T12 切換聯盟用）。**符合**。
3. **重複使用偵測**：`:151-163`。已換掉的 token 在 `rotated_at` 之後 10 秒內（含 10 秒）再用，會正常發同 family 的新 token，且不會延長 `rotated_at`；超過 10 秒則撤銷整個 family，並丟出 `reused`。測試釘住 +10 秒成功、+11 秒失敗；失敗後 family 的 3 列 `revoked_at` 都等於失敗時間，連最新的 token 也被拒（`revoked`）。和 SPEC §4.3 的語意一致。**符合**（見細節 1）。
4. **過期、已撤銷、不存在**：`:140-147` 依序回 `not_found`、`revoked`、`expired`。測試涵蓋空字串、不存在、恰好到期（`expires_at <= now`），以及在寬限期內但已撤銷（撤銷優先）。**符合**。
5. **`revoke_family`／`purge_expired`**：撤銷只影響目標 family，同一使用者的其他 family 仍可使用。`purge_expired` 只刪 `expires_at <= now` 的列，可限定單一使用者，測試確認沒有誤刪未過期的列。**符合**。
6. **RLS 與 upgrade／downgrade**：migration 欄位、型別、`UNIQUE token_hash`、兩個索引、`ENABLE ROW LEVEL SECURITY` 都和 SPEC §4.2 一致。downgrade 只 drop 表；檔頭有 How to revert（所有人需重新登入、不損失業務資料、舊版 JWT refresh 程式要一起退回，另附匯出備份指令）。`test_0015_refresh_tokens_upgrade_rls_and_downgrade` 驗證 0014→0015 建表、RLS、索引，0015→0014 刪表；`EXPECTED_TABLES` 已更新。**符合**。
7. **後端全套**：317 passed。沒有改任何端點（端點是 T12 的範圍）。**符合**。

其他確認：時間都從 `now` 參數注入（`_resolve_now`），測試不用 sleep；model 與 migration 的欄位一致，並已加進 `models/__init__.py`。

### 細節（nit）——**T12 必須處理**

1. `backend/app/services/refresh_tokens.py:162-163`：超過寬限期時，`rotate()` 先 `revoke_family()`（只有 `flush`），接著丟出 `RefreshTokenError`。但 `get_db`（`backend/app/db/session.py:14-19`）結束時只 `close()`、不 commit。如果 T12 的 `/auth/refresh` 收到這個例外後直接回 401，**撤銷會被一起 rollback**：偷來的 token family 仍然有效，重複使用偵測就形同虛設。T11 目前還沒有呼叫端，所以不算本任務的 bug，但這是高風險的陷阱。
   **建議**：T12 在 `except RefreshTokenError` 時先 `db.commit()` 再回 401（遇到 `revoked`／`expired` 也一併處理）；或改成由 service 在撤銷時自行 commit。T12 的測試要用**另一個 session**（或 commit 後重新查詢）確認撤銷真的寫進資料庫，不能只在同一個 session 裡看 flush 後的結果。


## T12 — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 0（沒有發現問題）

### 執行過的指令與結果

```bash
# 1. Lint
cd backend && .venv/bin/ruff check app tests
# 結果：All checks passed! (exit 0)

# 2. 移除舊 JWT refresh 查核
grep -rn "create_refresh_token" backend/app
# 結果：無符合項目
grep -rn "decode_token" backend/app backend/tests
# 結果：無任何 expected_type="refresh" 呼叫

# 3. T12 指定測試（獨立 reviewer DB：statscenter_rv_agy）
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_agy && .venv/bin/pytest -q tests/test_auth.py tests/test_invitations.py tests/test_memberships_auth.py
# 結果：58 passed, 1 warning in 18.83s (exit 0)

# 4. 後端全套測試
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_agy && .venv/bin/pytest -q
# 結果：337 passed, 1 warning in 98.75s (exit 0)

# 5. 僅還原重產的 golden PNG
cd backend && git checkout -- '../fixtures/golden/*/scoreboard.png'
# 結果：exit 0
```

### 驗收條件與高風險安全性核對

1. **Cookie 屬性與設定覆寫**：`backend/app/core/security.py:51-69` 與 `core/config.py:17-21` 設 `sc_refresh`（`HttpOnly`、`Path=/api/v1/auth`、`Max-Age=JWT_REFRESH_TTL`、`SameSite=COOKIE_SAMESITE`、`Secure=COOKIE_SECURE`）；`clear_refresh_cookie` 帶相同 `path`／`httponly`／`secure`／`samesite` 確保瀏覽器能正確清除；`backend/.env.example` 已補上說明。`login` 與 `accept_invitation` 回應 body 均無 `refresh_token`。**符合**。
2. **CSRF 防護**：`backend/app/api/auth.py:33-38` `require_csrf_header` 檢查 `X-Requested-With: statscenter`（缺或錯回 403 `forbidden`），已掛在全部 3 支讀 cookie 端點（`/auth/refresh`、`/auth/logout`、`/auth/switch-league`）。**符合**。
3. **CORS credentials 規則**：`core/config.py:42-46` `cors_allow_credentials` 僅在 `CORS_ORIGINS` 不含 `*` 時為 `True`，`main.py:33` 已套用，單元測試覆蓋 `*`／空字串／單一來源／多來源與 `fastapi_app` middleware 設定。**符合**。
4. **Rotation、重複使用偵測與 401 前 commit（T11 細節追蹤）**：
   - `/auth/refresh`（`auth.py:144-158`）：`RefreshTokenError` 與 membership／league／user 停用路徑均在回傳 401＋清 cookie 前執行 `db.commit()`，避免 `get_db()` 關閉 session 時把 family 撤銷 rollback。
   - `/auth/switch-league`（`auth.py:203-211`）：`RefreshTokenError` 同樣先 `db.commit()`；若 cookie 所屬帳號與 Bearer token 的 `principal.id` 不符則 `db.rollback()` 避免誤轉動他人 token。
   - `test_auth.py:327-405` 以獨立 commit 的 `committing_client` 與全新 DB session 實測三種撤銷（重複使用、停用 membership、登出）皆確實寫入資料庫。**符合**。
5. **`/auth/logout` 與 `/auth/switch-league`**：登出冪等（無 cookie／無效 token 皆 204 並清 cookie、撤銷 family）；切換聯盟對無 membership 或停用聯盟回 404（不洩漏聯盟存在）、`super_admin` 回 403、無 cookie 回 401、成功換發綁定目標聯盟的新 cookie。**符合**。
6. **既有測試改寫查核**：僅改寫 `test_auth.py` 3 支與 `test_memberships_auth.py:136` 1 處原本依賴 body `refresh_token` 的斷言，全數屬 T12 規格明定範圍；後端全套 337 passed。**符合**。

> 備註：本任務涉及認證與 cookie（高風險），依 `SPEC.md §4.6` 與 `REVIEW.md` 僅在本機驗證，正式環境需待 Kris 決定跨站 cookie 方案與設定環境變數後才可部署。


## T17 — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 2
- **審查範圍**：`backend/` 底下未 staged／未追蹤的變更：`migrations/versions/20261208_0016_transfer_constraints.py`、`models/roster.py`、`services/leaderboard.py`、`services/player_stats.py`、`tests/test_constraints.py`、`tests/test_migrations.py`、`tests/test_midseason_team_split.py`。

### 執行過的指令與結果

```bash
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_claude
.venv/bin/ruff check app tests     # All checks passed!
.venv/bin/pytest -q tests/test_midseason_team_split.py tests/test_constraints.py tests/test_migrations.py tests/test_leaderboards.py tests/test_player_stats.py
                                   # 44 passed, 1 warning
.venv/bin/pytest -q                # 337 passed, 1 warning
git checkout -- '../fixtures/golden/*/scoreboard.png'   # exit 0（只還原 PNG）
```

### 驗收條件核對

1. **季中轉隊可定稿，0015 下會失敗**：`test_midseason_team_split.py` 用 ORM 造出「A 隊 inactive 名單＋B 隊 active 名單、兩場都有打擊與投球」的情境，走真實的 `/finalize`（會 refresh MV），兩場都回 200 且 `needs_confirmation=False`。`test_0016_mv_refresh_fails_on_0015_succeeds_on_0016_and_blocks_downgrade`（`tests/test_migrations.py:222`）在 0015 schema 下證實 `REFRESH MATERIALIZED VIEW` 會因舊唯一索引丟出 `IntegrityError`，升到 0016 後成功且該球員有 2 列。**已確認，符合**。
2. **排行榜兩列、`team_id` 篩選、名次**：打擊與投球排行榜都各有兩列（A 隊 H=3／AVG .750、B 隊 H=1／AVG .250；投球 A 隊 ERA 1.40、B 隊 7.00）；`team_id` 篩選只回對應那一列；名次和另一名球員交錯排列也正確（1／2／3），我逐項驗算過。規定打席／局數是以每列自己的 `team_id` 計算球隊場次（`leaderboard.py:110-111`、`:134-135`），符合 Q8。`_fetch_rows` 加了固定排序（`leaderboard.py:71`），讓同分時順序穩定。**符合**（見細節 2）。
3. **球員頁 `per_season` 加總成一列**：`player_stats.py` 的 `_merge_season_rows` 依 `season_id` 合併，加總欄位清單和 MV 的全部數值欄位**完全一致**（對照 `models/materialized_views.py`：打擊 16 欄、投球 18 欄，沒有漏），合併後才呼叫 `_add_batting_rates`／`_add_pitching_rates`。測試驗證 AB 8、H 4、AVG .500、SLG 1.000、OPS 1.500、ERA 3.00、WHIP 1.00、OPPAVG .500，我逐項驗算正確。多隊時 `team_id` 設為 `None`；回應 schema 的 `batting`／`pitching` 是 `dict`，不會因此出錯。生涯成績（`build_career_stats`）直接查基礎表，不受影響。MV 的其他使用者只有排行榜。**符合**。
4. **兩個部分唯一索引**：migration 與 model（`models/roster.py`）定義一致。`test_constraints.py` 驗證同聯盟同帳號連到第二名球員會被拒絕、同賽季同球員第二筆 active 名單會被拒絕，並涵蓋允許的情況（`user_id` 為 null 可多筆、同帳號在其他聯盟可連結、inactive＋active 可並存）。**符合**。
5. **既有重複資料時 upgrade 中止且資料不變**：兩個測試分別在 0015 塞入「同聯盟同帳號兩名球員」與「同賽季同球員兩筆 active 名單」，升級時丟出含重複明細的 `RuntimeError`，`alembic_version` 仍停在 0015，資料筆數不變。檢查發生在任何 DDL 之前（`0016:47-80`）。**符合**。
6. **後端全套**：337 passed。**符合**。

**downgrade**：有季中多列時拒絕並印出明細（測試確認版本仍停在 0016）；沒有多列時，`test_migrations.py:35` 降到 base 與 `test_constraints.py` 降到 0012 都會經過 0016 的 downgrade，成功路徑也有涵蓋。檔頭 How to revert 寫明需由 Kris 先決定那些球員名單怎麼處理，符合 SPEC §5.2。

### 細節（nit）

1. `backend/app/migrations/versions/20261208_0016_transfer_constraints.py:111-122`：downgrade 的檢查讀的是 **MV 目前的內容**，不是基礎表。如果 MV 沒有及時 refresh（例如有季中轉隊的比賽剛被重開、還沒重新定稿），檢查會通過、成功降版，但下次定稿 refresh 時才因舊唯一索引失敗，導致無法定稿。機率低，但建議檢查前先 `REFRESH MATERIALIZED VIEW`，或直接對 `season_rosters JOIN game_lineups／pitching_lines` 做同樣的 `GROUP BY player_id, season_id HAVING count(DISTINCT team_id) > 1`。
2. `backend/tests/test_midseason_team_split.py:134`：排行榜測試都用 `qualified=false`，沒有驗證「兩列各自以所屬球隊場次判定是否達規定打席／局數」（Q8）。程式邏輯本身正確（`leaderboard.py:110-111`），補一個斷言（例如 A 隊那列 `qualified=True`、B 隊那列 `False`）可以防止日後退化。


## T14 — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 1

### 執行過的指令與結果

```bash
# 1. 殘留 refresh_token 查核
grep -rn "sc_refresh_token\|refresh_token" frontend/src
# 結果：正式碼僅剩 frontend/src/api/client.ts:47（刪除舊 key），其餘皆為 client.test.ts 測試斷言

# 2. 前端 Lint
cd frontend && npm run lint
# 結果：0 errors, 8 warnings（皆為既有 react-refresh 警告）(exit 0)

# 3. 前端型別檢查與建置
cd frontend && npm run build
# 結果：tsc -b && vite build 成功，✓ built in 885ms (exit 0)

# 4. 前端全套測試
cd frontend && npm test
# 結果：Test Files 5 passed (5), Tests 41 passed (41) (exit 0)
```

### 驗收條件核對

1. **Cookie 版登入／Refresh／登出／接受邀請（`frontend/src/api/client.ts`、`auth/AuthContext.tsx`、`components/AppLayout.tsx`）**：
   - 啟動時執行 `localStorage.removeItem("sc_refresh_token")`（`client.ts:47`），不再讀寫 refresh token，維持僅存 `sc_access_token`。
   - `login`、`acceptInvitation`、`refreshAccessToken`、`logout` 均帶 `credentials: "include"`；`refreshAccessToken` 與 `logout` 帶 `X-Requested-With: statscenter` 且不帶 body refresh token。
   - `refreshAccessToken` 保留單飛（single-flight）`refreshPromise`；失敗時呼叫 `notifyAuthExpired()` 清 token 並通知 `AuthContext` 登出；`isCredentialCheck` 正確豁免 `/auth/login` 與 `/invitations/:token/accept` 的 401，不會誤觸發 refresh。
   - `logout()` 在 `finally` 中清除本機 token 並送 `CLEAR_API_CACHE`，即使 `/auth/logout` 網路失敗本機狀態仍被清掉；`AppLayout.tsx:43-46` 改為 `await logout()` 後導回 `/login`。**符合**。
2. **Service Worker 快取清除（`frontend/public/sw.js`、`src/pwa/registerServiceWorker.ts`）**：
   - `CACHE_VERSION` 由 `"sc-v1"` 升至 `"sc-v2"`；`message` 監聽器收到 `CLEAR_API_CACHE` 呼叫 `event.waitUntil(caches.delete(RUNTIME_CACHE))`；原有 `SKIP_WAITING` 行為不變。
   - `login`、`logout`、`acceptInvitation` 皆呼叫 `clearServiceWorkerApiCache()`。**符合**。
3. **新增 vitest（`frontend/src/api/client.test.ts`）**：13 項測試涵蓋啟動刪舊 key、login／acceptInvitation 不存 refresh token 且帶 `credentials: "include"`、401 refresh（cookie + CSRF、無 body）、三個併發 401 共用單次 refresh、refresh 失敗觸發 `onAuthExpired`、邀請 401 不誤觸發 refresh、logout 正常與 API 失敗清本機狀態、SW `CLEAR_API_CACHE`／`SKIP_WAITING` 與 `sc-v2`。**符合**。
4. **前端全套通過**：lint（0 errors）、build、41 tests 全過。**符合**。
5. **手動驗證**：本輪審查未另起本機前後端走瀏覽器手動步驟，請確認 coder 回報已附本機手動驗證（HttpOnly cookie、刪／改 `sc_access_token` 自動 refresh、登出後上一頁無資料）結果。

### 細節（nit，不影響 PASS）

1. **`frontend/src/components/AppLayout.tsx:43-46`**：`handleLogout` 登出時已清 token 與 SW 快取，但未呼叫 `queryClient.clear()`；若同一分頁登出後立刻改登入另一帳號，React Query 記憶體快取可能在重新抓取前短暫殘留前一帳號資料（T15 切換聯盟會做 `queryClient.clear()`，建議順手或於 T15 一併補上登出／`onAuthExpired` 清 React Query 快取）。

> 備註：本任務涉及登入流程（高風險），依 `SPEC.md §4.6` 與 `REVIEW.md` 僅在本機驗證，正式環境需待 Kris 決定跨站 cookie 方案後方可上線。


## T13 — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 2
- **審查範圍**：`backend/` 底下未 staged／未追蹤的變更：`.env.example`、`app/api/auth.py`、`app/api/invitations.py`、`app/core/config.py`、`tests/conftest.py`、新檔 `app/services/rate_limit.py`、`tests/test_rate_limit.py`。

### 執行過的指令與結果

```bash
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_claude
.venv/bin/ruff check app tests     # All checks passed!
.venv/bin/pytest -q tests/test_rate_limit.py tests/test_auth.py tests/test_invitations.py   # 49 passed, 1 warning
.venv/bin/pytest -q                # 342 passed, 1 warning
git checkout -- '../fixtures/golden/*/scoreboard.png'   # exit 0（只還原 PNG）
```

### 驗收條件核對

1. **10 次失敗後第 11 次（即使密碼正確）回 429**：`auth.py` 的 login 在查帳號、驗密碼**之前**先 `check_blocked`，被鎖就直接回 `rate_limited_response`（`rate_limit.py:114-122`：429、`code="rate_limited"`、`Retry-After`）。查無帳號、帳號停用、密碼錯都會 `record_failure`，所以回應不會透露帳號是否存在。測試驗證第 11 次用正確密碼仍是 429，且 `Retry-After` 在 1–900 之間。**符合**。
2. **注入時間、15 分鐘後解鎖**：`login_limiter.clock` 可替換，測試用 `_FakeClock`，沒有 `sleep`。+899 秒仍鎖、+900 秒可登入，邊界正確（`_prune` 用 `<= cutoff`）。**符合**。
3. **9 次失敗後成功 → 計數歸零**：`record_success` 刪除該 Email 的計數。測試確認之後再失敗 9 次仍是 401，第 10 次失敗後才鎖。**符合**。
4. **大小寫視為同一個、A 鎖不影響 B**：`_normalize_email` 做 `strip().lower()`；`users.email` 是 CITEXT，所以實際查帳號也不分大小寫，兩者一致。測試混用三種大小寫累計到 10 次後被鎖，bob 不受影響。**符合**。
5. **接受邀請的既有帳號分支**：`invitations.py` 只在「Email 已存在」分支做同樣的檢查、記錄失敗、成功清除，和 login 共用同一個計數器。測試以 login 6 次＋accept 4 次累計到 10 次，下一次 accept 即使密碼正確也是 429，15 分鐘後才可接受邀請。新帳號分支不受限速影響，符合 SPEC §4.5 的套用範圍。**符合**。
6. **`RATE_LIMIT_TRUST_XFF`**：預設 False 時，`extract_client_ip` 回 None，IP 計數完全不啟用；測試用 55 個不同 Email 失敗都沒有 429。設為 True 時，同一個 XFF IP 失敗 50 次後第 51 次回 429，換一個 IP 不受影響。**符合**（見細節 1）。
7. **後端全套不互相干擾**：`conftest.py` 加了 autouse fixture，在每個測試前後 `login_limiter.reset()`（也會還原 clock）。全套 342 passed，原有登入相關測試沒有被誤鎖。**符合**。

設定值：`config.py` 新增 4 個設定，預設值和 SPEC／Q9 一致，`.env.example` 也同步。沒有加新套件、沒有建表。

### 細節（nit）

1. `backend/app/services/rate_limit.py:106-110`：`extract_client_ip` 取 `X-Forwarded-For` 的**最左邊**一段。這一段是用戶端自己可以偽造的：攻擊者每次換一個值就能繞過 IP 限速，也可以填別人的 IP 讓對方被鎖。Render 這類代理通常把真實 IP **附加在最右邊**。目前預設關閉、SPEC 也寫明要實測後才啟用，所以不影響本次 PASS；但啟用前應改為取「最右邊（或倒數第 N 個受信任代理之前）」的那一段，並把這點寫進 `.env.example` 的說明。
2. `backend/app/services/rate_limit.py:84`：每個失敗過的 Email 都會留一個 key，只有之後再被同一個 Email 查到時才會清掉。如果有人用大量隨機 Email 嘗試登入，`_email_failures` 會一直變大，直到服務重啟。Demo 階段可以接受（SPEC 已列為記憶體計數的已知限制），之後可以在 `record_failure` 時順手清掉已過期的 key，或設定上限。

### 備註（不計入發現）

- SPEC §4.5 寫明用「滑動視窗」，實作也是如此：鎖定會在**第一次失敗**滿 15 分鐘時解除。如果 10 次失敗分散在 15 分鐘內（例如第 0 分鐘 1 次、第 14 分鐘 9 次），實際只會鎖約 1 分鐘，而不是 Q9 字面上的「鎖 15 分鐘」。這符合 SPEC 的寫法，只是提醒 Kris 兩處描述的語意稍有差異；如果要「觸發後固定鎖 15 分鐘」，需要另外記錄鎖定開始的時間。


## T15 — 審查 1

- **結果**：FAIL
- **摘要**：發現：嚴重 0、重要 2、細節 0

### 執行過的指令與結果

```bash
# 1. 前端 Lint
cd frontend && npm run lint
# 結果：0 errors, 8 warnings（皆為既有 react-refresh 警告）(exit 0)

# 2. 前端型別檢查與建置
cd frontend && npm run build
# 結果：tsc -b && vite build 成功，✓ built in 906ms (exit 0)

# 3. 前端全套測試
cd frontend && npm test
# 結果：Test Files 6 passed (6), Tests 45 passed (45) (exit 0)
```

### 驗收條件與指定檢查項目評估

- **`frontend/src/api/client.ts`、`types.ts`、`lib/roles.ts`**：`switchLeague()` 正確呼叫 `POST /auth/switch-league`（帶 `credentials: "include"` 與 `X-Requested-With: statscenter`）、存新 `access_token` 並呼叫 `clearServiceWorkerApiCache()`。**符合**。
- **檢查 (a) 切換後頁首聯盟名稱是否立刻更新**：**有實質 Bug（見必修 1）**。
- **檢查 (b) 切到非 admin 聯盟後管理按鈕是否隱藏**：**受必修 1 影響，頁首與已掛載頁面的 `useMe()` 不會立刻更新**；另見文末備註（既有頁面本來就未以 `role === "admin"` 隱藏的按鈕）。
- **檢查 (c) 切換失敗錯誤訊息是否可見**：**有實質 Bug（見必修 2）**——不是「重開選單才看得到」，而是選單關閉即卸載元件，連重開選單都看不到。

### 必修項目（Must-fix）

1. **[重要] `frontend/src/components/LeagueSwitcher.tsx:38-39`（連帶 `frontend/src/components/AppLayout.tsx:36,53-62,106-111`）— 僅呼叫 `queryClient.clear()` 不會觸發已掛載元件重抓，頁首聯盟名稱／角色與已在 `/games` 的賽程列表會卡在舊聯盟**
   - **怎麼會發生**：在 TanStack Query v5 中，`queryClient.clear()`（`@tanstack/query-core` `queryCache.clear()` → `remove(query)`）只會把 cache 內的 `Query` 呼叫 `destroy()` 並從 map 移除，**不會通知既有的 `QueryObserver`、不會重置 observer 手上的 `#currentResult`，也不會觸發 refetch**。由於 `AppLayout` 跨路由不會卸載（且使用者登入後就在 `/games`，從 `/games` 切換聯盟時 `GamesListPage` 也不會卸載），`AppLayout` 的 `useMe()` 與 `/games` 的 `["games"]` 都會繼續顯示舊聯盟的名稱、角色（「管理員」）、舊選單「（目前）」標記與舊比賽清單，直到手動重新整理頁面。
   - **建議怎麼改**：在 `queryClient.clear()` 後必須強制已掛載的外殼與頁面以空快取重新掛載並重抓——最乾淨的做法是在 `AuthContext`（或 `AppLayout` 外層）維護一個 `leagueEpoch` 計數器，切換聯盟完成 `queryClient.clear()` 後呼叫 `bumpLeagueEpoch()`，把 `key={leagueEpoch}` 掛在 `<AppLayout />`（或 `<RequireAuth>` 內的 `<AppLayout />`），讓 `useMe()` 與當前路由（含已在 `/games` 時）全部重新掛載、立刻向新聯盟抓取資料，同時仍完整保留規格要求的 `queryClient.clear()` 呼叫。並補測試：在已掛載 `AppLayout`＋`/games` 的情境下切換聯盟，驗證頁首聯盟名稱、角色標示與 `/games` 內容都立即更新為目標聯盟。

2. **[重要] `frontend/src/components/LeagueSwitcher.tsx:62,75-79` — 切換失敗的錯誤訊息完全不會顯示（Radix 選單點選即關閉並卸載 `LeagueSwitcher`）**
   - **怎麼會發生**：`DropdownMenuContent`（`frontend/src/components/ui/dropdown-menu.tsx:34-52`）未設 `forceMount`，點選 `DropdownMenuRadioItem` 時 `onSelect` 未呼叫 `e.preventDefault()`，Radix 會立刻關閉選單並卸載 `LeagueSwitcher`。當 `switchLeague(leagueId)` 非同步失敗時，`setFailed(true)` 打在已卸載元件上導致 state 直接遺失——使用者當下看不到錯誤，重新打開選單也會掛載全新的 `LeagueSwitcher`（`failed === false`），永遠看不到「切換失敗，請重試」。
   - **建議怎麼改**：改用全站已掛載的 `sonner`（`frontend/src/main.tsx:23` 已有 `<Toaster />`）在 `catch` 呼叫 `toast.error("切換失敗，請重試")`；或者在 `onSelect={(e) => { e.preventDefault(); void handleSelect(m.league_id); }}` 阻止選單關閉、並由受控 `open` state 在成功時關閉選單、失敗時原地顯示錯誤。並於 `LeagueSwitcher.test.tsx` 補測 `switchLeague` 失敗時錯誤訊息實際出現在畫面上。

### 備註（關於 T15 驗收條件 #3「切到 B 後看不到管理按鈕」）

- `BoxscorePage`、`TeamRosterPage`、`StandingsPage`、`ReportPage`、`MediaWall` 均已透過 `useMe().data?.role === "admin"` 控制管理操作，修好必修 1 後切到 `user` 聯盟就會同步隱藏。
- 不過既有頁面中，`GamesListPage.tsx:28-30`（「+ 新增比賽」與「計分」連結）、`TeamsPage.tsx:46-53`（「新增球隊」表單）與 `AppLayout.tsx:78`（「賽程管理」導覽連結）在 T15 前就未依 `role === "admin"` 隱藏（`GamesListPage.tsx`／`TeamsPage.tsx` 也不在 T15 會動到的檔案清單內）。提醒 lead／coder 確認是否一併補上或留待 T16 統一收斂，以免手動驗收 T15 #3 時發現 `user` 角色仍看得到這三處管理入口。


## T18 — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 1（另有 1 項**規格層面的風險**需 Kris／planner 決定，見下方，不計入本任務的 FAIL 判定）
- **審查範圍**：`backend/app/api/players.py`（轉隊端點放在這裡）、`schemas/player.py`、`services/roster_snapshot.py`、`tests/test_golden_dataset.py`、新檔 `tests/test_player_transfer.py`、`fixtures/golden/09_player_transfer_preserves_past_totals/`、`fixtures/golden/manifest.json` 的未 staged 差異。

### 執行過的指令與結果

```bash
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_claude
.venv/bin/ruff check app tests     # All checks passed!
.venv/bin/pytest -q tests/test_player_transfer.py tests/test_golden_dataset.py tests/test_tenant_isolation.py tests/test_score_entry.py
                                   # 38 passed, 1 warning
.venv/bin/pytest -q                # 347 passed, 1 warning
git checkout -- '../fixtures/golden/*/scoreboard.png'   # exit 0（只還原 PNG）
```

### 驗收條件核對

1. **§5.3 每一列**：`test_transfer_validation_matrix_all_error_cases` 涵蓋球員不存在／屬於其他聯盟（404×2）、目標球隊不存在／屬於其他聯盟（404×2）、轉到原隊（422）、目標球隊停用與球員非 active（422×2）、背號衝突（409，訊息含 `number`）。成功路徑（200）在另一個測試。各情況集中在同一個測試函式，但每一列都有獨立斷言。**符合**。
2. **轉到其他聯盟的球隊 → 404，球員資料不變**：目標球隊以 `Team.league_id == league_id` 過濾，測試確認 `team_id`／`number` 沒變。**符合**。
3. **power／user／super_admin → 403**：`_require_admin` 加上 `get_current_league_id`，兩者都會擋掉；測試三種角色都是 403。也被 T10 的動態防寫測試涵蓋。**符合**。
4. **成功後的資料**：同一個交易內更新 `team_id`／`number`、把**目前賽季**原本 active 的名單列改成 inactive（其他賽季不動）、寫一筆 `AuditLog`。測試驗證 before／after／actor 正確，過去賽季的名單列仍是 active。commit 失敗（背號被搶先使用）會 rollback 並回 409。**符合**。
5. **轉隊前已定稿的比賽**：G1 的 Boxscore 仍顯示原球隊、H=3；該賽季排行榜在原球隊那一列 H=3。**符合**。
6. **轉隊後在新隊出賽定稿**：成功；該賽季有兩筆名單列（原隊 inactive、新隊 active）。T17 的部分唯一索引確保同聯盟同賽季同一球員最多只有一筆 active 名單；跨聯盟是各自獨立的 `players` 列，不受影響。**符合**。
7. **同季轉回原隊**：`get_or_create_season_roster` 遇到 inactive 列時改回 active，並更新背號與守位。測試確認仍然只有 2 筆、原本的 `id` 被重新啟用、新隊那筆變 inactive。**符合**。
8. **重開舊比賽、用原背號重存打序**：`resolve_roster_by_number` 找不到目前 active 的同背號球員時，退而找 `(season, team, number)` 的既有名單列。測試確認回 200，而且 `roster_id` 等於原本的名單列。**符合**。
9. **Golden 09**：改用轉隊 API，另外新增同季轉隊的情境（2026 排行榜兩列、球員頁合併成一列 AB 6／H 3／AVG .500）。fixture 描述、測試檔開頭的說明、manifest 都已移除「no transfer endpoint」的舊文字。**符合**。
10. **後端全套**：347 passed。**符合**。

### 規格層面的風險（需 Kris／planner 決定，不計入本任務的 FAIL 判定）

`backend/app/services/roster_snapshot.py:75-85`（呼叫端：`backend/app/api/games.py:295`、`:576`）：這個退而求其次的查找**照 SPEC §5.4 字面實作**，但它不只用在「重開轉隊前的舊比賽」，**所有比賽**的打序與投手儲存都會走這條路。

- **怎麼發生**：X 球員（#15）從 A 隊轉到 B 隊之後，A 隊在**新的比賽**裡如果有人填了 #15（打錯，或新來的球員還沒建檔），以前會回 422「找不到這個背號的 active 球員」，讓記錄員發現問題；現在會**默默對應到 X 在 A 隊的 inactive 名單列**。結果是 X 在轉走之後還被記上 A 隊的成績，進入排行榜與球員頁。這屬於 REVIEW.md 的「成績算錯」。
- **建議**（任選一種，要先改 SPEC）：
  - (a) 只有這場比賽**原本**就已經有這筆 `roster_id`（也就是重存既有打序）時，才允許使用 inactive 的名單列。
  - (b) 只在比賽狀態是 `reopened` 時才允許退而查找。
  - (c) 比賽日期晚於轉隊時間（可從 audit log 取得）就不允許。
- 程式完全照規格寫，所以 coder 這次不需要修。請 Kris 決定是否修改 SPEC，再另開任務處理。

### 細節（nit）

1. `backend/app/services/roster_snapshot.py:84`：如果同一隊同一賽季有兩名已轉走的球員曾經穿過同一個背號，退而查找會用 `order_by(id desc).first()` 挑最新的那一筆，其他人重存舊比賽時可能對應到錯的人。函式註解只寫了「新球員沿用背號」這種已知限制，建議把這個情況也寫進去；如果採用上面的建議 (a)，這個問題也會一起解決。

### 備註（不在 T18 範圍）

- 轉隊不會更動 `teams.captain_user_id`。如果被轉走的球員剛好是原隊隊長（power 帳號），轉隊後他仍然可以管理原隊。SPEC §5.3 沒有提到這種情況，請 Kris 決定是否要在轉隊時處理（例如回 409 要求先換隊長，或自動解除隊長身分）。


## T20 — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 0（沒有發現問題）
- **審查範圍**：新檔 `backend/app/migrations/versions/20261208_0017_league_public_enabled.py`，以及 `models/tenancy.py`、`schemas/league.py`、`api/admin_leagues.py`、`tests/test_admin_leagues.py`、`tests/test_migrations.py` 的未 staged 差異。`games.py`、`roster_snapshot.py`、`test_player_transfer.py`（T18b）與 `frontend/` 不在範圍內。

### 執行過的指令與結果

```bash
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_claude
.venv/bin/ruff check app tests                                  # All checks passed!
.venv/bin/pytest -q tests/test_admin_leagues.py tests/test_migrations.py   # 27 passed, 1 warning
.venv/bin/pytest -q                                             # 355 passed, 1 warning
git checkout -- '../fixtures/golden/*/scoreboard.png'           # exit 0（只還原 PNG）
```

### 驗收條件核對

1. **既有聯盟與新聯盟預設 false**：migration 加上 `public_enabled BOOLEAN NOT NULL DEFAULT false`（`0017:32-35`），既有資料列由 server default 填入，不需要另外回填。model 也有相同的 `server_default`。`test_0017_league_public_enabled_defaults_false_and_downgrades_cleanly` 在 0016 先建一個聯盟，升級後確認該欄 `NOT NULL` 且值為 false；API 新建的聯盟回傳 `public_enabled=False`。**符合**。
2. **只有 super_admin 能開關**：`PATCH /admin/leagues/{id}` 原本就用 `_require_super_admin`（`admin_leagues.py:66`），沒有新增任何其他寫入入口；`LeagueCreate` 沒有這個欄位，所以只能透過 PATCH 改。測試驗證聯盟 admin 呼叫是 403，super_admin 可以開啟再關閉；傳 `null` 會明確回 422，不會寫入 NULL 而變成 500。**符合**。
3. **`LeagueOut` 含 `public_enabled`**：`schemas/league.py` 已加入；PATCH 回應與 `GET /admin/leagues` 列表都會帶這個欄位。`LeagueOut` 只在 `admin_leagues.py` 使用，沒有其他地方因為新的必填欄位而壞掉。**符合**。
4. **upgrade／downgrade 與全套**：downgrade 只 drop 這一欄，測試確認欄位消失、聯盟資料還在。檔頭有 How to revert（公開頁會變成 404、不損失其他資料，並附匯出已開啟聯盟清單的指令）。後端全套 355 passed。**符合**。

> 備註：本任務含 schema migration，依 REVIEW.md 在正式 DB 執行前需經 Kris 確認。這個欄位是可逆的加欄位操作，預設關閉，升級本身不會讓任何聯盟變成公開。


## T18b — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 0（沒有發現問題）

### 執行過的指令與結果

```bash
# 1. Lint
cd backend && .venv/bin/ruff check app tests
# 結果：All checks passed! (exit 0)

# 2. T18b 指定測試（獨立 reviewer DB：statscenter_rv_agy）
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_agy && .venv/bin/pytest -q tests/test_player_transfer.py tests/test_score_entry.py
# 結果：21 passed, 1 warning in 11.96s (exit 0)

# 3. 後端全套測試（含 Golden 09 與 test_ghost_entry.py）
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_agy && .venv/bin/pytest -q
# 結果：355 passed, 1 warning in 123.11s (exit 0)

# 4. 僅還原重產的 golden PNG
cd backend && git checkout -- '../fixtures/golden/*/scoreboard.png'
# 結果：exit 0
```

### 驗收條件核對

1. **`backend/app/services/roster_snapshot.py`**：
   - 新增 `game_team_roster_ids(db, game_id=..., team_id=...)` 取同場同隊 `game_lineups` 與 `pitching_lines` 的非 NULL `roster_id` 聯集（自然排除 Ghost）。
   - `resolve_roster_by_number` 新增必填關鍵字參數 `existing_roster_ids: Collection[int]`（避免呼叫端漏傳），先查該隊 active 球員（不變），查無時僅在 `existing_roster_ids` 非空且 `SeasonRoster.id.in_(list(existing_roster_ids))` 下回傳歷史快照；函式註解完整更新並保留「新 active 球員沿用背號優先」的已知限制；未動 `get_or_create_season_roster`。**符合**。
2. **`backend/app/api/games.py`**：`grep` 確認全 repo 只有 `put_lineup`（`:278, :297`）與 `put_pitching_lines`（`:564, :581`）兩處呼叫 `resolve_roster_by_number`，兩處均在 `delete()` **之前**呼叫 `game_team_roster_ids` 再傳入。**符合**。
3. **`backend/tests/test_player_transfer.py`**：完整新增 6 項測試覆蓋驗收條件 1–7（新比賽打序／投手列拒收舊背號 422 且無寫入、重開有出賽舊比賽重存打序與投手列維持原 `roster_id`、重開未出賽舊比賽拒收 422、只在打序出賽重開存投手列成功、新 active 球員沿用背號優先），既有測試皆未刪減放寬。**符合**。
4. **測試中 `db_session.rollback()` 合理性判斷（`:405`、`:433`）**：**合理有效，非掩蓋問題**。`conftest.py:64` 的 `db_session` 採 `join_transaction_mode="create_savepoint"`，且 `client` fixture 共用同一個 `db_session`、請求結束時不會像正式環境 `get_db()` 一樣執行 `close()`（自動 rollback 未 commit 寫入）。當 `put_lineup` 第 1 列（#7）已 `db.add`、第 2 列（#15）丟出 422 而未 `db.commit()` 時，若測試不先 `db_session.rollback()`，SQLAlchemy `autoflush` 會把未 commit 的 #7 flush 出來造成誤判；而若端點真的錯誤提前 `commit()` 了，savepoint 早已提交進外層交易，`db_session.rollback()` 不會將其抹掉，斷言依然會抓到 bug。因此此處 `rollback()` 正確模擬了正式環境 `get_db().close()` 的交易語意。
5. **範圍與回歸**：未動 migration 與前端；Golden 09 與後端全套 355 passed。**符合**。


## T15 — 審查 2

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 0（沒有發現問題）

### 執行過的指令與結果

```bash
# 1. 前端 Lint
cd frontend && npm run lint
# 結果：0 errors, 8 warnings（皆為既有 react-refresh 警告）(exit 0)

# 2. 前端型別檢查與建置
cd frontend && npm run build
# 結果：tsc -b && vite build 成功，✓ built in 854ms (exit 0)

# 3. 前端全套測試
cd frontend && npm test
# 結果：Test Files 7 passed (7), Tests 47 passed (47) (exit 0)
```

### 複查結果

1. **必修 1（已修正）**：`frontend/src/components/AppLayout.tsx:38-43` 以 `leagueEpoch` 作為 `AppShell` 的 React `key`，`LeagueSwitcher.tsx:44-46` 在 `queryClient.clear()` 後呼叫 `onSwitched()` 強制重掛載外殼與 `<Outlet />` 再 `navigate("/games")`。新增 `frontend/src/components/AppLayout.test.tsx` 實測「已在 `/games` 時切換聯盟」，頁首聯盟名（甲聯盟 → 乙聯盟）、角色標示（管理員 → 一般使用者）、選單「（目前）」標記與賽程列表（`A-001` → `B-001`）均即時更新。
2. **必修 2（已修正）**：`frontend/src/components/LeagueSwitcher.tsx:37-42` 移除會隨 Radix 選單關閉遺失的 local error state，改以 `sonner` 的 `toast.error("切換聯盟失敗，請重試")` 顯示錯誤；`LeagueSwitcher.test.tsx:136-157` 驗證選單關閉卸載後錯誤 toast 仍可見，且原 token、快取與路由皆未遭改動。
3. 前端全套 7 檔 47 passed，T15 全部驗收條件通過。


## T16 — 審查 1

- **結果**：FAIL
- **摘要**：發現：嚴重 0、重要 1、細節 0

### 執行過的指令與結果

```bash
# 1. 前端 Lint
cd frontend && npm run lint
# 結果：0 errors, 8 warnings（皆為既有 react-refresh 警告）(exit 0)

# 2. 前端型別檢查與建置
cd frontend && npm run build
# 結果：tsc -b && vite build 成功，✓ built in 865ms (exit 0)

# 3. 前端全套測試
cd frontend && npm test
# 結果：Test Files 9 passed (9), Tests 65 passed (65) (exit 0)
```

### 驗收條件核對

1. **API client 檢視模式參數注入（`frontend/src/api/client.ts:148-178`、`auth/viewLeague.ts`、`auth/viewLeague.test.ts`）**：GET（含既有查詢參數與檔案下載 `downloadFile`）自動帶上 `league_id=<所選>`；POST／PUT／PATCH／DELETE 不帶；非 `super_admin`（`admin`/`power`/`user`）即使 `sessionStorage` 有值也不帶；開始／切換／結束檢視均清 `queryClient` 與 SW API 快取。**符合**。
2. **檢視模式外殼與路由保護（`AppLayout.tsx`、`RequireRole.tsx`、`App.tsx`、`LeaguesPage.tsx`、`ViewMode.test.tsx`）**：`/admin/leagues` 有「查看」按鈕、頁首有「查看聯盟」下拉選單、檢視模式顯示「唯讀檢視：〈聯盟名稱〉」橫幅與「結束檢視」按鈕（點選回 `/admin/leagues`）、以 `key={`${leagueEpoch}:${viewLeague?.id ?? ""}`}` 重掛載外殼即時更新資料；`super_admin` 進 `/games/new`、`/games/:id/score-entry`、`/schedule`、`/my-team` 皆導回 `/games`。**符合**。
3. **角色管理入口隱藏（lead 併入範圍）**：`GamesListPage.tsx`（「+ 新增比賽」、「計分」）、`TeamsPage.tsx`（「新增球隊」）、`AppLayout.tsx`（「賽程管理」）均改為僅 `role === "admin"` 可見，並於 `ViewMode.test.tsx:145-173` 覆蓋 `user`／`power`／`admin` 三角色。**符合**。
4. **檢視模式不得出現任何寫入控制項**：已逐頁查核全部 9 頁，唯獨 `BoxscorePage` 內嵌的 `MediaWall` 仍對 `super_admin` 顯示上傳／新增控制項（見下必修 1）。

### 必修項目（Must-fix）

1. **[重要] `frontend/src/components/MediaWall.tsx:134,150-183` — `super_admin` 唯讀檢視 Boxscore 時仍看得到媒體牆的「上傳照片」與「新增」影片／連結表單**
   - **怎麼會發生**：`BoxscorePage.tsx:110` 內嵌 `<MediaWall gameId={boxscore.game.id} />`，而 `MediaWall.tsx:150-183` 的「上傳照片」`<Input type="file">` 與影片／連結「新增」表單沒有判斷角色（原設計開放給所有聯盟成員），導致 `super_admin` 進入 Boxscore 唯讀檢視時仍看得到上傳與新增按鈕，直接違反 SPEC §3.7「檢視模式下不得出現任何寫入控制項（新增比賽、成績輸入、匯入、邀請、上傳、編輯戰報等）」與 T16 驗收條件 #4；同檔 `:134` 的「刪除」按鈕亦未排除 `super_admin`。
   - **建議怎麼改**：在 `MediaWall.tsx` 加上 `const isSuperAdmin = meQuery.data?.role === "super_admin";`，將 `:150-183` 的上傳照片與新增連結表單包在 `{!isSuperAdmin && (...)}` 內（`:134` 的刪除條件也改為 `!isSuperAdmin && (isAdmin || m.uploader_id === myUserId)`），並在 `ViewMode.test.tsx` 補測 `super_admin` 檢視 `MediaWall`（或 `BoxscorePage`）時看不到「上傳照片」與「新增」按鈕。


## T21 — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 1（另有 1 項**規格疑慮**需 Kris 決定，不計入）
- **審查範圍**：新檔 `backend/app/api/public.py`、`backend/app/schemas/public.py`、`backend/tests/test_public_api.py`，以及 `backend/app/main.py` 掛載 router 的差異。`api/exports.py`（T30）與 `frontend/` 不在範圍內。

### 執行過的指令與結果

```bash
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_claude
.venv/bin/ruff check app tests     # All checks passed!
.venv/bin/pytest -q tests/test_public_api.py   # 7 passed, 1 warning
.venv/bin/pytest -q                # 362 passed, 1 warning
git checkout -- '../fixtures/golden/*/scoreboard.png'   # exit 0（只還原 PNG）
```

### 驗收條件核對

1. **6 支端點不帶 token 回 200**：router 沒有任何 Principal 相依，測試完全不帶 Authorization。**符合**。
2. **未開啟／不存在／inactive 回相同的 404**：`_get_public_league_or_404`（`public.py:52-64`）用同一個查詢條件（slug＋active＋public_enabled），找不到就丟同一個 `ApiError`。測試對 6 支端點逐一比對三種情況的狀態碼與 body 完全相同。**符合**。
3. **白名單**：所有回應都經過專屬 schema（`schemas/public.py`，`extra="forbid"`），每個欄位都是在 `public.py` 逐一指定，沒有用 `**dict` 展開，也沒有重用登入版 schema。測試對 6 支端點的每一層（含巢狀與陣列元素）斷言 key 集合完全相等；並遞迴掃描所有 key，確認沒有 `player_id`、`team_id`、`user_id`、`roster_id`、`game_id`、`author_id`、`cover_media_id`、`photo_url`、`email`、`phone`、`logo_url`；把整個回應序列化後確認不含測試資料裡的 Email、電話、照片、logo 網址。我另外核對：沒有背號、慣用手、作者、封面、媒體欄位。**符合**。
4. **草稿、非 final、跨聯盟**：清單與單篇都要求 `published_at IS NOT NULL` 且 `Game.status='final'` 且 `Game.league_id` 等於該聯盟（`public.py:250-255`、`:360-366`）。測試驗證草稿、未完賽比賽的戰報、B 聯盟的戰報 id 都是 404；未完賽比賽的 99 分與 10 支安打沒有進入戰績與排行榜（MV 與 standings 本來就只算 final）。**符合**。
5. **A 開啟、B 未開啟時不洩漏 B**：所有查詢都帶 `league_id`；`resolve_season` 也用 `league_id` 過濾，拿 B 的 `season_id` 會回 404。測試確認 A 的 6 個回應都不含 B 的隊名、球員名、戰報標題。**符合**。
6. **Ghost**：公開戰報的打擊與投手 Boxscore 都顯示 `Ghost #1`（`avg=None`、`decision=None`）；排行榜沒有 Ghost（MV 本來就排除）。戰報清單的比分直接加總打擊列、不經過 players，所以 Ghost 的得分有算進去（測試 3-1，其中 Ghost 打下 2 分）。**符合**。
7. **圖片只讀快取**：`public.py:376-387` 只查 `report_images`，條件是 `data_version` 和 `TEMPLATE_VERSION` 都相符；`public.py` 完全沒有 import 任何產圖函式，所以不可能觸發 Playwright。測試涵蓋沒有快取、版本過期的快取（null）、有效快取（回網址）三種情況。**符合**（見細節 1）。
8. **`limit` 超過 50 → 422**：用 `Query(le=50)` 實作，測試釘住批打、投球、戰報清單三支。**符合**。
9. **`Cache-Control: public, max-age=60`**：用 router 層級的相依統一加上，測試 6 支都有。**符合**。
10. **只有 GET**：測試列舉 `/api/v1/public` 底下的路由，剛好 6 支、全部只有 `{"GET"}`。**符合**。
11. **後端全套**：362 passed。沒有修改 `leaderboard.py`、`standings.py`、`boxscore.py` 的回傳內容（只呼叫既有函式再挑欄位）。**符合**。

另外確認：排行榜先排除非 active 的球員與球隊，再重新計算名次（`_rerank`），所以名次不會因為被隱藏的人而跳號；戰績排名也排除非 active 球隊後重算名次與勝差。

### 規格疑慮（需 Kris 決定，不計入）

- `backend/app/api/public.py:304-347`（戰報 Boxscore）與 `:270-274`（戰報清單隊名）：SPEC §6.2 把「非 active 的球隊與球員」列在「預設不公開」，排行榜與戰績確實都排除了；但**已發布戰報的 Boxscore 仍會顯示已離隊（`status='left'`）球員的姓名**（測試資料中的「已離隊員」就會出現在 Alpha 戰報的打擊表），戰報清單的隊名也不檢查球隊是否 active。
- 這是兩難：從歷史 Boxscore 拿掉那一列，比分和打擊合計就對不起來。建議 Kris 釐清：「非 active 不公開」只適用於清單類（排行榜、戰績、名單），歷史戰報照原樣顯示？還是 Boxscore 裡要把非 active 球員改成匿名顯示（例如「離隊球員」）？確定後寫進 SPEC。

### 細節（nit）

1. `backend/tests/test_public_api.py:397`：測試 monkeypatch 的是 `report_render.render_html_to_png`，但實際產圖路徑 `app/api/reports.py:23` 是用 `from ... import` 把函式綁進自己的命名空間，patch 模組屬性攔不到那條路徑。所以「`calls == []`」這個斷言其實攔不到任何東西。目前之所以安全，是因為 `public.py` 根本沒有 import 產圖函式，結論沒有問題；但如果之後有人在公開端點改成呼叫 `reports.py` 的產圖邏輯，這個測試不會失敗。建議同時 patch `app.api.reports.render_html_to_png`，或加一個斷言確認 `public.py` 沒有 import `report_render`／`reports`。

### 備註（不計入）

- 白名單比 SPEC §6.2 表格稍寬：standings 多了 `grouped`、`rank`、每隊的 `division`；Boxscore 多了 `order`、`sub`、`is_ghost`、`batting_notes`（2B／3B／HR／SB 名單與 LOB）；單篇戰報多了 `id`。這些都是非敏感的顯示欄位，符合「各項數字」與「保留 report.id」的精神，且都已被測試精確釘住。


## T30 — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 0（沒有發現問題）

### 執行過的指令與結果

```bash
# 1. Lint
cd backend && .venv/bin/ruff check app tests
# 結果：All checks passed! (exit 0)

# 2. T30 指定測試（獨立 reviewer DB：statscenter_rv_agy）
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_agy && .venv/bin/pytest -q tests/test_exports.py
# 結果：11 passed, 1 warning in 3.68s (exit 0)

# 3. 後端全套測試
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_agy && .venv/bin/pytest -q
# 結果：369 passed, 1 warning in 125.47s (exit 0)

# 4. 僅還原重產的 golden PNG
cd backend && git checkout -- '../fixtures/golden/*/scoreboard.png'
# 結果：exit 0
```

### 驗收條件核對

1. **RFC 5987／RFC 6266 標頭共用函式（`backend/app/api/exports.py:19-32`、`57`；`backend/app/api/games.py:756-758`）**：
   - `xlsx_content_disposition` 同時產出雙引號 ASCII `filename` 與 `filename*=UTF-8''<quote(..., safe="")>`；`_ascii_fallback` 剔除所有非 ASCII、不可列印控制字元（含 `\r`/`\n`）、`"` 與 `\`，若為空則退回 `fallback_label`（`str(season.id)` 或 `str(game.id)`）。
   - `exports.py:57`（排行榜 Excel）與 `games.py:757`（Boxscore Excel，lead 擴大範圍一併修正 `game.code` 含中文同類 bug）共用同一函式；全 `backend/app/` 其餘 `Content-Disposition` 均為固定純 ASCII 範本檔名。**符合**。
2. **`backend/tests/test_exports.py`**：
   - 既有 4 項測試完全未改、持續通過。
   - 新增 7 項測試覆蓋：中文賽季名「2026 春季聯賽」回 200＋openpyxl 可開啟＋latin-1 可編碼＋`filename`／`filename*` 解碼吻合；中文賽季下 `boxscore.xlsx` 回 200 且 latin-1 可編碼；含 `"` 與 `\r\n` 注入字元回 200 且無標頭注入／截斷；全非 ASCII 賽季名退回 `leaderboards-<season_id>.xlsx`；純 ASCII 賽季名維持原檔名；中文 `game.code`（「春季G1」）與純 ASCII `game.code` 的 `boxscore.xlsx`。**符合**。
3. **後端全套回歸**：369 passed。**符合**。


## T16 — 審查 2

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 0（沒有發現問題）

### 執行過的指令與結果

```bash
# 1. 前端 Lint
cd frontend && npm run lint
# 結果：0 errors, 9 warnings（皆既有／T22 `react-refresh` 警告，T16 檔案零警告）(exit 0)

# 2. 前端型別檢查與建置
cd frontend && npm run build
# 結果：tsc -b && vite build 成功，✓ built in 893ms (exit 0)

# 3. 前端全套測試
cd frontend && npm test
# 結果：Test Files 10 passed (10), Tests 70 passed (70) (exit 0)
```

### 複查結果

- **必修項目（已修正）**：`frontend/src/components/MediaWall.tsx:93,136,152-188` 新增 `isSuperAdmin = meQuery.data?.role === "super_admin"`，對 `super_admin` 隱藏「上傳照片」、影片／連結「新增」表單與「刪除」按鈕；`frontend/src/components/ViewMode.test.tsx` 新增 `MediaWall write controls` 兩項測試驗證 `super_admin` 唯讀看不到上傳／新增／刪除／隱藏，而一般聯盟成員（`user`）仍可上傳、新增與刪除自己上傳項目。
- 前端全套 10 檔 70 passed，T16 全部驗收條件通過。


## T22 — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 1
- **審查範圍**：新檔 `frontend/src/api/public.ts`、`frontend/src/pages/public/`（`PublicLayout.tsx`、`PublicLeaguePage.tsx`、`PublicReportsPage.tsx`、`PublicReportPage.tsx`、`public.test.tsx`），以及 `frontend/src/App.tsx` 中 `/p/:slug` 三條路由與對應 import。`App.tsx` 的 `RedirectSuperAdmin` 包裝屬 T16，其他 frontend 變更屬 T19，都不在範圍內。

### 執行過的指令與結果

```bash
cd frontend && npm run lint     # 0 errors、11 warnings（T22 檔案只有 1 條：PublicLayout.tsx:16 react-refresh/only-export-components，與既有模式相同），exit 0
cd frontend && npm run build    # 成功，exit 0
cd frontend && npm test         # 10 files / 70 tests passed，exit 0
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_claude
.venv/bin/ruff check app tests  # All checks passed!
.venv/bin/pytest -q             # 369 passed, 1 warning
git checkout -- '../fixtures/golden/*/scoreboard.png'   # exit 0（只還原 PNG）
```

### 驗收條件核對

1. **vitest**（`public.test.tsx` 用完整的 `<App />`＋`AuthProvider` 渲染，不是只渲染公開元件）：
   - **不導向 `/login`**：`/p/:slug` 放在 `RequireAuth` 外層（`App.tsx`），測試在沒有 token 的情況下顯示聯盟名稱與排行榜，沒有出現登入頁。
   - **不帶 `Authorization`**：`api/public.ts:25-26` 的 `publicFetch` 直接呼叫 `fetch(url)`，不帶任何 headers 或 credentials，也沒有 import `client.ts`，所以不會走自動 refresh 或導向登入的邏輯。測試逐一檢查每次 fetch 都沒有 `Authorization`（見細節 1）。
   - **404 顯示「此聯盟未開放公開頁面」**：`PublicLayout.tsx:52-72` 判斷 `PublicApiError.status === 404`；其他錯誤則顯示「無法載入」。測試已涵蓋。
   - **`robots noindex`**：掛載時在 `<head>` 加 meta，卸載時移除（`PublicLayout.tsx:24-33`），測試涵蓋掛載與卸載兩個時間點。
   - **球員姓名不是連結**：排行榜（`PublicLeaguePage.tsx:271`、`:283`）與 Boxscore（`PublicReportPage.tsx:199`、`:254`）都是純文字，測試對一般球員、`Ghost #1`、投手都斷言 `closest("a") === null`。
   **符合**。
2. **前端全套**：lint／build／test 全過。**符合**。
3. **手動（無痕視窗、桌機與手機寬度、關閉後三頁顯示未開放）**：審查者沒有重做手動流程。三頁都經過同一個 `PublicLayout`，聯盟 API 回 404 就整頁顯示「未開放」，從程式邏輯看關閉後三頁行為一致。**需 coder 在回報中附上手動操作步驟與結果**，Kris 合併前請確認。

### 你要我特別看的幾點

- **只顯示白名單資料**：`api/public.ts` 的型別和 T21 的公開 schema 逐欄一致；畫面只用到聯盟名稱、運動別、賽季、隊名、球員姓名、成績數字、戰報標題與內文、日期、球場、計分板圖。沒有渲染任何 ID、照片、背號或聯絡資料（後端本來就不會給，前端也沒有欄位可用）。
- **戰報內文**：`PublicReportPage.tsx:76-82` 用純文字顯示（`whitespace-pre-wrap`），沒有用 `dangerouslySetInnerHTML`，不會有 XSS。
- **Ghost**：直接顯示後端給的 `Ghost #n`，打擊率是 null 時顯示「—」，測試涵蓋。
- **`limit`**：前端也把上限限制在 50（`api/public.ts:229`），不會因為超過上限而收到 422。
- **快取隔離**：React Query 的 key 都以 `["public", …]` 開頭，不會和登入版的資料混在一起。

### 細節（nit）

1. `frontend/src/pages/public/public.test.tsx:198`：測試一開始先 `localStorage.clear()`，所以就算公開頁誤用了 `client.ts`，也不會有 token 可以帶，「不帶 `Authorization`」這個斷言其實證明力不足。程式本身是正確的（`publicFetch` 根本沒有設定 headers）；建議另外加一個情境：先在 `localStorage` 放一個假 token（模擬已登入的使用者開公開頁），再斷言請求仍然不帶 `Authorization`，才能真正釘住「和 `client.ts` 隔離」。


## T19 — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 0（沒有發現問題）

### 執行過的指令與結果

```bash
# 1. 前端 Lint
cd frontend && npm run lint
# 結果：0 errors, 9 warnings（皆既有／T22 `react-refresh` 警告，T19 檔案零警告）(exit 0)

# 2. 前端型別檢查與建置
cd frontend && npm run build
# 結果：tsc -b && vite build 成功，✓ built in 890ms (exit 0)

# 3. 前端全套測試
cd frontend && npm test
# 結果：Test Files 11 passed (11), Tests 75 passed (75) (exit 0)
```

### 驗收條件核對

1. **API 與型別（`frontend/src/api/client.ts:621-626`、`types.ts:519-522`）**：`transferPlayer(playerId, input)` 呼叫 `POST /players/${playerId}/transfer`，型別 `PlayerTransferInput` 與 SPEC §5.3 一致。**符合**。
2. **權限與入口（`frontend/src/pages/TeamRosterPage.tsx:293,340-351,559`）**：僅桌面版聯盟 `admin`（`isAdmin`）看得到「操作」欄與「轉隊」按鈕（`power`、`user`、`super_admin` 皆看不到），空狀態 `colSpan` 同步更新為 `isAdmin ? 8 : 6`。**符合**。
3. **轉隊對話框（`frontend/src/components/TransferPlayerDialog.tsx`）**：
   - 目標球隊過濾排除目前球隊與非 `active` 球隊；背號預填原背號（`0–99`）；送出後同時 invalidate `["team", player.team_id]` 與 `["team", target]`（prefix-match 兩隊的 `["team", id]` 與 `["team", id, "players"]`）並關閉對話框。
   - `409` 時在背號欄下方以 `role="alert"`＋`aria-invalid`＋`aria-describedby` 顯示錯誤訊息且不關閉對話框，修改背號時自動清除該錯誤；其他錯誤顯示於 `<FormError>`。**符合**。
4. **新增 vitest（`frontend/src/components/TransferPlayerDialog.test.tsx`）**：5 項測試涵蓋 `power`／`user` 看不到「轉隊」、目標球隊排除目前與停用球隊且預填背號、送出呼叫 `POST /players/{id}/transfer` 並關閉重抓名單、409 錯誤顯示於背號欄且對話框不關。**符合**。
5. **前端全套通過**：lint（0 errors）、build、11 檔 75 tests 全過。**符合**。
6. **手動驗證**：請確認 coder 回報已附本機手動將球員從 A 隊轉至 B 隊、兩隊名單皆更新的驗證結果。


## T23 — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 1
- **審查範圍**：`frontend/` 底下未 staged／未追蹤的變更：`src/api/client.ts`（新增 `updateLeague`、`publicLeagueUrl`）、`src/api/types.ts`（`League.public_enabled`）、`src/pages/admin/LeaguesPage.tsx`、新檔 `src/pages/admin/LeaguesPage.test.tsx`。

### 執行過的指令與結果

```bash
cd frontend && npm run lint     # 0 errors、11 warnings（全部是既有檔案；T23 改動的檔案單獨跑 eslint 沒有任何警告），exit 0
cd frontend && npm run build    # 成功，exit 0
cd frontend && npm test         # 12 files / 78 tests passed，exit 0
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_claude
.venv/bin/ruff check app tests  # All checks passed!
.venv/bin/pytest -q             # 369 passed, 1 warning
git checkout -- '../fixtures/golden/*/scoreboard.png'   # exit 0（只還原 PNG）
```

### 驗收條件核對

1. **vitest**：`LeaguesPage.test.tsx` 共 3 案。
   - 開關呼叫 `PATCH /admin/leagues/{id}`，body 恰為 `{ public_enabled: true }`／`{ public_enabled: false }`。
   - 開啟後顯示 `<origin>/p/<slug>` 與「複製」按鈕，點了會呼叫 `navigator.clipboard.writeText(網址)` 並變成「已複製」；關閉後網址與按鈕都消失。
   - PATCH 失敗（403）時顯示錯誤訊息，開關維持原狀。
   開關是 `role="switch"`＋`aria-checked`，有各聯盟的 `aria-label`，可以用鍵盤操作；切換期間停用該列開關，避免重複送出。成功後用回應資料更新快取，並重新抓清單。**符合**。
2. **前端全套**：lint／build／test 全過。**符合**。

其他確認：只有 super_admin 能進 `/admin/leagues`（既有的 `RequireRole`），後端 PATCH 也只允許 super_admin（T20 已驗證），所以前端不需要額外的權限判斷。沒有改到 T23 範圍以外的頁面。

### 細節（nit）

1. `frontend/src/api/client.ts:578`（`publicLeagueUrl`）：組網址時 slug 沒有經過 `encodeURIComponent`。T22 的 `api/public.ts` 有 encode。後端建立聯盟時**沒有限制 slug 格式**（`schemas/league.py` 只是 `str`），如果 super_admin 建了含空白、`#` 或 `?` 的 slug，這裡顯示與複製出去的網址會是壞的（`#` 之後的部分會被當成錨點）。slug 由 super_admin 自己決定，實際風險低；建議加上 `encodeURIComponent`，並請 Kris 考慮在後端限制 slug 只能用小寫英數與 `-`。


## T24 — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 0（沒有發現問題）

### 執行過的指令與結果

```bash
# 1. React 19 版本與 peer dependency 檢查
cd frontend && npm ls react react-dom
# 結果：react@19.3.1、react-dom@19.3.1（全數 deduped，無任何 peer dependency 錯誤，exit 0）

# 2. 換皮前截圖盤點與尺寸確認
ls -1 handoff/screenshots/before/ | wc -l && file handoff/screenshots/before/*.png
# 結果：共 34 張有效 PNG（19 桌機 1440w + 15 手機 390w；其中 p-slug-mobile.png 因既有公開頁表格橫向超出而為 810x900，如實反映換皮前現況）

# 3. 前端 Lint
cd frontend && npm run lint
# 結果：0 errors, 9 warnings（皆既有 react-refresh 警告）(exit 0)

# 4. 前端型別檢查與建置
cd frontend && npm run build
# 結果：tsc -b && vite build 成功，✓ built in 976ms (exit 0)

# 5. 前端全套測試
cd frontend && npm test
# 結果：Test Files 12 passed (12), Tests 78 passed (78) (exit 0)
```

### 驗收條件核對

1. **`handoff/screenshots/before/` 完整度**：規格所列全部 19 個路由皆齊全（登入、接受邀請、比賽清單、新增比賽、成績輸入、Boxscore、戰報、排行榜、戰績排名、球員頁、球隊清單、球隊名單、我的球隊、賽程管理、聯盟管理、super_admin 檢視模式、3 個公開頁），共 34 張 PNG；抽檢 `games-id-boxscore-desktop.png`、`superadmin-view-games-desktop.png`、`p-slug-desktop.png` 均為真實完整畫面與資料（非空白頁或登入頁）。**符合**。
2. **升級 React 19 與相依**：`frontend/package.json` 僅升級 `react`（`^19.3.1`）、`react-dom`（`^19.3.1`）、`@types/react`（`^19.3.3`）、`@types/react-dom`（`^19.3.0`）並更新 `package-lock.json`；未安裝 Astryx、未更動任何畫面或 `backend/` 檔案；`npm ls react react-dom` 零 peer dependency 錯誤。**符合**。
3. **前端全套通過**：`npm run lint`（0 errors）、`npm run build`（產出基準 `index-BUBtZxO0.js` 630.92 kB / gzip 187.84 kB、`index-BSISDAoy.css` 59.36 kB / gzip 10.96 kB，可供 T29 對比）、`npm test`（12 檔 78 passed，無 React 19 棄用警告造成之失敗）。**符合**。
4. **手動走查與升版清單**：請確認 coder 回報已附登入／成績輸入存檔／Boxscore／排行榜手動確認結果與完整升版套件版號清單。


## T25 — 審查 1

- **結果**：FAIL
- **摘要**：發現：嚴重 0、重要 1、細節 2
- **審查範圍**：`frontend/` 下未 staged／未追蹤檔案（`package.json`、`package-lock.json`、`src/main.tsx`、`src/index.css`、`src/test-setup.ts`、`src/components/RouterLink.tsx`、`AppLayout.tsx`、`LeagueSwitcher.tsx`、`ConfirmDialog.tsx`、`EmptyState.tsx`、`FormField.tsx`、`FormStatus.tsx`、`InvitationLinkDialog.tsx`、`Loading.tsx`、`OfflineBanner.tsx`、`PageHeader.tsx`、`StatusBadge.tsx`、`TransferPlayerDialog.tsx`、`src/pages/LoginPage.tsx`、`src/pages/public/PublicLayout.tsx`，以及對應測試檔）。

### 執行過的指令與結果

```bash
# 1. Astryx 與 StyleX 版本相依樹
cd frontend && npm ls @astryxdesign/core @astryxdesign/theme-neutral @stylexjs/stylex
# 結果 (exit 0)：
# statscenter-frontend@0.1.0 /Users/kris/statscenter/frontend
# ├─┬ @astryxdesign/core@0.7.19
# │ └── @stylexjs/stylex@0.19.2 deduped
# ├─┬ @astryxdesign/theme-neutral@0.7.19
# │ └── @astryxdesign/core@0.7.19 deduped
# └── @stylexjs/stylex@0.19.2

# 2. Node 20 可用性檢查
node -v && which fnm mise asdf nodenv n
# 結果：本機為 v23.9.0，未安裝 Node 20（/opt/homebrew/opt/node*、~/.nvm、~/.volta、/usr/local/opt/node*、fnm/mise/asdf/nodenv/n 皆無），無法直接於 Node 20 實測 build。
# 備註：已檢視 @astryxdesign/core@0.7.19、@astryxdesign/theme-neutral@0.7.19、@stylexjs/stylex@0.19.2 的 package.json，三者均未宣告 engines.node 限制；正式合併前仍請以 Node 20 或 CI 驗證。

# 3. 檢查 T25 範圍檔案是否殘留 shadcn import
cd frontend && grep -rn "components/ui/" src/components/*.tsx src/pages/LoginPage.tsx src/pages/public/PublicLayout.tsx src/main.tsx
# 結果：僅 MediaWall.tsx（不在 T25 清單）與 main.tsx:13（sonner Toaster，暫留至 PWA 更新提示遷移）；T25 12 個共用元件＋LoginPage＋PublicLayout 均已零殘留。

# 4. 前端 Lint
cd frontend && npm run lint
# 結果：0 errors, 9 warnings（皆既有 react-refresh 警告）(exit 0)

# 5. 前端型別檢查與建置
cd frontend && npm run build
# 結果：tsc -b && vite build 成功，✓ built in 1.88s（index-D_LyufYF.js 1,392.92 kB / gzip 440.84 kB；index-DNIqqf6J.css 403.24 kB / gzip 66.10 kB）(exit 0)

# 6. 前端全套測試
cd frontend && npm test
# 結果：Test Files 12 passed (12), Tests 78 passed (78) (exit 0)
```

### 驗收條件與重點核對

1. **版本鎖定（驗收條件 1）**：`frontend/package.json` 鎖死 `"@astryxdesign/core": "0.7.19"`、`"@astryxdesign/theme-neutral": "0.7.19"`、`"@stylexjs/stylex": "0.19.2"`（均無 `^`/`~`），沒有安裝無 scope 的 `astryx` 或 `@astryxdesign/cli`，`package-lock.json` 已同步更新，`npm ls` 無 peer dependency 錯誤。**符合**。
2. **Node 20 build（驗收條件 2）**：**未在本機驗證**（本機僅有 Node v23.9.0，未安裝 Node 20；請確認 coder 或 CI 已於 Node 20 驗證 `npm install && npm run build`）。
3. **整合方式與共用元件（驗收條件 3、§7.3）**：
   - `src/main.tsx` 正確掛上 `<InternationalizationProvider locale="zh-TW" messages={{ "zh-TW": zhTW }}>`、`<Theme theme={neutralTheme}>`、`<LinkProvider component={RouterLink}>`。
   - `src/index.css` 頂端宣告 `@layer reset, theme, base, astryx-base, astryx-theme, components, utilities;`，依序引入 `fonts.css` → `tailwindcss` → `tw-animate-css` → `reset.css` → `astryx.css` → `theme.css` → `tailwind-theme.css`，並暫留舊 Dawn Field token 與 `src/components/ui/*` 至 T29 清理。
   - 外殼（`AppLayout.tsx`、`LeagueSwitcher.tsx`、`PublicLayout.tsx`、`LoginPage.tsx`）與其餘共用元件對外 props 介面皆保持相容，但 `TransferPlayerDialog.tsx` 存在輸入驗證回歸（見下方必修 1）。
4. **既有測試 diff 查核（確認無弱化）**：
   - `App.test.tsx`：僅因 Astryx `isRequired` 在可及性標籤附帶必填標記，將 `getByLabelText("Email")` 改為 `/^Email/`；所有登入與導頁斷言不變。
   - `AppLayout.test.tsx`：配合 Astryx `DropdownMenu` Popover 結構（關閉時保留 `[role="menu"]` 於 DOM）與 Avatar button label 調整查詢範圍；標題聯盟名、比賽重抓（`A-001` → `B-001`）、角色文字（`管理員 · 甲聯盟` → `一般使用者 · 乙聯盟`）與 `aria-checked="true"` 斷言全數保留。
   - `LeagueSwitcher.test.tsx`：換成 Astryx `DropdownMenu` 包裝，**新增** `aria-expanded="true"` 斷言，失敗情境以 `aria-expanded="false"` 驗證選單關閉並完整保留 toast、token、cache、`onSwitched`、路由斷言。**沒有任何斷言被弱化**。
   - `TransferPlayerDialog.test.tsx`：配合 Astryx `NumberInput`（字串 value＋blur commit）、`Selector`、`statusVariant="detached"` 調整互動與查詢方式，業務斷言完整保留。
5. **`LoginPage.tsx` 空表單送出**：因 Astryx `TextInput` 的 `isRequired` 只設 `aria-required="true"` 而非原生 `required`，`handleSubmit`（`:27-30`）改為明確檢查 `if (!email.trim() || !password)` 並透過 `<FormError>`（`role="alert"`）顯示「請輸入 Email 和密碼」，不會送出空白登入請求；`type="email"` 仍保留瀏覽器格式驗證。實作正確（見細節 1）。

### 必修項目（Must-fix）

1. **[重要] `frontend/src/components/TransferPlayerDialog.tsx:91-112` — 背號輸入非整數或非數字時仍會用預填的舊背號送出轉隊**
   - **怎麼會發生**：Astryx `NumberInput` 在使用者輸入無法解析的文字（如 `2a`）或小數（如 `12.5`，已開 `isIntegerOnly`）時，於 blur 或 Enter 會把該草稿留在輸入框並標紅報錯（`rejection`），**但不會呼叫 `onChange`**。由於 `TransferForm` 沒有傳 `onEntryErrorChange`，`number` state 仍維持彈窗開啟時預填的原背號（例如 `15`），且「確認轉隊」按鈕維持啟用；此時使用者按 Enter 或點擊送出，`handleSubmit`（`:48-56`）會直接拿舊背號 `15` 呼叫 `transferPlayer`，在輸入框明顯顯示無效內容的狀態下把球員以舊背號轉隊並寫入資料庫（相較換皮前原生 `<input type="number" step="1">` 會由瀏覽器攔截送出，屬於換皮引入的行為回歸；且 T25 之後此共用元件介面將凍結）。
   - **建議怎麼改**：在 `TransferForm` 增加 `const [numberEntryError, setNumberEntryError] = useState(false);`，傳入 `onEntryErrorChange={(err) => setNumberEntryError(err !== null)}` 給 `NumberInput`，並在 `handleSubmit` 提前 return（`if (toTeamId === null || number === null || numberEntryError) return;`）以及 `Button` 的 `isDisabled` 納入 `numberEntryError`。同時在 `TransferPlayerDialog.test.tsx` 補一個測試：將背號改為 `"12.5"` 或 `"abc"` 後嘗試送出，確認不會呼叫 `POST /players/{id}/transfer`。

### 細節（nit）

1. `frontend/src/pages/LoginPage.tsx:26-30`：空白送出檢查已改為表單內 JS 驗證，建議在 `App.test.tsx`（或新測試）補一個「空白送出顯示『請輸入 Email 和密碼』且不呼叫 `/auth/login`」的案例，把新路徑釘住。
2. `frontend/src/components/LeagueSwitcher.tsx:33-34`：註解仍寫「`The menu closes (unmounting this component)`」，但換成 Astryx `DropdownMenu` 後是透過 Popover API 隱藏而非 unmount（以 `toast.error` 回報失敗本身仍是正確做法，因為選單關閉後使用者看不到內嵌文字）；建議順手更新註解以免誤導。


## T25 — 審查 2

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 0（沒有發現問題）

### 執行過的指令與結果

```bash
# 1. 前端 Lint
cd frontend && npm run lint
# 結果：0 errors, 9 warnings（皆既有 react-refresh 警告）(exit 0)

# 2. 前端型別檢查與建置（Node v23.9.0）
cd frontend && npm run build
# 結果：tsc -b && vite build 成功，✓ built in 1.88s (exit 0)

# 3. 前端全套測試
cd frontend && npm test
# 結果：Test Files 12 passed (12), Tests 82 passed (82) (exit 0)

# 4. Node 20 實測 npm install && npm run build（於 /tmp/sc-t25-node20 複本，不污染 repo）
cd /tmp/sc-t25-node20 && npx --yes -p node@20 sh -c 'node -v && npm install && npm run build'
# 結果：v20.20.2；added 392 packages in 3s；tsc -b && vite build 成功，✓ built in 1.99s (exit 0)

# 5. 比對 Node 20 執行 npm install 後的 lockfile
diff -u frontend/package-lock.json /tmp/sc-t25-node20/package-lock.json
# 結果：完全一致（無差異）(exit 0)
```

### 複查結果

1. **必修 1（已修正）**：`frontend/src/components/TransferPlayerDialog.tsx:47-67,103,114,124` 新增 `numberEntryError` 串接 `NumberInput` 的 `onEntryErrorChange`（停用送出按鈕並在 `handleSubmit` 提前 return），同時以 `numberInputRef` 讀取輸入框當下值檢查 `/^\d{1,2}$/`，避免在輸入尚未 blur／Enter 或被拒收時拿預填舊背號送出。`TransferPlayerDialog.test.tsx:179-212` 新增 3 項測試（`abc`、`12.5`、未 commit 直接 submit）均通過。
2. **審查 1 細節項目（皆已順手處理）**：`App.test.tsx:42-49` 補齊空白登入表單送出測試；`LeagueSwitcher.tsx:33-34` 註解已更新為 `popover is hidden`。
3. **Node 20 驗證（驗收條件 2）**：以 `npx -p node@20`（Node `v20.20.2`）於獨立複本實測 `npm install && npm run build` 通過，且 `package-lock.json` 完全未變動。
4. 前端全套 12 檔 82 passed，T25 全部驗收條件通過。


## T28 — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 0（沒有發現問題）
- **審查範圍**：`frontend/src/pages/ScoreEntryPage.tsx`、`frontend/src/pages/scoreEntry/BattingGrid.tsx`、`PitchingGrid.tsx`、`ScoreEntryPage.css`、`Terminology.tsx`（未 staged 差異；排除 T26／T27 檔案）。

### 執行過的指令與結果

```bash
# 1. 檢查邏輯與測試檔未改動、無 shadcn 殘留、原生儲存格維持
git diff -- frontend/src/pages/scoreEntry/gridNavigation.ts frontend/src/pages/scoreEntry/validation.ts frontend/src/pages/scoreEntry/ghost.test.tsx frontend/src/pages/scoreEntry/validation.test.ts
# 結果：無差異（完全未改）(exit 0)

grep -rn "components/ui/" frontend/src/pages/ScoreEntryPage.tsx frontend/src/pages/scoreEntry/
# 結果：無任何結果

grep -rn "<input\|<select" frontend/src/pages/ScoreEntryPage.tsx frontend/src/pages/scoreEntry/
# 結果：BattingGrid.tsx:184,199,228,246、LineScoreEntry.tsx:97,111、PitchingGrid.tsx:208,236,263,279 全數維持原生 <input>／<select>

# 2. 驗證 T28 使用的所有 Astryx CSS token 均定義於套件樣式表
# 結果：19/19 tokens（--color-accent, --color-background-card, --color-background-muted, --color-border-emphasized, --color-error, --color-error-muted, --color-on-warning, --color-success, --color-success-muted, --color-text-disabled, --color-text-error, --color-text-primary, --color-text-secondary, --color-text-success, --color-text-warning, --color-warning, --color-warning-muted, --font-family-body, --radius-inner）全數存在。

# 3. 前端 Lint
cd frontend && npm run lint
# 結果：0 errors, 9 warnings（皆既有 react-refresh 警告）(exit 0)

# 4. 前端型別檢查與建置
cd frontend && npm run build
# 結果：tsc -b && vite build 成功，✓ built in 2.20s (exit 0)

# 5. 前端全套測試（含 ghost.test.tsx 3 案、validation.test.ts 20 案）
cd frontend && npm test
# 結果：Test Files 12 passed (12), Tests 82 passed (82) (exit 0)
```

### 驗收條件核對

1. **只換外觀、原生儲存格與邏輯不變（驗收條件 1）**：
   - `gridNavigation.ts`、`validation.ts`、`LineScoreEntry.tsx` 完全未動；`BattingGrid`、`PitchingGrid`、`LineScoreEntry` 所有輸入與下拉儲存格皆維持原生 `<input>`／`<select>`，僅將外圍標題、動作按鈕（`+ 新增打者`、`+ 新增投手`、儲存／驗證／完賽）、衝突／強制定稿橫幅與 `TerminologyDialog` 換為 Astryx 元件，並將 `ScoreEntryPage.css` 與 `ScoreEntryLegend` 的色票改為已驗證存在的 Astryx CSS tokens。
   - `handleSave`（`:417-425`）與 `handleFinalize`（`:454-462`）遭遇 409 時僅設定 `conflict = true`、完全保留已輸入的各表 state，不造成資料遺失；強制定稿二次確認 `<Banner status="warning" collapsible={false}>` 明確關閉摺疊確保清單與確認按鈕直接可見。**符合**。
2. **測試全過（驗收條件 2）**：`validation.test.ts`（20 passed）與 `ghost.test.tsx`（3 passed）一字未改即通過；前端全套 12 檔 82 passed，lint 0 errors，build 成功。**符合**。
3. **手動全鍵盤與雙分頁 409 流程（驗收條件 3）**：審查者未在瀏覽器重跑手動流程；程式碼確認儲存／衝突／重開／鍵盤導覽邏輯皆未異動，請確認 coder 回報已附逐步手動驗證結果。
4. **手機寬度阻擋（驗收條件 4）**：`frontend/src/App.tsx:59-61` 的 `<RequireDesktop><ScoreEntryPage /></RequireDesktop>` 維持不動。**符合**。


## T26 — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 0（沒有發現問題；驗收條件 2 的手動驗證需由 coder 補報告）
- **審查範圍**：T26 列出的 8 個頁面檔（`GamesListPage`、`NewGamePage`、`SchedulePage`、`TeamsPage`、`TeamRosterPage`、`MyTeamPage`、`AcceptInvitePage`、`admin/LeaguesPage`）的未 staged 差異，以及隨之修改的 `admin/LeaguesPage.test.tsx`。`pages/scoreEntry/`、`ScoreEntryPage.tsx`（T28）不在範圍內。

### 執行過的指令與結果

```bash
cd frontend && npm run lint     # 0 errors、11 warnings（全部是既有檔案；T26 的 9 個檔案單獨跑 eslint 沒有任何警告），exit 0
cd frontend && npm run build    # 成功，exit 0
cd frontend && npm test         # 12 files / 82 tests passed，exit 0
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_claude
.venv/bin/ruff check app tests  # All checks passed!
.venv/bin/pytest -q             # 369 passed, 1 warning
git checkout -- '../fixtures/golden/*/scoreboard.png'   # exit 0（只還原 PNG）

# 驗收條件 1
grep -n "components/ui/" src/pages/{GamesListPage,NewGamePage,SchedulePage,TeamsPage,TeamRosterPage,MyTeamPage,AcceptInvitePage}.tsx src/pages/admin/LeaguesPage.tsx
# （無輸出，grep exit 1）
```

### 驗收條件核對

1. **不再 import `@/components/ui/*`**：上面的 grep 沒有任何結果；8 個檔案改用 `@astryxdesign/core/*`，以及 T25 定案的共用元件（`PageHeader`、`FormStatus`、`Loading`、`EmptyState`、`ConfirmDialog`、`StatusBadge`、`InvitationLinkDialog`、`TransferPlayerDialog`、`RouterLink`）。**符合**。
   - **T25 共用元件沒被修改**：`git diff -- frontend/src/components` 沒有任何未 staged 差異。
2. **既有功能不變**：審查者沒有逐項重做手動驗證（建比賽、匯入賽程、建球隊、新增球員、匯入名單、轉隊、邀請連結、建聯盟、指派 admin、公開頁開關）。我改用比對換皮前後的邏輯：
   - **API 呼叫完全一致**：8 個檔案中所有 `create*`／`update*`／`import*`／`fetch*`／`transfer`／`navigate` 的呼叫，換皮前後的種類與次數相同，沒有遺漏或新增。
   - **防重複送出仍然有效**：原本的 `disabled={submitting}` 都改成 Astryx `Button` 的 `isLoading={submitting}`。我查了 `@astryxdesign/core/src/Button/Button.tsx:837-905`：`isLoading` 時按鈕處於忙碌停用狀態，點擊會 `preventDefault()` 並停止傳遞，所以表單不會重複送出（包括在輸入框按 Enter 觸發的送出）。原本的 `disabled={!currentSeason}`、`promoteUserId === ""`、`importBusy` 等條件都改成 `isDisabled`，保留下來了。
   - **表單驗證從 HTML `required` 改成在送出時用程式檢查**，並且多了 `trim()`（球隊名、聯盟名稱與 slug、球季名稱、帳號 Email 等）。這是因為 Astryx 輸入元件不走原生驗證；行為只有變嚴格（空白字串不再能送出），不會讓原本合法的資料被拒絕。
   - **日期欄位**改用 Astryx `DateInput`，值的型別是 `ISODateString`（`YYYY-MM-DD`），送到 API 的 `game_date` 格式和原本相同。
   - **背號欄位**改用 `NumberInput`（數字或 null），並另外追蹤「輸入不合法」的狀態，非 0–99 的整數無法送出。
   - 對話框關閉時會清掉 `accountFormPlayerId`／`adminFormLeagueId`，避免下次打開時殘留上一筆的狀態，屬於小改善。
   **自動化部分符合；手動逐項驗證結果需由 coder 在回報中補上**，Kris 合併前請確認。
3. **前端全套**：lint／build／test 全過。**符合**。

### 備註（不計入發現）

- `frontend/src/pages/admin/LeaguesPage.test.tsx` 不在 T26 的「會動到」清單內，但被修改了：公開頁開關改用 Astryx `Switch`（原生 checkbox 加上 `role="switch"`），所以斷言從 `toHaveAttribute("aria-checked", …)` 改成 `toBeChecked()`／`not.toBeChecked()`。兩者檢查的是同一件事，沒有刪除任何斷言或放寬條件，屬於換皮後必要的同步更新。

## T27 — 審查 1

**結果：PASS**

發現：嚴重 0、重要 0、細節 2

### 範圍
unstaged 的 10 個檔案：MediaWall.tsx、BoxscorePage.tsx/.css、LeaderboardsPage.tsx、PlayerPage.tsx、ReportPage.tsx、StandingsPage.tsx、public/PublicLeaguePage.tsx、PublicReportsPage.tsx、PublicReportPage.tsx。ReportPage.css 沒有改動。

`git diff --stat -- frontend/src/components` 只有 MediaWall.tsx（屬於 T27）。T25 共用元件、App.tsx、api/、lib/ 都沒有改動，也沒有 untracked 檔案。

### 指令與結果
- `grep -n 'components/ui/' <T27 9 個 tsx>`：沒有輸出，exit 1。驗收 1 ✅
- `npm run lint`：0 errors、11 warnings。只對 T27 檔案跑 eslint 有 2 個 warning，都是既有問題：
  - ReportPage 的 set-state-in-effect，已 staged 的版本就有。
  - PublicLayout 的 only-export-components，不是 T27 檔案。
- `npm run build`：✓ built in 2.01s
- `npm test`：12 files、82 tests 全過。驗收 3 ✅
- 後端 `ruff check app tests`：All checks passed。`pytest -q`：369 passed，使用 statscenter_rv_claude。
- 跑完 `git checkout -- '../fixtures/golden/*/scoreboard.png'`。fixtures 沒有 unstaged 變更。

### 功能比對（逐檔對照 staged 版本與工作目錄，比對 API 呼叫、handler、disabled 與 isLoading）
- **排行榜**：以下行為與原本一致：
  - 欄位排序：handleSort 與 aria-sort 保留，非排序欄在手機隱藏。
  - 賽季、球隊篩選：「current」「all」哨兵值照舊。
  - 合格門檻 Switch。
  - 打擊/投手切換：Button 改為 SegmentedControl，仍呼叫 switchMode。
  - 匯出 Excel：仍呼叫 downloadLeaderboardsExport，賽季未定時 isDisabled。
- **Boxscore**：
  - MVP 選單的 `isDisabled={saving || candidatesQuery.isLoading}` 保留。
  - 重開與作廢按鈕的 `isDisabled={busy}` 保留。
  - `no-print` 區塊數量前後都是 5，`@media print` 沒有改動。CSS 只換成 Astryx token，並附 fallback。
- **戰報**：
  - 儲存：isLoading 的語意與原本的 disabled 相同。
  - 發布：`isLoading={publishing}` 加上 `isDisabled={!!published_at}`，與原本的 disabled 條件相同。
- **積分榜儲存**：`isLoading={savingId===id}` 加上 `isDisabled={draft===current}`，與原本相同。
- **MediaWall**：
  - 上傳改用 FileInput，handleFileChange 改接收 `File|File[]|null`。
  - 外部連結仍是 `target="_blank" rel="noreferrer"`。
  - 隱藏、顯示、刪除的 handler 沒有改動。
- **公開頁三頁**：
  - fetch、queryKey 前後相同，沒有新增 useMe 或任何需要登入的 API。
  - 公開戰報列表的 `to=` 改成 Astryx `Link href=`。main.tsx 的 `LinkProvider component={RouterLink}` 會把它轉成 SPA 路由，不會整頁重載。

### 驗收 2（手動驗證）
這一項需要 coder 回報逐項的手動驗證結果。我能做的是靜態比對，結論是邏輯沒有回歸；我沒有實際在瀏覽器（含手機寬度）操作。

### 必修
無。

### 細節（不擋）
1. `frontend/src/components/MediaWall.tsx:62,66`：連結網址現在會先 `.trim()` 再送出。這是小小的行為改進，但超出「功能不變」的換皮範圍，提一下。
2. `frontend/src/components/MediaWall.tsx:156`：FileInput 是 `value={null}` 受控。原本用 `e.target.value=""` 讓使用者能連續上傳同一個檔案；換成 Astryx 後這點是否仍成立，請在手動驗證時順便試一次。


## T29 — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 1
- **審查範圍**：`frontend/` 未 staged 變更（移除 `src/components/ui/*`、`components.json`、`src/lib/utils.ts`；清理 `package.json`/`package-lock.json`、`src/index.css`、`src/main.tsx`、`index.html`、`public/manifest.webmanifest`、`public/sw.js`、`AppLayout.tsx`、`PublicLayout.tsx`、`scoreEntry/*` 無障礙／對比修正）以及未追蹤目錄 `handoff/screenshots/after/`。確認 `files/`、`範例圖/` 未被觸碰（repo 根目錄本無 `dawn-field.png`，`frontend/public/assets/dawn-field.png` 與 `backend/app/assets/dawn-field.png` 亦未更動）。

### 執行過的指令與結果

```bash
# 1. 檢查舊相依與 shadcn 殘留
grep -rn "components/ui\|radix-ui\|class-variance-authority\|next-themes\|tw-animate-css" frontend/src
# 結果：無任何結果 (exit 0)

# 2. 檢查換皮前後截圖清單一致性
diff -u <(ls -1 handoff/screenshots/before/ | sort) <(ls -1 handoff/screenshots/after/ | sort)
# 結果：完全一致（共 34 張 PNG：19 桌機 + 15 手機）(exit 0)

# 3. 前端 Lint
cd frontend && npm run lint
# 結果：0 errors, 6 warnings（較先前少 3 條來自已刪除 components/ui/* 的警告）(exit 0)

# 4. 前端型別檢查與建置
cd frontend && npm run build
# 結果：tsc -b && vite build 成功，✓ built in 2.03s (exit 0)
# 主產出：index-DrXn_MBG.js 1,684.42 kB (gzip 536.68 kB)、index--x_RtUHH.css 363.34 kB (gzip 59.68 kB)
# 對比 T24 基準（630.92 kB / gzip 187.84 kB；59.36 kB / gzip 10.96 kB）：JS gzip +348.84 kB、CSS gzip +48.72 kB；
# 對比 T28 清理前（1,787.62 kB；401.78 kB）：清理後減少約 103 kB JS 與 38 kB CSS。

# 5. 前端全套測試
cd frontend && npm test
# 結果：Test Files 12 passed (12), Tests 82 passed (82) (exit 0)

# 6. SPEC §7.4 瀏覽器端到端實測（Playwright，暫時 DB statscenter_rv_t29，桌機 1440x900 + 手機 390x844）
# 建立 statscenter_rv_t29 → alembic upgrade head → python -m app.db.seed → 起本機 uvicorn(:8129) + vite(:5129)
# 桌機 1440：/manifest.webmanifest + icons (200) → 登入 → 建比賽 T29-G1 → 成績輸入（含 Ghost #1 打序/打擊/投球/局數）→ 儲存 → 伺服器驗證 → 定稿 → Boxscore（顯示 Ghost #1）→ 撰寫並透過 ConfirmDialog 發布戰報 → 排行榜（無 Ghost）→ 戰績排名 → 球隊 → 球員頁 → OfflineBanner 離線/復線切換。0 pageerror、0 5xx、所有頁 overflowX=0px。
# 手機 390：登入、/games、/games/7/boxscore、/reports/1、/leaderboards、/standings、/teams、/players/1、/p/demo-league-a/reports、/p/demo-league-a/reports/1（顯示 Ghost #1）皆正常檢視且 overflowX=0px；/games/7/score-entry 正確被擋（導回 /games、無計分表）；/p/demo-league-a（開啟後）可正常閱讀但表格寬度造成整頁橫向溢出 458px（與換皮前一致，見細節 1）。
# 測試完畢已關閉兩台暫時伺服器並 DROP DATABASE statscenter_rv_t29。

# 7. 後端 Lint 與全套測試（確認零回歸）
cd backend && .venv/bin/ruff check app tests
# 結果：All checks passed! (exit 0)
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_agy && .venv/bin/pytest -q
# 結果：369 passed, 1 warning in 123.68s (exit 0)
cd backend && git checkout -- '../fixtures/golden/*/scoreboard.png'
# 結果：exit 0（僅還原重產 PNG）
```

### 驗收條件核對

1. **清理 shadcn 與舊相依（驗收 1）**：`src/components/ui/*`、`components.json`、`src/lib/utils.ts` 已刪除；`package.json` 已移除 `radix-ui`、`class-variance-authority`、`next-themes`、`tw-animate-css`、`clsx`、`tailwind-merge`（保留 `sonner` 供 PWA 更新提示與切換聯盟錯誤 toast，`main.tsx` 改直接 import）；`grep` 零結果。**符合**。
2. **移除清晨球場色票（驗收 2）**：`src/index.css` 已徹底移除清晨球場自訂 token 與舊 utility，`src/` 全掃描無殘留引用；`ScoreEntryPage.css` 新增的 `--color-on-warning-muted`、`--color-on-success-muted`、`--color-on-error-muted` 與 `PublicLayout.tsx` 的 `bg-card` 均確認定義於 Astryx 樣式表內。**符合**。
3. **換皮後截圖（驗收 3）**：`handoff/screenshots/after/` 34 張 PNG 檔名與 `before/` 完全一致，抽檢 `login-desktop`、`games-desktop`、`games-id-score-entry-desktop`、`games-id-boxscore-desktop`、`games-mobile`、`p-slug-mobile` 畫面均清晰完整。**符合**。
4. **文字對比與無障礙（驗收 4）**：T29 已補上計分表原生格 `aria-label`、狀態膠囊 `--color-on-*-muted` 對比 token 與 checkbox 儲存格 `min-width: 1.75rem`。Playwright 抽驗桌機與手機各頁可見文字對比（WCAG AA 4.5:1 / 大字 3:1）均無違規（僅 `/score-entry` 投手空白列佔位符「—」採 disabled 色 2.79:1，屬 WCAG 1.4.3 豁免之非啟用佔位符）。**符合**。
5. **PWA（驗收 5）**：`manifest.webmanifest` 與 `index.html` 的 `theme_color`／`background_color` 已更新為 Astryx 淺色主題；實測 manifest 與 192/512 圖示均回 200；`sw.js` 移除 `install` 的 `self.skipWaiting()` 讓「有新版本」提示能正常等待使用者點擊「立即更新」而不中斷計分；`OfflineBanner` 實測正常顯示／隱藏。**符合**。
6. **前端全套與產出大小（驗收 6）**：lint（0 errors）、build（2.03s）、test（12 檔 82 passed）全過，後端全套 369 passed。**符合**。
7. **§7.4 完整流程實測（驗收 7）**：Reviewer 已於本機獨立暫時 DB 以 Playwright 完成桌機 1440 全流程與手機 390 檢視／擋成績輸入實測，功能與預期一致。**符合**。

### 細節（nit）

1. `frontend/src/pages/public/PublicLeaguePage.tsx`（既有於換皮前，非 T29 引入）：手機 390 寬度開啟 `/p/:slug` 公開頁時，排行榜寬表格會撐寬整個頁面（`scrollWidth - clientWidth = 458px`，與 `before/p-slug-mobile.png` 行為相同）。文字仍可橫滑閱讀不影響功能；日後若想讓公開頁頁首不跟著橫滑，可在表格外層加 `overflow-x-auto`。


## T31 — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 0（沒有發現問題）
- **審查範圍**：新增 `backend/app/services/report_image.py`、`backend/tests/test_report_image_pregen.py`；修改 `backend/app/services/report_render.py`、`backend/app/api/reports.py`、`backend/app/api/games.py`、`backend/tests/conftest.py`、`backend/tests/test_super_admin_readonly.py`。確認未觸碰 `public.py`、migrations、`render.yaml` 與 `frontend/`。

### 執行過的指令與結果

```bash
# 1. Backend Lint
cd backend && .venv/bin/ruff check app tests
# 結果：All checks passed! (exit 0)

# 2. T31 指定測試套件（含實跑 Chromium 的 test_report_image.py 與 test_golden_dataset.py）
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_agy
.venv/bin/pytest -q tests/test_report_image_pregen.py tests/test_report_image.py tests/test_public_api.py tests/test_super_admin_readonly.py tests/test_score_entry.py tests/test_golden_dataset.py
# 結果：87 passed, 1 warning in 33.81s (exit 0)

# 3. 後端全套測試
cd backend && export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter_rv_agy && .venv/bin/pytest -q
# 結果：382 passed, 1 warning in 126.31s（改前 369 passed / 123.68s，無明顯變慢）(exit 0)

# 4. 僅還原重產的 golden PNG
cd backend && git checkout -- '../fixtures/golden/*/scoreboard.png'
# 結果：exit 0
```

### 驗收條件核對

1. **定稿後背景產圖（`report_image.py`、`games.py:666-671`、`test_finalize_pregenerates_image`）**：`finalize_game` 僅在 `db.commit()` 成功後以 `background_tasks.add_task(report_image.generate_report_image_job, game.id)` 排入；測試驗證定稿 200、`report_images` 寫入 1 列（`data_version` 與 `template_version` 吻合）、渲染 1 次，後續 `GET /games/{id}/report/image` 回 `cached: true` 且渲染次數仍為 1。**符合**。
2. **強制定稿（`test_forced_finalize_pregenerates_image`）**：檢核不過帶 `force: true` 定稿同樣觸發背景產圖並寫入正確 `data_version`。**符合**。
3. **不該排工作的情況（`test_no_job_when_needs_confirmation`、`test_no_job_on_idempotent_replay`）**：回 `needs_confirmation: true` 與同 `Idempotency-Key` 重送皆早於 `add_task` 返回，不排工作也不增加渲染次數；reopen／void 與錯誤分支皆未排工作。**符合**。
4. **背景失敗不影響定稿（`test_job_failure_does_not_affect_finalize`）**：渲染失敗與 Storage 存檔失敗兩分支均驗證定稿仍回 200、`status='final'`、`data_version` 加一、排行榜 MV 已更新、`report_images` 無新列、記有一筆含 `game_id` 的 `ERROR` log；之後 `GET .../report/image` 備援現場產圖（`cached: false`）正常。**符合**。
5. **重開再定稿（`test_refinalize_replaces_image`）**：第二次定稿後 `report_images` 維持 1 列、`data_version` 與 `url` 更新、舊檔已呼叫 `storage.delete`。**符合**。
6. **獨立 session 與確實關閉（`report_image.py:23,97-106`、`test_job_uses_own_session_and_closes_it`）**：透過模組級 `session_factory` 開新 session 並在 `finally: db.close()` 關閉；測試涵蓋成功與失敗兩分支，確認非 request session 且均已關閉。**符合**。
7. **渲染鎖序列化並發（`report_render.py:25,35-38`、`test_render_lock_serializes_concurrent_calls`）**：使用模組級 `threading.RLock()`（並於模組檔頭註明單一 worker 限制），實際渲染抽至 `_render`；6 執行緒並發測試驗證 `max_active == 1` 且全數回傳。**符合**。
8. **快取命中不渲染、不等鎖與鎖內重查（`report_image.py:30-65`）**：快取命中於拿鎖前直接回傳；拿鎖後對 `Game` 與 `ReportImage` 皆以 `.populate_existing()` 重查 DB（避免 identity map 舊值），非 `final` 拋 `ReportImageUnavailable`（端點轉 422、背景工作記 log 結束）；三項測試涵蓋快取命中、持鎖時命中立刻回傳、以及等鎖期間他人已產圖不重渲染。**符合**。
9. **既有行為與測試隔離（`conftest.py:37-44`、`test_super_admin_readonly.py:10,119`）**：`conftest.py` autouse fixture 預設將 `report_image.generate_report_image_job` 換成 no-op，`test_report_image_pregen.py` 再於 `job_sessions` fixture 換回真函式；`test_report_image.py`（5 案）、`test_golden_dataset.py`（實開 Chromium）與 `test_public_api.py` 零修改全過；`test_super_admin_readonly.py` 僅更新 monkeypatch 目標。**符合**。
10. **Lint 與全套回歸**：`ruff` 0 錯誤，後端全套 382 passed，無明顯變慢。**符合**。


## BL01 — 審查 1

- **結果**：FAIL
- **摘要**：發現：嚴重 0、重要 1、細節 3
- **審查範圍**：未追蹤新檔 `handoff/BL01_BASELINE.md`、`handoff/bl01/`（全部腳本與 `results/` 原始輸出）。
- **暫存區與修改檔案核對**：`git status --short` 確認暫存區僅有 T31 的 10 個檔（`backend/app/api/games.py`、`reports.py`、`services/report_image.py`、`report_render.py`、`tests/conftest.py`、`test_report_image_pregen.py`、`test_super_admin_readonly.py`、`handoff/REVIEW.md`、`SPEC.md`、`TASKS.md`），皆無未暫存改動；未改動 `backend/app`、`frontend/src`、既有測試、migration 或部署設定。
- **回退方法**：BL01 僅含未追蹤的報告與量測腳本／輸出，不影響程式碼或資料庫，無需程式回退。

### 執行過的指令與結果

```bash
# 1. 核對 git status 與暫存區
git status --short
# 結果：暫存區恰為 T31 的 10 個檔且無未暫存改動；BL01 僅為未追蹤檔 handoff/BL01_BASELINE.md 與 handoff/bl01/。

# 2. 交叉核對 handoff/bl01/results/ 原始輸出（finalize_*.json、mem_*.csv、baseline_tests.log、summary.md）
# 結果：測試通過數（後端 382、前端 82）、延遲表（off/on/on-slow 之 POST/GET/週期 p50/p95/max）、記憶體峰值（623/623/614 MB，根程序 107→125/126/119 MB，Chromium 上限 4）與 DB 連線峰值（15–16、idle in tx=15）皆與報告一致；
# 唯「開始阻塞的場次」原始資料全部 8 輪均為第 1–8 場快、第 9 場起阻塞（報告寫第 8 場起，見細節 1）。

# 3. 實跑既有測試基準腳本（審查時外部加 STORAGE_BACKEND=local 以防誤觸 backend/.env）
STORAGE_BACKEND=local bash handoff/bl01/run_tests.sh
# 結果（exit 0，耗時 2m17s）：
# - backend ruff：All checks passed! (real 0.03s)
# - backend pytest：382 passed, 1 warning in 126.70s (real 127.75s，與報告 126.7s 一致)
# - golden PNG：僅 01/06 兩張被改寫，腳本自動確認並還原；跑後 git status 無未暫存改動
# - frontend lint：0 errors, 8 warnings (real 2.01s)
# - frontend vitest：12 files, 82 passed (real 3.02s)
# - frontend build：built in 1.94s (real 3.53s)，index-DrXn_MBG.js 1,684.42 kB / gzip 536.68 kB

# 4. 獨立重現 §4.3（不碰 handoff/bl01/results/，建獨立暫時 DB statscenter_rv_bl01，起單程序 uvicorn，mock _render sleep 1.0s，連發 12 場 finalize，測畢關服務並 DROP DB）
# 結果：
# - game #1–#8：GET 4.2–52.4ms、POST 7.8–11.7ms、cycle 11.9–64.1ms（快速通過）
# - game #9–#12：GET 913.7–1005.8ms、POST 19.7–27.6ms、cycle 933.4–1031.4ms（每場卡住約 1 張渲染時間）
# - pg_stat_activity 峰值：DB_CONN_PEAK=15、IDLE_IN_TX_PEAK=15（滿池）
```

### 對 §4.3（開啟預產後連續定稿佔滿資料庫連線池）的獨立判斷

- **現象判定**：**100% 成立且已獨立重現**。
- **報告推測的原因**：**完全成立**，且直接核對原始碼後可精確補全整條因果鏈（三個環節疊加）：
  1. **Request 的 `get_db` 連線被迫等到背景工作結束才釋放，且處於 `idle in transaction`**：`backend/app/api/games.py:630` 的 `Depends(get_db)` 使用 FastAPI `0.139.2` 預設的 `scope="request"`（實查 `fastapi/dependencies/utils.py:669` 與 `fastapi/routing.py:133-138`），外層 `request_stack` 必須等 `await response(scope, receive, send)` 連同 Starlette `BackgroundTasks` 全部執行完畢才 teardown 並呼叫 `get_db()` 的 `finally: db.close()`。更關鍵的是 `games.py:666-667` 在 `db.commit()` 之後執行了 `db.refresh(game)`，在 `SessionLocal(autocommit=False)`（`backend/app/db/session.py:11`）下重新開啟了一條新的 DB 交易，使該連線在整個背景產圖期間一直留在 `idle in transaction`。
  2. **背景工作自己的 `SessionLocal()` 在拿到 `render_lock` 前就已借走第 2 條連線並開交易**：`backend/app/services/report_image.py:97-102` 一進入 `generate_report_image_job` 即建立新 session 並執行 `db.get(Game, game_id)` 與 `ensure_report_image` 的快取查詢，接著就握著這條 `idle in transaction` 連線卡在 `with report_render.render_lock:`（`:56`）排隊。`on` 組 `single` 階段（無並發單場）已測得 `db_conn_peak=2 (idle_in_tx=2)`，直接佐證 1 場定稿同時佔 2 條連線。
  3. **SQLAlchemy 預設連線池上限為 15**：`backend/app/db/session.py:10` 未設定 `pool_size`／`max_overflow`（預設 `5 + 10 = 15`）。因此前 7 場定稿佔走 14 條，第 8 場 `GET`＋`POST` 用到第 15 條快速回傳後也扣住第 15 條，從第 8 場的背景工作與**第 9 場**起的 `GET /games/{id}` 便全部卡在等待連線池。
- **後續修法建議（供 planner 規劃修復單，本次不動程式）**：兩處配合即可把等待期間的連線佔用降為 0——(a) `Depends(get_db, scope="function")`（或定稿不讓 `request_stack` 跨 `BackgroundTasks` 握連線）；(b) `generate_report_image_job` 先取得 `render_lock` 再開 DB session（或先查快取後關閉／rollback 連線再等鎖，且 Chromium 渲染期間不持交易）。

### 必修項目（Must-fix）

1. **[重要] `handoff/bl01/run_tests.sh:15,20,25` — 未隔離 `backend/.env` 且未強制 `STORAGE_BACKEND=local`，有讀取 `backend/.env` 並誤觸正式 Supabase Storage 的安全風險**
   - **怎麼會發生**：`run_tests.sh:15` 只 `export DATABASE_URL=...statscenter`，接著 `:20` 執行 `cd "$REPO/backend"` 並於該目錄跑 `.venv/bin/pytest`。因 `backend/app/core/config.py:8` 設了 `SettingsConfigDict(env_file=".env", extra="ignore")`，只要本機存在 `backend/.env`，`pydantic-settings` 仍會讀入未被環境變數覆蓋的其他設定（如 `STORAGE_BACKEND=supabase`、`SUPABASE_URL`、`SUPABASE_SERVICE_KEY`）。而 `backend/tests/test_report_image.py` 與 `backend/tests/test_media.py` 皆直接呼叫 `get_storage_backend()` 寫入／刪除檔案，若 `backend/.env` 指向正式環境 Supabase Storage，直接跑 `bash handoff/bl01/run_tests.sh` 就會讀到 `backend/.env` 並寫入正式 Storage。相較之下 `run_all.sh` 與 `_env.py:36-39` 有明確禁止在含 `.env` 的 `backend/` 目錄執行並強制 `STORAGE_BACKEND=local`，但 `run_tests.sh` 漏了這層保護。
   - **建議怎麼改**：在 `run_tests.sh` 跑 pytest 前明確加上 `export STORAGE_BACKEND=local`、`export MEDIA_LOCAL_DIR="$(mktemp -d -t bl01-test-media)"`（搭配 `trap` 清理）、`export JWT_SECRET="bl01-test-only"`，並比照 `run_all.sh` 在無 `.env` 的暫存工作目錄以 `PYTHONPATH="$REPO/backend" "$REPO/backend/.venv/bin/pytest" "$REPO/backend/tests" ...` 執行（`ruff` 仍可帶路徑 `$REPO/backend/app` `$REPO/backend/tests` 執行），確保完全不會讀到 `backend/.env`。

### 細節（nit，不影響 PASS）

1. **`handoff/BL01_BASELINE.md:12,139,143` — 連續定稿開始卡住的場次 off-by-one**：報告寫「前 7 場快、第 8 場起卡住」，但檢視 `finalize_on.json`（6 輪）與 `finalize_on-slow.json`（2 輪）共 8 輪原始輸出（以及我方獨立重現），全部 8 輪都是**第 1–8 場快（10–33ms）、從第 9 場（0-based index 8）起才卡住**（前 7 場佔 14 條，第 8 場借走第 15 條仍快速完成，第 9 場起才排隊）。建議修 `run_tests.sh` 時一併更正。
2. **`handoff/bl01/run_tests.sh:9,25,44,46,48,50` — 測試失敗時腳本仍回 exit 0**：使用 `set -uo pipefail`（無 `-e`）且末行是 `echo "wrote $OUT"`，任何測試步驟失敗都不會反映在腳本退出碼，且 `| tail -N` 會截掉失敗細節。建議捕捉各段退出碼，有失敗時以非 0 退出。
3. **`handoff/BL01_BASELINE.md` §7 — 未能量測項目可補「多記錄員並發 `POST /finalize`」**：目前 `consecutive`／`consecutive_fresh` 均為單一客戶端同步連發，未量測多使用者同時按下定稿時的 `REFRESH MATERIALIZED VIEW CONCURRENTLY` 鎖競爭與連線池尖峰，建議補列。

### 量測方法評估與未驗證事項

- **量測方法**：百分位採標準 nearest-rank（`summarize.py:15-17`）正確；`on-slow` 樣本數 `n=20`（1 輪）對極端值較敏感，報告已誠實標示；`consecutive` 呈雙峰分布（前 8 場快、後 12 場被卡），p50 落在受阻區間，與 §4.3 描述一致；`memwatch.py` 採 100ms 程序樹 RSS 加總（macOS），報告已明確區分其與 Linux 512MB cgroup 的差異，未誇大結論。
- **未驗證事項**：
  - 未重跑耗時約 10 分鐘的完整 `bash handoff/bl01/run_all.sh`（避免覆寫報告精確引用的 `handoff/bl01/results/` 原始數據；改以 100% 獨立的暫時庫實測驗證 §4.3 連線池滿載與第 9 場阻塞現象，並抽核全部原始輸出）。
  - 512MB Linux 容器內實際 cgroup 記憶體峰值、Render 0.1 CPU 單張渲染耗時、Linux `fonts-noto-cjk` 渲染與 Supabase 連線上限／網路延遲均仍待容器／staging 環境量測（報告 §7 已明列）。
- **需 Kris 決定事項**：
  1. 是否批准在本機安裝 Docker 或提供同規格 staging 環境／Render 後台記憶體指標，以完成 512MB 容器內 cgroup 峰值與真實渲染時間量測。
  2. 提供 Supabase 方案與連線池上限資訊（只讀），以評估 §4.3 連線池問題在正式環境的急迫性；並由 planner 決定是否立即針對 §4.3 與 OOM 風險另開戰報修復單。


## BL01 — 審查 2

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 0（沒有發現問題）
- **複審範圍**：`handoff/bl01/run_tests.sh`、`run_all.sh`、`_env.py`、`seed.py`、`measure.py`、`summarize.py`、`handoff/BL01_BASELINE.md`、`handoff/bl01/results/`（15 檔保留狀態）。
- **暫存區與修改檔案核對**：`git status --short` 確認暫存區仍精確只有 T31 的 10 個檔且無未暫存改動（僅 `handoff/REVIEW.md` 含審查紀錄追加）；未改動 `backend/app`、`frontend/src`、既有測試、migration 或部署設定。
- **回退方法**：BL01 僅含未追蹤的報告與量測腳本／輸出，不影響程式碼或資料庫，無需程式回退。

### 執行過的指令與結果

```bash
# 1. 負面安全測試（驗證連線前中止與防覆寫，並以 pg_stat_database 確認 statscenter 零交易變動）
# statscenter xact BEFORE: 341861
DATABASE_URL="postgresql+psycopg://postgres:postgres@localhost:5432/statscenter" bash handoff/bl01/run_tests.sh
# 結果：rc=2（連線前中止）
DATABASE_URL="postgresql+psycopg://postgres:postgres@192.0.2.1:5432/statscenter_bl01_test" bash handoff/bl01/run_tests.sh
# 結果：rc=2（連線前中止）
BL01_TEST_LOG="/Users/kris/statscenter/handoff/BL01_BASELINE.md" bash handoff/bl01/run_tests.sh
# 結果：rc=2（輸出檔已存在，不覆寫）
BL01_TEST_LOG="/Users/kris/statscenter/handoff/bl01/results/new.log" bash handoff/bl01/run_tests.sh
# 結果：rc=2（不可寫入 handoff/bl01/results/）
BL01_OUT="/Users/kris/statscenter/handoff/bl01/results/newdir" bash handoff/bl01/run_all.sh
# 結果：rc=2（不可寫入 handoff/bl01/results/）
# statscenter xact AFTER: 341861（零連線、零 DROP）

# 2. 實跑新版測試基準腳本
bash handoff/bl01/run_tests.sh
# 結果（exit 0，耗時 2m17s）：
# - 工作目錄：/var/folders/.../T/bl01-tests-work.yCx91cPZAV（無 .env）
# - 實際生效：STORAGE_BACKEND=local、MEDIA_LOCAL_DIR=/var/folders/.../T/bl01-tests-media.N86unWdCXY、資料庫=statscenter_bl01_test
# - backend-ruff：rc=0（0.03s，All checks passed!）
# - backend-pytest：rc=0（127.05s，382 passed, 1 warning in 126.10s）
# - golden：只還原被改寫的 2 個 PNG；其他未暫存改動（handoff/REVIEW.md）只列出未動
# - frontend-lint：rc=0（2.08s，0 errors, 8 warnings）
# - frontend-vitest：rc=0（3.52s，12 files, 82 passed）
# - frontend-build：rc=0（3.53s，built in 1.96s）
# - 完整 log：262 行寫入暫存目錄 /var/folders/.../T/bl01-tests.uUVceJ8gzY/baseline_tests.log
# - 結束清理：statscenter_bl01_test 已 DROP（psql 查無該庫），WORK 與 MEDIA 暫存目錄皆已刪除
```

### 複審驗收條件核對

1. **必修項目（已修正）**：`handoff/bl01/run_tests.sh:60-93` 改在 `mktemp` 建立的空工作目錄執行（檢查無 `.env`、以 `PYTHONPATH="$BACKEND"` 執行），強制 `STORAGE_BACKEND=local`、`MEDIA_LOCAL_DIR="$MEDIA"`、`JWT_SECRET="bl01-test-only"`，並在執行測試前透過 `app.core.config.get_settings()` 驗證實際生效值；跑後實證 `WORK` 與 `MEDIA` 均已清除。**符合**。
2. **專用資料庫與負面測試**：建立並於結束後 DROP `statscenter_bl01_test`；連線前以字串解析檢查 localhost 與庫名，實測指向 `statscenter` 與 `192.0.2.1` 均回 `rc=2` 且 `statscenter` 零連線／零交易增加。**符合**。
3. **輸出不覆寫**：`run_tests.sh` 與 `run_all.sh`（及 `_env.py:45-54`）預設輸出至新的 `mktemp` 目錄，拒絕覆寫既有檔案／目錄或寫入 `handoff/bl01/results/`，負面測試均回 `rc=2`。**符合**。
4. **原始量測保留**：`handoff/bl01/results/` 的 15 個檔案完整保留（14 個首次量測原檔時間戳仍為 12/18 23:19–23:28；`baseline_tests.log` 為 12/18 23:51 首審重跑版，報告 §1 與附錄皆已明載）。**符合**。
5. **失敗退出碼與完整 log**：`run_step` 完整寫入每段輸出至 log（實測 262 行），任一段非 0 記入 `FAILED` 並於末段 `exit 1`。**符合**。
6. **Golden PNG 還原範圍**：執行前確認無預存 PNG 改動，執行後僅針對被改寫的 `fixtures/golden/*/scoreboard.png` 路徑執行 `git checkout --`，不動其他未暫存檔案（如 `handoff/REVIEW.md`），無其他 git 寫入。**符合**。
7. **報告更正（`handoff/BL01_BASELINE.md`）**：摘要與 §4.3 已更正為第 1–8 場正常、第 9 場起卡住；§4.3 完整寫明三個環節；§7 補上「多位記錄員同時 `POST /finalize`」；512 MB 容器內實測仍明列於未能量測項目。**符合**。
8. **實跑新版 `run_tests.sh`**：退出碼 0、後端 382 passed、前端 82 passed、專用庫已 DROP。**符合**。
9. **暫存區與範圍**：暫存區僅 T31 的 10 個檔且未被改動，未碰任何應用程式碼、既有測試、migration 或部署設定。**符合**。

### 必修項目（Must-fix）

無。

### 未驗證事項

- 沿用審查 1：512 MB Linux 容器內 cgroup 記憶體峰值、Render 0.1 CPU 單張渲染時間、Linux 中文字型、Supabase 連線上限與網路延遲（已列於 `BL01_BASELINE.md` §7，需 Kris 決定是否提供 Docker／staging／Render 指標與 Supabase 連線上限資訊）。
- 本次複審未重跑耗時約 10 分鐘的完整 `run_all.sh`（首次 3 輪量測原始數據已保留於 `handoff/bl01/results/`，且已驗證 `run_all.sh` 與 `_env.py` 的輸出防護邏輯）。


## BL02 — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 2
- **審查範圍**：`frontend/src/pages/ScoreEntryPage.tsx`（未暫存差異）、`frontend/src/pages/ScoreEntryPage.test.tsx`（新檔，12 測例）、`handoff/bl02/`（`README.md`、`run_demo.sh`、`demo.py`、`checks.log`、`evidence/`）。
- **暫存區與修改檔案核對**：`git status --short` 確認暫存區仍精確只有 T31 的 10 個檔且無未暫存改動（僅 `handoff/REVIEW.md` 含審查紀錄追加）；未動 `frontend/src/pages/scoreEntry/*`、後端程式碼、migration 或部署設定，也未觸碰 `BL04` 相關檔案。
- **回退方法**：本任務僅修改單一前端檔案 `frontend/src/pages/ScoreEntryPage.tsx` 並新增測檔 `ScoreEntryPage.test.tsx` 與 `handoff/bl02/`，無資料庫或後端介面變更；若需回退，還原 `ScoreEntryPage.tsx` 並移除新測試檔即可。

### 執行過的指令與結果

```bash
# 1. 前端 Lint
cd frontend && npm run lint
# 結果：0 errors, 6 warnings（皆既有 react-refresh 警告）(exit 0)

# 2. 前端全套測試
cd frontend && npx vitest run
# 結果：Test Files 13 passed (13), Tests 94 passed (94)（含 ScoreEntryPage.test.tsx 12 passed）(exit 0)

# 3. 前端建置
cd frontend && npm run build
# 結果：tsc -b && vite build 成功，✓ built in 1.96s（index-BfCKJUDf.js 1,686.28 kB / gzip 537.69 kB）(exit 0)

# 4. 獨立重跑操作證據腳本（指定新暫存目錄，不覆寫 handoff/bl02/evidence/）
rm -rf /tmp/bl02-rv-verify && BL02_OUT=/tmp/bl02-rv-verify bash handoff/bl02/run_demo.sh
# 結果：exit 0；statscenter_bl02 建立 → 1280px（game 1）、768px（game 2）完整 6 步流程與 9 安對 8 安原值完賽 → 360px（game 3）導回 /games 且 0 寫入 → 自動 DROP statscenter_bl02。測畢已移除 /tmp/bl02-rv-verify 並以 psql 確認 statscenter_bl02 不存在。
```

### 驗收條件核對（第 1–9 條）

1. **免先驗證即可完賽**：`ScoreEntryPage.tsx:760-766` 將完賽按鈕條件改為 `isDisabled={readOnly || saving}`，不再受 `!validateResult?.ok` 限制。**符合**。
2. **先儲存全部再以最新 `data_version` 定稿**：`handleFinalize`（`:569-609`）先執行 `saveAll()` 依序送出 8 段 PUT，全部成功後檢查 `editSeqRef` 確認儲存期間無新修改，再呼叫 `fetchGame()` 比對版本無漂移後才送 `finalizeGame`。**符合**。
3. **`needs_confirmation` 一次列出所有差異與兩項操作**：`sendFinalize`（`:548-550`）取 `result.checks.filter((c) => !c.ok)` 一次列出全部未通過項目；Banner（`:787-818`）提供「返回編輯」與「保留現有紀錄並完賽」，後者以同一個 `attempt.version` 與 `attempt.key` 送 `force: true`（免填理由）。9 安對 8 安在單元測試與 Playwright 實跑皆驗證可返回或原值完賽，兩邊數字不變。**符合**。
4. **確認後再修改任一輸入使舊確認失效**：逐一查核頁面全部 12 個編輯 handler（打擊／投手欄位與背號、增減列、切換 Ghost 與選號、逐局得分、失誤）均呼叫 `markEdited()`（`:85-89`），清空 `confirmation` 與 `pendingFinalizeRef` 並遞增 `editSeqRef`，迫使下次完賽重跑完整儲存與檢查。**符合**。
5. **不可誤定稿（部分失敗、409、連點、重送同 key）**：`saveAll()` 任一段失敗即中止並於 `actionError` 標明失敗段落名稱，不呼叫 `finalizeGame`；`sendFinalize()` 或 `fetchGame()` 遇到 409／版本漂移走 `reloadAfterConflict()`（`:521-539`）清舊確認、重拉最新資料並重跑 `validateGame` 顯示新差異；連點有 `busyRef`＋`isLoading` 雙重保護；網路無回應時 `pendingFinalizeRef` 保留同一 `Idempotency-Key` 供重送。**符合**。
6. **權限不足、無效輸入、儲存失敗照舊處理**：403／422 於 `saveAll()` 或 `sendFinalize()` 直接顯示錯誤訊息並中止，不會被確認流程略過（已由 `partial save failure` 與 `permission denied on save` 測例覆蓋）。**符合**。
7. **原生表格、無自動平帳、不改成績數字**：`git diff -- frontend/src/pages/scoreEntry/` 為空，所有儲存格維持原生 `<input>`／`<select>`；`ScoreEntryPage.tsx` 無任何改寫或自動平帳邏輯。**符合**。
8. **測試覆蓋與有效性（唯讀推演）**：`ScoreEntryPage.test.tsx` 12 案覆蓋第 1–5 條與 403。唯讀推演三項核心測例確認拿掉對應實作即失敗：(1) 拿掉 `markEdited()` 中的 `setConfirmation(null)`／`pendingFinalizeRef.current = null` → `any edit after the prompt voids it`（`:210-226`）在 `:216`／`:220`／`:225` 皆會失敗；(2) 拿掉 `fetchGame` 與 `latest.data_version !== saved.version` 檢查（`:590-594`）→ `someone writes between our last save and finalize`（`:281-295`）在 `:294` `expect(m.finalizeGame).not.toHaveBeenCalled()` 會失敗；(3) 拿掉 `pendingFinalizeRef.current = attempt`（`:600`）→ `a finalize with no server answer`（`:325-344`）在 `:340` 與 `:342` 會失敗。前端 lint／vitest（94 passed）／build 全過。**符合**。
9. **操作證據**：`handoff/bl02/evidence/steps.md` 與抽檢截圖（`desktop-02.png`、`narrow768-02.png`、`mobile360-01.png`）與程式行為及請求順序（8 PUT → `finalize` `force=false` → 返回再點不重存同 key → 修改失效 → 重存 8 PUT → 新版本 `24`＋新 key `force=false` → 同版本同 key `force=true` → Boxscore 9 安／8 安不變）完全吻合，且實跑 `run_demo.sh` 完整重現。**符合**。

### 獨立判斷事項（a–d）

- **(a) 連點測例（`ScoreEntryPage.test.tsx:297-323`）有效性與補強**：
  - 原因確認：Testing Library 每次 `fireEvent.click(button)` 都會以 `act()` 同步 flush React 重繪，第 1 次點擊就已將 Astryx `<Button isLoading={finalizing}>` 轉為 `isBusyOnlyDisabled`，第 2 次點擊被按鈕元件直接攔截，尚未進入 `handleFinalize`／`handleConfirmFinalize` 的 `if (busyRef.current) return;`。
  - 判斷：作為端對端黑盒測例，它**有效驗證了使用者連點只會送出一次定稿的目前結果（UI 元件層）**，不構成 FAIL；但它沒有獨立覆蓋「React 尚未重繪前兩次同步點擊打進 handler 時由 `busyRef` 攔截」的路徑，列為**細節（nit）建議補強**（在同一個 `act()` 內連續兩次原生 `button.dispatchEvent(new MouseEvent("click", { bubbles: true }))` 即可真正釘住 `busyRef`）。
- **(b) 儲存後 `fetchGame()` 與本地推算版本比對（`ScoreEntryPage.tsx:590-594`）是否有漏洞**：
  - 核對後端 `backend/app/api/games.py` 所有寫入端點：全部 5 類成績寫入 PUT（`lineups`、`batting`、`pitching`、`innings`、`team-totals`）與 `finalize_game` 皆強制執行 `_require_current_version` 且嚴格單調 `game.data_version += 1`；`reopen_game` 與 `void_game` 雖不遞增 `data_version`，但改變 `status`（`void` 後 `finalize_game` 在 `:641` 直接回 409）。
  - 逐段時間窗口檢驗：(1) 兩次 PUT 之間他人寫入 → 下一個 PUT 帶舊版本必被後端回 409，`saveAll()` 中止不定稿；(2) 最後一個 PUT 後、`fetchGame()` 前他人寫入或定稿 → `latest.data_version !== saved.version` 觸發 `reloadAfterConflict()` 不定稿；(3) `fetchGame()` 後、`POST /finalize` 前他人寫入、定稿或作廢 → `POST /finalize` 帶舊版本或遇到 `status=="void"` 必被後端回 409 觸發 `reloadAfterConflict()` 不定稿。
  - 判斷：**沒有會漏判衝突而誤定稿的漏洞**；`fetchGame()` 比對與後端樂觀鎖共同形成完整防線（僅在最後一個 PUT 後恰被 `void` 時會多跑一趟 `POST /finalize` 才由後端回 409，同樣不會誤定稿）。
- **(c) 360 px 與 `RequireDesktop`**：
  - 已核對 `frontend/src/App.tsx:59-61`、`frontend/src/components/RequireDesktop.tsx:10-16`、`frontend/src/hooks/useIsDesktopWidth.ts:6`：`RequireDesktop` 以 `(min-width: 768px)` 作為門檻，小於 768 px 直接導回 `/games`。`mobile360-01.png` 與 `narrow768-*` 證據屬實、不算 BL02 缺失。**需 Kris 決定**：後續 BL03 驗收有寫「手機可操作」，請確認是否要放寬或解除計分頁的 `< 768px` 限制。
- **(d) 既有問題：`handleReopenAndReload`（`ScoreEntryPage.tsx:625-633`）呼叫 `reopenGame`**：
  - **屬實且為 BL02 之前即存在的既有程式**（BL02 僅將 `dataVersion` 換為 `dataVersionRef.current`）。
  - 風險分析：目前後端 `reopen_game`（`backend/app/api/games.py:687`）有 `_require_current_version` 檢查，發生 409 時前端 `dataVersionRef.current` 已落後於伺服器最新版本（特別是他人剛定稿還會再 `+1`），實務上該 `reopenGame` 呼叫多半會被後端 409 拒絕並被 `catch` 忽略；但「重新載入最新資料」按鈕不應送出寫入型的 `POST /reopen`，屬於危險設計。
  - BL02 影響：因按「完賽」現在會先跑 `saveAll()`，若在 `saveAll()` 的 8 個 PUT 途中遇到 409（`:478-479`），會開啟舊的 `conflict` 橫幅露出此按鈕（相較 `fetchGame()` 漂移與 `sendFinalize()` 409 均改走不呼叫 `reopenGame` 的 `reloadAfterConflict()`），使該舊按鈕多了一個觸發路徑。**建議另開獨立修復任務**移除 `reopenGame` 呼叫（改為純重載或統一走 `reloadAfterConflict()`）。

### 必修項目（Must-fix）

無。

### 細節（nit，不影響 PASS）

1. `frontend/src/pages/ScoreEntryPage.test.tsx:297-323`：兩個連點測例在 `fireEvent.click` 各自 `act()` flush 下已被 Astryx `Button isLoading` 攔截，未獨立測到 `busyRef` 同步鎖；建議於同一個 `act()` 內連續兩次 `button.dispatchEvent(new MouseEvent("click", { bubbles: true }))` 補強（詳見獨立判斷 a）。
2. `frontend/src/pages/ScoreEntryPage.tsx:478-479,625-633`：`saveAll()` 途中遇到 409 仍走舊的 `setConflict(true)` 與 `handleReopenAndReload`（含 `reopenGame` 呼叫），與定稿 409 的 `reloadAfterConflict()` 行為不一致；建議於後續另開修復任務統一移除 `reopenGame`（詳見獨立判斷 d）。

### 未驗證事項與需 Kris 決定事項

- **未驗證事項**：無本機阻礙；未於真實遠端／高延遲網路下測多人同時操作 409 競態（已以 mock 測例與端到端單人 Playwright 覆蓋）。
- **需 Kris 決定**：
  1. 計分頁目前的 `RequireDesktop`（`< 768px` 導回 `/games`）是否配合 BL03「手機可操作」調整或維持原樣。
  2. 是否另開小任務修正既有 `handleReopenAndReload` 在 409 重載時嘗試呼叫 `reopenGame` 的問題。

## BL04 — 審查 1

**結果：FAIL**（必修 1 項，修正量小）

發現：嚴重 0、重要 1、細節 5

### 審查範圍
只審 untracked 的 `handoff/BL04_DATA_CAPABILITY.md`，以及 `handoff/bl04/` 底下的 `_env.py`、`generate_dataset.py`、`dataset.json`、`README.md`。

對照依據：
- `handoff/BASEBALL_LIFE_TASKS.md` 的 BL04 列與「交接」段。
- `BASEBALL_LIFE_SPEC_v1.2.md` §3.1.2、§3.1.3、§3.4、§10.1、§14、§15.1。

不在範圍內的工作區改動是 BL02／BL03，沒有審、也沒有動：
- `backend/app/api/games.py`、`schemas/validate.py`、`services/game_validation.py`
- `frontend/src/api/types.ts`、`ScoreEntryPage.tsx`、`scoreEntry/ScoreEntryPage.css`
- `ScoreEntryPage.test.tsx`、`handoff/bl02/`

### 實跑指令與結果
1. **`statscenter_c2` 前後唯讀檢查**：用 `psql … -c "begin read only; select …; commit;"` 查 leagues、games、players、batting_lines、max(games.id)、audit_logs。
   - 前後都是 `2|6|18|54|79|6`，沒被動到。
2. **正常路徑**：`env -u DATABASE_URL backend/.venv/bin/python handoff/bl04/generate_dataset.py --verify-db`
   - exit 0，約 2.3 秒。
   - 新建 `statscenter_bl04_20261218T215053_7f7eb597`，alembic 跑到 head，結果 `verified_cases=15/15 ALL PASS`，最後清掉這個庫。
   - 實際生效值：`STORAGE_BACKEND=local`，`MEDIA_LOCAL_DIR` 指向暫存目錄，工作目錄不含 `.env`。
3. **負面測試**（全部在任何連線之前就中止，exit 2）：

   | 情境 | 指令或設定 | 結果 |
   |---|---|---|
   | 同名庫已存在 | 先自建 `"statscenter_bl04_20261219T000000_deadbeef"` 並寫入 canary 表（值 42），再帶 `BL04_DB_NAME=<同名>` 執行 | exit 2：「同名資料庫已存在，拒絕沿用或清空」；canary 仍為 42，庫沒被刪 |
   | 非本機主機 | `BL04_PG_HOST` 設為 `db.example.com`、`10.0.0.5`、`aws-0-ap.pooler.supabase.com` | 三次都 exit 2 |
   | 外部連線字串 | 傳入指向 `statscenter_c2` 的外部 `DATABASE_URL` | exit 2 |
   | 名稱格式不符 | `BL04_DB_NAME=statscenter_c2`、`statscenter_bl04_x` | 兩次都 exit 2 |
   | 密碼夾帶主機 | `BL04_PG_PASSWORD='x@evil.example:5432/postgres#'` | exit 2：「解析後主機非本機」 |

   - 第一次做同名測試時，我自己的 `CREATE DATABASE` 沒加引號，Postgres 把 `T` 轉成小寫，建出了不同名的庫，所以腳本正常建庫、驗證並只刪掉它自己的庫。這是我的測試設定錯誤，不是腳本問題。那個小寫庫已由我自行刪除，之後改用加引號的名稱重測，就是上表那一列。
   - 跑完後 `select count(*) from pg_database where datname ilike 'statscenter_bl04_%'` 為 0，沒有殘留。
4. **決定性**：在記憶體中跑 `build_dataset()`，與 `dataset.json` 逐位元組比對結果為 `IDENTICAL True`。沒有寫檔。
5. **暫存區**：`git diff --cached | shasum` 審查前後都是 `069a8985…`，仍是 10 個檔（T31）。BL04 只新增 untracked 的 `handoff/BL04_DATA_CAPABILITY.md` 與 `handoff/bl04/`。
6. 審查中產生的 `handoff/bl04/__pycache__/` 已移除，見細節 2。

### 逐項確認
1. **判定與程式對得上**：每一節都有抽查。
   - §1.1、§2.a：`models/game.py` 38-42、53-63、69-73、77-79、95-96、113-114、154、175-194、235-246。
   - §2.d：`roster.py:167-187`、`players.py:120-132`、`roster_snapshot.py:16-49,75-110`。
   - 其他：`games.py` 79-83、101、111-115、125-129、160-161、166-188（MVP 改動不遞增 `data_version`）、220-225、288-298、645-653；`boxscore.py` 23-36、150-162（R 取 `sum(batting.r)`）；`player_stats.py:200`；`schemas/batting.py:21`；`seasons.py`（只有 GET 與 POST）。
   - 行號全部對得上。`game_validation.py` 的行號（45、84、99、116-140、127）對應的是 staged 與 HEAD 版本；工作區已被 BL03 改動，行號不同，這不是 BL04 的錯。
2. **八種情況各一節**（§2.a–§2.h），每節都寫了現況、能否判定、證據與降級方式，並對應規格條文。✅
3. **出賽認定草案**（§3）：
   - R1（`pa>0`）與 R2（`outs`、`bf` 或任一投球計數 >0）符合 §14 的「面對打者或取得出局數」。
   - 只排入打線、全零或 Ghost 都判 UNKNOWN：不給出賽分、不累計缺賽、中斷缺賽連續性。
   - 確定缺賽需要當場可出賽名單，目前沒有，所以不觸發。
   - 沒有把「未知」當成零或當成缺賽。✅
   - 「經核實的代跑」（R3）預設關閉，交給 Kris 決定，屬保守做法。
4. **給 BL05／BL08／BL09 的建議**：
   - DEF、CTL、外野 ARM、MVP、缺賽退化、開賽時間、場序、賽季日期都預設關閉。
   - 一致性觀察窗在不可觀測時倍率為 1，素人出身流派降級為 1.0。
   - 都保守且可實作。✅（有一處除外，見必修 1）
5. **沒有新增記錄員必填欄位**：§4.1-3 的開季日期設定放在 life 設定、由聯盟管理員選填；§5 #8 的報到由隊長或球員選填。§5 的八項都只列問題與選項，沒有替 Kris 決定。✅
6. **dataset.json**：
   - 15 筆，a–h 都至少一筆，`case_id`、`player_key`、`team_key`、`code` 都穩定。
   - 聯盟、隊名、球員全是「BL04 試算合成聯盟」「合成紅隊」「合成紅01」等合成資料，email 用 `.invalid` 網域。
   - README 的對照表與案例一致。
   - 我自己推算了四筆，全部正確：
     - **A3**：逐局分數 4:3，客隊勝；客隊打者安打 5+4=9，主隊投手被安打 8；客隊打者得分 3+2=5，逐局 4。
     - **D1**：PRE 紅隊 2:0 勝、2 安；POST 藍隊 1:2 敗、1 安；合計 3 安。
     - **D2**：PRE 改成 1 安後合計 2 安。
     - **E3**：P_RED_07 `outs=0, bf=2` 判為投手出賽；P_RED_01 打擊 `pa=3`、投球 `outs=3`，屬二刀流，出賽只算 1 次。雙方投打數據互相吻合（被安打 1、四壞 1、三振 1、失分 1）。
7. **腳本安全**：
   - 名稱固定格式並帶隨機碼（`_env.py:31,40-43`）。
   - 連線前拒絕外部 `DATABASE_URL`、非本機主機與格式不符的名稱，組好 URL 後還會再解析一次（`_env.py:80-105`）。
   - 建庫前先查 `pg_database`，同名就 `fail`（`generate_dataset.py:964-972`）。
   - 只有 `db_created` 為真且名稱符合格式時，才 `DROP DATABASE … WITH (FORCE)`（`generate_dataset.py:1066-1070`）。
   - 整支腳本沒有 TRUNCATE、DELETE 或 DROP SCHEMA。
   - `config.py` 的 `env_file=".env"` 是相對於工作目錄，腳本已 `chdir` 到暫存目錄，讀不到 `backend/.env`；生效值也有在執行前核對。
   - 實跑結果見上。✅
8. **git**：見「實跑指令與結果」第 5 點。✅

### 必修
1. **同日場序的退路排序鍵與 §14 不符**（`handoff/BL04_DATA_CAPABILITY.md:140`、`handoff/bl04/generate_dataset.py:378`，即 `dataset.json:988-992` 的 `fallback_sort_key`）。
   - §14「時間基準」寫的是：「無法確定同日先後時**依 game_id 穩定排序**供屬性試算」。
   - 文件與資料集的退路鍵卻是 `(game_date, start_time NULLS LAST, game_id)`。
   - 在預設的 `reliable_start_time=not_recorded` 下，`start_time` 就是文件 §2.b 自己判定為「不可靠」的表定時間，卻仍被用來決定先後。同日一場有填、一場沒填時，結果會和 game_id 順序不同。
   - 這會讓 BL08 照 dataset 的 `expected` 實作出偏離規格的排序。
   - 請改成 `(game_date, game_id)`。如果認為表定時間應該參與排序，請列入 §5 讓 Kris 決定，不要直接寫進預設規則。

### 細節（不擋）
1. `handoff/BL04_DATA_CAPABILITY.md:78`：寫「全部 15 個輸入整數欄」，但括號內列了 16 個（含 `e`）。
2. `handoff/bl04/generate_dataset.py:941`：`import _env` 發生在第 980 行設定 `PYTHONDONTWRITEBYTECODE` 之前，所以 `--verify-db` 會在 `handoff/bl04/__pycache__/` 留下 `_env.cpython-313.pyc`。建議在檔頭設定 `sys.dont_write_bytecode = True`。審查前沒有這個目錄，我跑完後已自行移除。
3. `handoff/BL04_DATA_CAPABILITY.md:164`：「未列入當場出賽的賽事不進入序列」誤引 §14 原文「未列入**當時球隊**的賽事不進入序列」。原文說的是隊籍，不是出賽與否。
4. `handoff/bl04/generate_dataset.py:616`：E3 的 P_RED_01 `seq=2` 是 `bf=1, outs=3`，面對 1 人卻拿到 3 個出局，雖然可能發生但很罕見，容易讓 BL08 實作者誤解。建議改成 `bf=3` 並同步調整。
5. `handoff/BL04_DATA_CAPABILITY.md:286`：`batting_core` 預設 `complete`，依據是跨隊核對。但若兩隊都沒填，0=0 也能通過核對，這個預設仍是假設。建議在 §5 #3 註明「試辦前需向聯盟確認」。

### 未驗證事項
- `challenge_auto_award_allowed`、`ordering_reliable`、`start_time_reliable`、`counts_as_absence`、`reopened_game_included_in_settlement` 等旗標是宣告性的預期值，`--verify-db` 沒有實際驗證，要等 BL08、BL09 實作後才能驗。
- `game_validation.py` 的引用行號對應的是 staged 版本；BL03 完成後行號會變。
- 沒有連正式環境或 Supabase，也沒有讀 `backend/.env`。

### 回退方法
BL04 的交付物都是 untracked 新檔，沒有動到程式、migration 或既有測試。要回退，只要刪掉 `handoff/BL04_DATA_CAPABILITY.md` 與 `handoff/bl04/` 即可，對資料庫與其他任務沒有影響。

## BL04 — 審查 2

**結果：PASS**

發現：嚴重 0、重要 0、細節 1

### 審查範圍
只審 BL04 交付物：`handoff/BL04_DATA_CAPABILITY.md`，以及 `handoff/bl04/` 底下的 `_env.py`、`generate_dataset.py`、`dataset.json`、`README.md`。

工作區裡 BL03 的改動（game_validation、schemas、frontend/src、fixtures、handoff/bl03/、test_cross_check_fixture.py）都不在範圍內，沒有審也沒有動。

### 實跑指令與結果
1. **`statscenter_c2` 前後唯讀檢查**：`psql … -Atc "begin read only; select …; commit;"`，前後都是 `2|6|18|54|79|6`（leagues、games、players、batting_lines、max(games.id)、audit_logs）。
2. **正常路徑**：`env -u DATABASE_URL backend/.venv/bin/python handoff/bl04/generate_dataset.py --verify-db`
   - exit 0，結果 `verified_cases=15/15 ALL PASS`。
   - 暫存庫 `statscenter_bl04_20261218T215744_2be865b0` 跑完已清掉。
   - 實際生效值：`STORAGE_BACKEND=local`，`MEDIA_LOCAL_DIR` 指向暫存目錄，工作目錄不含 `.env`。
3. **負面測試**（全部 exit 2）：

   | 情境 | 指令或設定 | 結果 |
   |---|---|---|
   | 同名庫已存在 | 先自建 `"statscenter_bl04_20261219T000001_cafebabe"` 並寫入 canary 表（值 42），再帶 `BL04_DB_NAME=<同名>` 執行 | 拒絕；canary 仍為 42，之後我自行刪掉這個庫 |
   | 非本機主機 | `BL04_PG_HOST=db.example.com` | 拒絕 |
   | 外部連線字串 | 傳入指向 `statscenter_c2` 的外部 `DATABASE_URL` | 拒絕 |
   | 名稱格式不符 | `BL04_DB_NAME=statscenter_c2` | 拒絕 |

4. **殘留檢查**：
   - `statscenter_bl04_%` 資料庫數量為 0。
   - `handoff/bl04/` 底下沒有 `__pycache__/`（`--verify-db` 與我用 `-B` 在記憶體中重建都沒有產生）。
5. **決定性**：在記憶體中跑 `build_dataset()`，與 `dataset.json` 逐位元組比對結果為 `IDENTICAL True`。
6. **git**：
   - `git diff --cached | shasum` 是 `069a898549e1…`，與審查 1 相同。
   - BL04 只有 untracked 的 `handoff/BL04_DATA_CAPABILITY.md` 與 `handoff/bl04/`。
   - `_env.py` 的修改時間仍是 05:46，沒有被改動。
7. **安全防護沒有被弱化**：
   - 建庫前查 `pg_database` 並對同名 `fail`（`generate_dataset.py:969-974`）。
   - 只有 `db_created` 為真且名稱符合格式時才 DROP（`generate_dataset.py:1069-1073`）。
   - 整支腳本仍沒有 TRUNCATE、DROP SCHEMA 或 DELETE。
8. **其他觀察**：審查開始時本機還有 `statscenter_bl03_test`，審查結束時已經不在。這不是 BL04 腳本刪的：它的 DROP 只會對符合 `^statscenter_bl04_<ts>_<8hex>$` 格式的本次自建庫執行。我在這次審查中唯一的 DROP，是刪除我自建的 `…cafebabe` 測試庫。推測是 sc-coder 的 BL03 流程自行清理，請 sc-planner 向 sc-coder 確認。

### 複審項目
1. **必修 1（同日場序退路鍵）已修好。** ✅
   - 四處一致，都改成 `(game_date, game_id)`：
     - 文件：`BL04_DATA_CAPABILITY.md:140`
     - 腳本：`generate_dataset.py:380`
     - 資料集：`dataset.json:988-991`
     - README：`README.md:46`
   - C1 新增了 `fallback_ordered_sub_ids = [G2_CREATED_FIRST, G1_CREATED_SECOND]`，`--verify-db` 以 `(game_date, id)` 實際驗證（`generate_dataset.py:1336-1340`）。G2 先建立、`game_id` 較小，所以排在前面，結果正確。
   - 「一場有表定時間、一場沒有」的情況，資料集裡沒有對應案例，我依規則自行推算一例：同日兩場，`id=10` 沒有 `start_time`，`id=11` 表定 09:00。
     - 新的退路鍵排成 `[10, 11]`，符合 §14。
     - 舊的鍵（`start_time NULLS LAST`）會排成 `[11, 10]`，這正是審查 1 指出的偏差。
   - C2 在聯盟已確認開賽時間的設定（`league_with_verified_start_time_and_steals`）下用 `start_time` 排序，符合「確認可信時才用」的前提。
   - 表定 `start_time` 能否參與排序已列入 §5 #2（`BL04_DATA_CAPABILITY.md:335-338`），只列出選項 A 與 B，沒有替 Kris 決定。
2. **細節 1–5 都已修好。** ✅
   1. `BL04_DATA_CAPABILITY.md:78` 的欄位數已改成「16 個」。
   2. `generate_dataset.py:30` 已加上 `sys.dont_write_bytecode = True`，這次實跑沒有產生 `__pycache__`。
   3. `BL04_DATA_CAPABILITY.md:164` 已改成正確引用 §14 原文「未列入當時球隊的賽事不進入序列」，並註明指的是隊籍。
   4. E3（`generate_dataset.py:617-619`）改成 `bf=3`，客隊打擊同步改成 `ab=4`。我自己推算，雙方投打數據互相吻合：
      - 客隊打席 4+1=5，等於主隊投手面對打者 2+3=5。
      - 打數 4 等於投手打數 1+3；安打 1、四壞 1、三振 1、失分 1 雙方相同，也等於逐局客隊 1 分。
      - 出局數 4−1=3，等於主隊投手出局數 3。
      - 主隊打擊 3 打數、2 安、2 分，與客隊投手相同，也等於逐局 2 分；主隊以 2:1 勝，P_RED_01 記勝投。
      - 預期結果正確：P_RED_07 判為投手出賽；P_RED_01 二刀流、出賽只算 1 次，投球彙總為 `outs 3, bf 3, so 1`。
   5. `batting_core` 已註明「試辦前需向聯盟確認」（`BL04_DATA_CAPABILITY.md:286`），§5 #3（:340）也寫明 0=0 的風險。
3. **沒有帶進新問題。** ✅
   - 資料集仍是決定性的。
   - A3、D1、D2 的 `expected` 與審查 1 記錄的內容逐字相同。
   - 檔案大小增加 113 bytes，與「C1 移除一個排序鍵、新增 fallback_ordered_sub_ids，E3 增加 bf」的幅度相符。
4. **`--verify-db` 全部通過**，沒有殘留，`statscenter_c2` 沒被動到，安全防護沒有被弱化。✅
5. **暫存區沒被動到**，BL04 只改了自己的檔案。✅

### 必修
無。

### 細節（不擋）
1. `handoff/bl04/dataset.json`（C 類）：目前沒有「同日一場有表定 `start_time`、一場沒有」的案例，而這正是新舊排序鍵結果不同的情況。建議 BL08 接手時補一筆，以 `default_conservative` 斷言排序為 `(game_date, game_id)`，避免日後被改回去。

### 未驗證事項
- 挑戰授章、場序可靠、缺賽等宣告性旗標仍要等 BL08、BL09 實作後才能驗證，與審查 1 相同。
- 沒有連正式環境或 Supabase，也沒有讀 `backend/.env`。

### 回退方法
與審查 1 相同：刪掉 untracked 的 `handoff/BL04_DATA_CAPABILITY.md` 與 `handoff/bl04/` 即可，對資料庫與其他任務沒有影響。


## BL03 — 審查 1

- **結果**：PASS
- **摘要**：發現：嚴重 0、重要 0、細節 2
- **審查範圍**：
  - 後端：`backend/app/services/game_validation.py`、`backend/app/schemas/validate.py`、`backend/app/api/games.py`（未暫存 2 行差異）、新檔 `backend/tests/test_cross_check_fixture.py`
  - 共用測例：`fixtures/cross_checks/cases.json`
  - 前端：`frontend/src/api/types.ts`、`frontend/src/pages/ScoreEntryPage.tsx`、`ScoreEntryPage.test.tsx`、`frontend/src/pages/scoreEntry/`（`BattingGrid.tsx`、`PitchingGrid.tsx`、`LineScoreEntry.tsx`、`ScoreEntryPage.css`、新檔 `crossChecks.ts`、`CrossCheckList.tsx`、`crossChecks.test.ts`）
  - Golden：`fixtures/golden/` 下 8 個 `expected.json`
  - 操作證據：`handoff/bl03/`
- **暫存區與範圍核對**：`git diff --cached | shasum` 為 `069a898549e1fe0a529cf3247078ceff84886260`（維持 `069a8985` 開頭，T31 暫存區未受干擾）；未動 `BL04` 或進行中的 `BL08` 檔案。
- **回退方法**：無資料庫 migration 或破壞性 API 變更（`comparisons` 為向後相容新增欄位）。若需回退，還原上述未暫存檔案並移除 BL03 新增檔案（`test_cross_check_fixture.py`、`fixtures/cross_checks/`、`crossChecks.ts`、`CrossCheckList.tsx`、`crossChecks.test.ts`、`handoff/bl03/`）與 `expected.json` 變更即可。

### 執行過的指令與結果

```bash
# 1. 後端 Lint
cd backend && .venv/bin/ruff check app tests
# 結果：All checks passed! (exit 0)

# 2. 後端隔離全套測試（新建並自動 DROP statscenter_bl03_test，不讀 backend/.env，自動僅還原被改寫的 golden scoreboard.png）
bash handoff/bl03/run_backend_tests.sh
# 結果：394 passed, 1 warning in 130.30s（含 test_cross_check_fixture.py 12 passed）(exit 0)
# 跑後以 psql 確認 statscenter_bl03_test 不存在；僅還原 01/06 兩張 scoreboard.png，8 個 expected.json 保持審查狀態。

# 3. 程式化驗證 8 個 Golden expected.json 差異（比對 HEAD 與工作區 JSON）
# 結果：8/8 檔均僅新增 4 處 four_checks.checks[*].comparisons；剔除 comparisons 後與 HEAD 100% 完全一致，無任何既有數值／比分／統計／detail 文字變動或刪除。

# 4. 前端 Lint、測試與建置
cd frontend && npm run lint
# 結果：0 errors, 6 warnings（皆既有 react-refresh 警告）(exit 0)
cd frontend && npx vitest run
# 結果：Test Files 14 passed (14), Tests 109 passed (109)（含 ScoreEntryPage.test.tsx 17 案、crossChecks.test.ts 10 案）(exit 0)
cd frontend && npm run build
# 結果：tsc -b && vite build 成功，✓ built in 2.09s（index-B7k3wgyQ.js 1,690.33 kB / gzip 539.32 kB）(exit 0)

# 5. 獨立重跑操作證據腳本（寫到暫存目錄，不覆寫 handoff/bl03/evidence/）
rm -rf /tmp/bl03-rv-verify && BL03_OUT=/tmp/bl03-rv-verify bash handoff/bl03/run_demo.sh
# 結果：exit 0；完整重現 1280px（滑鼠）、768px（觸控 tap）全部 7 步流程與 360px 導回 /games（0 寫入），自動 DROP statscenter_bl03；測畢已清除 /tmp/bl03-rv-verify。
```

### 驗收條件核對（第 1–10 條）

1. **結構化核對資料與向後相容**：`schemas/validate.py` 新增 `CheckTotal`、`CheckComparison`、`ValidateCheck.comparisons`（預設 `[]`）；`game_validation.py` 四項攻守核對（安打、得分、三振、保送＋觸身）均輸出雙方 `side`/`team_id`/`team_name`/`role`/`fields`/`value`、`difference`（得分另含 `innings`、`innings_difference`），原有 `name`/`ok`/`detail` 內容不變。**符合**。
2. **條件式失誤提醒不變**：`game_validation.py:218-242` 的 `_check_errors_advisory` 邏輯未動且 `comparisons=[]`，已由 `test_errors_advisory_unchanged_and_has_no_comparisons` 驗證。**符合**。
3. **即時合計、定位與結構化確認提示**：`ScoreEntryPage.tsx:653-663,771-782` 即時顯示 8 組攻守合計與差額（免等伺服器）；`CrossCheckList.tsx` 提供點擊／鍵盤定位（`focusTotal()` 捲動並聚焦至目標欄第一個可編輯儲存格）；`confirmation` Banner（`:827-836`）改用結構化 `CrossCheckList` 列出未通過項目且支援定位不關閉提示，無結構資料（如失誤提醒或舊伺服器）則退回文字顯示。**符合**。
4. **共用測例與前後端演算法一致性**：`backend/tests/test_cross_check_fixture.py:21-23` 與 `frontend/src/pages/scoreEntry/crossChecks.test.ts:26-29` 確實讀取同一份 `fixtures/cross_checks/cases.json`（含全部相符、9 安對 8 安、多項不符、含 Ghost、全為零 5 案）。逐項比對邊緣規則：`countedBattingLines`／`countedPitchingLines`（`crossChecks.ts:89-99`）與 `buildLineupRows`／`buildPitchingLines`（`validation.ts:112-167`）篩選條件完全一致；Ghost 列、代打、多筆投手列、未填背號空白列、逐局得分 `null`（未打 X）前後端算法一致（見細節 2）。**符合**。
5. **不自動平帳、不改數字、不增必填、原生表格**：`BattingGrid`/`PitchingGrid`/`LineScoreEntry` 僅在既有原生 `<input type="number">` 加上 `data-locate`，維持原生 `<input>`／`<select>`；無自動平帳、無改成績數字、無新增必填欄；文案明寫「差異只表示兩邊合計不同，不代表哪一位球員記錯」。**符合**。
6. **狀態文字＋圖示、鍵盤可定位**：`CrossCheckList.tsx:16-18,54-61` 同時顯示 `✓ 相符`／`⚠ 不一致`；定位控制項為原生 `<button type="button">` 含明確 `aria-label` 與 `:focus-visible` 樣式。**符合**。
7. **768 px 觸控可用與 360 px 導回**：定位按鈕 `min-height: 44px`、`touch-action: manipulation`，實跑 `narrow768` 觸控 tap 與鍵盤 Enter 皆正確聚焦；`mobile360` 仍由既有 `RequireDesktop` 導回 `/games`。**符合**。
8. **BL02 細節 1 補強**：`ScoreEntryPage.test.tsx:300-337` 改用同一個 `act()` 內連發兩次原生 `MouseEvent("click")` 的 `nativeDoubleClick`（並新增「儲存＋完賽同瞬間雙點」測例），確實繞過 React 重繪直接釘住 `busyRef` 同步鎖。**符合**。
9. **測試全過**：後端 ruff 0 錯、全套 394 passed；前端 lint 0 錯 6 既有 warnings、vitest 109 passed、build 成功；BL02 全部 13 項測例持續通過。**符合**。
10. **操作證據**：`handoff/bl03/evidence/steps.md` 與抽檢截圖（`desktop-01.png`、`narrow768-05.png`）與程式行為一致，且我方獨立重跑 `run_demo.sh` 完整重現。**符合**。

### 獨立判斷事項（a–e）

- **(a) Golden 8 個 `expected.json` 變更檢查與恰當性**：
  - 程式化比對確認 8 個檔案**只有** `four_checks.checks[*].comparisons` 新增（每檔 4 處），所有既有分數、統計、名次、highlights、`name`、`ok`、`detail` 文字均零變動、零刪除。
  - 恰當性判斷：`backend/tests/golden/builder.py:250-275` 將 `expected.json` 定義為真實 API 回應的 golden-master snapshot（每次執行 golden test 會由 `write_golden_fixture` 直接寫出 API 回應），因此納入 `comparisons` 符合現有設計並能同步鎖住複雜賽局（15 人代打、Ghost 等）的結構化輸出；代價是每檔多 ~2.9 KB 的重複結構、未來改欄位名時 diff 較大。因已有 `test_cross_check_fixture.py` 專責釘住 schema，目前納入 Golden 可接受、不阻擋 PASS；若之後團隊希望 Golden diff 更精簡，可在 `builder.py` 選擇性過濾 `comparisons`。
- **(b) `backend/app/api/games.py` 兩行改動**：
  - 僅 `:621`（`validate_game`）與 `:646`（`finalize_game`）改呼叫 `ValidateCheck.from_check(c)`，為最小必要改動。
  - 與 T31 暫存區的差異位置（`:5`、`:35`、`:629`、`:668-670`）完全不重疊，不影響暫存區內容（`shasum` 維持 `069a8985`），Kris 之後可順利分開 commit T31 與 BL03。
- **(c) 回應變大對 512 MB 環境與定稿延遲的影響**：
  - 實測 `four_checks` JSON 由 `340 bytes` 增為 `3,227 bytes`（**+2,887 bytes / ~2.82 KB**），為固定常數大小（4 項 × 2 方向 = 8 組 `CheckComparison`，不隨球員數增長）；後端僅多 1 次按主鍵查 2 筆球隊名稱（`Team.id.in_([home_id, away_id])`）。對 512 MB 記憶體與定稿延遲無實質影響。
- **(d) `team_id`／`team_name` 跨聯盟與公開端點洩漏檢查**：
  - `validate_game` 與 `finalize_game` 皆透過 `_get_game_or_404(db, game_id, league_id)` 嚴格驗證該場屬於目前聯盟，主客隊 ID 亦於建比賽時驗證同聯盟，不會帶出他聯盟資料（見細節 1 防禦性建議）。
  - `grep` 確認 `backend/app/api/public.py` 與 `backend/app/schemas/public.py` 完全未引用 `ValidateCheck`、`game_validation` 或 `run_validation_checks`，不會將 `team_id` 間接輸出到公開端點。
- **(e) 30 人計分表每次按鍵即時重算是否造成卡頓**：
  - `computeCrossChecks` 對 30 人規模僅執行 ~140 次整數加法與建立 8 個小物件（< 0.1 ms），`CrossCheckList` 固定渲染 8 列 18 鈕；相較於既有 `ScoreEntryPage` 每次按鍵原就重繪整個 30 人表格，新增開銷微乎其微，不會造成輸入卡頓。

### 必修項目（Must-fix）

無。

### 細節（nit，不影響 PASS）

1. `backend/app/services/game_validation.py:251-253`：`db.query(Team.id, Team.name).filter(Team.id.in_([game.home_team_id, game.away_team_id]))` 依賴建比賽時的同聯盟不變量；若加上 `Team.league_id == game.league_id` 可多一層防禦深度。
2. `frontend/src/pages/scoreEntry/crossChecks.ts:93,98`：若使用者在未儲存前填入不存在於名單的背號（如 `"999"`），前端因僅檢查 `numberText.trim() !== ""` 會先計入即時合計，直到儲存才由後端 422 拒收；屬儲存前合理取捨，不影響存檔與定稿正確性。

### 未驗證事項

- 未於真實手機硬體觸控操作（已於 Playwright 768×1024 觸控 tap 模擬驗證；360 px 依既有 `RequireDesktop` 規則不開放，待 Kris 決定是否調整）。
- 未連正式環境或 Supabase，未讀 `backend/.env`。

## BL08 — 審查 1

**結果：FAIL**（必修 1 項，修正量小；其餘 14 項驗收條件通過）

發現：嚴重 0、重要 1、細節 5

### 審查範圍
BL08 新增的 untracked 檔案：
- `backend/app/life/__init__.py`、`capabilities.py`、`aggregation.py`
- `backend/tests/test_life_aggregation.py`
- `fixtures/life/bl04_dataset.json`
- `handoff/bl08/README.md`

對照依據：
- `BASEBALL_LIFE_TASKS.md` 的 BL08 列。
- `BASEBALL_LIFE_SPEC_v1.2.md` §14、§15.1。
- `BASEBALL_LIFE_DESIGN.md` §1。
- `BL04_DATA_CAPABILITY.md` §3、§4.1、§4.2。

不在範圍內、沒有審也沒有動的部分：
- BL05 的 `app/life/models.py`、`schemas.py`、`access.py`、`api.py`、`rulesets.py`、migration 0018、`life_helpers.py`、`test_life_core.py`，以及 `app/models/__init__.py`、`main.py`、`config.py` 的修改。
- BL02 與 BL03 的改動。

### 實跑指令與結果
1. **隔離執行**：用審查者自寫的腳本 `scratchpad/bl08/run_isolated.sh`，不在 repo 內。做法：
   - 新建 `statscenter_rv_bl08_<UTC時間>_<8hex>`，名稱先以 regex 檢查；建庫前查 `pg_database`，同名就退出。
   - 只有本次成功建立的庫才會被 `DROP … WITH (FORCE)`。
   - 在 `mktemp` 建立、不含 `.env` 的目錄執行，設 `STORAGE_BACKEND=local` 與暫存 `MEDIA_LOCAL_DIR`，加 `-p no:cacheprovider`。
   - 先確認實際生效值為 `local`、資料庫為本次暫存庫、`LIFE_ENABLED=False`。

   | 範圍 | 暫存庫 | 結果 |
   |---|---|---|
   | `tests/test_life_aggregation.py` | `…20261218T221202_4e07f576` | 10 passed，exit 0 |
   | 後端全套（同一次執行） | 同上 | **440 passed、1 failed**，exit 1 |
   | `-k "query_count or tenant"`，加查詢探針 | `…20261218T221453_c1027980` | 2 passed |

   - 全套唯一的失敗是 `test_super_admin_readonly.py::test_super_admin_cannot_write_league_endpoint[PUT-/api/v1/life/admin/settings]`：預期 403、實得 404。這條路由屬於 **BL05**（`app/life/api.py`，`LIFE_ENABLED` 關閉時回 404），**與 BL08 無關**，BL08 沒有新增任何路由。請 BL05 處理：在防護測試的路由清單排除 life 路由，或讓 life 路由在開關關閉時也回 403。
   - 兩個暫存庫都已刪除。審查結束時本機的資料庫為 `postgres, statscenter, statscenter_bl05_20261219061424_26754, statscenter_c2, statscenter_rv_agy, statscenter_rv_claude`。其中 `statscenter_bl05_…` 是 sc-coder 的庫，我沒有碰。`statscenter_c2` 唯讀檢查仍是 leagues 2、games 6。
2. **ruff**：`backend/.venv/bin/ruff check backend/app backend/tests`，All checks passed。
3. **fixtures**：跑全套之前與之後，對 `fixtures/**/*.json|png` 的 31 個檔案做 shasum，結果逐位元組相同。01 與 06 的 PNG 維持原本被改寫的狀態，沒有被還原。
4. **fixture 同步**：`cmp fixtures/life/bl04_dataset.json handoff/bl04/dataset.json` 結果相同。
5. **暫存區**：`git diff --cached | shasum` 審查前後都是 `069a898549e1…`。

### 驗收條件逐項判定
1. **只計 final**：✅
   - Query 1 以 `Game.status == "final"` 加上 `league_id`、`season_id` 過濾（`aggregation.py:488-496`）。
   - 測試建了 scheduled、in_progress、reopened、void、final 五場，只回傳 final。
2. **先分別加總再合併、沒有乘法重複**：✅
   - 打擊與投球是兩支獨立查詢（Q3 `:576-630`、Q4 `:674-715`），在 Python 裡分別以 `(game_id, player_id)` 累加，再取聯集合併（`:784-788,867-875`）。投球列不會 join 打擊列。
   - Q3 的 join 都是一對一，不會放大：
     - SeasonRoster 與 Position 以主鍵 join。
     - `BattingLine.lineup_id` 是 `unique=True`（`models/game.py:171-173`）。
   - 所以同一人同一場有 2 筆打序、2 筆打擊、2 筆投球時，各自精確相加。D01 測試斷言的是 `pa=6, outs=9, bf=10, so=5`，並且只有一筆 two_way 紀錄。
3. **歸人**：✅
   - 透過 `outerjoin(SeasonRoster, id==roster_id AND league AND season)` 歸人，沒有用 `status` 過濾（`:604-611,703-710`）。
   - `team_id` 取自當場的 `GameLineup.team_id` 或 `PitchingLine.team_id`。BL04-D1、D2 測試驗證了轉隊前後都歸到同一個 player_id，並各自保留紅隊與藍隊。
4. **Ghost**：✅ `roster_id IS NULL` 或 `ghost_no` 非空的列只計入 `ghost_*_rows`，不歸人（`:637-639,721-723`）。比分只讀 `game_innings`，Ghost 的數字不影響比分。
5. **投手未取出局**：✅ `outs>0`、`bf>0` 或任一投球計數大於 0，都算投手出賽（`:362-380`）。E3 測試驗證 `outs=0, bf=2` 判為 APPEARED。
6. **出賽三態**：✅
   - 只排入打線、全為零的列判為 UNKNOWN（`:415-421`）。
   - 只有 `game_available_roster == COMPLETE` **且**呼叫端提供名單**且**該人在此場完全沒有投打列時，才判為 ABSENT_VERIFIED；其餘情況都是 UNKNOWN（`:881-893`）。
   - 測試在預設設定下傳入名單，也斷言絕不出現 ABSENT_VERIFIED。
7. **可觀測標記與 BL04 §4.1 預設值**：✅ `LeagueCapabilities` 的 17 個鍵與預設值，逐項與 BL04 §4.1 的表相符（`capabilities.py:72-94`）。每筆結果都帶有該場的 `EventObservability`。
8. **攻守差額**：✅ 只做加總、不平帳。A3 測試驗證 9 安對 8 安保留原樣。
9. **正式比分**：✅
   - 只用 `SUM(game_innings)`，`home_runs` 為 NULL 時以 0 計（`:532-573`），不讀 boxscore，也不用 `BattingLine.r`。
   - 和局的 `winner_team_id` 是 None 加上 `is_tie=True`。
   - 有測試涵蓋主隊下半局未打（NULL）、刻意不一致的 `BattingLine.r`、和局。
   - 延長賽與提前結束都是逐局加總，邏輯上正確，但沒有專門的測試，見細節 3。
10. **排序鍵**：✅
    - `GameSortKey` 以 `(game_date, _time_guard, game_id)` 比較。沒有 `effective_start_time` 時，等同 `(game_date, game_id)`。
    - 只有同日群組內的每一場都同時開啟 `reliable_start_time` 與 `reliable_doubleheader_order`，**且**每場 `start_time` 都非空又互不相同時，才採用 start_time 並標 `ordering_reliable=True`（`:449-461`）。
    - 我自行推演「一場有表定時間、一場沒有」：`all_distinct_non_null` 為 False，退回 `(game_date, game_id)`，`ordering_reliable=False`。結果正確。
    - 測試涵蓋了：預設、只開一個開關、兩個都開、兩場時間相同。
11. **資料隔離**：✅
    - 每支查詢都有聯盟與賽季條件：
      - Q1：league、season、status。
      - Q2：`GameInning.league_id`，且 `game_id IN` Q1 的結果。
      - Q3：GameLineup、BattingLine、Position 都帶 league；SeasonRoster 帶 league 與 season。
      - Q4：PitchingLine 帶 league；SeasonRoster 帶 league 與 season。
      - Q5（MVP）：league、season。
    - team 與 player 表沒有被 join（隊伍取自列上的 `team_id`）。
    - 我推演了測試沒涵蓋的情境：
      - (a) `game_ids` 夾帶別的聯盟的場次：被 Q1 濾掉。
      - (b) 打序列的 `roster_id` 指向別的聯盟或別的賽季的 SeasonRoster：join 得到 NULL，該列被略過，不會外洩。但會無聲消失，見細節 2。
      - (c) `available_rosters_by_game` 傳入別的聯盟的 player_id：**沒有驗證**，該 id 會以本聯盟的 team_id 出現在結果裡，見細節 2。
12. **查詢次數固定**：✅
    - 固定 4 支 SQL：games、innings、lineups+batting、pitching。只有在 MVP 不在投打列時才會多 1 支。
    - 為了確認測試的量測有效，我寫了 pytest 探針 `scratchpad/bl08/bl08probe.py`，代理測試裡的 `event.listen`，計算測試自己的 listener 實際觸發幾次：1 場時觸發 4 次，20 場（600 筆紀錄）時也是 4 次。所以 `q_1 == q_20 == 4` 是真的量到，不是 0==0 的空斷言。
    - 我第一次看的輸出被 `head` 截斷，一度以為 listener 沒觸發；之後重跑完整輸出，確認有觸發。
13. **唯讀**：✅
    - `aggregation.py` 與 `capabilities.py` 只有 `db.execute(select…)`，沒有 add、flush、commit 或 DML。檔中的 `.add` 與 `.update` 都是 Python 的 set 與 dict 操作。
    - 測試斷言呼叫前後 `session.new`、`dirty`、`deleted` 都是空的。
14. **BL04 的 15 個案例**：✅
    - 逐案驗證，跳過的清單合理：`validation_ok`、`forced_finalized` 屬於完賽流程；授章、成長點數、缺賽累計、流派、封季屬於 BL09、BL13、BL14。
    - 聚合層該驗的都有驗：出賽狀態、basis、two_way、正式比分、team_result、Ghost 列數、`ordering_reliable`，以及 observability 的 DEF 與 CTL 為 False。
    - 有一點與資料集不同：G1 的兩人在 dataset 預期為 UNKNOWN，但聚合層在沒有名單時根本**不產生**他們的紀錄。測試改為斷言「沒有紀錄」，並另外斷言「傳入名單後為 UNKNOWN」。這個解讀合理，交給 BL09 的人需要知道：沒有紀錄就等於 UNKNOWN。
15. **設計文件 §1.1**：❌ 見必修 1。其餘符合：核心的 `app/api`、`app/services` 沒有 import `app.life`；BL08 沒有修改既有檔案，也沒有新增 migration、資料表或路由。

### 必修
1. **`backend/app/life/__init__.py:7-25` 違反設計文件 §1.1。**
   - §1.1 的表格明定這個檔案是「空檔（BL08）」，並規定「野球人生的程式不得被核心模組 import」，只允許 `app/models/__init__.py` 註冊 model 與 `app/main.py` 掛路由這兩個接點。
   - 但目前 `__init__.py` 在套件載入時就 import 了 `aggregation` 與 `capabilities`。結果是 BL05 的合法接點 `app/models/__init__.py:13`（`from app.life.models import …`）會順帶載入整個 BL08 聚合層。
   - 我在無 `.env` 的暫存目錄實測 `import app.models` 之後，`'app.life.aggregation' in sys.modules` 為 True。
   - `aggregation.py` 又會在 `app.models` 套件還沒初始化完成時 import `app.models.game` 與 `app.models.roster`，形成循環 import。目前只靠 BL05 把那一行「放最後」才剛好能運作。
   - 修法：
     - 把 `__init__.py` 改回空檔，最多只留 docstring。
     - `tests/test_life_aggregation.py:27-35` 改成 `from app.life.aggregation import …` 與 `from app.life.capabilities import …`。
     - 同步修改 `handoff/bl08/README.md` 的「對外介面」範例。

### 細節（不擋）
1. **輸出欄位給 BL09 的充足度**（獨立判斷 a）：
   - §15.1 每一列需要的原始數字都拿得到：
     - 打擊：`h, b2, b3, hr, rbi, bb, hp, sb, sh, sf, e`。
     - 投球：`so, h, bb, hp, bf, outs`。
     - 其他：`position_codes`、`is_mvp`、三安可由 `h>=3` 判斷、`team_result`、各事件的 `observability`。
   - 結構上缺的只有兩項，都屬於來源資料本身沒有，不是聚合層漏掉：
     - (i) 「外野」的守位分類：目前只有原始代碼，softball 的 `SF` 與自訂守位歸類仍待 BL04 §5 #5 決定。
     - (ii) 守備出場證據。
   - 建議交給 BL09 時註明：DEF 與外野 ARM 在試辦期本來就不可觀測。
2. **隔離的防禦面**（`aggregation.py:640-642,724-725,793-803`）：
   - roster 不屬於本聯盟或本賽季的打序或投球列會被**無聲略過**，沒有計入 Ghost，也沒有任何計數。建議加一個 `unattributed_rows` 計數，方便稽核。
   - `available_rosters_by_game` 的 player_id 沒有驗證是否屬於本聯盟（只驗了 team_id）。目前只有呼叫端自己傳錯才會出事，但建議驗證，或在 docstring 註明由呼叫端負責。
3. **`aggregation.py:547-573`**：final 場次如果沒有任何 `game_innings` 列，會被算成 0:0 和局（`is_tie=True`），只用 `has_innings=False` 區分，而這個旗標目前沒有測試、也沒有被用到。BL09 的賽後回顧卡會誤顯示「0:0 和局」。建議 `team_result` 在沒有 innings 時另給一個「未知」，或明確要求 BL09 先檢查 `official_score.has_innings`。另外延長賽與提前結束沒有專門測試，加總邏輯本身沒問題。
4. **程式量**（獨立判斷 b，`aggregation.py` 約 33KB）：
   - `_BattingAcc`、`_PitchingAcc` 加上手寫 `freeze()`（`:258-359`，約 100 行）與 frozen 版重複了每個欄位，可以改用 `dataclasses.replace` 或 `asdict` 縮短。
   - 投球的 `gs, cg, sho, is_save, is_hold, is_blown_save, is_save_opportunity` 在 §15.1 用不到。
   - `capabilities.py` 的 `as_dict` 與 `to_dict` 沒有任何呼叫；`from_mapping` 與 `is_observable` 只有測試在用。
   - `SeasonAggregationResult.records_for_*` 每次都是 O(n) 線性掃描。
   - 以上都不影響正確性，建議 BL09 接手時再一併精簡。
5. **記憶體**（獨立判斷 c）：
   - 整季一次載入：`Game` ORM 物件、4 支查詢的全部列，以及每人每場一筆 frozen dataclass（巢狀 2 個 aggregate 加共用的 observability）。
   - BL16 的 20 場 × 30 人（600 筆）估計在數 MB 以內，在 512MB 環境沒有風險。
   - 一季 200 場 × 40 人（約 8,000 筆）粗估 Python 物件約 20–40MB，也可承受。但如果和戰報 Chromium 程序同時跑在 512MB 的容器裡（見 BL01 的峰值），應避免在請求流程中做整季重算。
   - 建議 BL10 與 BL16：
     - (1) 用 `game_ids` 分批，以**完整的比賽日**為邊界（同日的場次不能拆開，否則 `ordering_reliable` 的群組判斷會失真），每批 30–50 場。
     - (2) 逐批計算後就釋放結果。
     - (3) 增量重算時只帶受影響的場次與同日場次。

### 未驗證事項
- 沒有在 512MB 容器實測記憶體峰值，細節 5 是估算。
- 全套的 1 個失敗屬於 BL05，需要等 BL05 修正後再確認全綠。
- 沒有連正式環境或 Supabase，也沒有讀 `backend/.env`。

### 回退方法
BL08 的檔案都是 untracked 新檔，沒有修改既有程式。回退時刪除以下檔案即可，沒有 migration 或資料需要還原：
- `backend/app/life/aggregation.py`
- `backend/app/life/capabilities.py`
- `backend/tests/test_life_aggregation.py`
- `fixtures/life/`
- `handoff/bl08/`

`backend/app/life/__init__.py` 改回空檔即可，不要刪除：BL05 也在同一個套件裡。

## BL08 — 審查 2

**結果：PASS**

發現：嚴重 0、重要 0、細節 1

### 審查範圍
這次改動的檔案：
- `backend/app/life/__init__.py`、`aggregation.py`
- `backend/tests/test_life_aggregation.py`（13 個測試）
- `handoff/bl08/README.md`

並回頭確認審查 1 通過的 14 條驗收仍成立。

`capabilities.py` 的修改時間是 06:03，早於審查 1 讀取與實跑的時間（06:12），所以內容就是審查 1 看過的版本，沒有被改動。

BL05 的進行中檔案與 `statscenter_bl05_*` 暫存庫不在範圍內，沒有審也沒有動。

### 實跑指令與結果
1. **import 實測**（`mktemp` 建立、不含 `.env` 的目錄，`env -u DATABASE_URL PYTHONPATH=backend python -c "import sys, app.models; …"`）：
   - `app.life.aggregation` 為 False，`app.life.capabilities` 為 False，`app.life.models` 為 True（BL05 的合法接點）。
   - 之後再 `import app.life.aggregation, app.main` 也正常，exit 0。
   - `app.life.models` 只 import `app.db.base`，循環 import 已經消失。
2. **隔離執行**：同審查 1，用審查者自寫的 `scratchpad/bl08/run_isolated.sh`。每次新建名稱唯一的 `statscenter_rv_bl08_<UTC>_<8hex>`，同名就退出，只刪自己成功建立的庫；在不含 `.env` 的暫存目錄執行，設 `STORAGE_BACKEND=local`，加 `-p no:cacheprovider`。

   | 範圍 | 暫存庫 | 結果 |
   |---|---|---|
   | `-k "query_count or tenant"`，加查詢探針 | `…20261218T222403_d70e9cd2` | 2 passed |
   | `tests/test_life_aggregation.py` | `…20261218T222411_9357a50a` | **13 passed** |
   | 後端全套（同一次執行） | 同上 | **446 passed、0 failed**，exit 0，與 sc-coder2 的回報一致 |

   兩個暫存庫都已刪除。
3. **ruff**：`backend/.venv/bin/ruff check backend/app backend/tests`，All checks passed。
4. **fixtures**：
   - 全套前後，`fixtures/**/*.json|png` 的 shasum 逐位元組相同。01 與 06 的 PNG 維持現狀，沒有還原。
   - `cmp fixtures/life/bl04_dataset.json handoff/bl04/dataset.json` 結果相同。
5. **環境**：
   - `statscenter_c2` 唯讀檢查仍是 leagues 2、games 6。
   - 審查結束時本機的資料庫為 `postgres, statscenter, statscenter_bl05_20261219062510_29531, statscenter_c2, statscenter_rv_agy, statscenter_rv_claude`。`bl05` 是 sc-coder 的庫，沒有碰。
   - `git diff --cached | shasum` 仍是 `069a898549e1…`。

### 複審項目
1. **必修 1（`__init__.py`）已修好。** ✅
   - `backend/app/life/__init__.py` 只剩一行 docstring。
   - 測試改成從子模組直接 import（`test_life_aggregation.py:31,37`）；README 的範例也已同步（`handoff/bl08/README.md:7,16-17`）。
   - 新增的 `test_importing_app_models_does_not_load_life_aggregation`（`:140-165`）用 subprocess 在乾淨直譯器裡驗證：暫存目錄、移除 `DATABASE_URL`、`PYTHONDONTWRITEBYTECODE`。
   - 這個測試是有效的：用審查 1 的舊版 `__init__.py` 跑，同一段程式會得到 True，測試就會失敗（審查 1 已實測過）。
2. **未歸屬列已改為計數。** ✅
   - 打序列或投球列的 roster 不屬於本聯盟或本賽季時，記入 `unattributed_batting_rows` 或 `unattributed_pitching_rows`，不歸人、也不計入 Ghost（`aggregation.py:657-662,743-748`）。
   - `available_rosters_by_game` 的 player_id 用一支 `select(Player.id).where(Player.league_id == league_id, Player.id.in_(…))` 驗證（`:832-837`）。不屬於本聯盟或不存在的 id 計入 `unattributed_available_roster_players`，不會出現在結果裡。
   - 只有在傳入名單時才多這 1 支查詢（`:817`，`if available_rosters_by_game:`）；沒傳名單時，探針量到仍是 4 支。
   - 新測試（`:1323-1393`）涵蓋：別的賽季的 roster 打序列與投球列各 1 筆、別的聯盟的球員、不存在的 id。斷言計數為 1、1、2，合計 4，結果只含合法的兩人。
3. **沒有 innings 的 final 場次已修好。** ✅
   - 現在是 `has_innings=False, is_tie=False, winner=None`，`result_for_team` 回傳新的 `TeamResult.UNKNOWN`（`:55-90,571-574`）。
   - 延長賽與提前結束的測試（`:1209-1320`）我自己推算過：
     - 延長賽：客隊逐局 1+0+1+0+1+0+0+0+2=5，主隊 0+2+0+1+0+0+0+0+1=4，客隊勝。
     - 提前結束：主隊 3+2+1+NULL=6，客隊 1+0+1+0=2，主隊勝。
   - 斷言都正確。
4. **README「給 BL09 的注意事項」四點都在且正確。** ✅（`README.md:50-55`）
   - (1) 沒有紀錄就視為 UNKNOWN。
   - (2) DEF 與外野 ARM 預設不可觀測、`e==0` 不等於零失誤、觀察窗倍率維持 1.0。
   - (3) 沒有 innings 時是 UNKNOWN，不可顯示成「0:0 和局」、也不發勝利成長。
   - (4) 以完整比賽日為邊界、每批 30–50 場分批，逐批釋放。
5. **沒有帶進新問題。** ✅
   - 審查 1 通過的 14 條仍然成立：
     - 查詢次數：探針顯示測試自己的 listener 在 1 場與 20 場時都觸發 4 次，量測仍然有效。
     - 唯讀：新增的程式碼只有 `select`，`.add` 都是 Python set 的操作。
     - 資料隔離：新的 Player 查詢有以 league 過濾。
     - BL04 的 15 個案例都包含在 13 個測試裡，全部通過。
   - fixture 逐位元組相同，`capabilities.py` 沒被改動。

### 必修
無。

### 細節（不擋）
1. `handoff/bl08/README.md:48` 寫「4–5 支 SQL」。但傳入 `available_rosters_by_game` 時會多 1 支球員驗證查詢，最多變成 6 支（4 支固定、MVP 1 支、名單驗證 1 支），仍是不隨場次或人數增加的常數。建議改成「4–6 支」。另外，同一個 player_id 如果在同一場同時出現在主客兩隊的名單裡，後列的隊伍會覆蓋前列（`aggregation.py:843-845`）。這只有呼叫端傳錯才會發生，可以在 docstring 註明。

### 未驗證事項
- 512MB 容器的記憶體峰值仍未實測，與審查 1 相同。
- 沒有連正式環境或 Supabase，也沒有讀 `backend/.env`。

### 回退方法
與審查 1 相同：刪除 `backend/app/life/aggregation.py`、`capabilities.py`、`backend/tests/test_life_aggregation.py`、`fixtures/life/`、`handoff/bl08/` 即可。`backend/app/life/__init__.py` 保留目前的空檔，BL05 也在使用這個套件。沒有 migration 或資料需要還原。

---

## BL05 — 審查 1

- **結果**：**FAIL**
- **發現**：嚴重 0、重要 1、細節 3
- **審查範圍（僅 BL05）**：
  - 新檔：`backend/app/life/models.py`、`backend/app/life/schemas.py`、`backend/app/life/access.py`、`backend/app/life/api.py`、`backend/app/life/rulesets.py`、`backend/app/migrations/versions/20261219_0018_life_core.py`、`backend/tests/life_helpers.py`、`backend/tests/test_life_core.py`、`backend/tests/test_life_migration.py`、`handoff/bl05/README.md`、`handoff/bl05/run_backend_tests.sh`、`handoff/bl05/checks.log`
  - 未暫存修改：`backend/app/models/__init__.py`、`backend/app/main.py`、`backend/app/core/config.py`、`backend/.env.example`
  - 排除：T31 暫存區（`git diff --cached | shasum` 維持 `069a898549e1fe0a529cf3247078ceff84886260`）、BL08 檔案（`backend/app/life/{__init__,capabilities,aggregation}.py`、`test_life_aggregation.py`、`fixtures/life/`、`handoff/bl08/`）、已通過的 BL02/BL03 改動、既有髒狀態的 `fixtures/golden/{01,06}*/scoreboard.png`。

### 實跑指令與結果

1. **安全檢查腳本後實跑兩次全套後端測試（`LIFE_ENABLED` 未設定與 `true`）**：
   - 先讀 `handoff/bl05/run_backend_tests.sh` 確認：自建唯一暫存庫 `statscenter_bl05_<ts>_<pid>` 且僅在 `CREATED=1` 時 DROP、`STORAGE_BACKEND=local`、在空 `mktemp` 目錄執行不讀 `backend/.env`、保留既有 `PRE_DIRTY` PNG 不誤還原、不覆寫 `handoff/bl05/` 證據檔。
   - `bash handoff/bl05/run_backend_tests.sh`（`LIFE_ENABLED=<unset>`）：`ruff rc=0`（`All checks passed!`），`pytest rc=0`（**446 passed, 1 warning in 144.45s**），暫存庫 `statscenter_bl05_20261219062510_29531` 已 DROP。
   - `LIFE_ENABLED=true bash handoff/bl05/run_backend_tests.sh`：`ruff rc=0`，`pytest rc=0`（**446 passed, 1 warning in 142.77s**），暫存庫 `statscenter_bl05_20261219062756_30187` 已 DROP。
2. **獨立驗證 migration 空庫／舊庫 `upgrade → downgrade → upgrade` 與 ORM 一致性**：
   - 自建暫存庫 `statscenter_rv_bl05_20261219062708_30019`（空工作目錄、`STORAGE_BACKEND=local`）：升至 `20261208_0017` → 寫入 `leagues/users/seasons/teams/players` 樣本列 → `upgrade head`（`20261219_0018`）→ 驗證 4 張 `life_*` 表皆啟用 RLS（`relrowsecurity=t, relforcerowsecurity=f`）、0 條 policy、樣本列不變、`alembic.autogenerate.compare_metadata(..., compare_type=True, compare_server_default=True)` 針對 `life_*` 回傳 `[]`（ORM 與 DDL 完全一致）→ `downgrade 20261208_0017`（4 張 `life_*` 表移除、樣本列不變）→ 再 `upgrade head` 成功 → DROP 暫存庫。
3. **核心隔離檢查**：
   - `grep -rn "app\.life" backend/app/`：除 `app/life/*` 外，僅 `app/models/__init__.py` 與 `app/main.py` 兩處接點；完賽、重開、作廢皆未呼叫 `life`。
   - 於空目錄執行 `python -c "import sys, app.models; print('agg_loaded:', 'app.life.aggregation' in sys.modules)"`：`agg_loaded: False`（僅載入 `app.life` 與 `app.life.models`）。
4. **規則集並發實測**：
   - 自建暫存庫 `statscenter_rv_bl05_race_20261219062832_30300`，以兩個獨立 SQLAlchemy `Session` 搭配 `threading.Barrier(2)` 同時呼叫 `create_ruleset_version(s, league_id, "R1")`：一條成功建出 v1，另一條丟出未處理的 `sqlalchemy.exc.IntegrityError`（`UniqueViolation: uq_life_rulesets_league_code_version`）；已 DROP 暫存庫。

### 逐項驗收結果

1. **預設關閉與判定順序**：PASS。`LIFE_ENABLED` 預設 `False`；路由層依序 `get_current_user`（401）→ `get_life_principal`（`super_admin` 403，即使全域關閉）→ `require_life_enabled`（全域關閉 404）→ `GET /life/me` 聯盟關閉時回 `200 {"enabled": false}`。全套測試在開關開／關下皆 446 passed。
2. **Migration `20261219_0018_life_core`**：PASS。`down_revision = "20261208_0017"`；只建 4 張 `life_*` 表與 1 個索引，不動既有結構／資料；`downgrade()` 只刪這 4 張表與索引；檔頭含 `How to revert` 與 `\copy` 備份指令；4 張表啟用 RLS 且無 policy（與 `20260903_0010` 一致）；`status` 用 `TEXT + CHECK`，無 PG enum；每張表皆有 `league_id FK leagues.id`；ORM 與 migration 零差異。
3. **同季同人唯一與同聯盟檢查**：PASS。DB 端有 `uq_life_characters_league_season_player(league_id, season_id, player_id)`；程式端 `access.py:99-107` `check_character_scope` 檢查 `season.league_id` 與 `player.league_id`。
4. **空庫與舊庫升級**：PASS（已實跑 `0017 → 0018 → 0017 → 0018` 及 `test_life_migration.py`）。
5. **`GET /life/me` 規格相符（設計文件 §2.3）**：PASS。所有狀態（401、403、404、聯盟關閉僅 `{"enabled": false}`、未綁定引導文案、已綁定無角／有角、`roll_log` 不外曝、無目前賽季回 `season: null`、跨聯盟 `season_id` 回 404、`latest_card: null`、`unread_count: 0`）皆一致。
6. **私人資料不外洩（§17.1 P01）與邊界檢查**：PASS。
   - 跨聯盟、撤銷／轉移 `players.user_id`（資料列保留、綁回同角色）、路由不接受 `player_id/user_id/character_id`、無 admin 代查路由且管理回應不含球員／角色資料，皆符合。
   - 邊界確認：停用帳號／停用會籍／停用聯盟皆由 `deps.py:47-62` 擋在 401；同帳號同聯盟多筆球員由既有唯一索引 `ux_players_league_user` 阻擋且 `.one_or_none()` 採 fail-closed；`Player.status == 'left'` 或 `Team.status == 'inactive'` 不會造成 500 或外洩他人資料（見下方細節 3）。
7. **聯盟開關管理端點**：PASS。僅該聯盟 `admin` 可讀寫，範圍取自 token；`power/user/super_admin` 回 403；不認得的能力鍵／值、非法時區、多餘欄位皆回 422 且不寫入；有實際差異才寫 `life_audit`，無變動不寫。
8. **規則集函式（`backend/app/life/rulesets.py`）**：**FAIL（見必修 1）**。版本遞增與唯一約束成立、能力快照為合併預設值後的完整 dict，但並發呼叫會丟出未處理的 `IntegrityError`。
9. **`Cache-Control: private, no-store`（錯誤回應漏帶之獨立判斷）**：不列必修，列為細節 1。理由：(a) 401/403/404/422 錯誤回應只含通用 `detail` 與 `code`，不含任何私人球員或角色資料；(b) 現行 `frontend/public/sw.js:75-83` 本來就無條件快取所有跨來源 GET 且不讀 `Cache-Control`，但在登入／登出／切換聯盟時會以 `CLEAR_API_CACHE` 清除 `RUNTIME_CACHE`，且排除 `/api/v1/life/` 快取已於設計文件 §3 指派給 BL07；(c) 依 RFC 9111 §3.5，帶 `Authorization` 的請求不會被共享快取儲存，瀏覽器在無 validator 時也不會啟發式快取 404。不致造成跨帳號洩漏，但修必修時建議順手補齊，以完全貼合設計文件 §2.3「回應一律帶 `Cache-Control: private, no-store`」。
10. **與核心隔離**：PASS。僅 `app/models/__init__.py` 與 `app/main.py` 兩處接點，四個既有檔案修改最小且不與 T31 暫存衝突，`import app.models` 不會載入 `app.life.aggregation`。
11. **授權測試有效性推演（唯讀）**：PASS。抽查 4 組核心授權測試：
    - `test_cross_league_same_account_sees_only_token_league`（`test_life_core.py:229-248`）：若 `bound_player` 拿掉 `Player.league_id == user.league_id`，同帳號雙聯盟會觸發 `MultipleResultsFound`（500）失敗；若 `resolve_season` 拿掉 `season.league_id != league_id`，傳入 B 聯盟 `season_id` 會回 200 而非 404 失敗。
    - `test_unbinding_hides_character_and_rebinding_restores_same_one`（`:268-295`）：若未即時查 `Player.user_id == user.id`，清掉或轉移 `user_id` 後仍會看到角色而失敗。
    - `test_admin_settings_forbidden_for_non_admin_roles`（`:358-365`）與 `test_super_admin_is_403_even_with_global_switch_off`（`:106-114`）：拿掉 `require_life_admin` 會讓 `power/user` 回 200；若將 `LIFE_ENABLED` 判斷提前於 `super_admin` 檢查，會回 404 而非 403（亦會觸發 `test_super_admin_readonly.py` 失敗）。
    - `test_other_users_character_never_appears_and_id_params_are_ignored`（`:298-315`）：若路由接受 `player_id/user_id` 覆蓋，回應比對立即失敗。
12. **全套實跑與 ruff**：PASS（`LIFE_ENABLED` 未設定與 `true` 均為 446 passed，ruff 0 error）。

### 必修項目（重要 1）

1. **`backend/app/life/rulesets.py:17-76`（`create_ruleset_version` 與 `current_ruleset` 並發呼叫丟出未處理 `IntegrityError`）**
   - 問題：`create_ruleset_version()` 以 `SELECT MAX(version)` 加 1 後直接 `INSERT`，未加交易鎖也未處理衝突；`current_ruleset()` 在聯盟尚未建立第 1 版時直接呼叫 `create_ruleset_version()`，沒有 `pg_advisory_xact_lock`／列鎖，也沒有 savepoint（`begin_nested()`）搭配捕捉 `IntegrityError` 重讀。
   - 實測重現：兩個獨立連線並發呼叫 `create_ruleset_version(db, league_id, "R1")` 時，第二條直接拋出未處理的 `sqlalchemy.exc.IntegrityError`（`uq_life_rulesets_league_code_version`）。同樣的交錯下，兩個請求在聯盟啟用初期同時呼叫 `current_ruleset()`（BL06 同時創角或 BL10 同時結算）也會讓其中一條交易 500 並進入 aborted 狀態。
   - 修法建議：對同一 `(league_id, code)` 在寫入／懶初始化前取得 PostgreSQL 交易級鎖（例如 `SELECT pg_advisory_xact_lock(hashtext('life_ruleset'), ...)` 或以兩個 int32 key 鎖 `(league_id, hashtext(code))`，或在鎖定 `leagues` 列後再查一次並寫入；`current_ruleset` 在取鎖後應重查 `effective`/`any_version` 避免重複建版），讓並發呼叫 `current_ruleset` 皆回傳同一筆 v1、並發呼叫 `create_ruleset_version` 依序產出 v1 與 v2 且不丟未處理例外。並於 `backend/tests/test_life_core.py` 補上兩個獨立 DB session 的並發測試。

### 細節（不擋，3）

1. **`backend/app/life/access.py:33-38`**：401/403/404/422 錯誤回應目前未帶 `Cache-Control: private, no-store`（`ApiError` 由 `api_error_handler` 回傳新建的 `JSONResponse`，不會繼承 `Response` 上的標頭）。雖無私人資料外洩風險，建議趁修必修時一併在 `/api/v1/life` 層補齊（例如針對 `/api/v1/life` 路徑加 middleware 或在 error handler 補標頭），以完全符合設計文件 §2.3。
2. **`backend/app/life/api.py:128-152`**：`put_admin_settings()` 在聯盟首次寫入（`settings is None`）時若兩位管理員同時送 PUT，第二筆會撞 PK `life_league_settings_pkey` 丟出未處理 `IntegrityError`。建議改為鎖列或 upsert／衝突重試，避免首次並發設定 500。
3. **`backend/app/life/access.py:73-80`**：`bound_player()` 未檢查 `Player.status`（`'active'` vs `'left'`）或 `Team.status`。對 BL05 唯讀 `GET /life/me` 不構成外洩或 500（離隊球員仍屬該聯盟且未解綁時看自己歷史角色屬合理行為），但建議在 BL06 創角前明確定義離隊球員是否允許開新角色。

### 獨立判斷與需 Kris 確認事項

#### (a) Migration `20261219_0018_life_core` 套用至正式庫（Supabase）之風險與須知
- **鎖表時間**：僅新建 4 張空表、1 個空表索引與開啟這 4 張表的 RLS，本身不掃描既有表資料。但因包含外鍵參照 `leagues(id)`、`users(id)`、`seasons(id)`、`players(id)`，PostgreSQL 在 `CREATE TABLE ... REFERENCES` 時會對這 4 張既有父表短暫取得 `SHARE ROW EXCLUSIVE` 鎖；若當下有長交易正在寫入這些表，migration 會排隊並連帶阻塞後續寫入。建議在非比賽時段執行，並先設 `lock_timeout`（例如 `5s`）避免卡住線上寫入。
- **RLS 與連線角色假設**：與 `20260903_0010` 完全一致（啟用 RLS、不設 policy、不加 `FORCE ROW LEVEL SECURITY`），PostgREST 的 `anon`/`authenticated` 無法讀寫這 4 張表，而以 table owner（Supabase `postgres`）連線的 FastAPI 不受影響。須注意：`alembic upgrade` 必須以與 FastAPI 相同的 owner 角色執行，否則非 owner 連線角色會被無 policy 的 RLS 擋成 0 筆。
- **Downgrade 與資料保留**：`alembic downgrade 20261208_0017` **不會**影響任何核心賽務表，但會**永久刪除** 4 張 `life_*` 表內所有資料（開關、規則集、角色、稽核）。若僅需緊急關閉功能而不丟試辦資料，應直接把環境變數 `LIFE_ENABLED` 設回 `false`（所有 `/api/v1/life/*` 即刻回 404），不要執行 `downgrade`；若確實要 `downgrade`，先依 migration 檔頭指示用 `\copy` 備份。

#### (b) 聯盟開關由該聯盟 `admin` 開啟的安全與營運疑慮（需 Kris 決定）
- 目前在 `LIFE_ENABLED=false` 時完全安全，任何聯盟 admin 都進不去。
- 但一旦正式環境為了單一聯盟試辦將 `LIFE_ENABLED` 切為 `true`，**其他未獲核准試辦的聯盟 admin 也能自行呼叫 `PUT /api/v1/life/admin/settings` 開啟功能**，在 512 MB 共用環境會帶來三個風險：(1) 非試辦聯盟湧入創角與後續 BL10 背景結算造成記憶體／DB 負載失控；(2) 未盤點資料品質的聯盟誤開不實的 `capabilities`；(3) 試辦期規則／資料仍可能重置，對未核准聯盟開放會造成使用者預期落差。
- **建議（供 Kris 決定）**：M1 封閉試辦期間，改由 `super_admin` 控制 `enabled` 開通（比照 `leagues.public_enabled` 放在 `/api/v1/admin/leagues/{league_id}`，亦不違反 `test_super_admin_readonly.py`），或加環境變數白名單（如 `LIFE_PILOT_LEAGUE_IDS`）；聯盟 `admin` 則保留調整 `timezone`/`capabilities` 或主動關閉的權限。

#### (c) `life_characters` 欄位是否足夠 BL06 使用
- **足夠，BL06 不需新增 migration**。`life_characters` 已有 `id`、`league_id`、`season_id`、`player_id`、`status`（`draft/active/archived`）、`version`（樂觀鎖）、`origin_code`、`lineage_code`、`roll_log`（JSONB）、`initial_attributes`（JSONB）、`activated_at`、`hidden`、`paused`、`created_at`、`updated_at` 與 `(league_id, season_id, player_id)` 唯一鍵。
- 創角草稿恢復、五顆骰結果、重擲次數（最多兩組）、配點狀態與單筆角色創角流程的 `Idempotency-Key` 紀錄皆可在同一列鎖定交易內寫入 `roll_log` JSONB（且 `POST /characters` 重送可藉由同 `(league_id, season_id, player_id)` 唯一鍵查回既有草稿並比對 `roll_log` 內的建立請求雜湊）。
- 後續若 BL10/BL13/M2 需要跨端點通用的冪等表（`life_idempotency_keys`）或若希望在 `life_characters` 額外存 nullable `ruleset_id` 欄位，皆可留到原訂的 BL10 migration 處理，不卡 BL06。

### 未驗證事項
- 未連線正式環境或 Supabase，未讀取 `backend/.env`。
- 未執行前端測試（BL05 未改動前端）。

### 回退方法
- 尚未套用至正式庫前：刪除 BL05 新增的 9 個程式／測試檔與 `handoff/bl05/`，並還原 `backend/app/models/__init__.py`、`backend/app/main.py`、`backend/app/core/config.py`、`backend/.env.example` 的未暫存修改即可。
- 若本機或測試庫已套用 migration：執行 `alembic downgrade 20261208_0017`（如須保留 `life_*` 資料，先依 migration 檔頭以 `\copy` 備份）。

---

## BL05 — 審查 2

- **結果**：**PASS**
- **發現**：嚴重 0、重要 0、細節 3
- **複審範圍**：
  - 修改檔案：`backend/app/life/rulesets.py`、`backend/app/life/access.py`、`backend/app/life/api.py`、`backend/app/life/schemas.py`、`backend/app/core/config.py`、`backend/.env.example`、`backend/app/main.py`、`backend/tests/test_life_core.py`、`backend/tests/life_helpers.py`、`handoff/bl05/{README.md,run_backend_tests.sh,checks.log}`
  - 確認未動：`backend/app/life/models.py`、`backend/app/migrations/versions/20261219_0018_life_core.py`、`backend/app/core/errors.py`、`backend/tests/test_super_admin_readonly.py`；暫存區雜湊 `git diff --cached | shasum` 維持 `069a898549e1fe0a529cf3247078ceff84886260`。

### 實跑指令與結果

1. **全套後端測試（兩種開關皆實跑）**：
   - 先讀 `handoff/bl05/run_backend_tests.sh` 確認參數路徑處理安全、仍新建唯一暫存庫 `statscenter_bl05_<ts>_<pid>`、`STORAGE_BACKEND=local`、空暫存目錄不讀 `backend/.env`、不覆寫既有證據檔與 `PRE_DIRTY` PNG。
   - `bash handoff/bl05/run_backend_tests.sh`（`LIFE_ENABLED=<unset>`）：`ruff rc=0`，`pytest rc=0`（**483 passed, 1 warning in 146.95s**），暫存庫 `statscenter_bl05_20261219064341_33186` 已 DROP。
   - `LIFE_ENABLED=true bash handoff/bl05/run_backend_tests.sh`：`ruff rc=0`，`pytest rc=0`（**483 passed, 1 warning in 149.51s**），暫存庫 `statscenter_bl05_20261219064630_33838` 已 DROP。
2. **獨立並發實測（新建暫存庫 `statscenter_rv_bl05_r2_*`、`statscenter_rv_bl05_flake_*`，結束均已 DROP）**：
   - 兩條獨立連線 + `threading.Barrier(2)` + `before_commit` hold 0.2s：
     - 並發 `current_ruleset(s, lg1)`：`[(1, 1), (1, 1)]`（同一筆第 1 版，無例外）；另連續重測 20 次均 `0/20` 失敗。
     - 並發 `create_ruleset_version(s, lg2, "R1")`：`[2, 1]`（依序產出第 1、2 版，無例外）。
     - 並發兩位 admin 首次 `put_admin_settings`（分別送 `enabled=True` 與 `timezone="Asia/Tokyo"`）：兩方皆成功無 500、最終列 `(True, 'Asia/Tokyo')` 不遺失任一方變更、`life_audit` 筆數 = `2`。
     - 極端時間交錯探測（模擬請求 A 取 `now=T0` 後被取 `now=T0+10ms` 的請求 B 搶先取鎖並寫入 v1）：請求 A 重查 `_effective(..., T0)` 會丟 `LookupError`（見細節 1）。
3. **獨立試辦名單繞過與一致回應實測（新建暫存庫 `statscenter_rv_bl05_bypass_*`，結束已 DROP）**：
   - 不在名單內 vs 聯盟開關關閉：`GET /api/v1/life/me` 兩者狀態碼（`200`）、回應內容（`{"enabled": false}`）、回應標頭（含 `Cache-Control: private, no-store`）逐位元組完全一致。
   - 已啟用（`enabled=True`）後移出名單，再送 `PUT {"enabled": true, "timezone": "Asia/Tokyo"}`：回 `403 forbidden`（帶 `private, no-store`），`timezone` 未被部分寫入、`life_audit` 為 `0`。
   - 帶 `?league_id=<獲准聯盟>` 查詢參數：仍以 token 聯盟判定，回 `403`；JSON body 塞 `league_id`：回 `422`（`extra="forbid"`）。
4. **Middleware 與核心隔離實測**：
   - 以獨立 `FastAPI` + `LifeNoStoreMiddleware` 驗證：`StreamingResponse` 與 `BackgroundTasks` 正常執行且標頭不受污染；`/api/v1/life` 帶 `private, no-store`；`/api/v1/lifestyle` 不受影響。
   - `grep -rn "app\.life" backend/app/` 僅 `app/models/__init__.py` 與 `app/main.py` 兩處核心接點；`import app.models` 回報 `agg_loaded: False`。

### 逐項複審結果

1. **必修 1（規則集並發）**：**PASS**。
   - `access.py:51-54` 使用 `pg_advisory_xact_lock(hashtextextended(:key, 0))`（64-bit 雜湊空間），前綴區分為 `life_rulesets:{league_id}:{code}` 與 `life_league_settings:{league_id}`，跨聯盟與跨用途皆不會碰撞。
   - **死結分析**：`put_admin_settings` 僅持有 `life_league_settings:{league_id}` 且不呼叫 `rulesets`；`create_ruleset_version` 僅持有 `life_rulesets:{league_id}:{code}` 並對 `life_league_settings` 做一般 MVCC `SELECT`（不取鎖），目前無任何交易同時持有兩把鎖，不存在死結循環。（提醒 BL15：若未來有單一交易需同時取兩把鎖，應固定順序為先 `life_league_settings` 後 `life_rulesets`。）
   - **並發測試有效性與清理**：`life_helpers.py:110-162` 以兩條獨立 `Session` + `Barrier(2)` + `before_commit` sleep 0.3s 確保交易真正重疊，且 `committed_league` 於 `finally:` 依外鍵順序清除所有測試資料（失敗時亦不殘留）。
2. **試辦名單（`LIFE_PILOT_LEAGUE_IDS`）**：**PASS**。
   - 預設空字串回 `frozenset()`（無聯盟獲准）；非整數／空項／負數／小數在 `Settings()` 啟動時即以清楚訊息 `ValidationError` 中止。
   - 不在名單時 `GET /life/me` 與聯盟關閉的狀態碼／內容／標頭完全相同；`PUT` 欲將 `enabled` 設為 `true`（含同時帶其他欄位或已開啟後被移出名單）一律 `403` 且零寫入、零 audit；只改 `timezone`/`capabilities` 或設 `enabled: false` 照常；`GET /life/admin/settings` 已帶 `pilot_allowed`。
   - 聯盟 ID 一律取自 token，無法以 query/body 繞過；判定順序仍維持 `401 → super_admin 403 → 全域關閉 404`；`test_super_admin_readonly.py` 未改。
3. **`Cache-Control: private, no-store`（細節 1）**：**PASS**。
   - `LifeNoStoreMiddleware`（`api.py:51-71`）採純 ASGI middleware（非 `BaseHTTPMiddleware`），對非 `/api/v1/life` 路徑為 O(1) 字串比對後直接透傳，不影響串流回應、背景工作、例外傳遞或效能；`/api/v1/life` 底下 200/401/403/404/405/422 皆帶 `private, no-store`，`/api/v1/lifestyle` 與其他路由不受影響；共用 `errors.py` 未改；`main.py` 改動最小且與 T31 無衝突。
4. **首次 PUT 並發（細節 2）**：**PASS**。
   - `api.py:166-172` 取 `life_league_settings:{league_id}` 鎖後以 `.populate_existing()` 重讀；已獨立實測兩位 admin 首次並發 PUT 不 500、雙方變更皆保留、audit 筆數正確；重送相同 payload 不多寫 audit。
5. **未帶進新問題**：**PASS**。`models.py` 與 `20261219_0018_life_core.py` 未變、ORM 與 DDL 維持一致、核心隔離與 P01 四類授權均仍通過。
6. **全套實跑與 ruff**：**PASS**（`LIFE_ENABLED` 未設定與 `true` 均為 483 passed，ruff 0 error）。

### 必修項目
無。

### 細節（不擋，3）

1. **`backend/app/life/rulesets.py:60-75`**：`current_ruleset()` 在取鎖前就固定了 `now = now or datetime.now(timezone.utc)`。若未來在有網路延遲的遠端 DB 上，兩個請求於新聯盟首毫秒同時進入，且較晚取 `now` 的請求搶先取得鎖並以較晚時間寫入 `v1.effective_at`，先取 `now` 的請求取鎖重查時會因 `effective_at > now` 而拋出 `LookupError`（已於獨立腳本重現，一般本機並發 20/20 不觸發）。不損資料、不建重複版且重試即癒，建議後續（如 BL09/BL10）在取鎖後若呼叫端未指定 `now` 則重新取一次 `datetime.now(timezone.utc)`。
2. **`backend/app/core/config.py:47-56`**：`_check_life_pilot_league_ids` 使用 `part.strip().isdigit()`，Python 對 Unicode 上標字元（如 `"²"`）會回 `True`，但 `life_pilot_league_ids` 轉 `int("²")` 會失敗。建議改為 `part.strip().isascii() and part.strip().isdigit()`。
3. **`handoff/bl05/README.md:108-109`**：檔案異動清單中 `main.py` 與 `config.py` 的一行摘要可補註 `LifeNoStoreMiddleware` 與 `LIFE_PILOT_LEAGUE_IDS`（內文各節已完整說明）。

### 未驗證事項
- 未連線正式環境或 Supabase，未讀取 `backend/.env`。
- 未執行前端測試（BL05 未改動前端）。

### 回退方法
- 緊急停用：將環境變數 `LIFE_ENABLED` 設為 `false`（或從 `LIFE_PILOT_LEAGUE_IDS` 移除目標聯盟）後重啟即可，資料完整保留，**勿用** `alembic downgrade` 停用。
- 程式碼回退：刪除 BL05 新增檔與 `handoff/bl05/`，還原 `backend/app/models/__init__.py`、`backend/app/main.py`、`backend/app/core/config.py`、`backend/.env.example` 的未暫存修改；若測試庫需降版則執行 `alembic downgrade 20261208_0017`（正式庫降版前須先以 `\copy` 備份）。

## BL09 — 審查 1

**結果：PASS**（沒有必修；有 2 項規格歧義需要 Kris 決定，不擋本任務）

發現：嚴重 0、重要 0、細節 4（另列需 Kris 決定 4 項）

### 審查範圍
BL09 新增的 untracked 檔案：
- `backend/app/life/engine.py`、`backend/app/life/r1_params.py`
- `backend/tests/test_life_engine.py`（17 個測試函式加上參數化，共 22 項）
- `handoff/bl09/README.md`

`aggregation.py`（06:19）與 `capabilities.py`（06:03）的修改時間和 BL08 審查 2 時相同，**沒有被改動**。

BL05 的進行中檔案與 `statscenter_bl05_*` 暫存庫不在範圍內，沒有審也沒有動。

### 實跑指令與結果
1. **隔離執行**：用審查者自寫的 `scratchpad/bl09/run_isolated.sh`，做法同 BL08：
   - 新建名稱唯一的 `statscenter_rv_bl09_<UTC>_<8hex>`，先以 regex 檢查名稱並確認不存在；只刪本次成功建立的庫。
   - 在不含 `.env` 的 `mktemp` 目錄執行，`STORAGE_BACKEND=local`，加 `-p no:cacheprovider`。

   | 範圍 | 暫存庫 | 結果 |
   |---|---|---|
   | `test_life_engine.py` + `test_life_aggregation.py` | `…20261218T224556_ce4580db` | **35 passed**（22 + 13） |
   | 後端全套（同一次執行） | 同上 | **483 passed、0 failed**，與 sc-coder2 的回報一致 |

   暫存庫跑完已刪除。
2. **ruff**：`backend/.venv/bin/ruff check backend/app backend/tests`，All checks passed。
3. **fixtures 與環境**：
   - 全套前後，`fixtures/**/*.json|png` 的 shasum 逐位元組相同。01 與 06 的 PNG 維持現狀，沒有還原。
   - `statscenter_c2` 唯讀檢查仍是 leagues 2、games 6。
   - `git diff --cached | shasum` 仍是 `069a898549e1…`。
4. **獨立重算**：用 `scratchpad/bl09/indep.py` 與 `compare.py`，在 repo 外。
   - `indep.py` 只依 SPEC §3.5、§15.1 與 DESIGN §4.2 的文字另外實作，**沒有 import engine**。
   - `compare.py` 把相同輸入的 `PlayerGameAggregate` 餵給 `simulate_character_season`，逐場逐屬性比對：base、一致性係數、流派權重、遞減係數、賽後值、是否截斷。
   - 執行時不連資料庫，`env -u DATABASE_URL`，在暫存目錄。
   - 以下 10 組情境**全部一致**（`engine==independent: True`）。

### 自行推導（算式為「賽前值 + 基礎值 × 一致性 × 流派 × 遞減 = 未捨入增量 → 賽後值」，道具倍率固定 1）

**情境 1｜規格算例**
- 條件：城市球場、打者世家，初始 POW 34、CON 42、EYE 37、SPD 32、DEF 30、ARM 30、CTL 30、STA 31；首戰輸球、2 安、1 次犧牲觸擊。
- POW 34+0.30×1×1.3×1=0.39 → **34.39**
- CON 42+(0.30+2×0.80+0.80)=2.70×1×1.3×1=3.51 → **45.51**
- EYE 37+0.30×1.3 → **37.39**
- SPD 32+0.30×1 → **32.30**
- DEF 30+0.30 → **30.30**（沒有守位證據，所以沒有 DEF 事件）
- ARM 30+0.30×0.8 → **30.24**
- CTL → **30.24**
- STA 31+(0.30+0.80+犧牲 0.80)=1.90×0.8=1.52 → **32.52**
- 改判為 1 安：CON 42+1.90×1.3=2.47 → **44.47**，其餘七項不變。
- 同一輸入跑兩次，`sim_a == sim_b`，`to_json_str()` 逐位元相同（測試 G01）。

**情境 2｜大場次**
- 條件：打者世家、初始全 30；贏球、4 安（1 支二壘打、1 支全壘打）、2 打點、3 保送加 1 觸身、3 盜壘、MVP；守位 SS、無失誤；所有能力開關都設為 complete。
- POW (0.30+0.05+長打取前兩筆 1.50+0.80+打點 0.80 計 1 次)=3.45×1.3=4.485 → **34.49**
- CON (0.35+安打上限 3 支 2.40+猛打賞 2.00)=4.75×1.3=6.175 → **36.18**（ROUND_HALF_UP）
- EYE (0.35+保送觸身上限 2 次 1.60)=1.95×1.3=2.535 → **32.54**
- SPD (0.35+盜壘上限 2 次 2.00)=2.35×1 → **32.35**
- DEF (0.35+0.80)=1.15 → **31.15**
- ARM 與 CTL 0.35×0.8=0.28 → **30.28**
- STA (0.30+0.80+0.05+0.20+MVP 2.00)=3.35×0.8=2.68 → **32.68**
- 每一項的次數上限都有生效：安打 3、長打 2、打點 1、保送觸身 2、盜壘 2。

**情境 3｜投打兼任**
- 條件：初始全 30、輸球；2 安、投 7 個出局、4 次三振、面對 9 人、0 四死球、被 1 安，守位 P。
- 基礎值：CON 1.90；POW、EYE、SPD 各 0.30；DEF 1.10（有投球，算守備證據）；ARM 0.30+三振上限 3 次 2.40=2.70；CTL 0.30+1.00=1.30；STA 0.30+0.80+7÷3 取 2 單位×0.80=2.70。
- 投手世家：CON 1.90×0.8 → **31.52**，POW、EYE → **30.24**，SPD → **30.30**，DEF → **31.10**，ARM 2.70×1.3 → **33.51**，CTL 1.30×1.3 → **31.69**，STA → **33.51**。
- 二刀流（全部 ×1）：CON **31.90**，POW、EYE、SPD **30.30**，DEF **31.10**，ARM **32.70**，CTL **31.30**，STA **32.70**。

**情境 4｜CON 79.50 跨過 80**
- 二刀流（上限 85），每場 4 安：
  - 第 1 場賽前 79.50 屬 60–80 階，遞減 0.6：79.50+4.70×1×1×0.6=2.82 → **82.32**（同一場仍用舊階）。
  - 第 2 場賽前 82.32，遞減 0.3、門檻 2，但觀察窗不足 5 場，所以係數為 1：+1.41 → **83.73**。
  - 第 3 場：83.73+1.41=85.14，**截斷成 85.00，`was_capped=True`**。
- 打者世家：79.50+4.70×1.3×0.6=3.666 → **83.17**，接著 83.17+1.833 → **85.00**，再接著 → **86.83**（上限 99，沒有截斷）。

**情境 5｜素人出身**
- 條件：凍結賽季 2026-04-01 至 06-29，共 90 天，每段 30 天；三段各打一場相同的比賽（1 安、輸球）。
- 前段（04-10）：CON 1.10×0.7 → **30.77**，其餘 0.30×0.7 → 30.21，phase 為 `early`。
- 中段（05-15）：×1 → **31.10**，phase 為 `middle`。
- 後段（06-20）：×1.5 → **31.65**，phase 為 `late`。
- `season_frozen_dates` 不是 complete 時，後段那場也是 ×1 → **31.10**，phase 為 `fallback_flat`。

**情境 6｜一致性多場**
- 條件：SPD 82、EYE 65、ARM 65、CON 70、STA 81，打 8 場。
- 引擎與我的獨立實作每場都一致：
  - SPD：五場命中 1 次 → 0.3；命中 2 次 → 1.0。
  - EYE：五場零保送 → 0.3。
  - CON 與 STA：5/5 → 1.5。
- 此外驗證了：試辦預設下 SPD 與 POW 不可觀測，觀察窗是 0/0，係數固定 1.0。

### 驗收條件逐項判定
1. **規格算例**：✅ 45.51 與 44.47 正確，且輸出逐位元相同（情境 1、`test_g01`）。
2. **§15.1 每一列與次數上限**：✅
   - 程式位置 `engine.py:447-697`，逐列對照：出賽 0.30 加 STA 0.80；勝 0.05 加 STA 0.20；安打 0.80 上限 3；長打 0.80、1.00、1.50 取前 2 筆；打點計 1 次；保送觸身上限 2；盜壘 1.00 上限 2；DEF 0.80；三振 0.80 上限 3；外野 0.80 上限 1；CTL（面對 ≥3、四死 0、被安打 ≤1）1.00；每 3 個出局 0.80 上限 3；犧牲打 CON 與 STA 各 0.80、合計上限 2；猛打賞 2.00；MVP 2.00。
   - 都有測試（`test_all_section_15_1_events_and_per_game_caps`），情境 2、3 的獨立推算也一致。
3. **階梯**：✅ 遞減係數與門檻都用賽前值選階（`:351-364,1048,1063`），59.99、60、79.99、80 都有測試，同一場跨階仍用舊階（情境 4）。
4. **上限**：✅ 二刀流 85、其餘 99，先套上限再捨入，並有 `was_capped` 標示（`:1069-1071`、情境 4）。
5. **一致性觀察窗**：✅
   - 觀察窗包含本場、只計已出賽且可觀測的場次、只取最近 5 場。少於 5 場、門檻為 0 或本場不可觀測時係數為 1；其餘先比兩倍門檻、再比門檻。
   - 專項事件命中不含通用出賽、勝利與 MVP；STA 把出賽視為命中（`:701-731,1037-1055`）。
   - 試辦預設下 DEF、SPD、POW、CTL 不可觀測，觀察窗為 0/0、係數為 1，不會掉到 0.3（情境 6）。
   - 但「可觀測」是以**聯盟能力**判定，不是以**本人當場有沒有機會**判定，見需 Kris 決定 #1。
6. **犧牲打**：✅ CON 與 STA 都給，輸球照給，其他屬性沒有任何扣減（測試加情境 1）。
7. **缺賽**：✅
   - 只有 `absent_verified` 且能力開關開啟時才累計；第 3 場起 STA −1、其餘 −0.5，不乘任何係數；下限是 `max(初始, 高點×0.85)`。
   - 未知會中斷連續計數，出賽會清零，且不補回已扣的值。能力開關關閉時重設為 0，永遠不會觸發（`:882-1018`）。
   - G03 與規格算例（初始 42、峰值 60、目前 51.20，扣到 51）都有測試。
8. **趨勢**：✅ 比較不重疊的前 10 場與近 5 場，前期命中率 ≥40%、降幅 ≥30pp 才列為候選，每 5 場最多一次；`trial_only=True`，不改任何屬性值（`:1106-1136`）。
9. **創角時間**：✅ 沒有可信開賽時間時，比較聯盟時區的日期，晚於創角日才計；有可信開賽時間時比較時分。創角前的場次仍輸出 `BEFORE_ACTIVATION` 明細（`:337-348,824-850`）。
10. **能力開關**：✅ 開關不是 complete 的事件，會以 `SkippedEventDetail(code, league_not_recorded)` 標示跳過，不算失敗。
11. **明細完整**：✅ `AttributeGameDetail` 含 events（代碼、次數、基礎值）、各倍率、未捨入與實際增量、賽前賽後值、本季高點、上限與下限旗標；場次層級帶 `ruleset_code="R1"`、`params_version="r1.v1"`、`data_version`；`R1Params.to_json_dict()` 與 `from_json_dict()` 可以互相還原。
12. **沒有文案**：✅ 只輸出代碼與數字，例如 `absence_adjustment`、`league_not_recorded`，沒有貶損字眼。
13. **BL04 旗標**：✅ A1 的 DEF、A2 的 CTL、B1 的次日起計、B2 和局不給勝、E1 與 G1 的未知不扣且中斷、H1 的 `fallback_flat` 都有驗。延後的只剩完賽驗證、挑戰授章（BL13）、角色持久化（BL05）與封季（BL14），清單合理。
14. **純函式**：✅
    - 只 import `r1_params`；`aggregation` 只在 `TYPE_CHECKING` 時 import；沒有 import models、api 或任何 DB 相關模組。
    - grep 結果：engine 與 params 裡沒有 `float`、`random`、`now()`、`today()`。
    - 計算全程用 Decimal，套上限後才 `_q2`（`ROUND_HALF_UP`），事件明細不先捨入。
    - 以 `(sort_key, game_id)` 排序，迴圈依固定的 `ALL_ATTRIBUTES` 順序，不依賴 dict 順序。
15. **ruff 與全套**：✅ 見上。

### 獨立判斷
- **b. 公式詮釋**：
  - 實作是同一屬性的所有來源**先加總，再乘**一致性 × 流派 × 道具 × 遞減。出賽與勝利的基礎值也一起乘，這與規格算例把 0.30 一起乘 1.3 的做法一致。
  - 猛打賞與 MVP 放進基礎值，一起乘所有係數。§3.5 的表寫「+2.0 額外」，也可以讀成固定加 2、不乘係數，這是歧義，見 #3。
  - 勝利、MVP 不算一致性命中；猛打賞與犧牲打算 CON（犧牲打也算 STA）的專項命中。
- **c. 普通球員打 18 場**：
  - 假設：規格算例的初始值、打者世家；每場 3 打數、三場中有兩場各 1 安、隔場勝、每 3 場 1 次保送與 1 打點、每 4 場 1 支二壘打、每 5 場 1 次盜壘、每 6 場 1 次犧牲打；守位 SS、無失誤。
  - 結果：
    - **試辦預設開關**：八項合計 **+80.18**，落在規格預期的 +60 到 +90 之內（POW 7.65、CON 19.94、EYE 13.89、SPD 5.85、DEF 5.85、ARM 4.68、CTL 4.68、STA 17.64）。
    - **全部開關 complete**：**+112.73**，比上限高出約 25%（DEF +20.25、POW +18.05 增加最多）。
  - 校準時要注意：聯盟開啟的事件越多，總成長量越高。
- **d. 設計底線**：✅ 出賽路徑的基礎值都 ≥0，所有係數都 >0，下限只在缺賽路徑使用，趨勢只試算。所以「打得不好但有出賽」的球員**不會下降**，唯一的下降路徑是確定缺賽且能力開關開啟。
- **e. 程式量**：
  - `simulate_character_season` 裡有 5 段幾乎相同的 `GameGrowthResult(...)` 建構（`:825-1017`）。
  - `:1038-1046` 的 if 與 else 兩個分支計算觀察窗的程式完全相同。
  - 以上可以精簡，但事件判定是直線式的程式，容易對照 §15.1 驗證，不影響正確性。
- **f. 給 BL10 的輸出**：
  - 沒有明確的事件序號，但 `(game_id, data_version, attribute, event code)` 對同一個角色是唯一的，可以當去重鍵。
  - 引擎**不接受中途狀態**：一致性歷史、缺賽連續數、高點與趨勢索引都不會輸出，也不能傳入。所以修訂後只能**從賽季第一場整季重播**，沒辦法只從受影響的場次開始。好在每個角色一季只有約 20 場，整季重播的成本極低，見細節 1。

### 需 Kris 決定（規格歧義，實作已選一邊，不擋本任務）
1. **一致性的「觀測機會」是聯盟層級還是本人層級？**
   - 實作依 DESIGN §4.2，以聯盟能力開關判定可觀測（`engine.py:701-710`）。
   - 結果：試辦預設下 `pitching_so` 是 complete，所以 ARM 對**從不投球的野手**也算可觀測。我實測一名 ARM 65 的 CF，連續 5 場後 ARM 係數為 **0.3**。CON 與 EYE 對不打擊的投手也是同樣情況。
   - §15.1 寫的是「本場無該項觀測機會時倍率為 1」，BL04 §4.3 也強調要保護這種情況。
   - 一季內野手 ARM 要升到 60 以上機率很低（初始最高 46），但打者偶爾只上場投球時，CON 與 EYE 會被拖累。
   - 選項：
     - A. 維持現狀。
     - B. 改成本人層級：ARM 與 CTL 需要有投球或外野守位，CON 與 EYE 需要有打席才算有觀測機會。
2. **STA 永遠是命中**：§15.1「STA 另將正式出賽視為命中」照字面實作後，STA ≥60 且出賽滿 5 場時，係數**永遠是 1.5**（情境 6）。這等於抵消了一部分遞減：60 階是 0.6×1.5=0.9，80 階是 0.3×1.5=0.45。需要確認這是否是預期的設計。
3. **猛打賞與 MVP 的 +2.0 要不要乘係數**：目前會乘流派、一致性與遞減係數。另一種讀法是「額外 +2.0」固定加上去。
4. **DEF「確認守備」的證據**：目前只要有守位代碼（DH、EH 除外）或有投球就算確認（`engine.py:420-426`）。但 BL04 指出排定的守位不等於實際守備。試辦期 DEF 是關閉的，等聯盟要開啟時再決定。

### 必修
無。

### 細節（不擋）
1. `handoff/bl09/README.md:71` 寫「或自最早受影響場次起連同足夠的一致性／缺賽前文狀態重算」，但 `simulate_character_season` 沒有接受前文狀態的參數，這種用法目前做不到。建議改成「一律從該季第一場整季重播」，或之後由 BL10 補上狀態輸入與輸出。
2. `engine.py:88-98` 的 `_normalize_attrs` 用 `Decimal(str(v))`，傳入 float 也會被接受。型別標註雖然排除了 float，但沒有在執行時擋下。`r1_params._to_decimal` 會拒絕 float，兩邊應該一致。
3. `engine.py:778-808` 沒有檢查 `records` 是否都屬於同一個 player 與 season；傳錯球員的紀錄會被當成同一個角色計算。建議加斷言。
4. 素人出身的三等分（`:367-388`）：比賽日早於開季日會算進前段，晚於封季日會算進後段，沒有標示「季外」。目前不影響結果，但建議在 docstring 註明。

### 未驗證事項
- 沒有實際跑 BL10 整季重播與去重，只從輸出結構推論。
- 18 場合成季只是一組假設，不代表真實聯盟。
- 沒有連正式環境或 Supabase，也沒有讀 `backend/.env`。

### 回退方法
BL09 的檔案都是 untracked 新檔，沒有修改既有程式。刪除以下檔案即可，沒有 migration 或資料需要還原：
- `backend/app/life/engine.py`
- `backend/app/life/r1_params.py`
- `backend/tests/test_life_engine.py`
- `handoff/bl09/`

---

## BL06 — 審查 1

- **結果**：**PASS**
- **發現**：嚴重 0、重要 0、細節 4
- **審查範圍（僅 BL06）**：
  - 新檔：`backend/app/life/creation.py`、`backend/tests/test_life_creation.py`、`handoff/bl06/{README.md,run_backend_tests.sh,checks.log}`
  - 修改：`backend/app/life/api.py`、`backend/app/life/schemas.py`、`backend/app/life/access.py`、`backend/app/life/rulesets.py`（僅 `fixed_now`／取鎖後重讀時鐘兩行）、`backend/app/core/config.py`（僅試辦名單檢查加 `isascii()` 一行）、`backend/tests/life_helpers.py`、`backend/tests/test_life_core.py`
  - 確認未動：沒有新增 migration；`backend/app/life/models.py` 的 BL05 四張表未改（後半為進行中的 BL10 新增表）；`backend/tests/test_super_admin_readonly.py` 未改；暫存區雜湊 `git diff --cached | shasum` 維持 `069a898549e1fe0a529cf3247078ceff84886260`。

### 實跑指令與結果

1. **安全檢查腳本後實跑 BL06 + BL05 測試與全套後端測試（排除進行中 BL10 的兩個結算測試檔，並設 `PYTEST_TIME_LIMIT`）**：
   - 先讀 `handoff/bl06/run_backend_tests.sh` 確認：自建唯一暫存庫 `statscenter_bl06_<ts>_<pid>` 且僅在 `CREATED=1` 時 DROP、空暫存目錄不讀 `backend/.env`、`STORAGE_BACKEND=local`、不覆寫既有證據檔與 `PRE_DIRTY` PNG、以 `/usr/bin/timeout` 設總時限。
   - `PYTEST_TIME_LIMIT=300 bash handoff/bl06/run_backend_tests.sh backend/tests/test_life_creation.py backend/tests/test_life_core.py`：`ruff rc=0`，`pytest rc=0`（**109 passed, 1 warning in 29.11s**），暫存庫已 DROP。
   - `PYTEST_TIME_LIMIT=420 bash handoff/bl06/run_backend_tests.sh /Users/kris/statscenter/backend/tests --ignore=.../test_life_settlement.py --ignore=.../test_life_settlement_migration.py`（`LIFE_ENABLED=<unset>`）：`ruff rc=0`，`pytest rc=0`（**547 passed, 1 warning in 164.78s**），暫存庫已 DROP。
   - 同指令加 `LIFE_ENABLED=true`：`ruff rc=0`，`pytest rc=0`（**547 passed, 1 warning in 162.52s**），暫存庫已 DROP。
   - 註：sc-coder 交件時 `checks.log` 記錄的 2 筆 `test_life_migration.py` 失敗係因 BL10 新增 `20261219_0019_life_settlement` 後 `upgrade("head")` 多出 6 張 `life_*` 表；審查實跑前 BL10 已將 `test_life_migration.py:116,142` 改為 `upgrade(cfg, LIFE)`，故本次全套 547/547 全數通過，未發生鎖逾時或卡死。
2. **獨立雙連線並發與攻擊探測（自建暫存庫 `statscenter_rv_bl06_20261219114449_70871`，結束已 DROP）**：
   - **C01 並發重擲（不同鍵 `kA`/`kB` + `delay=0.2s`）＋過期版本重擲＋兩組後送 `reroll=false`**：結果 `[200, 409]`、後續 `reroll=false` 回 `200`（不重抽），`sets_drawn=2`、DB `len(roll_log["rolls"]) == 2`，絕不產生第三組。
   - **並發確認（於 `Session` 掛 `before_commit` sleep 0.25s 強制重疊）**：兩請求皆 `200`、回應 JSON 完全相等、`activated_at` 相同、`version == 4`（只確認一次）。
   - **並發建立（同 payload 與不同 payload 各測一次，`before_commit` sleep 0.25s 強制重疊）**：同 payload 回 `[200, 201]`、同 `id`、`versions=[1, 1]`；異 payload 回 `[200, 201]`、同 `id`、`versions=[1, 2]`；皆只建 1 筆且無 `IntegrityError`。
   - **已封存角色（`status="archived"`）＋塞入多餘欄位（`status`、`dice`、`initial_attributes`、`activated_at`）**：四條端點全數回 `409 character_locked` 且帶 `Cache-Control: private, no-store`，多餘欄位完全忽略。
   - **聯盟關閉時送畸形 body**：`POST /characters/{id}/rolls` 回 `404`，`POST /characters` 回 `422`（見細節 2）。

### 逐項驗收結果

1. **規格算例與五出身加成**：PASS。城市球場＋打者世家、`[6,4,3,2,1]` 配 CON/POW/EYE/SPD/STA 確認後為 `POW 34, CON 42, EYE 37, SPD 32, DEF 30, ARM 30, CTL 30, STA 31`（合計 266、`top_attributes=["CON","EYE"]`）；五出身代碼與加成（`harbor/mountain/city/campus/town`）與規格 §2.3 完全一致。
2. **C01（最多兩組骰子）**：PASS。已實測雙連線並發第一擲、同鍵／異鍵並發重擲、過期版本、無鍵／空白鍵（422 `idempotency_key_required`）、兩組後改送 `reroll=false`；`owned_character` 列鎖＋`roll_log` 上限檢查＋`creation.with_roll` 防線確保任何情況不抽第三組。
3. **C02（單項上限 12 與配點檢查）**：PASS。超過 12 回 `422 attribute_dice_cap` 且 `detail` 說明屬性、合計與上限 12；移回後可確認；重複使用骰子回 `422 die_used_twice`；無效序號／屬性代碼回 `422 invalid_die`／`invalid_attribute`。
4. **出身與流派鎖定**：PASS。第一擲前可改（`version + 1`），第一擲後內容相同回 200 原草稿、不同回 `409 origin_locked` 附目前草稿。
5. **確認與並發測試偏弱判斷**：PASS（測試偏弱列細節 1，不擋）。沒配完回 `422 allocation_incomplete`；確認寫入 `status="active"`、伺服器時間 `activated_at`、`initial_attributes`；重複確認回同一角色；確認後所有修改回 `409 character_locked`。已另以強制 `before_commit` 0.25s 重疊實測證實**程式本身在並發確認與並發建立下完全正確**；sc-coder 自承的兩支測試偏弱僅因未加 `before_commit` sleep，屬測試強化建議而非程式缺陷。
6. **`version` 樂觀鎖**：PASS。每次成功變更 `version + 1`；過期回 `409 version_conflict` 附最新 `character`；配點內容與目前相同時直接回 200 目前狀態且不遞增 `version`。
7. **草稿恢復**：PASS。`GET /life/me` 於草稿狀態帶 `character.draft`，不含 `roll_log` 原文、被放棄的第一組骰子、`reroll_key` 與時間戳。
8. **授權（P01）**：PASS。他人／跨聯盟／不存在／畸形或溢位 `character_id`（即使帶亂填 body）一律回逐位元組相同的 `404 {"detail": "not found", "code": "not_found"}`；不接受 `player_id`/`user_id`/`season_id`；三層開關任一未過回 404（除細節 2 之畸形 body 邊界外）；`super_admin` 403、未登入 401；未綁定 403 `player_unbound`、球員／球隊非 active 403 `player_inactive`；已封存角色四端點皆 409 `character_locked`；只能在目前賽季建立；請求多餘欄位被 Pydantic 忽略不入庫。
9. **`Cache-Control: private, no-store`**：PASS。由 `LifeNoStoreMiddleware` 統一覆蓋所有創角成功與錯誤回應（200/201/401/403/404/409/422）。
10. **亂數安全與純邏輯隔離**：PASS。`creation.secure_die` 用 `secrets.randbelow(6) + 1`（均勻 1–6）；`creation.dice_source` 僅模組屬性，HTTP 請求無任何途徑可影響；`creation.py` 無任何 DB/SQLAlchemy/ORM import。
11. **BL05 審查 2 細節 1、2 修補**：PASS。`rulesets.py:62-73` 於 `_lock` 後在 `fixed_now is None` 時重讀時鐘，並有 `test_current_ruleset_rereads_clock_after_lock`；`config.py:58` 加 `isascii()`，參數化測試已涵蓋 `"²"` 與 `"1,٣"`。
12. **§6.4 四項補充決定**：PASS。`player_inactive`（403）、`season_not_current`（422）、`no_current_season`（422）、`not_rolled`（422）、201/200 狀態碼、1-based 骰號與不寫 `life_audit` 均已實作並覆蓋測試。
13. **無新 migration、未改 `models.py`、`roll_log` 結構完整**：PASS。`roll_log`（schema 1）保存 `rolls`（含兩組 `dice` 與 `rolled_at`）、`reroll_key`、`allocation`、`confirmed_at`，足以完整還原創角歷程。
14. **不破壞 BL05 與既有測試**：PASS。判定順序、試辦名單、並發保護與 `test_super_admin_readonly.py` 皆未受損；`test_life_core.py` 既有斷言未放寬（且路由清單與全域關閉測試更嚴格）。
15. **實跑全套與 ruff**：PASS（BL06+BL05 109 passed；排除 BL10 結算測試後 `LIFE_ENABLED` 未設定與 `true` 均 547 passed，ruff 0 error）。

### 必修項目
無。

### 細節（不擋，4）

1. **`backend/tests/test_life_creation.py:722-749`**：`test_two_devices_confirm_at_once_only_one_takes_effect` 與 `test_two_devices_create_at_once_one_draft` 未加 `before_commit` sleep，本機移除鎖時可能不會穩定重現競爭（程式本身已由審查獨立以 0.25s `before_commit` 重疊驗證無誤）。建議補上類似 `life_helpers.run_concurrently` 的 `before_commit` 短暫延遲，讓拿掉 `with_for_update()`／`advisory_xact_lock` 時這兩支測試也能穩定失敗。
2. **`backend/app/life/api.py:320-330`**：`create_character` 將 `require_league_life_on(db, league_id)` 放在函式體內，而非像 `owned_character` 放進 `Depends`，導致聯盟開關關閉時送無效 `origin_code` 會回 `422` 而非 `404`。雖不構成資料外洩，建議改用 `Depends` 以與另外三條路由保持一致。
3. **`backend/app/life/access.py:88`**：`_check_still_creatable` 與 `create_character` 共用 `403 player_inactive` 文案「球員或所屬球隊不是在隊狀態，不能建立新角色」，在玩家繼續既有草稿時語意略顯突兀，建議改為「不能建立或繼續創角」。
4. **`handoff/bl06/README.md:251-260`**：檔尾仍標示「待決：設計沒涵蓋、目前先暫定的行為」，該四項已於 `BASEBALL_LIFE_DESIGN.md §6.4` 核定，建議更新為已核定說明。

### 獨立判斷（a、b、c）

#### (a) §6.4 四個補充決定對使用者是否合理
- **整體合理**，沒有邏輯漏洞或資料損毀問題。
- 需提醒 BL07 的唯一 UX 落差：當球員草稿做到一半才離隊或球隊停用時，`GET /life/me` 仍會回傳 `character.draft` 且 `player` 物件**不含 `status` 或 `can_create`**，前端無法在進入創角頁時預先顯示唯讀提示，而是要等到使用者按擲骰／配點／確認收到 `403 player_inactive` 才知道（且目前錯誤訊息寫「不能建立新角色」，見細節 3）。其餘三項（`season_not_current`、`no_current_season`、`not_rolled`）對使用者皆直覺明確。

#### (b) 是否有「看完骰子再改出身／流派」或「取得超過兩組骰子」的漏洞
- **無可利用漏洞**：
  - 改出身／流派與第一擲在既有草稿上共同鎖住同一角色列（`SELECT ... FOR UPDATE`），第一擲後立即鎖定（`409 origin_locked`），並發送出亦嚴格串行，無法偷看骰子後回頭改出身或流派。
  - 無刪除草稿或管理員重設角色路由；解除 `players.user_id` 綁定再綁回，因唯一鍵綁定於 `(league_id, season_id, player_id)` 且不刪列，重綁後仍回到同一角色與同一份 `roll_log`；`POST /characters` 一律鎖定聯盟目前賽季，無法藉由切 `season_id` 重抽；三層上限保護（列鎖 + 路由檢查 + `with_roll` 斷言）杜絕任何方式取得第三組骰子。
  - 唯一理論上的管理員側人為操作（非 BL06 漏洞）：聯盟 admin 在核心名冊刻意為同一人建第二筆全新 `Player` 列並轉移 `user_id`——這會脫離原本球員歷史出賽紀錄且需管理員串通，非球員可自行繞過。

#### (c) 回應結構給 BL07（前端）使用是否足夠
- **流程控制與防呆（超限原因、能否確認、草稿恢復、409 同步）完全足夠**：`draft` 提供 `locked`、`dice`、`rerolls_remaining`、`allocation`、`dice_totals`、`preview`、`total`、`can_confirm`，`422 attribute_dice_cap` 的 `detail` 直接可顯示，409 亦帶最新 `character` 供即時重畫。
- **給 BL07 開發前需對齊的三個小缺口**（皆不擋 BL06，可於 BL07 靜態處理或視需要補欄位）：
  1. **出身比較與流派預覽目錄**：BL06 沒有 catalog API，五個出身的中文名／風格／加成表、五個流派的中文名／上限（85 vs 99）／成長權重及「屬性對應哪些 `capabilities` key」需由 BL07 前端依規格 §2.3、§2.4、§14 維護靜態對照（`GET /life/me` 已提供完整的 `capabilities` 物件）。
  2. **新人球探報告重整後的 `top_attributes` 與 `total`**：`POST /confirm` 回傳 `ConfirmOut` 含 `top_attributes` 與 `total`，但重整頁面後 `GET /life/me` 的 `MeCharacterOut` 只帶 `initial_attributes` 與 `activated_at`（不含 `top_attributes`/`total`）。BL07 重整後在前端計算時須沿用相同同分排序（`POW, CON, EYE, SPD, DEF, ARM, CTL, STA`），確保與剛確認完的畫面一致。
  3. **離隊／停用預先提示**：`GET /life/me` 的 `player` 尚未帶 `status` 或 `can_create`，BL07 需妥善處理點選送出後收到 `403 player_inactive` 的提示狀態。

### 未驗證事項
- 依指示排除進行中的 BL10 兩個結算測試檔（`test_life_settlement.py`、`test_life_settlement_migration.py`）。
- 未連線正式環境或 Supabase，未讀取 `backend/.env`；未執行前端測試（BL06 未改前端）。

### 回退方法
- 刪除 `backend/app/life/creation.py`、`backend/tests/test_life_creation.py`、`handoff/bl06/`，並還原 `backend/app/life/{api.py,schemas.py,access.py,rulesets.py}`、`backend/app/core/config.py`（`isascii()` 一行）、`backend/tests/{life_helpers.py,test_life_core.py}` 的 BL06 修改即可（注意保留同檔內 BL10 的改動）。無 migration 或資料庫資料需要還原。

## BL10 — 審查 1

**結果：FAIL**（必修 1 項：worker 遇到非 `OperationalError` 的例外會整個結束，兩個 worker 同時掃描就會觸發。其餘驗收項目都通過，計算與一致性也都正確。）

發現：嚴重 0、重要 1、細節 5（另列需 Kris 決定 3 項）

### 審查範圍
- 新檔：0019 migration、`app/life/settlement.py`、`worker.py`、`tests/test_life_settlement.py`、`test_life_settlement_migration.py`、`handoff/bl10/README.md`。
- 修改：
  - `life/models.py`：新增 6 個 model，都沒有 `relationship`、`backref` 或 cascade。
  - `models/__init__.py`：只加註冊。
  - `engine.py`、`test_life_engine.py`、`bl09/README.md`：引擎小修。
  - `rulesets.py`、`config.py`、`.env.example`、`test_life_migration.py`。
- 確認沒變的：`main.py` 的差異只有 BL05 既有的兩行，`render.yaml` 沒有改動，`aggregation.py` 與 `capabilities.py` 的修改時間與 BL09 時相同。
- BL06 的檔案、別人的資料庫、fixtures 01 與 06 的 PNG 都沒有動。

### 實跑指令與結果
1. **隔離執行**：用審查者自寫的 `scratchpad/bl10/withdb.sh`（repo 外）。
   - 每次新建名稱唯一的 `statscenter_rv_bl10_<UTC>_<8hex>`，先以 regex 檢查並確認名稱不存在；只刪本次成功建立的庫。刪除前會列出殘留連線，結果一律沒有殘留。
   - 在不含 `.env` 的 `mktemp` 目錄執行，`STORAGE_BACKEND=local`。
   - 每次都用 `/usr/bin/timeout -s KILL` 設總時限。沒有任何一次卡住，所以也不需要去終止連線。

   | 範圍 | 結果 |
   |---|---|
   | `test_life_settlement*`、`test_life_engine`、`test_life_migration`、`test_life_aggregation` | **58 passed**，9.2 秒 |
   | 後端全套（時限 1200 秒） | **566 passed、0 failed**，166 秒，與 sc-coder2 的回報一致 |
   | 規模測試單跑 | 30 角色 × 20 場，**37 次查詢、306 毫秒**，重現了回報數字 |
2. **ruff**：`ruff check backend/app backend/tests`，All checks passed。
3. **fixtures 與環境**：
   - 全套前後 shasum 相同。
   - `statscenter_c2` 唯讀檢查仍是 leagues 2、games 6。
   - `git diff --cached | shasum` 仍是 `069a898549e1…`。
   - 結束時本機沒有任何 `statscenter_rv_bl10_*` 殘留。
4. **審查者自己的實驗**：`scratchpad/bl10/test_rv_bl10.py`、`mig.py`、`test_rv_mem.py`，都在 repo 外、自建暫存庫裡執行，下面分項說明。

### A. 引擎小修
1. **觀測機會的新規則**：`engine.py:722-741` 照設計 §4.2 實作。
   - CON、POW、EYE 要求 `pa>0`。
   - ARM 要求「有投球且三振事件可觀測」，或「守外野且外野事件可觀測」。
   - CTL 要求有投球。
   - SPD、DEF、STA 的判定不變。
2. **獨立重算**：我把 `indep.py` 依新規則改寫成 `indep2.py`（沒有 import engine），對 BL09 的 10 組情境加上 7 組新情境逐場逐屬性比對，**全部一致**。
   - 規格算例 45.51、44.47、SPD 82 的例子、18 場普通球員季（+80.18 與 +112.73）都和 BL09 時相同。
   - 新情境的結果（ARM、CON、EYE、CTL 都是 65，連打 7 場）：
     - **游擊手、試辦開關**：ARM 的觀察窗是 0/0，係數 1.0。這正是 BL09 時「ARM 65 中外野手掉到 0.3」的情況，已經消失。
     - **中外野手、試辦開關**（外野事件不可觀測）：ARM 是 0/0，係數 1.0。
     - **中外野手、全部開關 complete**：ARM 是 5/5，係數 1.5。
     - **只投球不打擊的投手**：CON 與 EYE 都是 0/0，係數 1.0。ARM 因為零三振，是 0/5，係數 0.3（他有投球機會，這是正確的）。CTL 在試辦開關下不可觀測，在全部 complete 下因為有保送，是 0/5，係數 0.3。
3. **BL09 細節 1、2、3 已處理**：
   - 傳入 float 或 bool 會被擋下（`engine.py:94`）。
   - 傳入的紀錄必須屬於同一聯盟、同一賽季、同一球員（`:829-837`）。
   - bl09 README 的重播說明已修正。
4. 「需 Kris 決定」的第 2、3、4 點沒有被改動。

### B. 結算驗收條件逐項判定
1. **migration 0019**：✅，另有細節 1。
   - `down_revision` 是 `20261219_0018`，只新建六張表，不改任何既有表。
   - 我自己跑了一輪 `mig.py`，全部通過：
     - 從空庫升到 0018 並寫入 0018 的資料，再升到 head，0018 的資料不變。
     - 六張新表都已啟用 RLS（`relrowsecurity` 為 t）。
     - 降版到 0018 後，六張表都刪除，0018 的資料完好。
     - 再升級後六張表回來，資料仍然不變。
   - `compare_metadata` 對 life 表**零差異**。輸出中有 4 項差異都屬於既有核心表（`positions.status` 與 `season_rosters.status` 的 enum、`report_images` 與 `season_team_divisions` 的外鍵 ondelete），在 0019 之前就存在，與 BL10 無關。
   - 現有索引足夠支撐查詢：
     - 領取工作用 `idx_life_jobs_claim(state, next_run_at, lease_until)`。
     - 掃描用 `(league_id, …)` 開頭的各索引。
     - 取代舊事件用 `idx_life_events_char_game_active`。
     - 一個角色一張卡由唯一鍵 `(character_id, game_id)` 保證。
2. **從完賽到卡片**：✅ CON 42 → 45.51，卡片的前後值、明細與引擎輸出相同。
3. **G01**：✅
   - 測試 `:415-470` 驗證：改判後卡片 id、pinned、seen_at 都保留，舊事件有 `superseded_at`。
   - 我的實驗 E1 驗證：有效事件只有一組，CON 增量合計 2.47，結果 44.47。
4. **重送不重算**：✅ 實驗 E5 在處理完後空轉 5 輪，六張表的列數完全不變。過了 1 小時，`reconcile` 依設計新增 1 筆工作，但沒有新增任何批次、事件或卡片。
5. **重啟補漏**：✅
   - 因為每次都整季重播並依 `sort_key` 排序，處理工作的先後不影響結果。
   - 租約過期的工作可被接手（`claim_next_job` 的 `lease_until <= now` 條件，有測試）。
6. **過期工作不得提交（D03）**：✅ 我用兩條真實連線、走正式的 `run_worker_once` 路徑做了兩個實驗。
   - **E1｜計算到一半時改動來源**：在提交前的掛勾裡，用另一條連線把 h 從 2 改成 1，並把 data_version 加 1。
     - 結果：原本那筆工作放棄（`discarded_stale`），產生一個 discarded 批次；新版本的工作接著完成。
     - 最終 CON 是 **44.47**，等於全季重跑的結果。只有 1 個 active 批次。有效事件的合計等於「目前值 − 初始值」，八項全部吻合。
   - **E2｜兩個 worker 同時處理同一角色的兩筆不同工作**：用 barrier 讓兩邊都算完、都還沒提交。
     - 結果：一筆 `done`，另一筆 `discarded_stale` 後重排，最後補跑完成。
     - 最終八項等於全季重跑（CON 49.02）。1 個 active 批次，卡片沒有重複，沒有遺失更新。
   - 領取時不會重複：靠 `SKIP LOCKED` 加上「領取後先提交租約」，有測試覆蓋。
   - **但兩個 worker 同時掃描會讓程序崩潰**，見必修 1。
7. **O01（完賽不受 life 影響）**：✅
   - 測試只鎖了 `life_jobs` 一張表，也沒有測「表不存在」的情況（見細節 5），所以我自己補做了實驗 E6，經由 API 跑完整的建賽、填成績、完賽、重開流程：
     - **另一條連線用 ACCESS EXCLUSIVE 鎖住全部 10 張 life 表**：完賽回 200、final，耗時 0.01 秒；重開回 200。
     - **把六張 BL10 表 DROP 掉**（等同 0019 還沒套用）：完賽與重開都回 200。
   - grep 確認 `backend/app` 底下 life 以外只有 `models/__init__.py` 與 `main.py` 引用 app.life。
   - 新 model 沒有 relationship，核心也沒有任何地方迭代 `Base.metadata`，所以核心的查詢、關聯載入與 flush 都不會碰到 life 表。
   - 戰報圖片：settlement 與 worker 完全沒有引用戰報相關程式，戰報失敗不可能影響個人結算。
8. **三層開關**：✅ 掃描與領取都只處理三層都通過的聯盟，全域開關關閉時 `run_worker_once` 直接返回（細節 3 是一個例外寫入）。
9. **不計成長的場次與非 final 比賽**：✅
   - 不計成長的場次仍有卡片，並帶原因代碼。
   - 比賽重開時卡片轉 `revising`，作廢時轉 `cancelled`，該場的事件標為被取代（`settlement.py:1100-1150`）。
10. **剛確認創角的角色**：✅ 下一輪會建立 `character_replay` 工作。沒有任何比賽的角色也會建立狀態列，所以不會每一輪都重排（E5）。
11. **失敗處理**：✅
    - 第 1、2、3 次失敗分別在 1、5、30 分鐘後重試，第 4 次轉 failed（`attempts` 在領取時加 1）。
    - 資料不完整轉 `needs_review`，`last_error_code` 只保留 `[a-z0-9_]` 字元，最長 64 字。
    - 一筆工作失敗不會擋住同一輪的其他工作。但「整個程序結束」的情況見必修 1。
12. **規則集**：✅
    - 批次綁定 `ruleset_id`；第 1 版寫入完整的 R1 參數；重播使用批次綁定的參數。
    - `rulesets.py` 只新增了 `params` 參數與 `current_r1_ruleset`。原本的「取鎖後重新查詢」與「沒有固定 now 時取鎖後重新取時間」都還在。
13. **資料隔離**：✅
    - 所有查詢都有限制聯盟；用 id 直接取的物件都另外檢查聯盟（`assert_same_league_and_season`）。
    - 取代舊事件的 UPDATE 也有限制聯盟。
14. **記憶體與查詢**：✅
    - 37 次查詢的量測方式是 `before_cursor_execute` 計數，executemany 算 1 次，範圍只含執行工作，不含掃描與領取。這個方式有效。
    - 我量到的 Python 記憶體峰值是 **39.2 MB**（30 × 20，含測試準備資料）。
    - 每張卡片的 detail 約 6.1 KB 文字（壓縮後約 1.4 KB），每張卡約 13 筆事件。
    - 聚合是逐批處理，只留下目標球員的紀錄。整季全部卡片的明細會在提交前同時留在記憶體裡，30 × 20 約 4 MB。要到數百個角色乘 40 場才會接近百 MB 等級，在 512 MB 環境下試辦規模沒有失控的路徑。
15. **進入點**：✅ `--once` 與循環模式都在 `worker.py`，不在網頁程序裡啟動，`main.py` 與 `render.yaml` 都沒改。
16. **範圍**：✅ 沒有新增 API、徽章、挑戰或封季。
17. **ruff 與全套**：✅ 見上。

### 鎖與卡死
- **a. 根因說明是否正確**：正確。
  - 新聯盟第一次結算時，`current_r1_ruleset` 會以交易級 advisory lock 建立第 1 版，這把鎖一直持有到該工作提交。
  - 測試掛勾在同一個程序裡開第二條連線去搶同一把鎖，而第一條連線又在 Python 裡等掛勾返回。這個等待 PostgreSQL 看不到，所以偵測不到死結，就會無限等。
  - 正式流程不會自我死結：
    - `run_worker_once` 依序開三個 session（掃描、領取、執行），每個用 `with` 關閉後才開下一個。
    - `settlement.py` 內沒有使用 `SessionLocal` 或 sessionmaker。
    - 循環模式只是重複呼叫 `run_worker_once`。
  - 實驗 E3：新聯盟、兩個 worker、`lock_timeout` 設 1.5 秒，A 持鎖 3 秒。B 等了 **1.50 秒**後得到 `db_lock_timeout`，排定重試，沒有無限等待。
- **b. 會不會擋住網頁端**：
  - 目前網頁端沒有任何地方呼叫 `current_ruleset` 或 `create_ruleset_version`（grep 確認），所以 worker 的 rulesets 鎖擋不到網頁。
  - worker 只在寫入階段才以升冪順序對 `life_characters` 下 `FOR UPDATE`，計算期間不持鎖，持鎖時間是毫秒級。BL06 的寫入最多等這麼久。
  - 網頁端的鎖是 `life_characters:*` 與 `life_league_settings:*` 兩種 advisory lock，worker 都不取。worker 讀 `life_league_settings` 也不加鎖。
  - 對核心表的外鍵檢查是 `FOR KEY SHARE`，和核心的 UPDATE（`FOR NO KEY UPDATE`）相容，而核心沒有刪除比賽的端點。
  - 結論：**沒有能形成循環的鎖順序**。之後 BL15 若在網頁端建立新的規則集版本，最多會等 worker 一筆第一次的工作，屆時建議網頁端也設 `lock_timeout`。
- **c. `set_config('lock_timeout', …, true)` 的範圍**：
  - 掃描、領取、執行三個交易一開始都有設（`settlement.py:200,408,796` 與 `worker.py:186`）。savepoint 裡會再設一次。
  - 第三個參數 `true` 代表只在本交易有效，提交或回滾後就失效，不會外洩到連線池。
  - 只有測試用的 `run_worker_once_in_session` 在提交後的少數唯讀查詢沒有設，正式路徑不受影響。
- **d. 測試時限**：每次執行都有總時限，沒有發生卡住。

### 必修
1. **`worker.py:148,174,197` 只攔 `OperationalError`，循環模式 `:248` 也沒有任何 try。** 掃描、領取或提交時一旦拋出其他例外，循環模式的程序就會整個結束。
   - **實驗 E4**：兩個 `run_worker_once` 同時掃描同一場新完賽的比賽。兩邊都先查到「沒有工作」，然後都新增。結果一邊成功，另一邊拋出 `IntegrityError`（違反唯一鍵 `uq_life_jobs_league_game_version_type`，在 `settlement.py:262` 的 `existing_job` 查詢觸發 autoflush 時發生），**直接從 `run_worker_once` 拋出**。
   - 會發生兩個 worker 同時跑的情況：
     - Render 部署時新舊兩個實例會短暫並存。
     - 用排程跑 `--once` 時，上一輪還沒結束、下一輪就開始。
     - 驗收條件 6 本身就假設兩個 worker 並發。
   - 另外 `character_replay` 與 `reconcile` 的 `game_id` 是 NULL，唯一鍵擋不到，並發掃描會產生重複的工作。結果只是多算幾次，不會出錯。
   - 建議修法：
     - 掃描遇到 `IntegrityError` 時回滾並結束本輪，下一輪自然會補上。
     - `main()` 的循環對每一輪包一層 `except Exception`，記錄代碼後繼續。
     - 補一個「兩個 worker 同時掃描」的測試。

### 細節（不擋）
1. **狀態類的 TEXT 欄位沒有 CHECK**：0019 `:128` 的 `life_game_sources.status`，另外 `:184` 的 `skip_growth_reason` 與 `:216` 的 `source_code` 也是代碼欄位。這和設計 §1.2「狀態欄用 TEXT 加 CHECK」不一致。之後要補就需要另一支 migration。
2. **兩個能力開關在結算中實際上不會生效**：`settlement.py:1041` 呼叫引擎時沒有傳 `season_start_date` 與 `season_end_date`，`:505` 呼叫 BL08 時也沒有傳 `available_rosters_by_game`。
   - 結果：即使聯盟把 `season_frozen_dates` 或 `game_available_roster` 設為 complete，素人出身的三等分與缺賽退化仍然不會發生，系統也不會提示。
   - 試辦預設下這兩項都是 not_recorded，所以目前沒有影響，但 README 沒有寫明這一點。
3. **聯盟停用的競態會寫入一次**：`settlement.py:775-788` 在領取之後、執行之前，若聯盟剛好被停用，會把工作改回 pending（`attempts` 不歸零）。這是對已停用聯盟的一次寫入，與「零寫入」不完全一致。影響很小。
4. **README 的部署說明不夠 Kris 做決定**：README 只寫「由 Kris 決定」與兩行指令，沒有比較各種跑法、沒有說明兩個實例並存時的行為，也沒有列出 worker 需要哪些環境變數。見下方 f。
5. **測試覆蓋不足**：
   - O01 測試（`test_life_settlement.py:714-819`）只鎖了 `life_jobs`，沒有測「表不存在」；「戰報失敗」只是把產圖函式換成什麼都不做，沒有真的拋出例外。我已用 E6 補驗。
   - 大部分測試走的是單一 session 的 `run_worker_once_in_session`，正式使用的多 session `run_worker_once` 只有並發與 lock timeout 兩個測試覆蓋。

### 需 Kris 決定
1. **能力開關的變更不會進入結算**：
   - 規則集只在第一次結算時建立第 1 版，並快照當時的能力開關。網頁端修改能力開關時不會建立新版本。
   - 結果：聯盟管理員之後修改能力開關，結算仍然永遠使用第 1 版的快照；已有批次的角色也固定沿用自己綁定的版本。
   - 要決定：改能力開關是否該建立新的規則集版本，以及是否套用到既有角色。可以交給 BL15，但要先定。
2. **正式環境怎麼跑 worker**：見 f。
3. **`pinned` 與 `seen_at` 是使用者狀態，無法重算**：其他資料降版後都可以重跑出來，只有這兩個欄位會永久消失。降版前務必先備份 `life_game_results`。

### 獨立判斷
- **e. 0019 套用到正式資料庫的風險**：
  - **鎖**：建立外鍵時，會對被參照的 `leagues`、`seasons`、`games`、`life_characters`、`life_rulesets` 取得 SHARE ROW EXCLUSIVE 鎖。這期間會擋住對這些表的寫入（含記分與完賽），但不擋讀取。新表是空的，所以鎖的時間是毫秒級；不過遇到長交易時會排隊等待。照 README 先設 `SET lock_timeout='5s'`、在非比賽時段執行即可。
  - **規模**：新增 6 張表、10 個索引。
  - **成長速度**，以 30 個角色 × 20 場一季估算：
    - `life_game_results` 約 600 列，壓縮後約 1–4 MB。
    - `life_events` 約 13 列 × 600 ≈ **7,800 列／季**，每次改判或規則變更會再為受影響的場次各加約 13 列，只增不刪。
    - `life_jobs` 每場比賽的每個版本 1 列，加上每個賽季每小時 1 筆 `reconcile`，**約 8,800 列／年**，沒有清理機制，可以等之後再處理。
  - **downgrade**：會刪除全部六張表，包括卡片、事件、批次、角色目前值、工作佇列與比賽來源紀錄。除了 pinned 與 seen_at，都可以重新結算出來。
- **f. 正式環境怎麼跑 worker**：
  - **A. 獨立常駐服務**（Render Background Worker）：
    - 多一個常駐實例的月費。
    - 記憶體實測峰值約 40 MB，512 MB 很充裕。
    - 每 5 秒輪詢一次，結算延遲最低；會一直占用 1 條資料庫連線，並讓資料庫維持活躍。
  - **B. 排程跑 `--once`**（Render Cron Job，例如每 5–15 分鐘一次）：
    - 只依執行時間計費，通常最便宜。
    - 延遲等於排程間隔，每次啟動有 Python 載入成本。
    - 若上一輪還沒結束、下一輪就開始，會碰到必修 1。
  - 不能在網頁程序裡跑（設計禁止）。也不建議用 GitHub Actions 之類的外部排程，因為要把正式資料庫的憑證放進 CI。
  - 建議試辦期先用 B，等必修 1 修好後再開；確定要即時再改用 A。README 目前不足以讓 Kris 做這個決定（細節 4）。
- **g. 給後續任務是否足夠**：
  - **BL11**：讀 `life_character_state` 與 `life_game_results` 就夠，卡片可以經由角色依賽季篩選。未讀數量可以用現有的 `(league_id, character_id)` 索引。
  - **BL12**：整季重播、改名單由 reconcile 在 1 小時內補上、重開與作廢的狀態都已經有了。
  - **BL15**：重試只要重設 `life_jobs` 即可。
  - **現在不改、之後就得再一支 migration 的地方**：
    1. 細節 1 的 CHECK。
    2. 「每個角色只有一個 active 批次」目前只靠程式加角色列鎖保證，建議加部分唯一索引 `life_batches(character_id) WHERE state='active'`。
    3. `character_replay` 與 `reconcile` 工作沒有資料庫層的去重，若要支援多個 worker，要另加部分唯一索引。
    - 這三項都只是加約束或索引，晚點做也行，但成本最低的時間點是 0019 上正式之前。
- **h. settlement.py 的複雜度**：
  - 1,500 行。`_execute_job_inner` 一個函式就約 450 行，把解析、預載、重播、比對雜湊、檢查新鮮度、寫入全部放在一起，閱讀與驗證都吃力。建議至少拆成「計算計畫」與「提交」兩段。
  - `run_worker_once_in_session` 與 `run_worker_once` 是兩條重複的流程，而且正式路徑的測試較少。
  - `_decompose_attr_event_deltas` 依比例分攤取整後的增量，事件的 delta 不是引擎的原始值，不過合計精確等於 `actual_delta`（E1、E2 的不變量檢查都通過）。
  - 沒有發現沒用到的程式。

### 未驗證事項
- 沒有實際在 Render 或 Supabase 跑 worker，也沒有在連線池（pgbouncer）環境驗證交易級設定；只從程式推論交易模式下可以正常運作。
- 沒有對正式資料庫套用 0019，也沒有讀 `backend/.env`。
- `test_life_migration.py` 是 untracked 檔，沒有原始版本可以比對，只能確認目前兩處升級目標是 `LIFE`（即 0018），斷言只針對 0018。

### 回退方法
- 刪除新檔：`20261219_0019_life_settlement.py`、`life/settlement.py`、`life/worker.py`、`tests/test_life_settlement*.py`、`handoff/bl10/`。
- 移除以下檔案中屬於 BL10 的部分：`life/models.py` 的六個 model、`models/__init__.py` 的六個註冊、`config.py` 與 `.env.example` 的五個 `LIFE_WORKER_*`、`rulesets.py` 的 `params` 參數與 `current_r1_ruleset`、`engine.py` 與 `test_life_engine.py` 的小修，以及 `test_life_migration.py` 的兩處升級目標。
- 若已套用到某個資料庫：先用 `\copy` 備份六張表，再執行 `alembic downgrade 20261219_0018`。

## BL10 — 審查 2

**結果：PASS**（必修 1 已修好；指定一併修的細節 1、3、5、README 與兩個部分唯一索引都已驗證）

發現：嚴重 0、重要 0、細節 3

### 審查範圍與檔案確認
- **有改動的檔案**：`life/settlement.py`、`worker.py`、`models.py`、0019 migration（直接修改這支，沒有新增 0020）、`tests/test_life_settlement.py`、`test_life_settlement_migration.py`、`handoff/bl10/README.md`。
- **確認沒被改的檔案**：修改時間與大小都和首審時相同。
  - `engine.py`（48,798 bytes）、`rulesets.py`（4,041 bytes）、`config.py`
  - BL06 的 `api.py`、`creation.py`、`access.py`、`schemas.py`、`test_life_creation.py`
- 已重讀設計 §7.2 末尾的「補充」與 README。

### 實跑指令與結果
1. **隔離執行**：做法與首審相同，用 `scratchpad/bl10/withdb.sh` 每次新建名稱唯一的 `statscenter_rv_bl10_<UTC>_<8hex>`，在沒有 `.env` 的暫存目錄執行，`STORAGE_BACKEND=local`，並用 `/usr/bin/timeout -s KILL` 設總時限。沒有任何一次卡住，所以不需要終止連線；每個暫存庫跑完都已刪除。

   | 範圍 | 結果 |
   |---|---|
   | `test_life_settlement`、`test_life_settlement_migration`、`test_life_engine`、`test_life_migration` | **51 passed**，9 秒 |
   | 後端全套 | **572 passed、0 failed**，167 秒，與 sc-coder2 的回報一致 |
   | 規模測試 | 30 角色 × 20 場，**37 次查詢、341 毫秒**，查詢數沒有退步，耗時與回報的 336 毫秒在誤差範圍內 |
2. **ruff**：All checks passed。
3. **fixtures 與環境**：
   - 全套前後 shasum 相同。
   - `statscenter_c2` 唯讀檢查仍是 leagues 2、games 6。
   - `git diff --cached | shasum` 仍是 `069a898549e1…`。
   - 結束時本機沒有任何 `statscenter_rv_bl10_*` 殘留。
4. **審查者實驗**：`scratchpad/bl10/test_rv_bl10.py`，共 8 項，**全部通過**。重跑了首審的 E1 到 E6，另外新增 E7、E8。

### 1. 必修 1（並發掃描讓程序崩潰）：已修好
- **三種工作改用 `ON CONFLICT DO NOTHING` 建立**：
  - `game_changed` 依唯一約束 `uq_life_jobs_league_game_version_type`（`settlement.py:265-285`）。
  - `character_replay` 依部分唯一索引 `(league_id, character_id)`（`:337-360`）。
  - `reconcile` 依部分唯一索引 `(league_id, season_id)`（`:385-408`）。
  - 過期重排建立新版本的工作也一樣（`:1510-1525`）。
- **`run_worker_once` 另外攔 `IntegrityError`**：
  - 掃描時（`worker.py`）回滾並略過這一輪。
  - 提交時回滾並結束本輪。該工作仍是 running，租約到期後會被接手。
- **循環模式每一輪都有 `except Exception` 保護**：只記錄例外類別名稱，然後一定會 `sleep(poll)`，不會快速空轉。
- **`--once` 遇到未預期例外時以 1 結束**。
- **重跑 E4**：兩個 `run_worker_once` 同時掃描同一場新完賽的比賽，外加一個剛創好的角色。我在 `INSERT INTO life_jobs` 前插入 0.4 秒延遲，確保兩邊都先查完、再同時新增。
  - 兩邊都**沒有拋出例外**。一邊建立了 game_changed、character_replay × 2、reconcile 各一筆，另一邊建立 0 筆。
  - 全部處理完後 CON 是 45.51，等於全季重跑，只有 1 個 active 批次。
- **沒有插入時（`RETURNING` 沒有回傳列）會不會出錯**：
  - 回傳的 id 只用來計數，後續流程不會拿它當「自己建的工作」來用。
  - 執行工作時，指紋是在開始時直接從比賽本身取得的（`start_game_fp`），不看工作列上記錄的指紋，所以別人建的工作就算指紋較舊也不會算錯。
  - 下一輪掃描時，`life_game_sources` 仍然不一致，會照常補上，不會漏掉。
- **該停的時候還是會停**：
  - 全域開關關閉的檢查在每一輪的 try 裡面，關了就 `break` 結束。
  - 設定錯誤（例如 `LIFE_PILOT_LEAGUE_IDS` 格式錯）會在 `main()` 進入循環之前、第一次 `get_settings()` 時就拋出，程序直接結束，不會被循環吃掉。
- **例外之後的連線是乾淨的**：每個步驟都用 `with session_factory()`，例外離開時 session 會關閉並回滾。下一輪重新取得連線與交易，`lock_timeout` 是交易層級設定，不會殘留。

### 2. migration 0019 與 ORM
- **新增的 CHECK 值域完全一致，合法資料都寫得進去**：
  - `life_game_sources.status` 的 7 個值，和核心 enum `game_status` 的 `scheduled`、`in_progress`、`final`、`reopened`、`postponed`、`cancelled`、`void` 完全相同。
  - `skip_growth_reason` 的 7 個值，等於引擎 `GrowthSkipReason` 的 4 個值，加上 settlement 自己寫入的 `game_reopened`、`game_void`、`removed_from_game` 3 個值（`settlement.py:1133-1139`）。
  - 我另外寫入一筆 status 為 `bogus` 的資料，被 `CheckViolation` 擋下。
- **`source_code` 不加 CHECK 的理由成立**：規則集、徽章與道具以後都會擴充事件代碼，設計補充寫的是「若值域固定」才加。
- **部分唯一索引 `uq_life_batches_character_active`**：
  - 切換批次的順序是：先在同一交易內把舊的 active 批次批次 UPDATE 成 superseded（6a），再新增新的 active 批次（6b），所以不會撞到這個索引。
  - 重跑 E1（計算到一半時改動來源）：最終 44.47，等於全季重跑，1 個 active 批次。
  - 重跑 E2（兩個 worker 處理同一角色的兩筆不同工作）：一筆 done、一筆放棄後重排，最終八項等於全季重跑（CON 49.02），1 個 active 批次，沒有多出未處理的例外。
- **兩個待辦工作的部分唯一索引**：
  - 並發掃描不會重複建立（E4）。
  - **E7｜角色在重播進行中又被修改**：一筆 v2 的 character_replay 正在執行時，另一條連線把角色改成 v3，接著同時跑一次掃描。
    - 那次掃描因為索引擋住，沒有建立新工作（建立 0 筆）。
    - 但原工作在提交前的新鮮度檢查發現角色版本變了，於是放棄並重排；重跑後 `last_character_version` 是 3，**沒有漏算**。
    - 就算原工作剛好在角色被修改之前就提交了，下一輪掃描時已經沒有 open 的工作，也會照常建立新的。
- **自己實跑 migration**（`mig.py`）：
  - 0018 加資料 → 升到 head → 降版 → 再升級 → 再降版 → 再升級，0018 的資料全程不變。
  - 降版後沒有殘留的 `life_jobs` 或 `life_batches` 索引，也沒有殘留的 `ck_life_*` 約束。
  - 3 個部分唯一索引的定義與設計一致。
  - `compare_metadata` 對 life 表**零差異**。

### 3. 細節 3（聯盟在領取後、執行前被停用）
- 現在直接回傳 `skipped_disabled`，不做任何寫入（`settlement.py:803-810`）。
- **E8 實測**：
  - 跳過之後，工作停在 running，`attempts` 是 1，租約到 12:02。
  - 聯盟一直關閉的期間，跑了 3 輪（相隔 5、10、15 分鐘），都沒有領取任何工作，六張表的列數不變，**沒有空轉也沒有寫入**。
  - 重新開啟聯盟、租約到期後，這筆工作被接手並完成，`attempts` 變成 2。
- 結論：不會提早變成 failed。只是每遇到一次這種競態，會用掉一次重試的機會（見細節 2）。

### 4. 細節 5（測試覆蓋）
- **新的 O01 測試有效**：
  - 十張 life 表全部 ACCESS EXCLUSIVE 鎖住。
  - 六張表不存在：在測試裡降版到 0018，跑建賽、完賽、重開、再完賽，然後升回 head，以多 session 路徑補算到 45.51。
  - 戰報函式真的丟出例外。
- **降版測試的安全性**：
  - `finally` 一定會 `upgrade head`。PostgreSQL 的 DDL 是交易式的，就算降版中途失敗也會回到 head。
  - 其他測試用的是回滾式的 `db_session`，不會留下已提交的 life 資料，所以降版再升版不會影響其他測試。
  - 但 alembic 用的是它自己的連線，沒有設 `lock_timeout` 與 `statement_timeout`，見細節 3。
- **多 session 正式路徑的端對端測試有效**：`test_multi_session_run_worker_once_end_to_end_finalize_and_g01_revision` 驗證了 45.51 → 44.47，卡片保留，事件被取代。
- 其他用到第二條連線的測試，都透過 `_committed_multi_conn_world` 或自己的 `after_begin` 設好了鎖等待與語句逾時。

### 5. README
- 已足夠讓 Kris 決定部署方式。兩種方式的比較涵蓋了：
  - 費用型態、記憶體（約 40 MB）、延遲、資料庫連線
  - 兩個實例並存時的行為
  - 環境變數清單：必要的與選填的；我核對過 `config.py`，標示「不需要」的變數確實都有預設值
  - 為什麼不能在網頁程序裡跑、為什麼不建議用 CI 排程
- M1 不會生效的兩項（素人出身三段權重、缺賽退化）已明寫在「已知限制」。
- migration 上線須知含鎖的影響、`lock_timeout`、降版前要用 `\copy` 備份 `life_game_results`（因為 pinned 與 seen_at 無法重算）。
- 各表的成長估算與「`life_jobs` 沒有清理機制」都有寫。
- 以上內容與程式的實際行為一致。

### 6. 沒有帶進新問題
- 首審通過的 17 條驗收仍然成立：E1 到 E6 重跑結果都和首審相同，E5 空轉 5 輪列數不變，E6 鎖表與缺表時核心完賽仍是 200。
- 鎖的結論仍然成立：
  - 新聯盟第一次結算時，第二個 worker 等 advisory lock 1.51 秒後逾時並排定重試（E3）。
  - 掃描、領取、執行三個交易一開始都有設 `lock_timeout`，而且是交易層級。
  - 新增的 `ON CONFLICT` 不會引入新的鎖順序。
- 引擎沒有被再改（大小與修改時間都和首審相同）。

### 細節（不擋）
1. **循環模式的錯誤紀錄資訊太少**：`worker.py` 循環的 `except` 只記錄例外類別名稱，沒有 SQLSTATE，也沒有出錯的位置；同一個錯誤若一直存在，每隔 poll 秒就重記一次，也沒有升級警示。不洩漏個資是對的，但正式環境排查會很困難。建議至少記錄 `sqlstate`，並在連續失敗 N 輪後提高警示層級。
2. **停用競態會用掉一次重試機會**：細節 3 的處理方式讓重新接手時 `attempts` 再加 1（E8 實測從 1 變成 2），所以之後若真的失敗，剩下的重試次數少一次。競態的時間窗是毫秒級，影響很小。
3. **測試中的 alembic 升降版沒有逾時保護**：`test_life_settlement.py:919,1011,1020` 與 `test_life_settlement_migration.py` 的升降版走 alembic 自己的連線（`migrations/env.py` 沒有設 `lock_timeout`）。如果有其他連線留著未結束的交易、鎖住 life 表，這些測試會無限等待。BL05 的 migration 測試也是同樣寫法，不是這次新引入的；跑 pytest 時仍建議設總時限。

### 未驗證事項
- README 寫的 Render 計費方式（常駐服務是月費、Cron Job 依執行時間計費）沒有向 Render 查證最新價格。
- 沒有在 Render、Supabase 或 pgbouncer 上實際跑 worker。
- 沒有連正式環境，也沒有讀 `backend/.env`。

### 回退方法
與「BL10 — 審查 1」相同。本次的修改都在同一批 BL10 檔案裡；migration 是直接改 0019，沒有新增版本。若已套用到某個資料庫，先用 `\copy` 備份六張表，再執行 `alembic downgrade 20261219_0018`。

## BL11a — 審查 1

**結果：FAIL**（必修 4 項）

發現：嚴重 0、重要 4（皆列為必修）、細節 5

授權（P01）這一面寫得很紮實，我做的攻擊全部擋下，沒有找到洩漏。不過，有四條驗收條件實測不符：
- 驗收 4：PATCH preferences 會觸發結算寫入。
- 驗收 8：重新定稿後，單張卡回的是舊成績與錯的狀態。
- 驗收 11：等鎖逾時會回 500。
- 驗收 7：特定雙重賽的排序與引擎不一致。

### 審查範圍與檔案確認
- **新檔**：`life/cards.py`（1,216 行）、`schemas_cards.py`、`tests/test_life_cards.py`、`handoff/bl11a/README.md`。
- **`api.py` 屬於 BL11a 的只有三處**，與指派相符：
  - `:43-44` import。
  - `/me` 的 `:122` 與 `:131-132`，填入 `latest_card` 與 `unread_count`。
  - 檔尾 `:512` 的 `include_router(cards_router)`。
  - `can_create` 與 `MeCharacterOut` 的 `draft`、`total`、`top_attributes` 屬於 BL07。
- **`schemas.py`**：只多了 `CardSummaryOut` 的 import 與 `latest_card` 的型別。
- **`test_life_core.py`**：只改了路由白名單那個測試，展開子路由並加入四條新端點。
- **範圍**：
  - migration 仍止於 0019。
  - `settlement.py`、`worker.py`、`models.py` 的修改時間停在 12:01，屬於 BL10。
  - `engine.py`、`creation.py`、`rulesets.py`、`config.py` 的修改時間與大小，都和 BL10 審查時相同。
  - `access.py` 在 13:09 被改過。依背景說明，這是 BL07 的 `can_create`；`cards.py` 只用到 BL05 與 BL06 時就有的函式。
  - 徽章固定回 `[]`，挑戰固定回 `null`。

### 實跑指令與結果
1. **隔離執行**：
   - 用 `scratchpad/bl11a/withdb.sh` 每次新建名稱唯一的 `statscenter_rv_bl11a_<UTC>_<8hex>`。
   - 在沒有 `.env` 的暫存目錄執行，`STORAGE_BACKEND=local`，並用 `timeout -s KILL` 設總時限。
   - 沒有任何一次卡住，所以不需要終止連線；每個暫存庫跑完都已刪除。
   - 本機的 `statscenter_bl07_*`、`statscenter_rv_agy`、`statscenter_rv_claude` 都沒有碰。

   | 範圍 | 結果 |
   |---|---|
   | `test_life_cards.py` 加上 `test_life_core.py` | **63 passed** |
   | 後端全套 | **587 passed、0 failed**。比回報的 586 多 1 項，應該是 BL07 進行中新增的測試；沒有任何失敗。 |
2. **ruff**：`app` 與 `tests` 全部通過。
3. **fixtures 與環境**：
   - fixtures 跑全套前後 shasum 相同。
   - `statscenter_c2` 唯讀檢查仍是 leagues 2、games 6。
   - `git diff --cached | shasum` 仍是 `069a898549e1…`。
4. **審查者實驗**：`scratchpad/bl11a/test_rv_bl11a.py`，共五組。
   - **R1 正式流程**：另起 uvicorn，用真實 HTTP 請求。管理員經由核心 API 完賽、重開、再完賽；`run_worker_once` 用多個 session 執行；角色本人在結算前從未呼叫過 API。
   - **R2 授權攻擊**：直接打 ASGI 應用程式，用應用程式自己的連線，不覆寫依賴。
   - **R3 排序與分頁**。
   - **R4 兩條獨立連線並發**：worker 與 API 各用自己的連線，每個交易都設了 `statement_timeout`。
   - **R5 其他項目**：`/me`、偏好設定、409、查詢次數。

### 驗收逐條
| # | 結果 | 依據 |
|---|---|---|
| 1 四個端點 | ✅ | 路徑、參數與狀態碼都符合設計 §8 |
| 2 從完賽到回顧 | ✅ | 詳見下方「驗收 2 實測」 |
| 3 改判 | ✅ | R1：同一張卡 CON 改為 42.00 + 2.47 = 44.47；資料版本從 2 變成 3；置頂保留，`seen_at` 與原值逐字相同 |
| 4 重看不加點 | ❌ | GET 與 PATCH 卡片確實不寫入（見下方「驗收 4 實測」），但 **PATCH preferences 會新增工作與批次**，見必修 1 |
| 5 未登入仍結算 | ✅ | R1：本人在結算前從未登入，事後讀得到卡片，未讀數為 1 |
| 6 `/me` | ✅（附細節 1） | 草稿角色回 null 與 0；作廢、重開的場次不計入；已讀後未讀數歸零 |
| 7 列表 | ❌（部分） | 分頁、limit、cursor、pinned 篩選與作廢占位都正確；**雙重賽中有一場沒有開賽時間時，順序與引擎相反**，見必修 4 |
| 8 尚未結算 | ❌（部分） | 尚未建卡時正確，見下方「驗收 8 實測」；**重開後再定稿、worker 還沒跑的期間，回的是「修訂中」加上舊成績**，見必修 2 |
| 9 授權 | ✅ | 見下方「授權攻擊」 |
| 10 偏好設定 | ✅（行為本身） | 見下方「驗收 10 實測」；但有必修 1 的副作用 |
| 11 與 worker 並發 | ❌（部分） | 雙方結果都保留；但**等鎖逾時回 500**，見必修 3 |
| 12 未建卡的 PATCH | ✅ | 回 409 `card_not_ready`；六張結算表加上角色表的指紋前後相同 |
| 13 Cache-Control | ✅（附條件） | 200、202、401、403、404、409、422 都帶 `private, no-store`；只有必修 3 的 500 沒有帶 |
| 14 查詢次數 | ✅ | 見下方「驗收 14 實測」 |
| 15 範圍 | ✅（附條件） | 沒有直接寫入結算表的路徑；但 preferences 透過角色版本號間接觸發結算，見必修 1 |
| 16 ruff 與全套 | ✅ | 見上方「實跑指令與結果」 |

**驗收 2 實測（R1）**
- 完賽前 worker 還沒跑時：單張卡回 202，`Retry-After: 5`。
- 跑一輪 worker 後：
  - 日期 2026-04-05，對手是藍隊，比分 1:3 敗。
  - 個人紀錄 `h=2, sh=1`。
  - CON 前值 `"42.00"`、增量 `"3.51"`、後值 `"45.51"`。來源事件是出賽 0.30、安打 2 次 1.60、犧牲觸擊 0.80。
  - STA 的 `skipped_events` 中有 `mvp` / `league_not_recorded`。
  - `state=ready`、`data_version=2`、`ruleset=R1`、`params_version=r1.v1`。
  - 八項屬性全部是字串。
- 回應沒有對手球員的姓名，也沒有 roll_log、batch_id、job_id、result_hash、user_id、player_id、initial_attributes 這些鍵。

**驗收 4 實測（R1）**
- 置頂與已讀之後，連續 8 輪，每輪各做一次 GET 單張、GET 列表、GET `/me`，再交替送 PATCH pinned 與 seen。
- 之後再跑 worker，結果沒有產生任何工作。
- 六張結算表加上角色表的內容指紋前後完全相同，指紋涵蓋 id、狀態、updated_at、hash 與屬性。

**驗收 8 實測**
- 回 202 加上 `Retry-After`，內容是本人當場的即時正式成績（h=2），不是快照。
- 內容只有本人的成績與公開的比分、隊名。
- `attributes` 是空陣列，`ruleset` 是 null。
- 沒有出現 500。

**驗收 10 實測（R5）**
- hidden 與 paused 可以分別設定，重送相同的值會回 200，版本號不變。
- 帶過期的 version 會回 409 `version_conflict`，並附上目前的角色。
- version 帶超過 int64 的值會回 409，不會變成 500。
- 草稿角色回 409 `character_not_active`。
- 封存角色改 paused 回 409 `character_archived`，hidden 照樣可以改。

**驗收 14 實測**
- sc-coder2 的測試量到 limit=1 與 limit=20 都是 **6 次**，我自己重跑也是 6 次。這組量測有效：25 張都是已結算的卡片，比較的是同一個 session 裡的語句數。
- 我另外直接掛在應用程式自己的 engine 上量。這種量法含認證查詢與 pre-ping；頁面混有待結算、修訂中、已取消、已完成四種卡片。
  - limit 為 1、5、20 時都是 **12 次**，固定不變，不會隨張數增加。
  - 多出來的 3 次是待結算占位所需的比分與隊伍查詢，每頁固定。

### 授權攻擊（R2，全部擋下）
- **對照基準**：BL06 `POST /characters/{別人的}/rolls` 回 404，內容是 `{"detail":"not found","code":"not_found"}`，41 bytes。
- **角色 id 攻擊**：60 次探測，四個端點各一次，全部回 404，內容與基準逐位元組相同，也都帶 no-store。
  - 別人的角色、別聯盟的角色、自己帳號在 L2 的角色
  - 999999999、`abc`、`0`、`-1`、`1.0`、`1e3`、`2^63`
  - 阿拉伯數字 `١`、全形 `１`、前綴 `%20` 或 `+`
  - 唯一回 200 的是 `0{自己的 id}`，它等同自己的角色，不算洩漏。
- **用自己的角色配別人的場次**：全部是相同的 404，GET 與 PATCH 都一樣，而且沒有 409。
  - 只有別人出賽、已結算的場次。
  - 只有別人出賽、已定稿但尚未結算的場次。這個時間點最容易用 409 或 202 探測出來，結果仍是 404。
  - 別聯盟的場次、同聯盟上一季的場次（本人在那一季有出賽）。
  - 進行中的場次、不存在的 id、格式錯誤的 id。
  - 因此無法用 200、202、404、409 的差別，探測出別的聯盟或別的賽季有哪些比賽。
- **管理員**：
  - 沒有綁定球員的 admin，打本人角色的四個端點都是 404。
  - 有綁定球員的 admin 只能讀寫自己的角色；打別人的角色是 404。
  - 沒有任何管理用的路由可以讀卡片。
- **同一帳號跨聯盟**：用 L1 的 token 打自己在 L2 的角色是 404；用 L2 的 token 打 L1 的角色也是 404。L2 的 `/me` 只會出現 L2 的角色與卡片。
- **撤銷綁定**：另一條連線把 `players.user_id` 清空並提交後，下一個請求四個端點立刻都回 404，`/me` 變成 unbound。重新綁定後恢復。
- **開關與判定順序**：
  - 試辦名單不含本聯盟、聯盟開關關閉、全域開關關閉，都回 404，與基準逐位元組相同。
  - 全域開關開或關時，super_admin 都回 403，未登入或 token 無效都回 401。新路由沒有打亂判定順序。
  - 對別人的角色送錯誤的 body 或 `limit=51`，回 404 而不是 422，所以沒有因驗證順序而洩漏。
- **R1 與 R2 的回應中，都沒有他人姓名與內部鍵**。

### 必修
1. **PATCH preferences 會觸發結算寫入，而且會讓進行中的結算作廢**（`cards.py:1203` 的 `character.version += 1`）。
   - BL10 掃描器用 `life_characters.version > last_character_version` 判斷要不要建立 `character_replay`（`settlement.py:324`）。提交前檢查也比對角色版本（設計 §7.3 第 4 點）。
   - **實測 R1**：
     - hidden 設為 true，跑 worker，多出 1 筆 `character_replay` 和 1 個新批次：工作從 3 筆變 4 筆，批次從 1 個變 2 個。
     - 再改回 false，又各多 1 筆：工作 5 筆、批次 3 個。
     - 角色屬性沒變，但每次切換都會整季重播一次，留下多餘的工作與批次。
   - **實測 R4**：worker 正在重算這個角色時，使用者切換 hidden，那一批結果被判定為 `discarded_stale` 而丟棄，重新排程後才完成；批次多了 2 個。
   - **違反的條件**：
     - 驗收 4：PATCH 任意多次都不新增工作與批次。
     - 驗收 15：沒有任何會寫入結算表的路徑。
     - 規格 §3.1.2：略過、關閉、重看不改變角色數值。
   - **影響**：使用者反覆切換隱藏，就能讓 worker 不斷整季重播。
   - **建議**：偏好欄位不要動 `version`。可以另開一個偏好專用的版本欄位，但那需要 migration，要先問 Kris。不想動 schema 的話，就不遞增版本，改用 `updated_at` 或比較 hidden、paused 的目前值做樂觀鎖。補一個測試：改偏好後跑 worker，工作與批次數不變。
2. **重開後再定稿、worker 還沒跑完前，單張卡顯示「修訂中」和舊成績**（`cards.py:204-224`、`:959`）。
   - `_effective_card_state` 只有在 `card.state == "ready"` 時，才會因為比賽的 `data_version` 領先而改判成 pending。
   - 重開之後 worker 會把卡片存成 `revising`。比賽再定稿以後，卡片在資料庫裡仍是 `revising`，這個函式就原樣回傳 `revising`。
   - 接著 `:959` 只在 pending 時才重新聚合即時成績，所以 `stats` 用的是重開前的快照。
   - **實測 R1**：再定稿後、worker 還沒跑時，單張卡回 202、`revising`、`skip_growth_reason=game_reopened`，`stats.batting.h=2`。但這時的正式紀錄已經改成 1 安。
   - **違反的條件**：
     - 驗收 8 的「正式成績」。
     - 規格 §13.3：再定稿應回到待結算。
   - worker 停機時，這個狀態會一直持續。列表與 `/me` 用的是同一個函式，所以顯示的狀態也一樣錯。
   - **建議**：比賽是 `final` 而 `game.data_version > card.data_version` 時，不論卡片目前存的狀態是什麼，一律判為 pending，並且回即時成績。補一個「重開 → 再定稿 → worker 執行前」的測試。
3. **網頁端等鎖 5 秒逾時會變成 500，而且沒有帶 no-store**（`cards.py:90`；全專案沒有 `OperationalError` 的處理器）。
   - **實測 R4**：另一條連線持有鎖 7 秒時，PATCH 卡片與 PATCH preferences 都在 5.01 秒後回 **500 `Internal Server Error`**。持有的分別是該卡片列與該角色列的 `FOR UPDATE`。
   - 這個 500 沒有 `Cache-Control`：例外由最外層的 ServerErrorMiddleware 產生，沒有經過 `LifeNoStoreMiddleware`。
   - GET 不加列鎖，不受影響。
   - 正常情況下 worker 持有這兩種列鎖的時間很短。但 Supabase 一旦變慢，或是 BL10 的大批次切換，就可能撞到。
   - **違反的條件**：
     - 設計 §8：不回 500。
     - 設計 §2.4：所有 /life 的回應都帶 no-store。
   - **建議**：在這兩個 PATCH 裡攔 55P03 和 `LockNotAvailable`，回 409 或 503 並附上 `Retry-After`，訊息請使用者稍後再試；補一個用第二條連線持鎖的測試。
4. **雙重賽中有一場沒有開賽時間時，列表順序與引擎相反**（列表在 `cards.py:820-829`，`/me` 在 `:681`，引擎在 `aggregation.py:455-475`）。
   - 引擎的規則：同一天有兩場以上，且其中任何一場沒有開賽時間、或時間重複時，整組退回 `(game_date, game_id)` 排序。
   - 列表的做法：可靠開賽時間和雙重賽場序兩個開關都是 complete 時，一律用 `start_time DESC NULLS LAST` 排序。
   - **實測 R3**：同一天兩場，id 7 在 18:00，id 8 沒有開賽時間。
     - 引擎的順序是 7 → 8，所以 8 是較晚的一場。
     - 列表倒序是 `…, 7, 8`，表示列表認為 7 較晚。兩者相反。
     - 時間相異與時間相同的兩組，結果都一致。
   - **另一處分歧**：列表與 `/me` 用的是 `league_capabilities(settings)`，也就是聯盟目前的開關（`:659`、`:728`）。引擎用的卻是規則集快照裡的開關。R3 中管理員把開關改掉之後，列表就改用 `(date, id)` 排序，但卡片的前後值仍依原本的順序累計，兩邊對不上。
   - **建議**：列表與 `/me` 依同一套規則排序：同一天的一組裡，所有場次都有開賽時間且彼此不同，才用時間排序，否則用 id；開關改讀規則集快照。可以用視窗函式 `count(*)` 與 `count(DISTINCT start_time) OVER (PARTITION BY game_date)` 在 SQL 裡算出來，cursor 也要跟著改。
   - 實際發生的頻率低：要兩個開關都是 complete，同時開賽時間又有缺。不過這是驗收 7 明列的條件。

### 細節（不擋）
1. **`/me` 計入了已改判但還沒重算的卡片**：
   - 有效卡片的條件只看 `state='ready'` 和比賽是 `final`（`cards.py:663`），沒有排除 `game.data_version > card.data_version` 的情況。
   - R5 中改判以後、worker 還沒跑時，`latest_card` 是這一場，狀態為 `pending`，而且這張也算進了未讀數。
   - README 的狀態對照表寫 pending 不計入，兩者不一致。
2. **`{"pinned": "yes"}` 會被接受成 true**：Pydantic 的寬鬆轉型。對使用者無害，但與 extra=forbid 的嚴格度不一致；可以改用 `StrictBool`。
3. **preferences 的 `version` 是選填**：不帶 version 時，後送的請求直接覆蓋前一個。設計 §16.1 也沒有要求一定要帶，所以可以接受；README 已寫建議前端帶上。
4. **列表裡尚未建卡的占位，和單張卡的判斷依據不同**：
   - 列表只看打序與投球列。
   - 單張卡看 BL08 聚合有沒有本人的紀錄。
   - 若聚合也會為缺賽的名單球員產生紀錄，就可能出現列表沒有這一場，單張卡卻回 202 的情形。資料都是本人自己的，不算洩漏。
5. **R1 的兩次完賽，都在背景觸發了戰報圖片的產生**（核心既有行為），沒有影響結算。

### 獨立判斷
**a. 給 BL11b 用的回應結構**

整體可用，狀態也夠穩定。派 BL11b 前建議補齊或寫清楚以下幾點：
1. **`events[].base_value` 是該事件的合計值，已經乘上次數**：例如安打 2 次是 `"1.60"`，不是單次 0.80。這項之後還要再乘一致性、流派權重與遞減倍率，才是實際增量，但 API 沒有回每個來源的實際貢獻。前端如果要顯示「安打 → CON +x」，得自己乘，而且四捨五入後加總可能和 `delta` 對不上。建議由後端回每個來源的 `actual_contribution`，或在 README 寫明「只顯示來源名稱，不逐項顯示數值」。
2. **代碼對照表**：`events[].code`、`skipped_events[].reason`（例如 `league_not_recorded`）、`skip_growth_reason`（例如 `before_activation`、`appearance_unknown`、`absence_*`、`game_reopened`、`game_void`、`removed_from_game`）、`team_result`、`appearance_status`，README 都沒有列出值域。前端需要完整清單才能做中文對照。
3. **「本聯盟未記錄」**：
   - 屬性這一層有 `skipped_events.reason=league_not_recorded`，前端分得出來。
   - 個人成績這一層（`stats.batting` 與 `pitching`）一律是整數 0，分不出「未記錄」和「真的是零」。規格 §3.1.2 要求這種項目標示「本聯盟未記錄」。前端得自己把 `/me.capabilities` 對到各個成績欄位，這份對照沒有任何文件。建議後端在 `stats` 附上一份 `not_recorded: [...]`。
4. **狀態**：
   - 待結算是 `pending`，已完成是 `ready`，修訂中是 `revising`，已取消是 `cancelled`，另外還有 `needs_review`。
   - 規格 §13.3 的「**等待定稿**」沒有對應：還沒定稿的比賽不會出現在列表裡，單張卡回 404。前端無法顯示「這場等待定稿」。若產品要顯示這個狀態，需要後端補；若不需要，請在 README 寫明。
   - 必修 2 修好以前，「修訂中」與「待結算」會被搞混。
5. **角色首頁缺少目前的八項屬性**：`life_character_state.current_attributes` 與本季高點，BL11a 沒有任何端點回傳。`/me` 只有初始值，加上 BL07 的 `top_attributes` 與 `total`。BL11b 的角色首頁要顯示八項屬性的現值，需要有一個端點補上，例如由 `/me` 帶 `current_attributes`。
6. **其他欄位都可以直接用**：
   - 摘要的 `attribute_changes` 只列有變化的屬性，數值是字串。
   - `retry_after_seconds`、`next_cursor` 與 `has_more`。
   - 比分已經換算成我隊與對手。

**b. hidden 與 paused 的實際效果**
- **hidden**：除了存起來、在 `/me` 回傳之外，**沒有任何作用**。
  - `/me`、列表、單張卡照常回傳全部內容（R5）。
  - M1 沒有任何公開或他人可見的頁面，所以「隱藏」其實沒有對象。
  - UI 若寫「隱藏我的野球人生」，使用者會以為有東西被藏起來了。建議前端明說「目前只有你本人看得到；隱藏會在之後的公開功能生效」，或是 M1 先不顯示這個開關。
- **paused**：結算照常進行。這是規格的試辦預設，回應也附了 `paused_settlement_note` 說明，這部分沒有誤導。但 M1 也沒有任何「新互動」可以被停止，挑戰要到 BL13 才有，所以目前同樣沒有實際作用。
- **兩者都有必修 1 的副作用**：每切換一次就整季重播一次。
- **sc-coder2 自定的規則是合理的**：
  - 草稿角色回 409：草稿還沒有任何可隱藏或可停玩的內容。
  - 封存角色只能改 hidden：封存後本來就沒有新互動，paused 沒有意義；hidden 屬於隱私控制，應該保留。

**c. README 與實際行為的出入**
1. 「202 的 stats 由聚合層即時帶出」：只有 pending 時成立；revising 回的是快照（必修 2）。
2. 狀態對照表寫 pending 不計入 `latest_card` 與 `unread_count`：實際上會計入已改判但還沒重算的卡片（細節 1）。
3. 範例的 `params_version` 寫 `"r1-2026.1"`，實際值是 `"r1.v1"`。
4. 沒有說明 `base_value` 是合計值，也沒有列出各種代碼的值域（見 a 的第 1、2 點）。
5. 錯誤碼對照表沒有列出逾時的情形，目前實際是 500（必修 3）。
6. 其他部分與實測相符：判定順序、404 的形式、422 與 `invalid_cursor`、409 的三種代碼、`Retry-After`、分頁做法，以及要求前端離開頁面就停止輪詢。

### 沒有驗證的部分
- 沒有在 Render 或 Supabase 上實際量測鎖等待。
- 前端尚未開發，這次只依 README 判斷前端是否能用。
- 沒有連正式環境，也沒有讀 `backend/.env`。

### 回退方法
BL11a 沒有 migration。要回退時：
- 刪除新檔 `cards.py`、`schemas_cards.py`、`test_life_cards.py`、`handoff/bl11a/`。
- 在 `api.py` 拿掉 import 與 `include_router`，`/me` 改回固定 `latest_card=None`、`unread_count=0`。
- `schemas.py` 的 `latest_card` 改回原本的型別。
- `test_life_core.py` 白名單裡的四條路由拿掉。

注意 `api.py`、`schemas.py`、`test_life_core.py` 同時有 BL07 的修改，請手動挑掉 BL11a 那幾行，不要整檔還原。

---

## BL07 — 審查 1

- **結果**：**PASS**
- **發現**：嚴重 0、重要 0、細節 4
- **審查範圍（僅 BL07）**：
  - 後端小補：`backend/app/life/api.py`（`life_league_id`、`/me` 帶 `can_create`/`total`/`top_attributes`）、`schemas.py`、`access.py`（`can_create`、`player_inactive` 文案）、`backend/tests/test_life_creation.py`（`slow_commits`、`count_character_updates`、`test_frontend_shared_catalog_matches_backend`）、`test_life_core.py`、`handoff/bl06/README.md`
  - 前端新增：`frontend/src/api/life.ts`、`frontend/src/life/`（含 `__fixtures__/creation-catalog.shared.json`、`testing/fakeLifeServer.ts` 與 6 支測試檔）、`frontend/src/pages/life/`（創角頁、步驟、雷達圖、數值表、CSS、測試）
  - 前端修改：`App.tsx`、`pages/MyTeamPage.tsx`、`pages/PlayerPage.tsx`、`api/client.ts`、`auth/AuthContext.tsx`、`components/LeagueSwitcher.tsx`、`public/sw.js`
  - 證據與腳本：`handoff/bl07/`（README、run_backend_tests.sh、mock-api.ts、screenshots.py、checks logs、34 張 360/1280 截圖）
  - 確認未動：`frontend/package.json`、`frontend/package-lock.json`、`ScoreEntryPage.tsx` 與 `scoreEntry/`（維持 05:53–05:55 BL03 時間戳）、部署設定；暫存區雜湊 `git diff --cached | shasum` 維持 `069a898549e1fe0a529cf3247078ceff84886260`。

### 實跑指令與結果

1. **前端靜態檢查與單元測試**：
   - `cd frontend && npx tsc -b`：`rc=0`
   - `cd frontend && npx eslint .`：`rc=0`（0 errors，6 warnings 皆屬既有檔案）
   - `cd frontend && npx vitest run`：**20 files, 177 passed**（5.25s）
2. **後端 ruff 與全套測試（確認 `handoff/bl07/run_backend_tests.sh` 安全隔離後執行，設 `PYTEST_TIME_LIMIT=420`）**：
   - `PYTEST_TIME_LIMIT=420 bash handoff/bl07/run_backend_tests.sh`（`LIFE_ENABLED=<unset>`）：`ruff rc=0`，`pytest rc=0`（**587 passed, 1 warning in 183.21s**），暫存庫 `statscenter_bl07_20261219133444_94245` 已 DROP。
   - `LIFE_ENABLED=true PYTEST_TIME_LIMIT=420 bash handoff/bl07/run_backend_tests.sh`：`ruff rc=0`，`pytest rc=0`（**591 passed, 1 warning in 184.07s**，多出的 4 筆為並行修正中的 BL11a 新增測例），暫存庫 `statscenter_bl07_20261219133835_95295` 已 DROP。
3. **真實後端＋真實前端 Playwright 360 px 端到端實測（自建獨立暫存庫 `statscenter_rv_bl07_*` 與 `statscenter_rv_bl07_ab_*`，結束皆已關伺服器並 DROP）**：
   - 啟動真實 `uvicorn app.main:app`（`LIFE_ENABLED=true`、`LIFE_PILOT_LEAGUE_IDS=<lg_id>`、`STORAGE_BACKEND=local`、空 cwd 不讀 `.env`）＋真實 `npx vite`（360×800）：
     - 帳號 A 進他人球員頁 → 無野球人生入口；進本人球員頁 → 點「開始創角」→ 完整走完身分確認 → 城市球場 → 打者世家 → 伺服器真亂數擲骰 `[2, 6, 3, 4, 6]` → 重擲彈窗按取消不消耗 → 逐顆配點 → 確認（總點數 `271`）→ 新人球探報告（SVG 雷達圖＋數值表＋兩項優勢）→ 重整頁面仍由真實 `GET /life/me` 完整還原。全程每步驗證 `scrollWidth <= innerWidth` 且零 page error。
     - **A→B 帳號 SPA 切換防閃現實測**：帳號 A 看完新人報告後於頁面內按「登出」，安裝 `MutationObserver` 監測整個 DOM 變化後立即登入帳號 B（SPA 直接導回 `/life/create`）→ 畫面顯示帳號 B（海線漁港／投手世家），**全程測得帳號 A 私人資料閃現次數 = `0`**。
     - 未綁定隊長進 `/my-team` → 顯示「尚未連結球員，請聯絡聯盟管理員」且無水平捲動；`super_admin` 進 `/life/create` → 被導離至 `/games`。
4. **截圖抽查**：實際檢視 `handoff/bl07/screenshots/` 中 `360-02-origin.png`、`360-06-cap-reason.png`、`360-10-scout-report.png`、`360-13-offline.png`、`360-17-keyboard-focus-die1.png`、`360-18-keyboard-report-focus.png`，版面、焦點外框、離線提示、超限紅框與雷達圖均與程式實測相符。

### 逐項驗收結果

#### A. 後端小補
1. **並發確認／並發建立測試加強**：PASS。`test_life_creation.py:782-894` 加入 `slow_commits()`（`before_commit` sleep 0.3s）與 `count_character_updates()`（斷言 `UPDATE life_characters` 剛好 1 次）；拿掉 `.with_for_update()` 或 `advisory_xact_lock` 皆能穩定抓出回歸。
2. **`create_character` 三層開關依賴注入**：PASS。`api.py:329-358` 改用 `Depends(life_league_id)`，三層開關任一層未過時即使送畸形 body 亦一律回 `404`。
3. **`player_inactive` 文案**：PASS。`access.py:88` 已改為「球員或所屬球隊不是在隊狀態，不能建立或繼續創角」。
4. **`GET /life/me` 補欄位與斷言未放寬**：PASS。`player.can_create` 與 `check_can_create` 共用判定；`character.total` 與 `character.top_attributes` 僅於 `active` 有值且共用 `creation.top_two` 排序；`test_life_core.py` 維持全欄位精確比對，無外洩不當欄位。
5. **`handoff/bl06/README.md` 更新**：PASS。已改為「已核定：設計 §6.4」並補齊 BL07 前後端小補紀錄。

#### B. 前端驗收
1. **入口與可見性**：PASS。`MyTeamPage` 與 `PlayerPage` 僅加入 `<LifeEntry />`；`super_admin` 不渲染也不打 `/life/me`；未開啟／載入中／錯誤安靜隱藏不報錯；未綁定於我的球隊顯示引導文案、他人球員頁完全不顯示。
2. **規格 §13.1 完整流程**：PASS。五出身並列比較表含增量與總點數；流派預覽上限、加權與聯盟缺失訊號（含素人賽季起訖日）；逐顆配骰與單顆／全部撤回；超過 +12 直接呈現後端原因；重擲確認框取消不消耗；確認頁核對合計、流派、開通時間與季內鎖定；新人球探報告含純 SVG 雷達圖、數值表、兩項優勢與回球員頁連結。
3. **規格算例 266**：PASS。城市球場＋打者世家、`[6,4,3,2,1]` 配 CON/POW/EYE/SPD/STA → 合計 `266`、優勢 `CON/EYE`（單元測試與共用 JSON 驗證一致）。
4. **草稿恢復與 409 重畫**：PASS。`stepFor` 依伺服器狀態恢復步驟；409 以 `conflictCharacter(err)` 更新 cache、重置本地選擇並提示。
5. **重送安全與 `Idempotency-Key` 生命週期**：PASS。送出時按鈕停用並以 `busyRef` 擋連點；`rerollKeyFor(characterId)` 於送出前產生並存入 `sessionStorage`：網路失敗或 5xx 保留同鍵供重試（且非 409 失敗一律先 `lifeQuery.refetch()` 確認原交易結果），成功或 4xx 立即 `forgetRerollKey`，登出／換帳號／切聯盟全部清除。不會出現「已成功重試換新鍵」或「成功後誤用舊鍵」。
6. **錯誤處理與錯誤碼對照**：PASS。401 由共用 client 清登入並導回登入頁；`errors.ts` 覆蓋後端所有 16 個錯誤碼（含 `attribute_dice_cap` 原文與 `reroll_used`），文案中性且與後端一致。
7. **360 px、鍵盤、無障礙與動畫**：PASS。360 px 實測零水平捲動；原生 radio + 可聚焦按鈕 + 換步聚焦標題 + `aria-current="step"` + `aria-live="polite"` + 狀態同時有圖示與文字；SVG 雷達圖帶 `role="img"`、`<title>`、`<desc>` 並配數值表；擲骰動畫可按「略過動畫」且遵循 `prefers-reduced-motion: reduce`。
8. **私人資料與快取**：PASS。`sw.js:51,90-92` 以 `url.pathname === "/api/v1/life" || url.pathname.startsWith("/api/v1/life/")` 精準排除 `/api/v1/life` 與其子路徑且不誤傷 `/api/v1/lifestyle`；`AuthContext`（登入、登出、過期、`markAuthenticated`）與 `LeagueSwitcher` 皆呼叫 `clearLifeData`；已於真實瀏覽器實測 A→B 帳號切換 0 次閃現；離線時顯示提示並停用所有寫入操作。
9. **前後端共用靜態對照**：PASS。共用 JSON 置於 `frontend/src/life/__fixtures__/creation-catalog.shared.json`，前端 `catalog.test.ts` 與後端 `test_life_creation.py::test_frontend_shared_catalog_matches_backend` 皆讀同一份檔並逐項比對出身加成、流派上限與權重（含 `engine._lineage_weight`）及規格算例，任一邊改數值另一邊測試即失敗。
10. **零新套件與相容性**：PASS。`package.json` 與 `package-lock.json` 未變；雷達圖純 SVG；`client.ts` 僅為 `ApiError` 新增可選屬性 `body` 並匯出 `apiFetch`，對既有呼叫端 100% 向後相容。
11. **文案品質**：PASS。全繁體中文、用語中性、無貶損字眼、無真實球員姓名。
12. **前後端全套檢查**：PASS（前端 `tsc`／`eslint` 0 error、`vitest` 177 passed；後端 `ruff` 0 error、`pytest` 587 與 591 passed）。
13. **範圍遵守**：PASS。未實作 BL11b 畫面，未改 `ScoreEntryPage`、`scoreEntry/` 或部署設定。

### 必修項目
無。

### 細節（不擋，4）

1. **`frontend/src/life/LifeEntry.tsx:61`**：條件 `!canCreate && character?.status !== "active"` 在「角色已 `archived` 且 `canCreate` 為 `false`」時，會同時顯示「本季角色已封存」與「目前不能建立或繼續創角…」，略顯重複；可收斂為 `!canCreate && (!character || character.status === "draft")`。
2. **`frontend/src/life/testing/fakeLifeServer.ts:231-247`**：假伺服器只在 `POST /characters` 檢查 `canCreate`（未在 `/rolls`、`/allocation`、`/confirm` 檢查），且 `enabled === false` 時未對四條寫入路由回 `404`。雖未影響本次真實後端實測結果，建議後續補強以保持與後端協定一致。
3. **`frontend/src/auth/AuthContext.tsx:37-55`**：`clearLifeData` 清掉了 `["life"]` 與重擲鍵（已實測一般帳號 A→B 零閃現），但既有 `AuthContext` 未在登出時清 `["me"]`，若一般帳號登出後同分頁改登 `super_admin`，在 `["me"]` 重抓完成前的瞬間可能仍發 1 次回 403 的 `GET /life/me`（無資料外洩，屬既有架構）。
4. **`frontend/src/pages/life/RadarChart.tsx:31`**：SVG `<desc>` 目前寫死「八項初始值」，BL11b 角色首頁重用呈現成長後屬性時建議改為可傳入標籤前綴。

### 獨立判斷（a、b、c、d）

#### (a) sc-coder 的三個設計選擇是否合理
- **`player.can_create` 只表示「能否建立或繼續草稿」、不看是否已有角色**：**合理**。將資格條件與角色狀態解耦，語意正交，前端不需反推原因就能分別呈現「已封存」「已確認看報告」「草稿暫停中」。
- **尚未擲骰的草稿恢復到「擲骰」步驟**：**合理**。草稿既已存妥出身與流派，直接進入擲骰減少重覆點擊，且仍提供「上一步：流派」供擲骰前返回修改。
- **五顆配完的草稿恢復到「確認」步驟**：**合理**。銜接最後一步最流暢，且確認頁保留「返回調整配點」可退回改配點或重擲。

#### (b) 三個已知限制對試辦的影響與 B 階段結束前應補項目
1. **「我的球隊」僅限隊長（`power`），一般球員只能從本人球員頁進入（影響：高 → 建議 B 階段結束前於 BL11b 補齊）**：一般隊員需點「球隊 → 自己隊 → 自己名字」三層才看得到入口，可發現性低。不需放寬隊長邀請頁權限，建議於 BL11b 在導覽列或個人選單增加「野球人生」／「我的球員頁」直達入口（僅在功能開啟且非 super_admin 時顯示）。
2. **確認頁未說明季中創角的補算範圍（影響：中 → 建議 B 階段結束前於 BL11b 補齊）**：規格 §2.1 要求確認前明列生效時間及補算範圍；目前僅說明開通後開賽才計入屬性，尚未明列「本季先前已完賽場次會補產賽後紀錄卡／里程碑、但不回補八項屬性」（試辦暫行規則 §10.1）。補上明確說明文案（若後端能帶場數更佳）可避免季中創角玩家誤會。
3. **離線時未顯示「本人上次同步時間」（影響：低 → 可延至 BL11b 或試辦後視需求評估）**：M1 創角為純寫入流程且 `sw.js` 刻意不快取 `/api/v1/life/`，離線無法進行創角操作；待 BL11b 出現賽後卡閱讀頁時再決定是否顯示上次讀取時間即可。

#### (c) 假 API 伺服器與真實後端的一致性＋真實前後端實測結果
- 主流程回應結構、409 `character` 附載與主要錯誤碼皆與真實後端一致；差異僅在假伺服器省略了部分次要防線（見細節 2，及 `season: null`/`season_not_current`/`archived`/畸形配點與真實 cookie refresh 流程）。
- 本次已啟動真實 FastAPI 後端（獨立暫存庫、`LIFE_ENABLED=true`、試辦名單開啟）＋真實 Vite 前端，以 Playwright 360 px 實際走完整套創角、重整還原、A→B 帳號 SPA 切換防閃現、未綁定隊長與 `super_admin` 攔截，全數一次通過，確認不存在「假伺服器過、真後端壞」的介面問題。

#### (d) 頁面與模組結構對 BL11b 沿用是否方便
- **非常適合沿用**：`src/api/life.ts`、`src/life/lifeCache.ts`（統一以 `["life"]` 作為私人快取根鍵，BL11b 新增查詢自動繼承登出／換帳號／切聯盟清除機制）、`useLifeMe`、`catalog.ts`、`errors.ts`、`RadarChart`（已支援動態刻度上限）與 `AttributeTable` 切分乾淨。
- BL11b 接手時只需小幅擴充：(1) 讓 `RadarChart` 的 `<desc>` 與 `AttributeTable` 支援小數屬性值（如 `"45.51"`）；(2) 將 `LifeEntry` 在 `active` 狀態的連結導向角色首頁 `/life`，再由首頁銜接新人報告與逐場卡。

### 未驗證事項
- 未連線正式環境或 Supabase，未讀取 `backend/.env`。
- 未部署與未安裝任何套件。

### 回退方法
- BL07 沒有 migration。回退時刪除 `frontend/src/api/life.ts`、`frontend/src/life/`、`frontend/src/pages/life/`、`handoff/bl07/`，還原 `frontend/src/{App.tsx,api/client.ts,auth/AuthContext.tsx,components/LeagueSwitcher.tsx,pages/MyTeamPage.tsx,pages/PlayerPage.tsx}`、`frontend/public/sw.js` 以及後端小補（注意 `backend/app/life/api.py`、`schemas.py`、`test_life_core.py` 同時含 BL11a 改動，回退時須挑出 BL07 部分）。

## BL11a — 審查 2

**結果：FAIL**（必修 2 項）

發現：嚴重 0、重要 2（列為必修）、細節 4

**首審的四項必修**
- 必修 1、2、3 已修好，實測通過。
- 必修 4 只修好大半：同一天只有本人出賽的場次時，排序已經一致；本人沒有出賽的同隊場次、或修訂中與已作廢的場次排在同一天時，仍會不一致。

**指定一併修的項目**
- 細節 1、2、4 都已修好。
- 給前端的缺口，除了 `not_recorded` 對照表，其餘都已補齊。

**這次的兩項必修**
- 必修 1：`not_recorded` 漏列欄位，規格 §3.1.2 的例子「未記被安打不能視為零安打」就會出錯。
- 必修 2：上面說的排序殘餘情況。

### 審查範圍與檔案確認
- **有改動的檔案**：`cards.py`（1,446 行）、`schemas_cards.py`、`test_life_cards.py`、`test_life_core.py`（白名單加了 `GET …/state`）、`handoff/bl11a/README.md`。
- **確認沒被改的檔案**：修改時間與大小都和首審時相同。
  - `api.py`（19,660 bytes，13:11）、`schemas.py`（4,794 bytes，13:11）
  - `access.py`、`settlement.py`、`worker.py`、`models.py`、`engine.py`、`aggregation.py`、`capabilities.py`、`creation.py`、`rulesets.py`
- **migration** 仍止於 0019。
- 已重讀設計 §8 的「BL11a 補充」與 README。

### 實跑指令與結果
1. **隔離執行**：
   - 每次新建名稱唯一的 `statscenter_rv_bl11a_<UTC>_<8hex>`，在沒有 `.env` 的暫存目錄執行，`STORAGE_BACKEND=local`，並用 `timeout -s KILL` 設總時限。
   - 沒有任何一次卡住，所以不需要終止連線；每個暫存庫跑完都已刪除，沒有殘留。
   - 其他資料庫都沒有碰。

   | 範圍 | 結果 |
   |---|---|
   | 後端全套 | **591 passed、0 failed**，182 秒，與回報一致 |
   | `test_life_cards`、`test_life_core`、`test_life_creation` | **126 passed** |
2. **ruff**：全部通過。
3. **環境**：
   - fixtures 跑全套前後 shasum 相同。
   - `statscenter_c2` 唯讀檢查仍是 leagues 2、games 6。
   - `git diff --cached | shasum` 仍是 `069a898549e1…`。
4. **審查者實驗**：
   - 首審的 R1 到 R5 全部重跑，5 項通過，見下方「沒有帶進新問題」。
   - 新增 `scratchpad/bl11a/test_rv_bl11a2.py`，共 5 項。

   | 實驗 | 內容 |
   |---|---|
   | Q1 | 偏好、重開與再定稿、作廢、嚴格布林、貢獻值 |
   | Q2 | 排序，涵蓋 6 種同一天的組合，以及分頁與各種 cursor |
   | Q2B | 開關不是 complete 時的排序，以及查詢次數 |
   | Q3 | 並發、503、只攔鎖逾時、連線是否乾淨 |
   | Q4 | 貢獻值的上限與不計成長、`not_recorded`、state 端點與它的授權 |

### 複審逐項
| # | 結果 | 依據 |
|---|---|---|
| 1 偏好不動版本 | ✅ | 見下方「項目 1 實測」 |
| 2 再定稿顯示待結算 | ✅ | 見下方「項目 2 實測」 |
| 3 503 busy | ✅ | 見下方「項目 3 實測」 |
| 4 排序 | ❌（部分） | 見必修 2 與下方「項目 4 實測」 |
| 5 `/me` 排除還沒重算的卡片 | ✅ | R5：改判後、worker 執行前，`latest_card` 改成前一張已完成的卡片，未讀數從 4 降到 3 |
| 6 嚴格布林 | ✅ | `"yes"`、`"true"`、`1`、`0` 都回 422，四個欄位都驗過 |
| 7 列表占位與單張卡用同一依據 | ✅ | 單張卡與 PATCH 都改用 `_player_participated_in_game`，與列表共用 `_player_participation_clause` |
| 8 contribution | ✅ | 見下方「項目 8 實測」 |
| 9 `not_recorded` | ❌ | 見必修 1 |
| 10 state 端點 | ✅ | 見下方「項目 10 實測」 |
| 11 README | ✅（附條件） | 見下方「項目 11 實測」；只有 `not_recorded` 對照表跟著必修 1 一起錯 |
| 12 沒有帶進新問題 | ✅ | 見下方「沒有帶進新問題」 |
| 13 ruff、BL11a 測試與全套 | ✅ | 見上方「實跑指令與結果」 |

**項目 1 實測（偏好不動版本）**
- 改偏好時：
  - 連續改 6 次，其中三次帶了 `version`（999、1，還有一次同時改兩個欄位），全部回 200，角色版本始終是 1。
  - 之後跑 worker，沒有產生任何工作。六張結算表加上角色版本的指紋前後相同（Q1）。
- worker 計算中改偏好：
  - 在 worker 的提交前掛鉤裡送 PATCH hidden，回 200。
  - 那一批結果照常 `done`，沒有被丟棄；批次只多了改判本來就會產生的 1 個（Q3、R4）。
- 兩個請求同時改不同欄位：
  - 另一條連線持有角色列鎖時，同時送出只改 hidden 與只改 paused 的兩個請求。
  - 鎖放掉後兩個都回 200，最終兩個欄位都是 true，沒有互相蓋掉（Q3）。
- BL06 的創角流程：`version` 的用法不受影響，`test_life_creation` 全部通過；偏好端點在草稿階段回 409，不會和創角的版本號混在一起。

**項目 2 實測（再定稿顯示待結算）**
- 重開後再定稿、worker 執行前：
  - 單張卡回 202 `pending`，`Retry-After: 5`，`skip_growth_reason` 是 null，即時正式成績 `h=1`。
  - 列表顯示 pending；`/me` 不再把這張當成最新一張。
- worker 跑完：卡片恢復 ready，CON 是 42.00 + 2.47 = 44.47，資料版本從 2 變 3，置頂保留，`seen_at` 與原值逐字相同（R1）。
- 反方向沒有被誤判：比賽重開中仍回 202 `revising` 與 `game_reopened`；作廢後在 worker 執行前、後都是 `cancelled` 與 `game_void`（Q1）。

**項目 3 實測（503 busy）**
- 另一條連線持有卡片列或角色列的鎖 7 秒時：
  - 兩個 PATCH 都在 5.0 秒後回 **503**，內容是 `{"code":"busy"}`，帶 `Retry-After: 3` 與 `private, no-store`。
  - 下一個請求回 200，`pg_stat_activity` 裡沒有停在交易中的閒置連線。
- 攔截的範圍只限鎖逾時：
  - 判斷依據是 sqlstate 55P03 或 `LockNotAvailable`，其他錯誤會原樣拋出。
  - 實測把鎖等待改為不限、另設 `statement_timeout` 1 秒後，同樣的情境回 **500**（57014），沒有被吞成 503；之後的請求正常。

**項目 4 實測（排序）**
- 規則集快照開關是 complete 時，以下幾組都與引擎一致：
  - 同一天兩場，一場沒有開賽時間。
  - 開賽時間和 id 先後相反。
  - 開賽時間相同。
  - 同一天三場，其中一場沒有開賽時間。
  - 跨日。
- 開關不是 complete 時，28 場的順序也與引擎一致（Q2B）。
- 開關改讀規則集快照：管理員事後改掉開關，列表順序不變。
- cursor：
  - 翻頁期間插入較晚與較早的新比賽，結果不重複、不遺漏。
  - 首審的舊格式 cursor（兩種）、`f=2`、`25:00`、超大的 id、陣列、300 字元，全部回 422。
- 查詢次數：limit 為 1、5、20、50 時都是 9 次，固定不變。
- **不一致的組合**：同一天有本人沒出賽的同隊場次，引擎與列表的順序相反，見必修 2。

**項目 8 實測（contribution）**
- 規格算例：CON 的三個來源是 0.39、2.08、1.04，合計 3.51。八項屬性的來源合計都等於該屬性的 delta。
- 改判後是新的值（安打的貢獻從 2.08 變成 1.04），該場有 11 筆舊事件被標為取代，新值裡不含它們。
- 被截到上限的場次（CON 98 → 99，增量 1.00）：四個來源依比例分攤成 0.05、0.44、0.15、0.36，合計 1.00。
- 不計成長的場次（`before_activation`）：沒有任何來源事件。
- 缺賽調整在 M1 無法觸發，因為結算不會帶入 `game_available_roster`。讀程式碼確認：這種情況下，整個增量都歸到第一個來源，合計仍然相等。

**項目 10 實測（state 端點，Q1、Q4）**
- 結算前回初始值與 0；結算後回目前值與本季高點，數值都是字串。
- 草稿角色回 200，三個屬性物件都是 null。這個做法合理，和列表一樣。
- 9 種攻擊 id 都回與 BL06 逐位元組相同的 404：
  - 別人的、別聯盟的、草稿的、不存在的
  - `abc`、`0`、`-1`、`2^63`、全形數字
- admin 讀不到，super_admin 回 403，未登入回 401，試辦名單不含本聯盟與全域開關關閉時回 404。
- 回應不含內部識別碼。

**項目 11 實測（README）**
- 五組代碼值域與程式裡的列舉逐一核對，完全一致：
  - EventCode 16 個
  - EventSkipReason 1 個
  - GrowthSkipReason 4 個，加上卡片層的 3 個
  - TeamResult 4 個
  - AppearanceStatus 3 個
- 下列說明也都正確：503 busy、偏好不需要 version、`params_version` 的值 `r1.v1`、等待定稿回 404、hidden 與 paused 在 M1 沒有效果且前端先不顯示、pending 不計入。

### 必修
1. **`stats.not_recorded` 的對照表漏列欄位**（`cards.py:88-105` 的 `STAT_CAPABILITY_FIELDS`，README 的對照表也一樣）。
   - **依據**：BL04 §4.1 的開關定義（`handoff/BL04_DATA_CAPABILITY.md:286-297`）。
     - `pitching_core` 只涵蓋 `outs/so`。
     - 被安打、四壞與觸身屬於 `pitching_bf_control`（「bf + 零四死／低安打」，預設 undetermined）。
     - `batting_core` 是 `pa/ab/h/bb+hp/so`，保送和觸身是合在一起計的。
     - 要分開保送與觸身，另外要看 `batting_bb_separate`。
   - **程式的對照**：
     - `pitching.h`、`pitching.bb`、`pitching.hp`、`pitching.hr`、`pitching.r`、`pitching.er` 都掛在 `pitching_core` 底下。
     - `batting.r`、`batting.bb`、`batting.hp` 掛在 `batting_core` 底下。
     - `batting_bb_separate` 沒有對到任何欄位。
   - **實測 Q4**：用試辦預設開關時，`not_recorded` 只有 `b2/b3/hr/rbi/sb/cs/sh/sf/e/position_codes/pitching.bf/is_mvp`，**沒有 `pitching.h`**。前端會把聯盟沒記錄的被安打顯示成 0，正好違反規格 §3.1.2 的例子「未記被安打不能視為零安打」。
   - **建議**：
     - `pitching.h`、`pitching.bb`、`pitching.hp` 改掛 `pitching_bf_control`。
     - `batting.bb`、`batting.hp` 改掛 `batting_bb_separate`。前端在這個開關沒有開時，顯示 `bb+hp` 的合計。
     - `batting.r`、`pitching.hr`、`pitching.r`、`pitching.er` 在 BL04 沒有任何開關涵蓋。M1 最保守的做法是一律列入 `not_recorded`，或請 sc-planner 補一份開關定義。
     - 補一個用預設開關斷言 `pitching.h` 在清單裡的測試。README 的對照表要一起改。
   - **欄位名稱與結構都不用改，只有清單的內容會變**，所以 BL11b 可以照現在的結構開工。
2. **同一天的分組依據與引擎不同，仍有排序相反的情況**（`cards.py:287-363` 的 `_build_ordered_game_cte`，對照 `aggregation.py:947-958`）。
   - **引擎的分組**：看本人那天所有已定稿的場次，加上**本人所屬球隊**那天所有已定稿的場次（包括本人沒出賽的），只看 final。
   - **CTE 的分組**：只看本人有參與的場次，外加所有已有卡片的場次（包括修訂中、已作廢的）。
   - **實測 Q2 組合 E**：同一天三場，本人出賽兩場（21:00、08:00），球隊另有一場本人沒出賽、也沒有開賽時間。
     - 引擎因為整組有一場缺時間，退回 id 排序：12 → 13。
     - 列表的分組裡只有兩場有時間的比賽，所以依時間排：13 → 12。兩者相反。
   - **反方向也可能發生**：同一天有兩場已定稿、時間都有，再加一場修訂中或已作廢、沒有時間但已有卡片的比賽時，CTE 會整組退回 id 排序，引擎卻依時間排。
   - **觸發條件很窄**：要兩個時間開關都 complete，同一隊同一天有三場以上，而且其中有缺時間或非 final 的場次。不過指派明列「排序與引擎一致」，而且程式的註解宣稱完全一致。
   - **建議**：
     - `day_stats` 改成依「該日、本人當場所屬球隊」計算。實作上可以是：同一天中，主隊或客隊與本人那幾場比賽相同的所有 final 場次，再加上本人自己的 final 場次。
     - 非 final 的場次不要算進分組統計。
     - 補上 Q2 的組合 E 作為測試。

### 細節（不擋）
1. **state 的 `settled_games_count` 會算進不計成長的卡片**，例如創角前的場次。Q4 的結果是 2：一場 `before_activation`，一場計成長。這可以接受，但 README 要寫明是「已結算卡片數，不是計成長的場數」。另外 README 說 state 的欄位「全部字串」，但 `settled_games_count` 是整數。
2. **preferences 的 `version` 寫著「帶了亦忽略」，但帶非整數仍回 422**，例如 `"x"`。這對前端無害，README 寫清楚就好。
3. **除了鎖逾時以外的資料庫錯誤，回的 500 沒有帶 no-store**：例外由最外層的 ServerErrorMiddleware 產生，這是既有行為，內容只有通用的錯誤文字，不含私人資料。
4. **`last_settled_at` 用的是 `life_character_state.updated_at`**：它代表最後一次切換到新批次的時間，不一定對應某一場比賽。拿來顯示「最後更新」沒有問題。

### 沒有帶進新問題
- **R2 授權攻擊重跑**：
  - 60 次探測全部回與 BL06 逐位元組相同的 404。唯一回 200 的是 `0{自己的 id}`，它就是自己的角色。
  - 用自己的角色配別人的、別聯盟的、上一季的、未定稿的場次，全部回 404，沒有 409 或 202。
  - admin、跨聯盟、撤銷綁定、三層開關、401 → 403 → 404 的順序都正確。
  - 新端點與新欄位（`contribution`、`not_recorded`）都納入掃描，沒有出現內部鍵或他人姓名。
- **重看不加點（驗收 4）**：這次連 PATCH preferences 一起驗。R1 之後跑 worker，沒有產生任何工作，結算表的列數不變。
- **Cache-Control**：200、202、401、403、404、409、422、503 都帶 `private, no-store`。
- **並發**：
  - worker 持有卡片列時送置頂：PATCH 等 2.02 秒後回 200，CON 44.47 與置頂、已讀都保留。
  - PATCH 先提交、worker 後提交：雙方結果也都保留。
- **範圍**：沒有新增 migration，結算程式沒有改。

### 獨立判斷 a（再答）：回應結構給 BL11b 夠不夠
**欄位結構已經夠用，也穩定；BL11b 不需要等後端改結構。** 唯一要改的是必修 1 的 `stats.not_recorded`：欄位不變，清單的內容會變多。

| 前端功能 | 怎麼取得 |
|---|---|
| 角色首頁的八項現值、高點、初始值 | `GET …/state` |
| 首頁的最新一場與未讀入口 | `/me.latest_card`、`unread_count` |
| 逐場卡的首屏 | 日期、對手、比分已換算成我隊與對手、個人投打 |
| 成長明細 | `events[].code` 加上 `contribution` |
| 「安打 → CON +2.08」這類說明 | 直接用 `events[].code` 與 `contribution` 組出來，合計等於 delta |
| 「本聯盟未記錄」 | 屬性層看 `skipped_events`，成績層看 `not_recorded` |
| 待結算、修訂中、已取消、待核實與輪詢 | `state` 與 `retry_after_seconds` |
| 置頂與已讀 | 兩個 PATCH |
| 503 時提示稍後再試 | `Retry-After` |

**前端還得自己做的事**
- 把代碼對成中文，靜態對照表 README 已經列全。
- 「等待定稿」M1 不顯示，已寫進設計。

**可以留到之後的部分**（M1 可以不做，派 BL11b 時明講即可）
- 規格 §13.2 成長歷程的「舊版顯示已修訂」：API 不提供被取代事件的歷史。
- 依屬性篩選目前沒有伺服器端參數。一季約 20 場，前端過濾就夠了。

### 沒有驗證的部分
- 沒有在 Render 或 Supabase 上實際量測鎖等待。
- 缺賽調整在 M1 無法觸發，只讀了程式碼。
- 沒有連正式環境，也沒有讀 `backend/.env`。

### 回退方法
與「BL11a — 審查 1」相同，再加上刪除 `GET …/state` 與它在白名單裡的那一行。BL11a 沒有 migration。

## BL11a — 審查 3

**結果：PASS**

發現：嚴重 0、重要 0、細節 0

**審查 2 的必修都已修好**
- 必修 1：`not_recorded` 的對照表已改成以 BL04 §4.1 為準。
- 必修 2：同一天的分組已改成與引擎相同。

細節 1、2 的 README 說明也已修正。我抽樣重跑了先前通過的項目，沒有退步。

### 審查範圍與檔案確認
- **有改動的檔案**：`cards.py`（57,412 bytes）、`schemas_cards.py`（新增選填的 `bb_hp`）、`test_life_cards.py`、`handoff/bl11a/README.md`。
- **確認沒被改的檔案**：修改時間與大小都和審查 2 時相同。
  - `api.py`、`schemas.py`、`access.py`、`settlement.py`、`worker.py`、`models.py`、`engine.py`、`aggregation.py`、`capabilities.py`、`creation.py`、`rulesets.py`、`test_life_core.py`
- **migration** 仍止於 0019。
- 已先讀設計 §8「BL11a 補充」新增的最後兩條。

### 實跑指令與結果
1. **隔離執行**：
   - 每次新建名稱唯一的 `statscenter_rv_bl11a_<UTC>_<8hex>`，在沒有 `.env` 的暫存目錄執行，`STORAGE_BACKEND=local`，並用 `timeout -s KILL` 設總時限。
   - 沒有任何一次卡住，所以不需要終止連線；每個暫存庫跑完都已刪除，沒有殘留。
   - 沒有碰 `statscenter_rv_bl11b_*`、`statscenter_bl11b_*` 與其他資料庫。

   | 範圍 | 結果 |
   |---|---|
   | 後端全套 | **593 passed、0 failed**，187 秒，與回報一致 |
   | `test_life_cards`、`test_life_core`、`test_life_creation` | **128 passed** |
2. **ruff**：全部通過。
3. **環境**：
   - fixtures 跑全套前後 shasum 相同。
   - `statscenter_c2` 唯讀檢查仍是 leagues 2、games 6。
   - `git diff --cached | shasum` 仍是 `069a898549e1…`。
4. **審查者實驗**：新增 `scratchpad/bl11a/test_rv_bl11a3.py`，共 3 項，全部通過。
   - Q5：`not_recorded` 與 `bb_hp`。
   - Q6：排序，共 11 組邊界。
   - Q6B：開關不是 complete 時的排序。
5. **抽樣重跑**：首審的 R1、R2、R4、R5，加上審查 2 的 Q1、Q3、Q4，共 7 項，全部通過。

### 1. 必修 1（`not_recorded`）：已修好
**逐欄對照**：`cards.py:88-122` 的 `STAT_CAPABILITY_RULES` 與 `ALWAYS_NOT_RECORDED_STAT_FIELDS`，逐欄對照 `BL04_DATA_CAPABILITY.md:286-297` 與 `capabilities.py`。

| 欄位 | 依據開關 |
|---|---|
| `pa/ab/h/bb_hp/so` | `batting_core` |
| `bb/hp` 個別值 | `batting_core` 加上 `batting_bb_separate`（與 `capabilities.py` 的 walk_only 定義一致） |
| `b2/b3/hr` | `batting_extra_base` |
| `rbi` | `batting_rbi` |
| `sb/cs` | `batting_steals` |
| `sh/sf` | `batting_sacrifices` |
| `e` | `player_fielding_errors` |
| `position_codes` | `outfield_appearance` |
| `pitching.outs/so` | `pitching_core` |
| `pitching.bf/h/bb/hp` | `pitching_bf_control` |
| `is_mvp` | `game_mvp` |
| `batting.r`、`pitching.hr/r/er` | 一律列為未記錄 |

- **涵蓋範圍完整**：
  - 18 個 batting 欄位、9 個 pitching 欄位，以及 `is_mvp`，全部都有對應。
  - 沒有開關卻被誤列的欄位，也沒有漏列的欄位。
  - 比分不在 stats 裡；沒有逐局比分時，前端看 `score.has_innings` 就能分辨。

**Q5 實測**：四個聯盟，規則集快照的開關各不相同。

| 開關設定 | `not_recorded` 結果 |
|---|---|
| 試辦預設 | 你點名的 9 個欄位（`pitching.h/bb/hp`、`batting.bb/hp/r`、`pitching.hr/r/er`）全部在清單裡，另外還有 `b2/b3/hr/rbi/sb/cs/e/position_codes/pitching.bf/is_mvp` |
| 全部 complete | 只剩 BL04 沒涵蓋的 4 個 |
| 只關 `batting_bb_separate` | 多了 `batting.bb/hp` |
| 關 `batting_core` | 多了 `pa/ab/h/bb_hp/so` 與 `bb/hp`，`bb_hp` 是 null |

- **規則集快照**：管理員事後把聯盟開關清空，已結算卡片的清單不變。
- **`bb_hp`**：
  - 已結算卡片（bb 1、hp 1）的 `bb_hp` 是 2。
  - 待結算即時成績（bb 2、hp 0）的 `bb_hp` 也是 2。
  - 待結算與已結算回的 `not_recorded` 清單相同。
- **既有欄位沒被改掉**：名稱、型別與數值都不變，batting 只多了 `bb_hp` 一個鍵。

### 2. 必修 2（同一天的分組）：已修好
**讀程式碼**：`cards.py:300-470` 的 `_build_ordered_game_cte` 已改寫。
- 每一場比賽的分組，是「那一天、本人當場所屬球隊所有已定稿的場次」加上「本人自己那天已定稿的場次」。
- 只有已定稿的場次會進分組；已有卡片但本人已從名單移除的場次，不會進別場的分組。
- 這與 `aggregation.py:947-958` 一致。

**Q6 實測**：同一個角色、24 張卡片。把列表裡所有已定稿的場次，直接拿來和 `aggregate_season_games` 的 `(sort_key, game_id)` 順序比對，**完全一致**，11 組逐組都相同：

| 組 | 情境 |
|---|---|
| A | 同一天兩場，一場沒有開賽時間 |
| B | 開賽時間和 id 先後相反 |
| C | 開賽時間相同 |
| D | 同一天三場，一場沒有開賽時間 |
| E | 本人出賽兩場，球隊另有一場本人沒出賽、也沒有開賽時間（審查 2 的反例） |
| F | 同一天有一場修訂中、沒有開賽時間、但已有卡片（反方向） |
| Fv | 同一天有一場已作廢、沒有開賽時間、但已有卡片 |
| G | 本人同一天為兩支球隊出賽 |
| H | 本人季中換隊，原球隊同一天另有一場沒有開賽時間 |
| I | 球隊同一天在上一季有一場沒有開賽時間的比賽 |
| J | 單場日 |

- **本人沒出賽的場次**：三場都沒有出現在列表；單張 GET 與 PATCH 都回 404。
- **`/me`**：最新一張與引擎的最後一場相同。
- **cursor**：
  - 一頁 3 張、共 9 頁；翻頁期間插入較晚、較早，以及「同一天、沒有開賽時間」的新比賽，結果不重複、不遺漏。插入後全表仍與引擎一致。
  - 首審的兩種舊格式、`f=2`、`@@@`、`e30`、300 字元，全部回 422。
- **查詢次數**：limit 為 1、5、20、50 時都是 **9 次**。這是掛在應用程式 engine 上量的，含認證查詢；sc-coder2 在測試 session 裡量到 6 次。
- **開關**：
  - 管理員事後改開關，順序不變。
  - 兩個時間開關不是 complete 時（Q6B，同一天有本人沒出賽、也沒有時間的場次），仍是 `(date, id)` 排序，與引擎一致。

### 3. README
- **細節 1**：README 已寫明 `settled_games_count` 是整數，而且「包含不計成長的已結算卡片」。
- **細節 2**：README 已寫明 `version`「帶整數會被忽略，帶非整數仍回 422」。
- **`not_recorded` 對照表與 `bb_hp` 說明**：與程式逐列一致。

### 4. 沒有帶進新問題（抽樣重跑）
- **偏好**：
  - 改 6 次，角色版本一直是 1；之後跑 worker 沒有產生任何工作，結算表指紋不變（Q1、R1）。
  - worker 計算中改偏好，那一批照常完成；同時改 hidden 與 paused，兩個欄位都保留（Q3、R4）。
- **再定稿**：單張卡回 202 pending，`skip_growth_reason` 是 null，即時成績 h=1；列表也是 pending，`/me` 不計入。worker 跑完 CON 是 44.47，置頂與已讀都保留；作廢仍是 cancelled（R1、Q1）。
- **503 busy**：卡片列與角色列的鎖逾時都在 5.0 秒後回 503，帶 `Retry-After: 3` 與 no-store；之後連線乾淨。語句逾時仍回 500，沒有被吞成 503（Q3、R4）。
- **授權攻擊（R2）**：60 次角色 id 探測與各種場次探測，都回與 BL06 逐位元組相同的 404；admin、跨聯盟、撤銷綁定、三層開關、401 → 403 → 404 的順序都正確。state 端點的 9 種攻擊 id 也一樣（Q4）。
- **Cache-Control**：200、202、401、403、404、409、422、503 都帶 `private, no-store`。
- **contribution**：
  - 規格算例：0.39 + 2.08 + 1.04 = 3.51。
  - 被截到上限的場次：CON 98 → 99，四個來源合計 1.00。
  - 改判後換成新值。
  - 每一屬性的來源合計都等於增量，沒有不相等的屬性。
- **state 端點**：結算前回初始值與 0，結算後回目前值；草稿回 null；回應不含內部識別碼。

### BL11b 前端需要跟著改的事項（只列事項，不審前端）
1. **`not_recorded` 清單變長了**：試辦預設下會多出 `batting.bb`、`batting.hp`、`batting.r`、`pitching.h`、`pitching.bb`、`pitching.hp`、`pitching.hr`、`pitching.r`、`pitching.er`。前端遇到清單裡的欄位，要顯示「本聯盟未記錄」，不能顯示 0。這也包括過去預設為有記錄的打者得分，以及投手的被安打、四壞、失分、自責分。
2. **新增 `batting.bb_hp`**：`batting.bb` 或 `batting.hp` 在清單裡、但 `bb_hp` 有值時，要合併成「保送＋觸身」一格顯示，不要分開顯示 0。`bb_hp` 為 null 時（`batting_core` 未記錄），這一格也顯示「本聯盟未記錄」。
3. **型別定義**：`frontend` 的 API 型別要加上選填欄位 `bb_hp: number | null`。其他欄位的名稱與型別都不變。
4. **測試**：用試辦預設的假資料檢查以下三點：
   - 投手被安打不會顯示為 0。
   - 保送與觸身會合併顯示。
   - 所有開關都 complete 時，只有 4 個欄位顯示「本聯盟未記錄」。
5. **只有在前端自己排序時才要注意**：列表順序以 API 回傳為準，前端不要自己重排。同一天的先後，要看同隊其他場次才能決定，前端算不出來。

### 沒有驗證的部分
- 沒有在 Render 或 Supabase 上實際量測鎖等待。
- 缺賽調整在 M1 無法觸發，只讀了程式碼。
- 沒有連正式環境，也沒有讀 `backend/.env`。

### 回退方法
與「BL11a — 審查 2」相同。BL11a 沒有 migration。


---

## BL11b — 審查 1

- **結果**：**PASS**
- **發現**：嚴重 0、重要 0、細節 3（另列與並行 BL11a 審查 3 定案同步項目 1 項，依指派背景不計為 BL11b 缺陷）

### 審查範圍與檔案確認
- **前端修改**：`frontend/src/api/life.ts`、`App.tsx`（僅新增 `/life` 與 `/life/games/:gameId`，包在 `RedirectSuperAdmin`）、`components/AppLayout.tsx`（僅新增 `{!isSuperAdmin && <LifeNavItem />}`）、`auth/AuthContext.tsx`（`clearAccountData` 一併移除 `["me"]` 與 `["life"]`）、`life/{LifeEntry.tsx,errors.ts,testing/fakeLifeServer.ts}`、`pages/life/{LifeCreatePage.tsx,ConfirmAndReport.tsx,RadarChart.tsx,AttributeTable.tsx,lifeCreate.css}` 與對應測試。
- **前端新增**：`frontend/src/life/{cardCodes.ts,cardCodes.test.ts,cardQueries.ts,LifeNavItem.tsx,LifeNavItem.test.tsx,paths.ts,useOnline.ts,accountSwitch.test.tsx,testing/cardFixtures.ts}`、`frontend/src/pages/life/{LifeHomePage.tsx,LifeHomePage.test.tsx,LifeCardPage.tsx,LifeCardPage.test.tsx,GrowthList.tsx,CardParts.tsx,LifeGate.tsx}`。
- **文件與證據**：`handoff/bl11b/{README.md,e2e.py,run_e2e.sh,run_backend_tests.sh,evidence/}`、`handoff/bl07/README.md`。
- **確認未動**：`frontend/package.json`、`frontend/package-lock.json`（0 diff）、`frontend/public/sw.js`（維持 BL07 版本）、`ScoreEntryPage.tsx` 與 `scoreEntry/`（維持 05:55 BL03 時間戳）、部署設定；後端僅有 sc-coder2 BL11a 審查 3 的 `cards.py`/`schemas_cards.py`/`test_life_cards.py`/`handoff/bl11a/README.md`，BL11b 未改後端。暫存區 `git diff --cached | shasum` 維持 `069a898549e1fe0a529cf3247078ceff84886260`。

### 實跑指令與結果
1. **前端靜態檢查、建置與單元測試**：
   - `cd frontend && npx tsc -b && npx eslint .`：`tsc rc=0`，`eslint rc=0`（0 errors，6 warnings 皆屬既有檔案）。
   - `cd frontend && npm run build`：`rc=0`（2.05s，`dist/` 建置成功）。
   - `cd frontend && npx vitest run`：**229 passed / 1 failed（共 230 筆）**。唯一失敗為 `src/life/cardCodes.test.ts:86`（`AssertionError: expected 16 to be greater than 20`），主因為並行收尾的 BL11a 審查 3 更新了 `handoff/bl11a/README.md` §3 表格欄位順序並新增 `batting.bb_hp`（詳見下方「BL11a 第二輪相容性」；非 BL11b 缺陷）。
2. **後端 ruff 與全套測試（確認 `handoff/bl11b/run_backend_tests.sh` 隔離安全後執行）**：
   - `PYTEST_TIME_LIMIT=420 bash handoff/bl11b/run_backend_tests.sh`（`LIFE_ENABLED=<unset>`）：`ruff rc=0`，`pytest rc=0`（**593 passed, 1 warning in 186.25s**），暫存庫 `statscenter_bl11b_20261219141239_7828` 已自動 DROP。
3. **獨立重做階段 B 真實全棧整合走查（驗收 15 & 16，67/67 檢查全數通過）**：
   - 環境：自建獨立暫存庫 `statscenter_rv_bl11b_20261219142047_11066`、`STORAGE_BACKEND=local`、空工作目錄（不讀 `backend/.env`）、`LIFE_ENABLED=true`、`LIFE_PILOT_LEAGUE_IDS=1`、真實 `uvicorn app.main:app` + 真實 `npx vite` + 真實 `python -m app.life.worker --once`，Playwright **360×800**，**全程透過真實 `/login` 表單與真實 `/api/v1/auth/login` 登入（未注入測試 token）**：
     - **創角（360 px）**：球員甲由 `/login` 登入 → 導覽列「野球人生」→ 創角全流程（城市球場＋打者世家，真亂數骰子 `[3,3,5,3,2]`，初始八項 `POW 33, CON 39, EYE 39, SPD 33, DEF 30, ARM 30, CTL 30, STA 32`）→ 確認頁出現季中創角說明 → 新人球探報告；全頁 `scrollWidth = 360 <= 360`。
     - **未跑 worker 狀態 & 離開頁面停止輪詢**：管理員經真實 API 建賽 `RV-G1`（明天、球員甲 2 安 1 犧牲觸擊、球隊 1:3 輸球）並定稿 → 球員甲開 `/life/games/1` 見 202 `pending`「待結算：成績已定稿，角色更新中」與正式打擊成績 → 點「回到角色首頁」離開卡片後監聽網路 3.5 秒，對 `/life/characters/1/games/1` 的後續輪詢請求數 = **0**。
     - **執行一輪 `python -m app.life.worker --once` & SPEC §15.1 獨立驗算**：
       - 導覽列顯示「野球人生（1 張未讀）」，首頁顯示「有 1 張新的賽後卡」與「目前八項屬性」。
       - 以獨立實作之 SPEC §15.1 公式對本次隨機初始值逐項核對，八項與來源合計 100% 一致：`POW 33+0.39=33.39`、`CON 39+3.51=42.51`（來源合計 3.51，含「安打 2 次 → CON +2.08」）、`EYE 39+0.39=39.39`、`SPD 33+0.30=33.30`、`DEF 30+0.30=30.30`、`ARM 30+0.24=30.24`、`CTL 30+0.24=30.24`、`STA 32+1.52=33.52`。
       - 開啟卡片自動已讀 `PATCH` 僅送 **1 次**，導覽列未讀立即清除；置頂後重整仍保留「取消置頂」且不重送已讀 `PATCH`。
     - **重開、改判、再定稿、再跑一輪 worker**：重開後卡片顯示 202 `revising` → 改判 2 安→1 安並再定稿後顯示 202 `pending` 且即時成績更新為 `h=1` → 再跑 `worker --once` → `CON` 更新為 `39.00 → 41.47（+2.47）`，`pinned=True` 與 `seen=True` 皆保留且無重送已讀 `PATCH`。
     - **第二帳號隔離 & SPA 防閃現**：球員甲從頁首選單登出後安裝 `MutationObserver` 監控 DOM，再經真實 `/login` 表單登入球員乙（登入後自動導回 `/life`）→ 球員甲資料（`RV紅01`／`RV藍隊`）閃現次數 = **0**；球員乙 API 打球員甲的 `/state` 與 `/games/1` 皆回 **404**；球員乙自行創角後於瀏覽器直接輸入 `/life/games/1` 顯示「找不到這張賽後卡。」（404）。
     - **聯盟開關關閉與核心隔離**：管理員 `PUT /life/admin/settings {"enabled": false}` → `GET /life/me` 回 `200 {"enabled": false}`、`GET /life/characters/1/games` 回 **404**、球員甲導覽列入口消失、直進 `/life` 顯示中性空頁；管理員在關閉狀態新建 `RV-G2`、填成績、定稿仍正常成功（`status=final`）。
     - 結束後已關閉 `uvicorn` 與 `vite` 並確認 `statscenter_rv_bl11b_*` 已全數 DROP（本機僅存既有 `statscenter_c2`、`statscenter_rv_agy`、`statscenter_rv_claude`）。
4. **證據抽查（驗收 14）**：檢視 `handoff/bl11b/e2e.py`、`run_e2e.sh`、`evidence/api-steps.md`、`evidence/checks.txt`（49/49 OK）及 `360-03-create-confirm.png`、`360-07-home-after-game.png`、`360-08-card-sources.png`、`360-12-card-after-rejudge.png`。確認 `setup` 僅建前置合成聯盟／帳號／球員，`drive` 全程走真實 API、真實前端畫面與真實 `worker --once`，無任何繞過 API 直寫資料庫之捷徑。

### 驗收條件逐項判定
1. **路由與入口**：PASS。`/life`、`/life/games/:gameId` 路由與 `LifeHomePage`（本季、出身流派、最新一場、八項雷達圖與數值表、本季高點、未讀提示、未出賽顯示新人報告無零分評比）、`LifeEntry`（`active` 導向 `/life`、`draft` 導向 `/life/create`）、`LifeNavItem`（開啟且登入且非 `super_admin` 才顯示，未開或失敗靜默隱藏，未讀帶圖示與張數）均實測通過。
2. **成長歷程列表**：PASS。依 API 倒序呈現、支援 `cursor` 載入更多與「只看置頂」；五種狀態（已完成、待結算、修訂中、已取消、待核實）皆有圖示＋文字；已取消保留占位並說明不列入成果。
3. **單張賽後卡**：PASS。首屏（日期、對手、比分、個人投打紀錄）在八項屬性之前；每項可展開來源，直接渲染後端 `contribution` 字串不自乘不加總；投打兼任合併一張；徽章與挑戰空陣列／null 時不顯示。
4. **規格算例**：PASS。`LifeCardPage.test.tsx` 覆蓋 `CON 42.00 → 45.51（+3.51）` 三來源合計 `3.51` 與改判後 `44.47`（保留置頂與已讀），且獨立真實全棧走查亦以隨機初始值 100% 吻合 SPEC §15.1。
5. **未記錄與代碼對照**：PASS（與 BL11a 第二輪同步項另列）。`not_recorded` 顯示「本聯盟未記錄」非 0；`skipped_events` 同樣標示；不計成長原因皆有中性說明；未知代碼回退通用中文且不露原始代碼；`cardCodes.test.ts` 與 README 及 `engine.py` 列舉比對，刪掉任一代碼即失敗。
6. **待結算與輪詢**：PASS。202 顯示正式成績與「角色更新中」，依 `retry_after_seconds` 輪詢（上限 `CARD_POLL_LIMIT=12` 後轉手動重整），離開頁面即停止輪詢（單元測試與真實瀏覽器 3.5 秒實測皆為 0 次殘餘請求）。
7. **置頂與已讀**：PASS。置頂樂觀更新、失敗還原並說明、503 `busy` 可重試；開啟即自動已讀僅送 1 次，同步更新首頁／導覽列／入口未讀數；重看與置頂不改變任何屬性數值。
8. **用語**：PASS。全繁體中文、中性、無貶損／排名／強弱比較字眼；負向變動僅呈現「狀態調整期」＋圖示；未出現 `hidden`/`paused` 開關；無真實球員姓名。
9. **私人資料與快取**：PASS。全部新查詢位於 `["life"]` 根鍵下並隨登入、登出、過期、切聯盟一併清除（含 `["me"]`）；`sw.js` 排除 `/api/v1/life` 與 `/api/v1/life/`；真實瀏覽器 A→B 實測 0 次閃現；他人卡片 URL 顯示找不到；離線顯示提示與上次更新時間。
10. **360 px、鍵盤、無障礙與動畫**：PASS。360 px 全流程零水平捲動；鍵盤 Tab/Enter/Space 可操作展開、置頂、篩選與分頁，具明顯 `:focus-visible`；`RadarChart` 與 `AttributeTable` 支援小數字串且 `<desc>` 已改為動態標籤不再寫死「初始值」；遵循 `prefers-reduced-motion`。
11. **BL07 審查留存項目**：PASS。確認頁已補「季中創角：八項屬性只計入確認之後開賽的比賽。本季先前已定稿的場次仍會有賽後紀錄卡，但不回補屬性。」（與後端 `before_activation` 一致）；BL07 細節 1（`LifeEntry.tsx:70`）、細節 2（`fakeLifeServer.ts`）、細節 3（`AuthContext.tsx` 清除 `["me"]`＋`accountSwitch.test.tsx`）皆已修正。
12. **範圍**：PASS。無新套件、未改 `ScoreEntryPage`/`scoreEntry/`、後端或部署設定。
13. **檢查**：PASS（`tsc`、`eslint`、`vite build`、後端 `ruff` 與全套 593 passed 全過；`vitest` 229/230，唯獨 `cardCodes.test.ts` 因並行 BL11a 審查 3 修改 README 表格而需同步）。
14–17. **階段 B 整合驗收**：PASS（見上方獨立 67/67 實測紀錄）。

### 必修項目
無。

### 細節（不擋，3）
1. **`frontend/src/pages/life/LifeCardPage.tsx:76-86`**：待結算輪詢 `useEffect` 依賴 `cardQuery.dataUpdatedAt`，若使用者在 `pending` 頁切換分頁回焦觸發背景重抓，會多計一次 `polls`，無實質風險（達上限 12 仍可點「重新整理」）。
2. **`frontend/src/pages/life/LifeHomePage.tsx:101-106`**：若角色只有創角前比賽（`before_activation`），`settled_games_count > 0` 但尚未有任何計入成長的場次，首頁會從「新人球探報告」轉為顯示「目前八項屬性」（數值等於初始值）並註明「已結算 1 場（含不計成長的場次）」。語意自洽且無零分評比；若產品偏好「至少有一場計入成長才離開新人報告」，後續可微調判斷。
3. **`frontend/src/pages/life/CardParts.tsx:96-103`**：目前尚未接上 BL11a 審查 3 新增的 `stats.batting.bb_hp`（詳見下方 BL11a 相容性段）。

### 與並行 BL11a 第二輪（審查 3 定案）之相容性判斷（非 BL11b 缺陷）
- **`stats.not_recorded` 清單變長**：**已相容**。`CardParts.tsx` 以 `not_recorded` 集合逐欄比對，BL11a 新增列入的 `batting.bb/hp/r` 與 `pitching.h/bb/hp/hr/r/er` 均已正確顯示為「本聯盟未記錄」而非 0（在 `360-08-card-sources.png` 已直接驗證）。
- **列表排序**：**已相容**。`GrowthList.tsx` 完全依 API 回傳順序呈現，無自行重排。
- **需補做的小同步（建議內測前另提 1 個小修）**：
  1. `frontend/src/api/life.ts:218-221`：`BattingStats` 補 `bb_hp?: number | null`。
  2. `frontend/src/life/cardCodes.ts:128-133` 與 `frontend/src/pages/life/CardParts.tsx:86-90`：`STAT_FIELD_KEYS` 補 `"batting.bb_hp"`；當 `batting.bb` 或 `batting.hp` 在 `not_recorded` 內時，改呈現合併欄位「四死球（保送＋觸身）」（依 `batting.bb_hp` 是否在 `not_recorded` 決定顯示數值或「本聯盟未記錄」），避免試辦預設下玩家看不到四死球次數。
  3. `frontend/src/life/cardCodes.test.ts:80-88`：BL11a 審查 3 調整了 `handoff/bl11a/README.md` §3 表格欄位順序（欄位改在第 1 欄）並新增 `batting.bb_hp`，須將 `line.split("|")[2]` 改為 `[1]` 並補上對應測例，讓 `vitest` 回到 230/230 全綠。

### 獨立判斷（a、b、c）

#### (a) 導覽列入口是否應對未綁定帳號顯示
- **建議：試辦期維持「對未綁定帳號也顯示」較合適**。
- 理由：此入口只在該聯盟三層開關全開（代表該聯盟已正式公告開啟試辦）時才會出現。未綁定球員若完全看不到入口，聯盟宣布上線後反而會誤以為系統故障或漏權限；點進後直接看到中性的「尚未連結球員，請聯絡聯盟管理員」，能把客服詢問轉為明確自助引導，也不洩漏任何私人資料。未來若系統引入大量純觀眾／非球員帳號，再於使用者屬性區分隱藏即可。

#### (b) 呈現與走查細節評估
- **待結算、修訂中、已取消不提供置頂**：**合理**。未建卡時後端本就回 `409 card_not_ready`，修訂中與已作廢場次不開放新置頂可避免狀態混亂，且既有置頂於改判完成回到 `ready` 後仍會保留。
- **首頁「已結算 N 場（含不計成長的場次）」**：**合理**。與 BL11a 審查 3 定案的 `settled_games_count` 定義完全對齊，括號說明能直接消除季中創角玩家的疑問。
- **盜壘失敗改稱「盜壘出局」**：**合理**。符合棒球術語且恪守規格 §8 中性用語原則，避免「失敗」字眼。
- **sc-coder 走查用測試 token 登入的影響**：對 BL11b 元件渲染、API 契約與 worker 結算正確性**無實質影響**，但確實漏驗了真實 `/login` 表單、登出與同分頁 A→B 換帳路徑。本次審查已透過真實 `/login` 表單與頁首登出完整補測（67/67 全過），確認該路徑無誤。

#### (c) 階段 B 剩餘限制與風險（供 Kris 內部測試前決策）

**🔴 擋內部測試（內測開放前須處理或定案）**
1. **Worker 部署與執行方式尚未配置**：`python -m app.life.worker` 依設計不在 web process 內啟動，目前尚未建立 Render Background Worker 或 Cron Job。未啟動 worker 時，所有賽後卡會停在 `pending`（202）。需由 Kris 決定採常駐服務或排程 `--once` 並配齊環境變數（`LIFE_ENABLED`、`LIFE_PILOT_LEAGUE_IDS`、`DATABASE_URL`）。
2. **Migration `0018` 與 `0019` 尚未套用至線上／測試庫**：須由 Kris 於非比賽時段執行，操作前設 `lock_timeout`、使用與後端相同 DB role（避免 RLS 阻擋），並備妥降版前 `\copy` 備份程序（downgrade 會永久刪除 `life_*` 表資料）。
3. **BL11a 審查 3 的前端小同步（`batting.bb_hp` 與 `cardCodes.test.ts`）**：目前 `vitest` 有 1 筆契約對照測試失敗且試辦預設卡片未顯示四死球合計，建議花 15 分鐘同步完成、確認 CI 全綠再進內測。
4. **BL12 完整修訂重播尚未交付（視內測範圍而定）**：單場重開改判再定稿已通過實測，但季中轉隊、改名單聯集、補登舊場次與多場作廢等完整邊界需至 BL12 完成；若內測僅驗證「創角 → 出賽 → 賽後卡 → 置頂已讀」則可在內測說明中明列暫不測複雜改名單情境。

**🟡 不擋內部測試（可先隔離內測，階段 C／聯盟正式試辦前補齊）**
1. **512 MB 容器實測峰值與 pgbouncer 行為尚未驗證（BL01／BL16）**：尚未在 Render 512 MB 實測 web＋Chromium 戰報＋worker 記憶體峰值（門檻 ≤ 400 MB、無 OOM）及 Supabase pgbouncer 交易模式連線表現；正式試辦前須在 BL16 完成壓測。
2. **BL01 戰報背景預產連續定稿佔滿 DB pool**：雖已驗證不阻擋野球人生與完賽本身（O01），多場連續完賽情境下仍需依 BL01 評估限制並發或關閉預產。
3. **管理頁與規則集版本聯動（BL15）**：目前聯盟開關與能力開關僅能透過 API 操作（無管理 UI），且修改能力開關不會自動建立新規則集版本（既有角色不回溯），待 Kris 於 BL15 定案。
4. **M1 規劃外／後續階段功能**：徽章與挑戰（BL13）、封季與年度球探報告（BL14）、`hidden`/`paused` 前端開關、素人出身三段權重與缺賽退化（核心尚缺 `season_frozen_dates`／`game_available_roster` 資料來源）、舊版改判歷史對照、`life_jobs` 歷史列清理與 worker 循環錯誤告警升級。
5. **核心既有項目（非野球人生）**：計分頁 360 px 仍受既有 `RequireDesktop` 導回列表（BL02/BL03 待決）；計分頁儲存 409 橫幅的「重新載入最新資料」會先呼叫 `reopenGame`（BL02 紀錄之既有待修）。

### 未驗證事項
- 未連線正式環境或 Supabase，未讀取 `backend/.env`。
- 未部署、未於 Render 512 MB 容器或 pgbouncer 環境實測，未安裝任何套件。

### 回退方法
- BL11b 沒有 migration，且未改動後端、`sw.js`、`package.json`、`ScoreEntryPage`。
- 回退時刪除新檔：`frontend/src/life/{cardCodes.ts,cardCodes.test.ts,cardQueries.ts,LifeNavItem.tsx,LifeNavItem.test.tsx,paths.ts,useOnline.ts,accountSwitch.test.tsx,testing/cardFixtures.ts}`、`frontend/src/pages/life/{LifeHomePage.tsx,LifeHomePage.test.tsx,LifeCardPage.tsx,LifeCardPage.test.tsx,GrowthList.tsx,CardParts.tsx,LifeGate.tsx}`、`handoff/bl11b/`；並將 `frontend/src/{api/life.ts,App.tsx,components/AppLayout.tsx,auth/AuthContext.tsx,life/LifeEntry.tsx,life/errors.ts,life/testing/fakeLifeServer.ts,pages/life/LifeCreatePage.tsx,pages/life/ConfirmAndReport.tsx,pages/life/RadarChart.tsx,pages/life/AttributeTable.tsx,pages/life/lifeCreate.css}` 與 `handoff/bl07/README.md` 中屬於 BL11b 的修改還原（保留 BL07 原內容）。


---

## BL11b — 審查 1 補充（契約同步）

- **結果**：**PASS**
- **發現**：嚴重 0、重要 0、細節 0（階段 B 最後一關完成）

### 審查範圍與檔案確認
- 確認本次同步改動僅限：`frontend/src/api/life.ts`、`frontend/src/life/{cardCodes.ts,cardCodes.test.ts,cardQueries.ts,testing/cardFixtures.ts}`、`frontend/src/pages/life/{CardParts.tsx,LifeCardPage.test.tsx}`、`handoff/bl11b/{README.md,e2e.py,evidence/,*-checks.log}`。
- 後端、`frontend/public/sw.js`、`frontend/package.json`、`frontend/package-lock.json` 與其他頁面皆未更動；暫存區雜湊 `git diff --cached | shasum` 維持 `069a898549e1fe0a529cf3247078ceff84886260`。

### 實跑指令與結果
1. `cd frontend && npx tsc -b && npx eslint .` → `tsc rc=0`、`eslint rc=0`（0 errors，6 個既有檔案 warnings）。
2. `cd frontend && npx vitest run` → **26 files, 234 passed (234)**（5.21s，全綠）。
3. `cd frontend && npm run build` → `rc=0`（2.04s，`dist/` 建置成功）。
4. **真實後端＋真實前端 360 px 實測（自建獨立暫存庫 `statscenter_rv_bl11b_sync_20261219143004_14681`，試辦預設能力開關未覆寫，投打兼任球員，25/25 通過）**：
   - 環境：真實 `uvicorn app.main:app`（`LIFE_ENABLED=true`、`LIFE_PILOT_LEAGUE_IDS=1`、`STORAGE_BACKEND=local`、空 cwd 不讀 `.env`）＋真實 `npx vite`＋真實 `python -m app.life.worker --once`，Playwright 360×800 真實 `/login` 表單登入。
   - 測試資料：二刀流球員打擊 `ab=3, h=2, bb=1, hp=1, r=1`（後端回傳 `stats.batting.bb_hp == 2`）、投球 `outs=6, h=3, bb=1, hp=0, so=2, r=1, er=1`。
   - **打擊區驗證**：畫面僅顯示一格「四死球（保送＋觸身）」且數值為 **`2`**（直接用後端 `bb_hp`）、未顯示獨立的「四壞」與「觸身」格；「得分」顯示 **`本聯盟未記錄`**。
   - **投球區驗證**：「投球局數」顯示 `2 局`、「三振」顯示 `2`；**「被安打」顯示 `本聯盟未記錄`（而非 `0` 或 `3`）**。
   - **版面與無回歸驗證**：pending 與 ready 卡片於 360 px 皆零水平捲動（`scrollWidth 360 <= 360`）；`refetchOnWindowFocus: false` 下，停在 202 `pending` 頁面時跑完 `worker --once` 後不重整即自動輪詢切換至 `ready`，自動已讀與置頂均即時更新且寫回後端成功。
   - 結束後已關閉 `uvicorn` 與 `vite` 並 DROP 暫存庫。

### 確認項目逐項結果
1. **三項同步與細節 1**：PASS。
   - `frontend/src/api/life.ts:224`：`BattingStats` 已補 `bb_hp: number | null`。
   - `frontend/src/pages/life/CardParts.tsx:88-99`：當 `batting.bb` 或 `batting.hp` 在 `not_recorded` 內時，隱藏「觸身」並將「四壞」改渲染為「四死球（保送＋觸身）」，直接讀取後端 `stats.batting.bb_hp`（前端完全不自行加總 `bb + hp`）；`batting.bb_hp` 亦列於 `not_recorded` 或為 `null` 時顯示「本聯盟未記錄」；未列於 `not_recorded`（分開記錄）時維持原本分開兩格顯示（[LifeCardPage.test.tsx:257-294](file:///Users/kris/statscenter/frontend/src/pages/life/LifeCardPage.test.tsx#L257-L294) 覆蓋全部三種狀態）。
   - `frontend/src/life/cardCodes.ts:128-137` 與 `cardCodes.test.ts:81-112`：補上 `"batting.bb_hp"`，改用表頭定位 `stats` 欄位與試辦預設欄位，並新增假伺服器 `PILOT_DEFAULT_NOT_RECORDED` 與 README 完全比對測試（含顯式斷言 `pitching.h`）。
   - `frontend/src/life/cardQueries.ts:46`：`useCard` 加入 `refetchOnWindowFocus: false`，修復首審細節 1。
2. **改動範圍**：PASS。未碰後端、`sw.js`、`package.json` 或其他頁面。
3. **靜態檢查、vitest 與對照測試有效性**：PASS。`cardCodes.test.ts` 對 `STAT_FIELD_KEYS`、`PILOT_DEFAULT_NOT_RECORDED` 及 `engine.py` 列舉皆使用完整排序陣列 `toEqual` 精確比對，靜態即可確定拿掉任一欄位或代碼測試必失敗（未更動檔案）。
4. **360 px 真實前後端單張卡驗證**：PASS（見上方獨立 25/25 實測，另檢視重產的 `handoff/bl11b/evidence/screenshots/360-08-card-sources.png` 與 `checks.txt` 52/52 均與實測一致）。
5. **無新回歸**：PASS。`refetchOnWindowFocus: false` 不影響 `LifeCardPage` 計時器自動重查（已於真實前後端實測 pending → ready 轉態）、手動重新整理（`LifeCardPage.test.tsx:169-186`）與置頂／已讀即時更新。

### 必修項目
無。

### 未驗證事項與回退方法
- 未連線正式環境或 Supabase，未讀 `backend/.env`，未部署、未安裝套件。
- 審查 1 所列「擋內部測試」的 4 項中，第 3 項（BL11a 契約前端小同步）已完成解除；其餘 3 項（Render worker 部署配置、Migration 0018/0019 上線程序、內測範圍是否排除 BL12 複雜改名單重播）仍待 Kris 依部署計畫定案。
- 回退方法同「BL11b — 審查 1」。
