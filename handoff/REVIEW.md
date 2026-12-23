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

## BL12 — 審查 1

**結果：PASS**

發現：嚴重 0、重要 1（不阻擋，M1 觸發不到）、細節 5

我沒有只跑 sc-coder2 的測試。我另寫了一套「預期值」計算，用來和資料庫裡 worker 寫入的結果逐欄比對：
- 版本歸屬：依設計 §9.1 的文字自己實作，沒有抄 `rulesets.py`。
- 聚合：直接呼叫 BL08 的 `aggregate_season_games`，一次聚合整季，不分批。
- 引擎：直接呼叫 `simulate_character_season`。

比對的欄位：
- 目前屬性、本季高點。
- 每張卡：狀態、版本、`data_version`、是否計成長、跳過原因、八項的前後值、`params_version`。
- 每筆有效事件：合計等於卡片增量，`data_version` 與 `params_version` 都與卡片一致。
- 非 ready 卡：沒有有效事件、不計成長。

所有情境、所有角色都**逐欄一致**。

### 審查範圍與檔案確認
- **BL12 的改動**（`git diff` 對 7bb3487）：
  - `models.py`：+1 欄。
  - `rulesets.py`、`engine.py`、`settlement.py`、`cards.py`、`schemas_cards.py`。
  - migration 0020。
  - 測試：`tests/test_life_bl12.py`、`tests/test_life_bl12_migration.py`；`tests/test_life_settlement.py` 改了 1 個測試。
  - 文件：`handoff/bl12/README.md`、`handoff/bl11a/README.md`。
- **`aggregation.py` 沒有改**（無 diff）。逐場版本是靠 BL08 早已存在的 `game_capability_overrides` 參數接上的。
- **`access.py`、`creation.py`、`capabilities.py` 沒有改**。核心程式、部署設定也沒有改：`git diff --stat` 只有 life、`frontend/` 與 `handoff/`。
- **`api.py`、`schemas.py`、`worker.py` 的 diff 全是 BL15**：
  - `api.py`、`schemas.py`：掛上 `admin_router`、`LeagueSettingsPutOut`。
  - `worker.py`：`log_worker_cycle`。
  - 與 BL12 無關，由 sc-reviewer-agy 審。
- 階段 A、B 已 commit，所以 `git diff --cached` 現在是空的（shasum `da39a3ee…`），不再是先前的 `069a8985…`。我全程沒有動暫存區。

### 實跑指令與結果
1. **隔離執行**：
   - 每次新建名稱唯一的 `statscenter_rv_bl12_<UTC>_<8hex>`。
   - 在沒有 `.env` 的暫存目錄執行，`STORAGE_BACKEND=local`。
   - pytest 一律用 `timeout -s KILL` 設總時限。
   - 沒有任何一次卡住，所以不需要終止連線；每個暫存庫跑完都已刪除。
   - 沒有碰任何既有資料庫。
2. **ruff**：全部通過。
3. **pytest**：

   | 範圍 | 結果 |
   |---|---|
   | life 相關：`test_life_bl12`、`bl12_migration`、`settlement`、`cards`、`engine`、`aggregation` | **90 passed** |
   | 後端全套 | **659 passed、0 failed**，236 秒；含 BL15 新增的測試，沒有遇到 BL15 造成的暫時失敗 |
4. **審查者實驗**（不在 repo）：`scratchpad/bl12/` 下 `rvlib.py`（預期值計算）、`test_rv_bl12a.py`（E1–E3）、`test_rv_bl12b.py`（B1–B4）、`test_rv_bl12m.py`（M1），共 10 項，全部執行完畢。
5. **fixtures：被我的全套執行改寫了，未還原。**
   - 跑全套時，報表測試重寫了 `fixtures/golden/01_standard_7inning_game/scoreboard.png`（624,429 → 624,164 bytes）與 `fixtures/golden/06_walkoff_game/scoreboard.png`（611,918 → 611,872 bytes），修改時間是 17:19，正在我的全套執行期間。
   - 依指示只記錄、不還原。這兩個檔案目前在 `git status` 顯示為 M，請 sc-planner 決定是否還原。
   - `statscenter_c2` 沒有連。

### A. 規則版本逐場生效

**1. 二段歸屬：正確。**
- **E1 邊界網格**：共 2,560 個組合，Python 的 `resolve_game_ruleset`、`cards.py` 的 SQL CASE、我自己的實作三者**0 不一致**。網格包含：
  - 兩種時區：`Asia/Taipei`，以及有夏令時間的 `America/New_York`（2026-03-08 切換日）。
  - 三個版本、64 種開關組合。
  - 比賽在前一天 23:59、當天沒有開賽時間、00:29、00:30、11:59、12:00、18:00、隔天，以及早於第 1 版。
- **台北時間 00:30（UTC 前一天 16:30）生效的第 2 版**：

  | 比賽 | 歸屬 |
  |---|---|
  | 4/10 00:29 | v1 |
  | 4/10 00:30 | v2 |
  | 4/10 沒有開賽時間 | v1（當日版看 00:00） |
  | 4/11 | v2 |

  日界線依聯盟時區，沒有用 UTC 日期。
- **反例 A、B、C**（E3，兩種時區各跑一次）：行為都與設計相同。
  - A：同日中午關掉雙重賽順序 → 那一天整組退回以場次 id 排序。
  - B：中午關掉可信開賽時間 → 同上。
  - C：中午才打開 → 當天下午仍算 v1，隔天起算 v2。

**2. 只有一個版本時，結果與改動前相同。**
- 規格算例 42 → 45.51 → 44.47 逐位相同（B2 實測，加上它的測試）。
- 只改了 1 個既有測試：`test_ruleset_params_persisted_and_replay_uses_bound_ruleset`。
  - 改動內容：只把「批次的 `ruleset_id` 仍是 v1」改成「批次是 v2、卡片是 v1」。
  - 判斷：這是新語意必然的結果。§9.1 已把批次的 `ruleset_id` 改定義為「重算當時最新的版本」。
  - 沒有掩蓋退步：真正驗證「舊場用舊參數」的 `CON == 43.90` 斷言還在，而且多了 `card.ruleset_id == v1` 的斷言，反而更嚴格。
- 其他既有測試都沒有被放寬（diff 中只有 `test_life_core.py` 的 BL15 路由白名單）。

**3. 季中建立第 2 版（E2）。**

情境：第 2 版開啟盜壘，並把 `hit_gain` 0.80 改為 1.20。

| 檢查 | 結果 |
|---|---|
| 舊場 | v1，`batting.sb` 列在 `not_recorded`，SPD 只有 `appearance` |
| 新場 | v2，`not_recorded` 不含 `sb`，SPD 多了 `stolen_base` |
| 列表與單張的 `ruleset_version` | 都正確 |
| 改判舊場 / 改判新場 | 仍分別用 v1 / v2 |
| 每一步與預期值比對 | 逐欄一致 |

跨場狀態（目前值、高點、一致性觀察窗、連續缺賽）在版本交界處照常延續：
- 一致性觀察窗只收「該場、該版本可觀測」的屬性。
- 新版開啟盜壘後，舊場不會被補當成「盜壘可觀測」；新項目的觀察從新版第一場開始累積。我認為這合理。

各場也各用自己那一版的參數：
- E2b 把上限改成 44 後，舊場仍是 v1 的 99，新場才是 44。
- 但這也正是下面「重要 1」的來源。

**4. 同日排序（E3）。**
- 6 組（3 種反例 × 2 種時區），每組 10 場，涵蓋：
  - 同日兩場的 id 與時間相反。
  - 同日 00:30 的比賽。
  - 同隊同日有一場本人沒出賽。
  - 版本交界那天的組合。
- 三者全部一致：卡片列表的順序 = 用我的歸屬、直接呼叫聚合層得到的順序；`/me` 最新一張 = 引擎的最後一場。
- B1 另外驗證 D02、季中轉隊、同日為兩隊出賽之後，列表與引擎仍一致。

**5. migration 0020（M1 與它的測試）。**
- **只動 life 表**：schema 比對顯示 0020 只新增 `life_game_results.ruleset_id bigint NULL`，以及 FK `life_game_results_ruleset_id_fkey`；沒有移除任何東西，也沒有碰核心表。
- **一起套用**：0017 → head（0018、0019、0020 一次套用）→ 0017（life 物件全部清掉）→ head，前後 schema 完全相同。
- **與 ORM 比對**：`compare_metadata` 的差異全在既有核心表（`positions`、`report_images`、`season_rosters`、`season_team_divisions`），life 表 0 差異。
- **回填與降版**：它的測試先在已有 0019 資料、且兩個批次分屬不同版本的庫上升級，驗證回填為各自批次的版本；再 downgrade → upgrade。
- **「沒有批次的卡片」不存在**：`life_game_results.batch_id` 是 NOT NULL，所以不會有回填不到的卡片。
- **downgrade 與 How to revert** 都有。

**6. 卡片自己的版本。**
- **讀卡片自己的版本**：`not_recorded`、`bb_hp`、來源說明（事件）、`ruleset_version` 都讀卡片自己的 `ruleset_id`（E2）。
- **待結算的即時成績**：依該場目前的開賽時間判定版本，用那一版的開關聚合（讀程式碼確認）。
- **結果雜湊含版本**：E2 只把比賽日由 4/07 改到 4/10（沒有遞增 `data_version`），該場由 v1 改歸 v2，卡片被重寫，`revision.reason` 是 `ruleset_changed`，與預期值一致。
- **`create_ruleset_version`**：
  - 簽名不變。
  - 不帶時區的時間 → `ValueError`；早於最新一版 → `ValueError`。
  - 6 條連線同時建立、都不指定時間：拿到 v2–v7，沒有錯誤，生效時間單調不遞減。

### B. 修訂重播

**7. §9.2 八個情境，全部與預期值逐欄一致。**

| 情境 | 實驗 | 結果 |
|---|---|---|
| 1 重開、再定稿、作廢 | B2、E2 | 一致；作廢後的後續場次也重算了 |
| 2 改名單 | B1 | 一致 |
| 3 補登舊場、D02 | B1 | 一致 |
| 4 轉隊、同日兩隊、幽靈綁定 | B1 | 一致 |
| 5 創角前的比賽 | B1 | 一致 |
| 6 D03、並發 | B3 | 一致 |
| 7 增量 = 全季重跑 | 每一步都用預期值比對 | 一致 |
| 8 修訂差額 API | E2、B1、B2 | 數值正確 |

它的比對函式 `assert_incremental_matches_full_replay` 確實逐欄比對：屬性、高點、ready 卡的前後值、`detail`（去掉修訂中繼欄位）、`stat_snapshot`、雜湊、版本、事件的序號、屬性、來源、差額、`params_version`，並檢查「有效事件合計等於增量」。

沒比到的部分：
- 事件的 `data_version`。
- 非 ready 卡的狀態與跳過原因：清空後重跑本來就不會產生這種卡，所以只能檢查它們沒有有效事件。

這兩項我的預期值比對都補驗了，結果一致。

**8. 「修訂中／已取消的卡片帶入季末屬性，造成雜湊空轉」的修正：正確，沒有退步。**
- 卡片進入修訂中後，再定稿一場較晚的新比賽，修訂中卡片的 `updated_at` 不變（不再被重寫）。
- 資料庫裡修訂中卡片的前後值保留上次 ready 的值（CON 42.00 → 45.51）。

BL10 與 BL11a 的行為都沒變：

| 狀態 | 單張回應 | 細節 |
|---|---|---|
| 重開、worker 還沒跑 | 200 ready | 沿用 BL11a |
| 重開、worker 跑過 | 202 revising | 屬性不顯示，與 BL11a 相同（只有 ready 才顯示屬性） |
| 再定稿、worker 前 | 202 pending | h=1，`revision` 為 null |
| 再定稿、worker 後 | ready | CON 44.47；`revision` = `game_revised`，上一版 45.51，差額 −1.04 |
| 作廢 | 200 cancelled | `game_void` |

- 每一步置頂都保留，`seen_at` 都不變。
- 別人和 admin 讀這張卡片都回 404。

**9. 改名單（B1）與 D03（B3）。**
- **移出甲**：
  - 卡片轉為 cancelled 加 `removed_from_game`。
  - 置頂、`seen_at` 保留。
  - 11 筆事件都標為被取代，有效事件 0。
  - `revision` 的 CON 差額是 −3.51。
- **加入乙**：產生新卡。
- **把甲加回**：回到 ready，`revision` = `game_revised`，對照的是移出前那一版。
- **D03**：舊工作在提交前，另一條連線移出甲、遞增版本，並由另一個 worker 先完成。舊工作的結果是 `discarded_stale`，最終甲的卡片是 cancelled，6 個角色都與預期值一致。

**10. 其他情境（B1）。**
- **補登 4/08 舊場**：後續場次全部依序重播。
- **D02**：先定稿雙重賽第 2 場，再定稿第 1 場；引擎與列表的順序都是第 1 場在前。
- **季中轉隊、同日為紅隊（10:00）與綠隊（15:00）出賽**：卡片各帶自己的球隊；同隊同日另有一場本人沒出賽。
- **幽靈列綁定給丙**：補出 2 張卡。
- **創角前的比賽**：有卡、不計成長；改判後 `data_version` 是 2，仍然不計。
- 每一步都與預期值一致。

**11. 修訂前後差額（E2、B1、B2）。**
- **數值**：`after_diffs` = 新後值 − `previous_after_attrs`，逐項都對。
- **作廢或移出**：差額是「移除的貢獻」，即負的原增量。E2 作廢 d 場的 CON 差額 −1.43，等於原增量。
- **連續修訂兩次**：「上一版」指的是最近一次 ready 的結果（第 2 次修訂對照第 1 次修訂後的值，`previous_data_version` = 2），而不是最初的版本。我認為這樣對。
- **下游場次**：`reason` 是 `upstream_replayed`，差額正確。
- **差額不放進雜湊：合理。**
  - 雜湊沒變的卡片完全不寫，所以不會反覆重寫。我在 E2 重跑 worker 並觸發 reconcile，所有卡片的指紋都沒變。
  - 雜湊一變就會重算差額，所以該更新時一定會更新。
- **既有欄位都沒有被改。**
- **新欄位只給本人**：都在本人才能讀的卡片端點裡；別人和 admin 讀都是 404。
- **對玩家是否足以說明**：數值已足以說明「屬性前後差多少、為什麼」，但看不出成績本身改了什麼，見下方 b。

**12. 並發（B3）。**
- 3 個 worker 同時處理，期間連續 10 次切換置頂、已讀與偏好：
  - 沒有例外；PATCH 全部 200。
  - 每個角色只有 1 個 active 批次。
  - 置頂、已讀、paused 都保留。
  - 6 個角色都與預期值一致。
- 鎖逾時 503 的路徑在 `api.py` 與 `cards.py` 中沒有改動；它的情境 6 另外驗證了鎖逾時與語句逾時。
- pytest 沒有卡住。

**13. 效能（B4）。**

| 量測 | 1 個版本 | 3 個版本 |
|---|---|---|
| 單筆 `game_changed` 工作（30 角色 × 20 場，每個角色都重寫一張卡） | 32 次查詢 | 32 次查詢 |
| 卡片列表 limit 1 / 20 | 10 次 | 10 次 |
| `/me` | 14 次 | 14 次 |

- 單筆工作的時間約 0.12–0.16 秒。查詢次數不隨版本數增加。
- 卡片列表與 `/me` 都比 BL11a 審查 3 時多 1 次（原本 9、13）。多的那一次就是 `list_ruleset_versions`，不隨頁數、張數或版本數增加。我量的數字含認證查詢，所以比它回報的 7 次多。
- 6 變 7 的原因合理：原本一次 join 取「批次版本的開關」，現在改成「讀聯盟全部版本」，每場自己判定。

**14. 範圍**：見上方「審查範圍與檔案確認」。

### 重要（不阻擋 BL12；但在任何「可修改成長參數」的功能上線前必須處理）

**1. 新版調低上限，會讓玩家已拿到的成長在下一場被一次砍掉。**
- **重現（E2b）**：
  - v1 時期，CON 已長到 67.74。
  - 建立 v2，`cap_standard` = 44.00。
  - v2 的第一場：CON 67.74 → **44.00**，`delta` = −23.74，事件合計也是 −23.74。
- **原因**：`engine.py` 是 `capped_after = min(raw_after, game_cap)`，而這一版沒有考慮到 `pre_val` 已高於新上限的情況。
- **違反的決定**：Kris 的「玩家已拿到的成長不會因為管理員改設定而變動」。
- **M1 碰不到**：BL15 建立新版時，一律沿用上一版的 `params`（`admin.py:528`），只改能力開關；能力開關的改變不會產生負值。
- **建議**：二擇一。
  - 改成 `min(raw_after, max(game_cap, pre_val))`，也就是上限只擋增加。
  - 或在 `create_ruleset_version` 拒收上限下調。

  同理，其他會讓數值往回掉的參數，也要先想清楚舊場與新場交界的處理。

### 細節（不阻擋）
1. **生效時間不單調的舊資料，Python 與 SQL 判定會不同。**
   - `_ruleset_at_timestamp` 在遇到第一個「晚於比賽時間」的版本就停；SQL 的 CASE 則由最高版往下找。
   - E1 實例：v2 生效 5/1、v3 生效 4/1，4/15 的比賽 → Python 判 v1，SQL 與我的實作判 v3。
   - 只會發生在 BL12 之前、以明確時間建立的版本。建議上線前用一句 SQL 確認正式庫沒有這種資料，例如以 window function 比對同一聯盟、同一 code 前後版本的 `effective_at`。
2. **`create_ruleset_version` 接受未來的 `effective_at`**（E1b：2030 年 → v2 建立成功）。
   - 設計寫的是「建立當下、不可指定」。管理端點一律傳現在時間，所以實際碰不到。
   - 但若有人用程式建了未來版本，之後所有用「現在」建立的版本都會被拒收，直到那個時間過去。
3. **作廢後又重開的卡片，`revision.reason` 仍是舊的 `game_void`**（B2：state 是 revising）。
   - 前端若直接顯示 reason，會讓玩家誤以為比賽被作廢。
   - 建議重開時把 reason 改成新值，或讓前端以 state 為準。
4. **修訂紀錄只保留最近一次**，存在 `detail._revision`。
   - 雜湊靠「排除特定鍵名」把它排除在外。
   - 之後若有人往 `detail` 加其他中繼欄位，很容易忘了排除。建議 BL13 前改放到獨立欄位。
5. **README 第 5 節沒提到資料量對上線的影響**：回填是 `UPDATE` 全部卡片列。正式庫若已有試辦資料，會鎖住全部卡片列直到交易結束，請照 README 的建議，在非比賽時段設 `lock_timeout` 再執行。

### 獨立判斷

**a. 其他對玩家不直覺、或可被管理員操作而影響成長的情況**
1. **調低上限會砍掉已得成長**：見「重要 1」。
2. **改比賽的開賽時間或比賽日，會讓該場換版本。**
   - E2 已實測：改日期就換了版本，結果因此不同。
   - 記錄員或管理員若在版本交界附近改時間（例如把 11:30 改成 12:30），就能決定這場用舊版或新版（例如盜壘算不算），而且不需要經過重開。
   - 這是 §9.1「依開賽時間」的必然結果。建議 BL15 的稽核也記錄比賽時間的修改，或在版本交界日修改時間時提示。
3. **改聯盟時區（`PUT /admin/settings` 可以隨時改）會回溯改變過去比賽的歸屬。**
   - 時區不在版本快照裡，日界線與開賽時間的換算都用目前的時區。
   - 改時區後，版本交界附近的舊場可能換版本，也會影響創角當天的判定（BL09 既有）。
   - 建議試辦開始後鎖住時區，或把時區記進版本。
4. **同一天來回切換兩個時間開關，會讓那天的排序退回以場次 id 排序。**
   - 「先後」會影響一致性觀察窗與連續缺賽的順序，但只在同日多場時有差，影響小。
5. **新開某項能力後，新項目的觀察窗從零開始**：第一場就有成長、沒有一致性加成。這是合理的「重新開始」，但玩家可能覺得新版前幾場的成長比較少。屬預期行為，可在說明文字提一句。

**b. 新的回應欄位給前端做「修訂說明」夠不夠；前端要做的事**
- **現有欄位**：
  - 列表與 `/me`：`revised`、`revised_at`、`ruleset_version`。
  - 單張：`revision`，含 `reason`、`revised_at`、`previous_data_version`、`previous_after_attrs`、`after_diffs`。
- **足以呈現**：「這場在某時重新計算，原因是甲；每項屬性由多少變多少」。
- **不夠的地方**：
  1. 沒有上一版的成績快照，前端講不出「安打 2 → 1」這種玩家最在意的原因。建議後端在 `_revision` 一併存上一版的 `stat_snapshot`，或存成績差異。
  2. 只保留最近一次，沒有歷史。
  3. 版本只有號碼，看不出 v2 改了什麼。若要對玩家說明「本場起盜壘開始計分」，需要一個給玩家看的版本差異說明（BL15 的 `pending_changes` 是給管理員的）。
- **前端要做的事**：
  1. **列表**：`revised` 為 true 時顯示「已修訂」標記。`revised_at` 晚於 `seen_at` 時，視為「有新修訂但未讀」。目前修訂不會重設已讀，未讀數也不會增加，只能由前端用這兩個欄位自己判斷。
  2. **單張**：畫出修訂說明區塊。
     - 5 種 `reason` 的中文對照：`game_revised` 比賽紀錄更正、`game_void` 比賽作廢、`removed_from_game` 已從名單移除、`upstream_replayed` 先前場次更正連帶重算、`ruleset_changed` 比賽時間異動、改用另一版規則。
     - 八項屬性的「上一版 → 目前（差額）」表。
     - cancelled 卡片沒有 attributes，只能用 `revision` 顯示被移除的貢獻（負值）。
  3. **以 `state` 為準**，不要只看 `reason`（細節 3）。pending 時 `revision` 一律是 null，所以重算中不顯示舊的修訂說明。
  4. **型別**：加入上述選填欄位。
  5. **不要假設全聯盟的 `not_recorded` 相同**：同一角色的舊卡與新卡可能不同版本，「本聯盟未記錄」要逐張讀 `stats.not_recorded`。可顯示「規則第 n 版」。

**c. 對 BL13（里程碑、挑戰、徽章）的影響**
1. **徽章與里程碑必須在每次整季重播時重新推導**，存成和卡片同樣「有雜湊、只寫差異」的衍生資料，不能在結算當下一次性發放。原因：
   - 改判、作廢、補登、D02 都會改變「第幾場達成」甚至「有沒有達成」。只增不減的發放方式，會出現撤不回或重複發的問題。
   - 事件表只增不改、加上 `superseded_at` 的模式可以沿用。
2. **跨多場的挑戰會跨越版本**：例如連續 5 場安打，跨越 v1 → v2，而 v2 關掉了某項能力。BL13 要先決定用「每場各自的版本」還是「挑戰開始時的版本」來判定。
3. **同日排序不可靠時**（`ordering_reliable` 為 false），先後只依場次 id。「連續」類挑戰要決定這種日子怎麼算；建議同日視為同時，或不納入連續計算。
4. **修訂中繼資料目前塞在 `detail` 裡、靠鍵名排除在雜湊外**。BL13 再加欄位會更脆弱，建議改成獨立欄位或獨立表。
5. **cancelled 卡片保留置頂與已讀**；BL13 若把徽章顯示在卡片上，要定義 cancelled 卡片上的徽章怎麼處理。
6. **整體結構可以支撐 BL13**：逐場版本、整季重播、只寫差異、提交前檢查。B4 顯示 30 角色 × 20 場的單筆重播約 0.13 秒、32 次查詢，有餘裕再加推導。

**d. 上線前 Kris 需要知道的風險**
1. **上線順序**：0018、0019、0020 一起套用沒有問題（M1 實測 0017 → head → 0017 → head）。
   - 0020 會短暫鎖住 `life_rulesets` 與 `life_game_results`，並 `UPDATE` 全部卡片。
   - 若正式庫還沒有 life 資料，幾乎瞬間完成；若已有試辦資料，請在非比賽時段設 `lock_timeout`。
2. **上線後第一次重播會把既有的 cancelled 卡片重寫一次**（前後值改為空）。無害，但這些卡片不會有 `revision`。
3. **修訂差額不會因整季重建而還原**（README 已註明）。管理員若清空衍生表重跑，玩家看到的修訂說明會消失。
4. **「重要 1」**：在任何可修改成長參數的功能上線前，必須先處理。
5. **比賽時間、比賽日、聯盟時區都會影響版本歸屬**（a 的 2、3）。試辦期間建議不改聯盟時區。
6. **上線前用一句 SQL 確認**正式庫的 `life_rulesets` 生效時間單調不遞減（細節 1）。
7. **既有前提不變**：worker 仍要另外以排程執行 `--once`（設計 §7.4），部署設定尚未建立。

### 沒有驗證的部分
- 沒有在 Render 或 Supabase 上實際量測鎖等待與 migration 時間。
- 幽靈列在「不遞增版本」時靠 reconcile 補的那條路徑：我的實驗被同一場的遞增版本工作一起帶到了，所以沒有單獨觸發 reconcile；這條路徑由它的情境 4 測試覆蓋。
- 沒有連正式環境，也沒有讀 `backend/.env`。
- 審查期間 BL15 仍在修改 `admin.py`、`test_life_core.py`（17:09）；BL12 的檔案在審查前後大小與修改時間都相同。

### 回退方法
`alembic downgrade 20261219_0019`，再還原 BL12 改過的 life 程式檔：`models.py`、`rulesets.py`、`engine.py`、`settlement.py`、`cards.py`、`schemas_cards.py`。
- 降版只移除 `ruleset_id` 欄位。卡片、置頂、已讀、事件都保留。
- 退回舊程式後：
  - 舊程式算雜湊時不含 `_revision`，所以只有一個版本的 ready 卡片雜湊相同，不會重寫。
  - 已取消的卡片會被重寫一次（前後值改回目前屬性），無害。
  - `detail._revision` 會留在舊卡片裡，但沒有程式讀它。


---

## BL15 — 審查 1

- **結果**：**FAIL**（必修 2 項）
- **發現**：嚴重 0、重要 2（列為必修）、細節 3

整體設計與前後端品質很紮實：權限矩陣、防私人資料外洩、overview 固定查詢數、工作重排冪等與並發、規則試算純計算及 360 px 管理頁全棧實測全部通過。但審查獨立實驗實測重現兩個明確違反驗收條件的問題，列為必修：
1. **必修 1（驗收 6 — BL12 相容性與並發建版）**：`POST /life/admin/rulesets` 在取鎖前就先算 `now = _now()`，並發下踩到 BL12 新增的單調不遞減檢查，回未處理的 **HTTP 500（且遺漏 `Cache-Control: private, no-store`）**。
2. **必修 2（驗收 11 — 日誌失敗不中斷 worker）**：`log_worker_cycle` 未保護 `cycle_log_record`/`logger.log`，且 `worker.py` 的 `--once` 呼叫點不在 `try/except` 內，日誌本身拋例外會讓 `--once` 在結算完成後崩潰（exit code 1）。

### 審查範圍與檔案確認
- **後端（僅 BL15）**：新增 `backend/app/life/admin.py`、`schemas_admin.py`、`tests/test_life_admin.py`；修改 `api.py`（掛 `admin_router` 及 `PUT /life/admin/settings` 回 `LeagueSettingsPutOut`）、`schemas.py`（`LeagueSettingsPutOut`）、`worker.py`（僅 3 行：`import` 與 `--once`/迴圈兩處呼叫 `log_worker_cycle`，流程未改）、`tests/test_life_core.py`（路由白名單 +7 條、第 430 行配合新增 `settings_pending`/`pending_changes`，既有斷言未放寬）。
- **前端（僅 BL15）**：新增 `frontend/src/api/lifeAdmin.ts`、`frontend/src/life/admin/`、`frontend/src/life/testing/fakeLifeAdminServer.ts`、`frontend/src/pages/life/admin/`；修改 `App.tsx`（僅新增 `/admin/life` 包 `RequireRole roles={["admin"]}`）、`components/AppLayout.tsx`（僅新增 `{role === "admin" && <LifeAdminNavItem />}`）。
- **文件與證據**：`handoff/bl15/`（`README.md`、`e2e.py`、`run_e2e.sh`、`run_backend_tests.sh`、`evidence/`）。
- **確認未動**：無新增 migration（0020 屬 BL12）；未改 `settlement.py`、`engine.py`、`aggregation.py`、`rulesets.py`、`cards.py`、`models.py`（這些 diff 經確認全屬 BL12）；未改核心、`sw.js`、`package.json`、`package-lock.json`、`ScoreEntryPage`、部署設定。暫存區維持空（階段 A/B 已於 `7bb3487` commit）。

### 實跑指令與結果
1. **後端 ruff 與全套 pytest（自建獨立暫存庫 `statscenter_rv_bl15_py_20261219171826_45252`，空 cwd 不讀 `.env`、`STORAGE_BACKEND=local`、`timeout 480`，未呼叫 `run_backend_tests.sh` 以避免其自動 `git checkout`）**：
   - `ruff check backend/app backend/tests`：`rc=0`（All checks passed）。
   - `pytest -q backend/tests`：**659 passed, 0 failed**（235.06s），暫存庫已 DROP。
   - **Golden PNG 狀態**：本次執行後 `git diff --name-only -- 'fixtures/golden/*/scoreboard.png'` 為空（無新改動；未執行任何 git 還原指令）。
2. **前端靜態檢查、單元測試與建置**：
   - `cd frontend && npx tsc -b && npx eslint .`：`tsc rc=0`、`eslint rc=0`（0 errors，6 warnings 皆屬既有檔案）。
   - `cd frontend && npx vitest run`：**28 files, 260 passed (260)**（7.08s）。
   - `cd frontend && npm run build`：`rc=0`（3.06s）。
3. **獨立後端攻擊、並發與監測實驗（`rv_bl15_attacks.py`，暫存庫 `statscenter_rv_bl15_atk_20261219172127_46206`，結束已 DROP）**：
   - **EXP 1（權限矩陣＋Cache-Control）**：PASS。全部 7 個新端點 ×（未登入 401、`super_admin` 403、`power` 404、`user` 404、他聯盟 `admin` 404、全域關閉 404、非試辦名單 404、聯盟開關關閉仍 200），全數帶 `Cache-Control: private, no-store`。
   - **EXP 2（夾帶多餘欄位攻擊）**：PASS。`POST /trial`、`POST /jobs/{id}/retry`、`POST /rulesets` 夾帶 `character_id`／`params` 皆回 **422**。
   - **EXP 3（overview 查詢數與唯讀）**：PASS。0 角色 vs 15 角色＋30 筆工作，SQL 查詢數固定 **11 次 vs 11 次**，**0 寫入**，計數正確。
   - **EXP 4（`scan_possibly_stopped` 邊界）**：PASS。0 角色聯盟僅計算 `final`（不誤計 `reopened`/`void`）；跑 worker 後歸零；改判再定稿（`dv=3`）當下 0、超過 10 分鐘未掃描變 1。
   - **EXP 5（重排冪等＋跨操作者＋並發）**：PASS。同操作者同鍵同內容重送回相同 202、同鍵異內容 409、不同 admin 用同鍵互不衝突（202）、跨聯盟 job 回 404；兩 admin `Barrier` 並發重排同一 failed 工作回 `[202, 409]`。
   - **EXP 6a/6b（建版相同 409 與 `lock_timeout` 503）**：PASS。內容相同回 409 `ruleset_unchanged`；他連線持有 `life_rulesets:{lg}:R1` 鎖時，3 秒逾時回 **503 `busy` + `Retry-After: 5` + `Cache-Control: private, no-store`**。
   - **EXP 6c（BL12 單調 `effective_at` 並發競態）**：**FAIL（見必修 1）**。請求 A 先取 `now`，請求 B 晚 50 ms 取時並搶先取得鎖提交 v2（201），請求 A 隨後持較早 `effective_at` 進 `create_ruleset_version` → 回 **HTTP 500（`Cache-Control: None`）**。
   - **EXP 7（規則試算純計算＋規格算例）**：PASS。SQL 監聽確認 0 寫入且不碰角色／結算表；打者世家 CON 42、2 安 1 犧牲觸擊、輸球：`effective`（犧牲打 complete）得 **`+3.51`（45.51）**、`draft`（undetermined）得 **`+2.47`**、`differs=['CON','STA']`。
   - **EXP 8（私人資料掃描）**：PASS。全部 GET 管理端點回應不含球員真實姓名、`pinned`/`seen_at`/`dice`/`initial_attributes`/`current_attributes`。
   - **EXP 9（日誌失敗不中斷 worker）**：**FAIL（見必修 2）**。當 `logger.log` 拋出 `OSError("disk full")` 時，`log_worker_cycle` 直接拋出未捕獲例外，導致 `--once` 崩潰。
4. **獨立階段 C 真實全棧 360 px 走查（`rv_bl15_e2e.py`，暫存庫 `statscenter_rv_bl15_e2e_20261219172541_47276`，真實 `uvicorn`＋真實 `vite`＋真實 `worker --once`＋**真實 `/login` 表單登入**，結束關伺服器並 DROP）**：**43/43 檢查全數通過**：
   - Admin 真實 `/login` → 導覽列進 `/admin/life` 看總覽 → 改犧牲打為 `complete` 儲存見「設定已儲存，尚未生效」→ 試算規格算例 CON 42 見生效版 `+2.47` vs 草稿 `+3.51` 且標「不同」→ 建第 2 版 → 合成 failed 工作於畫面填原因重排、跑真實 `worker --once` 轉 `done` 且輸出 `life_worker_cycle` JSON → 停用聯盟（二次確認）→ 頁首登出並掛 `MutationObserver` 換真實 `/login` 登入球員（**管理頁內容 0 次閃現**），確認球員無入口且直進 `/admin/life` 被拒、核心比賽 `RV15-G2` 仍可定稿 → Admin 登入恢復聯盟、跑 `worker --once` 補算至 2 場、稽核區完整列出 3 種動作 → `super_admin` 真實登入無入口且 `/admin/life` 被拒；全程 360 px `scrollWidth = 360 <= 360`。
5. **sc-coder 走查腳本與證據抽查（驗收 15）**：檢視 `handoff/bl15/e2e.py`、`checks.txt`（52/52 OK）與 `360-04-trial.png`、`360-08-scan-stopped-warning.png`、`360-10-keyboard-focus.png`。其 `drive` 僅三處直接操作暫存 DB：合成 failed 工作（正常流程不會自然產出 4 次失敗）與將暫存合成資料的 `finalized_at`/`occurred_at` 往回撥以模擬 10 分鐘／2 小時經過，做法合理、不影響結論；惟其採測試 token 注入而非真實登入表單，已由本次獨立真實 `/login` 走查補齊驗證。

### 驗收條件逐項判定
1. **權限與 `no-store`**：PASS（附註：必修 1 觸發未處理 500 時會遺漏 `no-store`，修完必修 1 後即完全滿足）。
2. **不洩漏私人內容＆無改點端點**：PASS。admin 可寫端點僅 `PUT /settings`、`POST /jobs/{id}/retry`、`POST /rulesets`（`POST /trial` 純計算），皆不可寫角色點數；夾帶欄位全 422；所有 GET 回應與稽核白名單皆無私人資料。
3. **overview**：PASS（11 次固定 SQL、0 寫入、數字準確）。
4. **`scan_possibly_stopped` 提醒**：PASS（0 角色、停用恢復、重開／作廢不誤報、改判再定稿均通過實測；只用唯讀查詢）。
5. **工作列表與重排**：PASS（cursor、篩選、422、409、Idempotency-Key、跨操作者、跨聯盟 404、並發 `[202, 409]`、真實 worker 跑完、寫稽核）。
6. **規則集版本**：**FAIL** — 並發建版與 BL12 單調 `effective_at` 檢查不相容，實測爆 500（見必修 1）。
7. **改能力開關不建版與 PUT 回應**：PASS（`settings_pending`/`pending_changes` 正確；GET 不變；`test_life_core.py:430` 未放寬其他斷言）。
8. **逐聯盟停用與恢復**：PASS。
9. **規則試算**：PASS（純計算 0 寫入、規格算例 `+3.51` 與 BL12 引擎一致、輸入驗證完整）。
10. **稽核**：PASS（三類動作皆有紀錄、倒序與 cursor 分頁、無修改／刪除端點、白名單不含私人資料）。
11. **監測**：**FAIL** — `worker.py` 僅加 3 行日誌、內容與 warning 條件正確、不含私人資料，但日誌本身拋例外會中斷 `--once`（見必修 2）。
12. **前端管理頁**：PASS（權限隱藏／導離、全功能、409/503 處理、能力開關中文與 BL04 §4.1 及兩個 M1 未支援開關一致、360 px 無水平捲動、鍵盤與焦點可見、`["life"]` 清除含 admin→player 0 閃現、無新套件）。
13. **範圍**：PASS。
14. **全套檢查**：PASS（後端 659 passed、前端 260 passed、tsc/eslint/build 全過）。
15. **獨立整合走查與證據檢查**：PASS（43/43 通過）。

### 必修項目
1. **並發建立規則集版本在 BL12 單調 `effective_at` 檢查下會回傳 HTTP 500（且缺 `Cache-Control: private, no-store`）**（`backend/app/life/admin.py:529-532`）。
   - **原因**：`create_ruleset` 在 `create_ruleset_version` 取得交易鎖 `_lock(db, league_id, code)` **之前**就先計算 `now = _now()` 並傳入 `effective_at=now`。若請求 A 先取時間但晚於請求 B（或 worker 的 `current_r1_ruleset()`）取得鎖，請求 B 提交較晚的 `effective_at` 後，請求 A 進入 `rulesets.py:46-47` 即觸發 `ValueError("new ruleset effective_at cannot be earlier than the latest version")`，未捕獲而變成 500（並繞過 `LifeNoStoreMiddleware`）。
   - **修法**：呼叫 `create_ruleset_version` 時改傳 `effective_at=None`，讓 `rulesets.py:43` 在取得交易鎖**之後**才取當前 UTC 時間（同時建議在取鎖後才讀 `latest.params`，避免未來參數編輯競態）。請補一個並發測試：讓先取時的請求晚於後取時的請求取得鎖，斷言不回 500（只出現 201 與 409 `ruleset_unchanged`）且皆帶 `Cache-Control: private, no-store`。
2. **日誌寫入失敗時會讓 `worker --once` 在結算完成後崩潰退出（違反驗收 11）**（`backend/app/life/admin.py:772-785`、`backend/app/life/worker.py:243`）。
   - **原因**：`log_worker_cycle` 僅用 `try/except` 保護 `queue_metrics(...)`，未保護第 784–785 行的 `cycle_log_record(...)`、`json.dumps(...)` 與 `logger.log(...)`；且 `worker.py:243`（Kris 核定的正式 `--once` 模式）位於 `run_worker_once()` 的 `try/except` 之外。實測 `logger.log` 拋出 `OSError` 時整個呼叫直接中斷。
   - **修法**：將 `admin.py:777-785` 的 `cycle_log_record` 與 `logger.log` 整段一併納入 `try/except Exception:` 保護（監測失敗不可影響結算與退出碼），並補上單元測試驗證 `logger.log` 或 `cycle_log_record` 拋例外時 `log_worker_cycle` 與 `worker.main(["--once"])` 仍正常回傳 0。

### 細節（不擋，3）
1. **`backend/app/life/admin.py:521-528`**：`latest.params` 是在進入 `create_ruleset_version` 取鎖前讀取的。M1 不開放改參數故不影響結果，但既然會修必修 1，建議順手調整為先取鎖再讀 `latest`。
2. **`backend/app/life/admin.py:271-284`**：`unscanned_final_games` 比對 `LifeGameSource.data_version == Game.data_version`，不比對 `fingerprint`。若只用 `PATCH /games/{id}` 改 MVP／開賽時間（不遞增 `data_version`）且 worker 停機，不會觸發 `scan_possibly_stopped`。符合 §10.5 針對「已定稿比賽」的定義，註記為已知邊界即可。
3. **`frontend/src/pages/life/admin/TrialSection.tsx:139`**：投球 `NumberGrid` 全部欄位套用 `max={60}`（後端僅 `outs` 上限 60，`bf` 等為 99）；單場 60 打席實務上已足夠，日後可依欄位分設上限。

### 獨立判斷（a、b、c、d）

#### (a) §10.5 不加心跳表夠不夠？排程間隔建議多久？
- **在試辦階段夠用，但有兩個盲區須知情**：
  - 有新定稿比賽或待辦工作時，`scan_possibly_stopped` 與 `oldest_pending_over_threshold`（雙 10 分鐘門檻）足以在不加表的前提下抓出排程失效。
  - **盲區**：(1) 休兵期間完全沒有新比賽定稿或待辦工作時，排程停擺不會亮燈；(2) 只有新創角（`character_replay` 未被掃出前）或只改 MVP（不升 `data_version`）時不會觸發 `scan_possibly_stopped`。建議搭配 Render Cron Job 內建的失敗通知即可，M1 不必自建心跳表。
- **排程間隔建議**：**每 2 分鐘**（或 2–3 分鐘）。
  - 任務表試辦門檻要求「正常負載 95% 場次 2 分鐘內可查看」；若設 5 分鐘，平均等待即 2.5 分鐘、p95 超過 4.5 分鐘，直接不達標。每 2 分鐘跑一次既可滿足 2 分鐘 SLA，對 10 分鐘提醒門檻也剛好留出連續 5 輪容錯，避免單次排程抖動誤報。

#### (b) sc-coder 的五項設計細節評估
1. **試算預設八項各 40**：**合理**。避開 60／80 遞減門檻、基線直覺，且勾選即可自訂八項。
2. **操作者顯示「你」或「管理員 #編號」**：**合理**。嚴守不洩漏個人姓名與帳號資訊的邊界，同時方便操作者辨識自己與他人。
3. **工作列表新的在前**：**合理**。排錯場景一律先看最近執行的工作，搭配狀態篩選最順手。
4. **有提醒時入口顯示「野球人生管理（有提醒）」**：**合理**。不靠顏色即可辨識；「設定尚未生效」也歸入提醒可防管理員改完設定忘了建立新版本。
5. **既有 `/admin/settings` 對非 admin 回 403、新端點回 404 並存**：**合理（§10.5 已核定）**。避免破壞 BL05 既定測試契約，也不造成私人資料外洩。

#### (c) 對照任務表，管理員日常操作還缺什麼
- 任務表 BL15 驗收四點（重試、不可查私人收藏或改點、參數生效版本、逐聯盟停用恢復）皆已完整落地。
- 日常運維可於後續補強的便利項（不擋 M1）：(1) 工作列表提供對應比賽的快速檢視連結與常見 `last_error_code` 中文解釋；(2) 規則試算頁的一鍵預設範本（如標準打者／投手範例，減少手動填 25 格）；(3) 批次重排失敗工作（避免短暫連線異常時逐筆重排）；(4) 管理頁手動「重新整理」按鈕。

#### (d) 上線前 Kris 需要知道的風險
1. **先修完本次兩項必修再上線**：避免並發建版爆 500 與 `--once` 日誌例外中斷。
2. **Render Cron 間隔與成本權衡**：若採 2 分鐘排程以達 2 分鐘 SLA，每日啟動 720 次 Python 進程，冷啟動累計執行分鐘數可能接近甚至超過最小常駐 Background Worker 月費；建議先在 Render 實測單次 `--once` 冷啟動耗時與計費再決定維持 Cron 或改常駐。
3. **環境變數切換無時間戳**：全域開關或試辦名單重新開啟時，至下一輪 worker 完成前，總覽可能短暫出現「結算程序可能沒有在執行」（README 已註明）。
4. **能力開關「儲存」與「建立新版本」分離**：管理員若忘記按建立新版本，新開賽比賽仍沿用舊版（前端已有明顯橫幅與導覽提醒，上線說明仍應強調一次）。
5. **兩個 M1 未支援開關（`game_available_roster`、`season_frozen_dates`）**：前端已鎖定無法切換，但後端 `PUT /settings` 仍允許透過 API 設為 `complete`（結算會忽略、無資料錯誤，但若透過腳本誤改可能造成誤解）。

### 未驗證事項
- 未連線正式環境或 Supabase，未讀取 `backend/.env`。
- 未部署至 Render，未實測 Render Cron `--once` 冷啟動時間與 512 MB 容器記憶體。

### 回退方法
- BL15 沒有 migration，且未改動結算／引擎／核心／`sw.js`／`package.json`。
- 回退時刪除新檔：`backend/app/life/{admin.py,schemas_admin.py}`、`backend/tests/test_life_admin.py`、`frontend/src/api/lifeAdmin.ts`、`frontend/src/life/admin/`、`frontend/src/life/testing/fakeLifeAdminServer.ts`、`frontend/src/pages/life/admin/`、`handoff/bl15/`；並還原 `backend/app/life/{api.py,schemas.py,worker.py}`、`backend/tests/test_life_core.py`、`frontend/src/{App.tsx,components/AppLayout.tsx}` 中屬於 BL15 的改動（不動 BL12 檔案）。


---

## BL15 — 審查 2

- **結果**：**PASS**
- **發現**：嚴重 0、重要 0、細節 1（首審 2 項必修與指定補強項目全數驗證通過）

### 審查範圍與檔案確認
- **本輪修改（僅 BL15）**：`backend/app/life/admin.py`、`schemas_admin.py`、`api.py`（`PUT /life/admin/settings` 新增時區鎖定 409 與 M1 未支援開關 422）、`backend/tests/test_life_admin.py`、`frontend/src/life/admin/{adminCodes.ts,adminCodes.test.ts}`、`frontend/src/pages/life/admin/{TrialSection.tsx,LifeAdminPage.test.tsx}`、`handoff/bl15/{README.md,e2e.py,evidence/,*-checks.log}`。
- **確認未動**：`worker.py` 維持審查 1 內容（僅 3 行日誌呼叫）；無新增 migration（0020 屬 BL12、0021 屬 BL13a）；`settlement.py`/`engine.py`/`rulesets.py`/`cards.py`/`models.py` 異動屬 BL12 與 BL13a；`frontend/src/api/life.ts` 與 `challengeCodes.ts` 屬並行中的 BL13b；既有 BL05 測試未放寬；暫存區維持空。

### 實跑指令與結果
1. **後端隔離全套（暫存庫 `statscenter_rv_bl15r2_py_20261219180130_56883`、空 cwd、不讀 `.env`、`STORAGE_BACKEND=local`、`timeout 480`）**：
   - `ruff check backend/app backend/tests`：`rc=0`（All checks passed）。
   - `pytest -q backend/tests`：**683 passed, 0 failed**（253.56s，含 BL13a 與 BL15 新增測例），暫存庫已 DROP。
   - **Golden PNG 狀態**：全套執行期間報表測試改寫了 `fixtures/golden/01_standard_7inning_game/scoreboard.png` 與 `fixtures/golden/06_walkoff_game/scoreboard.png`；依硬性限制未自行還原，於此註明。
2. **前端靜態檢查、單元測試與建置**：
   - `cd frontend && npx tsc -b && npx eslint .`：`tsc rc=0`、`eslint rc=0`（0 errors，6 個既有檔案 warnings）。
   - `cd frontend && npx vitest run`：**28 files, 262 passed (262)**（6.76s）。
   - `cd frontend && npm run build`：`rc=0`（2.19s）。
3. **獨立後端並發、時區鎖定、日誌保護與 BL13a 隔離實驗（`rv_bl15_r2.py`，暫存庫 `statscenter_rv_bl15r2_exp_20261219180403_58213` 含 migration 0021，結束已 DROP）**：**全數通過**：
   - **複審 1（必修 1）**：
     - 重跑 EXP 6c（強制先入請求 A 晚於後入請求 B 取鎖）：回 **`reqA=409`、`reqB=201`**，無 500，兩者皆帶 `Cache-Control: private, no-store`。
     - 與 worker 首次結算 `current_r1_ruleset()` 並發建立第 1 版：回 `admin=409`、`worker_v=1`、`no-store`，無 500。
     - `create_ruleset_version` 拋出 `ValueError` → 回 **409 `ruleset_conflict`** + `no-store`（不回 500）。
     - BL13a 拒收未來生效時間下，`POST /rulesets`（傳 `effective_at=None`）正常回 **201**。
     - EXP 6a（相同內容 409 `ruleset_unchanged`）與 EXP 6b（鎖逾時 503 `busy` + `Retry-After: 5` + `no-store`）無退步。
   - **複審 2（必修 2）**：
     - `logger.log` 與 `logger.warning` 皆拋 `OSError("disk full")`、`cycle_log_record` 拋 `RuntimeError`、`json.dumps` 拋 `TypeError` → `log_worker_cycle` 皆正常返回，`worker.main(["--once"])` 一律回 **0**（循環模式亦有 `test_log_failure_never_breaks_the_worker` 驗證連跑 3 輪不中斷）。
     - `run_worker_once` 本身拋 `RuntimeError("db down")` → `worker.main(["--once"])` 仍回 **1**，確認保護沒有吞掉結算例外。
   - **複審 3（時區鎖定 §11.7）**：
     - 建版前 `overview.timezone_locked=False`、`PUT /settings {"timezone": "Asia/Tokyo"}` 成功（200）。
     - 建版後 `overview.timezone_locked=True`；同一個 PUT 同時改時區與 `capabilities.batting_rbi` → **409 `timezone_locked`** + `no-store`，時區與能力開關皆未寫入、稽核筆數不增；送**相同時區**＋改能力開關 → **200** 成功。
     - 鎖順序分析：`put_admin_settings`（改時區）持鎖順序為 `life_league_settings:{lg}` → `life_rulesets:{lg}:R1`，`create_ruleset`/`current_r1_ruleset` 只持 `life_rulesets:{lg}:R1`（只讀設定列），嚴格無環不會死結。
     - 4 個新聯盟實測「改時區 PUT vs 建 v1 POST」`Barrier` 並發 → 結果 `[(200, 201, 'America/New_York'), (409, 201, 'Asia/Taipei'), (200, 201, 'America/New_York'), (409, 201, 'Asia/Taipei')]`，兩種交錯次序皆正確，無「建版後又改到時區」、無死結或 500。
   - **複審 4（兩個 M1 未支援開關）**：
     - `game_available_roster=complete`（連同 `batting_steals=complete`）與 `season_frozen_dates=complete` 皆回 **422 `capability_unsupported`**，整筆不寫入、稽核不增；設 `not_recorded`/`undetermined` 回 200。
   - **複審 5（BL13a 新增端點授權隔離）**：
     - 管理員實打球員角色 `GET /challenge`、`PUT /challenge`（選 `hit`、改選 `walk`、略過 `null`）、`GET /badges` → 全部 **404** 且帶 `Cache-Control: private, no-store`，`life_challenge_choices` 列數維持 `0 -> 0`。
   - **複審 6（細節 2、3 與 README 補充）**：
     - `TrialSection.tsx:140-145` 與 `adminCodes.ts:145` 已依欄位分設上限（`outs: 60`、其餘 `99`）並補齊前後端對照測試與元件測試。
     - `handoff/bl15/README.md` 已補上「每 2 分鐘排程建議與成本提醒」「兩個監測盲區（休兵期、不遞增 `data_version` 的 MVP／開賽時間修改）」「時區鎖定」與「M1 未支援開關 422」。
   - **複審 7（抽樣重跑審查 1 通過項目）**：權限（401/403/404）、overview 唯讀（0 寫入、固定 12 次查詢含 `timezone_locked`）與零私人資料外洩、規則試算規格算例 CON `+3.51` 皆無退步。
4. **複審 9（360 px 真實後端＋真實前端全棧走查，含 migration 0021）**：重跑 `rv_bl15_e2e.py`（暫存庫 `statscenter_rv_bl15_e2e_20261219180413_58275`、真實 `uvicorn`＋真實 `vite`＋真實 `worker --once`＋真實 `/login` 表單）→ **43/43 全數通過**，管理頁在 BL13a 0021 資料表存在下運作正常、360 px 無水平捲動、admin→player 切換 0 閃現；結束已關伺服器並 DROP 暫存庫。

### 必修項目
無。

### 細節（不擋，1）
1. **`backend/app/life/api.py:221`（`timezone_locked_for_update`）**：改時區時會取 `life_rulesets:{league_id}:R1` 鎖，但 `put_admin_settings` 未比照 `create_ruleset` 設 `lock_timeout` 與 503 `busy` 攔截（沿用 BL05 既有寫法）。僅在「尚無版本且同時修改時區」的極窄視窗會撞鎖，不影響試辦。

### 未驗證事項與回退方法
- 未連線正式環境或 Supabase，未讀取 `backend/.env`，未部署至 Render，未安裝套件；未碰 `statscenter_rv_bl13a_*` 或其他既有資料庫。
- 回退方法同「BL15 — 審查 1」（另還原 `api.py` `PUT /admin/settings` 的時區鎖定與不支援開關檢查）。

## BL13a — 審查 1

**結果：PASS**

發現：嚴重 0、重要 0、細節 5

「BL12 — 審查 1」的重要 1 與細節 1–4 都已處理，而且正確。里程碑、挑戰、徽章與 API 我都自己寫了實驗，並另外計算預期值，結果全部一致。

### 審查範圍與檔案確認
- **工作樹的基準**：仍是 7bb3487，所以 `git diff` 同時包含 BL12 與 BL13a 的改動，我把兩者一起看。
- **BL13a 新增的檔案**：
  - 程式：`milestones.py`、`challenge_engine.py`、`challenges.py`、`schemas_challenges.py`。
  - migration：0021。
  - 測試：`test_life_bl13.py`、`test_life_bl13_migration.py`。
  - 文件：`handoff/bl13a/README.md`。
- **沒有改的檔案**：
  - `aggregation.py`、`access.py`、`creation.py`、`capabilities.py`：修改時間仍是 06:xx 或 13:09，沒有 diff。
  - `worker.py`：diff 只有 BL15 的 `log_worker_cycle`。
  - `admin.py`、`schemas_admin.py`、`test_life_admin.py`：未追蹤的 BL15 檔，裡面完全沒有引用挑戰相關的表或函式。
  - `frontend/`：只有 BL15 的檔案。
  - 核心程式、部署設定。
- **它改的既有測試，逐一判斷**：
  - `test_life_cards.py`：`badges` 由 `[]` 改為 `["season_first_hit"]`。規格算例那場有 2 安，必然拿到首安章，是新功能的結果。
  - `test_life_cards.py`、`test_life_settlement.py` 的清理順序多了三張新表：外鍵順序必需。
  - O01 的鎖表清單多了三張新表：覆蓋範圍變大，反而更嚴格。
  - `test_life_core.py`：
    - 路由白名單加了 3 條 BL13a 路由與 7 條 BL15 路由；`/me` 多了兩個鍵；PUT settings 的鍵（BL15）。
    - 第 535–547 行改成「先斷言帶未來時間會 `ValueError`，再直接插入一筆未來列，驗證它不算生效」。原斷言的意義（未來的版本不算生效）保留，又多驗了拒收，不算放寬。
  - `test_life_settlement.py` 的 `ruleset` 斷言：BL12 已判斷過，維持。

### 實跑指令與結果
1. **隔離執行**：
   - 每次新建名稱唯一的 `statscenter_rv_bl13a_<UTC>_<8hex>`。
   - 在沒有 `.env` 的暫存目錄執行，`STORAGE_BACKEND=local`。
   - pytest 一律用 `timeout -s KILL` 設總時限。
   - 沒有任何一次卡住；每個暫存庫跑完都已刪除，沒有殘留。
   - 沒有碰任何既有資料庫。
2. **ruff**：全部通過。
3. **pytest**：
   - 後端全套：**683 passed、0 failed**，249 秒。
     - 這次已包含 life 相關的全部測試檔。
     - sc-coder2 回報的那一項 BL15 失敗（`test_admin_has_no_endpoint_that_changes_character_points_or_attributes`），在我執行時已不存在：sc-coder 在 17:55 改了 `test_life_admin.py`。
   - fixtures：前後 shasum 相同，scoreboard.png 沒有被改寫。
4. **審查者實驗**（不在 repo）：`scratchpad/bl13a/` 下有：
   - `rv13.py`：預期值計算，加上「清空衍生表後全季重跑」的比對。
   - `test_rv13_a.py`、`test_rv13_b.py`、`test_rv13_c.py`、`test_rv13_m.py`：共 12 項，全部執行完畢。

   屬性的預期值，沿用 BL12 時我自己寫的 `rvlib.py`。

### A. BL12 審查事項
**1. 重要 1：上限只擋增加，已修好**（A1，重跑我的 E2b）。
- **情境**：v1 時期，CON 74.18、EYE 44.15、POW 35.95、SPD 33.50；第 2 版把 `cap_standard` 改為 40.00。
- **之後 3 場**（每場 3 安、1 保送）：

  | 屬性 | 新版前 | 新版 3 場後 | 說明 |
  |---|---|---|---|
  | CON | 74.18 | 74.18 | 高於新上限，不下降也不增加（`was_capped` 為 true） |
  | EYE | 44.15 | 44.15 | 同上 |
  | POW | 35.95 | 37.12 | 低於上限，照常成長 |
  | SPD | 33.50 | 34.40 | 低於上限，照常成長 |

- 逐場檢查三個條件：沒有屬性下降、原本低於上限的不會超過上限、原本高於上限的不變。**0 違反**，與預期值逐欄一致。
- **只有一個版本**：42 → 45.51 → 44.47 逐位相同（A1b）。
- **缺賽調整**：缺賽路徑不經過 `effective_cap`，照常依地板值下降（讀程式碼確認；M1 無法觸發確定缺賽）。
- **其他參數**：`floor_peak_ratio`、`absence_decay_*`、門檻與倍率都不會讓「非缺賽」的數值往回掉。版本交界處只有上限一項有這個風險，現已處理。

**2. 細節 1–4 都已處理，而且正確。**
- **細節 1**：`_ruleset_at_timestamp` 改成由最高版往下找。648 個組合（3 種生效時間排列，其中 2 種刻意不單調 × 27 種開關 × 8 種比賽時點）中，Python、SQL、我的實作 **0 不一致**。
- **細節 2**：
  - 未來 5 秒、未來 1 天 → `ValueError`。
  - 不指定時間 → 成功。
  - `test_life_core.py` 的改寫保留了原意（見上）。
  - BL15 的端點一律傳現在時間，不受影響。
- **細節 3**：作廢 → 重開 → 再定稿 → 作廢 → 再定稿，`revision.reason` 依序是 `game_void` → **`game_reopened`** → `game_revised` → `game_void` → `game_revised`，不再停在作廢。
- **細節 4**：
  - 修訂資料已搬到獨立欄位 `life_game_results.revision`。`detail` 不再有 `_revision` 與 `_revision_anchor`。
  - `previous_stats` 是完整的 `CardStatsOut`：含上一版規則的 `not_recorded`；A1b 中上一版 h=2、目前 h=1。
  - API 的 `revision` 不外露 `_anchor`、`previous_ruleset_id`、`previous_stat_snapshot`。
  - 雜湊不含修訂資料：重跑 worker 並觸發 reconcile 後，卡片指紋不變，不會反覆重寫。
  - 既有資料的搬移：見下方 3（M1 往返測試）。

### B. 里程碑、挑戰、徽章
**3. migration 0021（M1，加上它的測試）。**
- **只動 life 表**：
  - 新增三張表，並在 `life_game_results` 加上 `revision` 欄。
  - 三張新表都有 `league_id` 外鍵到 `leagues`，RLS 都開啟。
  - 外鍵：`leagues`、`life_characters`、`life_challenge_choices`、`games`、`life_batches`。
  - CHECK：`target_code`、`status`、`reason_code`、非空字串。
  - 部分唯一索引：`uq_life_badges_char_code_scope_active`（限 `superseded_at IS NULL` 的有效列）。
- **一起套用**：0017 → head（0018–0021 一次套用），life 表與 ORM 0 差異。
- **資料往返**：在 head 上產生真實資料（2 張有修訂的卡片、2 枚徽章、1 筆選擇）→ downgrade 到 0020 → upgrade。
  - downgrade 後：`detail._revision` 與 `_revision_anchor` 正確還原，三張新表都移除。
  - 再 upgrade 後：`revision` 與 `detail` 逐字相同，schema 與原本完全相同。
  - 之後跑 worker，**沒有任何卡片被重寫**。
  - 這同時驗證了「在已有 0020 資料的庫上升級並搬移」。
- **玩家的挑戰選擇在 downgrade 後會遺失**（往返後為 0 筆）。How to revert 與 README §5 都寫明了要先備份 `life_challenge_choices`。

**4. 里程碑（B1、B3、B4），全部與我的預期值一致。**

我的預期值：依引擎順序、用每場自己的版本開關、包含創角前場次，自己累計。

規格 §9.2 案例（B3）：

| 步驟 | 結果 |
|---|---|
| 前 23 場共 18 安，第 24 場 2 安，第 25 場 1 安 | 20 安章在**第 24 場** |
| 第 24 場改為 1 安 | 移到**第 25 場**；舊徽章列 `superseded_at` 有值；第 24 場的置頂與 `seen_at` 不變；卡片的 badges 由 `[]` 變成第 25 場的 `["season_hits_20"]` |
| 作廢第 25 場（共 19 安） | 20 安章消失 |
| 補登更早的創角前比賽（2 安） | 20 安章提前到第 18 場；首安章、第 10 場出賽章也一起提前 |
| 把球員從第 18 場名單移除 | 20 安章移到第 24 場 |

每一步都與預期值相同。每個（角色、代碼、範圍）最多只有 1 筆有效列。增量結果 = 清空後全季重跑。

其他情境：
- **雙重賽**（B1）：同一天兩場都計入；第 10 場出賽章落在預期值算出的場次。
- **首安章落在創角前的卡片上**（B1 的 G0）：符合 §11.3。
- **資料不可用的處理**（B4）：
  - 聯盟關閉打擊與投球核心時，進度回 `current=null`、`remaining=null`、`observable=false`、`league_not_recorded`，不是 0。出賽里程碑仍可計。
  - 第 2 版關閉打擊核心後，v2 比賽的 3 安不計入。
- **`/me` 的 `next_milestone`**：選中最接近完成、而且可觀測的那一項。
- **季中轉隊**：沒有單獨實跑。里程碑直接使用 BL08 的逐場紀錄，跨隊歸人已在 BL12 驗證過。

**5. 挑戰：§11.4 的九條規則逐條驗證（B1、B2）。**

B1 中同一角色有 12 筆選擇，覆蓋九條規則。我先依規格手算每筆的預期結果，再與 worker 寫入的結果比對：**0 不一致**。

| 選擇 | 情境 | 結果 |
|---|---|---|
| c0 | 創角前選的，創角前那場不適用；之後被 c1 取代 | `superseded` / `replaced_by_new_choice` |
| c1 | 開賽前選，當場 1 安 | `achieved`，挑戰章在 G1 |
| c2 | **開賽後才選**，不套用到 G1；G2 沒出賽 → 順延；G3 有出賽但 0 安 | `not_achieved` @G3 |
| c3 | 保送目標，當場 bb=0、hp=1（**明確零值**，觸身球不計） | `not_achieved` @G4 |
| c4 | 三振目標，G5 只打擊沒投球 → 順延；順延期間改選 c5 | `superseded` |
| c5 | 改選後的新目標，下一場判定 | `achieved` @G6 |
| c6 | 同一場開賽前又改選成 c7，**每場只結算最後一次** | `superseded` |
| c7 | 打席目標，當場只有犧牲打 | `achieved` @G7（PA 含犧牲打） |
| c8 | 略過 | `superseded` / `skipped` |
| c10 | 先在 G10 達成；G10 **作廢**後順延到 G11（0 安） | 由 `achieved` @G10 變為 `not_achieved` @G11；G10 的挑戰章標為被取代 |
| c11 | 晚補登：G12 開賽早於選擇時間，不套用 | `achieved` @G13 |
| c9 | 雙重賽：第 2 場（18:00）先定稿、第 1 場（13:00）還在進行 | 先是 `waiting_previous` / `previous_game_not_final`；第 1 場定稿後為 `achieved` @G9a。第 2 場也有安打，但**只發一枚章**（D02） |
| 角色乙 cB | 同日一場沒有開賽時間，排序不可靠 | `personal_goal_only` / `unreliable_game_order` |

B2 的兩個情境：
- **版本交界**：第 1 版沒有獨立四壞球開關，那場的保送不判定、順延；第 2 版開啟後，下一場的保送判定為 `achieved`。
- **試辦預設**（兩個時間開關都沒開）：
  - 當場 2 安，仍是 `personal_goal_only` / `unreliable_game_time`，挑戰章 0 枚。
  - GET 回 `personal_goal_only: true`，五個目標的 `can_auto_judge` 都是 false。

**純函式**：把同一組輸入（選擇與比賽順序）打亂 5 次，輸出完全相同。

**比較時間**：「開賽前最後一次選擇」以 `selected_at` 與「比賽日加開賽時間（聯盟時區）」比較，嚴格早於開賽時間才算。`selected_at` 是應用程式的伺服器時間（Python `datetime.now(utc)`），不是資料庫的 `now()`。

**6. 徽章與挑戰不影響八項屬性。**
- 以 BL12 時我自己的屬性預期值計算，在 B1、B3、B5 中比對所有角色（含 12 筆挑戰、多次里程碑移動、並發），**逐欄一致**。比對範圍：目前屬性、高點、每張卡的前後值、事件合計、`params_version`。
- `evaluate_milestones` 與 `evaluate_challenges` 都在引擎模擬之後才執行，只讀模擬結果，不回寫。

**7. 衍生資料的一致性。**
- **增量 = 全季重跑**：B1、B3、B5 都在交易內清空 8 張衍生表後全季重跑，再 rollback。有效徽章（代碼、範圍、場次、`data_version`）、挑戰結果（狀態、場次、原因）、角色屬性、ready 卡片都逐欄相同。
- **全季重跑不刪玩家的選擇**：重跑前後，選擇的筆數與 id 總和都相同。程式碼裡也沒有任何刪除 `life_challenge_choices` 的語句。
- **並發**（B5）：3 個 worker 同時重播 5 個角色，沒有例外、沒有重複的有效徽章，屬性與預期值一致。
- **重送不重發**：再跑一次並觸發 reconcile，有效徽章的 id 完全不變。
- **舊工作不覆蓋新批次**：BL12 的 D03 機制不變。
- **重播進行中選擇挑戰**（B5）：
  - 我在 `before_commit_hook` 裡用 API PUT 一筆新選擇，回 200。
  - 那筆工作因此 `discarded_stale`，驗證了「提交前比對選擇的最大識別碼」。
  - 重跑後，新選擇有推導結果。

**8. API（C1）。**
- **授權攻擊**：GET challenge、PUT challenge、GET badges 三個端點，對 9 種攻擊 id 都回與 BL06 逐位元組相同的 404（41 bytes），且帶 no-store。9 種攻擊 id：
  - 別人的角色、別聯盟的角色、不存在的 id。
  - `abc`、`-1`、`0`、`1e3`、20 位數、空白。
- **管理員**：本聯盟 admin 對同一角色的讀與選都回 404。`admin.py` 沒有任何挑戰相關的寫入。**「管理員不能替玩家選挑戰」成立。**
- **身分與開關**：未登入 401；super_admin 403（帶 no-store）；全域開關關閉、聯盟不在試辦名單時，都是 404。
- **自己的草稿與封存角色**：
  - 草稿：GET 200，PUT 409 `character_not_active`。
  - 封存：GET 200，PUT 409 `character_archived`。
- **輸入驗證**：
  - 回 422：缺 `Idempotency-Key`、空白鍵、129 字元的鍵、非法 `target_code`（例如 `homer`）、缺 `target_code` 欄位。
  - **多帶欄位也回 422**：PUT 的 schema 是 `extra=forbid`，與 BL11a 的 PATCH 一致。
- **Idempotency-Key**：
  - 相同鍵、相同內容重送 → 200，回同一個 `choice_id`。
  - 相同鍵、不同內容 → 409 `idempotency_conflict`，帶 no-store。
  - 4 條連線同時送：兩台裝置用不同的鍵，各自新增一筆；兩個請求用同一個鍵，只新增一筆、回同一個 id。全部 200。
- **選擇不影響重播**：角色的 `version` 不變；選擇當下沒有建立任何工作，之後掃描只出現到期的 reconcile。
- **鎖逾時**：另一條連線持有角色列鎖時，PUT 在 5.0 秒後回 503 `busy`，帶 `Retry-After: 3` 與 no-store；之後用同一個鍵重送，回 200。
- **不外露內部識別碼與他人資料**：challenge、badges、列表、單張卡、`/me` 都沒有 `batch_id`、`job_id`、`result_hash`、`roll_log`（`/me` 本來就回本人的 `player_id` 與初始值，不算外露）。
- **卡片的 badges 與 challenge**：只在 ready 時填入，與該場的有效徽章、該場結算的挑戰一致（B1 列表）。

**9. 既有契約。**
- **卡片回應**：既有欄位的名稱、型別、意義都不變；只是 `badges` 從空陣列變成有內容，`challenge` 從 null 變成物件。
- **前端現有的 BL11b 頁面**：沒有任何地方讀 `badges` 或 `challenge`，所以執行時不會壞。
- **前端型別**：`frontend/src/api/life.ts:184` 的 `challenge: null` 已不準確，BL13b 要改成 `CardChallenge | null`。
- **`revision.reason` 多了 `game_reopened`**：BL11b 若有窮舉這個值域的對照表，要加上。

**10. 效能（C2，30 角色 × 20 場）。**

單筆 `game_changed` 工作，每個角色都重寫一張卡：

| 每個角色的選擇數 | 查詢次數 | 時間 |
|---|---|---|
| 0 | 35 | 0.13 秒 |
| 20 | 37 | 0.14 秒 |

- 有選擇時多 2 次（載入既有結果、未定稿比賽），不隨選擇數增加。

端點的查詢次數（含認證）：

| 端點 | 選擇 0 筆、徽章 2 枚 | 選擇 20 筆、徽章 15 枚 |
|---|---|---|
| 卡片列表 limit 1 / 20 | 9 | 9 |
| GET challenge | 8 | 9 |
| GET badges | 9 | 9 |
| `/me` | 19 | 20 |
| PUT challenge | 12 | 12 |

- GET challenge 與 `/me` 多出的 1 次：只有存在選擇時才查詢結果，之後固定。
- 卡片列表比 BL12 少 1 次（10 → 9），與它回報的 7 → 6 一致。
- `/me` 比 BL12 多 5–6 次（14 → 19–20），固定不成長。

**11. 範圍**：見上方「審查範圍與檔案確認」。

**13. README 與程式一致。**
- 徽章代碼 9 個、目標代碼 5 個、狀態 7 個、修訂原因 6 個，逐一對照 Literal、CHECK 與列舉，都一致。
- 原因碼表少了 `season_archived`：CHECK 有，保留給 BL14（細節 2）。
- 狀態與原因碼的說明與前端呈現指引，已足夠讓前端實作。

### 細節（不阻擋）
1. **`life_badges.badge_code` 只檢查非空字串，沒有限制值域**。值域固定是 9 個；設計 §7.2 補充規定「代碼類 TEXT 欄位值域固定就加 CHECK」，建議補上。
2. **README §2.4 的原因碼表少了 `season_archived`**。
3. **徽章重發會換掉 `awarded_at`**：達標場次沒變、但該場 `data_version` 遞增時（例如只改了別的欄位），徽章會被取代並重寫一列，`awarded_at` 變成重算時間。
   - 收藏室若顯示「獲得時間」會跳動。
   - 建議前端顯示 `game_date`；或後端在場次不變時沿用舊的 `awarded_at`。
4. **里程碑進度與徽章的資料來源不同**：
   - 進度由 API 讀 ready 卡片的成績快照即時累計，而且排除「卡片版本落後於比賽」的待結算卡片。
   - 徽章由重播寫入。
   - 待結算期間，可能出現「已達成，但 `current` 暫時少幾支」。重播後就一致，影響小。
5. **`/me` 由 14 次查詢增加到 19–20 次**（固定）。`/me` 是首頁呼叫，之後若要省，可以把里程碑進度和挑戰摘要合併成一次查詢。

### 獨立判斷

**a. 回應結構給前端夠不夠**

大致夠用：
- **賽後卡**：`badges`（代碼）與 `challenge`（目標、狀態、原因）。
- **挑戰頁**：`current`、`available_targets`（含能否判定與原因）、`recent_results`（含場次日期）、`effective_after`。
- **收藏室**：徽章（種類、場次、日期）與四種里程碑進度。
- **修訂說明**：`revision.previous_stats` 加上 `after_diffs`。

建議 BL13b 開工前補的欄位：
1. **等待前場時，沒有告訴前端在等哪一場**。
   - 建議在 `ChallengeCurrentOut` 加 `waiting_game: {game_id, game_date, opponent}`。
   - 否則只能顯示「球隊有較早場次未定稿」，玩家不知道是哪一場。
2. **挑戰頁的 `current.game_id` 永遠是 null**：因為已結算的選擇不會是 current。
   - 建議加 `last_result`，就是 `recent_results` 的第一筆，前端可以直接用；目前要從 `recent_results` 自己找。
3. **收藏室的「全部比賽」與「置頂」**：用既有的卡片列表 `pinned=true` 就可以。
   - 但徽章項目只有 `game_id` 和 `game_date`，沒有對手與比分。點進去要再呼叫單張卡，可以接受。
4. **`CardChallengeOut` 沒有「已達成但未讀」的概念**；挑戰達成也不會讓未讀數增加。若要在首頁提示「挑戰達成」，需要 `/me` 加 `recent_challenge_result`，或由前端比較 `seen_at`。
5. **`personal_goal_only` 時沒有「需要開啟哪些開關」的機器可讀清單**。前端只能寫死說明文字；這可接受，因為一般玩家也改不了開關。

BL13b 前端要做的型別調整：
- `challenge: CardChallenge | null`。
- `revision.previous_stats` 與 `RevisionReason` 加上 `game_reopened`。
- 新增 challenge、badges 的型別。
- `/me` 加上 `active_challenge`、`next_milestone`。

**b. 試辦預設下挑戰只是個人目標：說明文字與要開的開關**
- **建議文案**：
  - 挑戰頁頂部：「目前聯盟的比賽紀錄沒有記錄準確的開賽時間，挑戰會先當成你自己的下場目標，不會自動判定，也不會出挑戰章。這不是故障，選擇照樣會保留。」
  - 每張卡：不顯示「未達成」，只顯示「個人目標：敲出安打」。
  - 不可使用「失敗」「錯誤」「待修」等字眼。
- **要開始判定，聯盟要同時做到三件事**：
  1. 開啟 `reliable_start_time` 與 `reliable_doubleheader_order`，並讓 BL15 建立新版本。新版只管之後開賽的比賽；生效當天沒有開賽時間的比賽，隔天才算。
  2. 比賽要填開賽時間；同日多場時，開賽時間不可重複。
  3. 「選到保送」另需 `batting_bb_separate`。「拿下三振」需要投球核心（預設已開）。
- **管理端應提示**：建議 BL15 在開關說明裡標示「開啟這兩項後，挑戰才會自動判定」。

**c. 對 BL14（封季、年度報告）的影響**
1. **`archived` 狀態與 `season_archived` 原因已預留**。但目前狀態是由推導函式算出、再用雜湊比對寫入。BL14 若直接把結果改成 `archived`，下一次重播會依推導結果改回去。
   - BL14 必須把「季已封存」作為推導函式的輸入（例如傳入封季時間），讓推導自己產生 `archived`。
   - 或在季封存後停止重播該季。
2. **封季後的修訂**：設計是「一律整季重播」，封季後若有人改判，徽章與挑戰都會跟著移動。BL14 要決定封季後是否凍結衍生資料：
   - 若凍結：需要「季已封存就不重播」的判斷，並讓報告讀快照。
   - 若不凍結：年度報告要能重產。
3. **年度報告需要的累計數**：例如全季安打、挑戰達成率。目前只能從卡片和挑戰結果現算，沒有季彙總表。以 20 場的規模，現算足夠。
4. **挑戰選擇是只增不改的輸入**，季末封存不會刪除，報告可以回溯完整歷程。這點對 BL14 有利。
5. **徽章的範圍鍵** `season:{id}`、`game:{id}` 已足夠跨季區分。

**d. 上線前 Kris 需要知道的風險**
1. **0021 的 downgrade 會刪除玩家的挑戰選擇**（輸入資料，無法重算）。開放挑戰後若要回退，必須先依 How to revert 備份。
2. **試辦預設下挑戰不會出章**（b）。請先決定試辦聯盟是否要開啟兩個時間開關並填開賽時間。否則挑戰功能看起來會像是沒有作用。
3. **「尚未定稿」的阻擋包含 `scheduled`**：若正式資料裡有過去日期、從未更新狀態的 `scheduled` 比賽（例如雨天停賽卻沒改成延賽或取消），之後同隊比賽的挑戰會一直停在「等待前場結果」。上線前建議查一次：同季、日期早於今天、仍為 `scheduled` 的比賽。
4. **等待前場的比賽定稿後，若本人沒出賽那一場**，角色要等下一次自己出賽，或每小時的 reconcile，才會從等待中解開。
5. **`/me` 的查詢次數增加**（細節 5），在 Supabase 免費方案上會讓首頁稍慢，但仍是固定次數。
6. **既有前提不變**：worker 要以排程執行 `--once`（設計 §7.4）。migration 0018–0021 可以一次套用，但建立外鍵時需要短暫的鎖，請在非比賽時段設 `lock_timeout`。

### 沒有驗證的部分
- 確定缺賽（缺賽調整）在 M1 無法觸發，只讀了程式碼。
- 里程碑的季中轉隊情境沒有單獨實跑。
- 沒有在 Render 或 Supabase 上量測。
- 沒有連正式環境，也沒有讀 `backend/.env`。

### 回退方法
`alembic downgrade 20261219_0020`（**先備份** `life_challenge_choices`），再還原 BL13a 的程式檔。
- 降版會把 `revision` 還原回 `detail._revision`；實測往返後逐字相同。
- 降版會移除三張新表。

## BL13a — 審查 1 補充

**結果：PASS**

發現：嚴重 0、重要 0、細節 2

sc-coder2 依「BL13a — 審查 1」的細節 1、2、3 與獨立判斷 a 做的五項補充都正確，既有欄位的名稱、型別、意義都沒有改。

### 範圍
- 自 BL13a 審查 1 之後變動的 BL13a 檔案：`models.py`、`settlement.py`、`challenges.py`、`schemas_challenges.py`、migration 0021、`test_life_bl13.py`、`test_life_bl13_migration.py`、`handoff/bl13a/README.md`，與 sc-coder2 的回報一致。
- 其他 life 程式檔的修改時間都沒變。`test_life_admin.py` 在 17:55 有改動，屬 BL15，不在範圍。
- `frontend/` 是 sc-coder 進行中的 BL13b，沒看。

### 實跑指令與結果
- **隔離執行**：
  - 每次新建名稱唯一的 `statscenter_rv_bl13a_*` 暫存庫，在沒有 `.env` 的目錄執行，pytest 一律設總時限。
  - 沒有卡住；跑完殘留 0。
  - 沒有碰任何既有資料庫。
- **ruff**：通過。
- **後端全套**（含 life 的全部測試）：**685 passed、0 failed**，249 秒。
- **我的實驗**：
  - 新增 `scratchpad/bl13a/test_rv13_s.py`（3 項）。
  - 重跑 `test_rv13_b.py`、`test_rv13_c.py`、`test_rv13_m.py`（8 項），全部通過，數字與審查 1 相同。
- **環境**：
  - fixtures 前後 shasum 相同，scoreboard.png 沒被改寫。
  - `git diff --cached` 仍是空的。

### 逐項確認
**(1) 五項改動，既有欄位不變**
- **badge_code CHECK**：
  - `ck_life_badges_code` 限定 9 個值，ORM 與 0021 的文字相同；取代原本的 `ck_life_badges_code_nonempty`。
  - 直接插入 `season_hits_30` 會被拒（`ck_life_badges_code`）。
- **awarded_at**：見 (3)。
- **`waiting_game`**：在 `ChallengeCurrentOut` 與 `MeChallengeSummaryOut` 新增，為選填欄位、預設 null，只在 `waiting_previous` 時才查詢並填入。
- **`last_result`**：在 `ChallengeStateOut` 新增，取 `recent_results` 中第一筆 `achieved` 或 `not_achieved`。實測與 `recent_results[0]` 相同。
- **既有欄位**：所有既有欄位的名稱、型別、預設值都沒變，只有新增。

**(2) `waiting_game` 的範圍與授權**（S1、S2）
- **一般情況**：
  - 選擇在 09:00，本隊 13:00 那場進行中，18:00 那場已定稿。回傳 `{game_id: 13:00 那場, game_date: 2026-04-10, opponent: 對手隊名}`，`/me` 的 `active_challenge.waiting_game` 相同。
  - 13:00 那場定稿後，`waiting_game` 消失，結果為 `achieved`@18:00 那場（13:00 那場本人沒出賽，順延）。
- **不會指到別隊或別聯盟**：同時段有其他聯盟更早的未定稿比賽（10:00），以及本聯盟兩支他隊之間的未定稿比賽，都沒有被選到。查詢限定同聯盟、同季、本人名單上的球隊。
- **授權攻擊**：
  - 同聯盟的其他玩家、本聯盟 admin 讀 A 的挑戰 → 與 BL06 逐位元組相同的 404。
  - challenge 與 `/me` 的回應都沒有 `batch_id`、`job_id`、`result_hash`、`roll_log`。
  - C1 的 9 種攻擊 id、super_admin、未登入、三層開關，重跑結果都與審查 1 相同。
- **季中轉隊：細節 1**。查詢用的是本人在該季的**所有**名單列（含已轉出的舊隊），引擎判斷「等待前場」時只看本場所屬球隊。
  - **實測 S2**：
    - 球員從紅隊轉到綠隊，選擇在 09:00。
    - 舊隊紅隊 13:00 有一場 `scheduled`（與本人無關），新隊 15:00 進行中，新隊 18:00 已定稿且本人有出賽。
    - 引擎依新隊 15:00 那場判定 `waiting_previous`（正確），但 `waiting_game` 回的是**舊隊 13:00 那場**。
    - 新隊 15:00 那場定稿後，挑戰就結算為 `achieved`；舊隊那場仍是 `scheduled`，這說明它從來不是阻擋原因。
  - **影響**：
    - 只影響顯示，不影響判定；舊隊是本人曾效力的球隊，不算洩漏。
    - 但會讓玩家等錯的比賽。舊隊若有一場過去日期、從未更新狀態的 `scheduled` 比賽，轉隊後 `waiting_game` 會一直指向它（只在確實處於等待時才顯示）。
    - README 第 61 行寫「僅限本人所屬球隊的較早未定稿比賽」，這個說法在轉隊時不夠精確。
  - **建議**：結算時把實際的阻擋比賽寫進 `life_challenge_results.game_id`（waiting 時目前是 null），或另加一欄，API 直接讀這個值，就不必另外推測。
- **同日為兩隊出賽**：沒有單獨實跑。
  - 讀程式碼：若主客兩隊都在本人名單上，`opponent` 固定取客隊名稱。這時「對手」有可能是本人的另一隊，與細節 1 同源，修法相同。
- **查詢次數**：
  - 等待中時，GET challenge 10 次、`/me` 21 次；已結算時 9 次與 20 次。
  - 只在等待時多 1 次，固定不成長。

**(3) awarded_at**（S3）

| 步驟 | 結果 |
|---|---|
| 同一場只遞增 `data_version`（內容不變） | 徽章列 1 → 2（舊列標為被取代）；新列的 `data_version` 1 → 2，**`awarded_at` 沿用原值** |
| 再跑兩次並觸發 reconcile | 徽章列與卡片指紋都不變，沒有反覆重寫 |
| 首安改到第 2 場 | `awarded_at` 更新為重算時間 |
| 再改回第 1 場 | `awarded_at` 為這次重算的時間，不是最初的時間 |

- 最後一步是「移到別場就更新」的必然結果，合理。API 的 badges 回傳同一個值。
- 雜湊沒有因此改變：B1、B3、B5 的「增量 = 清空後全季重跑」都仍然成立。

**(4) migration 0021**（重跑 M1）
- 0017 → head（0018–0021 一次套用）。
- life 表與 ORM 0 差異（compare_metadata）。
- 0021 沒有碰 life 以外的任何東西；三張表的 RLS、6 個 CHECK、5 種外鍵都在。
- 用真實資料 downgrade → upgrade：
  - schema 與原本完全相同。
  - `revision` 與 `detail` 逐字相同。
  - 之後跑 worker，沒有重寫任何卡片。
- 玩家的挑戰選擇在降版後會遺失，已有文件說明（同審查 1）。

**(5) 查詢次數仍固定**（重跑 C2，30 角色 × 20 場）
- 單筆工作：35 次；有選擇時 37 次。
- 卡片列表（limit 1 或 20）9 次；GET challenge 8–9 次；GET badges 9 次；`/me` 19–20 次；PUT 12 次。
- 都與審查 1 相同，不隨選擇數或徽章數增加。等待中多 1 次，見 (2)。

**(6) README 與程式一致**
- 已補上：原因碼表的 `season_archived`（第 225 行）；`waiting_game`、`last_result`、`/me` 的說明（第 61、62、174 行）；聯盟要開哪些開關才會自動判定（第 232–236 行）；0021 的 `ck_life_badges_code`。
- 這些說明都與程式一致。唯一不精確的是第 61 行「僅限本人所屬球隊」，見細節 1。

### 細節（不阻擋）
1. **轉隊時 `waiting_game` 可能指到舊隊的比賽**，與引擎實際等待的比賽不同（見 (2)）。只影響顯示；建議把阻擋比賽的 id 寫進結果，由 API 直接讀取。
2. **`last_result` 只在最近 20 筆裡找**。若最近 20 筆都是改選或略過（`superseded`），即使更早有已結算的結果，`last_result` 也是 null。實務上罕見，前端把 null 顯示為「尚無結果」即可。

### 回退方法
同「BL13a — 審查 1」：`alembic downgrade 20261219_0020`（先備份 `life_challenge_choices`），再還原程式檔。


## BL13b — 審查 1

**結果：PASS**

發現：嚴重 0、重要 0、細節 3

BL13b（賽後卡徽章與挑戰結果、下一場挑戰頁、收藏室、修訂說明、規則版次與里程碑進度）前端實作乾淨、契約對齊完整，所有靜態檢查、前後端全套測試與獨立 360 px 真實全端走查皆通過；走查中針對驗收 15（G1 改判後切到第 2 版）也已確認非後端缺陷，並以正常時序實測證實舊場次改判維持規則第 1 版。

### 審查範圍與隔離確認
- **前端修改**：`frontend/src/App.tsx`（僅新增 `/life/challenge` 與 `/life/collection`，皆包在 `RedirectSuperAdmin`）、`frontend/src/api/life.ts`、`frontend/src/life/lifeCache.ts`、`frontend/src/life/paths.ts`、`frontend/src/life/accountSwitch.test.tsx`、`frontend/src/life/testing/fakeLifeServer.ts`、`frontend/src/life/testing/cardFixtures.ts`、`frontend/src/pages/life/GrowthList.tsx`、`frontend/src/pages/life/LifeCardPage.tsx`、`frontend/src/pages/life/LifeHomePage.tsx`、`frontend/src/pages/life/lifeCreate.css`。
- **前端新增**：`frontend/src/life/challengeCodes.ts`、`challengeCodes.test.ts`、`challengeKey.ts`、`challengeCache.test.ts`、`challengeQueries.ts`、`frontend/src/pages/life/ChallengeParts.tsx`、`LifeChallengePage.tsx`、`LifeChallengePage.test.tsx`、`LifeCollectionPage.tsx`、`LifeBadges.test.tsx`、`handoff/bl13b/`。
- **未動範圍確認**：BL13b 未更動任何後端檔案、管理頁（`frontend/src/pages/life/admin/`）、`frontend/public/sw.js`、`frontend/package.json`、`frontend/package-lock.json`、記錄員計分頁或部署設定。工作樹內同時存在的 BL12、BL13a、BL15 與進行中的 BL14a（migration `0022`）皆未碰觸。
- **Git 狀態**：`git diff --cached` 維持空白（HEAD 為 `7bb3487`）；`fixtures/golden/01_standard_7inning_game/scoreboard.png` 與 `06_walkoff_game/scoreboard.png` 依限制保留未還原。

### 實跑指令與結果
1. **前端型別與 Lint**：
   - `cd frontend && npx tsc -b && npx eslint .` → **通過**（`tsc rc=0`、`eslint rc=0`、0 errors、6 個既有檔案 warnings）。
2. **前端單元／整合測試**：
   - `cd frontend && npx vitest run` → **32 檔、307 passed（307）**（7.24s），含 `challengeCodes.test.ts`（9）、`challengeCache.test.ts`（3）、`LifeChallengePage.test.tsx`（16）、`LifeBadges.test.tsx`（16）、`accountSwitch.test.tsx`（3）、`LifeCreatePage.test.tsx`（18）、`LifeAdminPage.test.tsx`（21）。
3. **前端建置**：
   - `cd frontend && npm run build` → **通過**（`rc=0`，2.21s）。
4. **後端 Ruff 與全套測試（隔離暫存庫）**：
   - 於無 `.env` 的暫存目錄建立 `statscenter_rv_bl13b_py_20261219182307_65726`、`STORAGE_BACKEND=local`、`timeout 480` 執行 `ruff check app tests` 與 `pytest -q` → **ruff 通過（`rc=0`）、685 passed, 1 warning（248.30s，`rc=0`）**；跑完已 DROP 暫存庫。
5. **獨立 360 px 真實後端＋真實前端＋真實 worker＋真實 `/login` 走查**：
   - 腳本：`rv_bl13b_e2e.py`（隔離暫存庫 `statscenter_rv_bl13b_e2e_20261219184121_71107`、無 `.env` 工作目錄、`STORAGE_BACKEND=local`、`LIFE_ENABLED=true`、`LIFE_PILOT_LEAGUE_IDS=1`、360×800 Chromium）：**28/28 項全過（`rc=0`）**，涵蓋：
     - 試辦預設：球員經 `/login` 進入 `/life/challenge` 看到「目前只顯示個人目標」與「這不是故障」說明 → 選目標 → 比賽定稿＋`worker --once` → 維持 `personal_goal_only`、無挑戰章；首安章出現在 G0 賽後卡與收藏室；經 UI 置頂 G0。
     - 管理員經真實 `/admin/life` UI（360 px 無水平捲動）開啟 `reliable_start_time`、`reliable_doubleheader_order`、`batting_bb_separate` 並建立規則第 2 版。
     - 挑戰自動判定三種結果：G2 達成（`敲出安打` → 賽後卡顯示「挑戰達成」＋`challenge_hit` 章＋「規則第 2 版」，挑戰頁顯示 `最近結果`）、G3 未達成（`選到保送` 且明確 `bb=0, hp=1` → 賽後卡顯示「這場未達成，不影響任何屬性」與「再試一次」連結，無失敗／懲罰／扣分字眼）、G4 順延（`拿下三振` 且當場未投球 → G4 無挑戰結果，挑戰頁維持「已選定，等待下一場」）。
     - 改判與驗收 15 實證：將前一天已以 v1 結算的 G0 重開改判（1 安 → 0 安）再定稿＋worker → 「本季首安」移至 G2，G0 保留置頂、顯示「已修訂」與「打擊・安打：1 → 0」、**維持「規則第 1 版」（`ruleset_version=1`）**，收藏室「本季首安」改連向 G2。
     - 隱私與換帳號隔離：以純 SPA 導覽＋`MutationObserver` 實測 A 登出改登 B（無角狀態與雙 active 狀態皆測），**0 次閃現** A 的挑戰、徽章或對手資訊；B 經 `/life` 正常進 `/life/create`（抽樣驗證 BL07）；同聯盟他隊的 B 開啟 A 的 `/life/games/{g0_id}` 顯示「找不到這張賽後卡。」；B 以 API 攻擊 A 的 `GET/PUT challenge`、`GET badges`、`GET games/{id}` 皆回 **404** 且帶 `Cache-Control: private, no-store`。
     - 全程所有 360 px 頁面皆確認 `scrollWidth <= innerWidth`（`360 <= 360`）。
   - 結束時已關閉 uvicorn／vite 並 DROP 暫存庫，查本機 Postgres 確認 `statscenter_rv_bl13b_*` 殘留為 0。

### 逐項驗收判定
1. **賽後卡徽章與挑戰**：通過。里程碑章（獎牌圖示）與挑戰章（印章圖示）皆具文字＋圖示，註明「紀念章只是紀錄，不會改變任何屬性」；未達成顯示「這場未達成，不影響任何屬性」與「再試一次」連結，無負面字眼；創角前（不計成長）卡片有章時說明「依本季全部正式比賽計算（包括創角前的比賽）」。
2. **下一個里程碑進度**：通過。首頁與賽後卡顯示還差多少（卡片註明為目前進度）；不可觀測時顯示「本聯盟未記錄」而非 0；全部達成時顯示「本季四個里程碑都已達成。」。
3. **挑戰頁**：通過。顯示目前目標／狀態／選擇與生效時間、五個目標與達成條件及各自可判定性與原因、選擇／改選／略過、七種狀態中文＋圖示；`waiting_game` 有值時明確顯示等待哪一場（同時相容字串與 `{name}` 對手形狀），無值時退回一般說明；優先顯示 `last_result`，缺失時回退 `recent_results` 第一筆已結算項目。
4. **「只顯示個人目標」說明**：通過。完整採用「BL13a — 審查 1」判斷 b 建議文案，清楚告知不是故障；該狀態下賽後卡不顯示「未達成」。
5. **選擇挑戰與鍵生命週期**：通過。`challengeKey.ts` 與 `LifeChallengePage.tsx` 依 `(characterId, target)` 管理 `sessionStorage` 鍵：網路失敗／5xx 保留同鍵並重讀挑戰與 `/me`，成功／4xx 丟棄，換目標換新鍵，登出／換帳號／切聯盟經 `clearLifeData()` 清除；送出期間 `busyRef`＋停用按鈕防連點；處理 409／422／503／離線；成功後同步寫回挑戰與 `/me` 快取；草稿由 `LifeGate` 導向創角，封存角色呈現唯讀。
6. **收藏室**：通過。含本季置頂（可取消置頂）、本季徽章（日期取 `game_date` 非 `awarded_at`、可點進該場）、四個里程碑進度、全部比賽（含「比賽已取消」占位且不列入成果）、BL14 歷季回顧占位。
7. **修訂說明**：通過。列表顯示「已修訂」，已讀且 `revised_at > seen_at` 提示「有新的修訂，打開看看」；單張卡嚴格以 `state` 為準（`pending`/`revising` 不顯示舊修訂），顯示六種原因碼中文、修訂時間、八項前後值與差額、有變化的個人成績差異（兩邊各依自身 `not_recorded` 顯示），作廢卡標「不列入」並呈現移除的負差額。
8. **規則版本**：通過。卡片顯示「規則第 n 版」；「本聯盟未記錄」逐張依該卡 `stats.not_recorded` 判斷。
9. **代碼對照**：通過。所有徽章、目標、狀態、原因碼（含 `season_archived`）、修訂原因（含 `game_reopened`）皆有中性中文與未知代碼降級；`challengeCodes.test.ts` 在 sc-coder2 更新後的 `handoff/bl13a/README.md` 下全數通過（9/9），並同時與後端 `schemas_challenges.py`、`schemas_cards.py` 的 `Literal` 做完全相等斷言，實查任刪一代碼皆會立刻失敗。
10. **規格 §9.2 兩案**：通過。`LifeBadges.test.tsx` 完整覆蓋第 24→25 場 20 安章移動且保留置頂，以及保送挑戰缺欄順延、後續明確 0 保送顯示未達成且不扣屬性。
11. **私人資料與快取**：通過。`lifeChallengeKey`、`lifeBadgesKey` 皆掛在 `["life"]` 底下並隨 `clearLifeData` 清除；`/api/v1/life/` 不進 `sw.js` 快取且回 `Cache-Control: private, no-store`；真實瀏覽器純 SPA 換帳號實測 0 閃現、他人卡片網址回找不到。
12. **360 px、無障礙、範圍與抽樣回歸**：通過。360 px 全流程無水平捲動；鍵盤 Tab／方向鍵與焦點外框可見（已查 `360-D-keyboard-focus.png` 與 CSS）；無新增動畫與套件；獨立走查同步驗證 BL07 創角入口與 BL15 `/admin/life` 皆正常。
13. **靜態與全套檢查**：通過（前端 tsc/eslint/307 vitest/build、後端 ruff/685 pytest 全過）。
14. **整合走查**：通過。檢視 `handoff/bl13b/run_e2e.sh` 與 `evidence/`（51 項檢查與 21 張截圖）確認安全隔離且與程式一致，並完成獨立 360 px 全端重走 28/28。
15. **走查中 G1 改判後由第 1 版改用第 2 版之原因判斷**：
    - **判定：不是後端臭蟲，純屬 sc-coder 走查腳本的合成日期安排。**
    - **證據**：`handoff/bl13b/e2e.py:413` 將 G1 的 `game_date` 設在 **`today + 1 天`**（明天，無 `start_time`），隨後步驟 B1 在 **`today`** 建立規則第 2 版（`effective_at = today`）。依 `backend/app/life/rulesets.py` 與設計 §9.1，無開賽時間的場次以聯盟時區 `game_date 00:00` 歸屬版本，因 `v2.effective_at（今天）<= G1 00:00（明天）`，重播時套用第 2 版完全符合規則。
    - **正常時序實證**：本輪獨立走查將 G0 放在**昨天**（先以 v1 結算），今天建立 v2 後再重開改判 G0（1 安 → 0 安）並跑 worker，確認 G0 **維持 `ruleset_version = 1`（畫面顯示「規則第 1 版」）**，既有已開賽場次不會因日後建新版而改版。

### 必修項目
無。

### 細節（不阻擋）
1. **收藏室 360 px 里程碑連結換行**（`frontend/src/pages/life/ChallengeParts.tsx` / `360-C1-collection.png`）：360 px 下「四個里程碑」已達成列的右側連結「看那場賽後卡」會斷成「看那場賽後 / 卡」。建議加上 `shrink-0 whitespace-nowrap`。
2. **聯盟開啟自動判定後，既有 `personal_goal_only` 目標的過渡提示**（`frontend/src/pages/life/LifeChallengePage.tsx`）：若玩家先在試辦預設選了某目標，之後管理員開啟時間開關並建 v2，因目前目標的送出按鈕停用，在下一場比賽結算前畫面上仍顯示「只顯示個人目標」，玩家無法原地重送同目標刷新標籤（不影響實際判定，下一場 v2 比賽仍會自動判定）。建議在 `personal_goal_only === false` 但 `current.status === "personal_goal_only"` 時補一句過渡說明。
3. **收藏室「本季置頂」與「成長歷程」並列呈現**：剛進入收藏室時同一張置頂卡會先出現在「本季置頂」、下方「成長歷程」又再出現一次（且列表上還有「只看置頂」勾選）。屬可接受的元件復用，未來卡片變多時可視需求精簡。

### 獨立判斷

**a. sc-coder 的呈現與元件選擇是否合理**
- 合理且克制：目標選擇採原生 radio 群組＋明確「選這個目標／改選這個目標」送出按鈕（兼顧防誤觸與鍵盤方向鍵操作）、同目標不重複送出、僅在已有進行中目標時顯示「略過這次挑戰」、收藏室復用 `GrowthList` 維持作廢占位與分頁一致，整體與 BL07／BL11b 風格統一。僅細節 2 的狀態過渡情境可補強。

**b. 第一次接觸的新玩家能否看懂整個畫面＋最值得改進的前三點**
- 整體可讀性高：試辦預設的「這不是故障」說明、每個目標的條件與適用紀錄、未達成的中性表述、以及修訂區的「上一版 → 目前」逐欄對照，對新玩家都很友善。
- 最值得改進的前三點：
  1. **挑戰頁副標去除「扣分」字眼**（`LifeChallengePage.tsx`）：「沒達成也不扣分」雖屬否定安撫語氣，但首次出現「扣分」反而容易讓新玩家誤以為系統有分數懲罰機制；改為「沒達成也不影響任何屬性」會與賽後卡一致。
  2. **試辦切換到自動判定時的既有選擇提示**（同細節 2）：避免聯盟開啟開關後，玩家看到自己先前選的目標仍標示「只顯示個人目標」而誤以為需要取消重選。
  3. **360 px 賽後卡「本聯盟未記錄」欄位的版面密度**（及細節 1 的連結斷行）：試辦預設下個人打擊區塊有十餘格顯示「本聯盟未記錄」，在 360 px 手機上佔掉將近一整屏，把八項變化與徽章推得較下方；日後可考慮將「本聯盟未記錄」的項目摺疊或集中列於有效數據之後。

**c. 對 BL14（封季、歷史角色、年度球探報告）的銜接度與前端需調整之處**
1. **目前頁面綁死「目前賽季單一角色」**：`LifeGate`、`LifeHomePage`、`LifeChallengePage`、`LifeCollectionPage` 皆由 `/life/me` 的單一 `character` 驅動；BL14 加入歷季切換與歷史角色檢視時，需將 `CollectionView`、`GrowthList`、`BadgesSection`、`LifeCardPage` 支援由路由參數或賽季選擇器傳入指定歷史 `characterId`。
2. **封存角色的寫入邊界**：`LifeChallengePage` 已完整支援 `character.status === "archived"` 唯讀與 `season_archived` 原因碼；但 `LifeCollectionPage` 的「取消置頂」與 `LifeCardPage` 的「置頂」目前尚未針對 `archived` 停用（僅看 `!online`）。BL14 需決定封季後是否凍結收藏置頂，若凍結則需對 `archived` 停用並提示。
3. **預留擴充點良好**：`LifeCollectionPage` 已留「歷季回顧」區塊占位，`api/life.ts` 的選填欄位設計與 `challengeCodes.ts` 的未知代碼降級，皆能平滑承接 BL14 新增欄位與年度報告入口。

### 未驗證事項
- 未以真實螢幕閱讀器（VoiceOver／NVDA）實測朗讀順序。
- `waiting_game` 顯示「正在等待某場定稿」於 Vitest 單元測試與 BL13a 審查 1 補充的後端實測皆已驗證，本輪獨立 E2E 未另建未定稿阻擋場重演。
- 未連正式環境或 Supabase，未讀 `backend/.env`。

### 回退方法
純前端改動，無 migration 與套件變更：還原上述 BL13b 修改的 11 個前端檔案、刪除新增的 10 個前端檔案與 `handoff/bl13b/` 即可完整回退，不影響既有功能與資料庫。

## BL14a — 審查 1

**結果：PASS（程式），必修 2 項（都是 `handoff/bl14a/README.md` 的文件問題，修完不需重審程式）**

發現：嚴重 0、重要 2（文件）、細節 12

**程式部分正確**：
- 封季檢查與封季、並發、封季後修訂、新季隔離、年度報告、模板比對（§15.2）、S01、權限與 migration 0022，我自己寫實驗並另外計算預期值，結果都一致。
- 「BL13a — 審查 1 補充」細節 1、2 都已修好。

**README 的問題**：回應結構多處與程式不符，定位說明文字也與規格 §5.4 第 5 點不同。BL14b 正依這份 README 開發，必須先修。

### 範圍與檔案
- **基準**：工作樹仍以 7bb3487 為基準，BL12 到 BL15 都未提交，我只看 BL14a 的部分。
- **新增**：
  - `seasons.py`、`summaries.py`、`schemas_summaries.py`、`template_match.py`。
  - migration 0022。
  - `test_life_bl14.py`（5 項）、`test_life_bl14_migration.py`（2 項）。
  - `handoff/bl14a/README.md`。
- **修改**：`access.py`（`check_can_create` 加上封季檢查、共享鎖輔助函式）、`api.py`（創角時取共享鎖並再檢查一次）、`admin.py`（兩個端點）、`settlement.py`、`challenge_engine.py`、`challenges.py`、`models.py`。
- **沒有看**：`frontend/`（BL14b）。
- **既有測試的修改**：
  - `test_life_core.py`：只在路由白名單加了 4 條 BL14a 路由。
  - `test_life_settlement.py`：只在清理清單加了兩張表。
  - `test_life_admin.py`（約多 0.6 KB）：
    - 清理清單加了兩張表。
    - 寫入路由清單加了封季端點。
    - 「admin 讀不到玩家資料」的路徑加了 summary。
    - 這些都讓檢查更嚴，沒有放寬權限或私人資料的檢查。
  - `test_life_bl13.py`：清理清單加了兩張表。
  - 這兩個檔案未納入 git，無法逐行比對修改前的版本；我是逐段閱讀判斷的。

### 實跑指令與結果
- **隔離執行**：
  - 每次新建名稱唯一的 `statscenter_rv_bl14a_<UTC>_<8hex>`，在沒有 `.env` 的目錄執行。
  - pytest 一律用 `timeout -s KILL` 設總時限，沒有卡住；跑完殘留 0。
  - 沒有碰任何既有資料庫，也沒有碰 sc-coder 的伺服器與暫存庫。
- **ruff**：通過。
- **後端全套**：**693 passed、0 failed**，254 秒。
- **我的實驗**（`/private/tmp/claude-501/s/169030549867/scratchpad/bl14a/`）：
  - `rv_tm.py`：我自己依 §15.2 寫的比對程式，不引用 `template_match`。
  - `rv14.py`：用核心表另外算的整季成績，以及「清空衍生表後全季重跑」。
  - `test_rv14_t.py`、`test_rv14_t2.py`、`test_rv14_a.py`、`test_rv14_b.py`、`test_rv14_c.py`、`test_rv14_d.py`、`test_rv14_m.py`、`test_rv14_p.py`。
  - 另在 BL14a 的程式上重跑我在 BL12、BL13a 的 14 項實驗，全部通過。
- **golden 圖片**：`fixtures/golden/01_standard_7inning_game/scoreboard.png` 與 `06_walkoff_game/scoreboard.png` 在 19:08:43、19:08:45 被改寫。時間落在我的全套測試期間（19:08:11 開始），與 BL12 時相同，應是全套測試的副作用。依指示沒有還原。
- **環境**：`git diff --cached` 仍是空的；後端 life 程式與測試的修改時間在審查期間沒有變動。

### 驗收條件逐項

**1. BL13a 補充細節：已修好**（B3，加上重跑 S1、S2）
- **轉隊**：
  - 情境：同一天 11:00 為舊隊出賽，之後轉隊；新隊 15:00 對舊隊的比賽還在進行，18:00 新隊比賽已定稿。
  - 結算寫入的 `waiting_game_id` 是 15:00 那場，`waiting_opponent_team_id` 是舊隊。API 回 `{15:00 那場, 舊隊名}`。
  - 舊隊 13:00 那場與本人無關的 `scheduled` 比賽，不再被選到。
  - 15:00 那場定稿後，結果為 `achieved`@18:00，兩個等待欄位清空。
  - 重跑 BL13a 的 S2，現在也指向正確的新隊比賽。
- **雜湊與重跑**：新增的欄位納入雜湊後，增量結果仍等於全季重跑（比對時也包含兩個等待欄位）；再跑兩次 reconcile 不會重寫。
- **`last_result`**：最近 21 筆都是 `superseded` 時，`recent_results` 20 筆都是 superseded，`last_result` 仍正確回更早那筆 `achieved`。
- **`revision` 改為 `none_as_null`**：之後新寫入的列都是 SQL NULL，現有行為不變。但 BL13a 時期的程式寫過 JSON `null`，這種資料會讓 0021 降版失敗（細節 4）。

**2. Migration 0022**（M1、M2）
- **只動 life 表**：新增 3 張表，並在 `life_challenge_results` 加兩個可空的外鍵欄位。
  - 外鍵指向 `games`、`teams`、`leagues`、`seasons`、`users`、`life_characters`、`life_batches`（ON DELETE SET NULL）。
  - 3 張新表都開啟 RLS、沒有 policy。
  - `life_ref_players` 沒有 `league_id`、0 列。
- **套用與 ORM**：0017 → head 一次套用；life 表與 ORM 0 差異（其餘差異都是既有的核心表項目）。
- **往返**：upgrade → downgrade → upgrade，schema 完全相同。
- **有資料的往返**：在有 0021 資料的庫上升級，再帶封季、報告、參照池資料降版並重新升級：
  - 卡片的 `revision`、`detail`、`result_hash` 逐字相同。
  - 3 張表的資料遺失，與文件說明相符。
- **沒有真實姓名**：migration 與程式沒有任何真實球員姓名；測試用的是「合成範本」「合成管理員」。

**3. 封季檢查與封季**（A1）
- **三種擋住情況**：各自單獨製造，都回 409 `season_close_blocked`，帶 no-store，並附最新的檢查結果。
  - 重開中的比賽 → `reopened_games`。
  - 有待辦或執行中的結算工作 → `open_jobs`（另觸發 `unsettled_final_games`）。
  - 角色版本落後 → `lagging_characters`。
  - 另外，已定稿但尚未掃描 → `unsettled_final_games`。
- **四種例外都要逐項確認**：
  - 例外：未完成比賽、失敗工作、待核實工作、草稿。
  - 少一項、數量不對、例外清單為空 → 409 `close_check_stale`。
  - 同一項重複送出：以集合比對，視為一致，可封季。
- **輸入驗證**：
  - 回 422：空白原因、缺 `Idempotency-Key`、201 字元的鍵、不存在的代碼、`count=0`、多帶欄位。
  - 129 字元的鍵可以使用（上限是 200，README 寫 128）。
- **冪等**：
  - 4 條連線同時封季：只有 1 個 200，其餘 409 `season_already_closed`。
  - 用勝出的鍵重送 → 200，回同一個 `closure_id`。
  - 封季紀錄、稽核、reconcile 工作都只有 1 筆。
- **稽核**：只含 `closed`、`season_id`、計數與例外清單，沒有姓名或數值。
- **權限**：
  - 本聯盟 admin 可以用。
  - 回與 BL06 逐位元組相同的 404：power（記錄員）、玩家、其他聯盟 admin、其他聯盟的賽季、不存在的 id、格式錯誤的 id（`abc`、`-1`、`0`）。
  - super_admin 403、未登入 401，都帶 no-store。
  - 聯盟開關關閉時仍可用（200）；試辦名單或總開關關閉時 404，與其他 BL15 管理端點一致。
- **不含私人內容**：close-check 與 close 的回應只有 id、計數、時間。

**4. 並發**（C1–C4）
- **重開與封季同時進行**：
  - 重開先提交 → 封季回 409 `season_close_blocked`，比賽是 reopened，沒有封季。
  - 重開 rollback → 封季成功。
- **封季交易未提交時**（我手動持有封季交易），同時送出重開、定稿、創角、選挑戰：
  - 四者都被擋住。
  - 封季提交後：重開在 1.5 秒後完成（屬於封季後的修訂）；定稿完成；創角 409 `season_closed`；選挑戰 409 `character_archived`。
  - 該季角色全部是 archived；之後的工作正常處理。
- **創角交易未提交時封季**：該交易持有共享鎖，並已插入草稿。草稿在封季等鎖期間提交，封季回 409 `close_check_stale`，例外清單出現 `draft_characters: 1`。
- **工作已被領取（running）時封季** → 409 `open_jobs`。
- **10 秒混合壓力測試**：
  - 同時執行：2 個 worker、每 50 毫秒切換一次重開／定稿、選挑戰與創角、每 0.1 秒嘗試封季。
  - 共 179 次切換、1336 次 worker 執行。
  - **0 錯誤、0 死結**；封季成功 1 次，之後全部 409；封季後新建的角色 0 個。
- **鎖順序**（讀程式碼）：
  - 封季：封季鎖（advisory，獨占）→ 比賽 FOR SHARE → 角色 FOR UPDATE（升冪）。
  - 結算：只在提交前鎖角色（升冪），之後取報告鎖。
  - 創角：封季鎖（共享）→ 該球員的鎖 → 角色。
  - BL15 建立版本：只取版本鎖。
  - 沒有形成環。

**5. 封季後**（A1、A2）
- **角色**：該季 3 個角色都是 archived，包括草稿（`activated_at` 仍為 null）。
- **不可再創角**：`/me` 的 `can_create` 為 false；`POST /characters` 回 409 `season_closed`。
- **仍可讀**：state、games、單張卡、badges、challenge 都 200；置頂可改（200）。
- **挑戰**：PUT challenge 回 409 `character_archived`；該季未結算的選擇由推導產生 `archived` / `season_archived`。
- **報告**：
  - 草稿的 summary 回 409 `character_not_confirmed`。
  - worker 還沒產生報告時回 202，帶 `Retry-After: 5`。
- **新一季**：同一球員可以正常創角，與舊季無關。

**6. 封季後修訂**（A2）

舊季改判、作廢、讓進行中的比賽定稿、補登，每一步都比對：

| 項目 | 結果 |
|---|---|
| 舊季角色的屬性 | 與 BL12 時我自己的屬性預期值逐欄一致 |
| 報告版本 | v1 `season_closed` → v2、v3 `game_revised` → v4 `reconcile` → v5 `game_revised`，舊版本全部保留，`generated_at` 依序遞增 |
| 新季角色 | 卡片、狀態、徽章、挑戰結果、版本的指紋**每一步都不變** |
| v5 的安打合計 | 11，與核心表另算的值相同 |

- **全季重跑**：清空 8 張衍生表後全季重跑，衍生資料與增量結果相同。封季紀錄與報告的舊版本都保留，但會多出一個新版本（細節 3）。
- **觀察（記錄，不判為問題）**：封季時處於「等待前場」的選擇會被推導為 archived。封季後那場被擋住的比賽若定稿，這筆選擇會改判為 `achieved`。
  - 這符合「不凍結」與推導的規則。
  - 但設計說的「季末封存」並非最終狀態，BL14b 的文案要能處理。

**7. 年度報告**（A1、A2、D1、P1）
- **由結算程序產生**：網頁請求只讀，不計算。
- **版本**：
  - 再跑兩次 reconcile 不產生新版本。
  - 兩個 session 同時產生，只多出 1 個版本，沒有錯誤。
  - 但比賽只遞增版本號、內容沒有變時，仍會多一個版本（細節 2）。
- **內容與核心表另算的值比對**（6 場打者，與 6 場打者兼 3 場投手）：
  - 初始、季末、高點、差值都相同。
  - 打擊 `pa`、`ab`、`h`、`so`、`bb_hp`、`sh`、`sf`，與投球 `outs`、`so`，都與核心表加總相同。
  - 出賽數相同。
  - 開關沒開的欄位一律是 null，`not_recorded` 18 項。
  - `mvp_observable=false`。
  - 打 18 打席、投 27 個出局的角色，兩邊都是 `insufficient_sample`，並附原創風格代碼，沒有任何分數。
- **待結算工作的時序**：
  - 有待辦工作時無法封季，所以不會產生過早的報告。
  - 已定稿比賽的失敗工作，同時也會觸發 `unsettled_final_games` 而無法封季。
  - 封季後的 reconcile 是整季重算，v1 的安打合計與核心表相同。

**8. 模板比對**（T1–T3：我自己的程式 `rv_tm.py` 對照 `template_match`）
- **百分位**：
  - `[1,2,2,3]` 得 `[0, 0.5, 0.5, 1]`。
  - 10 個樣本含同值時，用平均名次。
  - 9 個樣本時全部為 None。
- **門檻**：

  | 項目 | 結果 |
  |---|---|
  | 打者 19 打席 | `insufficient_sample` |
  | 打者 20 打席 | 可比對 |
  | 投手 29 個出局 | `insufficient_sample` |
  | 投手 30 個出局 | 可比對 |
  | 同季樣本 9 名 | 不比對 |
  | 只有 2 個共同維度 | 不比對 |
  | 參照池 9 名 | 不比對 |

- **成長占比**：負成長按 0；零成長時只用成績百分位。
- **同分排序**：10 名統計完全相同的參照球員，守位重疊的優先，否則取識別碼最小的。
- **零向量**：不比對，退回原創風格或只顯示球季事實；只加一點成長時判為 `unique`。
- **擴池**：前 5% 的球員才會比到擴充池；一般球員忽略擴充池。
- **隨機比對**：400 組（打者、投手各半），結果、參照球員、相似度與我的程式 **0 不一致**；把輸入順序打亂，結果完全相同（可重現）。
- **保存**：`algorithm_version`、`ref_source`、`ref_data_season`、`sample_size` 都有保存。
- **不洩漏其他玩家**：回應只有 `cohort_size`、相似度與兩個最接近的維度，沒有任何百分位或其他角色的值。本人的百分位不輸出，所以無法從回應反推別人的成績。
- **不公開強弱排名**：只有相似度與最接近的兩個維度，沒有任何排序清單。

**9. S01 與合規**（B1：12 名合成參照球員，12 個角色全部命中）
- **讀取當下判斷姓名**：下架、過期、`allowed_uses` 不含 `personal_view`、停用、整列刪除，這五種情況下讀取當下都：
  - 隱藏姓名（`name_visible=false`）。
  - `outcome` 降級為 `original_style`。
  - 隱藏相似度與最接近的維度。
  - 保留風格代碼。
  - 恢復授權後，姓名立刻再顯示。
- **重產**：下架後重產，新版本換成另一名參照球員。
- **定位說明代碼**：一律附上。
- **沒有圖像、沒有能力宣稱**：沒有任何圖像欄位，也沒有能力等級的宣稱。
- **沒有寫入參照池的途徑**：app 中沒有任何寫入 `life_ref_players` 的程式或端點。
- **無授權或參照池為空時**：照樣產生個人報告與原創風格描述。

**10. 玩家端點**
- **`GET /characters`**：本人可讀，6 次查詢，不隨季數增加。
- **summary**：其他玩家或 admin 讀 → 與 BL06 逐位元組相同的 404；8–9 次查詢（含認證），固定。
- **共同**：三層開關、no-store；回應沒有 `ref_player_id`、`batch_id`、`roll_log` 等內部欄位，也沒有其他玩家的資料。

**11. 效能**（P1，查詢次數含認證）

| 情境 | 封季檢查 | 封季 | 封季後的 reconcile（含報告） | 封季後改判 1 場 |
|---|---|---|---|---|
| 30 角色 × 20 場，無參照池 | 8 次、62 毫秒 | 19 次、10 毫秒 | 118 次、169 毫秒 | 133 次 |
| 30 角色 × 20 場，12 名參照球員 | 8 次 | 19 次 | 120 次、187 毫秒 | 135 次 |
| 300 角色 × 3 場 | 8 次、64 毫秒 | 19 次、**11 毫秒** | **950 次**、247 毫秒 | 353 次 |

- 封季本身很短，不會長時間持鎖擋住定稿。
- 產生報告時不讀 `life_events`。
- 但每個角色要做 3 次查詢（鎖、讀最新版、寫入），所以查詢次數隨角色數線性增加（細節 6）。
- 未封季時，30 × 20 的單筆工作是 36、38 次查詢（BL13a 時為 35、37）。

**12. 既有行為**：重跑 BL12、BL13a 的 14 項實驗，結果全部相同，包括：
- 上限、648 種判定組合、規格案例、挑戰的九條規則。
- 並發、授權攻擊、冪等、503。
- 查詢次數（各多 0–1 次）。

**13. README 與程式一致**：見重要 1、2 與細節 12。

### 重要（必修，文件）
1. **README §2 的回應結構與程式不符**。BL14b 若照 README 實作，會讀不到資料。

   | 端點 | README 寫的 | 程式實際 |
   |---|---|---|
   | close-check | `confirmed_character_count` | `character_counts: {active, draft, archived}`，每項另有 `ids`（最多 50 筆） |
   | close | 有 `reason`、`reconcile_job_id` | 沒有這兩個欄位 |
   | `GET /characters` | `summary_updated_at` | `summary_generated_at`，另有 `is_current_season`、`is_confirmed` |
   | summary 頂層 | `origin_code`、`lineage_code`、`season_closed_at` | 這三個欄位都沒有；另有 `algorithm_version`、`sample_size`、`retry_after_seconds` |
   | `attributes` | `peak`、`delta` | `season_peaks`、`deltas` |
   | 成長曲線 | `growth_curve` | `curve`，每點另有 `data_version` |
   | `highlights` | `milestones`；`top_growth_games[].top_attribute` | `milestone_badges`；`top_attr` 與 `top_attr_delta` |
   | `reality_stats` | `games_unknown` | `games_settled`、`pitching_appearances` |
   | 投球 | `appearances` | 改在 `reality_stats.pitching_appearances`；投球另有 `hr`、`r`、`er` |
   | 打擊 | 沒有 `cs` | 另有 `cs` |
   | `style.tracks[]` | `sample_size` | `sample_actual`、`sample_unit`；另有 `ref_source`、`ref_data_season`、`similarity` |
   | 202 回應 | — | 是完整的 `SeasonSummaryOut`（其餘欄位為 null），不是 README 的精簡物件 |

   **建議**：README 改成以 `schemas_summaries.py`、`schemas_admin.py` 為準，並通知 sc-coder（BL14b）。
2. **定位說明文字與規格不符**。
   - README §3.4 給的中文是「模板比對是球風類型的趣味對照……不是與職業選手的實力評比」。
   - 規格 §5.4 第 5 點是必須遵守的合規文字：「模板為系統依公開統計資料所做的風格比對，非該球員本人參與或授權，與其所屬球團無關。」
   - README 的版本漏了「非本人參與或授權」「與球團無關」兩個要點。
   - 前端依代碼對照文字，所以必須改成規格原文。

### 細節（不阻擋）
1. **已定稿改作廢、但還沒掃描時，封季檢查看不出來**（`can_close=true`）。
   - `unsettled_final_games` 只檢查狀態為 `final` 的比賽，作廢或取消的比賽不比對來源。
   - 封季後的 reconcile 會整季重算，報告仍正確，但「不靜默封季」在這一刻不成立。
   - **建議**：對 `void`、`cancelled` 也比對 `life_game_sources`。
2. **只遞增比賽版本、內容沒變，也會產生新報告版本**。
   - 原因：報告內容的 `curve[].data_version` 納入雜湊。D1 實測兩版唯一的差異就是 `curve[0].data_version`。
   - 玩家會看到「本報告因賽後紀錄修訂已更新」，但其實內容沒變。
   - **建議**：把 `data_version` 排除在雜湊之外。
3. **清空衍生表後全季重跑，會多一個報告版本**。
   - 原因：徽章重建後 `awarded_at` 改變，而報告內容包含 `awarded_at`；觸發原因還被標成 `game_revised`。
   - BL16 的復原演練會遇到這個問題。
4. **BL13a 時期寫入的 `revision` JSON `null`，會讓 0021 降版失敗**（`cannot delete from scalar`，M2 實測）。
   - `none_as_null` 只避免了新的 JSON `null` 資料。
   - **建議**：0022 升級時把 `revision = 'null'::jsonb` 改為 SQL NULL；或在 0021 降版時加上 `jsonb_typeof(revision) = 'object'` 的條件。
5. **0022 回退後，封存角色沒有對應的封季紀錄**。
   - 結果：
     - summary 回 409 `season_not_closed`。
     - 該球員不能在同一季再創角（409 `character_locked`）。
     - 封季檢查顯示 `can_close=true`。
   - 必須重新封季才會再產生報告。
   - 0022 的說明寫「最新一版可由重播再產」，但不重新封季做不到。
6. **報告逐角色寫入**：每個角色 3 次查詢，300 個角色時 950 次；目前只要 247 毫秒。
   - 另外，參照池有資料時，每筆封季後的工作都會載入全季所有同儕的卡片。
   - BL16 壓測需要涵蓋這兩點（見獨立判斷 c）。
7. **`template_refreshed` 這個觸發原因從未被寫入**：參照池變動不會觸發重產，只靠讀取當下的隱藏。README 列了這個代碼，但程式不會產生。
8. **參照球員的百分位把不同資料季混在一起算**。規格寫的是「各自同季同角色樣本」；參照池有多個資料季時，結果會不同。
9. **「獨特型」幾乎不會出現**。
   - 原因：百分位向量都是非負數，餘弦相似度偏高。
   - 數據：隨機 400 名資料完整的打者，相似度中位數 0.966、第 10 百分位 0.909，低於 0.80 的只有 2 名；B1 中 12 個角色全部命中。
   - 這是規格公式本身的特性，不是實作錯誤，但產品端應該知道。
10. **試辦預設開關下無法比對**。
    - 打者只有 `contact_proxy` 一個維度；投手的四個維度中只有 `outs_per_app` 不需 `pitching_bf_control`，其餘三個在預設下都是缺值。
    - 低於 3 個共同維度，所以即使匯入參照池，試辦聯盟也一律是原創風格。
    - 打者至少要開 `batting_extra_base`、`batting_bb_separate`、`batting_steals` 其中兩項；投手要開 `pitching_bf_control`。
11. **觀察**：封季時處於等待中的選擇，可能在封季後改判為 `achieved`（見 6）。
12. **README 其他不一致**：

    | 項目 | README | 程式 |
    |---|---|---|
    | 缺少或不合法的 `Idempotency-Key` | 400 | 422 |
    | 鍵的長度上限 | 128 | 200 |
    | `GET /characters` 未綁定 | 404 | 200 `{"items": []}` |
    | 查詢次數 | summary 5 次 | 我量到 8–9 次，含認證 |

### 獨立判斷

**a. 給 BL14b 前端**

先依「重要 1」修正型別。以下是缺的或要注意的欄位：
1. **封季頁**：例外只有 `ids`，沒有比賽日期與對手。管理員無法知道是哪幾場未完成，必須另外查詢。
   - 建議 close-check 的 `unfinished_games` 附上 `{game_id, game_date, home, away, status}`。這些是公開賽程，不是私人資料。
   - 草稿只要計數即可，不要附姓名。
2. **封季結果**：沒有 `reason`。若畫面要顯示「已於某日封季：原因」，需要另一個讀取端點，或在 close-check 的 `already_closed` 時一併回傳。
3. **歷代角色頁**：欄位足夠。但 `is_current_season` 在封季後仍可能是 true（核心賽季還沒切換），前端應以 `season_closed` 判斷。
4. **報告頁**：
   - 沒有對手名稱：曲線與重要場次都只有 `game_id`、`game_date`。若要顯示「對 ○○ 那場」，要另外讀卡片，或由後端附上。
   - 沒有版本歷史清單，只有最新版、`version` 與 `generated_at`，符合設計 §12.3「最新一版＋於某日更新＋版本數」。
   - `outcome` 有 5 種值，文案都要準備；`insufficient_sample` 也要顯示原創風格描述。
   - 定位說明必須用規格原文。

**b. 上線與第一次封季前，Kris 必須知道的事**
1. **0022 回退會永久遺失**：
   - `life_season_closures`（封季時間、操作者、原因、例外清單）。
   - 報告的所有歷史版本。
   - `life_ref_players`。
   - 回退後該季角色仍是 archived，且沒有封季紀錄（細節 5）。回退前必須備份這三張表；之後重新封季才能再產生報告。
2. **封季不可取消**。封季後修訂會讓報告持續產生新版本；只改版本號、內容沒變也會產生（細節 2），玩家可能看到很多次「已更新」。
3. **第一次封季前**：
   - 確認 worker 有在跑。
   - 處理過去日期、仍為 `scheduled` 的比賽：作廢或接受為例外。
   - 作廢的比賽，要等掃描過一輪再封季（細節 1）。
4. **試辦期一律是原創風格**：參照池是空的，而且預設開關下本來就無法比對（細節 10）。上線時請確認前端的定位說明使用規格原文（重要 2）。
5. **環境**：在跑過 BL13a 程式的環境執行 0021 降版前，先執行 `UPDATE life_game_results SET revision = NULL WHERE revision = 'null'::jsonb`（細節 4）。

**c. 給 BL16（歷史試算、壓測、復原演練）**

壓測應涵蓋：
1. **大量角色封季**：例如 300–1000 個角色，量測封季後 reconcile 的查詢次數與交易時間（目前線性：300 個角色 950 次）。
2. **有參照池時的封季後修訂**：每筆工作都會載入同季同儕的卡片；用 300 個角色 × 40 場量測。
3. **並發**：封季與定稿、重開、創角同時發生，且 worker 長時間執行（我的 10 秒壓力測試沒有死結，可以延長到數分鐘）。
4. **新舊季並存**：新季比賽結算與舊季修訂同時進行，確認舊季修訂不影響新季。

復原演練應涵蓋：
5. **清空衍生表後全季重跑**：確認報告不會產生多餘的版本（細節 3）。
6. **0022 回退與還原**：備份 → 降版 → 升級 → 匯回封季紀錄 → 確認報告與角色一致。另外加上 0021 降版遇到 JSON `null` 的情況（細節 4）。

### 沒有驗證的部分
- 沒有在 Render 或 Supabase 上量測。
- `test_life_admin.py` 與 `test_life_bl13.py` 未納入 git，無法逐行比對修改前的版本，我是逐段閱讀判斷的。
- 多個資料季的參照池只讀了程式碼（細節 8），沒有實跑。
- 沒有連正式環境，也沒有讀 `backend/.env`。

### 回退方法
`alembic downgrade 20261219_0021`（**先備份**上述三張表），再還原 BL14a 的程式檔。回退後要注意細節 5：該季角色仍是 archived，但沒有封季紀錄。

## BL14a — 審查 1 補充

**結果：PASS。必修 0 項。**
- 「BL14a — 審查 1」的兩項必修與細節 1、2、3、4、5、7、8、12 都已修好。原本發現問題的實驗我都重跑了，結果符合預期。
- README §2 的欄位、型別與實際回應逐欄一致；既有欄位只有新增，沒有改名或改型別。
- 新增欄位沒有洩漏私人資料。
- 另外判斷的「續航（STA）依據」問題確實存在，我判定為細節，建議見下文。

### 實跑指令與結果
- **ruff check**：通過。
- **後端全套**：**700 passed、0 failed**，263 秒。
- **我的實驗**：重跑的與新寫的都在 `/private/tmp/claude-501/s/169030549867/scratchpad/bl14a/`。
  - `test_rv14_d.py`、`test_rv14_a.py`、`test_rv14_m.py`、`test_rv14_b.py`、`test_rv14_c.py`、`test_rv14_p.py`：重跑原本的實驗。
  - `test_rv14_t.py`、`test_rv14_t2.py`：改成依資料季分組後重跑。
  - `test_rv14_t3.py`：新寫，涵蓋多資料季與 STA 依據。
  - `test_rv14_e.py`：新寫，涵蓋細節 1 與新增欄位，並把實際回應存成 `live_responses.json`。
  - 全部通過。
- **環境**：
  - 每次都用名稱唯一的 `statscenter_rv_bl14a_*` 暫存庫，pytest 一律設總時限；跑完殘留 0。
  - `git diff --cached` 是空的。
  - 審查期間，後端 life 程式與測試的修改時間沒有變動。
- **golden 圖片**：`fixtures/golden/01_standard_7inning_game/scoreboard.png` 與 `06_walkoff_game/scoreboard.png` 在 19:32 又被改寫，時間落在我跑全套測試期間，與上次相同。依指示沒有還原。

### 確認項目

**(1) 每一項修正都正確**

| 項目 | 重跑結果 |
|---|---|
| 必修 1：README §2 | 見 (2)，逐欄一致 |
| 必修 2：定位說明 | README §3.4 已改為規格 §5.4 第 5 點原文，並標示「必須使用」 |
| 細節 1：作廢或取消的比賽 | 見 (4) |
| 細節 2：只遞增比賽版本 | D1 封季後只遞增 `data_version`，**沒有產生新版本**（原本會多出 v2）。真正的內容變動仍會產生新版本：兩個 session 同時同步，只多 1 版、0 錯誤。 |
| 細節 3：清空衍生表後全季重跑 | A2 清空 8 張衍生表後全季重跑：衍生資料相同，報告版本前後都是 5 版，**沒有多出新版本**，封季紀錄保留。徽章的 `awarded_at` 一律是 null，日期改用 `game_date`。 |
| 細節 4：JSON `null` | 0022 升級時，把 `revision = 'null'::jsonb` 改為 SQL NULL；0021 降版加上 `jsonb_typeof(revision) = 'object'` 的條件。M2 在有 1 筆 JSON `null` 的資料上降版 0022 → 0021 → 0020，**成功**（原本會出現 `cannot delete from scalar`）。 |
| 細節 5：回退說明 | README §6 已改寫。回退後的行為與 M2 實測相同：角色仍是 archived、summary 回 409 `season_not_closed`、創角 409 `character_locked`、需重新封季。 |
| 細節 7：`template_refreshed` | 程式、CHECK、README 都已移除，README §3.3 加註說明參照池變動不會觸發重產 |
| 細節 8：參照球員百分位依資料季分組 | 我自己的比對程式也改成依資料季分組：隨機 400 組，參照球員分屬三個資料季，**0 不一致**。原本的 400 組與所有邊界案例也重跑，0 不一致，可重現。 |
| 細節 12 | README 已更正為：422、上限 200、未綁定回 200 `{"items": []}`、查詢次數 |
| 細節 6、9、10、11 | 已寫入 README §8 已知限制 |

**(2) README §2 與程式及實際回應一致**
- **方法**：把 README §2 的 7 個 JSON 範例展開成「路徑 → 型別」，與實際回應比對：
  - 實際回應：E1 真實封季流程產生的 close-check（封季前與封季後）、close、`GET /characters`、summary 202、summary 200。
  - 也對照 `schemas_admin.py`、`schemas_summaries.py`。
- **結果**：
  - 所有路徑與型別都一致。
  - README 多出的 `mvp_games[]`、`challenge_badges[]` 子欄位，是因為我的資料剛好是空陣列；與 schema 對照一致。
- **既有欄位只有新增，沒有改名或改型別**。審查 1 時程式已有的欄位名稱與型別全部不變。新增的欄位是：
  - close-check 的 `closed_reason`、`unfinished_games`。
  - 報告 `curve`、`top_growth_games`、`mvp_games`、`milestone_badges`、`challenge_badges` 的 `opponent`（字串或 null）。
- **對前端的影響**：
  - **`awarded_at`**：型別仍是 `str | null`，但現在一律是 null。前端若用它顯示「獲得時間」會是空的，必須改用 `game_date`。BL14b 的 `summaryFixtures.ts` 已經改成 null 並以比賽日顯示。
    - 副作用：報告無法顯示「封季後補發」這類時間資訊。但徽章本來就屬於比賽，用比賽日符合設計 §12.3。
  - **`template_refreshed`**：後端從未產生過這個值，所以前端對照表裡這一項只是用不到；移除不會讓任何現有資料無法顯示。
    - 0022 的 CHECK 已排除這個值。0022 尚未上線，不存在舊資料。

**(3) 新增欄位不洩漏**
- **`unfinished_games`**：只有 `game_id`、`game_date`、主客隊名、`status`，全是公開賽程。草稿只出現在計數與 `ids`，沒有姓名。
- **`closed_reason`**：只在管理端 close-check 出現。E1 把管理員輸入的原因字串，拿去比對玩家的 `/me`、`/characters`、summary、state 回應，**0 處出現**。
- **`opponent`**：
  - 只取自本人卡片 `stat_snapshot.opponent_team_id`，並只在 `appearance_status == "appeared"` 時填入（讀程式碼）；轉隊後各場也以當場快照為準。
  - 實測：
    - 甲（主隊）各場的 `opponent` 都是對手藍隊。
    - 乙沒有出賽的那場，不出現在乙的曲線上。
    - 報告中沒有 `opponent_team_id`，也沒有其他內部欄位。
  - 「有卡片但未出賽、opponent 為 null」這個情況我沒有實跑（試辦開關下不會產生這類卡片），只讀了程式碼。

**(4) 細節 1 的新檢查不誤擋、不漏擋**（E1）

| 情境 | 結果 |
|---|---|
| 從未被追蹤的作廢比賽 | 不擋 |
| 從未被追蹤的 scheduled 改為 cancelled | 不擋，也從例外中消失 |
| 已追蹤的 final 改為 void、尚未掃描 | **擋**（`unsettled_final_games`） |
| 掃描並結算後 | 不擋 |
| 已作廢的比賽再被修改（`data_version` +1）、尚未掃描 | **擋**；掃描會建立 `game_changed` 工作，結算後不擋 |
| 已追蹤的 final 改為 cancelled | 同 void，先擋、結算後不擋 |

- **觀察**：已追蹤的 final 改為 postponed，不是擋住項目，而是列入 `unfinished_games` 例外，管理員必須逐項確認才能封季。
  - 這不算靜默封季，所以可以接受。
  - 但例外的說明文字最好提醒管理員「其中可能包含已結算過、之後改期的比賽」。

**(5) Migration**（M1、M2 重跑）
- **0017 → 0022 一起套用**：與 ORM 比對，life 表 0 差異；其餘差異是既有的核心表項目。
- **其他檢查**：
  - 只新增 life 物件，沒有移除任何物件。
  - 3 張新表都開啟 RLS。
  - `life_ref_players` 0 列、沒有 `league_id`。
  - upgrade → downgrade → upgrade，schema 完全相同。
- **有資料的往返**：卡片逐字相同；0022 的 3 張表資料遺失，與 README 說明相符。

**(6) 查詢次數仍固定**（查詢次數含認證）

| 情境 | 封季檢查 | 封季 | 封季後的 reconcile | 封季後修訂 |
|---|---|---|---|---|
| 30 角色 × 20 場，無參照池 | 8 次 | 19 次 | 119 次、183 毫秒 | 104 次 |
| 30 角色 × 20 場，12 名參照球員 | 8 次 | 19 次 | 121 次 | 106 次 |
| 300 角色 × 3 場 | 8 次 | 19 次、12 毫秒 | 951 次、271 毫秒 | 254 次 |

- 端點查詢次數與審查 1 相同：`/characters` 6 次、summary 8–9 次、games 9 次、`/me` 19 次。
- close-check 加上隊名 join 後仍是 8 次。

**(7) 既有行為**
- 封季並發 C1–C4 重跑全部相同。10 秒混合壓力測試：182 次切換、1399 次 worker 執行，**0 錯誤、0 死結**；封季成功 1 次，封季後新建角色 0 個。
- B1（S01 的五種撤權情境、下架後重產）、B3（waiting_game、last_result）重跑全部相同。

### 另判：純打者報告的 STA 依據
- **確實如此**：
  - `template_match.ATTR_EVIDENCE_STATS["STA"] = ("pitching.outs", "games_appeared")`。
  - `derive_original_style` 只依 `not_recorded` 過濾依據欄位，沒有依角色是否有投球來過濾。
  - 純打者的 `reality_stats.pitching.outs` 是 **0，不是 null**，因為投球出局數這個開關是開的，所以它不在 `not_recorded` 裡。
  - E1 實際回應：純打者（`lineage_code=batter`、打者 track），成長最多的兩項是 CON、STA，`evidence_stats` 為 `["batting.h", "batting.ab", "pitching.outs", "games_appeared"]`。畫面會出現「投球局數 0 局」。
- **為什麼不對**：
  - 規格 §15.2 第 5 點要求「以成長最多的兩項產生描述……並列出」佐證的現實成績（例：CON、EYE 列出安打及保送）。列出的成績應該是這名球員該屬性**實際成長的來源**。
  - 純打者的 STA 只來自：正式出賽每場 0.80、犧牲觸擊與高飛犧牲打、MVP（engine 第 1、12、13b 項）。完全沒有投球局數。
  - 列出「投球局數 0 局」不但不是佐證，還會讓玩家以為報告有誤。
- **同類問題**：
  - ARM 的依據是 `pitching.so`、`batting.position_codes`。外野手因守備事件成長 ARM 時，也會出現「投球三振 0」。
  - DEF 的依據是 `batting.e`（失誤數），失誤越多看起來越像在佐證守備成長，語意相反。
- **建議**（不修）：
  1. 依據改為依 track 的 `side` 分開對照：
     - 打者 track：STA → `games_appeared`，以及有記錄時的 `batting.sh`、`batting.sf`。
     - 投手 track：STA → `pitching.outs`、`pitching_appearances`。
     - ARM 同理：打者 track 不列投球欄位。
  2. 再加一條通用規則：本人該項為 0 或樣本為 0 的欄位不列為依據（例如沒有投球出賽就不列任何投球欄位）。
  3. 若某屬性過濾後沒有任何依據，只顯示屬性描述、不列數字。這符合第 5 點「沒有可判定的風格則只顯示球季事實」的精神。
  4. DEF 改用守備機會或刺殺、助殺（有記錄時），否則不列依據。
  5. 補測試：純打者 STA 成長、外野手 ARM 成長、零投球場次。
- **歸類**：細節，可在 BL14b 上線前或 BL16 前修。
  - 不涉及合規或私人資料；資料本身正確，只有呈現有誤導。
  - 前端若想先止血：打者 track 不顯示 `pitching.*` 依據，且 `pitching_appearances == 0` 時不顯示任何投球欄位。
  - 修正後演算版本是否升為 `tm.v2`，由 sc-planner 決定。依據欄位只在呈現層使用，不影響比對結果與版本雜湊。

### 細節（新，不阻擋）
1. **已結算過、之後改為 postponed 的比賽**：只列入例外，不會擋住封季（見 (4)）。這不算靜默，但建議 close-check 的例外說明文字提醒管理員。
2. **STA、ARM、DEF 的依據欄位會誤導**（見上文）。

### 沒有驗證的部分
- 「有卡片但未出賽、`opponent` 為 null」只讀了程式碼（見 (3)）。
- 沒有連正式環境，也沒有讀 `backend/.env`；`frontend/` 只用 grep 確認 fixture 中的 `awarded_at`，沒有其他操作。


## BL14b — 審查 1

**結果：PASS**

發現：嚴重 0、重要 0、細節 4

BL14b（管理頁封季流程、歷代角色與歷季回顧、年度球探報告與 §5.4 模板合規）及 BL13b 小修均符合規格、設計文件 §12 與修訂後的 BL14a 契約。所有靜態檢查、348 項前端測試、建置與獨立 360 px 真實全端走查（27/27）皆通過，未發現阻擋項目。

### 審查範圍與隔離確認
- **前端修改**：`frontend/src/App.tsx`（新增 `/life/seasons`、`/life/seasons/:characterId`、`/life/seasons/:characterId/games/:gameId`、`/life/seasons/:characterId/report`，皆包在 `RedirectSuperAdmin`）、`api/life.ts`、`api/lifeAdmin.ts`、`life/paths.ts`、`life/accountSwitch.test.tsx`、`life/testing/`、`pages/life/GrowthList.tsx`、`LifeCardPage.tsx`、`LifeGate.tsx`、`LifeHomePage.tsx`、`LifeSteps.tsx`、`LifeCollectionPage.tsx`、`LifeCreatePage.test.tsx`、`lifeCreate.css`、`admin/LifeAdminPage.tsx`、`admin/lifeAdmin.css`、BL13b 小修相關（`ChallengeParts.tsx`、`LifeChallengePage.tsx`、`challengeCodes.ts` 與測試）。
- **前端新增**：`life/seasonCodes.ts`、`seasonCodes.test.ts`、`seasonQueries.ts`、`reportView.ts`、`viewScope.ts`、`life/admin/closeSeason.ts`、`life/testing/summaryFixtures.ts`、`pages/life/LifeReportPage.tsx`、`LifeSeasonPages.tsx`、`LifeSeasons.test.tsx`、`SeasonParts.tsx`、`pages/life/admin/SeasonCloseSection.tsx`、`SeasonCloseSection.test.tsx`、`handoff/bl14b/`、`handoff/bl13b/evidence-fix/`。
- **未動範圍確認**：BL14b 未改動任何後端檔案、`frontend/public/sw.js`、`frontend/package.json`、`frontend/package-lock.json`、記錄員計分頁或部署設定。
- **Git 狀態**：`git diff --cached` 維持空白（HEAD 為 `7bb3487`）；本輪未跑後端測試，未觸及 `fixtures/golden/*/scoreboard.png`。

### 實跑指令與結果
1. **前端靜態檢查**：
   - `cd frontend && npx tsc -b && npx eslint .` → **通過**（`tsc rc=0`、`eslint rc=0`、0 errors、6 個既有檔案 warnings）。
2. **前端測試與建置**：
   - `cd frontend && npx vitest run && npm run build` → **35 檔、348 passed（348）**（7.30s），`vite build` **成功**（2.14s，`rc=0`）；含 `seasonCodes.test.ts`（11）、`LifeSeasons.test.tsx`（20）、`SeasonCloseSection.test.tsx`（7）、`accountSwitch.test.tsx`（4）、`LifeChallengePage.test.tsx`（18）、`LifeBadges.test.tsx`（16）、`LifeCreatePage.test.tsx`（18）、`LifeAdminPage.test.tsx`（21）。
3. **全站中性字眼掃描**：
   - `grep -rn "扣分\|不扣" frontend/src/` → 非測試程式碼 **0 筆**（僅存於 5 支測試檔的反向斷言）。
4. **獨立 360 px 真實後端＋真實前端＋真實 worker＋真實 `/login` 走查**：
   - 腳本：`rv_bl14b_e2e.py`（隔離暫存庫 `statscenter_rv_bl14b_e2e_20261219193938_92407`、無 `.env` 工作目錄、`STORAGE_BACKEND=local`、`LIFE_ENABLED=true`、`LIFE_PILOT_LEAGUE_IDS=1`、360×800 Chromium）：**27/27 項全過（`rc=0`）**，實證項目如下：
     - 非管理員無法進入 `/admin/life`；重開中比賽（G3）時封季區塊顯示 `reopened_games` 與比賽 `#id`，封季按鈕 `aria-disabled="true"` 並說明原因。
     - 排除重開並跑 worker 後，按「重新檢查」顯示無擋住項、列出未開打比賽（日期＋「審查黃昏隊（客）對 審查晨光隊（主）・未開賽（比賽 `#id`）」）與草稿角色（僅計數與 `#id`，無球員姓名）；確認對話框完整說明不可取消／封存影響，按 **Escape** 可關閉；再次確認成功封季並顯示時間、原因與封存數。
     - 封季後、worker 執行前，玩家進報告頁看到 **202「年度球探報告產生中」**；跑完 worker 後看到第 1 版報告，核對數字與造數完全一致（出賽 3 場、打席 12、打數 9、安打 4），對手名「審查黃昏隊」正確，未記錄欄與 MVP 顯示「本聯盟未記錄」，無分享／匯出按鈕；封存角色挑戰頁唯讀、歷季賽後卡置頂仍可操作並顯示封存說明。
     - 封季後重開改判舊季 G1（2 安 → 1 安）＋worker → 報告更新為 **第 2 版** 並顯示更新日期，安打 4 → 3。
     - 建立新賽季（`2026 審查第二季`）並創角、完賽 1 場＋worker → 首頁切到新季，`/life/seasons` 倒序列出新季在前、舊季在後，新季報告回 409「年度球探報告在賽季封季後才會產生。」，舊季報告維持第 2 版不變。
     - **S01 模板合規與撤權**：暫存庫寫入虛構參照球員「審查虛構模板・甲」（`allowed_uses=["personal_view"]`）與命中第 3 版（`similarity="0.9234"`）→ 畫面顯示「你這一季的模板是 審查虛構模板・甲」、逐字吻合規格 §5.4 第 5 點定位說明、顯示前兩個維度「擊球掌握、選球耐心」、不顯示相似度／`pool_tier`／任何 `<img>`；設 `taken_down_at = now()` 後，SPA 返回再進入與整頁重整皆立刻移除姓名與定位說明、降回原創風格。
     - **帳號 B 隔離與換帳號無閃現**：A 看完報告登出、以純 SPA 導覽＋`MutationObserver` 換登 B → **0 次閃現**；B 的 `/life/seasons` 只看到自己的封存草稿、直接開 A 的報告網址顯示「找不到這個角色。」、API 呼叫 A 的 `summary` 與 `close-check` 皆回 **404** 且帶 `Cache-Control: private, no-store`。
     - 全程所有 360 px 頁面確認 `scrollWidth <= 360`；結束已停機並 DROP 暫存庫（殘留 `[]`）。

### 逐項驗收判定
1. **封季流程**：通過。預設選目前賽季；擋住項與識別碼完整列出並停用封季按鈕；未完成比賽逐場列出日期、客對主隊名、狀態與比賽 `#id`，草稿僅計數與 `#id`（無姓名）；例外逐項以 `code:count` 勾選、原因必填；二次確認對話框說明不可取消／角色與草稿封存／不可再創角與選挑戰／賽後修訂出新版本與確認的例外；409 `close_check_stale`／`season_close_blocked` 直接以回應 `check` 重畫並清空勾選（絕不沿用舊勾選）；503 busy／網路中斷保留同鍵重試，4xx 與成功清鍵；422 與已封季狀態皆正確處理；非 admin 經 `RequireRole` 無法進入。
2. **歷代角色與歷季回顧**：通過。收藏室與 `/life/seasons` 倒序列出本人歷代角色；各歷季頁面頂端皆以 `SeasonContextNote` 標示「賽季（年）・已封存」與封季日；歷季卡片／成長歷程／徽章路由正確隔離；挑戰唯讀（卡片隱藏「再試一次」、挑戰頁停用表單）；封存角色置頂仍可修改（設計 §12.1）；一律以 `season_closed` 判斷報告與封季；封季後未切換核心賽季與新季已創角時首頁與入口皆合理；非本人或無效 `characterId` 經 `LifeSeasonGate` 先比對本人清單，直接顯示「找不到這個角色。」且不對該 id 發請求。
3. **年度球探報告頁**：通過。新人／季末／變化／本季高點表格、純 SVG 成長曲線（含 `role="img"` 摘要與 `<details>` 逐場表格替代，無新增套件）、重要事件含對手名與歷季卡片連結、現實成績逐欄「本聯盟未記錄」與 MVP 不可觀測處理、202 自動輪詢（`retry_after_seconds` 上限 12 次後改手動，離開頁清計時器）、409（未封季／封存草稿）、更新版次與日期、離線橫幅、樣本不足仍呈現個人紀錄無零分評比或排名，數字皆已實測核對無誤。
4. **模板合規（規格 §5.4 逐條）與 S01 快取說明**：通過。
   - 無任何圖片／隊徽／聯盟標誌；僅在 `outcome === "matched" && name_visible && display_name` 時顯示「你這一季的模板是 …」並必附規格 §5.4 第 5 點原文定位說明；無姓名時依 5 種 `outcome` 呈現原創風格或球季事實；只陳述兩個最接近維度，絕不顯示 `similarity`、`pool_tier`、能力等級或排名；二刀流分兩份（打者／投手）；無分享、匯出或付費綁定元素。
   - **S01 快取殘留時間說明**：`main.tsx` 的 `QueryClient` 採 React Query 預設 `staleTime = 0`、`gcTime = 5 分鐘`，且 `useSeasonSummary` 設 `refetchOnWindowFocus: false`（`sw.js` 與 `Cache-Control: private, no-store` 皆不快取）。因此：
     - **整頁重新整理（F5）或新分頁進入**：**0 秒殘留**，立即不顯示舊姓名。
     - **同分頁離開再重新進入**：因 `staleTime = 0` 會立刻重抓，但在 5 分鐘 `gcTime` 內重抓回應抵達前的**數百毫秒**可能先顯示記憶體快取，收到回應後立刻替換；超過 5 分鐘完全不會閃現。
     - **停留在原報告頁不導覽也不重整**：因關閉 `refetchOnWindowFocus`，會保留到使用者離開再進入或重整。
5. **代碼對照**：通過。`seasonCodes.ts` 涵蓋 `handoff/bl14a/README.md` §3 全部值域並對未知代碼提供中性中文降級；`seasonCodes.test.ts`（11 passed）以表頭解析 README 表格並逐項比對後端 `schemas_admin.py`、`schemas_summaries.py`、`models.py`、`template_match.py`、`seasons.py` 與規格 §5.4 第 5 點原文，所有比對皆為集合完全相等斷言，任刪一代碼即失敗。
6. **私人資料與快取**：通過。新查詢鍵（`["life","history"]`、`["life","summary",id]`、`["life","admin","seasons"]`、`["life","admin","close-check",id]`）皆位於 `["life"]` 底下並隨 `clearLifeData` 清除；`/api/v1/life/` 排除於 `sw.js`；真實瀏覽器純 SPA 換帳號實測 0 閃現。
7. **BL13b 小修複查**：通過。
   - 收藏室里程碑連結 `life-nowrap` 已實查 `360-fix1-milestone-list.png`（單行不斷字、圖示固定左欄不與文字分離）。
   - 聯盟開啟自動判定後的過渡說明已確認（`LifeChallengePage.tsx:377,395-407` 與 `360-fix2-challenge-transition.png`），啟用過渡句時明確隱藏「不會自動授章」不矛盾。
   - 全站非測試程式已無「扣分／不扣」字眼；BL07 創角頁 `LifeSteps.tsx:215` 改寫為「對應的成長來源會暫停，屬性不會因此下降」，對照規格 §3.1.2 與 `engine.py`（缺少聯盟欄位時僅該來源不計入、絕不觸發退化扣減），語意完全屬實。
8. **360 px、無障礙與抽樣回歸**：通過。所有畫面 360 px 無水平捲動；鍵盤可操作且具 `:focus-visible` 外框；`ConfirmDialog`（Astryx `Dialog`）實測 Escape 可關閉且按鈕狀態正確；無新增動畫（遵循 `prefers-reduced-motion`）與套件；獨立走查抽樣驗證 BL07 創角入口、BL11b 賽後卡、BL13b 挑戰頁、BL15 管理頁皆正常。
9. **前端檢查**：通過（tsc 0 錯、eslint 0 錯、vitest 348 passed、vite build 成功）。
10. **獨立走查與 `handoff/bl14b/` 證據可信度檢視**：通過。
    - `handoff/bl14b/run_e2e.sh` 隔離與防覆寫規則嚴謹（新建 `statscenter_bl14b_*`、無 `.env` 目錄、`STORAGE_BACKEND=local`、結束 DROP 並關服），79 項檢查與截圖可信。
    - **`handoff/bl14b/e2e.py` 直接寫入資料庫的項目評估**：
      1. `UPDATE life_characters SET activated_at = ...`（第 388 行）：將創角時間回推 60 天讓過去日期比賽計入成長，屬標準測試資料布置，不影響結論。
      2. `INSERT INTO life_ref_players` 與 `UPDATE life_ref_players SET taken_down_at = now()`（第 596、624 行）：M1 刻意不開放 App 寫入參照池，直接寫入虛構資料與撤權屬必要且正確。
      3. `INSERT INTO life_season_summaries`（第 606 行）：為避開在 E2E 建立 10 名同儕＋10 名參照球員＋20 PA，直接複製 v2 內容寫入一筆 `outcome="matched"` 的第 3 版報告。**不影響 BL14b 結論**：模板比對演算法已於 BL14a 後端審查完整驗證，此寫法仍完整經過真實後端 `GET /summary` 的讀取期授權驗證（`name_visible`、撤權降級）與前端真實渲染。

### 必修項目
無。

### 細節（不阻擋）
1. **前後端小同步：`pitching_appearances` 依據欄與前端防禦過濾**（`frontend/src/life/reportView.ts:54-58`）：後端 `template_match.py:87`（BL14a 補充後續修訂）已將打者／投手依據拆開並為投手 `STA` 新增 `"pitching_appearances"`；前端 `evidenceTexts()` 目前只特判 `"games_appeared"`，遇到 `"pitching_appearances"` 會靜默略過（不報錯、不露代碼，但投手 `STA` 依據會少顯示「投球出賽 N 場」）。建議補上 `pitching_appearances` 對照，並加一層防禦過濾（見獨立判斷 d）。
2. **新一季未創角時 `/life` 缺直達「歷代角色」連結**（`frontend/src/pages/life/LifeGate.tsx:60-72`）：核心已切換到新季、但玩家尚未在新季創角（或草稿未完成）時，`/life` 只顯示「開始創角／繼續創角」按鈕，沒有次要連結前往 `/life/seasons`（直連網址可正常瀏覽）。建議補一個次要按鈕「看歷代角色」。
3. **年度報告「現實成績」四壞／觸身呈現與賽後卡略有差異**（`frontend/src/life/reportView.ts:45-47`）：試辦預設下 `batting.bb`、`batting.hp` 列於 `not_recorded` 時，賽後卡（`CardParts.tsx`）只顯示合併的「四死球（保送＋觸身）」，而報告頁同時列出「四壞：本聯盟未記錄」「觸身：本聯盟未記錄」及「四死球（保送＋觸身）：0」。語意皆正確，但讓手機頁拉長，建議比照賽後卡統一。
4. **CSS 重複宣告**（`frontend/src/pages/life/lifeCreate.css:344-353`）：`.life-nowrap` 宣告兩次，不影響顯示，可合併清理。

### 獨立判斷

**a. sc-coder 自行決定的呈現細節是否合理**
- **曲線一次只畫一項屬性（原生 select＋預設選成長最多項）**：在 360 px 上非常合理，避免八條重疊折線完全不可讀，且搭配 `<details>` 逐場表格替代兼顧精確與無障礙。
- **報告數值兩位小數**：與賽後卡、角色狀態的兩位小數字串一致，合理。
- **封季區塊位置（位於「試算」之後、「結算工作」之前）**：就「擋住時往下看結算工作」有關聯性，但在 360 px 下「規則試算」表單很長（超過 30 個輸入欄），實測看 `360-3-close-ready.png` 需捲動非常長才能找到「封季」。建議日後在管理頁頂部加區塊錨點導覽，或將「封季」移到「規則試算」之前（因為封季是每個賽季必經的管理流程，試算屬選用工具）。
- **歷代角色標示「目前這一頁」與封季首頁唯讀說明**：清楚直覺，合理。

**b. 一位球員季末第一次打開年度報告，最可能看不懂或失望的三個地方；試辦期原創風格的價值評估**
- **最可能看不懂或失望的三處**：
  1. **「現實成績」整排「本聯盟未記錄」視覺占比過大**（見 `360-4-report-v1.png`）：試辦預設下打擊 17 欄中有 13 欄是「本聯盟未記錄」，幾乎占滿一整個手機螢幕高度，容易讓玩家覺得「怎麼這麼多沒記」。若把已記錄項目置頂、未記錄項目摺疊或收成一行說明，觀感會大幅提升。
  2. **「樣本仍在累積（需要 20 打席）」與「本季已封季」的語氣落差**：季已經結束了卻寫「樣本仍在累積」，初次看會有點疑惑「不是封季了嗎還能累積嗎？」；改為「本季累積 12 個打席（達 20 個打席才會進行模板比對），這一季先以原創風格與球季紀錄呈現」會更貼合季末語境。
  3. **成長曲線沒有內建互動數值提示且缺少八項總覽雷達圖**：手機觸控無法觸發 SVG `<title>` hover，必須另外展開表格才能看每場數字；且規格 §5.2 提到的「最終樣貌雷達圖」在報告頁改成了純文字表格（雖然首頁有雷達圖，但封季後進報告頁若能多一張新人 vs 季末對照視覺會更有年度儀式感）。
- **試辦期一律是原創風格是否仍有價值**：**有價值。** 就算沒有真實球員模板姓名，報告仍提供了「新人 → 季末對照與高點」「成長曲線」「本季代表場次（里程碑／單場成長最高）直連賽後卡」「出賽與打擊累計」加上「成長最多的兩項原創風格」，對業餘棒壘球員來說已是完整的年度回顧卡片，不會感覺空洞。

**c. 管理員第一次封季，最可能做錯或卡住的地方**
1. **被過去殘留的 `scheduled`（未開賽）比賽卡住或不確定該不該勾例外**：許多聯盟會有雨天延賽或停賽但未改狀態的舊排程場次；管理頁雖已貼心列出日期、對戰與狀態，但未提供「前往該場比賽／賽程管理」的快速連結，管理員得記下日期或 `#id` 自己切去賽程頁處理。
2. **在管理頁找不到「封季」區塊**：如判斷 a 所述，封季藏在長長的 15 個能力開關與 30+ 格規則試算表單下方，初次進 `/admin/life` 很容易以為沒有封季功能。
3. **封季後立刻打開玩家報告卻看到 202「產生中」，若未設好排程 worker 會一直卡在產生中**：封季確認或完成橫幅可補一句「年度報告由背景結算程序產生，通常在下次排程執行後出現」，降低管理員誤以為封季失敗的焦慮。

**d. 純打者續航成長時出現「投球局數 0 局」的呈現與前端處理建議**
- **畫面實際觀感**：檢視 sc-coder 在後端修訂前截的 `360-4-report-v1.png`，上方「現實成績 → 投球」才寫著「這一季沒有投球出賽。」，緊接著下方「風格」就寫「對應的球季紀錄：安打 4、打數 9、**投球局數 0 局**、出賽 3 場」——非常突兀，明顯會讓純打者以為系統算錯。
- **現況實測**：本輪獨立 E2E 在目前工作樹上實跑時，後端 `template_match.py:69-88`（`BATTER_EVIDENCE_STATS`／`PITCHER_EVIDENCE_STATS`）已拆開打者與投手依據，純打者實測已乾淨顯示「對應的球季紀錄：安打 4、打數 9、出賽 3 場」，不再出現「投球局數 0 局」。
- **前端應不應該先擋掉**：**應該加一層輕量防禦過濾，並順便補上 `pitching_appearances` 對照**（見細節 1）。理由：後端改動只影響之後新產生的報告版本，若資料庫曾存有舊版報告或未來再有跨類欄位，前端在 `evidenceTexts()` 針對 `track.side === "batter"` 或 `stats.pitching_appearances === 0` 略過 `pitching.*`（僅數行程式、不碰任何計算或合規邏輯），就能徹底杜絕這類呈現誤導。

### 未驗證事項
- 未以真實螢幕閱讀器（VoiceOver／NVDA）實測朗讀順序。
- 未連正式環境或 Supabase，未讀 `backend/.env`。
- 本輪獨立 E2E 未另外造「二刀流（同季打者＋投手雙軌）」與「409 `close_check_stale` 並發」之真實全端情境（已由 `LifeSeasons.test.tsx`、`SeasonCloseSection.test.tsx` 與 `BL14a — 審查 1` 並發實測覆蓋）。

### 回退方法
純前端改動，無 migration 與套件變更：還原上述 BL14b 與 BL13b 小修修改的前端檔案、刪除新增的 BL14b 前端檔案、`handoff/bl14b/` 與 `handoff/bl13b/evidence-fix/` 即可完整回退，不影響既有功能與資料庫。


## BL14b — 審查 1 補充

**結果：PASS**

發現：嚴重 0、重要 0、細節 0

sc-coder 依「BL14b — 審查 1」的 4 項細節與獨立判斷（a–d）完成的 7 項收尾全部正確、無退步，360 px 版面與鍵盤無障礙均實測通過。

### 實跑指令與結果
- **前端靜態檢查**：`cd frontend && npx tsc -b && npx eslint .` → **通過**（0 errors、6 個既有檔案 warnings）。
- **前端測試與建置**：`cd frontend && npx vitest run && npm run build` → **35 檔、354 passed（354）**、`vite build` **成功**（`rc=0`）；含 `seasonCodes.test.ts`（12）、`LifeSeasons.test.tsx`（24）、`SeasonCloseSection.test.tsx`（8）、`LifeCardPage.test.tsx`（16）、`LifeBadges.test.tsx`（16）、`LifeAdminPage.test.tsx`（21）。
- **獨立 360 px 真實後端＋前端＋worker 抽樣走查**：`rv_bl14b_supp_e2e.py`（隔離暫存庫 `statscenter_rv_bl14b_supp_20261219200507_3750`、無 `.env` 工作目錄、`STORAGE_BACKEND=local`、360×800 Chromium）→ **16/16 全過（`rc=0`，18s，未受 BL16 壓測影響逾時）**；結束已停機並 DROP 暫存庫（殘留 `[]`）。

### 逐項確認
1. **風格依據 18 個代碼對照與防禦過濾**：通過。`seasonCodes.ts` 的 `EVIDENCE_STATS` 補齊 18 個代碼（含 `pitching_appearances`）；`seasonCodes.test.ts:174-200` 同時比對 `handoff/bl14a/README.md` §3.5 與後端 `template_match.py` 的 `ALL_EVIDENCE_STAT_CODES`、`BATTER_EVIDENCE_STATS`、`PITCHER_EVIDENCE_STATS` 做完全相等斷言（且確認已移除的 `batting.e`、`batting.position_codes` 不在表內），任刪一個代碼即失敗；`reportView.ts:31-39` 依 `meta.side !== track.side` 及 `pitching_appearances <= 0` 防禦過濾，實測純打者顯示「安打 4、打數 9、出賽 3 場」、完全不出現「投球局數」。
2. **新一季未創角／草稿時 `/life` 的「看歷代角色」入口**：通過。`LifeGate.tsx:72,87-92` 的 `PastCharactersLink` 掛在 `LifeBoundGate` 通過之後；實測有舊季的球員 A 在新季未創角時同時看到「開始創角」與「看歷代角色」（連向 `/life/seasons`），無舊季的球員 C 不顯示「看歷代角色」，未綁定帳號與 `super_admin` 皆發出 **0 次** `GET /api/v1/life/characters`。
3. **共用 `StatGrid`（報告現實成績與賽後卡）**：通過。`cardCodes.ts` 的 `battingCells`／`pitchingCells` 與 `CardParts.tsx` 的 `StatGrid` 將有記錄欄位排在前、四死球依每張卡或報告各自的 `not_recorded` 合併、未記錄欄位收成一行「本聯盟未記錄：…」；實測報告頁與賽後卡皆正常顯示且 360 px 無水平捲動，`LifeCardPage.test.tsx`（16）與 `LifeBadges.test.tsx`（16）全過，BL11b（逐張判斷、作廢卡）與 BL13b（修訂成績差異）無退步。
4. **樣本不足季末語氣**：通過。實測畫面為「本季累積 12 個打席，達 20 個打席才會進行模板比對；這一季以原創風格與球季紀錄呈現。」。
5. **報告頁八項雙層雷達圖與首頁回歸**：通過。`RadarChart.tsx` 新增選填 `baseline` 參數（虛線新人時 `.life-radar-baseline`、實心季末 `.life-radar-shape`，共用刻度），`<desc>` 完整包含「季末：…」與「新人時：…」供螢幕閱讀器朗讀，下方附圖例；實測報告頁雙層顯示正確，首頁（新季完賽後）雷達圖 `.life-radar-baseline` 為 0、不受影響。
6. **管理頁頁內連結列、背景排程說明與「前往計分頁」**：通過。
   - 頁首 7 個頁內連結鍵盤 Focus＋Enter 跳轉至「封季」，實測 360 px 下頂端固定導覽列底部 `177.0 px`、標題頂部 `199.5 px`（`scroll-margin-top: 12.5rem` 生效，標題完全不被蓋住）；BL15 既有區塊順序與行為不變。
   - 封季確認對話框與完成畫面（`data-testid="close-worker-note"`）皆顯示「年度報告由背景結算程序產生，通常在下次排程執行後出現。」。
   - 「前往計分頁」連結只出現在受 `<RequireRole roles={["admin"]}>` 保護的 `/admin/life` 內，單行不斷行（`getClientRects().length === 1`），指向既有 `/games/:gameId/score-entry`（`RedirectSuperAdmin`＋`RequireDesktop`＋計分頁權限，與比賽列表給 admin 的入口一致）。
7. **CSS 清理與 360 px**：通過。`lifeCreate.css` 的 `.life-nowrap` 已合併為單一宣告；所有抽樣頁面 360 px 皆 `360 <= 360` 無水平捲動、無破版。

### 環境與限制確認
- 只追加 `handoff/REVIEW.md`，未修改任何程式檔與 git 狀態；未碰觸 `statscenter_bl16_*` 資料庫與行程；未讀 `backend/.env`；本輪未跑後端測試、未觸及 `fixtures/golden/*/scoreboard.png`。

## BL14a — 審查 1 補充 2

**結果：PASS。必修 0 項。** 這次的修正與我在「BL14a — 審查 1 補充」的建議一致：
- 依 track 分開對照依據欄位。
- 未記錄的、本人沒有該類出賽的、數值為空或小於等於 0 的欄位，都不列為依據。
- 過濾後沒有依據時，只顯示風格描述，不列數字。

回應結構沒有改；比對結果（`outcome`、參照球員、相似度）沒有改變；README §3.5 與程式一致。

另記 1 項細節（不阻擋）。

### 範圍
- 改動的檔案：`template_match.py`、`summaries.py`（傳入實際成績）、`tests/test_life_bl14.py`（新增 1 項）、`handoff/bl14a/README.md`（§3.5、`unfinished_games` 的延賽提醒）。
- 依指示**沒有跑後端全套**（sc-coder2 正在同一台機器跑 BL16），也沒有碰 `statscenter_bl16_*` 資料庫與它的行程。

### 實跑指令與結果
- **官方測試**：`pytest tests/test_life_bl14.py tests/test_life_bl14_migration.py`，在獨立暫存庫跑，**15 passed**。
- **ruff check**（`app/life`、`test_life_bl14.py`）：通過。
- **我的實驗**（`/private/tmp/claude-501/s/169030549867/scratchpad/bl14a/`）：
  - 新寫 `test_rv14_t6.py`：10 個依據情境。
  - 重跑模板比對：`test_rv14_t.py`、`test_rv14_t2.py`、`test_rv14_t3.py`。
  - 重跑實際流程：`test_rv14_e.py`、`test_rv14_b.py`。
  - 全部通過。
- **環境**：
  - 暫存庫用 `statscenter_rv_bl14a_*` 前綴，跑完殘留 0。
  - `git diff --cached` 是空的。
  - 本輪 golden 圖片的雜湊與上一輪結束時相同，本輪沒有改寫。

### 確認項目
1. **各情境的依據正確**（T6 直接呼叫 `derive_original_style`；E1 為實際流程）

   | 情境 | `evidence_stats` | 判斷 |
   |---|---|---|
   | 純打者 STA＋CON（出賽 12、犧牲觸擊 2、高飛犧牲打 0） | `games_appeared`、`batting.sh`、`batting.h`、`batting.ab` | 正確，不再有投球欄位，`sf=0` 不列 |
   | 純打者 STA，犧牲觸擊未記錄 | `games_appeared` | 正確 |
   | 外野手 ARM＋DEF | 空 | 正確：不再列投球三振或失誤，只顯示描述 |
   | 打者 POW（全壘打 0、二壘安打 2、三壘安打與打點未記錄） | `batting.b2` | 正確 |
   | 打者 SPD，盜壘 0 | 空 | 正確 |
   | 實際投手 STA＋ARM | `pitching.outs`、`pitching_appearances`、`pitching.so` | 正確 |
   | 投手 track，投球出賽 0 | 空 | 正確 |
   | 打者 track，打席 0 | `games_appeared` | 可接受：出賽場次本來就是 STA 的來源 |
   | E1 純打者的實際報告 | 修正前 `batting.h`、`batting.ab`、`pitching.outs`、`games_appeared`；修正後 `batting.h`、`batting.ab`、`games_appeared` | 「投球局數 0 局」已消失 |

2. **回應結構沒有改**：
   - E1 的 close-check（封季前與封季後）、close、`GET /characters`、summary 202、summary 200，與上一輪的實際回應比對，所有路徑都相同。
   - summary 200 除了 `evidence_stats` 與時間欄位之外，內容完全相同。
3. **比對結果沒有改變**：
   - 我自己的比對程式：原本的 400 組、依資料季分組的 400 組、以及所有邊界案例，**0 不一致**。
   - B1 的 12 個角色，參照球員與相似度和上一輪逐一相同（角色 id 不同，只是因為同一個庫先跑了 E1）。
   - S01 撤權與下架後重產的結果也相同。
   - 依據只在原創風格的備援路徑計算，`style_code` 的推導不變，不影響比對。
4. **README §3.5 與程式一致**：
   - 18 個代碼、適用的 track、對應的屬性，與 `BATTER_EVIDENCE_STATS`、`PITCHER_EVIDENCE_STATS` 逐列比對 **0 差異**；`ALL_EVIDENCE_STAT_CODES` 也正好是這 18 個。
   - 新增 4 個代碼、移除 `batting.e`、`batting.position_codes`，都有標示，並提醒前端要新增 `pitching_appearances` 的對照。
   - `unfinished_games` 的說明已加上「可能包含曾已結算、之後改期為延賽」的提醒。

### 細節（新，不阻擋）
1. **投手 CTL 的依據語意相反**：依據是 `pitching.bf`、`pitching.bb`、`pitching.h`。T6 中投手控球成長時，列出的是「被安打 9」。
   - 四壞與被安打都是數字越大、控球越差，和上次 DEF 列失誤是同一類問題（我上次的建議漏了 CTL）。
   - **建議**：CTL 只列 `pitching.bf`（面對打席，代表樣本量）；或之後改以比率（每打席四壞）呈現。在那之前不列四壞與被安打。

### 其他觀察（不是問題）
- 依據欄位納入報告雜湊。已有報告的環境，下一次同步會多一個版本。0022 尚未上線，正式環境沒有影響；開發或試辦庫若已有報告，會看到一次 `reconcile` 版本。
- 舊的別名 `ATTR_EVIDENCE_STATS` 仍保留，指向打者對照，app 內已經沒有使用者。

### 沒有驗證的部分
- 沒有跑後端全套（依指示）。
- 二刀流角色同時有兩個 track 的實際報告，只用純函式情境涵蓋，沒有實跑。

## BL16 — 審查 1

**結果：FAIL（報告與腳本需修正；不需改任何產品程式）。必修 3 項。**

**做得好的部分**：
- 隔離設計：修正後的 `_env.py` 與所有子行程都不會再碰到既有資料庫。
- 4 項復原演練：我在自己的暫存庫重跑，都通過；另加嚴格比對，7 張無法重算的表與報告歷史也逐列還原。
- 驗收矩陣：引用的 46 個測試全部存在，抽查的 6 項都確實在驗證該項。
- 新增 4 項測試有效；後端全套 705 passed。

**但這份交付的價值在於數字與結論是否可信，以下三處不成立**：
1. **README §6.3 的回退與還原步驟照做會失敗**：
   - 寫的指令有三處無法執行，即使修好前兩處，報告歷史仍會遺失、sequence 也沒有重設。
   - 演練腳本用的是 Python 記憶體備份還原，並沒有驗證 README 寫給 Kris 的步驟。
2. **「定稿 p95 增幅 ≤ 10%」這一項的量測方法無法支持任何結論**：
   - 每組只有 20 個樣本，冷啟動的離群值會直接拉高 p95。
   - 定稿時結算程序沒有在跑。
   - 這一項應改為「未驗證」並用正確方法重測，而不是寫「低風險雜訊」。
3. **報告有多處把較弱的量測寫成較強的結論**：
   - 「100 並行」實際是 20 並行。
   - 「API＋Worker 同時運作」其實是不同時間的峰值相加。
   - 9 項不變量中，4 項由資料庫唯一鍵保證、不可能失敗，1 項根本沒有被觸發（我實際破壞產品檢查後仍全部 true）。
   - §9.2 第 6、7 列對錯了規格情境。
   - 日誌隱私只掃了每輪 4 行。

### 範圍
- **看過的檔案**：
  - `handoff/bl16/` 全部：README、`_env.py`、`uvicorn_entry.py`、`synth_data.py`、`bench_abc.py`、`bench_scale_concurrency.py`、`recovery_drill.py`、`run_pytest.py`、四份 `results_*.json`。
  - `backend/tests/test_life_bl16_acceptance.py`。
- **對照**：設計 §7.4、§13；規格 §9.2、§17.1、§17.2、§18；TASKS 的 BL16 列；我在「BL14a — 審查 1」獨立判斷 c 列的項目。

### 實跑指令與結果
- **ruff**：
  - `backend/app` 與 `tests` 通過。
  - `handoff/bl16/` 有 5 個未使用的 import（`_env.py:19`、`bench_scale_concurrency.py:29、328`、`recovery_drill.py:13`×2）。屬細節。
- **後端全套**：**705 passed、0 failed**，256 秒。在 `statscenter_rv_bl16_*` 暫存庫跑，pytest 設總時限。
- **重跑復原演練**：
  - 用 wrapper `/private/tmp/claude-501/s/169030549867/scratchpad/bl16/run_recovery.py`，只把暫存庫前綴改成 `statscenter_rv_bl16_`，並用 `--out` 寫到 scratch，沒有覆蓋 `handoff/bl16/results_recovery.json`。
  - **4/4 通過**：d1 全季 1343 毫秒、單角色 102 毫秒；d2 60 張卡；d3 核心表不變、玩家視角一致；d4 通過。
  - 我在 d3 另加：降版前與還原後，逐列比對 7 張無法重算的表與報告完整歷史（含 `generated_at` 與 `content`）。**全部相同**。
- **照 README §6.3 指令實做**：`/private/tmp/claude-501/s/169030549867/scratchpad/bl16/readme_flow.sh`，在自己的暫存庫跑，結果見必修 1。
- **並發不變量破壞測試**：`/private/tmp/claude-501/s/169030549867/scratchpad/bl16/run_conc_sabotage.py`，在自己的暫存庫跑 60 秒，結果見必修 3。
- **既有資料庫**：只用設定 `default_transaction_read_only=on` 的 psql 與 `pg_dump --schema-only` 唯讀查詢。
- **環境**：
  - 我建的暫存庫結束時殘留 0。
  - 四個既有資料庫的 alembic 版本與審查開始時相同。
  - 我啟動的行程都已結束；`git diff --cached` 是空的。
- **golden 圖片**：`fixtures/golden/01_standard_7inning_game/scoreboard.png` 與 `06_walkoff_game/scoreboard.png` 在我跑全套測試時被改寫。依指示沒有還原。

### 驗收條件逐項

**1. 沒有改產品程式：成立**
- BL16 期間（19:54–20:17）：
  - `backend/app`、migration、既有測試都沒有變動。
  - `backend/tests` 只新增 `test_life_bl16_acceptance.py`（20:10）。
- 之後：
  - 20:25 的 `template_match.py`、`test_life_bl14.py` 是第 11 項的 CTL 小改。
  - `frontend/src` 在 19:53–19:59 與 20:25 之後的變動，都是 sc-coder 的 BL14b 工作，不屬於 BL16。

**2. 隔離與安全**

(a) **事故的實際影響範圍**（全部唯讀查詢）：
- `statscenter` 目前是 `20261219_0022`；16 張 life 表全部 0 列。
- **核心表結構沒有改變**：`pg_dump --schema-only` 排除 `life_*` 與 `alembic_version` 後，與 `statscenter_c2`（0017）**逐行相同**（diff 0 行）。
- **核心資料沒有被寫入**：以 `alembic_version` 那一列的交易 id 為界，查 15 張核心表（leagues、seasons、teams、players、season_rosters、games、game_innings、game_lineups、batting_lines、pitching_lines、users、league_memberships、positions、refresh_tokens、report_images），**0 列**是在事故交易或之後寫入的。
- 筆數與 `statscenter_c2` 相同：leagues 2、seasons 2、teams 4、players 18、games 6、users 2。
- 0018–0022 對核心表做了什麼（讀 migration）：
  - 所有 `UPDATE` 都只作用在 `life_` 表；沒有 `ALTER` 任何核心表。
  - 唯一的副作用：life 表的外鍵參照 `leagues`、`seasons`、`teams`、`players`、`games`、`users`，PostgreSQL 會在這些核心表上建立內部的參照檢查觸發器。
  - 結果是刪除或修改這些核心列時，會多檢查 life 表（目前都是空的，沒有實際影響）。這些觸發器會隨降版一併移除。
- 其他三個庫（`statscenter_c2`、`statscenter_rv_agy`、`statscenter_rv_claude`）仍是 0017、沒有 life 表，與 sc-planner 的確認相同。

(b) **現在是否不可能再碰到暫存庫以外的資料庫：成立**

| 路徑 | 讀連線字串的來源 | 結論 |
|---|---|---|
| alembic | `app/migrations/env.py` 會以 `get_settings().DATABASE_URL` **覆蓋** `make_alembic_config` 設的 url，所以 alembic 實際用的是 settings | 安全 |
| 同行程的程式 | `_env.isolated_temp_db` 依序：建立暫存庫 → `chdir` 到沒有 `.env` 的暫存目錄 → 設 `DATABASE_URL` → `cache_clear` → 驗證 `get_settings().DATABASE_URL` 等於暫存庫 → 才升級；四支腳本在模組頂層都不 import `app`，第一次 import 一定在設定之後 | 安全 |
| 子行程（uvicorn、`worker --once`、量測用 `python -c`、pytest） | `build_isolated_env` 明確傳入 `DATABASE_URL`，cwd 是沒有 `.env` 的暫存目錄 | 安全 |

- **仍會退回預設值的地方**：`Settings.DATABASE_URL` 的預設值就是本機 `statscenter`（`config.py:10-12`）。任何在設定 `DATABASE_URL` 之前呼叫 `get_settings()` 或 import `app.db.session` 的程式都會連到它，事故就是這樣發生的。
  - 現在的腳本都避開了這一點，但沒有防呆。
  - **建議**（不修）：在 `_env.py` 開頭加一道檢查：若 `app.db.session` 已在 `sys.modules`，或 `DATABASE_URL` 不符暫存庫格式，就中止。
- **殘留行為**（不影響安全）：
  - `app.db.session` 的 `engine` 與 `worker.log_worker_cycle(summary, SessionLocal)` 會綁定在同一行程**第一個**暫存庫。
  - 後續的暫存庫中，週期日誌會寫向已刪除的庫而失敗；`log_worker_cycle` 會吞掉例外，所以只是不寫日誌。

(c) **清理：成立**
- `created` 旗標只在本次 `CREATE DATABASE` 成功後設為 true。
- `finally` 只對本次的名稱做 `pg_terminate_backend` 與 `DROP`。
- 名稱用正則 `^statscenter_bl16_…` 驗證；同名已存在就中止。
- 我的三次 wrapper 執行結束後殘留 0。
- 被 SIGKILL 時會殘留，屬可接受。

(d) **給 Kris：`statscenter` 怎麼處理**

| 做法 | 好處 | 風險 |
|---|---|---|
| **維持 0022（建議）** | 與目前工作樹的程式一致；life 表全空，`LIFE_ENABLED` 預設 false，沒有任何行為差異 | 若切回已提交的 `main`（HEAD 只到 0019），在這個庫上跑 alembic 會出現 `Can't locate revision 20261219_0022`；網頁本身仍可運作 |
| 降回 0017 | 回到事故前的狀態 | 要在主要開發庫執行 migration。降版路徑已在演練中驗證、不改核心表，但仍要先備份，並確認指令真的指向 `statscenter` |

降回 0017 的步驟：
1. `pg_dump -Fc postgresql://postgres:postgres@localhost:5432/statscenter > statscenter_before_downgrade.dump`。
2. 進入 `backend/`，**明確設定** `DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter`。
3. 執行 `alembic downgrade 20261208_0017`。
4. 確認 `alembic_version` 與核心筆數。

### 3. 三組量測

**設定**：三組確實不同。

| 組 | 全域開關 | 角色與挑戰 | 結算程序 | 產圖 |
|---|---|---|---|---|
| A | `LIFE_ENABLED=false` | 沒有 | 不跑 | `generate_report_image_job` 換成 no-op |
| B | 開啟並列入試辦名單 | 36 個角色與挑戰 | 有 | no-op |
| C | 同 B | 同 B | 有 | 真實的 Chromium |

- `report_image.generate_report_image_job` 在 `games.py:670` 是以模組屬性呼叫，替換確實生效。
- A、B 的行程樹 RSS 等於行程本身；C 多約 495 MB，可佐證這一點。
- 使用真實的 uvicorn 行程與真實的 `python -m app.life.worker --once` 子行程。

**定稿延遲：方法有問題（必修 2）**
- **樣本與 p95 的算法**：
  - 每輪只有 20 次定稿，p95 用線性內插，算出來是「第 19 大的值 + 5% ×（最大值 − 第 19 大的值）」。
  - 9 輪的最大值都是 45.7–47.6 毫秒，也就是第一次（冷）定稿；只暖機了 `/health`。
  - 因此每輪的 p95 都固定含約 1.7 毫秒的冷啟動成分，3 輪取中位數也無法消除。
  - 平均值 A 9.67–10.20、B 10.18–10.32，幾乎相同；p50 只差 3.5%。
  - 原始樣本沒有保存，無法重算。
- **「定稿路徑沒有野球人生程式」：大致成立**：
  - 核心中只有 `app/models/__init__.py` 與 `app/main.py` 引用 `app.life`。
  - `games.py` 沒有引用。
  - 但每個請求都會經過 `LifeNoStoreMiddleware`（純 ASGI，只判斷路徑前綴）；A、B 是同一份程式，A 也有，所以它不是差異來源。
- **為什麼量不到規格要的東西**：規格 §17.2 要比的是「啟用遊戲後」的完賽延遲。但腳本是先連續定稿 20 場，**之後**才跑結算程序，所以定稿期間沒有任何結算負載。B 與 A 的定稿路徑和負載完全相同，量到的只是雜訊。
- **判斷**：
  - 「+15.37%」與「低風險雜訊」都不成立；這一項應標為**未驗證**。
  - **需要重測**（本機就能做）：
    - 每組至少 200 次定稿，丟掉前 5 次暖機。
    - A、B 交錯執行。
    - B 在定稿期間讓結算程序以排程方式並行運作。
    - 保存原始樣本，並附上信賴區間（例如 bootstrap）。

**100 次回顧讀取：結論可信，但描述不正確**
- 實際是 100 個請求、**20 並行**（`max_workers=20`），每個請求都新建一條 HTTP 連線。
- 涵蓋 6 支端點：`/me`、列表、單張卡、徽章、挑戰、年度報告；年度報告是先封季並跑完結算後才讀取，回 200。
- p95 117 毫秒，離 1 秒很遠，加到 100 並行也大概率達標。但規格寫的是「100 次並行」，報告要改成實際的 20 並行，或照規格重測。

**記憶體**
- `ps -axo pid=,ppid=,rss=` 每 50 毫秒取樣，並遞迴加總子行程樹，有包含子行程。
- 但 RSS 加總會**重複計算**多個 Chromium 行程共用的記憶體，所以 632.80 MB 是偏高的上限。
- 本機是 macOS，Render 是 Linux 上的 headless shell（`report_render.py` 只安裝 `--only-shell`）。所以「Linux 只會更緊」沒有根據，需要在 Render 實測。
- **組 C 確實量到產圖行程**：
  - `render_lock` 讓產圖一次只跑一個，且每張圖都重新啟動、關閉 Chromium。
  - 樹狀峰值約為 API 本身 137 MB 加一個 Chromium。
- **「API＋Worker 合計 256 MB」的標題「同時運作」不正確**：
  - API 的峰值和 Worker 的峰值發生在不同時間（Worker 是在定稿完成之後才跑），兩者從未同時運作。
  - 依設計 §7.4，Worker 是另一個排程服務、不在同一容器，相加本身就沒有意義。
  - 應分別對照 400 MB：API 136、Worker 121，都達標。
- **「API +14.4 MB 屬於野球人生」也不能這樣歸因**：A 的 API 沒有處理讀取與封季，B 有，工作量不同。

### 4. 排程推算
- **算法**：假設定稿時間在排程間隔 T 內均勻分布；p95 = 0.95T + W，其中 W 是本機清完 20 場積壓的時間 2.35 秒（含 Python 啟動）。這個公式本身是對的。
- **缺少的假設**：
  1. Render 排程工作每次執行都要冷啟動容器並 import 程式，可能需要數秒到數十秒，本機的 W 不包含這部分。
  2. 連到 Supabase 的網路延遲（報告 §3.4 有提到，但沒有代入計算）。
  3. 前一輪還沒結束時，下一輪會不會啟動。
- **判斷**：
  - 「每 2 分鐘」的理論 p95 是 116 秒，只剩 3.6 秒餘裕；W 只要超過 6 秒就不達標，在 Render 上很可能超過。
  - 所以「若要以排程符合 95% ≤ 2 分鐘，排程間隔要每 1 分鐘」這個方向**成立**。
  - 但「每 1 分鐘的 p95 是 59 秒」只是本機的下限，不是預測值。
  - 這推翻了我在設計 §7.4 階段建議的「每 2 分鐘」：在規格的 2 分鐘目標下，2 分鐘間隔沒有餘裕，應改為每 1 分鐘，並在 Render 實測冷啟動時間（見獨立判斷 c）。

### 5. 大型與並發
- **封季 7–11 毫秒：合理**。查詢數固定 13 次（我在 BL14a 量到 300 個角色、含認證共 19 次、11–12 毫秒），封存是批次 `UPDATE`，本機一千列只要幾毫秒。
- **封季後 reconcile**：300 個角色 967 次、1000 個角色 3109 次，與我在 BL14a 量到的每角色約 3 次一致。
- **3 分鐘並發：有真的交錯，但驗證的範圍比報告宣稱的小**：
  - 雙 worker 使用真實的 `run_worker_once`；0 死結、0 錯誤可信。
  - 但其餘四個執行緒都是**腳本自己仿寫**的邏輯，不是產品端點：
    - 定稿與重開：直接改 `games.status` 與 `data_version`，不經過定稿與重開的 API。
    - 創角：自己組合鎖與 `check_can_create` 後直接 insert，`IntegrityError` 一律 `pass`。
    - 選挑戰：自己用 `if ch.status != "active"` 判斷後直接 insert。「封季後被正確阻擋 1023 次」計的是**腳本自己的判斷**，不是產品的 PUT challenge。
    - 封季：仿寫管理端的封季流程。
- **9 項不變量**：
  - 4 項不可能失敗：
    - `zero_duplicate_cards`：`uq_life_game_results_character_game`。
    - `zero_duplicate_challenge_results`：`uq_life_challenge_results_choice`。
    - `zero_duplicate_active_badges`：部分唯一索引。
    - `close_succeeded_exactly_once`：`uq_life_season_closures_league_season`（第二次封季會變成例外）。
  - **`zero_characters_created_after_close` 沒有被觸發**：
    - 8 名可創角的球員在封季前就全部建完；之後每次嘗試都是「已有角色」而回滾，`create_blocked_closed` 是 0。
    - 原始結果與我的重跑都是 0。
    - **我的破壞測試**：把 `app.life.access.check_can_create` 改成永遠放行（等於產品失去封季檢查），跑 60 秒並發後，**9 項不變量仍全部 true**。這項不變量無法抓到它宣稱要抓的錯誤。
  - 真正有驗證力的 4 項：0 錯誤、0 死結、增量等於全季重跑（比對屬性、卡片、徽章、挑戰），以及重跑後報告版本數不變。
  - 產品端點層級的保證（封季後創角 409 `season_closed`、PUT challenge 409）是由我在 BL14a C2、C4 的 API 實驗驗證的，不是這份壓測。
- **新舊季並存**：讀程式與結果，舊季改判 3 輪、新季 30 張卡逐位不變。這與我在 BL14a A2 的結果一致，可信。

### 6. 驗收矩陣
- **README §5 引用的 46 個測試**：逐一確認函式都存在。
- **抽查 6 項**：
  - **C01**：`_together` 真的同時送出兩次請求，斷言只抽了兩組骰子、第三擲回 409 `reroll_used`、`roll_log` 只有 2 筆。有效。
  - **G03**：124 行、24 個斷言，涵蓋缺賽 2 場不扣、未知場中斷計數、第 3 場起扣、回歸清零、§15.1 下限 51 的算例。有效。
  - **D02**：BL12 scenario 3 先結算下午場、再補上午場與更早的舊場，斷言依實際順序重播的逐步數值。有效。
  - **D03**：`test_d03_stale_job…` 驗證「提交前來源被改 → `discarded_stale`、不寫入、重新排程」；規格要求的「球員從名單消失」由 BL12 scenario 6（刪除 `BattingLine` 與 `GameLineup`）涵蓋。合起來有效。
  - **P01**：既有的授權矩陣，加上新增的撤銷綁定測試（9 個端點都回 404 + no-store）。有效。新增測試沒有確認寫入真的沒有改到資料，屬細節。
  - **O01**：`test_o01…` 以 ACCESS EXCLUSIVE 鎖住全部 10 張 life 表、讓戰報產圖拋例外、關閉開關，核心定稿與重開仍回 200，恢復後補算到 45.51；另一項測試涵蓋表不存在。有效。
- **§9.2 對照表有錯（必修 3）**：
  - README 第 6 列寫「同日雙重賽反序定稿」，第 7 列寫「季中轉隊」，這**不是**規格的第 6、7 列。
  - 規格第 6 列是「未登入、戰報截圖失敗或結算服務重啟 → 定稿保留，恢復後補算一次」。實際由 O01 測試與 `test_restart_catchup_chronological_order_and_expired_lease_takeover` 涵蓋。
  - 規格第 7 列是「同人跨聯盟或他人猜到卡片識別碼 → 不混算、不得讀寫」。實際由 `test_cross_league_same_account_sees_only_token_league`、`test_cross_league_worker_isolation` 與 P01 涵蓋。
  - 測試其實存在，但對照表要改正。
- **新增的 4 項測試**：
  - 第 1 列：首次定稿回 `needs_confirmation`，`force` 後雙方卡片的 3 安與 8 安都原樣保留。
  - 第 2 列：確認期間 `data_version` 變成 2，用舊版本定稿回 409，重讀後以新版本定稿成功。
  - 第 3 列與 D01：投打各兩筆合併為 4 打數 2 安、6 個出局 3 次三振，只有一張卡，重送後沒有重複的 `(attr, source)` 有效事件。
  - P01：如上。
  - 都有效。細節：第 3 列沒有比對重送前後的屬性值；重送是新增 `character_replay` 工作，不是同一筆工作被重複領取。

### 7. 復原演練
- **重跑 4/4 通過**（見上）。
- **核心表雜湊**：以 `SELECT * ORDER BY id` 轉成 JSON 再取 SHA-256，能有效偵測 10 張表的資料變化。
  - 只涵蓋資料、不涵蓋結構，users、league_memberships 也不在範圍內。
  - 建議另外比對 `pg_dump --schema-only`（排除 life 表），就像我在 2(a) 的做法。
- **無法重算的資料是否真的還原**：腳本的 `player_view_snapshot` 只比對衍生結果。我另外逐列比對後確認，在**記憶體備份還原**的做法下全部還原，包括：
  - 創角紀錄與配點（`life_characters`）、規則版本、聯盟設定、稽核、挑戰選擇、封季紀錄、參照池。
  - 報告的全部版本與 `generated_at`。
  - 卡片的置頂與已讀。
- 但稽核只有 1 筆、報告只有 v1，涵蓋面偏薄。
- **README 指令照做不可行（必修 1）**。我在自己的暫存庫照 §6.3 逐條做：
  1. `pg_dump "$DATABASE_URL"` 失敗：app 的連線字串是 `postgresql+psycopg://…`，libpq 工具不認得，要先改成 `postgresql://…`。
  2. 從 repo 根目錄執行 `alembic -c backend/alembic.ini downgrade …` 失敗，訊息是 `Path doesn't exist: app/migrations`：`script_location` 是相對於目前目錄，必須先 `cd backend`。
  3. 前兩處修正後，`psql -v ON_ERROR_STOP=1 -f backup_life_irreplaceable.sql` 在 `life_season_summaries` 失敗：`batch_id` 外鍵指向已經不存在的 `life_batches`。
     - 演練腳本是先在 Python 裡把 `batch_id` 設為 None，README 少了這一步。
     - 失敗之後，dump 檔尾的 7 個 `setval` **都沒有執行**：`life_characters_id_seq` 小於現有最大 id，**之後創角會撞主鍵**。
     - 報告歷史沒有還原，worker 會重產 v1，`generated_at` 是新的時間，舊版本永久遺失。
  - 其餘表（設定、規則、角色、稽核、挑戰選擇、封季、參照池）、屬性與卡片偏好都還原相同。
  - 另外：§6.1、§6.3 的置頂與已讀回寫只寫了註解「匯入暫存表後 UPDATE」，沒有可執行的指令。
- **O01 的五種中斷確實有製造**（讀程式）：
  - 全域開關關閉、移出試辦名單、聯盟開關關閉：用環境變數與 `cache_clear`、改設定列。
  - 產圖崩潰：把 `render_html_to_png` 換成會拋例外的函式，真實的背景工作有執行。
  - 但「停止結算程序」在中斷模式下每一步本來就不跑 worker，與其他四種沒有區別。
  - 規格 O01 的「表不存在、表被鎖」不在演練中，只由 `test_o01…` 涵蓋。README 稱「五種」，與規格的五種不同。

### 8. 告警與日誌
- **告警盤點**：位置與 README 相符。
  - `admin.py:349–355` 有 `scan_possibly_stopped`、`oldest_pending_over_threshold`、`jobs_needs_review`。
  - `:1000–1004` 的週期日誌有 `oldest_pending…`、`version_mismatch`。
  - `worker.py:211` 是 `execute_unique_conflict`；`settlement.py:166` 是 `cross_league_mismatch`。
  - 「`duplicate_award`、`tenant_anomaly` 沒有專用代碼」「`version_mismatch` 不在 overview」都正確。
- **日誌隱私檢查不足**：
  - 做法是在 stdout 與 stderr 裡找 6 個關鍵字（合成球員、合成會員、`@synth.invalid`、`roll_log`、`initial_attributes`、`before_attrs`）。
  - 但 uvicorn 以 `log_level=warning`、`access_log=False` 啟動。實際掃到的是 A 組每輪 **0 行**，B、C 組每輪 **4 行**（只有 `life_worker_cycle`）。
  - 沒有觸發任何錯誤、`failed`、`needs_review` 或重試路徑；屬性數值與挑戰目標也不在關鍵字中。
  - 「9/9 輪 0 外洩」只能說明正常週期日誌乾淨，不足以支持「日誌沒有私人內容」。
  - **建議**：再搭配一次程式靜態盤點（所有 `logger.*` 呼叫的參數），並讓工作失敗、`needs_review`、503 等路徑在 INFO 等級下跑一輪。

### 9. 報告的完整性與誠實度
- **有寫清楚的**：真實歷史資料缺口、Render 與 Supabase、排程成本與冷啟動都列在 §9.3；§3.4 也有交代本機與正式環境的差異。
- **該列而沒列，或分級不當**：
  - 必修 2 的定稿增幅：應改為「未驗證」，而不是「比例超標（低風險雜訊）」。
  - 必修 3 的多處用詞與統計。
  - 必修 1 的回退步驟。
  - 缺陷 #1（632 MB）列為「高」並歸給 T31 是對的，但數字應註明是 macOS 的 RSS 加總、偏高。
  - 缺陷 #2 的 909 毫秒：是同一條 keep-alive 連線上前一個請求的背景產圖，延後了下一個請求的處理，不是定稿本身變慢。報告有說明機制，但表格裡的「+8238.96%」容易被誤讀成定稿慢了 80 倍。
  - 合成試算的「四種出身平均成長 53.98–57.31、無單一出身遙遙領先」：每種出身只有 9 人、能力開關全開、成績是隨機生成，**不能作為平衡結論**。
    - 每角色平均約 10 場就成長約 55 點。若外推到規格 §2.x 的 15–20 場，會超過預期的 +60–90，需要用真實資料校準。
  - 36 個角色分 5 種流派，不可能「均勻分布」，屬用詞細節。

### 10. ruff 與全套：見上。

### 11. 投手 CTL 小改：已完成，複查通過
- `PITCHER_EVIDENCE_STATS["CTL"] == ("pitching.bf",)`；投手 CTL 成長、面對打席未記錄時為空。
- 比對結果：400 組隨機、依資料季分組的 400 組，**0 不一致**。
- README §3.5 已改為 16 個代碼，並提醒前端同步移除；`test_life_bl14.py` 新增了斷言；全套 705 passed 已包含這項改動。

### 必修（3 項，都是 `handoff/bl16/` 的報告或腳本，不需改產品程式）
1. **改正 README §6.3（以及 §9.2 第 3 步）的回退與還原步驟，並以腳本實際照做一次**：
   - 改用 libpq 格式的連線字串。
   - 先 `cd backend` 再執行 alembic。
   - 還原報告前，把 `batch_id` 設為 NULL（或在 dump 前另存一份把 `batch_id` 設為 NULL 的 summaries）。
   - 還原後對所有 life 表執行 `setval`。
   - 補上置頂與已讀回寫的可執行 SQL。
   - 演練 3 要改為執行**這份文件中的指令**，而不是 Python 記憶體備份。
2. **定稿增幅改標「未驗證」並重測**：每組至少 200 個樣本、排除暖機、A 與 B 交錯、B 在定稿期間有結算程序並行、保存原始樣本並附信賴區間。結論依新數字寫。
3. **報告改正**：
   - 「100 並行」改為 20 並行，或照規格重測 100 並行。
   - 「同時運作」的合計改為分別對照。
   - 不變量說明哪 4 項由資料庫唯一鍵保證；讓封季後創角真的被嘗試（保留未創角的球員），或改用產品端點。
   - §9.2 第 6、7 列改為規格原文並對應正確的測試。
   - 日誌隱私檢查補上錯誤路徑，或改寫結論的範圍。
   - 合成試算不作平衡結論。

### 細節（不阻擋）
- `handoff/bl16/` 有 5 個 ruff 未使用的 import。
- `_env.py` 建議加上 `app.db.session` 已被 import 時中止的防呆（見 2(b)）。
- 同一行程中，後續暫存庫的週期日誌會寫向第一個已刪除的庫。
- README §10 的 `run_pytest.py backend/tests` 是相對路徑，但子行程的 cwd 是暫存目錄，**照做會找不到測試**，應改用絕對路徑。
- 1000 個角色時，第一次清空積壓要 3 輪（`max_jobs=1000`）。在每 1 分鐘的排程下約 3 分鐘才全部出現，大量創角初期會超過 2 分鐘目標。

### 獨立判斷

**a. 准入評審（規格 §18）**
- **M1 小規模試辦的放行條件**是「§9.2 與 §17 的 M1 案例通過，完成權限及復原演練」。
- **已具備**：
  - §17.1 的 11 項與 §9.2 的 7 列都有有效的自動化測試（對照表要改正，但測試存在且通過，全套 705 passed）。
  - 權限演練：P01、撤銷綁定、跨聯盟。
  - 衍生資料重建、單角色事故、O01、migration 逐級降版：以腳本方式完成。
- **缺少**：
  1. §18 前一階段「影子試算」的放行條件是「至少一季獲准的歷史資料」，目前只有合成資料。依 §18 的順序，這一項應在試辦前完成，或由 Kris 明確決定豁免並記錄。
  2. §17.2 的「啟用遊戲後定稿 p95 增加不逾 10%」尚未有效量測（必修 2）。
  3. 「記錄整個容器記憶體峰值」：沒有任何 Linux 或 Render 的數字。
  4. 給維運使用的回退文件不可行（必修 1）。
- **上線前 Kris 必須做的事（依重要性）**：
  1. 修好並實際照做一次回退與還原步驟（必修 1）。正式環境第一次需要回退時，不能是第一次執行。
  2. 確認 Render Web 服務目前的記憶體曲線（見 b）。
  3. 決定影子試算：用哪一季真實資料、何時做，或明確豁免。
  4. 重測定稿增幅（必修 2）。
  5. 建立每 1 分鐘的排程工作，並在 Render 量冷啟動時間與月費（見 c）。
  6. 上線時保持 `LIFE_ENABLED=false`，部署後先只開一個試辦聯盟；migration 在非比賽時段執行，並設定 `lock_timeout`。
  7. 處理本機 `statscenter` 的事故（建議維持 0022，見 2(d)）。

**b. 組 C 的 632 MB 與 T31**
- **風險現在就已經存在**：
  - T31 已在正式環境運作：定稿後在 API 行程內，以背景工作啟動 Chromium 產圖。`render_lock` 讓它一次只跑一個，每張圖都重新啟動、關閉 Chromium。
  - 所以這個峰值與野球人生無關，**正式環境今天就會在每次定稿後出現**。
- **632 MB 不能直接拿來推斷正式環境**：
  - 它是 macOS RSS 加總（共用記憶體會重複計算）。
  - Linux headless shell 的實際占用通常較低。
  - 如果 Render 512 MB 真的會被打爆，正式環境應該已經出現 OOM 重啟。
  - 建議 Kris **先看 Render 儀表板上 Web 服務的記憶體曲線與重啟紀錄**，這是唯一可信的依據。
- **野球人生上線會不會更糟**：
  - Worker 依設計是另一個排程服務、不在 API 容器內，不增加 API 的記憶體。
  - API 本身多出的只有 life 路由與模組（本機 A 到 B 約 +14 MB，但兩組工作量不同，實際更少）。
  - 野球人生的讀取不會觸發 Chromium。
  - 所以只會小幅增加，不會改變風險等級。
  - **前提**：Worker **不可以**放進 Web 容器內執行（例如在同一容器用 `--once` 迴圈），否則會再多約 120 MB。
- **建議**：
  - 先看 Render 的實際曲線。若峰值已接近 512 MB，在野球人生上線前就處理 T31：升級容器，或把產圖移到獨立的服務或排程工作。
  - 若遠低於 512 MB，可照原計畫上線，並把「Web 服務記憶體峰值」列入試辦觀察。

**c. 結算程序的排程間隔與成本**
- **間隔**：以排程符合「95% 在 2 分鐘內」，建議**每 1 分鐘**。2 分鐘的理論餘裕只有約 4 秒，Render 容器冷啟動加上 Supabase 延遲很可能超過。
- **上線前在 Render 量三件事**：
  1. 單次 `--once` 從觸發到結束的實際時間（含冷啟動）。
  2. 上一輪還沒結束時，平台會不會重疊執行。重疊在程式上是安全的（我在 BL14a 的雙 worker 並發與這次的壓測都沒有問題），但成本會增加。
  3. 每月費用。依每月約 43,200 次執行乘以單次計費時間估算。
- 若冷啟動加上處理時間經常超過約 50 秒、或成本不合理，替代方案是改用常駐 worker（不帶 `--once`，每 20–30 秒一輪）。但這會推翻 Kris 在 2026-12-19 的決定，需要 Kris 重新決定。
- **非比賽日**：每次執行幾乎都沒有工作。可評估只在比賽日或比賽時段啟用每 1 分鐘的排程、其他時間每 10 分鐘，但這會讓補登與改判變慢，需要 Kris 取捨。

### 沒有驗證的部分
- 沒有自己重跑 `bench_abc.py`、`bench_scale_concurrency.py` 全程（量測時間長，且本機負載會影響數字）；只讀程式碼、分析原始結果，並以 60 秒的破壞測試驗證不變量。
- 100 並行讀取沒有重測。
- 新舊季並存只讀了結果與程式碼。
- 沒有連正式環境，也沒有讀 `backend/.env`。
- 對既有資料庫只做唯讀查詢。

## BL16 — 審查 2

**結果：FAIL。必修 2 項，都是 `handoff/bl16/` 的文件或腳本小改，各約幾行，不需改產品程式。**

依這次的標準，必修只限「會讓 Kris 照做出錯」的問題：
1. 照 README 的前置條件執行回退或重建時，最後一步會成功結束（rc=0），實際上什麼都沒做。
2. 100 並行缺陷的根因與修法 (b) 寫錯了：照建議限制執行緒，問題**不會消失**。

其餘都已如實改正，數字與結論現在可信：
- 回退腳本：照驗收時的環境實跑，逐列完全還原。
- 定稿增幅：統計方法合理，「無法判定」恰當。
- 不變量：分成兩類，並加上破壞自我驗證，有效。
- §9.2 對照、記憶體、日誌盤點、合成試算：都已改正。

### 實跑指令與結果
- **ruff**：`backend/app`、`tests`、`handoff/bl16` 全部通過（上次 `handoff/bl16` 的 5 個未使用 import 已清除）。
- **後端全套**：**705 passed、0 failed**，249 秒。在 `statscenter_rv_bl16_*` 暫存庫跑，pytest 設總時限。
- **產品程式**：20:25（CTL 小改）之後 `backend/app`、`backend/tests` 都沒有變動；`frontend/src` 的 3 個檔案是 sc-coder 的工作。
- **我的實驗**（腳本都在 `/private/tmp/claude-501/s/169030549867/scratchpad/bl16/`）：

  | 實驗 | 腳本 | 結果 |
  |---|---|---|
  | 回退腳本，兩種環境 | `rb_flow.sh` | 見必修 1 |
  | 復原演練重跑 | `run_recovery.py`，只把前綴改成 `statscenter_rv_bl16_`，結果寫到 scratch | 4/4 通過 |
  | 100 並行重現 | `rv_conc_reads.py`，用我自己的 uvicorn 啟動器 `rv_uv.py`（可覆寫連線池或限制執行緒；只在 scratch，不改產品） | 見 (3) |

- **環境**：
  - 我建的暫存庫結束時殘留 0。
  - 有一個 `--threads 15` 的 uvicorn 因死鎖無法正常結束，我已 SIGKILL，它的庫也已刪除；目前沒有我啟動的行程。
  - 四個既有庫的版本不變，只做唯讀查詢；`git diff --cached` 是空的。
- **golden 圖片**：`fixtures/golden/01_standard_7inning_game/scoreboard.png` 與 `06_walkoff_game/scoreboard.png` 在我跑全套測試時又被改寫。依指示沒有還原。

### 複審項目

**(1) 必修 1：回退與還原**
- **腳本與 README 一致**：§6.3 的展開指令與 `rollback_0022_to_0017.sh` 逐字對應。上次的六點都改了：
  - 連線字串轉成 libpq 格式；alembic 先 `cd backend`。
  - 報告歷史以 `batch_id=NULL` 的 CSV 備份。
  - 7 張表都 `setval`。
  - 偏好改用可執行的 SQL 回寫。
  - 演練 3 改為實際執行這支腳本。
- **重跑演練**：4/4 通過。我另外逐列比對：
  - 7 張無法重算的表（稽核 2 筆）都相同。
  - 報告完整歷史 13 筆（含 v2 與原始 `generated_at`、`content`）都相同。
- **自己照腳本做（以 `LIFE_ENABLED=true` 加試辦名單，與演練相同）**：在我的暫存庫逐步執行 `backup` → 5 次 `downgrade-step` → `upgrade-head` → `restore` → `replay-and-restore-prefs`。
  - 每一步 rc=0。
  - 卡片 72 張重建，置頂與已讀回寫。
  - 7 張表、報告、屬性、徽章、偏好、sequence **全部相同**。
- **但照 README 寫的前置條件做，會出錯（必修 1）**：
  - §6.3 第一行寫「前置：停用 Worker 排程、**設 `LIFE_ENABLED=false`**」，§9.2 的第 1 步止血也是關閉開關。
  - 但最後一步 `replay-and-restore-prefs` 會執行 `worker --once`，而全域開關關閉時 worker 什麼都不做（設計 §7.4）。
  - 我以 `LIFE_ENABLED=false` 照做：
    - 每一步都是 **rc=0**，最後一步輸出 `UPDATE 0`。
    - 結果卡片 0 張、置頂 0 筆，屬性、徽章、偏好都與降版前不同。
  - 腳本沒有任何警告。之後重新開啟開關，worker 會重建卡片，但**置頂與已讀不會回來**；只有保留了 `card_prefs.csv` 並手動重跑這一步，才救得回來。
  - 演練之所以通過，是因為 `recovery_drill.py` 給腳本的環境是 `life_enabled=True` 與試辦名單（`recovery_drill.py:629–633`），與 README 寫給 Kris 的前置條件相反。
  - §6.1 與 §9.2 第 2 步（清空衍生表後跑 `worker --once`）也有同樣問題：先照第 1 步止血關閉開關，第 2 步就不會有作用。
- **Kris 照做需要的前提，README 沒有寫清楚**（細節，與必修 1 一併補即可）：
  - 執行地點：腳本預設使用 `backend/.venv/bin/alembic` 與 `python`，應在本機 repo 執行並連到正式庫；Render 的容器裡沒有 `.venv`。
  - 本機要有 `pg_dump`、`psql`，且主版本**不可低於** Supabase 伺服器的版本，否則 `pg_dump` 會拒絕執行。
  - 連 Supabase 要用直連或 session pooler；transaction pooler（6543 埠）不適合 `pg_dump`。
  - 需要有 DDL 權限的帳號。

**(2) 必修 2：定稿增幅**
- **方法合理**：
  - A、B 各 3 個區塊，每區塊 70 個有效樣本，總計 210 + 210。
  - 每區塊排除前 5 次暖機；順序 AB / BA 交錯。
  - 原始樣本存在 `results_finalize_ab.json`。
  - Bootstrap 5000 次，算 p95 增幅的 95% 信賴區間。
- **B 的結算程序**：每區塊在定稿前 0.15 秒啟動一次真實的 `worker --once`。我量到 import 約 0.33 秒，區塊約 0.75 秒，所以約一半的時間與結算程序的資料庫工作重疊，負載偏輕。但正式環境是每 1 分鐘跑一次，這樣的負載不算低估太多。
- **配對結果很一致**：交錯的 3 對區塊 p50 增幅分別是 +7.6%、+7.8%、+7.9%。p95 分別是 +9.6%、+6.9%、+5.5%。
- **判斷**：
  - 點估計 +6.76%，CI [+2.79%, +13.85%] 跨過 10%，標「無法判定」恰當，README §1、§3.1、§8 #3、清單第 5 項都如實呈現。
  - 補充一點：各區塊整體有往上漂移（A 7.9 → 9.2 → 9.8 毫秒），bootstrap 把漂移也當成雜訊混在一起。若改用配對差估計，區間會更窄，但結論不變。
  - 配對結果一致，說明本機確實有約 7–8% 的實際增加（結算程序與定稿共用 CPU 與資料庫），**不是雜訊**。到 Render 與 Supabase 上要重點觀察資料庫端的競爭。

**(3) 100 並行全部逾時：獨立確認，結論如下**

我在自己的暫存庫實測：
- 單一 uvicorn，產品預設連線池 5 + 10，`report_image` 改為 no-op。
- 讀取 `GET /api/v1/games/{id}`（核心端點）與 `/life/me`、卡片列表。

| 情境 | 結果 |
|---|---|
| **野球人生關閉**，核心端點，30、45、60、80 並行 | 全部 200，p95 54–125 毫秒 |
| **野球人生關閉**，核心端點，100 並行 | 34 成功、**65 個 45 秒逾時**、1 個 500；伺服器記錄 `QueuePool limit of size 5 overflow 10 reached … timeout 30` |
| 野球人生開啟，`/life/me`、卡片列表，100 並行 | 同樣死鎖（逾時 81、86 個） |
| 核心，100 並行，連線池改為 **50 + 10** | **全部 200，p95 167 毫秒** |
| 核心，100 並行，預設連線池，限制 AnyIO 執行緒為 **15** 或 **10** | **仍然死鎖**（逾時 98、95 個），伺服器關不掉，需要 SIGKILL |

- **可重現**：是。
- **是既有核心問題，不是野球人生造成**：關閉野球人生時，核心端點就會發生；野球人生只是增加了讀取的端點與流量。
- **根因只說對一半**：
  - 「連線池太小、出現連線池飢餓而死鎖」正確：加大連線池就消失。
  - 但 README 說「並行 ≥ 40 就會發生」不對：45、60、80 都正常，100 才死鎖。門檻與請求同時到達的程度有關，不是固定的 40。
  - 更準確的機制：
    - 一個請求在驗證身分時就取走一條連線，並持有到 `get_db` 收尾才歸還。
    - 期間這個請求要多次排隊等執行緒。
    - 若同時有超過 15 個請求「持有連線、正在等執行緒」，而所有執行緒又都卡在等連線，就互相卡死，直到 30 秒連線池逾時。
  - 所以**限制執行緒數不能解決**：持有連線的請求數，不受執行緒數限制。我的實測也證實了這一點。README §8 #1 的修法 (b)「限制 AnyIO 執行緒池」與上線清單第 1 項「確保最大執行緒數不超過連線池」**照做會修不好（必修 2）**。`--limit-concurrency` 我沒有實測。
- **正式環境的風險**：
  - 部署設定（`render.yaml`、`Dockerfile`）是單一 uvicorn、沒有 worker 參數，連線池用預設值，與本機相同，所以正式環境**現在就有這個缺陷**。
  - 正式環境連到 Supabase 的每次查詢延遲較高，每個請求持有連線的時間更長，同樣流量下更容易觸發。
  - 但要有接近 100 個請求同時在處理中，才會穩定觸發，單一小聯盟的正常流量很難達到。可能的觸發情境：
    - 戰報連結在群組被大量同時打開。
    - 前端一頁同時發出多支請求，又剛好很多人同時開頁。
    - 爬蟲。
  - 一旦觸發，**全站所有端點**會卡住約 30 秒，之後回 500，再自行恢復。
  - Supabase 的連線上限依方案而定（小方案的直連上限通常只有幾十條），我沒有連正式環境，**目前方案與 `DATABASE_URL` 用的是直連或 pooler 需要 Kris 確認**。
- **建議**：
  1. 連線池改成可用環境變數設定，例如 `pool_size=10`、`max_overflow=30`，讓上限不低於 AnyIO 預設的 40 條執行緒。總數要配合 Supabase 的連線上限，並扣掉 worker 與其他用途。這是目前唯一經實測有效的方向。
  2. `pool_timeout` 縮短（例如 10 秒），縮短全站卡住的時間。
  3. 評估 uvicorn `--limit-concurrency`，讓超量請求快速回 503，而不是一起卡住。這個需要實測。
  4. 修完後用 `bench_finalize_ab_and_reads100.py --skip-ab` 重測 100 並行。
- **是否必須在試辦前處理**：
  - 試辦規模（單一聯盟、幾十名玩家）觸發機率低，而且這是既有核心問題，不屬於 BL16、也不必阻擋野球人生試辦。
  - 但它影響全站，修改只是一個設定加一次壓測，**建議在試辦前處理**，由 Kris 決定。
- **規格 §17.2 的「100 次並行回顧讀取」**：README §1、§3.2、§8 #1 都**如實標為未達標**。

**(4) 必修 3 其餘各點**
- **記憶體**：已改為分別對照 400 MB，並寫明 macOS RSS 加總偏高、不能直接推斷 Linux。
- **不變量**：
  - 已分成「資料庫保證」4 項與「主動驗證」6 項。
  - 封季後會改用另一批從未創角的球員反覆嘗試，產品的 `check_can_create` 實際擋下 72103 次。
  - **破壞自我驗證有效**：同一流程只拿掉這個檢查的呼叫，20 秒內抓到 8 個封季後新建的角色，兩項不變量都轉為 false。這與我上次的破壞測試方向相同，現在能抓到了。
  - 細節：被擋下後 `continue` 會略過 sleep，形成高頻迴圈，所以次數很大。
- **§4.3 已寫明驗證範圍**：定稿、重開與選挑戰是資料庫層的模擬；端點的 409 由 BL13、BL14 的測試涵蓋。
- **§9.2 第 6、7 列**：已改為規格原文。
- **日誌**：
  - `audit_log_privacy.py` 靜態盤點 life 模組 15 處 logger 呼叫，沒有可疑參數。
  - 動態觸發了 `needs_review`、等鎖逾時、401、403、404、422、503 等路徑，總共只產生 4 行日誌，這也說明錯誤路徑本身幾乎不寫日誌。
  - 範圍只限 life 模組，README 已寫明。
- **合成試算**：已改為不作平衡結論。

**(5) 細節與 `_env.py` 的新防呆**
- **import 時的檢查**：若外部的 `DATABASE_URL` 不是本機的 `statscenter_bl16_*`，或 `app.db.session` 已被載入且指向非暫存庫，就中止。有效。
- **重新綁定 engine 不會連到別的庫**：
  - 只在 `isolated_temp_db` 內、確認 `get_settings()` 等於本次暫存庫之後，才以**本次的 `db_url`** 建立新 engine，並 `SessionLocal.configure(bind=…)`。
  - 結束時會 `dispose`。
  - 曾以 `from app.db.session import engine` 取得舊 engine 的模組，仍會指向上一個（已刪除的）暫存庫，只會連線失敗，不會連到既有資料庫。
  - `worker.py` 引用的是同一個 `SessionLocal` 物件，會跟著重新綁定。
- **其他細節**：
  - ruff：已清。
  - README 路徑：已改為絕對路徑。
  - 1000 個角色初期積壓：已寫入 §3.3、§4.1。
  - 我上次的獨立判斷 a、b、c：已整合進 README。

**(6) 報告整體**
- 除了必修 1、2 兩處，數字與結論現在對得上量測：
  - 「無法判定」「未達標」「本機下限」「macOS RSS 偏高」「模擬交易」都如實標示。
  - 准入評審沒有把影子試算（§18「至少一季獲准的歷史資料」）寫成已滿足。
- **上線前清單**：還要補兩點：
  1. 回退與重建時，結算程序那一步必須在開啟開關的狀態下執行（必修 1）。
  2. 回退的工具與版本前提（見 (1)）。

**(7) ruff、全套**：見上。

### 必修（2 項）
1. **回退與重建的開關狀態**：
   - README §6.1、§6.3、§9.2，以及 `rollback_0022_to_0017.sh replay-and-restore-prefs`，都要寫明並保證：重播的那一步要以 `LIFE_ENABLED=true`、`LIFE_PILOT_LEAGUE_IDS` 包含該聯盟執行。例如只對這個指令臨時設定這兩個值；聯盟開關可維持關閉，讓玩家仍看不到。
   - 腳本要在 worker 沒有處理任何工作、卡片數為 0，或 `UPDATE` 筆數少於 `card_prefs.csv` 的列數時，**以非 0 結束並提示**，不可靜默成功。
   - 演練 3 要改用 README 寫的前置條件執行。
2. **100 並行缺陷的根因與修法**：
   - README §3.2、§8 #1、上線清單第 1 項要改正：
     - 不是「並行 ≥ 40 必定發生」。
     - 「限制執行緒數不超過連線池」實測無效，要刪掉或標為無效。
     - 已驗證有效的方向是調高連線池（加上 `pool_timeout`）。`--limit-concurrency` 註明待測。
   - 並註明這個問題在野球人生關閉時同樣會發生（我的實測），屬既有核心問題。

### 細節（不阻擋）
- 回退的前提：執行地點、本機 `pg_dump` 與 `psql` 的版本、Supabase 的連線方式、帳號權限，要寫進 README（見 (1)）。
- B 組結算程序與定稿只重疊約一半；p95 可補一個配對差的估計。
- 創角迴圈被擋下後沒有 sleep。
- 日誌盤點只涵蓋 life 模組；核心例外處理器的日誌不在範圍內。

### 給 Kris 的判斷摘要（連線池缺陷）
- 這是**既有的全站問題**：關閉野球人生、只打核心端點，就能穩定重現。正式環境的部署設定與本機相同。
- 觸發需要約 100 個請求同時在處理中。一旦觸發，全站卡住約 30 秒後自行恢復。
- 已驗證的修法是加大連線池；限制執行緒數無效。
- 建議在試辦前花少量時間處理：調整連線池設定並配合 Supabase 的連線上限，再重測。

### 沒有驗證的部分
- `--limit-concurrency` 沒有實測。
- Supabase 目前的方案與連線方式，沒有連正式環境，無法確認。
- 沒有重跑 A/B 定稿量測與 3 分鐘並發的全程；只分析了原始樣本與程式。

## BL16 — 審查 3

**結果：PASS。沒有必修。** 審查 2 的兩項必修都已改正，我照 README 實跑過，也和我的實測數據對照過。剩下的都是細節，不影響結論，Kris 照做也不會出錯。

### 實跑指令與結果
- **ruff**：`backend/app`、`backend/tests`、`handoff/bl16` 全部通過。
- **產品程式**：以修改時間確認，`backend/app` 與 `backend/tests` 在 20:25 之後沒有任何檔案變動（0 個）。依指示，這次**沒有重跑後端全套**；審查 2 的結果是 705 passed。
- **我的實驗**：都在我自建的 `statscenter_rv_bl16_*` 暫存庫進行，從 repo 根目錄執行 README 的指令。腳本在 `/private/tmp/claude-501/s/169030549867/scratchpad/bl16/`：
  - `rb3_flow.sh`：兩種止血情境（A、B）
  - `run_recovery.py`：重跑演練，前綴改為 `statscenter_rv_bl16_`，結果寫到 scratch
  - `rv_conc_reads.py`：連線池 10+30 的驗證
- **環境**：
  - 我建的暫存庫結束時殘留 0，也沒有我啟動的行程。
  - 四個既有庫只做唯讀查詢，版本不變（statscenter=0022，其餘三個=0017）。
  - `git diff --cached` 是空的。
- **golden 圖片**：這一輪沒有跑會改寫 golden 的測試。`fixtures/golden` 目前沒有未提交的變更；審查 2 時被改寫的兩張圖，已經由別人還原，不是我。

### (1) 照 README 的前置條件完整回退與還原
- **情境 A：用總開關止血**
  - 步驟：Web 與腳本環境都設 `LIFE_ENABLED=false`、`LIFE_PILOT_LEAGUE_IDS=""` → `backup` → 5 次 `downgrade-step` → `upgrade-head` → `restore`，每一步 rc=0。
  - 最後一步依 §6.3，**只對這個指令**臨時帶 `LIFE_ENABLED=true LIFE_PILOT_LEAGUE_IDS=<id>`。
  - 結果：rc=0，`jobs_processed=19, cards=72, prefs_restored=1/1`。
  - 與備份前的快照比對，以下**全部相同**：7 張不可重算表、報告完整歷史、屬性、徽章、置頂與已讀、sequence。
- **情境 B：先關閉聯盟開關才備份**（§9.2 第 1 步提供的另一種止血方式）
  - 帶了開關仍以 **rc=4** 擋下，提示「暫時開啟目標聯盟、重播完再關回」。
  - 我照提示用 SQL 把 `life_league_settings.enabled` 設為 true，重播成功（rc=0）；再關回 false。
  - 最終結果與快照全部相同，聯盟開關也回到關閉。
- **反向防呆（我上次失敗的情境）**

  | 情境 | 結果 |
  |---|---|
  | 不帶開關 | **rc=3**，訊息清楚寫出正確的指令格式 |
  | 試辦名單漏列目標聯盟 | 情境 A：**rc=5**；情境 B（資料庫沒有任何聯盟開啟）：rc=4 |

  兩者都不再靜默成功。
- **防呆不會誤擋正常流程**：兩個情境的正確流程都通過。演練重跑也 4/4 通過：
  - 演練 3 已改用總開關關閉的前置條件（`precondition_env_life_enabled=false`）。
  - 反向測試得到 rc=3、rc=5。
  - 7 張表與 13 筆報告歷史逐列相同。
- **聯盟開關要不要開：sc-coder2 對，我在審查 2 的建議錯了**
  - 結算程序的 `eligible_league_ids`（`settlement.py:171`）要求總開關、試辦名單、**聯盟開關**三層都通過。我上次說「聯盟開關可維持關閉」並不正確。
  - **玩家在這段期間看不到東西**：
    - 整個 `/life` 路由由 Web 程序自己的 `LIFE_ENABLED` 把關（`require_life_enabled` 回 404）。
    - 核心程式除了 `main.py` 與 `models/__init__.py`，沒有讀取 life 的資料（`games.py`、`refresh_tokens.py` 只是 docstring 裡出現 "lifecycle" 這個字）。
    - 所以只要線上 Web 維持 `LIFE_ENABLED=false`，暫時開啟資料庫裡的聯盟開關，玩家和管理員都看不到任何內容。
  - **文件的指示安全可行**：§6.3 前提第 5 點與腳本的 rc=4 訊息，都要求「Web 維持關閉的前提下才暫時開啟、重播完關回」，順序正確。

### (2) README 與腳本一致
- **一致**：
  - §6.3 的指令與 `rollback_0022_to_0017.sh` 逐字對應，包括第 4 步只對單一指令帶開關的寫法。
  - 腳本開頭的執行前提、§6.3 前提 1–5、§9.1 第 3 項、§9.2 第 2、3 步，彼此一致。
  - 我在審查 2 列出的回退前提都已寫入：在本機 repo 執行、本機 `pg_dump` 與 `psql` 的主版本不低於伺服器、Supabase 用直連或 session pooler、帳號有 DDL 權限。

### (3) 必修 2 的文字與我的實測一致
§1.1、§1.2、§3.2、§8 #1、§9.1 第 1 項都已改寫：
- 不再說「≥ 40 必定發生」：寫明 45、60、80 並行正常，接近 100 才觸發。
- 死鎖機制：「驗證身分時取得連線、持有到收尾」，與我的分析相同。
- 「限制執行緒數無效」：引用我實測的 98、95 個逾時。
- 野球人生關閉時核心端點同樣死鎖：引用我的 65 逾時加 1 個 500。
- 加大連線池（50+10）有效。
- `--limit-concurrency` 標為未實測。

**補測**：README 建議的設定是 `pool_size=10, max_overflow=30`（上限 40），而我在審查 2 只驗證過 60。這次補測 10+30：

| 端點 | 並行數 | 結果 |
|---|---|---|
| 核心 | 100（兩輪） | 都是全部 200，p95 175、164 毫秒 |
| 核心 | 150 | 全部 200，p95 240 毫秒 |
| `/life/me` | 100 | 全部 200，p95 546 毫秒 |

所以 README 建議的數值在本機有效。

### (4) 細節
- **配對差估計**：§3.1 已補上。3 對區塊的 p50 平均 +7.82%（CI [+6.50%, +9.23%]），p95 平均 +7.29%（CI [-1.06%, +21.64%]），並寫明重疊約一半。「無法判定」維持不變，合理。
- **創角迴圈 sleep**：擋下後已加 `time.sleep(0.15)`。
- **日誌盤點範圍**：§7 已聲明只涵蓋 `backend/app/life/`，核心例外處理器、uvicorn 堆疊、慢查詢都不在範圍內。
- **回退前提**：見 (2)。

### 細節（不阻擋，供下輪順手補）
- **重播成功後重跑會被誤擋**：同一個 `replay-and-restore-prefs` 在成功後再跑一次，會以 rc=5 結束，訊息說「請檢查試辦名單或聯盟開關」，這會誤導（實測兩個情境都是如此）。
  - 資料本身已正確，所以不算照做出錯。
  - 但若第一次因為積壓超過 1000 筆（`max_jobs`）而以 rc=8 結束、Kris 再跑一次，這一輪會處理剩下的工作，不受影響。只有「全部都已處理完卻又重跑」才會看到這個誤導的訊息。建議在訊息中補一句「若已成功執行過，可忽略」。
- **沒有附上暫時開關聯盟的 SQL**：§6.3 前提 5 和 rc=4 訊息要求暫時開啟聯盟開關，但沒有附上可照做的語句。因為 Web 關閉時管理介面是 404，只能用 SQL。建議補：
  - `UPDATE life_league_settings SET enabled=true WHERE league_id=<id>;`
  - 重播完再改回 false。
  - 並註明直接用 SQL 修改不會留下 `life_audit` 紀錄。
- **§6.1 的手動流程沒有回寫筆數檢查**：只有一行查卡片數的 SELECT，置頂與已讀的 UPDATE 也沒有和 csv 的列數比對，也不像腳本會在失敗時中止。若要同樣嚴謹，可以改用腳本，或加一行列數比對。
- **pool_timeout 寫成「已驗證」**：§3.2 與 §8 #1 把「縮短 `pool_timeout`」和加大連線池並列在「已驗證有效修法」，但我只驗證了連線池大小，`pool_timeout` 沒有實測。它的作用是縮短卡住的時間，不是避免死鎖。另外，10+30 是本機數據；正式環境連 Supabase 時每個請求持有連線較久，修完仍須在預備環境重測（§9.1 第 1 項已寫）。
- **並發結果檔是舊版**：`results_scale_concurrency.json` 的時間是 21:00，早於 21:25 創角迴圈加 sleep 的修改，所以「擋下 72103 次」是舊版腳本的結果。加了 sleep 只會讓次數變少，不影響任何不變量的結論。

### 結論
- 回退腳本照 README 的前置條件在兩種止血情境下都能完整還原；沒有帶開關或名單漏列時，都會以非 0 結束並給出正確提示。
- 聯盟開關的處理以 sc-coder2 的版本為準。
- 100 並行的根因、修法與「既有核心問題」的定位，都與我的實測一致。
- **BL16 審查通過（PASS）。**


## BL14b — 審查 1 補充 2

**結果：PASS**

發現：嚴重 0、重要 0、細節 0

前端已正確同步後端 `evidence_stats` 白名單（18 → 16，移除 `pitching.bb` 與 `pitching.h`），舊報告安全略過與對照測試皆有效，無多餘檔案改動。

### 實跑指令與結果
- `cd frontend && npx tsc -b && npx eslint .` → **通過**（`tsc rc=0`、`eslint rc=0`、0 errors、6 個既有檔 warnings）。
- `cd frontend && npx vitest run && npm run build` → **35 檔、354 passed（354）**（6.99s）、`vite build` **成功**（2.07s，`rc=0`）。

### 逐項確認
1. **對照表與契約／後端完全相等**：`frontend/src/life/seasonCodes.ts:45-62` 的 `EVIDENCE_STATS` 正好 16 個代碼（打者 12、投手 4：`pitching_appearances`、`pitching.outs`、`pitching.bf`、`pitching.so`），與 `handoff/bl14a/README.md` §3.5 及 `backend/app/life/template_match.py:69-108` 的 `ALL_EVIDENCE_STAT_CODES`、`BATTER_EVIDENCE_STATS`、`PITCHER_EVIDENCE_STATS`（`CTL` 僅 `pitching.bf`）逐項一致。
2. **對照測試有效**：`frontend/src/life/seasonCodes.test.ts:174-202` 同時對 README §3.5 表格與後端 `template_match.py` 三個白名單常數做完全相等與 `side` 比對，並明確斷言 `batting.e`、`batting.position_codes`、`pitching.bb`、`pitching.h` 不在表內；任增刪一代碼皆會失敗。
3. **舊報告安全略過與投手依據顯示合理**：`reportView.ts:31-39` 對不在 `EVIDENCE_STATS` 的代碼直接回空陣列略過；`LifeSeasons.test.tsx:397-426` 已針對舊報告同時帶 `pitching.bb`、`pitching.h`（且聯盟有記錄、值非 0）驗證畫面僅顯示「對應的球季紀錄：投球局數 10 又 1/3 局、投球出賽 5 場、奪三振 12」，不顯示四壞／被安打、不露出 `pitching.` 原始代碼、不出錯；`LifeSeasons.test.tsx:346-367` 也同步將夾具改用 `pitching.bf`（未記錄時僅列奪三振）。
4. **改動範圍乾淨**：確認近期改動僅為 `frontend/src/life/seasonCodes.ts`、`seasonCodes.test.ts`、`frontend/src/pages/life/LifeSeasons.test.tsx`、`handoff/bl14b/README.md` 與 `handoff/bl14b/frontend-checks.log`，無其他前端檔案被動到。
5. **硬性限制**：僅追加 `handoff/REVIEW.md`，未啟動後端、未動程式碼與 git 狀態。



## T32 — 審查 1

**結果：PASS**

發現：嚴重 0、重要 0、細節 3

資料庫名額閘門（`DbGate` + 純 ASGI `DbGateMiddleware`）與可設定連線池實作乾淨、最小且結構正確，獨立實測證實已消除「`get_db` 持有連線等 AnyIO 執行緒、執行緒等連線池」的互等死鎖；300 並行與持續 200 req/s 壓測皆穩定零錯誤、無名額洩漏、既有行為與低並行延遲不退步。未達 FAIL 門檻，但有 3 項細節與上線前須注意的前端 503／Supabase 上限事項請追蹤。

### 審查範圍
- 產品程式：`backend/app/core/db_gate.py`（新檔）、`backend/app/core/config.py`、`backend/app/db/session.py`、`backend/app/main.py`
- 測試：`backend/tests/test_db_gate.py`（26 測例）、`backend/tests/test_db_pool_settings.py`（15 測例）
- 報告與量測：`handoff/t32/`（`README.md`、`results_gate.json`、`results_pool.json`、`bench_gate.py`、`bench_pool.py`、`uvicorn_entry.py`、`_env.py`）
- 另讀前端 API 用戶端以評估 503 行為：`frontend/src/api/client.ts`、`frontend/src/life/errors.ts`、`frontend/src/main.tsx`

### 實跑指令與結果
1. **後端靜態檢查與全套測試**（隔離暫存目錄、空 cwd 不讀 `backend/.env`、專用暫存庫 `statscenter_rv_t32_py_20261219223955_47144`、`STORAGE_BACKEND=local`、`timeout 480`）：
   - `ruff check app tests` → **`All checks passed!`**（`rc=0`）
   - `pytest -q` → **`746 passed, 1 warning in 252.79s`**（`rc=0`，跑完已 `DROP DATABASE`）。
   - **Golden PNG 註記**：執行 pytest 後 `fixtures/golden/01_standard_7inning_game/scoreboard.png` 與 `fixtures/golden/06_walkoff_game/scoreboard.png` 有未暫存改動（既有 golden 測試輸出；依審查硬性限制不執行 `git checkout` 還原）。
2. **獨立對抗式真實 `uvicorn` 實驗**（自寫 `rv_t32_experiments.py` + `rv_t32_exp3_followup.py`，隔離暫存庫 `statscenter_rv_t32_exp_*` 與 `statscenter_rv_t32_exp3_*`，跑完均已 `DROP DATABASE` 並確認零殘留）：
   - **EXP 1（死鎖重現 vs 新預設）**：
     - 閘門關閉＋舊設定（`5+10`、`pool_timeout=5s`、`LIFE_ENABLED=false`），核心 `GET /api/v1/games/1` 100 並行 preconnect barrier → **20 個 200、80 個 500**（wall 10.226s、失敗 5,090–10,164ms，兩波 40 執行緒死鎖，100% 獨立重現）。
     - 新預設（閘門開啟、`10+30`、`R=2` → 名額 `38`、`wait_timeout=10s`、`LIFE_ENABLED=false`）：
       - 100 並行：**100/100 × 200**（p50 97.5ms、p95 136.7ms、max 138.8ms、wall 0.198s）
       - 150 並行：**150/150 × 200**（p50 107.6ms、p95 167.9ms、max 172.3ms、wall 0.266s）
       - 300 並行：**300/300 × 200**（p50 192.4ms、p95 327.6ms、max 346.2ms、wall 0.524s）
       - 結束後 `in_use=0, waiting=0, queue_len=0`。
   - **EXP 2（全新 TCP、分批到達、持續負載）**：
     - 全新 TCP（不先建連線）：50 並行 **50/50 × 200**（p95 61.8ms）；100 並行 **100/100 × 200**（p95 120.0ms）。
     - 分批到達（5 波 × 60 並行、間隔 50ms，共 300 請求）：**300/300 × 200**。
     - 持續負載（200 req/s 連續 30s，實測 199.9 rps、共 6,000 請求）：**6,000/6,000 × 200**（p50 3.5ms、p95 5.3ms、p99 6.8ms、max 38.8ms、Postgres 連線峰值 **10 條**、0 錯誤、`in_use=0`）。
   - **EXP 3（`BackgroundTasks` 第二條 session 最壞情況：`R=0` 自我死鎖 vs `R=2`）**：
     - **EXP 3a**（`pool=4+0, R=0, limit=4, pool_timeout=1.5s`，4 筆同時進來且 `BackgroundTasks` 開第二條 `SessionLocal()`）：HTTP 回 200 後，**4/4 背景工作全部自我死鎖逾時**（`TimeoutError: QueuePool limit of size 4 overflow 0 reached`，1505ms），證明 `get_db` 在 `BackgroundTasks` 期間仍持有連線、生產環境絕不可設 `R=0`；逾時後名額仍歸零（`in_use=0`）。
     - **EXP 3b**（`pool=4+0, R=2, limit=2, pool_timeout=1.5s`，同樣 4 筆）：**4/4 背景工作成功**（103–105ms），`in_use=0`。
     - **EXP 3d**（`pool=6+0, R=2, limit=4`，同時 **4 筆 > R=2** 序列化背景工作）：**4/4 成功**（153 / 305 / 458 / 610ms），證明只要 $R \ge 1$ 且單次產圖短於 `DB_POOL_TIMEOUT`，即便同時定稿數超過 $R$ 也不會形成死鎖。
     - **EXP 3e**（`pool=6+4, R=2, limit=8`，5 筆同時序列化 250ms 背景產圖＋20 筆並行讀取）：產圖期間 `in_use=5`，**20/20 讀取全 200**、**5/5 背景工作成功**、結束後 `in_use=0`。
   - **EXP 4（503、CORS、`no-store`、`/health`、`OPTIONS`、排隊中斷線）**：
     - 閘門全滿（`limit=2`、600ms 慢查詢、`wait_timeout=0.2s`）：`GET /api/v1/health` **200（3.5ms）**；`OPTIONS /api/v1/games/1` **200（3.0ms，含 CORS）**；核心端點 **503**（`{"detail":"Server is busy, please retry shortly","code":"server_busy"}`、`Retry-After: 1`、`Access-Control-Allow-Origin: http://localhost:5173`）；`/api/v1/life/_rv_slow` **503**（同上＋`Cache-Control: private, no-store`）。
     - **EXP 4b（排隊中用戶端斷線）**：`limit=1` 滿載時第 2 個請求排隊（`waiting=1`），60ms 時強關 TCP socket → 槽位空出後伺服器仍執行一次（`echo_count: 0 -> 1`），並於 `finally` 歸還（`in_use=0, waiting=0, queue_len=0`）。
   - **EXP 5（串流不緩衝、混合洩漏壓測、開關一致、低並行開銷）**：
     - 串流 5 段（每段 60ms）抵達時間：`[56.6, 117.6, 178.7, 239.9, 301.5] ms` → 證實純 ASGI 零緩衝。
     - 90 筆並行混合（200 / 401 / 404 / 422 / 未處理 500 / 串流 / 1MB 上傳 / `BackgroundTasks` / 10 次中途強關 socket）→ 結束後 `in_use=0, waiting=0, queue_len=0`。
     - 14 個真實端點比對（閘門開 vs 關：`health`、登入成功／失敗、`refresh` 缺／帶 `X-Requested-With`、`me` 有／無驗證、`games` 200／404、`public/leagues/{slug}`、`invitations` 404、`boxscore.xlsx`、`/api/v1/life/me`、`OPTIONS`、`logout`）→ **`parity_mismatches = {}`**（0 差異）。
     - 60 次依序讀取：閘門關 p50 1.61ms / p95 1.90ms vs 閘門開 p50 1.59ms / p95 1.83ms（無可量測退步）。

### 驗收條件逐項判定（1–12）
1. **正確性與機制（通過）**：`DbGate`（`backend/app/core/db_gate.py:33-85`）以 `deque[asyncio.Future]` 實作 FIFO，並妥善處理逾時／取消與交接競態（`if fut.done() and not fut.cancelled(): self.release()`）。對所有單 session 請求，因 $G = P - R < P$，即使 $G > 40$（AnyIO 執行緒池上限），進入閘門的請求都能直接取得連線而不阻塞執行緒，數學上消除了「執行緒等連線池 ↔ 連線等執行緒」互等。全站盤點 `SessionLocal` 與 `BackgroundTasks`：HTTP 請求路徑僅 `games.py:670` 的 `finalize_game` → `report_image.generate_report_image_job` 會另開第二條 session，由 `DB_GATE_RESERVED_CONNECTIONS=2` 覆蓋（EXP 3a/3b/3d 驗證）。無效設定（`db_gate_limit < 1`）在啟動時即丟 `ValidationError`（`config.py:79-85`）。
2. **真實 `uvicorn` 獨立重現（通過）**：EXP 1 & EXP 2 獨立重現閘門關死鎖、閘門開 100／150／300 全 200、全新 TCP（50／100）、分批（5×60）與持續 200 req/s × 30s 全 200。`sc-coder` 先用 `/health` 建 keep-alive 再 Barrier 同時送出，是為了避開 macOS `kern.ipc.somaxconn=128` 截斷連線，並**沒有**掩蓋伺服器問題——反而讓到達更集中、比真實連線更嚴格。
3. **排隊、503 與前端行為（後端通過；前端發現風險，依規定只記錄不修）**：
   - 後端 503 格式、`Retry-After: 1`、CORS、`no-store`（`/api/v1/life/*`）、預設 `DB_GATE_WAIT_TIMEOUT=10.0s` 皆合理。排隊中斷線不會立即逐出（為避免讀取／緩衝請求 body，見 `README.md` §8 #5），但不洩漏名額（EXP 4b 驗證）。
   - **前端 503 行為盤點（僅記錄）**：
     - **高風險——`refresh` 遇 503 會強制登出**（`frontend/src/api/client.ts:109-130, 183-191`）：若 15 分鐘 access token 剛好過期且 `POST /api/v1/auth/refresh` 撞到閘門 503，`refreshAccessToken()` 把任何 `!res.ok` 當成失敗回 `null` → 呼叫 `notifyAuthExpired()` → 直接登出使用者。建議後續另開前端任務：5xx／網路錯誤不可觸發登出。
     - **核心頁 GET 會自動重試放大**（`frontend/src/main.tsx:19`）：核心頁面使用 `new QueryClient()` 預設值（React Query v5 預設 `retry: 3`、指數退避 1s／2s／4s），持續 503 時對核心 GET 造成最高 4 倍放大（mutation 預設 `retry: 0`）。野球人生查詢均顯式設 `retry: false`（無放大）且在 503 保留 `Idempotency-Key`。
     - **錯誤訊息**：野球人生（`frontend/src/life/errors.ts:49-50`）對 503 顯示友善中文「伺服器正在處理其他更新，請稍後再試。」；核心頁面直接顯示後端英文 `"Server is busy, please retry shortly"`。
4. **名額洩漏與 T31 背景產圖（通過）**：EXP 3e、EXP 4b、EXP 5 與 `results_gate.json`（2 分鐘 52,083 請求含 8,666 次斷線、真實 Chromium 產圖）全部驗證結束後 `in_use=0, waiting=0, queue_len=0`。T31 產圖期間名額由 `finalize` 請求持有至背景工作結束（`results_gate.json` 實測 2.32s），若瞬間有超過 38 場同時定稿才會占滿名額並讓後續請求排隊／503，小聯盟試辦下屬可接受權衡。
5. **排除路徑審核（通過）**：僅排除 `/api/v1/health`（已讀 `backend/app/api/health.py`，純回 `{"status": "ok"}`、零 DB 操作）與非 HTTP（`lifespan`）；`OPTIONS` 預檢由外層 `CORSMiddleware` 直接回應不排隊（EXP 4 實測 3.0ms）；`/media/*`、`/docs`、`/openapi.json` 經過閘門（安全、無法繞過造成死鎖；正式環境媒體走 Supabase Storage 不經後端）。
6. **效能與零緩衝（通過）**：EXP 5 證實低並行無可量測延遲、純 ASGI 不緩衝串流；`results_gate.json` 12 區塊 ABBA 交錯定稿延遲差 +0.60%（95% CI [-2.30%, +3.89%]），與原始檔數字核對一致。
7. **既有行為不變（通過）**：EXP 5 14 個端點閘門開關完全一致；中介層順序維持 `LifeNoStore → CORS → DbGate → Router`（`main.py:35-69`）；未處理 500 仍不帶 CORS（Starlette `ServerErrorMiddleware` 在最外層，屬既有行為未變）。
8. **設定與回退（通過）**：6 個環境變數名稱、預設值與驗證範圍均與 `README.md` §4 一致；`DB_GATE_ENABLED=false` 完全不掛 `DbGateMiddleware`（`main.py:62-68`，回退後中介層堆疊與 T32 前完全相同）。`README.md` §5 已提醒 Kris 檢查 Supabase 上限、pooler 模式、單行程上限 40＋worker＋其他用途，並先調低 `DB_MAX_OVERFLOW`；需特別強調：**若 Supabase 連線上限小於 `40 + worker + 系統保留`，即使開閘門，SQLAlchemy overflow 仍會因 Postgres `too many clients` 回 500**，上線前務必先核對。
9. **結算程序、migration 與 `TestClient`（通過）**：無 migration 改動；`worker.py` 為獨立行程不經閘門（`results_gate.json` `worker` 段實測 worker 峰值 1 條連線、與網頁 300 並行互不干擾）；`DbGate.acquire` 每次動態取 `asyncio.get_running_loop()`，不綁定建構時 loop，`TestClient` 多 event loop 測試安全隔離。
10. **多行程／多 worker（通過）**：閘門為單行程記憶體計數；`render.yaml:8` 正式啟動為單行程 `uvicorn app.main:app`；`README.md` §5 #2 已明示擴增行程或 `--workers` 時連線上限須乘上行程數。
11. **`ruff` 與全套測試（通過）**：見實跑結果（`ruff` 通過、`746 passed`）。
12. **與 `BL16 — 審查 3` 差異解釋（已釐清）**：`sc-coder` 使用 `preconnect=True`＋`threading.Barrier` 讓 90+ 請求在 ~1–2ms 內同時進入事件迴圈，瞬間 in-flight 突破 $P + T = 40 + 40 = 80$ 而必然死鎖；`sc-reviewer-claude`（`BL16 — 審查 3`）未使用 preconnect barrier，全新 TCP 握手抖動加上 macOS `somaxconn=128` 將請求分散在數十毫秒內，而本機單次查詢僅 3–8ms，因此實際同時 in-flight 未達 80。正式環境有 Render 反向代理（keep-alive 連線池）加上 Supabase 15–80ms 資料庫延遲，重疊時間窗比本機大 10–20 倍，故 **`sc-coder` 的 barrier 實測更貼近正式環境的真實崩潰條件**。

### 必修項目
無。

### 細節（不擋 PASS，建議後續追蹤）
1. **`handoff/t32/README.md` §5 #4 對前端 503 行為描述略偏樂觀**：內文寫「前端遇到 503 目前沒有特別處理，會顯示為一般錯誤」，但實際盤點前端發現：(a) `frontend/src/api/client.ts:109-130, 183-191` 在 `POST /auth/refresh` 遇 503 時會誤判為 token 失效而**強制登出**；(b) 核心頁 React Query 預設會自動重試 3 次放大流量；(c) 野球人生已有 503 中文文案與 `retry: false`。建議另開前端小任務修正 `refresh` 遇 5xx 不登出與核心頁對 503 關閉／限制重試。
2. **`report_image.py:97-102` 在取得 `render_lock` 前即開啟 `SessionLocal()` 並查庫**：雖然 `R=2` 保護了正常情況，但若同時定稿超過 2 場、又逢滿載讀取，且某次 Chromium 產圖＋Supabase 上傳耗時超過 `DB_POOL_TIMEOUT`（10s），多出來的預產工作會因 `QueuePool TimeoutError` 失敗（不會造成死鎖，且 `GET /report/image` 會懶產補救，屬 T31 既有設計）。後續若要更穩健，可把 `render_lock` 移到開第二條 session 之前，或避免背景工作與 `get_db` 重疊持有連線。
3. **`config.py:26` 允許 `DB_GATE_RESERVED_CONNECTIONS=0` 且啟動時不警告**：為支援小連線池（如 `2+0`）測試可保留 `ge=0`，但 EXP 3a 已證實 `R=0` 在同時多場定稿時會自我死鎖；建議未來可在 `R=0` 時印出一行 startup warning（`README.md` §5 #3 已有文字提醒）。

### 獨立判斷
- **(a) 是否為正確的結構修法與替代方案比較**：**是，在最小變動與風險可控之間是最務實的結構解**。其他替代方案評估：
  - *把 `get_current_user` 改獨立短 session 或減少 AnyIO 執行緒跳轉*：需重構全站 FastAPI 依賴與 sync/async 邊界，改動面極大且高風險，且只要同步端點與非同步依賴混用仍可能在其他路徑重演。
  - *單純調高 AnyIO 執行緒上限*：治標不治本，高並行下只是把門檻從 $P+40$ 推到 $P+N$，且在 Render 512MB 容器內增加執行緒反而加劇記憶體壓力。
  - *殘餘風險*：(1) 慢速大檔上傳（最慢用戶端）會在讀 body 期間占住名額（不占連線），但小聯盟場景極難湊齊 38 個同時慢傳；(2) 排隊中斷線的請求會空跑一次（重試風暴時浪費 goodput）；(3) 上述前端 `refresh` 503 登出風險。
- **(b) 上線風險與建議上線步驟**：
  - **最大上線風險**：未先確認 Supabase 連線上限就套用預設 `10+30=40`，導致連線池 overflow 撞破資料庫上限反而開始出 500。
  - **建議步驟**：
    1. 上線前先確認 Supabase 方案連線上限與 `DATABASE_URL` 連線模式（直連 5432 vs session/transaction pooler 6543）；若上限 $\le 60$，建議先於 Render 明確設定較保守的 `DB_POOL_SIZE=10`、`DB_MAX_OVERFLOW=15`（上限 25、閘門名額 23）或依上限留出至少 10–15 條餘裕給 worker／migration／Supabase 內部服務。
    2. 部署後立即觀察：Render 日誌是否出現 `db gate: request rejected with 503`、HTTP 500／503 比例、p95 延遲、以及 Supabase 儀表板的活躍連線數峰值（應 $\le \text{DB\_POOL\_SIZE} + \text{DB\_MAX\_OVERFLOW} + 1$）。
    3. 同時盡快排入前端小修（`refreshAccessToken` 遇 503／5xx 不觸發登出）。
- **(c) 本機與正式環境（Render 512MB + Supabase）差異與上線後量測**：
  - 本機 DB RTT < 1ms，單請求持有名額僅 ~3–8ms，因此 38 名額可撐 300 並行與 200+ req/s；正式環境連 Supabase 的網路與查詢 RTT（~15–80ms，跨多查詢端點如年度報告／盒分可能達 100–300ms）會讓名額持有時間放大 **10–20 倍**。依 Little's Law，若平均單請求耗時 150ms、名額 38，單行程可無排隊吞吐約 **250 req/s**（但尖峰集中抵達時約 40+ 並行就會開始排隊，p95 延遲隨之拉長）。
  - Render 512MB 記憶體下，單純 `DbGate` 的 asyncio Future 佇列幾乎零開銷（數百排隊僅數十 KB），不會造成 OOM；反而是 `DB_POOL_SIZE + DB_MAX_OVERFLOW` 調太大會增加 psycopg 連線物件與伺服器端記憶體。
  - **上線後建議量測**：在預備環境（或低峰期）對唯讀端點跑輕量 50／100 並行突發測試，實測真實 Supabase 延遲下的 p95、排隊長度與是否觸發 503，藉此校準 `DB_MAX_OVERFLOW` 與 `DB_GATE_WAIT_TIMEOUT`。

### 未驗證事項
- 未在真實 Render 512MB ＋ Supabase 網路延遲環境實測（硬性限制不連正式環境與不部署）。
- 未實測真實 Chromium 瀏覽器在背景產圖（本地隔離環境 `HOME` 指向暫存目錄未帶 Playwright cache；已交叉核對 `handoff/t32/results_gate.json` `chromium` 原始輸出並以 EXP 3e 模擬序列化鎖與第二條 session 驗證機制）。

### 回退方法
- **僅停用閘門**（立即恢復 T32 前中介層堆疊）：在 Render 環境變數設 `DB_GATE_ENABLED=false` 並重新部署。
- **完全恢復 T32 前連線池與行為**：同時設 `DB_GATE_ENABLED=false`、`DB_POOL_SIZE=5`、`DB_MAX_OVERFLOW=10`、`DB_POOL_TIMEOUT=30`。
- **程式碼還原**：還原 `backend/app/core/config.py`、`backend/app/db/session.py`、`backend/app/main.py`，並刪除 `backend/app/core/db_gate.py`、`backend/tests/test_db_gate.py`、`backend/tests/test_db_pool_settings.py`。



## T32 — 審查 1 補充

**結果：PASS**

發現：嚴重 0、重要 0、細節 2

審查 1 提出的前端 503／refresh 登出風險、核心頁 GET 重試放大、中文錯誤文案與 `DB_GATE_RESERVED_CONNECTIONS=0` 啟動警告均已妥善補齊，測試覆蓋完整、未弱化既有斷言；真實後端實測亦驗證了 refresh 排隊中斷線於 10 秒寬限內／外的實際行為，三項殘餘事項均不需於上線前阻擋。

### 實跑指令與結果
- **前端**：
  - `cd frontend && npx tsc -b && npx eslint .` → **通過**（`tsc rc=0`、`eslint rc=0`、0 errors、6 個既有 warnings）
  - `cd frontend && npx vitest run` → **36 檔、365 passed (365)**（7.45s，`rc=0`）
  - `cd frontend && npm run build` → **`tsc -b && vite build` 成功**（2.09s，`rc=0`）
- **後端**（隔離暫存庫 `statscenter_rv_t32_py2_20261220080437_53150`，空 cwd 不讀 `backend/.env`、`STORAGE_BACKEND=local`、`timeout 480`）：
  - `ruff check app tests` → **`All checks passed!`**（`rc=0`）
  - `pytest -q` → **`750 passed, 1 warning in 256.16s`**（`rc=0`，基準 746 + 新增 4；跑完已 `DROP DATABASE`）。
  - **Golden PNG 註記**：`fixtures/golden/01_standard_7inning_game/scoreboard.png` 與 `fixtures/golden/06_walkoff_game/scoreboard.png` 由 golden 測試改寫（依硬性限制未還原）。
- **真實後端實驗（refresh 排隊中斷線 × 10 秒寬限，隔離暫存庫 `statscenter_rv_t32_ref_20261220080558_53551`，已刪除零殘留）**：
  - 單槽閘門（`limit=1`、`wait_timeout=5.0s`）滿載時發送真實 `POST /api/v1/auth/refresh`（帶有效 `sc_refresh` cookie 與 `X-Requested-With: statscenter`），確認進入 `waiting=1` 後立即強關 TCP socket：
    - **Case A（10 秒寬限內，+1s 重試）**：伺服器於槽位空出後仍完成並提交輪替（`id=1 rotated=true, id=2 issued`、`after_gate: in_use=0`）；1 秒後帶舊 cookie 重試回 **200**，取得新 `access_token` 與新 `sc_refresh` cookie（**不會登出**）。
    - **Case B（超過 10 秒寬限，+11s 重試）**：同上提交輪替（`id=4 rotated=true, id=5 issued`）；11 秒後帶舊 cookie 重試回 **401**（`{"detail":"invalid or expired refresh token","code":"invalid_token"}`）、送出 `Set-Cookie: sc_refresh=""; Max-Age=0` 並**撤銷整個家族（`id=4, 5 revoked=true`）** → 前端 `client.ts:160` 呼叫 `notifyAuthExpired()` **確定會被登出**。

### 逐項確認（a–f）
- **(a) `refresh` 新行為與安全性（通過）**：
  - `frontend/src/api/client.ts:149-174, 224-242`：僅 `401`／`403` 回 `{ kind: "expired" }` 並呼叫 `notifyAuthExpired()` 清 `sc_access_token` 與導回 `/login`；若刷新成功但重試原請求仍回 `401`（`isRetry=true`），同樣呼叫 `notifyAuthExpired()`，不會卡在無限重試或停留在已登入假象。
  - `503`／`5xx`／網路錯誤／缺 `access_token` 回 `{ kind: "temporary", status }`，拋出 `TemporaryAuthError`（`code: "auth_refresh_unavailable"`、「暫時無法確認登入狀態，請稍後再試。」），不登出且於 `finally` 釋放 `refreshPromise` 讓後續請求重試；並行 401 共用同一次 refresh（`client.test.ts:169-194` 驗證）。
  - 各頁於 `TemporaryAuthError` 表現合理：
    - **計分頁**（`ScoreEntryPage.tsx:480-485, 558-568`）：保留全部輸入值與 `pendingFinalizeRef`（含 `Idempotency-Key`），顯示中文提示，再按即可重新 refresh 並送出。
    - **野球人生**（`LifeGate.tsx:29`、`LifeCreatePage.tsx:78, 174`、`errors.ts:34-54`、`adminQueries.ts:87-104`）：顯示中性錯誤訊息，不誤判功能關閉；因原請求在 401 階段即未進入業務寫入，即使 `status === 0` 觸發清除 `rerollKey`／`challengeKey` 亦無重複寫入風險。
    - **路由守衛**：`RequireAuth.tsx` 維持已登入；`RequireRole.tsx:11` 僅於無 `["me"]` 快取且重試全失敗時導向 `/games`（不登出，與原本斷線行為一致）。
    - **不走 refresh 流程**：`login`、`acceptInvitation`（`isCredentialCheck` 豁免 401）、`logout`（直打 `fetch` 且 `finally` 必清本地狀態）均不受影響。
- **(b) `QueryClient` 重試規則（通過）**：
  - 對照 `@tanstack/query-core` 原始碼（`retryer.js:7-9, 86-89`、`mutation.js:83`）：`frontend/src/queryClient.ts:15-33` 對 `isServerBusy`（`503 + server_busy`）最多重試 1 次（共 2 次），等待 `Math.max(1000, (retryAfterSeconds ?? 0) * 1000)`；其他錯誤完全維持 React Query 預設（`retry: 3`、`Math.min(1000 * 2 ** failureCount, 30_000)`）。
  - `defaultOptions` 未動 `mutations`（維持預設 `retry: 0`）；全數 15 個野球人生查詢（12 `useQuery` + 3 `useInfiniteQuery`）皆顯式設 `retry: false` 不受影響；全站僅 `main.tsx` 透過 `createQueryClient()` 建立唯一正式 `QueryClient`。
- **(c) `server_busy` 中文訊息範圍（通過）**：
  - `client.ts:260` 僅在 `res.status === 503 && code === "server_busy"` 時替換 `detail` 為「伺服器忙碌中，請稍後再試。」；其他 `code` 的 503 與其他錯誤碼完全保留原訊息；野球人生維持 `lifeErrorMessage`（`case 503:` 顯示「伺服器正在處理其他更新，請稍後再試。」）。
- **(d) sc-coder 提出的三點風險評估與建議（只記錄不修）**：
  1. **跨網域讀不到 `Retry-After`**：目前後端 `DbGateMiddleware` 固定送 `Retry-After: 1`，前端退回固定 1 秒與後端實際值完全一致，**實質風險極低、不需上線前處理**。若日後後端改為動態退避（>1 秒），再於 `backend/app/main.py` `CORSMiddleware` 補 `expose_headers=["Retry-After"]` 即可。
  2. **`downloadFile` 仍丟 `download failed: 503`**：盤點全部 4 處呼叫點（`TeamRosterPage.tsx:463`、`BoxscorePage.tsx:67`、`SchedulePage.tsx:336`、`LeaderboardsPage.tsx:156`）皆為裸 `onClick` 未 `.catch()`，原本所有下載錯誤皆未呈現於畫面；且 `downloadFile` 已走 `fetchWithAuth` 享有 refresh 503 不登出保護。**不需上線前處理**；後續若要改善下載失敗提示，應於呼叫點或 `downloadFile` 補 `toast.error` 並一併轉換 503 文案。
  3. **refresh cookie 輪替 × 閘門排隊中斷線**：實測確認若排隊中斷線且**超過 10 秒**才再重試，伺服器會依重用偵測撤銷家族並回 401 導致登出（10 秒內重試則可透過寬限復原）。觸發須同時滿足「access token 已過期（>15 分）＋ refresh 排隊中主動斷線（而非閘門 503 或一般頁面等待）＋ >10 秒後才再次發起請求（留在頁面上時 React Query 1 秒後自動重試會落入寬限復原）」，實務機率低，且不應為此削弱重用偵測或讓閘門緩衝請求內容。**不需上線前處理**，維持現狀即可。
- **(e) 啟動警告（通過）**：`backend/app/main.py:37-42` 僅在 `DB_GATE_ENABLED=True` 且 `DB_GATE_RESERVED_CONNECTIONS == 0` 時記錄一行 warning，不改變執行行為、不擋啟動；`test_db_gate.py:501-515` 4 項子行程測試完整覆蓋正向與三種反向情境。
- **(f) 全套檢查（通過）**：見上方實跑結果（前端 365 passed + build 成功；後端 ruff 通過 + 750 passed）。

### 必修項目
無。

### 細節（不擋 PASS）
1. `TemporaryAuthError(503)` 的 `code` 為 `auth_refresh_unavailable`（非 `server_busy`），因此在 `queryClient.ts:16` 會走核心頁預設重試 3 次（1s/2s/4s）。此情境前提嚴格，且對冷啟動的 `useMe()` 反而提供 7 秒復原緩衝（避免 `RequireRole` 過早導離），屬可接受權衡。
2. `handoff/t32/README.md` §9 檔案清單尚未同步更新本輪收尾（仍記載 `main.py` 8 行、`test_db_gate.py` 26 個，亦未列入前端檔案）。

## BL17 — 審查 1

**結果：FAIL。嚴重 0、重要 4、細節 9；必修 4 項（都是 `handoff/bl17/README.md` 的文字修正，必修 2 另需重跑一次模擬或從原始資料補算）。**

**整體判斷：**
- 模擬確實走產品路徑，替代規則集也確實被結算採用。
- 我從原始檔重算，報告列出的關鍵數字**全部一致**；固定種子下結果可重現。
- 隔離做得正確。
- 「產品問題」裡多數確實是規則本身的行為。

但有四處會讓 Kris 讀錯或據以做出錯的決定：
1. 出身的中文名稱有 4 個寫錯。
2. 「未知出賽」被說成結構限制，而且「全開」其實漏了一個 M1 可開的政策開關。
3. 有兩處結論說過頭：全季 0 安打、以及沒有模擬過的混合參數。
4. 沒有對照規格 §10.1 已指定的校園球隊對照組。

### 實跑與檢查
- **重算**：用 `/private/tmp/claude-501/s/169030549867/scratchpad/bl17/recompute.py` 從 `results_raw_characters.json` 重算。
- **可重現**：用 `run_sim.py` 包裝，把暫存庫前綴改成 `statscenter_rv_bl17_`，輸出寫到 scratch（不寫入 `handoff/bl17/`）。以 `--seeds 1 --paired-seeds 1` 跑兩次，每次約 5–6 分鐘，都以 0 結束。兩次的 `results_raw_characters.json` **完全相同**（sha 一致）；`results_summary.json` 只差暫存庫名稱、時間戳與耗時。
- **資料庫**：
  - 四個既有庫只做唯讀查詢：statscenter=`20261219_0022`，其餘三個=`20261208_0017`；四庫都沒有 `bl17` 開頭的聯盟。statscenter 的 life 表仍是空的。
  - 沒有殘留 `statscenter_bl17_*`；我建的兩個 `statscenter_rv_bl17_*` 都已由腳本自行刪除。
  - `statscenter_rv_m01_*` 是另一位審查者的，我沒有碰。
  - 沒有我啟動的行程。
- **交付檔**：`handoff/bl17/` 的 5 個交付檔在我執行前後 sha 都相同。
- **我造成的副作用（依規定只記錄、不清理）**：我的包裝在 `_env` 設定 `dont_write_bytecode` 之前就匯入了它，因此產生了 `handoff/bl17/__pycache__/_env.cpython-313.pyc`（11:38:43）。這個目錄在 `.gitignore` 內，不影響 git status，可以直接刪除。
- **沒有完整重跑**：完整規模約 18 分鐘，我只重算並核對了原始檔。

### (a) 是否真的走產品路徑
- **是，主要流程都是真的**：
  - 創角走真實 API（擲骰、配點、確認），固定骰子只在配對實驗中替換 `creation.dice_source`。
  - 54 場比賽都經 `POST /games/{id}/finalize` 定稿。
  - 結算用 `run_worker_once_in_session`，迴圈到清空為止；原始資料中 0 個角色完全沒有計入成長。
  - 封季走 `POST /life/admin/seasons/{sid}/close`，再由 worker 產出年度報告。
  - 成長數值取自產品寫入的 `life_character_state`、`life_events`、`life_game_results`，**沒有自己重寫成長公式**。
- **替代規則集確實被採用**：每個模擬聯盟只用 `create_ruleset_version` 建一個版本（第 1 版，生效於 2026-02-01）。`resolve_game_ruleset`（`rulesets.py:93`）取「生效日 ≤ 比賽當天的最高版本」，所以每一場都用這個替代版本；三組參數的結果也確實不同。
- **出賽占比的計算方式正確**：產品把每項屬性的實際增量按比例拆回各事件（`settlement.py:798`，總和精確等於實際增量），所以「出賽＋勝隊事件 ÷ 總成長」的算法成立。不過一致性倍率也按比例算到出賽事件上。
- **「100% 真實產品路徑」說得太滿**（細節）：
  - 比賽本身是直接寫入資料庫（`in_progress` 加上打序與成績列），不是走計分輸入 API。
  - 能力開關直接寫入 `life_league_settings`。
  - 創角後把 `activated_at` 直接改回模擬時間。
  - 這些作為模擬的前置設定是合理的，但用詞應改為「建立資料後走真實的定稿、結算與封季」。

### (b) 重算結果

| 項目 | 報告 | 我重算 |
|---|---|---|
| 出賽＋勝隊占比（試辦／全開） | 73.04%、55.88% | 相同 |
| 總成長與出賽場數、安打數的相關（試辦） | 0.8762、0.5044 | 相同 |
| 總成長與出賽場數、安打數的相關（全開） | 0.9028、0.5620 | 相同 |
| 強打 vs 弱打 | 32 人 63.63 vs 36 人 56.21 | 相同 |
| 低出賽（1–5 場） | 81 人、17.48、徽章 90.1% | 相同 |
| 0 安打的純打者 | 9 人、15.00（7.00–36.20） | 相同 |
| 未知出賽卡片 | 498 張 | 相同 |
| 專項觸發率 | 試辦預設 POW、SPD、DEF、CTL 都是 0.0%；全開 CTL 3.7%（投手 16.3%，123 人） | 相同 |
| 單項最高 | 88.59、93.17 | 相同 |
| 參數比較表 6 列（15–20 場平均、純打者與投手的平均與 60–90 比例） | | 全部相同 |

- **信賴區間的抽樣單位**：
  - `_mean_ci95` 以「角色」為單位重抽，忽略同一季的角色共用同一批比賽與勝負。
  - 我改用「季」（seed）為單位的群集 bootstrap：占比 [72.42, 73.66]（報告 [71.90, 74.15]）；15–20 場平均 [89.21, 96.91]（報告 [88.32, 97.36]）。寬度相近，**結論不受影響**。
  - 但只有 6 季，群集層級的估計本身也粗略，建議寫明。
- **配對差的區間窄到 ±0.05 是合理的**：
  - 同一批比賽紀錄、同一組骰子，只換出身或流派，差異幾乎是確定性的換算；剩下的變異只來自球員之間出賽和成績的差異。
  - 但這個區間**只代表「在這套模擬假設與這組骰子下」的精度**，不包含模擬假設本身的不確定性；README 應寫明，以免 Kris 誤讀成「真實聯盟也會精確到 ±0.05」。
  - campus 的 +5.96，本質上就是「初始多 6 點，減去季內遞減回收 0.04」，不需要統計就能推出。
- **細節**：
  - 「15–20 場」實際上是 15–18 場（每隊只排 18 場）。
  - 「純打者」的定義不一致：配對實驗用 `role_type`（141 人），§3.4 用 `total_pitch_outs==0`。
  - 占比是「每位角色占比的平均」（73.04%）；若用「全體出賽點數 ÷ 全體成長」則是 67.79%。兩者都可以用，但要寫明是哪一種。
  - 相關係數 0.876 vs 0.504 的對比，一部分是模擬設計本身造成的：出勤分層的機率差異很大（0.20–0.94），而且安打數和出賽場數本身就相關（0.597）。同樣出勤下的強打減弱打 +7.42，才是比較乾淨的證據。

### (c) 「產品問題」對照產品程式
- **出身有 5 種，BL17 對**：
  - `creation.py:33` 的 `OriginCode` 是 harbor、mountain、city、campus、town，前端 `catalog.ts:47` 相同。
  - BL16 寫的 city、countryside、prestige、amateur 是 BL16 的 `synth_data.py` 自己編的代碼，產品沒有。BL16 README 的出身表因此**對不到產品**；BL16 當時已聲明不作平衡結論，但那張表應視為無效。
  - DESIGN §14 寫「四種出身」也是錯的。
- **畫面上的中文名稱：BL17 README 有 4 個寫錯（必修 1）**：

  | 代碼 | 產品畫面 | BL17 README |
  |---|---|---|
  | harbor | 海線漁港 | 海港球場 |
  | mountain | 山線部落 | 山城球場 |
  | city | 城市球場 | 城市球場 |
  | town | 鄉鎮球場 | 小鎮球場 |
  | campus | 校園球隊 | 校園社團 |

  只有 city 正確。
- **campus +6：是規格本身的設計，結果可信**：
  - 規格 §2.3 寫明「均衡型沿用原案 +16，公平性待驗證」，並主張「長期期望值設計為相當」。
  - 模擬顯示單季內遞減幾乎回收不了。全屬性 +2，加上一致性門檻在 60 以下本來就是 0，所以「門檻較寬鬆」的補償在單季內不存在。
  - 但**規格 §10.1 已經指定了這個問題的做法**：「保留校園球隊 +16 供比較，對照組採各項 +1、另兩點任選不同屬性」，以相同賽事重播比較。README 沒有引用 §10.1，也沒有跑這個對照組，而是自己提出另外兩種方案（必修 4）。
- **pitcher 對純打者也占優：是規則本身的行為**：
  - 出賽時八項各 +0.30、STA 再加 +0.80；STA 屬投球組，所以 pitcher 對 STA 乘 1.3。
  - 以純打者每場的出賽點數估算：pitcher 相對 two_way 約 +0.33（STA）+0.18（ARM、CTL），打擊組三項乘 0.8 約 −0.18，再加上打擊事件乘 0.8 的損失，淨值為正。
  - batter 相對 two_way：出賽點數反而約 −0.07，只靠打擊事件乘 1.3 補回來。
  - 所以結論成立，而且**不受模擬假設影響**。
- **fielder 在試辦預設下是負報酬：是規則加上預設開關的行為**：
  - DEF、SPD、ARM 乘 1.3，其他乘 0.9。在試辦預設下，這三項只有出賽點數（ARM 另有三振，限投手）。
  - 純打者每場出賽點數約 +0.04，但打擊事件被打 0.9 折，所以略負。結論成立。
- **rookie 沒有效果：是產品的行為，而且範圍比報告說的大**：
  - 核心的 `Season` 沒有起訖日欄位，`settlement` 也從未把 `season_start_date` 傳入引擎；`season_frozen_dates` 列在 `M1_UNSUPPORTED_CAPABILITIES`（`admin.py:263`），管理 API 也禁止開啟。
  - 所以在 M1 的**所有聯盟**，rookie 永遠退化成全部乘 1（設計 §… 流派表：「不是 complete 時全季為 1」，符合設計）。
  - 結果是 rookie 的權重與 two_way 相同，只差上限（99 vs 85），**創角畫面上的流派說明與實際效果不符**。
  - 對投手 −0.35 是模擬的配點優先順序造成的，與規則無關。
- **試辦預設下四項屬性專項 0%：是開關預設的預期結果，不是缺陷**：
  - `LeagueCapabilities` 的預設值只有核心 3 項是 complete；POW、SPD、DEF、CTL 的事件分別依賴長打或打點、盜壘、個人失誤、面對打者人數與控球，預設都是「無法判定」。
  - 但這對 Kris 是**試辦前要做的決定**：若聯盟只開核心 3 項，這四項整季只靠出賽點數成長，而 fielder 流派是負報酬。
- **CTL 幾乎不動：規則加上模擬假設**：
  - 條件是整場出賽面對打者 ≥3、保送加觸身 = 0、被安打 ≤1。
  - 模擬給投手每位打者 10–22% 的保送率，先發投 4–6 局（約 20 名打者），整場 0 保送的機率約 4% 以下，所以結果很低。
  - 方向（「整場無保送」對業餘先發很難達成）可信，但 3.7% 這個數字強烈依賴保送率的假設。
- **只代跑或只守備判為 unknown：README 的說法不正確（必修 2）**：
  - 產品 `aggregation.py:408–435`：打席 = 0 而且沒有投球時，若有得分、盜壘或盜壘刺（間接代跑證據），**而且** `accept_indirect_pinch_run` 開啟，就算出賽；否則一律是 unknown。
  - 模擬的「全開」（`CAPS_ALL_SUPPORTED`）**沒有包含** `accept_indirect_pinch_run`。這個開關在 M1 可以開，是等 Kris 決定的政策開關，不在 `M1_UNSUPPORTED_CAPABILITIES` 裡。
  - 模擬中這類列約 35% 有得分、約 25% 有盜壘，所以 498 張裡有相當比例**在開啟這個開關後會算出賽**。
  - README 說「這是現有紀錄機制的結構限制」，以及把 all_supported 稱為「M1 全開」，都不正確。
  - 另外，規格 §14 出賽認定寫「經核實的代跑或**守備出場**均可」，但產品對只守備的出場沒有任何認定方式（核心沒有守備替補的紀錄）。這才是真正的結構限制，屬於規格與實作的落差，應另外記為產品議題。

### (d) 模擬假設
README §4 列得相當完整：
- 6 隊、每隊 18 場、7 局制、雙重賽。
- 每隊 15 名建角加 3 名不建角。
- 五類出勤型態與機率。
- 四級打擊實力。
- 高保送、高失誤；缺開賽時間、紀錄不完整、幽靈球員、安打數對不上等場次。
- 投球局數集中，投手多數也上場打擊。

整體看起來像業餘聯盟（加權打擊率約 .25、保送 11–15%）。

**最影響結論的假設，README 應明確排序**：
1. **投手兼打擊**：這是投手總成長 +110 到 +132、以及「投手遠高於純打者」的主因。README 已提到 DH 的影響，但只是估計，沒有用 DH 版本實跑。
2. **出勤機率分布**：決定相關係數，也決定出賽占比在不同出勤型態之間的差異。
3. **投手的保送率**：決定 CTL 的觸發率。
4. **每隊 18 場**：決定總量是否落在 60–90，這是線性縮放。
5. **配點策略**：決定流派配對中的小差異。

另外：
- 每隊只有 2 名先發加 2 名後援投手，投手占全體角色的 23%。
- 5% 的列只代跑或只守備。

### (e) 是否符合 DESIGN §14
- **有做到**：
  - 開頭有白話結論。
  - 數字都對得到原始檔，表格也附了 JSON 路徑。
  - 開頭明確寫出不滿足 §18「獲准歷史資料」的字面條件。
  - 假設逐項列出，參數比較有三組。
  - 只改 `handoff/bl17/`。
- **說過頭的地方（必修 3）**：
  1. 白話結論說「**全季無安打的球員**確實仍有拿得到手的成果」，但重算顯示這 9 名純打者只出賽 2、2、2、2、3、4、5、5、10 場，其中 7 人 ≤5 場；**模擬裡沒有整季固定上場卻 0 安打的球員**，所以這句話沒有資料支持。0 安打者拿到徽章的比例只有 38.5%，白話結論卻沒有提。這正是規格 §18 的評審問題「沒有安打的球員能否找到有意義的成果」，要改寫成資料能支持的範圍，或補一個低打擊的固定先發樣本。
  2. §4 的「混合型 R1 新版參數」（出賽點數改為 0.20／0.50、打擊維持 1.0、投球下調 25–30%）**從來沒有模擬過**（腳本裡沒有這組參數），卻寫成給 Kris 的實務方向。要標明「尚未驗證，需另跑一組參數」，以免 Kris 直接核定。
- **對 Kris 是否讀得懂**：
  - 白話結論的結構清楚，但術語密度偏高，例如「×1.3 主力」「遞減門檻」「普發」。
  - 建議每段先用一句話說「要不要在試辦前處理」。

### (f) 可重現
見「實跑與檢查」：可以執行，固定種子下逐角色結果完全相同。

### (g) 隔離
- **`_env.py` 的順序正確**：
  - 檔案一被匯入就執行 `assert_isolated_startup()`：外部 `DATABASE_URL` 不是本機的 `statscenter_bl17_*`，或 `app.db.session` 已經被載入且指向別的庫，就中止。
  - `isolated_temp_db` 建庫前先確認同名的庫不存在；切到沒有 `.env` 的暫存目錄、設好環境變數、清除設定快取，並驗證 `get_settings().DATABASE_URL` 與暫存庫相同之後，才重新綁定 engine 並執行 alembic。`make_alembic_config` 會再檢查一次前綴。
  - 結束時只刪除自己建立的庫。
- **沒有真實姓名**：姓名是 20 個常見姓氏與 30 個常見名字隨機組合，只存在暫存庫裡；原始結果只記 `player_idx`，沒有姓名。
- **細節**：`R1_scaled_075` 的 `appearance_all_gain` 存成 0.22（0.225 被截斷），所以實際倍率是 0.733 而不是 0.75，影響很小。

### (h) 我的獨立判斷

**這份模擬足以支持的決定：**
- **pitcher 流派對純打者也占優**：這是規則代數本身的結果，不受模擬假設影響，可以直接決定要不要改。
- **fielder 在預設開關下是負報酬**：同上，也是規則代數的結果。
- **rookie 在 M1 沒有效果**：這是產品事實，不是模擬結果。
- **campus +6 在單季內不會被回收**：這是代數結果，模擬只是確認。
- **試辦預設開關下 POW、SPD、DEF、CTL 只靠出賽點數成長**：這是開關設定的結果，不受模擬假設影響。
- **「全開加現行 R1」會明顯超過規格的 60–90**：方向可信，因為純打者在全開下就已經 93.89。

**不足以支持的決定：**
- **具體的參數數值**：例如 0.75 倍率、混合型參數。這些強烈依賴場數、投手是否打擊、出勤分布等假設，而混合型根本沒有跑過。
- **CTL 的觸發率數字**：依賴保送率的假設。
- **出勤 vs 表現的確切比例**：依賴出勤分布的假設。
- **0 安打者的體驗**：模擬裡沒有這類樣本。
- 以上都應等真實資料的影子試算，或在試辦中觀察。

**建議在試辦前處理（由 Kris 決定）：**
1. **rookie**：在 M1 先從創角選項移除，或在畫面上說明「本季無階段加權」，否則與畫面上的說明不符。
2. **campus**：依規格 §10.1 決定，要保留 +16 作為比較，還是直接改為與其他出身同樣 +10。這是代數結果，不需要等試辦。
3. **能力開關**：
   - 與試辦聯盟確認可以開哪些。
   - 若只能開核心 3 項，應評估 fielder 流派與 POW、SPD、DEF、CTL 的說明，或至少在畫面上提示。
   - `accept_indirect_pinch_run` 是否開啟，也要在試辦前決定。
4. **pitcher 對純打者占優**：
   - 方案一：把 STA 的出賽加成從投球組權重中拿掉，例如出賽事件不套流派權重。
   - 方案二：降低 `appearance_sta_extra`。
   - 這是規則層級的修改，要經過規格修訂；若不改，至少不要讓它成為玩家間流傳的「最佳解」。

**可以帶進試辦觀察：**
- 整體成長速度與參數倍率：試辦預設下純打者 69.95，在目標內。
- 出賽占比。
- CTL 的實際觸發率。
- 投手兼打擊造成的差距：取決於聯盟是否採 DH。

### 必修（4 項）
1. **出身中文名稱**：README 全文的 harbor、mountain、town、campus 改為產品畫面的「海線漁港、山線部落、鄉鎮球場、校園球隊」。
2. **未知出賽與「全開」的說法**：
   - 改正「結構限制」：只代跑且有得分或盜壘的列，在 `accept_indirect_pinch_run` 開啟時會算出賽；只守備的列才真的無法認定，而這是規格 §14 與實作的落差。
   - 將 all_supported 改稱「M1 可開的資料能力全開（不含代跑政策開關）」。
   - 補充 498 張裡有多少列有得分或盜壘證據（從模擬資料補算，或加跑一組開啟代跑開關的設定）。
3. **說過頭的結論**：
   - 0 安打的結論改為資料能支持的範圍：多數只出賽 2–5 場，沒有整季上場卻 0 安打的樣本，徽章比例 38.5%。
   - 混合型參數標明「尚未模擬」。
4. **陣營平衡要對照規格 §10.1**：
   - 引用 §2.3「公平性待驗證」與 §10.1 指定的對照組（各項 +1、另兩點任選不同屬性）。
   - 說明對照組總和 +10，依代數會與另外四種出身相當，或實際跑一次。
   - 再列出供 Kris 核定的選項。

### 細節（9 項）
1. 「100% 真實產品路徑」改為較準確的描述（比賽與開關是直接寫入資料庫，創角時間經過回填）。
2. 信賴區間的說明：以角色為單位重抽忽略了同季群集（我的群集重抽寬度相近，結論不變）；配對差的區間只代表模擬內的精度。
3. 「15–20 場」實際是 15–18 場。
4. 「純打者」的兩種定義不一致。
5. 占比的定義（每人占比的平均 73.04%，或總量比 67.79%）要寫明。
6. 相關係數的對比部分來自出勤分布的設計，應以同出勤下的強弱差為主要證據。
7. 最影響結論的假設要排序，並建議補一組 DH（投手不打擊）的實跑。
8. `R1_scaled_075` 的出賽點數因截斷，實際倍率是 0.733。
9. DESIGN §14 寫「四種出身」與產品不符；BL16 README 的出身表使用產品不存在的代碼，應標為無效（不在 BL17 範圍，僅供記錄）。



## M01 — 審查 1

**結果：FAIL**

發現：嚴重 2、重要 5、細節 6

整體結構、角色對照、步驟拆解與繁體中文可讀性水準高，大多數操作與畫面文字也確實對應現有程式；但成品有 **2 項安全／隱私外洩（PDF 第 8、15 頁直接印出 `http://localhost:15791/...` 內部網址與邀請 token）**、**2 項與實際系統矛盾／缺步驟的正確性錯誤**（排行榜「僅顯示達規定門檻」規則與第 23 頁截圖直接打架、8.2 節漏寫「下一步：確認」按鈕），以及 **3 類明顯影響閱讀的 PDF 版面與截圖缺陷**（截圖被切字／縮到模糊難辨、兩欄手機分割切字且「接上一欄」標籤蓋到數據、多章章末 2 行孤行溢出至 >90% 空白頁），需修正後重產 PDF 再複審。

### 實跑與檢查
1. **PDF 全頁渲染與逐頁目視檢查（47/47 頁）**：
   - `swift docs/manual/tools/pdftool.swift render docs/manual/StatsCenter使用手冊.pdf <mktemp_dir> all 1.3` → 產出 47 張 PNG（`page-001.png`–`page-047.png`），並抽出全部文字至 `pdf_text.json`。
   - 47 頁全數逐頁目視檢視完畢；51 張 `docs/manual/images/*.jpg`（38 張已引用＋13 張未引用）全數逐張目視檢視完畢。
2. **README 只改文字重產 PDF 指令驗證（(e)）**：
   - 複製 `docs/manual/` 至 `mktemp -d` 暫存目錄後執行 `backend/.venv/bin/python <tmp>/docs/manual/tools/build_pdf.py` → **`已產生 docs/manual/StatsCenter使用手冊.pdf，共 47 頁`**（`rc=0`，頁數與原成品 47 頁一致；原 repo 內 `docs/manual/` 零改動）。
3. **本機前後端實機操作 6 大核心流程＋問題 #1／#2／#6 重現（(a) & (f)）**：
   - 建立專用暫存庫 `statscenter_rv_m01_20261220115234_79552`（建立前確認不存在，不讀 `backend/.env`，`STORAGE_BACKEND=local`，`LIFE_ENABLED=true`，`LIFE_PILOT_LEAGUE_IDS=1`），啟動 `uvicorn`（18741）＋ `vite`（15741），以 Playwright Chromium 實跑 6 條流程全部通過，結束後關閉服務並刪除該庫（已查 `pg_database` 確認零殘留 `statscenter_rv_m01_*`）：
     1. 登入與接受邀請（系統管理員登入→建聯盟與管理員→球員點邀請連結加入自動登入 `/games`）：**通過**
     2. 名單管理與匯入（建球季→建兩隊→手動新增球員→Excel 附加匯入 2 筆→轉隊）：**通過**
     3. 建立比賽與輸入成績（`/games/new`→`/score-entry` 儲存）：**通過**
     4. 定稿與修訂（完賽→重開修訂→再完賽，同時重現問題 #1 並額外發現重開後舊快取 409）：**通過**
     5. 邀請隊員（隊長接受邀請→`/my-team` 產生與撤銷邀請，同時重現問題 #6）：**通過**
     6. 野球人生建立角色（管理員開啟→球員 `/life` 完整走完身分、出身、流派、擲骰、配點、「下一步：確認」、確認建立、球探報告、回首頁）：**通過**

---

### 必修項目（嚴重 2、重要 5）

#### 嚴重（2 項）
1. **【安全／內部網址外洩】PDF 第 8 頁 `docs/manual/images/sa_leagues.jpg` 明碼露出本機開發網址與埠號**：
   - 「公開頁面」欄直接印出 **`http://localhost:15791/p/morning-league`**。違反「截圖不得出現內部網址」之硬性要求。
   - **修法**：截圖腳本（`docs/manual/tools/capture.py`）在拍照前於 DOM 將網址替換為範例網域（如 `https://example.com/p/morning-league`）後重截。
2. **【安全／內部網址與 Token 外洩】PDF 第 15 頁 `docs/manual/images/invite_link_dialog.jpg` 明碼露出本機開發網址與邀請 token**：
   - 彈窗輸入框直接印出 **`http://localhost:15791/invite/vPVhokgwGciFh1TFts99Bj0E34...`**，同時外洩內部網址、埠號與真實格式的邀請 token。
   - **修法**：於拍照前將輸入框文字替換為範例連結（如 `https://example.com/invite/範例連結代碼`）後重截。

#### 重要（5 項）
3. **【正確性矛盾】排行榜「僅顯示達規定門檻」的說明與系統實作及截圖直接衝突**：
   - `docs/manual/manual.html:389`（3.13 節）與 `manual.html:534`（7.7 節）均寫「勾選『僅顯示達規定門檻』時，只列出打席或局數達到門檻的球員；取消勾選時，未達門檻的球員會淡化顯示」。
   - **實際程式**（`backend/app/services/leaderboard.py:114-115, 138-139`）：只有在依**比率項目**（打擊率、上壘率、長打率、OPS／防禦率、WHIP、被打擊率）排序時，該勾選才會過濾未達門檻球員；依累積項目（含預設的「全壘打」）排序時，即使勾選仍會列出所有球員並將未達門檻者淡化加註 `(未達門檻)`。
   - **截圖自相矛盾**：第 23 頁 `leaderboards.jpg` 與第 31 頁 `leaderboards_mobile.jpg` 都勾著「✓ 僅顯示達規定門檻」，卻顯示 4 位 `(未達門檻)` 球員，且因預設依全壘打排序全員皆為 `0` 並列第 `1` 名，既看不出排行意義又直接打臉緊鄰正文。
   - **修法**：修正 3.13 節與 7.7 節文字（寫明門檻過濾僅套用於比率項目），並重截排行榜時改點打擊率或 OPS（或於示範賽加入全壘打）讓畫面與說明一致。
4. **【正確性漏步驟】8.2 節創角步驟漏寫「下一步：確認」按鈕**：
   - `docs/manual/manual.html:578`（8.2 節步驟 7）寫「五顆骰子都放好後會進入確認畫面，檢查八項初始值，按『確認建立角色』」。
   - **實際程式**（`frontend/src/pages/life/DiceStep.tsx:206-212`）：放完第 5 顆骰子後**不會**自動跳頁，按鈕「下一步：確認」從停用變為可點，必須按下 **`下一步：確認`** 才會進入確認畫面。
   - **修法**：補上「按 `<span class="ui">下一步：確認</span>` 進入確認畫面」。
5. **【PDF 截圖品質】多張已引用截圖被硬切或縮太小模糊無法閱讀**：
   - **第 17 頁 `schedule.jpg`**：手動新增賽程表格最右側超出白底卡片被截斷（`後攻（主` 與 `請選`）。建議加寬視窗（例如 `wide=True`）重截。
   - **第 18 頁 `score_entry_top.jpg`**：截圖底緣直接從「河岸野狼隊 投手」表頭文字正中間橫切。建議依客隊打擊區塊高度精準裁切，不要露出一半的投手區表頭。
   - **第 28 頁 `games_mobile.jpg`**：最底部一列從文字中間橫切（`2026-04-` / `比賽紀`）。建議調整裁切高度或截完整列。
   - **第 20 頁 `boxscore_admin_full.jpg` 與第 35 頁 `public_reports.jpg`＋`public_report.jpg`**：第 20 頁把整張極長紀錄表縮進單頁，成績數值與戰報計分板小字模糊難讀；第 35 頁把兩張桌面圖縮到 78mm 並排，`單篇戰報` 文字糊成不可讀且左右圖高度嚴重失衡。建議改為分段截圖或全寬上下排列。
6. **【PDF 排版品質】兩欄自動分割手機長截圖切字、重複列且「接上一欄」標籤蓋住內容**：
   - `docs/manual/manual.html:610-635` 以固定高度＋4mm 重疊切割超長手機截圖，實測在 PDF 造成系統性瑕疵：
     - **第 29 頁**（比賽紀錄表）：左欄底 `葉品睿` 被切半，右欄頂重複該列且 `.333` 被橘色 `接上一欄` 蓋住；
     - **第 44 頁**（角色首頁）：右欄頂重複露出左欄雷達圖切半的 `守備`；
     - **第 45 頁**（賽後卡）：右欄頂重複說明句且右側文字被 `接上一欄` 蓋住；
     - **第 47 頁**（收藏室）：右欄頂 `力量 +0.46 接觸 +2.54` 重複且上緣被切；
     - 且第 29、44、45、46、47 五頁左右欄外框底部均高低不齊。
   - **修法**：改於適當區塊邊界分段截圖（或為右欄頂端預留 padding 放標籤、不覆蓋內容且切在空白處、統一左右欄高度）。
7. **【PDF 排版品質】多頁章末 2 行孤行溢出與大片留白**：
   - 第 27 頁（4.2 節末僅剩 1 個 2 行說明框，>90% 全白）、第 32 頁（5.4 節末僅剩 2 行正文，>92% 全白）、第 36 頁（6.3 節末僅剩 2 行正文，>92% 全白）；加上第 25 頁（章首後 ~65% 空白）與第 33 頁（章首後 ~70% 空白），導致 **第 32＋33 頁連續兩頁近乎全白**。
   - **修法**：微調對應截圖最大高度（`manual.css`）或段落／圖片排布，消除 2 行孤頁與連續大片空白。

---

### 細節（6 項，不單獨擋 PASS，建議修訂時一併處理）
1. **假名與台灣知名人物撞名**：`docs/manual/tools/seed.py:31-32` 含 **`黃子豪`**（中職味全龍投手，出現在第 13、15、16、20、23、29、31、34、35 頁截圖）與 **`陳柏霖`**（台灣演員，出現在未引用的 `score_entry_full.jpg`），建議改為無撞名假名。
2. **13 張未引用截圖留在 `docs/manual/images/`**：`boxscore_admin_top.jpg`、`games_admin.jpg`、`life_admin_off.jpg`、`life_confirm_mobile.jpg`、`life_dice_mobile.jpg`、`life_gate_mobile.jpg`、`life_lineage_mobile.jpg`、`login_desktop.jpg`、`my_team.jpg`、`roster_admin_top.jpg`、`score_entry_full.jpg`、`score_terms.jpg`、`standings.jpg`。其中 `score_terms.jpg` 有彈窗底切、`score_entry_full.jpg` 含 `陳柏霖`，建議移除未用檔案以免混淆。
3. **名詞微不一致（(d)）**：
   - 登入後首頁（`/games`）在 1.1、1.5、5.1 稱「賽程」頁，但 3.6、3.7、3.9 寫「比賽」頁，建議全篇統一（例如「比賽（賽程）頁」或一律依頁面標題稱「賽程」頁、導覽鈕稱 `比賽`）。
   - 8.4 節正文寫「歷代角色」（第 47 頁），緊鄰的收藏室截圖該區標題是「歷季回顧」，建議文字銜接說明。
   - 8.1 節說明「隊長帳號只連結到球隊，不會連結到球員本人」於一般建帳號流程正確，但技術上隊長若用同 Email 接受球員邀請仍可同時連結（`MyTeamPage.tsx:88, 97` 也為此放了 `LifeEntry`），語氣可改為「建立隊長帳號只會連結到球隊，不會自動連結到球員本人」。
4. **目錄頁（第 2、3 頁）無頁碼**：`manual.css:22-25` 刻意省略目錄頁碼（正文自第 4 頁連續印 4–47，所有 47 條目錄頁碼與實際標題頁碼 100% 相符，且 `TOC-END` 未露出、中文無缺字亂碼）。如無特殊排版需求可維持或改印頁碼。
5. **個別手機截圖細節**：`login_mobile.jpg` 與 `invite_mobile.jpg` 最下方背景圖未鋪滿露約 10% 灰白條；`standings_mobile.jpg`（p.31）隊名折成 3 行；`life_home_mobile.jpg`／`life_card_mobile.jpg`／`life_collection_mobile.jpg` 的「2026 春季聯賽」中混入 `2026/12/27` 比賽日期（因截圖當日系統時間為 2026/12/20）。
6. **1.2 節（第 6 頁）錯誤訊息表格前兩列含半形逗號 `,`**：核對 `frontend/src/pages/AcceptInvitePage.tsx:18-19` 確為系統原文照抄，屬產品文案小瑕疵。

---

### (a)–(e) 分項總評
- **(a) 正確性**：除了必修 3（排行榜門檻規則）與必修 4（8.2 節「下一步：確認」）外，其餘四種角色權限矩陣、手機 `<768px` 限制（確認 `TeamRosterPage.tsx:76` 確有 `isDesktop` 閘門）、按鈕與欄位名稱、Excel 範本欄位（`roster_import.py:17-28`）、公開頁隱私排除與 `noindex`（`PublicLayout.tsx:28-37`）、以及 6 大核心實機流程皆與實際程式一致，未見手冊虛構系統不存在的功能，亦無該角色常用功能的重大遺漏。
- **(b) 安全與隱私**：正文與 PDF 純文字皆無真實姓名、密碼、token、內部代號（T32／BL*／migration／`/api/v1`）；唯截圖踩中必修 1、2（`localhost:15791` 與 invite token）及細節 1（假名撞名）。
- **(c) PDF 品質**：全書 47 頁繁體中文字形完整、零缺字零亂碼、目錄頁碼 100% 準確且無 `TOC-END` 露出、正文頁碼 4–47 連續；但存在必修 5、6、7 的截圖裁切／模糊／蓋字與孤頁留白問題。
- **(d) 可讀性**：語氣親切、句構完整、非工程師易讀，台灣棒球用語自然（打序、四壞、奪三振、完賽等）；僅細節 3 兩處用語小不一致。
- **(e) README 重產指令**：已於隔離暫存副本實測 `build_pdf.py` 成功產出 47 頁、退出碼 0，指令正確可用。

---

### (f) 產品問題查核（只記錄不修）

#### 指定必查 4 項（皆已驗證屬實）
1. **問題 #1：已完成比賽的計分表按「儲存」出現「資料已被其他人更新」，再按「重新載入最新資料」將比賽默默改成「修訂中」且無提示**
   - **驗證**：**屬實（本機實機已重現）**。
   - **重現步驟**：進入任一場 `status="final"` 比賽的 `/games/{id}/score-entry` → 欄位唯讀且「完賽」停用，但「儲存」按鈕仍可點 → 按「儲存」→ 出現紅色橫幅「資料已被其他人更新，無法直接儲存。」→ 按「重新載入最新資料」→ 頁面重整後，查詢 `GET /api/v1/games/{id}` 狀態已直接變成 `"reopened"`（無任何確認框或提示），該場暫時從排行榜／戰績移除。
   - **原因（檔案與行號）**：
     - `frontend/src/pages/ScoreEntryPage.tsx:785`：「儲存」按鈕未傳 `isDisabled={readOnly || saving}`（同頁 `line 797` 的「完賽」按鈕有傳）。
     - `backend/app/api/games.py:72-76`：對 `final` 比賽 `PUT` 回 `409 conflict`（`"game status 'final' cannot be edited directly; reopen it first"`）。
     - `frontend/src/pages/ScoreEntryPage.tsx:480-481`：把所有 `409` 一律當成版本衝突 `setConflict(true)`。
     - `frontend/src/pages/ScoreEntryPage.tsx:627-635`：`handleReopenAndReload` 無條件呼叫 `reopenGame(id, "資料版本衝突，重新載入修正", dataVersionRef.current)` 再 `window.location.reload()`。
   - **嚴重程度**：**嚴重**（誤觸即可在無確認下撤銷正式比賽並影響全聯盟排行榜與野球人生修訂流程）。
   - **是否為既有行為**：**是**（BL02 之前即存在，BL02 審查時亦曾記錄）。
2. **問題 #2：系統管理員登入後賽程頁 `/games` 回 422**
   - **驗證**：**屬實（本機實機已重現）**。
   - **重現步驟**：以 `super_admin` 登入 `/login` → 自動導向 `/games` → 前端發出 `GET /api/v1/games`（無 `?league_id=`）→ 後端回 **422**（React Query 重試 3 次後畫面顯示「無法載入賽程」）。
   - **原因（檔案與行號）**：
     - `frontend/src/pages/LoginPage.tsx:22, 35`：登入後預設一律 `navigate("/games")`，未依角色分流 `super_admin` 至 `/admin/leagues`。
     - `backend/app/api/deps.py:104-108`：`get_readable_league_id` 對未帶 `league_id` 參數的 `super_admin` 回 `422 invalid_input`。
   - **嚴重程度**：**重要**（系統管理員每次登入第一眼就看到紅字錯誤）。
   - **是否為既有行為**：**是**。
3. **問題 #6：`/schedule` 沒有限制管理員**
   - **驗證**：**屬實（本機實機已重現，但僅限前端畫面、後端有擋）**。
   - **重現步驟**：以隊長（`power`）或球員（`user`）登入，瀏覽器網址列直接輸入 `/schedule` → 看到完整的「手動新增賽程」與「Excel 批次匯入賽程」表單（無導離）；若送出請求，後端回 **403**。
   - **原因（檔案與行號）**：
     - `frontend/src/App.tsx:162-169`：`/schedule` 僅包 `<RedirectSuperAdmin>`，未包 `<RequireRole roles={["admin"]}>`（僅在 `AppLayout.tsx:127` 隱藏導覽列入口；同檔 `/games/new` 與 `/games/:gameId/score-entry` 亦同）。
     - 後端權限完整：`backend/app/api/seasons.py:36-40`、`schedule_import.py:34-38, 53-59`、`games.py:104-109` 均強制 `_require_admin`（實測隊長打 `POST /api/v1/seasons` 回 `403`）。
   - **嚴重程度**：**細節**（無越權寫入風險，屬前端路由守衛缺失）。
   - **是否為既有行為**：**是**。
4. **問題 #21：`backend/app/db/seed.py` 使用真實球員姓名**
   - **驗證**：**屬實**。
   - **證據（檔案與行號）**：`backend/app/db/seed.py:121-132` 的 `_PLAYER_TEMPLATES` 寫死 9 位真實台灣職棒球星姓名（王建民、陳金鋒、彭政閔、張泰山、林智勝、陳鏞基、高國輝、郭嚴文、潘武雄）。
   - **使用範圍查核**：
     - `render.yaml` **不會**自動執行 `app.db.seed`；自動化測試僅 `backend/tests/test_seed.py` 呼叫。
     - **但 `DEPLOY.md:78`** 明確把 `python -m app.db.seed` 列為部署步驟第 4 步；若維運人員照表操課在正式或預備環境執行，就會把真實球星姓名（與弱示範密碼 `ChangeMe123!`）寫入資料庫。
   - **嚴重程度**：**重要**（姓名權／合規風險＋與部署文件交互影響）。
   - **是否為既有行為**：**是**（Phase 1 初始即存在；本次手冊 `docs/manual/tools/seed.py` 已另用虛構名單，未引用此檔）。

#### 額外抽查與本機走查新發現（均為既有行為，只記錄不修）
- **抽查屬實的既有產品問題**：
  - 賽程列表 `/games` 不顯示對戰隊伍（`GamesListPage.tsx:43-59`）— **重要 UX**；
  - 手機排行榜隱藏非排序欄且預設依全壘打排序，手機上無法切換排序欄（`LeaderboardsPage.tsx:82, 219`）— **重要 UX**；
  - 已有球季後無介面建立新球季（`SchedulePage.tsx:67`）— **重要**；
  - 管理員無法在 UI 查看／撤銷邀請（`TeamRosterPage.tsx` 未接已存在的 `GET/DELETE` 邀請端點）— **細節／重要**；
  - 戰績分組編輯器對尚無完賽紀錄的球隊顯示空白（`StandingsPage.tsx:170-173`）— **細節**；
  - 登入失敗／Excel 匯入／伺服器驗證錯誤訊息為英文（`auth.py:84` 等）— **細節**。
- **本機實測新發現（既有行為，建議另開任務）**：
  - **從比賽紀錄表按「重新開放修訂」跳轉到計分表後，首次按「完賽」觸發誤報 409**：`BoxscorePage.tsx:218-219` 呼叫 `reopenGame` 後直接 `navigate(/games/${game.id}/score-entry)`，未清除 React Query 的 `["score-entry-init", gameId]` 快取；`ScoreEntryPage.tsx:167`（`if (seeded || !initialDataQuery.data) return;`）掛載時立即用舊快取的過期 `data_version` 初始化並鎖定 `seeded=true`，忽略背景抓回的新版資料，導致管理員直接按「完賽」時收到 409 並顯示「資料已被其他人更新，無法直接儲存。」（**重要**，既有行為）。


---

## M01 — 審查 2

**結論：PASS**
發現：嚴重 0、重要 0、細節 6

### 審查範圍
- `docs/manual/StatsCenter使用手冊.pdf`（42 頁，逐頁轉 PNG 全部重看）
- `docs/manual/images/`（45 張 `.jpg` 截圖，逐張重看並核對與 HTML 引用 100% 一致）
- `docs/manual/manual.html`、`docs/manual/manual.css`、`docs/manual/README.md`、`docs/manual/tools/seed.py`、`docs/manual/tools/capture.py`
- 對照實際程式：`backend/app/services/leaderboard.py`、`frontend/src/pages/LeaderboardsPage.tsx`、`frontend/src/pages/life/DiceStep.tsx`、`frontend/src/pages/life/LifeHomePage.tsx`、`frontend/src/pages/life/LifeCollectionPage.tsx`

### 實跑指令與結果
1. **PDF 42 頁全頁轉圖與全文萃取**（輸出至 `mktemp -d` 暫存目錄）：
   - `swift docs/manual/tools/pdftool.swift render docs/manual/StatsCenter使用手冊.pdf "$TMP" all 1.3` → 產出 `page-001.png`～`page-042.png`（共 42 頁），`rc=0`。
   - `swift docs/manual/tools/pdftool.swift text docs/manual/StatsCenter使用手冊.pdf > "$TMP/pdf_text.json"` → 42 頁純文字完整萃取，`rc=0`。
2. **README 重產指令驗證（(e)）**（於隔離暫存副本執行，未改動 repo）：
   - `backend/.venv/bin/python "$TMP/docs/manual/tools/build_pdf.py"` → 輸出 `已產生 docs/manual/StatsCenter使用手冊.pdf，共 42 頁`，頁數 42、`rc=0`。
3. **獨立程式掃描（HTML、PDF 全文、磁碟截圖與目錄頁碼）**：
   - 圖片引用：磁碟 45 張＝HTML 實際引用 45 張（未引用 0、缺失 0）。
   - 敏感／內部字串掃描（`localhost`、`127.0.0.1`、port、`/invite/`、hex token、`/api/v1`、`T\d{2}`、`BL\d+`、`M01`、migration、`statscenter_`、示範密碼、舊假名／職棒球員與球隊名、`2026 春季聯賽`、非 `example.com` Email）：HTML 與 42 頁 PDF 全文 **0 命中**。
   - 目錄頁碼核對：52 條 `data-toc` 標題與第 2–3 頁目錄頁碼 **100% 吻合**；正文頁碼 4–42 連續無缺跳，第 1 頁封面與第 2–3 頁目錄無頁碼／頁首，`TOC-END` 標記透明隱藏未露出。
   - 名詞計數：`「賽程」頁` 12 次、`「比賽」頁` 0 次、`2026 年度聯賽` 1 次、`游家諭` 1 次、`游家豪` 0 次。

---

### (a) 審查 1 必修 7 項與細節 6 項逐項複查

#### 必修 7 項
1. **【嚴重 1】`sa_leagues.jpg` 露出 `http://localhost:15791/p/morning-league`** — ✅ **已修正（第 8 頁）**
   - 截圖已替換為 `https://stats.example.com/p/morning-league`，管理員信箱為 `admin@example.test`、`admin2@example.test`，無本機網址與 port。
2. **【嚴重 2】`invite_link_dialog.jpg` 露出本機網址與真實邀請 token** — ✅ **已修正（第 14 頁）**
   - 截圖連結欄位已替換為 `https://stats.example.com/invite/範例連結代碼`，背景名單 Email／電話欄全空，無真實 token 或本機網址。
3. **【重要 1】3.13 與 7.7 節排行榜「僅顯示達規定門檻」規則錯誤且截圖自相矛盾** — ✅ **已修正（第 22–23、30、33 頁）**
   - `3.13`（第 22–23 頁）、`6.1`（第 30 頁）、`7.7`（第 33 頁）均改為正確說明：勾選門檻只有在依**比率項目**排序時才會隱藏未達門檻球員，依累積項目排序時未達門檻者仍會以淡色附 `(未達門檻)` 顯示。
   - 電腦版 `leaderboards.jpg`（第 23 頁）已改為依 `打擊率 ↓` 排序並勾選門檻，且 `seed.py` 補入全壘打／長打差異，排行呈現 `.500`～`.333` 多層次結果，不再全員 0 分並列。
4. **【重要 2】8.2 節創角步驟漏寫「下一步：確認」按鈕** — ✅ **已修正（第 36 頁）**
   - `8.2` 步驟 7（`manual.html:583`）已補上「五顆骰子都放好後，下方的 `下一步：確認` 會從灰色變成可以按，按下去進入確認畫面」，與 `DiceStep.tsx:206-212` 一致。
5. **【重要 3】多張截圖裁切或模糊難讀** — ✅ **主要問題均已修正**
   - `schedule.jpg`（第 16 頁）：改以寬視窗截圖，`後攻（主隊）` 欄與下拉選單完整呈現。
   - `score_entry_top.jpg`（第 17 頁）：完整呈現局數表、客隊打擊 9 列與 `+ 新增打者`，乾淨收在投手表頭之前，無橫切。
   - `boxscore_admin_1/2/3.jpg`（第 19–20 頁）：拆為三張全寬截圖（上段成績、中段 MVP／按鈕／戰報計分板、下段賽後報導與媒體牆），文字與計分板均清晰可讀。
   - `public_reports.jpg`＋`public_report.jpg`（第 31 頁）：改為垂直堆疊，列表與單篇戰報標題、比分、內文與逐局比分皆可讀。
   - `games_mobile.jpg`（第 26 頁）底緣第 10 列仍有捲動邊緣切字，詳見下方細節 1（上方 9 列完整清楚，不影響閱讀與操作，不列必修）。
6. **【重要 4】五組手機長截圖自動分割切字、重複列且標籤蓋住內容** — ✅ **全部已修正（第 27、39、40、41、42 頁）**
   - 移除原本的 HTML JS 固定高度切片，改由 `capture.py` 的 `save_split` 於 DOM 區塊邊界切成 `_1.jpg`／`_2.jpg` 並於圖外上方標註 `上段`／`下段（接在左邊上段之後）`。
   - 五組並排頁（第 27 頁 `boxscore_mobile_1/2`、第 39 頁 `life_home_mobile_1/2`、第 40 頁 `life_card_mobile_1/2`、第 41 頁 `life_challenge_mobile_1/2`、第 42 頁 `life_collection_mobile_1/2`）均無切字、無重複列、無標籤蓋字，且兩欄外框等高整齊。
7. **【重要 5】多頁 2 行孤頁與連續近全白頁** — ✅ **已修正（47 頁 → 42 頁）**
   - 原本第 27、32、36 頁的 2 行孤頁及第 32＋33 頁連續近全白頁均已消除；第 4、5、6 章均完整收頁。剩餘較疏頁面僅第 36 頁（約 52%，因第 37 頁為雙欄長手機截圖）及正常章／節尾頁（第 24 頁 ~65%、第 33 頁 ~67%、第 40 頁 ~75%、第 41 頁 ~62%、第 42 頁 ~64%），均在合理出版範圍內。

#### 細節 6 項
1. **假名重取**：`seed.py` 全部 51 個人名已重新生成，`黃子豪`、`陳柏霖` 與 `游家豪` 均已移除，`manual.html:107` 範例球員同步改為 `游家諭`（第 6 頁，與第 5 頁 `invite_mobile.jpg` 一致）。✅
2. **移除未引用截圖**：19 張舊未引用檔已清除，現存 45 張 100% 有引用。✅
3. **名詞統一**：全篇統一「賽程」頁（12 次，「比賽」頁 0 次）與導覽鈕 `比賽`；`8.1`（第 34 頁）修正為「不會自動連結到名單上的球員本人」；`8.4`（第 40、42 頁）已銜接「歷季回顧」與角色首頁「歷代角色」。✅
4. **目錄頁無頁碼**：維持封面與第 2–3 頁目錄無頁碼、正文 4–42 連續，排版乾淨一致。✅
5. **手機截圖灰條與賽季名稱**：`login_mobile.jpg` 與 `invite_mobile.jpg`（第 5 頁）底部灰白條已透過 `save_backdrop` 裁除；賽季名稱已改為「2026 年度聯賽」（不再出現春季與 12 月矛盾）。✅
6. **1.2 節（第 6 頁）半形逗號**：仍與既有前端 `AcceptInvitePage.tsx:18-19` 原文一致。

---

### (b) 42 頁 PDF 與 45 張截圖全面複檢摘要
- **PDF 42 頁逐頁重看**：全部 42 頁繁體中文字形正常、無缺字（tofu）與亂碼；頁碼 4–42 與檔名逐頁對應；右上角頁首一致；目錄 52 條頁碼 100% 對應實際標題頁；無新增蓋字、破版或空白頁回歸。
- **45 張截圖逐張重看**：45/45 張均清晰對得上手冊內文與圖說，隱私／資安 45/45 全過；僅細節 1、5 所列之捲動邊緣微瑕，未見會誤導操作或明顯影響閱讀之缺陷。

---

### (c) 獨立安全與隱私複掃
- **網址與機敏資訊**：HTML、42 頁 PDF 全文與 45 張截圖均無 `localhost`、`127.0.0.1`、port（`:15791`／`:18791`）、真實 invite token、密碼、內部路徑 `/api/v1`、內部代號（`T32`、`BL*`、`M01`、migration 檔名、資料庫名稱）。唯一出現的網址僅為脫敏範例 `https://stats.example.com/p/morning-league`（第 8 頁）與 `https://stats.example.com/invite/範例連結代碼`（第 14 頁），示範信箱皆屬 `@example.test`。
- **51 個新假名撞名檢查**（`docs/manual/tools/seed.py:19-34`）：
  - 工作人員 3 名（林沛彤、沈怡蓁、張晏齊）與四隊球員 48 名（周以澄、許岑維、蔡亦翔、江承澔、謝昀軒、洪柏甫、曾冠穎、游家諭、葉品樺、賴俊愷、簡士淳、白亦謙；吳承叡、鄭宇岑、劉柏諺、黃子澈、楊凱靖、邱信叡、潘冠勻、傅俊霆、方立衡、石家禾、范書謙、唐睿澤；陳柏甫、林冠澔、高子翊、羅偉綸、梁家叡、宋承睿、溫柏亨、鍾昊澄、姜立恆、龔家緯、侯宇岑、孟哲諺；何俊叡、呂冠澔、施宇翊、蘇柏諺、盧建穎、余承澤、杜冠勻、康家緯、柯宇澈、汪志衡、顏睿亨、嚴承謙）逐一檢核，未見與台灣職棒（中職／旅外）現役或知名退役球員、或知名台灣公眾人物撞名。

---

### (d) 改寫段落對照程式查核
- **`3.13`（第 22–23 頁）、`6.1`（第 30 頁）、`7.7`（第 33 頁）**：對照 `backend/app/services/leaderboard.py:114-115, 138-139` 與 `frontend/src/pages/LeaderboardsPage.tsx:81-83, 116-120`，比率項目才套用門檻過濾、累積項目僅淡化加註 `(未達門檻)` 的描述正確（唯兩處細微精確度補充列於細節 2、3）。
- **`8.1`（第 34 頁）**：隊長帳號建立流程與球員連結關係說明正確。
- **`8.2`（第 36 頁）**：步驟 7 `下一步：確認` 與 `DiceStep.tsx:206-212` 一致。
- **`8.4`（第 40、42 頁）**：收藏室「歷季回顧」與角色首頁 `歷代角色` 連結與 `LifeCollectionPage.tsx:86-90`、`LifeHomePage.tsx:81-84` 一致。
- **名詞統一**：全篇一致使用「賽程」頁與上方導覽鈕 `比賽`。

---

### 必修項目
無。

### 細節（6 項，不擋 PASS，日後再版可順手微調）
1. **兩張手機列表截圖底緣有捲動邊緣切字**：
   - `games_mobile.jpg`（第 26 頁，尺寸 `780×1688`＝`390×844`）：最底第 10 列 `2026-04-11`／`比賽紀錄表` 的第二行文字（`11`、`錄表`）在底緣被橫切。
   - `leaderboards_mobile.jpg`（第 29 頁左圖，尺寸 `780×1594`＝`390×797`）：第 10 列 `鄭宇岑` 下方露出第 11 列 `黃子澈` 最上緣約 15–20% 字頂。
   - 原因研判：`capture.py:73-78` 在 `full=False` 仍以 `full_page=True` 搭配 `clip` 截圖（未先 `flatten()`／`tall()`），且 `safe_edge` 逐個文字行框避讓時遇到跨兩行單元格或 `<tr>` 邊界未完整跳到上一列之上。因上方 9–10 列完整清晰、未誤導操作且不影響閱讀，不列必修。
2. **`3.13` 比率項目清單漏列「被打擊率」**：`manual.html:392`（第 23 頁）列舉受門檻過濾的比率項目寫「打擊率、上壘率、長打率、OPS，以及防禦率、WHIP」，對照 `backend/app/services/leaderboard.py:29`（`PITCHING_RATE_COLUMNS = ["era", "whip", "oppavg"]`）實際還包含 `被打擊率`。
3. **`7.7` 手機排行榜排序說法略簡化**：`manual.html:539`（第 33 頁）寫「手機上的排行榜固定依全壘打排序，所以會看到淡色的球員」，對預設「打擊排行」正確；若切換到「投手排行」，手機改依「防禦率」（比率項目）排序（`LeaderboardsPage.tsx:118`），此時勾選門檻會直接過濾未達門檻投手。
4. **`3.9` MVP 下拉選單名稱微差**：`manual.html:349`（第 21 頁）寫「在 `選擇 MVP` 選單選出單場 MVP」，對照第 20 頁截圖實際畫面標籤為 `MVP`、下拉預設值為 `未設定`。
5. **零星截圖構圖微瑕**：`schedule.jpg`（第 16 頁）右側 `後攻（主隊）` 下拉框緊貼白卡右邊框（約 2px 留白）；`life_admin_overview.jpg`（第 35 頁）最底部露出下一張「能力開關」卡片標題（無切字）；`public_home.jpg`（第 30 頁）右上賽季選單截斷為 `2026 年度聯賽（本...`；`standings_mobile.jpg`（第 29 頁）隊名折成 3 行與勝差右緣淡出係網站手機版原生呈現。
6. **`1.2` 錯誤訊息表格（第 6 頁）**：前兩列仍為半形逗號（與前端 `AcceptInvitePage.tsx:18-19` 一致）。

### 未驗證事項
- 未重新執行 `stack.py up` + `capture.py` 實機重拍（本次僅針對既有成品 42 頁 PDF、45 張截圖與 `build_pdf.py` 文字重產路徑進行全面驗證）。

### 回退方法
- `docs/manual/` 皆為未追蹤新檔，未修改任何應用程式、測試或資料庫設定；如需回退直接移除 `docs/manual/` 即可。

## BL17 — 審查 2

**結果：FAIL。必修 1 項（README 文字修正，約 4 處，不需重跑），細節 5 項。**

審查 1 的 4 項必修與細節 1–8 都已確實修正。補充實驗 S1–S4 都走產品路徑，我重算的數字全部一致。主模擬的結果檔沒有變，我也用小規模重跑確認腳本修改不影響主流程。

只剩一處會讓 Kris 做出錯的決定：**README 把「投手成長過快」歸因於投手兼打擊，並說改用 DH 制後成長就貼合規格。但 S3 的資料其實顯示相反的結果。**

### 實跑與檢查
- **主結果檔沒有被改動**：`results_raw_characters.json`、`results_summary.json` 的 sha 與審查 1 記錄的完全相同。
- **腳本修改不影響主流程**：腳本在 11:58 修改過，我以目前版本用 `--seeds 1 --paired-seeds 1` 重跑一次：
  - 包裝與審查 1 相同（前綴 `statscenter_rv_bl17_`，輸出寫到 scratch），另設 `PYTHONDONTWRITEBYTECODE=1` 與 `-B`。
  - 執行約 6 分鐘，以 0 結束。
  - `results_raw_characters.json` 的 sha（`10a92730…`）**與審查 1 用舊版腳本的結果完全相同**；summary 只差耗時、時間戳與庫名。
  - 這次 `handoff/bl17/` 沒有留下 `__pycache__`。sc-coder2 已刪除審查 1 時的那一個。
- **重算**：直接讀 `results_supplemental.json` 與 `results_raw_characters.json` 重算。S1–S4 以及 README 中所有新的數字（含群集 CI、總量比、DH 列）**全部一致**。
- **環境**：
  - 四個既有庫只做唯讀查詢：statscenter=`20261219_0022`，其餘三個=`20261208_0017`；都沒有 `bl17` 開頭的聯盟。
  - 沒有殘留 `statscenter_bl17_*`；我建的 `statscenter_rv_bl17_*` 已由腳本自行刪除。
  - 沒有我啟動的行程。
- **`handoff/bl17/` 以外的變動**：審查 1 之後有變動的是 `docs/manual/`（M01）、`handoff/BASEBALL_LIFE_DESIGN.md`（11:52，§14 已改為「五種出身」）、`handoff/BASEBALL_LIFE_TASKS.md`、`.ruff_cache`。這些看起來是 planner 與 M01 的工作，與 BL17 的腳本無關；我沒有逐一追查是誰改的。

### (a) 審查 1 必修與細節
| 項目 | 狀態 |
|---|---|
| 必修 1：出身中文名稱 | ✅ 全文改為產品畫面用字（§3.1 附五種出身、流派與八項屬性的對照） |
| 必修 2：未知出賽／全開 | ✅ 改稱「M1 可開的資料能力全開（不含代跑政策開關）」；用 S1 實跑拆成 245 張可救回、253 張純守備；純守備另列為規格 §14 與實作的落差 |
| 必修 3：說過頭 | ✅ 0 安打改為分層說明，並列出 38.5%；混合型參數標為「尚未模擬」，也不列入核定選項 |
| 必修 4：規格 §10.1 | ✅ 引用 §2.3 與 §10.1，實跑兩組對照組，列出三個供 Kris 核定的選項 |
| 細節 1–8 | ✅ 都已處理（用詞、群集 CI、15–18 場、純打者兩種定義、占比兩種口徑、相關係數註解、假設排序、0.733）；細節 7 的假設排序有誤，見必修 |

### (b) 補充實驗
- **S1（代跑政策開關）**：
  - 498 張 = 245 張（有得分、盜壘或盜壘刺）+ 253 張（純守備）。開啟開關後，未知卡片剛好剩 253 張，前後吻合。
  - 原本 1–5 場的 81 人中有 20 人受惠，全組平均 +1.04 [0.64, 1.48]；受惠者本人 +4.20 / +5.96。
  - 配對方式是用 (seed, player_idx) 對照舊的原始結果，主流程可重現（見上），所以配對有效。
- **S2（固定先發整季 0 安打）**：
  - **做法**：每隊挑 2 名固定先發非投手，**把安打改成出局**（打數不變，h、二壘打、三壘打、全壘打歸 0，打點只保留高飛犧牲打的部分；沒有保送的場次一併清除得分與盜壘）。比分與勝負不變，然後走完整的產品結算。
  - **結果**：72 人、平均 13.19 場（9–17）、+51.74 / +68.20、徽章 97.2%（70 人拿 `season_games_10`），都一致。
  - **不會失真**，但有兩點應知道（細節 1）：
    1. 這些球員保留了原本實力層級的保送率（平均 6.88 次），所以「靠選球」的部分偏樂觀；真實整季 0 安打的人多半也很少保送。
    2. 試辦預設下出賽基本分占他們成長的 89.2%，README 有列出。結論應讀成「整季有出賽就有基本成長和出賽徽章」，而不是「有表現成果」。
- **S3（DH 制）**：數字一致，但**解讀錯誤**，見必修。
- **S4（規格 §10.1 對照組）**：
  - **做法**：走真實創角 API 選 campus 並確認後，把 `initial_attributes` 改成「每項 −2 再加上對照組的加成」。這確實繞過了創角 API 的出身驗證。
  - **但不會讓結論失真**：結算引擎與 settlement 完全不讀 `origin_code`（只有年度報告的文字用到），成長只依 `initial_attributes` 計算。
  - **結果**：+5.96 / +0.02 / −0.03（全開 +5.98 / +0.02 / −0.00），一致。
  - 選項 B 提到「各項 +1，總和 +8」沒有實跑，但屬於代數推論，也已寫明會比專長型少 2 點，可以接受。

### (c) 前後一致
- **主表與 supplemental 數字吻合**：README 既有的主表數字與新增的 supplemental 數字來自不同時間的執行，但主流程經我重跑證實沒有被腳本修改影響；README 各處引用的同一數字（例如 73.04 / 67.79、93.57 / 59.5%）前後一致。
- **「同一版腳本」的說法不精確**（細節 2）：主結果檔是 11:33 用前一版腳本產生的。不影響結果，但措辭應改為「主結果由前一版產生，經比對主流程未變」。

### (d) 重讀全文
- **界線畫得清楚**：「足以支持」與「不足以支持」分在 §二 (A)(B)。白話結論每段都先寫「是否建議試辦前處理」，大幅改善了可讀性。
- **混合型參數**：已從核定選項移除。
- **新的說過頭（必修）**：DH 結論，見下。

### 必修（1 項）
1. **DH 制的結論把原因說反了**
   - **README 的說法**：
     - §1.4：「改用 DH 制後，15–18 場整體平均立刻降為 +70.70（94.4%），非常貼合規格預期」。
     - §5 假設 1：「投手是否兼進打線（影響最大）……S3 證實一旦投手不打擊……即刻有 94.4% 精準落入 60–90」。
     - §2(B)4：「投手兼打擊造成的高成長落差……已由 DH 實跑證實差距巨大」。
   - **這些說法都會讓 Kris 讀成**：「投手成長過快是因為投手也打擊；聯盟若採 DH 就沒問題，不必調整投球事件」。
   - **資料顯示的其實是**：
     - **每場成長**：DH 下投手 **7.58**、純打者 4.42（1.72 倍）；全開下 8.75 vs 5.89（1.49 倍）。兼打擊時投手每場是 6.90 / 8.29，**DH 下反而更高**。
     - 投手整季總量下降（90.20 → 66.59），**只是因為模擬的 DH 讓投手只在登板時出賽**（平均 13.07 場 → 8.78 場）。
     - 15–18 場組貼合規格，是因為投手幾乎都掉出這個組（只剩 2 人，平均 96.87 / 116.18，仍高於 90）；同時打線空位由板凳野手補上（每場 3 打席），純打者在這個組的人數從 39 增加到 124。
   - **所以**：投手成長快的主因是投球事件（出局數、三振）加上 STA 的出賽額外加成，**不是打擊**。一位在 DH 聯盟登板 15 場以上的投手，依每場 7.58 估算約 +110。
   - **另外**：模擬的 DH 同時假設「投手不登板時完全不上場」，真實業餘聯盟的投手常在其他場次守其他位置；這是兩個假設混在一起。
   - **要改的地方**：§1.4、§2(B)4、§5 假設 1、§6 第 7 點。
     - 改寫為：DH 只改變投手的出賽場數，不改變投手每場的成長速度；投手每場成長約為純打者的 1.5–1.7 倍，與是否 DH 無關。
     - 15–18 場組的 94.4% 是組成改變造成的。
     - 「投手成長速度」應列為試辦前要決定或要觀察的項目。
   - **不需要重跑**，用 `results_supplemental.json` 與原始檔就能算出每場成長。

### 細節（5 項，不阻擋）
1. S2 的 0 安打者保留了原本實力層級的保送率（平均 6.88 次）。結論應讀成「整季出賽就有基本成長和出賽徽章」；「選球成長」的部分偏樂觀。
2. 「所有主模擬與增補實驗皆由同一版腳本執行」不精確：主結果由前一版產生，主流程經比對未變。
3. S3 的 DH 衍生同時改變了野手的出賽（板凳補位），DH 列與兼打擊列的純打者比較，也混入了出勤改變的影響。
4. S4 的覆寫方式應在 README 註明「結算不讀 `origin_code`，所以覆寫初始值不影響成長計算」，讓讀者知道這不是繞過驗證造成的假象。
5. S2 的徽章 97.2% 幾乎全是出賽 10 場的徽章；這個徽章任何整季出賽的人都拿得到，不是「0 安打者特有的成果」。

## BL17 — 審查 3

**結果：PASS。沒有必修，細節 4 項（都不影響方向或決定）。**

審查 2 的必修（DH 歸因說反）已正確改寫：README 現在一致說明「DH 只改變投手出賽場數，投手每場成長仍明顯快於純打者」，並把「投手每場成長速度」列為試辦前由 Kris 決定或重點觀察的項目。細節 1–5 也都已處理。

### (a) 必修與細節逐項確認
- **必修（DH 歸因）**：已修。§1.4、§2(A)#7、§2(B)#4、§4.4（新增每場成長對照表與計算方式、15–18 場組組成改變的註記）、§5 假設 1、§6 #7 都改為同一說法；寫明本模擬的 DH 混入「投手不登板時完全不上場」的假設，以及板凳野手補位改變了純打者出勤。
- **細節 1（S2 保留保送率）**：已修，§1.1 與 §4.1(C) 都註明選球成長偏樂觀。
- **細節 2（「同一版腳本」）**：已修，§3.2 改為「主結果由前一版產生、主流程經重跑驗證未變」。
- **細節 3（S3 改變野手出勤）**：已修，§4.4 註記與 §5 假設 1。
- **細節 4（S4 結算不讀 `origin_code`）**：已修，§4.2(A)。
- **細節 5（S2 徽章是通用出勤徽章）**：已修，§1.1 與 §4.1(C)。
- **每場成長 8 個數字重算**（非 DH 由 `results_raw_characters.json` 依 `total_pitch_outs` 分組以 Σ成長 ÷ Σ計入場數；DH 由 `results_supplemental.json -> s3_dh_pitchers_no_batting.<cap>.pitchers_all / pure_batters_all` 以平均成長 ÷ 平均場數），全部吻合：

| 賽制·開關 | 投手 (n=123) | 純打者 (n=417) | 倍率 | ×15 場 |
|---|---:|---:|---:|---:|
| 非 DH·試辦預設 | 90.20 ÷ 13.07 = 6.90 | 41.74 ÷ 9.40 = 4.44 | 1.55 | 103.5 |
| DH·試辦預設 | 66.59 ÷ 8.78 = 7.58 | 54.68 ÷ 12.37 = 4.42 | 1.72 | 113.8 |
| 非 DH·全開 | 108.40 ÷ 13.07 = 8.29 | 55.99 ÷ 9.40 = 5.96 | 1.39 | 124.4 |
| DH·全開 | 76.82 ÷ 8.78 = 8.75 | 72.87 ÷ 12.37 = 5.89 | 1.49 | 131.2 |

  另核對 DH 列其他數字：15–18 場組 n=126、70.70、94.4%；該組投手 n=2、96.87 / 116.18；純打者 n=124；強打−弱打差 +7.58 / +15.00；出賽占比 72.32% / 70.56%、55.92% / 54.85%，全部與 JSON 一致。

### (b) 腳本與結果檔未變
- `results_raw_characters.json` `d25caa48d53c…`、`results_summary.json` `3cdfcd5e2d7d…`：與審查 1、2 相同。
- `simulate_shadow_trial.py`（`13acfaf92df7…`，98,036 bytes，11:58:35）、`results_supplemental.json`（`6f8a02726811…`，103,651 bytes，12:11:23）、`_env.py`（`caa168c17ea6…`）：審查 2 沒有記下前兩者的完整 sha，但檔案大小與修改時間和審查 2 當時（12:14 的 `stat` 輸出）完全相同，`_env.py` sha 相同。只有 `README.md` 變動（13:17）。
- `handoff/bl17/` 無 `__pycache__`。本次未建資料庫、未執行模擬，只用 `python3 -I -B` 讀 JSON。

### (c) README 全文通讀
白話結論、(A)/(B) 界線、各表格與核定選項彼此一致，沒有新增說過頭的地方。只有以下細節：
1. **倍率範圍寫「1.5–1.7 倍」，但表上非 DH·全開是 1.39 倍**（§1.4、§2(A)#7、§4.4 判讀、§6 #7）。應寫「約 1.4–1.7 倍」。方向（投手明顯較快）不變。
2. **「DH 不改變投手每場成長速度」與同句「DH 下每場反而更高（6.90→7.58）」字面矛盾**（§4.4 判讀、§2(B)#4）。較精確的說法是「DH 不會降低投手每場成長速度」。
3. **「登板 15 場約 +110」是每場均值乘 15 的線性估計**：沒有計入 60/80 的減速；全體投手的均值也混了後援。實測僅有的 2 名 15–18 場 DH 投手是 96.87（試辦預設）。README 在 §6 #7 有並列實測值，但 §1.4 與 §2(A)#7 只寫 +110。兩者都高於 90，決定方向相同。
4. **§3.2「逐位元一致」**：我驗證的是逐角色原始結果（raw）逐位元相同；summary 只差耗時、時間戳與庫名。說法可接受，但嚴格來說不是兩檔都逐位元一致。

### (d) 給 Kris 的摘要

**這份影子試算可以確定的事**（來自公式或產品事實，不受模擬假設左右）
- 結算全程走真實產品路徑（創角 API、核心定稿、worker 結算、封季），沒有另寫成長公式。
- 校園球隊 +16 在單季內不會被減速回收，季末固定領先其他出身約 +6；改為總和 +10 就立即公平。
- 素人出身在 M1 沒有「前慢後快」，和二刀流一樣全 1.0 倍，與創角畫面說明不符。
- 投手世家連純打者選都占優（約 +1.7～+2.2），因為續航的出賽基本分最高且被 1.3 倍。
- 試辦預設開關（只開核心 3 項）下，力量、速度、守備、控球沒有表現事件；野手世家對純打者是唯一負報酬。
- 投手每場成長約是純打者的 1.4–1.7 倍，聯盟採不採 DH 都一樣。
- M1 資料能力全開＋現行參數，連純打者打滿 15–18 場都超過 90。
- 「只守備」的上場在任何開關下都無法認定出賽（約一半的未知出賽卡片），與規格 §14 有落差。

**需要 Kris 在試辦前決定的事**
1. **校園球隊初始點數**：A 依 §10.1 改「各項 +1、另選兩項 +1」（需補 UI）；B 固定 +10（例如各項 +1 再固定加兩項，不需改 UI）；C 試辦暫留 +16。**建議 B**：成本最低，且已實測公平；A 留到公開版再做。不建議 C，結果已知不公平。
2. **素人出身**：從 M1 創角暫時移除，或在畫面標註「本季無階段加權」。**建議標註**（保留選項、說明誠實）；若不想讓玩家選到一個等同二刀流但上限較高的流派，就移除。
3. **代跑政策開關 `accept_indirect_pinch_run`**：開或關。**建議開**：可救回約一半的未知出賽，受惠者每季多 +4～+6，且只認有得分或盜壘紀錄的列。
4. **試辦聯盟可開的能力開關**：先和聯盟盤點。若只能開核心 3 項，**建議**畫面提醒四項屬性本季沒有表現事件，並說明野手世家在此設定下偏弱（或暫不提供）。
5. **投手成長速度與投手世家**：A 維持現狀、列為試辦重點觀察；B 修訂規則（例如出賽基本分不套流派加權，或調降續航的出賽額外加成）。**建議 A 加明確停損點**：具體倍率沒有真實資料支持，模擬數字不宜直接定死。但要先定好試辦中多少場、投手總分超過多少就調整。若試辦聯盟有固定先發投手會登板 15 場以上，就傾向試辦前先採 B 的方向。
6. **若試辦會開全部資料能力**：現行參數會超速。**建議**試辦前先決定是接受超速並觀察，還是採保守的整體縮減。`R1_scaled_075` 只是方向參考，不是核定值。

**可以帶進試辦觀察的事**
- 出賽基本分與表現成長的實際占比（模擬 73% / 56%，受出勤假設影響）。
- 控球（CTL）實際觸發率（模擬投手 16.3%，高度依賴保送率）。
- 投手實際登板場數，以及不登板時是否守野手或打擊：這決定投手整季總量。
- 每季實際場數：總成長大致隨場數線性縮放。
- 參數的具體倍率（0.75 倍、混合型等），等試辦資料再定。

**仍然缺少的**
- **規格 §18 要求的「獲准歷史資料」影子試算**：本次全為合成資料，這個缺口仍未關閉。上面所有確切數字（占比、觸發率、超速幅度）都要等真實資料重跑才能定案；可以確定的只有前述來自公式或產品事實的結論。
- 守備替補的資料來源（核心沒有欄位），目前無法依 §14 認定純守備出賽。

### 環境
- 只讀檔與在 `handoff/REVIEW.md` 檔尾追加；未建資料庫、未啟動服務、未做 git 操作、未讀 `backend/.env`、未碰 `docs/manual/`；`handoff/bl17/` 無 `__pycache__`。


---

## T33 — 審查 1

**結論：PASS**
發現：嚴重 0、重要 0、細節 4

### 審查範圍
- **T33 改動檔案**：`frontend/src/pages/ScoreEntryPage.tsx`、`frontend/src/pages/ScoreEntryPage.test.tsx`、`frontend/src/App.tsx`、`frontend/src/pages/LoginPage.tsx`、`frontend/src/components/RequireRole.tsx`、`frontend/src/components/RequireRole.test.tsx`、`frontend/src/api/client.ts`（僅 `export function tokenRole` 屬 T33）。
- **排除並行進行中的 T34 檔案**：`backend/app/api/games.py`、`backend/app/schemas/game.py`、`backend/tests/test_games_list_scores.py`、`frontend/src/api/types.ts`、`frontend/src/api/client.ts`（`fetchGames` 查詢參數與 `SeasonCreateInput`）、`frontend/src/pages/SchedulePage.tsx`、`GamesListPage.tsx`、`LeaderboardsPage.tsx` 及對應新測試。

### 實跑指令與結果
1. **前端靜態檢查、測試與建置**：
   - `cd frontend && npx tsc --noEmit` → 4 errors，**全數位於並行開發中的 T34 檔案**（`src/pages/LeaderboardsPage.test.tsx:78`、`src/pages/SchedulePage.tsx:248, 258, 269`）；**T33 全部檔案 0 型別錯誤**。
   - `cd frontend && npm run lint` → 0 errors（6 筆既有關聯 warning，皆非 T33 檔案），`rc=0`。
   - `cd frontend && npx vitest run src/pages/ScoreEntryPage.test.tsx src/components/RequireRole.test.tsx` → 2 files / **44 passed**（`ScoreEntryPage` 23＋`RequireRole` 21），`rc=0`。
   - `cd frontend && npm test` → 40 files / **399 passed**、0 failed，`rc=0`。
   - `cd frontend && npx vite build` → 建置成功（2.56s），`rc=0`。
2. **本機前後端實機 Playwright E2E 驗證**：
   - 建立隔離暫存庫 `statscenter_rv_t33_20261220`（不讀 `backend/.env`、`STORAGE_BACKEND=local`、`LIFE_ENABLED=false`、`alembic upgrade head`），啟動本地後端 `127.0.0.1:18833` 與前端 `127.0.0.1:15833` 實測 63 項斷言 → **63 passed, 0 failed**，`rc=0`；結束已關閉兩端服務並刪除 `statscenter_rv_t33_20261220`（確認不存在、埠號釋放）。

---

### 逐項審查結果 (a)–(f)

#### (a) 本機實機重現與原問題修復確認
- **已完賽（`final`）計分表**：`儲存` 與 `完賽` 均為 `aria-disabled="true"`；強制點擊 `儲存` 送出 0 筆寫入請求，資料庫狀態維持 `final`，無法再經由「儲存 → 重新載入」誤開修訂。
- **兩位管理員真版本衝突**：管理員 B 先儲存推進 `data_version`（2 → 10，狀態維持 `in_progress`）→ 管理員 A 按 `儲存` 收到 409 → 顯示「資料已被其他人更新，無法直接儲存。」且僅提供「重新載入最新資料」（無「重新開放修訂」按鈕）→ 按重新載入送出 0 筆 `/reopen`、狀態維持 `in_progress`、橫幅消失 → A 隨後再儲存成功（`data_version` 10 → 18）。
- **編輯中另一人完賽（`final` 衝突）**：B 按「完賽」後，A 按 `儲存` 收到 409 → 顯示「這場比賽已完賽，無法直接儲存。」並同時提供「重新載入最新資料」與「重新開放修訂」：
  - 按「重新開放修訂」跳出 `<ConfirmDialog>` 載明「確定要重新開放修訂這場比賽？」「比賽會改為「修訂中」，並暫時從排行榜與戰績移除；修改完成後需要重新按「完賽」才會再列入。」；
  - 按「取消」→ 對話框關閉、0 筆 `/reopen`、狀態維持 `final`；
  - 按確認 → 以最新 `data_version` 呼叫 `reopenGame`，狀態轉為 `reopened` 並重新載入為可編輯；
  - 另測完賽衝突改按「重新載入最新資料」→ 0 筆 `/reopen`、狀態維持 `final`、頁面轉為唯讀（`儲存` 停用）。
- **編輯中被作廢（`void` 衝突）**：顯示「這場比賽已作廢，無法儲存。」且僅有「重新載入最新資料」（無重開鈕）；重新載入後頁面轉為唯讀。
- **既有正常修訂流程**：自比賽紀錄表按「重新開放修訂」→ 導至計分表（可編輯）→ 儲存 → 按「完賽」→ 成功回到紀錄表且資料庫為 `final`。
- **冪等鍵與版本機制**：`pendingFinalizeRef`、`Idempotency-Key`、`dataVersionRef`、`busyRef` 防連點均未受影響，`ScoreEntryPage.test.tsx` 原有 BL02（13 條）與 BL03（4 條）全數通過。

#### (b) 409 後重查狀態（`classifyConflict`）競態與移除重開評估
- **移除版本衝突時重開是否影響既有情境**：**不會**。核對 `backend/app/api/games.py:715-716`，後端對非 `final` 比賽呼叫 `/reopen` 一律回 422；原 `handleReopenAndReload` 在版本衝突時從未成功重開，只是把 422 吞掉，卻在比賽已 `final` 時默默重開。移除後語意完全正確。
- **競態與容錯分析**：
  - 409 發生在 `final` 後瞬間被他人重開：`classifyConflict` 查到 `reopened`（可編輯）歸類為 `version`（僅重載）→ 安全。
  - 409 發生在 `in_progress` 後瞬間被他人完賽：`classifyConflict` 查到 `final` 顯示完賽橫幅與最新版本號 → 正確反映當前伺服器狀態，且重開前仍有二次確認。
  - `classifyConflict` 內的 `fetchGame` 網路失敗：`catch` 回落為 `{ kind: "version" }`（僅重載，絕不誤提供重開）→ 安全。
  - 若顯示完賽橫幅後另一人作廢或重開再按確認重開：`reopenGame` 帶 `conflict.dataVersion` 會被後端擋下（409／422），`catch` 關閉對話框並顯示 `重新開放修訂失敗：...`。

#### (c) 系統管理員流程
- **直接登入**：`LoginPage.tsx:37` 依 `tokenRole(getToken()) === "super_admin"` 導至 `/admin/leagues`，實機 0 筆 422，不再看到「無法載入賽程」。
- **無檢視聯盟時**：`RequireLeagueForSuperAdmin`（`RequireRole.tsx:35-41`）於子路由掛載前即同步檢查 `tokenRole(getToken()) === "super_admin" && viewLeague === null` 並導回 `/admin/leagues`；實測 `/`, `/games`, `/leaderboards`, `/standings`, `/teams`, `/games/{id}/boxscore`, `/schedule`, `/games/new`, `/games/{id}/score-entry`, `/admin/life`, `/life` 全數 0 筆 422、無錯誤畫面、無導向迴圈。
- **被導去登入後返回原頁**：未登入開 `/admin/leagues` 登入 `super_admin` 返回 `/admin/leagues`；未登入開 `/leaderboards` 登入 `super_admin` 乾淨導向 `/admin/leagues`（0 筆 422）；未登入開 `/leaderboards` 登入 `admin` 正常返回 `/leaderboards`。
- **唯讀檢視某聯盟時**：`/games`, `/leaderboards`, `/standings`, `/teams`, `/games/{id}/boxscore` 均正常顯示「唯讀檢視：…」橫幅且 0 錯誤；開寫入頁 `/schedule`, `/games/new`, `/games/{id}/score-entry`, `/my-team`, `/admin/life`, `/life` 皆導回 `/games`（無迴圈）；按「結束檢視」回到 `/admin/leagues`。

#### (d) 路由守衛矩陣（`/schedule`、`/games/new`、`/games/:gameId/score-entry`）
| 身分 | `/schedule` | `/games/new` | `/games/:id/score-entry` |
|---|---|---|---|
| `admin`（桌面） | 允許停留 | 允許停留 | 允許停留 |
| `power`（隊長） | 導向 `/games` | 導向 `/games` | 導向 `/games` |
| `user`（隊員） | 導向 `/games` | 導向 `/games` | 導向 `/games` |
| `super_admin`（未檢視） | 導向 `/admin/leagues` | 導向 `/admin/leagues` | 導向 `/admin/leagues` |
| `super_admin`（檢視中） | 導向 `/games` | 導向 `/games` | 導向 `/games` |
| 未登入 | 導向 `/login` | 導向 `/login` | 導向 `/login` |

對照後端 `seasons.py:36-40`、`schedule_import.py:34-38, 53-59`、`games.py:136-141, 377-383, 642-762` 均以 `_require_admin` 保護，前後端權限一致。

#### (e) 非範圍行為與計分表原生元素
- `git diff -- frontend/src/pages/scoreEntry/` 無任何改動；實機計分表確認仍為原生 `<input>`（384 個）與 `<select>`（18 個）。

#### (f) 測試有效性
- `ScoreEntryPage.test.tsx` 新增 6 條（final 唯讀停用儲存、版本衝突文案與無重開鈕、完賽衝突文案與重開鈕、版本衝突重載不呼叫 reopen、完賽衝突確認對話框取消不動、確認以最新 version 重開並可編輯）與 `RequireRole.test.tsx` 新增 21 條，修改前皆會明確失敗；既有斷言均未弱化（僅 `ScoreEntryPage.test.tsx:63` 補上允許 `reopened` 狀態寫入以對齊後端 `_EDITABLE_STATUSES`）。

---

### 必修項目
無。

### 細節（4 項，不擋 PASS）
1. **`ScoreEntryPage.tsx:662`（`handleReloadLatest`）重載失敗判斷**：寫為 `if (!refreshed.data)`，但在 React Query v5 中對已載入過的查詢 `refetch()` 失敗時仍會保留舊 `data`（同時 `refreshed.isError === true`），因此會走入 `setSeeded(false)` 後由 `line 689` 整頁換成「無法載入比賽資料」，而非留在衝突橫幅供再試（同頁既有 `reloadAfterConflict:538` 同寫法）。改成 `if (refreshed.isError || !refreshed.data)` 較佳，但不造成靜默寫入或資料損毀。
2. **`ScoreEntryPage.tsx:741-744` 非 `final` 鎖定狀態文案**：`conflict.status !== "final"` 一律顯示「這場比賽已作廢，無法儲存。」；目前 UI 僅能作廢，若日後開放 `postponed`／`cancelled`（`backend/app/models/enums.py:24`）可再依狀態分流文案。
3. **`ScoreEntryPage.tsx:876` 儲存按鈕停用條件**：`isDisabled={readOnly}` 未納入 `finalizing`（`handleSave` 內部雖已有 `busyRef.current` 保護不會重複送出）；與 `line 889` 完賽鈕 `isDisabled={readOnly || saving}` 對稱並於 `handleSave` 開頭檢查 `readOnly` 會更一致。
4. **`ScoreEntryPage.test.tsx` 單測覆蓋小缺口**：未補測 `void` 衝突分支與 `handleConfirmReopen` 失敗顯示錯誤訊息（實機 E2E 已測 `void` 分支，程式錯誤處理邏輯正確）。

### 未驗證事項
- `handleConfirmReopen` 後端回 409／500 時的錯誤橫幅僅以程式碼審查確認（`ScoreEntryPage.tsx:679-681`），未在實機 E2E 刻意製造二次競態觸發。

### 回退方法
- T33 全為前端檔案修改與新增測試，無資料庫 schema 或後端改動；直接還原上述 7 個前端檔案即可完整回退。

## T34 — 審查 1

**結果：FAIL。必修 1 項，細節 8 項。**

比賽列表比分、手機排行榜排序、賽程頁建立第二個球季與切換目標球季，都實際操作確認可用。新測試在修改前都會失敗，前後端檢查全過，舊球季的比賽、名單、排行榜也都不受影響、仍可查看。

唯一的必修是「設為目前球季」。這個勾選框預設是勾起的，而且建立後沒有任何畫面或 API 可以改回原本的球季。一旦建立就會：公開頁、排行榜、戰績、賽程列表全部預設跳到新的空球季；野球人生裡還在進行中的角色從玩家首頁消失；舊球季的創角草稿也無法再繼續。

### 範圍
用 `git diff` 區分：T34 改動的是 `backend/app/api/games.py`、`backend/app/schemas/game.py`、`backend/tests/test_games_list_scores.py`（新）、`frontend/src/api/client.ts`（`fetchGames` 參數與 `SeasonCreateInput`；`tokenRole` 匯出屬 T33）、`frontend/src/api/types.ts`、`SchedulePage.tsx`、`GamesListPage.tsx`、`LeaderboardsPage.tsx`，以及三個新的頁面測試。ScoreEntryPage、App.tsx、LoginPage、RequireRole 屬 T33，未審。後端 `POST /api/v1/seasons` 本身未改動（原本就支援這些欄位）。

### 必修
1. **「設為目前球季」預設勾選，而且無法回復**（`SchedulePage.tsx` `setAsCurrent` 初始為 `true`）。
   - **實測**（本機暫存庫，聯盟 A 已有 2026 球季，從賽程管理頁建立「2027 春季」，沿用預設勾選）：
     - 賽程列表、排行榜、戰績、公開頁（`/p/<slug>`，顯示「2027 春季（本季）」）全部預設跳到新的空球季，畫面只顯示「目前沒有比賽。」「目前沒有已完賽的比賽，尚無戰績資料。」。資料沒有遺失，用球季／賽季選單可以切回去。
     - 野球人生（試辦聯盟，以 API 建立新的目前球季）：玩家 `/life/me` 改指向新球季，首頁顯示「本季還沒有角色。開始創角」。其實舊角色仍是 `active`、舊球季也還沒封季，只能從「歷代角色」看到。舊球季的創角草稿會被 `_check_still_creatable` 擋下（`season_not_current`）。舊比賽仍依 `game.season_id` 正常結算，封季檢查也可以依 `season_id` 執行。
     - **沒有回復方法**：`seasons` 沒有 PATCH 或刪除 API，畫面也沒有切換目前球季的地方。要讓舊球季再成為目前球季，只能再建一個新球季，或直接改資料庫。
   - **為什麼是必修**：管理員常會提早建立下一季來排賽程。照預設送出一次，進行中的聯盟就會整個切到空球季，而且連野球人生的進行中角色和草稿也受影響，無法回復。
   - **建議**（任選，或合併）：已有球季時預設不勾；勾選時跳出確認，寫明會影響公開頁、排行榜、戰績的預設球季，以及野球人生的創角與玩家首頁；另外提供「設為目前球季」的切換方式（需要後端 API）。

### 細節（不阻擋）
1. **球季欄位缺少後端驗證**（既有問題，但 T34 的表單讓它更容易碰到）：API 接受每場 0 局或 −3 局、負的門檻係數、空白名稱、負年度；門檻係數 ≥ 100 會超出 `Numeric(4,2)` 而回 500，畫面只顯示「建立球季失敗」。前端有擋「局數 < 1」與「係數 < 0」，但沒有擋 ≥ 100。
2. **同名同年度的球季可以重複建立**：實測建了第二個「2026 球季（2026）」，所有選單出現兩個一模一樣、無法分辨的選項。球季又不能改名或刪除，日後排賽程可能排進錯的那一個。
3. **手機賽程列表右側被擠出畫面**：新增「對戰」欄後，390px 寬時「計分」「比賽紀錄表」被推到右側，要橫向捲動才看得到（截圖 `scratchpad/t34/shots/p1_m_games.png`）。
4. **賽程列表在球季載入前會先抓全部球季**：`effectiveSeasonId` 尚未決定時用 `["games","all"]` 抓全部比賽，會短暫顯示所有球季的比賽，並多發一次請求。可以等 `seasonsQuery` 完成再查詢。
5. **切換後的空白狀態沒有寫出是哪一季**：「目前沒有比賽。」容易讀成資料不見了；建議改成「這個球季還沒有比賽。」之類，帶出球季名稱。
6. **比分口徑的兩個邊角情況**：
   - 已定稿但沒有逐局資料的比賽，列表顯示「vs」，戰績卻算成 0:0 和局。
   - 用 `force` 強制定稿、逐局與打擊得分不一致時，列表比分（逐局加總）與戰績一致，但與比賽紀錄表 R 欄（打擊得分加總）不同。這是既有的口徑差異，正常定稿流程會擋下不一致。
7. **同時送出兩個「設為目前」的建立請求**，理論上可能產生兩個目前球季（建立時先清除再新增，沒有部分唯一索引）。之後 `leaderboard`、`player_stats` 的 `one_or_none()` 會回 500。屬既有問題，機率低。
8. **新增比賽頁一律用目前球季，賽程管理頁則用所選的目標球季**：建立非目前球季後，賽程管理頁會自動切到新球季，但「+ 新增比賽」仍建立在目前球季。兩頁標題都有寫出球季名稱，所以不算錯，但容易混淆。

### 已確認無問題
- **(b) 比賽列表比分**：只在 `final` 時回傳，其他狀態回 `null`；用一次 `GROUP BY` 批次聚合，沒有 N+1；同時以 `league_id` 過濾。實測各種情況的比分都和逐局一致，也和戰績口徑（`standings.py` 同樣加總 `game_innings`）一致：延長賽（9 局，4:6）、提前結束（主隊下半局為 NULL，1:11）、修訂中、作廢、進行中（皆不顯示）、沒有逐局資料（不顯示）。正常定稿的三場示範比賽，列表比分與比賽紀錄表 R 欄相同。以聯盟 A 的身分查聯盟 B 的 `season_id` 回 0 筆，未登入回 401。`GameListOut` 繼承 `GameOut`，只新增兩個欄位，既有欄位不變。
- **(a) 其他頁面**：
  - 新球季不需要重建名單：第一次在新球季寫入打序時會自動建立 `season_rosters`（實測新球季 2 筆，舊球季 9 筆不變），所以畫面不需要引導。
  - 舊球季的比賽、比賽紀錄表、排行榜、個人頁各賽季成績都正常；排行榜匯出依所選賽季（`resolve_season`）。
  - 建立非目前球季時，目前球季不變，各頁預設也不變。
  - 第一個球季一律設為目前球季，所以從畫面操作不會出現「沒有目前球季」。
- **(c) 呈現與預設值**：賽程列表預設目前球季，可選舊球季或「全部球季」；桌面版顯示客隊、比分、主隊與賽事代碼，手機版隱藏賽事代碼。賽程管理頁的目標球季切換正確，匯入確認視窗開著時無法切換球季，不會把預覽過的檔案匯入到別的球季。
- **(d) 手機排行榜**：選項與桌面可排序欄完全相同（打擊 11 項、投手 9 項）。比率項目（防禦率、WHIP、被打擊率）切換後自動改為由小到大，其他由大到小；切換打擊／投手時會重設為全壘打／防禦率。實測請求參數正確；在全部打者都未達門檻的聯盟，選打擊率、OPS 時回 0 筆，選全壘打、安打時回 9 筆（淡化顯示），符合「只有比率項目才過濾」。桌面看不到這個選單，點欄位標題切換升降冪的行為不變。
- **(e) 測試與檢查**：
  - 把 T34 改動的 5 個前端檔與 2 個後端檔換回 HEAD 版本（在 scratch 複本中），新測試 7 個前端、1 個後端全部失敗（前端找不到元素；後端 `KeyError: 'home_score'`），所以新測試確實測到這次的改動。
  - T34 沒有修改任何既有測試檔。
  - 後端 `ruff check`：通過（`ruff format` 本來就沒有強制，全專案 161 檔未格式化）。
  - 後端全套：**751 passed**（基準 750 加新增 1）。
  - 前端：`tsc -b` 通過；`eslint` 0 錯 8 警告（都不在 T34 檔案）；`vitest` 40 檔、399 項全過；`npm run build` 成功。
- **(f) 文字**：新文字都是繁體中文、全形標點。賽程管理與賽程列表沿用「球季」，排行榜、戰績、野球人生、公開頁維持原本的「賽季」，各頁沿用自己原有的用詞。

### 執行方式與環境
- 暫存庫都由 `scratchpad/t34/withdb.sh` 建立，名稱為 `statscenter_rv_t34_<時間>_<亂數>`，建立前確認不存在，結束時只刪除自己建立的（共 4 個，都已刪除）。在沒有 `.env` 的暫存工作目錄執行，不讀 `backend/.env`。
- 本機服務：uvicorn 跑在 18934（`CORS_ORIGINS` 指定 Vite 來源），Vite 跑在 15934；用 Playwright 無頭 Chromium 測桌面（1280）與手機（390）兩種寬度。結束後兩個連接埠都沒有服務在聽，也沒有殘留行程。
- 資料：app 內建示範種子（兩個聯盟、各 3 場已定稿比賽），加上 `handoff/bl16/synth_data.py` 的野球人生合成聯盟；邊角比賽直接插入暫存庫。
- 未碰既有資料庫（仍為 statscenter、statscenter_c2、statscenter_rv_agy、statscenter_rv_claude），也沒有碰 `statscenter_rv_t33_*`。沒有 git 寫入操作，只用 `git diff`、`git show` 讀取；golden 圖片沒有被改寫；`backend`、`frontend` 的 git 狀態與審查前相同。
- 這次沒有在 handoff 留下 `__pycache__`。`handoff/bl13b/__pycache__` 是 12/19 留下的，不是這次產生的。
- 截圖：`/private/tmp/claude-501/s/169030549867/scratchpad/t34/shots/`。

## T34 — 審查 2

**結果：PASS。必修 0 項，細節 6 項。**

審查 1 的必修已解決：
- 已有球季時，「設為目前球季」預設不勾。
- 勾選後送出，或按清單上的「設為目前球季」，都會先跳出確認視窗；取消不會送出任何請求。
- 新增 `POST /seasons/{id}/set-current`，可以把目前球季切回去。

我在本機用試辦中的野球人生聯盟完整來回走了一次（舊球季→新球季→舊球季）。公開頁、排行榜、戰績、賽程列表，以及進行中角色的玩家首頁和創角草稿，全部依確認視窗所寫的方式切換，切回後也全部恢復原狀。

### 範圍
- **本輪改動**：`backend/app/schemas/season.py`、`backend/app/api/seasons.py`、`backend/tests/test_seasons_management.py`（新，14 項）、`frontend/src/api/client.ts`（`setCurrentSeason`）、`SchedulePage.tsx`、`GamesListPage.tsx`、`NewGamePage.tsx`、`NewGamePage.test.tsx`（新）；前一輪的頁面測試也有更新。
- **不在範圍**：T33 已通過。審查期間 T36 開始改動（`backend/app/api/auth.py`、`schemas/auth.py`、`tests/test_change_password.py`、`ChangePasswordPage*`），用 `git diff` 與修改時間區分，未審。

### (a) 必修逐項實測（試辦聯盟 `rvt34life`，桌面 1280／手機 390，Playwright）
- **預設不勾**：已有球季時打開「+ 建立新球季」，勾選框為未勾。標籤改成「設為目前球季（建立後立即成為各頁預設球季；未勾選則先建為預備球季）」。
- **確認視窗**：建立時的標題是「確定要將新球季設為目前球季？」，切換時是「確定要切換目前球季？」。內文完整列出後果：

  > 將「…」設為目前球季後，公開頁、排行榜、戰績與賽程列表會預設顯示此球季；野球人生的玩家首頁與建立角色會改以此球季為準，舊球季進行中的角色只能從歷代角色查看（舊球季的創角草稿將無法繼續）。舊球季的資料不會遺失，之後也可以隨時再切換回來。

  實測行為與內文完全相符。按「取消」後沒有任何 `POST /seasons` 請求（以攔截請求確認）；按「確認建立並切換」或「確認切換」才各送出一次。
- **來回實測**：

| 項目 | 切換前（2026 合成春季） | 切到 2027 合成季 | 切回 2026 合成春季 |
|---|---|---|---|
| 賽程列表 | 2026 的 6 場與比分 | 「「2027 合成季」目前還沒有比賽。」 | 恢復 6 場與比分 |
| 戰績 | 合成隊01 5勝1敗 | 尚無戰績資料 | 恢復 5勝1敗 |
| 排行榜 | 預設目前賽季 | 跟著切換 | 恢復 |
| 公開頁（390） | 2026 合成春季（本季） | 2027 合成季（本季） | 恢復 |
| 進行中角色首頁 | 顯示角色、里程碑 6／10 | 「本季還沒有角色。」 | 恢復，里程碑仍為 6／10 |
| 創角草稿首頁 | 「創角進行中…繼續創角」 | 「本季還沒有角色。」 | 恢復「繼續創角」 |
| 草稿擲骰 API | — | 422 `season_not_current` | 200，草稿可以繼續 |

### (b) `set-current` 端點
- **權限**：

| 情況 | 結果 |
|---|---|
| 未登入 | 401 |
| 一般使用者 | 403 |
| 系統管理員（含 `?league_id=`） | 403 |
| 他聯盟管理員指定本聯盟球季 | 404 |
| 不存在的球季 | 404 |
| 已是目前球季 | 200，不改變狀態 |

- **稽核**：寫入 `audit_logs`（`entity=season`、`action=set_current`），內容含前後的目前球季 id 與操作者。
- **並行**：兩個 `set-current` 同時送出共 15 輪，「建立（設為目前）」與 `set-current` 同時送出共 5 輪，每輪結束都恰好一個目前球季（`FOR UPDATE` 鎖住該聯盟全部球季列）。
- **對已封季的球季設為目前**：允許。野球人生顯示該季角色為 `archived`，`can_create=false`，建立與繼續草稿都回 409（`season_closed`／`character_locked`），封季檢查仍為 `already_closed=true`。狀態一致、不會壞資料，只是那段期間玩家無法創角，不需要擋（見細節 2）。

### (c) 驗證與重複名稱
- **邊界值**都符合回報：
  - 年度 1899、2101 回 422；1900、2100 通過。
  - 名稱空字串、全空白、101 字回 422；100 字通過；前後空白會被去除。
  - 局數 0、21 回 422；1、20 通過。
  - 門檻係數 −0.01、100、小數第三位回 422；0、99.99、3.1 通過。前端也擋同樣的範圍，所以係數 ≥ 100 不再出現 500。
- **重複名稱**：同聯盟同年度同名（含去除前後空白後相同）回 409，訊息「這個年度已有同名球季，請改用其他名稱。」；不同年度可以同名。
- **既有不合規資料**：直接在暫存庫插入兩筆（年度 −5、空名稱、局數 0、係數 −1；名稱前後有空白、局數 −3）。`GET /seasons` 正常列出；`set-current`、排行榜、戰績、比賽列表指定這兩季都回 200。新驗證只擋新建立，不影響讀取與使用。

### (d) 細節 3、4、5、8
- **細節 3（手機版面）**：390px 時改成卡片式，日期、狀態、對戰比分、代碼、「計分」「比賽紀錄表」都在畫面內，`scrollWidth` 等於 390、沒有橫向捲動。桌面維持表格，連結都在可視範圍內。
- **細節 4**：載入時只發出一次 `GET /games?season_id=<目前球季>`（手機和桌面都一樣），不再先抓全部球季。
- **細節 5**：空白狀態改為「「<球季名稱>」目前還沒有比賽。」。
- **細節 8（新增比賽頁）**：
  - 新增「球季」下拉選單，預設仍是目前球季。直接開 `/games/new` 的行為與原本相同（標題「球季：2026 球季（2026）」）。
  - 賽程列表的「+ 新增比賽」會帶 `?season_id=<所選球季>`，新增比賽頁會預選該球季，標題也跟著顯示。也就是說，在列表選了舊球季後按「+ 新增比賽」，比賽會建在舊球季。這是刻意的改變，而且畫面上看得到，不算迴歸。
  - 手機版開 `/games/new` 仍會被 `RequireDesktop` 導回賽程列表，這是原本就有的行為。

### (e) 沒有迴歸
- 比賽列表比分、`GameListOut`（`games.py`、`schemas/game.py` 本輪未改）、`test_games_list_scores.py`（與審查 1 時逐字相同）都正常；聯盟 A 列表比分 3：5、2：4、1：6 與審查 1 相同。
- `LeaderboardsPage.tsx` 本輪未改，相關測試通過。
- 舊球季比賽可以透過選單查看。

### (f) 測試與檢查
- **新測試在修改前會失敗**：在 scratch 複本把本輪與前一輪 T34 改動的檔案換回 HEAD 版本後，後端 `test_seasons_management.py` 14 項全部失敗；前端 SchedulePage 5 項、GamesListPage 2 項、NewGamePage 1 項全部失敗。
- **沒有弱化既有斷言**：與審查 1 時保存的測試檔比對，原有斷言都還在，只有改名、移位或加強（例如「範本下載用所選球季」那項只是移到別處）。
- **後端**：`ruff check` 通過。全套 **766 passed**（排除 T36 進行中的 `test_change_password.py`，與 coder 回報一致）；連同 T36 的檔案一起跑是 783 passed。
- **前端**：`tsc -b` 通過；`eslint` 0 錯 8 警告（都不在 T34 檔案）；`vitest` 41 檔、402 項全過；`npm run build` 成功。

### 細節（不阻擋）
1. **兩個「建立並設為目前」同時送出，仍會出現兩個目前球季**（細節 7，coder 已說明本輪未做），實測可以重現。此時排行榜與戰績的預設查詢回 500。用 `set-current` 指定任一季就能修復，但畫面上「設為目前球季」按鈕只出現在非目前球季：如果聯盟只有這兩季、而兩季都是目前球季，畫面上沒有按鈕可以修復。機率很低。
2. **把已封季的球季設為目前時，確認視窗沒有提醒**：這段期間玩家會看到「已封存」，也無法創角。可以考慮在視窗或清單上標示「野球人生已封季」。
3. **對已是目前球季的球季呼叫 `set-current`**，仍會寫一筆前後相同的稽核紀錄。畫面不會提供這個按鈕，只有直接打 API 才會發生。
4. **422 的錯誤內容是 pydantic 的英文清單**（只有空白名稱是中文）。前端會先擋，一般使用者看不到。
5. **重複名稱檢查區分大小寫**（「dup」與「DUP」可以並存），而且只在應用層檢查、沒有資料庫唯一限制，同時送出時仍可能重複。
6. **細節 6（比分口徑的邊角情況）本輪未做**，與審查 1 相同。

### 執行方式與環境
- 暫存庫都由 `scratchpad/t34/withdb.sh` 建立，名稱為 `statscenter_rv_t34_<時間>_<亂數>`，建立前確認不存在，結束時只刪除自己建立的（本輪共 5 個，都已刪除）。
- 本機服務：uvicorn 跑在 18934、Vite 跑在 15934，已關閉，沒有殘留行程或在聽的連接埠。
- 未碰既有資料庫與 `statscenter_rv_t33_*`。另有一個 `statscenter_rv_t36_pytest_20261220` 是 T36 的，我沒有碰。
- 沒有 git 寫入；沒有讀 `backend/.env`；handoff 沒有新的 `__pycache__`。
- **golden 圖片被測試改寫**：`fixtures/golden/01_standard_7inning_game/scoreboard.png` 與 `fixtures/golden/06_walkoff_game/scoreboard.png` 在我本輪跑後端全套時被 `test_golden_dataset.py` 重新寫入（最後一次在 14:28），git 狀態顯示為已修改。依指示只記錄、不還原。
- 截圖在 `/private/tmp/claude-501/s/169030549867/scratchpad/t34/shots/`（`rt_*`、`r2_*`）。


---

## T36 — 審查 1

**結論：PASS**
發現：嚴重 0、重要 0、細節 6

### 審查範圍
- **後端**：`backend/app/api/auth.py`（`POST /api/v1/auth/change-password`）、`backend/app/schemas/auth.py`（`ChangePasswordRequest`）、`backend/app/services/refresh_tokens.py`（`find_by_token`、`revoke_user_tokens`）、`backend/tests/test_change_password.py`（17 項）。無 migration。
- **前端**：`frontend/src/api/client.ts`（`changePassword`）、`frontend/src/pages/ChangePasswordPage.tsx`、`frontend/src/pages/ChangePasswordPage.test.tsx`（20 項）、`frontend/src/components/AppLayout.tsx`（頭像選單「修改密碼」）、`frontend/src/App.tsx`（`/account/password` 路由，置於 `RequireLeagueForSuperAdmin` 之外）。
- **排除**：並行複審中的 T34 檔案（`seasons.py`、`games.py`、`SchedulePage`、`GamesListPage`、`LeaderboardsPage`、`NewGamePage` 等）。

### 實跑指令與結果
1. **前端檢查、測試與建置**：
   - `cd frontend && npx tsc --noEmit` → 0 errors，`rc=0`。
   - `cd frontend && npm run lint` → 0 errors（6 筆既有關聯 warning，均非 T36 檔案），`rc=0`。
   - `cd frontend && npx vitest run src/pages/ChangePasswordPage.test.tsx` → 1 file / **20 passed**，`rc=0`。
   - `cd frontend && npm test` → 42 files / **422 passed**、0 failed，`rc=0`。
   - `cd frontend && npx vite build` → 建置成功（2.21s），`rc=0`。
2. **後端檢查與全套測試**（獨立暫存庫 `statscenter_rv_t36_pytest_20261220`，不讀 `backend/.env`、`STORAGE_BACKEND=local`，結束已刪除）：
   - `cd backend && .venv/bin/ruff check app tests` → `All checks passed!`，`rc=0`。
   - `pytest -q backend/tests/test_change_password.py` → **17 passed**（15.75s），`rc=0`。
   - `pytest -q backend/tests` → **783 passed**, 1 warning（基準 766＋T36 17＝783），`rc=0`。
   - **註記**：`test_golden_dataset.py` 執行期間重寫了 `fixtures/golden/01_standard_7inning_game/scoreboard.png` 與 `06_walkoff_game/scoreboard.png`（依指示只記錄不還原）。
3. **本機實機 Playwright E2E 驗證**（獨立暫存庫 `statscenter_rv_t36_live_20261220`，後端 `127.0.0.1:18836` 設 `JWT_ACCESS_TTL=4`、前端 `127.0.0.1:15836`，結束已關閉服務並刪除暫存庫）：
   - 18 項實機斷言 → **18 passed, 0 failed**，`rc=0`。
4. **bcrypt 72 位元組實測**（`backend/.venv/bin/python`，唯讀）：
   - `bcrypt 4.0.1`＋`passlib 1.7.4`：`len=72` 正常區分末碼；`len>=73`（實測 73、74、101、1001）靜默截斷於 72 bytes，尾端不同仍回 `verify=True`。

---

### 安全與功能逐項查核 (a)–(h)

#### (a) 驗證與授權
- 端點以 `Depends(get_current_user)`＋`Depends(require_csrf_header)` 保護；目標帳號一律取自 `db.get(User, principal.id)`，請求體不接受 `user_id`／`email`，完全無法修改他人密碼或探測帳號是否存在。
- 未登入／過期或無效 token／停用帳號／已撤銷聯盟會籍皆於 `get_current_user` 回 `401`；缺 `X-Requested-With: statscenter` 回 `403`。
- 4 種角色（`super_admin`、`admin`、`power`、`user`）皆可改自己密碼，且跨多聯盟共用同一組 `users.password_hash`。

#### (b) 目前密碼驗證與頻率限制
- **比對與側信道**：使用 `passlib` bcrypt `verify_password`（常數時間比對）；端點需先登入且僅比對本人雜湊，無帳號列舉或計時側信道風險。錯誤僅回 `400 invalid_current_password`（不回 401 以免觸發前端登出），不含任何細節或密碼原文。
- **檢查順序正確**：`verify_password` 在 `new_password == current_password` 之前執行，無法藉 `password_unchanged` 繞過限流探測目前密碼。
- **頻率限制與繞過評估**：
  - 使用 `user.email`（取自 DB，非用戶端輸入）經 `_normalize_email`（`strip().lower()`）正規化後進 `login_limiter`，與 `/auth/login` 共用「15 分鐘 10 次失敗 → 429＋`Retry-After`」規則。
  - **無法藉換 IP 或改 email 大小寫繞過**（email bucket 不受 IP 影響）；**已登入攻擊者只能鎖自己帳號**，無法指定他人 email 鎖定他人登入（若啟用 `RATE_LIMIT_TRUST_XFF=true`，同 IP 50 次仍會鎖該 IP，與原本登入端點相同）。
  - **被鎖住時合法使用者體驗**：若外部有人對某帳號連續猜錯 10 次登入密碼，該帳號已登入的使用者在 15 分鐘內改密碼也會收到 429（前端顯示「密碼錯誤次數太多，請 N 分鐘後再試。」或跨網域無 `Retry-After` 時「密碼錯誤次數太多，請稍後再試。」）；同時因為共用 bucket 阻止了任何暴力破解目前密碼的嘗試，屬合理的預設安全取捨。

#### (c) 成功後的工作階段處理與風險評估
- **其他裝置確實失效**：`revoke_user_tokens(db, user.id, keep_family_id=keep_family_id)` 將該帳號其他全部未撤銷 `refresh_tokens` 寫入 `revoked_at`，其他裝置下次 `/auth/refresh` 必回 `401` 並由前端導回 `/login`（實機 `JWT_ACCESS_TTL=4s` 已驗證 Device B 在 5 秒後被自動登出，Device A 透明刷新維持登入）。
- **目前裝置判斷安全性**：
  - 無 cookie → `keep_family_id = None` → 全部撤銷。
  - 帶他人帳號的 `sc_refresh` cookie → `current.user_id == user.id` 不成立 → `keep_family_id = None` → 撤銷自己全部工作階段，且**絕不影響他人帳號**。
  - 已撤銷 cookie → `current.revoked_at is None` 不成立 → 全部撤銷。
  - Refresh token 輪替與 10 秒寬限／重複使用偵測（`rotated_at` 與家族機制）完全未被破壞，保留家族後續輪替仍正常運作。
  - （微幅強化點見細節 1：未額外檢查 `current.expires_at > now`。）
- **【風險與建議】既有 15 分鐘 access token 改密碼後仍有效**：
  - 因 access token 為無狀態 JWT（預設 `JWT_ACCESS_TTL = 900` 秒），其他裝置在改密碼後最多還有 **15 分鐘**可繼續呼叫 API，直到 access token 過期觸發 refresh 才被踢出。
  - **風險評估**：對社群棒壘聯盟成績管理屬可接受折衷；但若使用者是因為「懷疑帳號外洩／公用電腦忘記登出」而改密碼，15 分鐘內攻擊者仍可讀取資料（含野球人生私人頁）或進行管理操作。
  - **建議給 Kris**：`get_current_user`（`backend/app/api/deps.py:46`）每支請求本來就已經 `db.get(User, int(payload["sub"]))` 查一次 `users` 表，幾乎零額外成本——日後只要在 `users` 新增 `password_changed_at`（或 `token_version` 整數欄位），改密碼時更新並拒絕 `iat < password_changed_at`（或版本不符）的 JWT，即可達成「其他裝置立即失效」（同時在 `change-password` 回應中發一支新 access token 給目前裝置即可維持目前裝置不斷線）。

#### (d) 密碼保護、日誌與超長密碼（bcrypt 72 bytes）
- **無外洩**：密碼不出現在錯誤回應、稽核紀錄（本端點不寫 audit log，與既有帳號操作一致）、`caplog`（`test_passwords_never_reach_the_logs`）或實機 uvicorn 輸出日誌。
- **【風險與建議】超長密碼與 bcrypt 72 位元組截斷**：
  - `ChangePasswordRequest`（及全站其他密碼 schema）未設 `max_length`，FastAPI 亦無全域請求體大小限制。
  - 實測本機 `bcrypt 4.0.1`＋`passlib 1.7.4` 會將超過 **72 UTF-8 bytes**（約 24 個中文字）的密碼**靜默截斷**；若使用者將 `"A"*72 + "1"` 改為 `"A"*72 + "2"`，後端 `new_password != current_password` 判斷通過並回 204，但舊密碼 `"A"*72 + "1"` 依然可以登入。此外若未來升級 `bcrypt >= 4.1`，>72 bytes 將直接拋出未處理 `ValueError` 造成 500。
  - 屬既有全站雜湊層行為，不列 T36 必修；**建議**後續全站密碼輸入統一限制 UTF-8 長度 ≤ 72 bytes（超出回 422）或遷移至 Argon2id。

#### (e) 新密碼規則（僅「不可空白」）風險與建議（只記錄不修）
- 沿用全站既有規則（邀請接受、管理員建帳號皆僅要求非空），未收緊前可設 1 字元或全空白字串（見細節 2）。
- **建議給 Kris**：若打算開放更多外部球員自主改密碼，建議全站統一最低規則為 **至少 8 字元且不可全為空白**（無須強制大小寫與特殊符號，兼顧長輩／手機族群易用性與基本防猜測門檻）。

#### (f) 前端檢查
- 3 個欄位皆為原生 `<input type="password">`，`autocomplete` 正確（`current-password`、`new-password`、`new-password`）。
- 錯誤與成功訊息全為繁體中文（無英文外洩）；成功後清空三欄、顯示中文提示、保留目前裝置登入狀態。
- 頭像選單「修改密碼」於桌面（1280px）與手機（390px）皆可開啟；`App.tsx:194` 將 `/account/password` 放在 `<RequireLeagueForSuperAdmin>` 之外，實機確認 `super_admin`（未檢視任何聯盟）、`admin`、`power`、`user` 皆可正常開啟與直接輸入網址停留，不被導走。

#### (g) 本機實機流程（18/18 通過）
- 實機完成：雙裝置同帳號登入 → 裝置 A 輸錯目前密碼（400＋中文錯誤、不登出）→ 改密碼成功（清欄位、維持登入）→ 等待 5 秒讓 4 秒 access token 過期 → 裝置 A 透明刷新維持登入 → 裝置 B 自動登出導回 `/login` → 舊密碼登入失敗 → 新密碼登入成功 → 手機 390px 頭像選單與四角色（含無檢視聯盟之 `super_admin`）皆正常開啟 `/account/password` → 未登入導回 `/login` → uvicorn 日誌無任何密碼明文。

#### (h) 測試有效性
- `test_change_password.py` 17 項與 `ChangePasswordPage.test.tsx` 20 項均直接驗證新端點／新頁面／選單入口與安全規則，修改前皆會失敗；無既有測試被修改或弱化。

---

### 必修項目
無。

### 細節（6 項，不擋 PASS）
1. **`backend/app/api/auth.py:279-283`（`keep_family_id` 未檢查 `expires_at`）**：僅檢查 `current.user_id == user.id and current.revoked_at is None`，未檢查 `current.expires_at > now`。實務上需已握有有效 access token 與目前密碼才會進到此處，風險極低，但補上 `expires_at` 檢查較嚴謹。
2. **純空白新密碼可通過**：`backend/app/api/auth.py:272`（`if not payload.new_password:`）與 `frontend/src/pages/ChangePasswordPage.tsx:15`（`if (!next)`）均允許純空白字串（例如 `"   "`）。建議未來與密碼長度規則一併收斂。
3. **`ChangePasswordPage.tsx:21-31`（`TemporaryAuthError` 錯誤文案與跨網域 `Retry-After`）**：若改密碼當下 access token 過期且 refresh 因斷線拋出 `TemporaryAuthError(status=0)`，會落到預設「修改密碼失敗，請稍後再試。」而非 `err.message`（「暫時無法確認登入狀態，請稍後再試。」）；另正式環境跨網域下 CORS 未 expose `Retry-After`，429 會退回無分鐘數的「密碼錯誤次數太多，請稍後再試。」（屬安全降級）。
4. **`ChangePasswordPage.tsx:42-63`（快速連按 Enter 防重入）**：`handleSubmit` 未於開頭檢查 `if (submitting) return;`（雖按鈕 `isLoading={submitting}` 已擋連點，補一行 guard 可避免 re-render 前重複送出）。
5. **`ChangePasswordPage.tsx` 未附「返回」連結**：頁面頂部導覽列完整保留，使用者仍可點導覽離開，僅手機操作上加一顆返回按鈕體驗會更直覺。
6. **`frontend/src/api/client.ts:333-345`（註解錯置）**：新增的 `changePassword` 插在原屬 `logout()` 的 JSDoc 註解下方，使該段註解貼在 `changePassword` 上方。

### 未驗證事項
- `RATE_LIMIT_TRUST_XFF=true` 下跨 XFF IP 50 次失敗之實機限流僅經程式碼審查（`rate_limit.py:65-72, 88-91`），未在實機額外送 50 次請求驗證。

### 回退方法
- T36 無 migration 且未改既有資料結構；還原 `auth.py`、`schemas/auth.py`、`refresh_tokens.py`、`client.ts`（`changePassword`）、`App.tsx`（`/account/password`）、`AppLayout.tsx`（選單項），並刪除 `ChangePasswordPage.tsx`、`ChangePasswordPage.test.tsx` 與 `test_change_password.py` 即可完整回退。


---

## T35 — 審查 1

**結論：PASS**
發現：嚴重 0、重要 0、細節 4

### 審查範圍
- **新增檔案**：`frontend/src/api/errorMessages.ts`、`frontend/src/api/errorMessages.test.ts`（8 項）、`frontend/src/pages/scoreEntry/checkText.ts`。
- **修改檔案（T35 部分）**：
  - 後端：`backend/app/api/roster_import.py`、`backend/app/api/schedule_import.py`、`backend/app/services/roster_import.py`、`backend/app/services/schedule_import.py`、`backend/tests/test_roster_import.py`、`backend/tests/test_schedule_import.py`、`fixtures/golden/11_excel_import_edge_cases/expected.json`。
  - 前端：`frontend/src/components/`（`InvitationLinkDialog.tsx`、`MediaWall.tsx`、`StatusBadge.tsx`、`TransferPlayerDialog.tsx`）、`frontend/src/life/`（`errors.ts`、`errors.test.ts`、`admin/adminQueries.ts`）、`frontend/src/pages/`（`AcceptInvitePage.tsx`、`BoxscorePage.tsx`、`ChangePasswordPage.tsx`、`GamesListPage.tsx`、`LeaderboardsPage.tsx`、`LoginPage.tsx`、`MyTeamPage.tsx`、`NewGamePage.tsx`、`PlayerPage.tsx`、`ReportPage.tsx`、`SchedulePage.tsx`、`ScoreEntryPage.tsx`、`ScoreEntryPage.test.tsx`、`StandingsPage.tsx`、`TeamRosterPage.tsx`、`TeamsPage.tsx`、`admin/LeaguesPage.tsx`、`life/LifeCreatePage.test.tsx`、`public/PublicReportPage.tsx`、`scoreEntry/BattingGrid.tsx`、`PitchingGrid.tsx`、`Terminology.tsx`）及對應測試之「球季 → 賽季」文字更新。
- **排除並行中的 T37 改動**：密碼長度／空白政策（`security.py`、`auth.py`、`invitations.py`、`admin_leagues.py`、`teams.py`、`bootstrap_superadmin.py`、`test_password_policy.py`、`utils/passwordPolicy.ts`、表單密碼驗證與 `AcceptInvitePage` 分頁等）。

### 實跑指令與結果
1. **前端靜態檢查、測試與建置**：
   - `cd frontend && npx tsc --noEmit` → 0 errors，`rc=0`。
   - `cd frontend && npm run lint` → 0 errors（6 既有關聯 warning），`rc=0`。
   - `cd frontend && npx vitest run src/api/errorMessages.test.ts src/pages/ScoreEntryPage.test.tsx src/life/errors.test.ts src/pages/life/LifeCreatePage.test.tsx` → 4 files / **77 passed**，`rc=0`。
   - `cd frontend && npm test` → 45 files / **448 passed**、0 failed（含並行 T37 新增測試），`rc=0`。
   - `cd frontend && npx vite build` → 建置成功（2.33s），`rc=0`。
2. **後端靜態檢查與全套測試**（隔離暫存庫 `statscenter_rv_t35_pytest_20261220`，不讀 `backend/.env`、`STORAGE_BACKEND=local`，結束已刪除）：
   - `cd backend && .venv/bin/ruff check app tests` → `All checks passed!`，`rc=0`。
   - `pytest -q backend/tests/test_roster_import.py backend/tests/test_schedule_import.py` → **12 passed**，`rc=0`。
   - `pytest -q backend/tests` → **883 passed**, 1 warning（含並行 T37 測試，無衝突），`rc=0`。
   - **註記**：`test_golden_dataset.py` 執行時重寫了 `fixtures/golden/01_standard_7inning_game/scoreboard.png` 與 `06_walkoff_game/scoreboard.png`（依指示只記錄不還原）。
3. **本機實機 Playwright E2E 驗證**（隔離暫存庫 `statscenter_rv_t35_live_20261220`，後端 `127.0.0.1:18835`、前端 `127.0.0.1:15835`、`LIFE_ENABLED=true`，結束已關閉服務並刪除暫存庫）：
   - 15 項實機錯誤與用詞斷言 → **15 passed, 0 failed**，`rc=0`。
4. **靜態全量掃描腳本（唯讀）**：
   - 掃描 `backend/app/`（非野球人生）全部 132 處 `raise ApiError` 對照 `errorMessages.ts`；
   - 掃描 `frontend/src/` 全部 `err.message` 用法、統一用詞與中文字鄰近半形標點。

---

### 逐項審查結果 (a)–(f)

#### (a) 只改文字、未改行為
- 逐檔審閱 diff：所有 T35 改動僅止於錯誤訊息轉換、匯入逐列錯誤文字、全形標點與名詞統一，未更動條件判斷、API 路徑、HTTP 狀態碼、錯誤代碼、資料流程或版面結構。
- 後端改為中文的 `roster_import`／`schedule_import` 錯誤訊息（`ImportRowError.msg`）僅供前端表格顯示，無任何前端或後端程式對其做英文字串比對。
- 更新的既有測試（`ScoreEntryPage.test.tsx`、`life/errors.test.ts`、`LifeCreatePage.test.tsx`、`test_roster_import.py`、`test_schedule_import.py`、`GamesListPage`／`NewGamePage`／`SchedulePage` 測試）皆僅更換斷言文字並補上無英文洩漏檢查，沒有弱化任何原有斷言。

#### (b) 錯誤代碼對應完整性
- 掃描 `backend/app/` 非野球人生共 132 處 `raise ApiError`：全部均已由 `DETAIL_MESSAGES`、`DETAIL_PATTERNS`、伺服器中文直通或 `CODE_MESSAGES` 涵蓋，無任何英文原文漏出。
- 掃描 `frontend/src/`（非測試、非野球人生）：除 `errorMessages.ts` 內部與 `ChangePasswordPage.tsx:33`（`TemporaryAuthError`）外，已無任何頁面直接顯示 `err.message`。
- 通用代碼分流合理：`409 conflict`、`422 invalid_input`、`403 forbidden` 均先走 `DETAIL_MESSAGES`／`DETAIL_PATTERNS` 精準翻譯，保留具體資訊（例如轉隊背號重複帶出背號與隊名、計分表欠缺背號帶出背號、T33 計分表 409 仍走 `classifyConflict` 專屬分流、T32 `503 server_busy` 與 `TemporaryAuthError` 保留原中文、登入 `429 rate_limited` 顯示「嘗試次數太多，請稍後再試。」、FastAPI 422 陣列回落「輸入的資料格式不正確，請檢查後再試。」）；Excel 匯入逐列錯誤保留完整列號、欄位中文對照（`importFieldLabel`）與具體原因，未被通用句子蓋掉。
- `adminQueries.ts` 將 Pydantic 英文限制訊息（如 `le=`／`max_length=`）統一轉為「有欄位的數值或長度超出允許的範圍」，同時保留自訂中文驗證錯誤；`life/errors.ts` 將 `attribute_dice_cap` 開頭三碼轉為「力量（POW）」等格式。

#### (c) 本機實機錯誤畫面驗證（15/15 通過）
- **登入失敗**：「Email 或密碼不正確。」；**連續失敗 429**：「嘗試次數太多，請稍後再試。」。
- **邀請連結無效／過期**：「找不到這個邀請連結，請確認網址是否正確。」「這個邀請連結已經過期，請聯絡邀請你的人重新產生一個。」（皆全形逗號）。
- **重複球隊／重複球員**：「這個聯盟已經有同名的球隊。」「球員資料不正確或背號重複，請檢查背號與打擊／投球習慣。」。
- **名單 Excel 匯入錯誤**：表頭「背號」「打投」「職稱」，逐列顯示「必須介於 0 到 99」「檔案中背號重複（第 3 列也是這個背號）」「職稱必須是 … 其中之一」等完整中文。
- **賽程 Excel 匯入錯誤**：欄位顯示「date（日期）」「away_team（客隊）」等，逐列顯示「日期格式不正確，請用日期儲存格或 YYYY-MM-DD」「時間格式不正確，請用時間儲存格或 HH:MM」「客隊與主隊不能是同一隊」「找不到球隊「火星隊」」。
- **計分表驗證與完賽前確認**：伺服器驗證顯示「安打（打者合計與對方投手被安打合計）」與「失誤（球員個人合計與球隊失誤）：主隊球員失誤合計 2，球隊失誤 0…」；完賽前確認亦全為中文，無 `batting_h_vs_opponent_pitching_h` 或 `per-player E sum=` 外露。
- **野球人生錯誤**：創角配骰超上限顯示「力量（POW）由骰子得到的點數合計 18，超過單項上限 12…」；管理頁規則試算超上限（Pydantic 422）顯示「送出的內容不符合條件：有欄位的數值或長度超出允許的範圍」。

#### (d) 用詞掃描與一致性
- `frontend/src/`（非測試）全掃：`發佈` 0 處、`Boxscore` 可見文字 0 處、`阻殺` 0 處；`球季` 僅餘 6 處（均屬野球人生刻意保留的「球季事實」與「球季紀錄」）；`seed.py` 未改。
- `cs` 欄位：`BattingGrid.tsx:69` 與 `Terminology.tsx:33` 統一為「盜壘失敗」（修正原先誤稱「阻殺」），語意正確；另註記匯出與野球人生用詞微差於細節 1。
- 野球人生定位聲明（`seasonCodes.ts:128`）仍為規格 §5.4 第 5 點原文（且 `seasonCodes.test.ts:128` 持續鎖定比對通過）。

#### (e) 半形標點掃描
- `frontend/src/`（非測試）全掃緊鄰中文字之半形標點（`,;!?():`）：**0 處殘留**；數字、比分、時間（`HH:MM`）、日期（`YYYY-MM-DD`）、英文（`R/R`）、網址均未被誤改。

#### (f) 測試與建置
- 前端 `tsc` 0 錯誤、`eslint` 0 錯誤、`vitest` 448 passed、`vite build` 成功；後端 `ruff` 全過、`pytest` 883 passed（均無受 T37 影響的失敗）。

---

### 必修項目
無。

### 細節（4 項，不擋 PASS）
1. **`cs` 跨模組用詞略有差異**：計分表（`BattingGrid.tsx:69`）與術語表（`Terminology.tsx:33`）已統一為「盜壘失敗」，但 Excel 匯出表頭（`backend/app/services/exports.py:15`）為「盜壘刺」、野球人生（`cardCodes.ts:109`、`TrialSection.tsx:21`）為「盜壘出局」。三處語意皆為 Caught Stealing、已無原本「阻殺」的誤導，日後可視需要再統一。
2. **`backend/app/api/games.py:593`（既有行為）**：Ghost 投手不可設勝敗救援的中文錯誤訊息內夾英文欄位名（`不可設定 is_win, is_loss`），因含中文會由 `apiErrorMessage` 原樣顯示。
3. **登入頁 429 未顯示剩餘分鐘數**：`LoginPage.tsx` 走 `apiErrorMessage` 顯示「嘗試次數太多，請稍後再試。」（未如 `ChangePasswordPage` 在可讀 `Retry-After` 時加「請 N 分鐘後再試」）；語意清楚且跨網域行為一致。
4. **檔案下載按鈕未個別捕捉錯誤（既有行為）**：`BoxscorePage`、`LeaderboardsPage`、`SchedulePage`、`TeamRosterPage` 直接呼叫 `download*` 未包 `try/catch` 顯示 `FormError`（非 T35 引入）。

### 未驗證事項
- `errorMessages.ts` 中 90 餘條 `DETAIL_MESSAGES`／`DETAIL_PATTERNS` 採全量靜態對照＋實機抽測 15 個代表性情境驗證，未逐條於瀏覽器觸發每一條罕見 404／422 訊息。

### 回退方法
- T35 無 migration 且不改資料與行為邏輯；還原上述文字／錯誤訊息檔案與 `errorMessages.ts`／`checkText.ts` 即可完整回退。

## T37 — 審查 1

**結果：FAIL。必修 1 項，細節 7 項。**

後端很扎實：設定密碼的入口都已套用規則、錯誤代碼一致；`_bcrypt_secret` 的截斷和修改前產生的雜湊完全相容；登入、修改密碼的「目前密碼」、已有帳號者接受邀請，在後端都不受影響。

唯一的必修在前端的接受邀請頁：新增的分頁**預設停在「建立新帳號」**，而且這一頁會在送出前先檢查密碼規則。T37 之前任何非空密碼都能設定，所以必定有既有帳號的密碼不到 8 碼。這些人照預設分頁輸入既有密碼時，會被擋下並看到「密碼至少需要 8 個字元。」，請求根本沒有送出，畫面也沒有引導他們改用另一個分頁。這正是 Kris 要求不可受影響的路徑。

### 範圍
用 `git diff` 與內容區分 T35、T36 與 T37。T37 的部分：
- **後端**：`backend/app/core/security.py`（`validate_new_password`、`_bcrypt_secret`），以及 `auth.py` change-password 內的 `validate_new_password` 呼叫、`invitations.py`、`teams.py`、`admin_leagues.py`、`db/bootstrap_superadmin.py`。
- **前端**：`frontend/src/utils/passwordPolicy.ts`、`errorMessages.ts` 的三個代碼，以及 `ChangePasswordPage`、`AcceptInvitePage`、`TeamRosterPage`、`admin/LeaguesPage` 中與密碼相關的部分。
- **測試**：`backend/tests/test_password_policy.py`（新，100 項）、`test_admin_leagues.py`、`AcceptInvitePage.test.tsx`、`TeamRosterPage.test.tsx`、`LeaguesPage.test.tsx`。
- 全形標點、訊息改寫等屬 T35，不審。

### 必修
1. **接受邀請頁預設停在「建立新帳號」，會擋下密碼不到 8 碼的既有帳號**（`AcceptInvitePage.tsx`：`useState<"new" | "existing">("new")`，`mode === "new"` 時先跑 `validateNewPassword`）。
   - **實測**（本機，Playwright 390px）：用 HEAD 版雜湊建立既有帳號 `legacy3c`（密碼 `abc`），打開邀請連結，不切換分頁，輸入 Email 與既有密碼後按「加入」。畫面顯示「密碼至少需要 8 個字元。」，攔截到的 `POST /accept` 是 0 次。同一組帳密切到「使用既有帳號」後可以順利加入，並導向 `/games`。
   - **為什麼是必修**：
     - 修改前（HEAD）這一頁只有一張表單，由後端依 Email 判斷新舊帳號，既有帳號輸入任何既有密碼都能加入。
     - 現在照預設操作的既有使用者會被擋下，錯誤訊息還暗示「密碼要改長」。
     - 如果他照這個暗示在同一分頁改輸入一組 8 碼以上的「新」密碼，後端會走既有帳號分支，回 401「帳號或密碼錯誤」，並記一次登入失敗（同一個限流器）。整個流程誤導使用者，可能讓人卡住甚至被暫時鎖住。
     - 後端本來就只在建立新帳號時檢查規則（既有 Email + 短密碼一律走密碼驗證），所以這是前端獨有的問題。
   - **這個分頁超出必要**：原本畫面不需要區分兩種情況，後端已經會依 Email 決定。
   - **建議**（任選）：
     - 接受邀請頁不要在送出前擋密碼規則，改成依後端回的 `password_too_short`／`password_too_long`／`password_blank` 顯示訊息（後端只會在新帳號時回這三個代碼），這樣也就不需要分頁。
     - 或者保留分頁，但預設停在「使用既有帳號」，或在錯誤訊息中加上「已有帳號？請改用『使用既有帳號』」。

### (a) 設定密碼的入口
我獨立 grep 了 `hash_password` 與所有寫入 `password_hash` 的地方（`backend/app`、腳本、種子、`handoff/**`）。
- **產品入口共 6 個，都已在寫入前呼叫 `validate_new_password`**：

| 入口 | 檢查位置 |
|---|---|
| `auth.py` change-password | 在目前密碼驗證與限流之後 |
| `invitations.py` accept | 只在 `existing is None` 的建立新帳號分支 |
| `teams.py` captain-account | 409 檢查之後 |
| `teams.py` players account | 409 檢查之後 |
| `admin_leagues.py` 建立聯盟管理員 | 404 檢查之後 |
| `db/bootstrap_superadmin.py` | CLI，不合規時 `SystemExit` |

- **其他寫入點**：`app/db/seed.py`（固定示範密碼 `ChangeMe123!`，合規）與 handoff 內各 e2e／合成資料腳本（隨機 32 個十六進位字元或合成密碼）都是非產品路徑，而且符合規則。沒有其他會設定密碼的 API（沒有重設密碼端點）。
- **錯誤代碼一致**：各入口都是 422 加 `password_blank`／`password_too_short`／`password_too_long`，判斷順序都是空白、長度不足、位元組過長。request schema 沒有殘留其他 `min_length` 會產生不同代碼。

### (b) `_bcrypt_secret` 截斷（核心函式）
用 `git show HEAD:backend/app/core/security.py` 載入**修改前**的 `hash_password`／`verify_password`，與新版交叉驗證四種組合：舊雜湊配新驗證、舊雜湊配舊驗證、新雜湊配舊驗證、新雜湊配新驗證。
- **涵蓋的密碼**：3 碼、空字串、前後空白、剛好 72 bytes、73、100 bytes ASCII；`'a'*71+'中文字'`（第 72 個 byte 落在字元中間）、`'a'*70+'中文字'`、`'x'*69+'😀😀'`；120 bytes 中文、組合字元 90 bytes、ZWJ 家庭表情 100 bytes、8 個 Tab。
- **結果**：四種組合全部驗證成功，錯誤密碼全部失敗（超過 72 bytes 時，我把**前段**字元改掉來確認確實失敗）。
- **截斷在多位元組邊界**：直接用 `bcrypt.hashpw` 比對「完整 UTF-8」與「截到 72 bytes（不是合法 UTF-8）」，同一個 salt 得到的雜湊相同。也就是說，舊行為本來就是位元組截斷，新的 `[:72]` 與它逐位元組等價。passlib 收到 bytes 時直接使用、不會重新解碼，所以不會因為不完整的 UTF-8 出錯。
- **NUL 字元**：修改前後的 `hash_password` 與 `verify_password` 都丟 `PasswordValueError`，行為沒有改變（見細節 1）。
- **側信道與意外等價**：截斷只是 O(n) 的切片，成本由 bcrypt 主導，沒有新的時間差。等價的情況只限超過 72 bytes 的部分（既有行為），新設定的密碼已被 72 bytes 上限擋住。
- **模擬 bcrypt 4.1 嚴格行為的測試有效**：把 `_bcrypt_secret` 改回不截斷後，`test_verify_password_caps_at_72_bytes_for_strict_bcrypt_compatibility` 會失敗。但它只代理 `verify`，而且真的升級 bcrypt ≥ 4.1 時，passlib 1.7.4 在載入後端時本身就會出問題，所以 `pyproject.toml` 的 `bcrypt>=4.0,<4.1` 釘版仍是必要的。這個測試只能保護我們自己這一層。

### (c) 不受影響的三條路徑（本機實測，帳號用 HEAD 版雜湊建立）
- **3 碼密碼帳號**：
  - 登入：200。
  - 用 3 碼接受另一聯盟的邀請：200；錯誤密碼 401。
  - 修改密碼時目前密碼錯、新密碼也不合規：400 `invalid_current_password`（先驗證目前密碼，並記入限流）。
  - 目前密碼正確、新密碼不合規：422 `password_too_short`。
  - 改成合規的 `NewPass 8`：204；舊密碼登入 401，新密碼登入 200。
- **100 bytes 密碼帳號**（`'長'*30+'x'*10`，第 72 個 byte 落在字元中間）：上述各步驟結果完全相同。
- **順序沒有變成探測旁路**：change-password 仍是先查限流、再驗證目前密碼，之後才檢查新密碼規則；測試 `test_change_password_checks_current_password_before_new_password_policy` 會在順序被調換時失敗。
- 接受邀請的探測問題見細節 2。

### (d) 接受邀請頁的分頁（本機 Playwright 390px，攔截請求）

| 情況 | 結果 |
|---|---|
| 預設分頁＋既有 3 碼帳號 | **被擋、0 次請求**（必修） |
| 「使用既有帳號」＋既有 3 碼帳號 | 加入成功 |
| 預設分頁＋新 Email＋合規密碼 | 建立帳號並加入 |
| 預設分頁＋既有 8 碼帳號 | 加入成功（後端走既有帳號分支，忽略姓名） |
| 「使用既有帳號」＋**打錯的 Email**＋8 碼 | **建立了一個新帳號**（見細節 3） |

- 錯誤訊息本身清楚，「使用既有帳號」分頁有說明文字「使用已有的 Email 與密碼加入這支球隊。」。

### (e) 前後端位元組數檢查
用同一組 16 個案例比對前端 `validateNewPassword`（Node、`TextEncoder`）與後端 `validate_new_password`：
- **位元組判斷全部一致**：英數、8 個中文、24 個中文剛好 72 bytes、25 個字 73 bytes、表情、ZWJ 家庭表情、組合字元、71 個 ASCII 加一個表情（75 bytes）。
- **字數判斷有差異**：見細節 4。
- **提示文字**：「至少 8 個字元、最多 72 個英數字（中文字約 24 個），不可全為空白。」四個表單都有顯示（`description={PASSWORD_HINT}`）。
- **前後空白**：四個表單都沒有 `trim` 密碼，原樣送出。

### (f) 無關行為與測試品質
- **登入頁**沒有加密碼規則（只有 T35／T36 的訊息與導向改動）；`verify_password` 的呼叫點只有登入、change-password 的目前密碼、接受邀請的既有帳號分支。
- **既有測試沒有被弱化**：`test_admin_leagues.py` 只把「不存在聯盟」那項的密碼從 `x` 改成合規值（404 檢查在規則之前，原本就會回 404，屬無害調整）；`LeaguesPage.test.tsx` 是新增一項。
- **100 項新測試**：
  - 組成：5 個入口 ×（12 個不合規 + 6 個合規）= 90 項，加上 CLI 4 項與不受影響、順序、嚴格 bcrypt 等 6 項。
  - 每個入口重跑同一組案例略顯重複，但確實驗證了每個入口都有套用規則，不是灌數。
  - 把規則改成 no-op、截斷改成不截斷後（scratch 複本）：68 項失敗、32 項通過。通過的是「合規密碼可通過」「既有短密碼可接受邀請」與順序測試，這些本來就該在兩種情況都通過，順序測試則會在順序調換時失敗。
  - 只有一點不精確：`test_legacy_overlong_password_*` 的註解說「模擬 T37 之前寫入的雜湊」，實際是用 `make_user` 經由**新的** `hash_password` 產生的（見細節 5）。真正的舊雜湊相容性由我上面的交叉驗證補足。

### (g) 檢查結果
- **後端**：`ruff check` 通過；全套 **883 passed**（含 T35、T36 在工作目錄中的改動）。
- **前端**：`tsc -b` 通過；`eslint` 0 錯 8 警告（都不在 T37 檔案）；`vitest` 45 檔、448 項全過；`npm run build` 成功。

### 細節（不阻擋）
1. **密碼含 NUL 字元會回 500**：例如在接受邀請建立新帳號時用 `abcd\0efgh`；登入時同理。這是 passlib 的 `PasswordValueError`，修改前就是這樣，不是 T37 引入的。可以考慮在 `validate_new_password` 加上 422。
2. **接受邀請可以用來探測 Email 是否已註冊**：拿著一個有效邀請連結，送「Email + 1 碼密碼」，未註冊的 Email 回 422 `password_too_short`（不消耗邀請、不記限流），已註冊的回 401。修改前，探測未註冊的 Email 會直接建立帳號並用掉邀請，無法重複探測。需要持有有效邀請才能做，風險低，但這是新出現的差異。可以考慮讓新帳號分支也記入限流，或改成先驗證規則再查 Email。
3. **「使用既有帳號」分頁打錯 Email 時，會靜默建立新帳號**：實測 `legacy8@rv.invaild`（打錯字）建立了一個新帳號、綁定球員並用掉邀請。修改前的單一表單也是這樣，但現在分頁名稱寫「使用既有帳號」，結果卻是新建帳號，比原本更容易誤導。如果保留分頁，這個分頁送出時應該只走既有帳號分支（需要後端支援），否則就回到單一表單。
4. **字數判斷前後端不一致**：前端 `password.length` 算 UTF-16 單位，後端 `len` 算字元。4 個表情：前端放行、後端回 `password_too_short`，畫面會顯示後端的訊息，所以結果正確。另外 `﻿`×8 前端判為空白、後端接受；`\x1c`×8、`\x85`×8 前端放行、後端判為空白。都是極端案例，最後以後端為準。
5. **`test_legacy_overlong_password_*` 的註解不精確**：如上所述。可以改用 `passlib` 直接對完整字串產生雜湊，才是真正的「舊雜湊」。
6. **`bootstrap_superadmin` 在帳號已存在時也會先檢查密碼**：環境變數的密碼不合規時，即使帳號已存在、原本什麼都不做，也會 `SystemExit`。它是 DEPLOY.md 寫的一次性手動腳本，不會在啟動時執行，影響很小。
7. **接受邀請頁的分頁標題**：tab 的無障礙名稱重複（DOM 內文字是「建立新帳號建立新帳號」，是 `TabList` 元件為了避免粗體造成寬度變化的作法）。不影響使用。

### 執行方式與環境
- **暫存庫**：都由 `scratchpad/t37/withdb.sh` 建立，名稱為 `statscenter_rv_t37_<時間>_<亂數>`，建立前確認不存在，結束只刪除自己建立的（共 3 個，都已刪除）。在沒有 `.env` 的暫存工作目錄執行，不讀 `backend/.env`。
- **既有帳號**：用 HEAD 版 `security.py`（`git show` 輸出到 scratch 後載入）產生雜湊，直接寫入暫存庫，確保是真正的修改前雜湊。
- **本機服務**：uvicorn 跑在 18934、Vite 跑在 15934，已關閉，沒有殘留行程或在聽的連接埠。
- **其他資料庫**：未碰既有資料庫（statscenter、statscenter_c2、statscenter_rv_agy、statscenter_rv_claude），也沒有碰 `statscenter_rv_t35_*`。
- **其他限制**：沒有 git 寫入，只用 `git diff`／`git show` 讀取；handoff 沒有新的 `__pycache__`。
- **golden 圖片被測試改寫**：我跑後端全套時，`fixtures/golden/01_standard_7inning_game/scoreboard.png` 與 `06_walkoff_game/scoreboard.png` 被 `test_golden_dataset.py` 重新寫入，git 狀態為已修改，依指示只記錄、不還原。`fixtures/golden/11_excel_import_edge_cases/expected.json` 在我審查前就已修改，屬 T35。
- **截圖**：`/private/tmp/claude-501/s/169030549867/scratchpad/t37/shots/`（`inv_*`）。

## T37 — 審查 2

**結果：FAIL。必修 1 項（細節 2 修正時新引入），細節 4 項。**

第一輪的必修已確實修好：接受邀請頁恢復成單一表單，送出前不再檢查密碼規則，四種情況實測都正確。細節 1、4、5、6、7 也都修好。

但細節 2 新加的 `login_limiter.record_success(payload.email)` 帶來一個新的**限流繞過**：只要在別人的 Email 前後加空白，就能在「建立新帳號」分支清掉那個人的登入失敗計數。

### 必修
1. **用加了空白的 Email 接受邀請，可以清掉任何帳號的登入失敗計數**（`invitations.py` 新帳號分支的 `record_success`）。
   - **原因**：限流器以 `email.strip().lower()` 當鍵，但「Email 是否已存在」的查詢用原字串（`citext` 只處理大小寫，不處理空白）。所以 `" victim@x"` 被當成不存在的 Email，走建立新帳號分支；密碼合規時呼叫 `record_success(" victim@x")`，清掉的卻是 `victim@x` 的失敗計數。
   - **實測**（本機）：對既有帳號 `legacy3@rv.invalid` 猜錯 9 次（未達 10 次門檻），用一張邀請連結送 `" legacy3@rv.invalid"` 加合規密碼 → 200，資料庫多了一個 Email 為 `[ legacy3@rv.invalid]` 的帳號；接著再猜錯 9 次仍全是 401，第 11 次才 429。也就是每用掉一張邀請，就多 9 次猜密碼機會，沒有上限。
   - **影響範圍與前提**：
     - 只有能建立邀請的人（聯盟管理員，`require_role("admin")`）才拿得到邀請連結；管理員可以自行新增球員再產生邀請，所以邀請張數實際上沒有限制。
     - 受害者不限於自己的聯盟，任何 Email 都可以，包含其他聯盟的使用者與 super_admin。也就是聯盟管理員可以藉此繞過每個 Email 15 分鐘 10 次的鎖定，對任何帳號做線上暴力猜測（IP 層級限流預設關閉）。
     - 每次重置會用掉一張邀請、留下一個垃圾帳號並綁定球員，容易被察覺；bcrypt 也限制了速度。可利用性不高，但它直接抵銷了限流器的目的，而且是這次新加的行為，T37 之前的新帳號分支不呼叫 `record_success`。
   - **已鎖住時無法用這招解鎖**：受害者已被鎖時，`check_blocked(" victim@x")` 會先回 429（同一個正規化鍵），實測確認。所以這招只能在快到門檻前重置，正好可以無限循環。
   - **測試沒有涵蓋**：`test_invite_new_account_invalid_password_is_rate_limited_without_locking_normal_typos` 驗證的正是這個 `record_success`，但沒有測 Email 前後有空白的情況。
   - **建議**（任選，都很小）：
     - 新帳號分支不要呼叫 `record_success`。打錯幾次的受邀者最多被擋 15 分鐘；或者
     - 讓「Email 是否已存在」的查詢與建立帳號都用與限流器相同的正規化 Email（例如先 `strip()`），這樣 `" victim@x"` 會走既有帳號分支、需要密碼。這也順便擋掉建立出前後有空白的 Email 帳號（目前修改前就能建，屬既有問題）。

### (a) 必修複審：接受邀請頁（本機 Playwright，攔截 `POST /accept`）
- **畫面**：和 HEAD 一樣是單一表單（姓名、Email、設定密碼、加入），沒有分頁。T37 只多了密碼欄的說明「第一次使用請設定密碼：至少 8 個字元、最多 72 個英數字（中文字約 24 個）。已經有帳號請輸入原本的密碼。」；`git diff` 另外只有 T35 的全形標點，以及錯誤訊息改走 `inviteErrorMessage`。

| 情況 | 請求 | 結果 | 畫面訊息 |
|---|---|---|---|
| 既有帳號，密碼 `abc`（HEAD 雜湊） | 1 次，200 | 加入並導向 `/games` | 無 |
| 既有帳號，100 bytes 密碼（第 72 byte 在中文字中間，HEAD 雜湊） | 1 次，200 | 加入並導向 `/games` | 無 |
| 新 Email＋`Fresh Pass 8`（1280px） | 1 次，200 | 建立並導向 `/games` | 無 |
| 新 Email＋`short` | 1 次，422 | 留在頁面 | 「密碼至少需要 8 個字元。如果你已經有帳號，請確認 Email 是否輸入正確。」 |
| 新 Email＋25 個中文字 | 1 次，422 | 留在頁面 | 「密碼太長，請縮短（最多 72 個英數字，中文字約 24 個）。如果你已經有帳號…」 |
| 新 Email＋8 個空白 | 1 次，422 | 留在頁面 | 「密碼不可全為空白。如果你已經有帳號…」 |

- 訊息清楚，附加的那句正好提醒「其實有帳號、只是 Email 打錯」的人，不再誤導。其他三個表單（修改密碼、建立隊長帳號、建立球員帳號、建立聯盟管理員）仍在送出前檢查，未改動。

### (b) 細節 2 的頻率限制（本機實測，預設 `RATE_LIMIT_TRUST_XFF=False`）
- **既有帳號接受邀請的行為沒有改變**：HEAD 的既有帳號分支本來就先 `check_blocked`，失敗 `record_failure`、成功 `record_success`；現在只是把 `check_blocked` 提早到查 Email 之前，結果一樣。實測：對 `admin@demo-league-b.demo` 登入錯 10 次後，正確密碼登入 429，用正確密碼接受邀請也是 429（`Retry-After`，code `rate_limited`），與修改前相同。
- **`record_success` 能不能用別人的 Email 重置**：完全相同的 Email（含大小寫變化，`citext`）會走既有帳號分支，需要正確密碼，無法重置，實測大寫版本 429／走既有分支；**但加空白的 Email 可以**，見必修 1。
- **預先鎖住尚未註冊的 Email（阻斷服務）**：實測用同一張邀請連結、不存在的 Email 送 10 次不合規密碼（邀請不會被用掉），之後真正的受邀者用合規密碼 → 429，要等 15 分鐘。但這**不是新的風險**：任何人都能對任何 Email 呼叫 `/auth/login` 錯 10 次達到相同效果（實測同樣 429），而且新路徑還需要有效邀請連結。只會延遲 15 分鐘，不是永久，列細節 1。
- **IP 維度**：`extract_client_ip` 在預設設定下回 `None`，IP 計數不啟用；啟用 XFF 時新帳號分支的 `record_failure` 也會累積 IP 計數，與登入相同。
- **探測 Email 是否已註冊**：未註冊 422、已註冊 401 的差異仍在，但每個 Email 10 次就被鎖；探測本身只需要 1 次，所以限流對「逐一換 Email 探測」沒有作用（實測 30 個不同 Email 各 1 次全回 422）。仍需有效邀請連結、邀請不會被用掉。登入端點本身回應一致，不洩漏。列細節 2。

### (c) NUL 字元
- **既有帳號不受影響**：用 HEAD 版 `hash_password("ab\0cdefgh")` 會丟 `PasswordValueError`，所以不可能有任何既有雜湊來自含 NUL 的密碼；`verify_password` 遇 NUL 直接回 `False` 不會誤拒合法密碼。
- **三條驗證路徑實測都不再 500**：登入 401、修改密碼的目前密碼 400 `invalid_current_password`、接受邀請既有帳號分支 401。設定路徑（修改密碼新密碼、邀請新帳號、隊長帳號、球員帳號）都回 422 `password_invalid_char`。
- **孤立代理字元仍會 500**：JSON 中的 `"\ud800"` 在登入與接受邀請都回 500（`UnicodeEncodeError`）；HEAD 版 `hash_password`／`verify_password` 同樣丟例外，屬既有問題，列細節 3。

### (d) 前後端一致性
- 前端的 29 個空白字元與 Python `str.isspace()` 逐一比對（掃描整個 Unicode 範圍），完全相同。
- 用實際的 `passwordPolicy.ts`（`npx tsx` 執行，tsx 只進 npm 快取，未改動專案）與後端 `validate_new_password` 比對 58 個案例：上次 16 個，加上 29 種空白各 8 個、`﻿`、`​`、`᠎`、代理對（`😀`、`𠮷`，7 個與 8 個）、國旗（區域指示符）、NUL 在前／中／全部、空白加 NUL。**0 個差異**。上次的 4 個表情、`﻿`、`\x1c`、`\x85` 差異都已消失。

### (e) 第一輪項目沒有迴歸
- **6 個入口**：都仍呼叫 `validate_new_password`（`auth.py:274`、`invitations.py:206`、`teams.py:122,161`、`admin_leagues.py:119`、`bootstrap_superadmin.py:34`）。
- **舊雜湊相容性**：`security.py` 這次改了 `verify_password`（加 NUL 判斷），所以重跑交叉驗證：13 種密碼 × 新舊雜湊 × 新舊驗證全部成功，錯誤密碼全部失敗，含 NUL 的變體一律 `False`。
- **不受影響的路徑**：3 碼與 100 bytes 既有帳號登入、接受邀請（上表）、修改密碼（目前密碼錯＋新密碼不合規 400、新密碼不合規 422、合規 204、舊密碼 401）都和第一輪相同。
- **change-password 順序**：仍是 `check_blocked` → 驗證目前密碼 → `validate_new_password` → `password_unchanged`。
- **`bootstrap_superadmin`**：先查帳號，存在就印出並返回，不存在才檢查密碼，順序正確；新增的 noop 測試涵蓋。

### (f) 測試與檢查
- **新測試在修改前會失敗**：在 scratch 複本把本輪修正（NUL 判斷、邀請限流、bootstrap 順序）改回去後，相關的 13 項中 9 項失敗：5 個入口的 NUL 案例、bootstrap 兩項、`test_nul_password_never_returns_500_on_verification_paths`、`test_invite_new_account_invalid_password_is_rate_limited_without_locking_normal_typos`。其餘 4 項是合規密碼的正常案例。
- **未弱化**：`test_change_password.py`、`test_admin_leagues.py`、`test_invitations.py` 自第一輪後未變；`test_password_policy.py` 只把 bootstrap 測試拆成「新帳號拒絕」與「已存在時不動作」兩項，並新增兩項。前端新增 `passwordPolicy.test.ts`。
- **結果**：

| 項目 | 結果 |
|---|---|
| 後端 `ruff check` | 通過 |
| 後端全套 | **892 passed** |
| 前端 `tsc -b` | 通過 |
| 前端 `eslint` | 0 錯 8 警告（都不在 T37 檔案，與第一輪相同） |
| 前端 `vitest` | 46 檔、457 項全過 |
| 前端 `npm run build` | 成功 |

### 細節（不阻擋）
1. **未註冊 Email 可被預先鎖 15 分鐘**：持有邀請連結的人可讓真正的受邀者暫時無法加入，但 `/auth/login` 本來就能對任何 Email 做到，不是新風險。
2. **探測 Email 是否已註冊的差異仍在**：每個 Email 只需 1 次，限流擋不住；需持有有效邀請連結。若要徹底消除，新帳號分支的密碼規則錯誤可以等到確認 Email 不存在之後……但這本身就會透露存在與否，屬設計取捨，記錄即可。
3. **孤立代理字元（`\ud800`）會 500**：登入與接受邀請都是，修改前就是如此。
4. **可建立 Email 前後有空白的帳號**：修改前就能建（必修 1 的第二個建議可一併處理）。

### 執行方式與環境
- **暫存庫**：本輪由 `scratchpad/t37/withdb.sh` 建立 3 個 `statscenter_rv_t37_` 開頭的資料庫（實機一個、全套一個、「修改前會失敗」一個），建立前確認不存在，結束都已刪除；不讀 `backend/.env`。
- **既有帳號**：以 HEAD 版 `security.py` 產生雜湊直接寫入暫存庫。
- **本機服務**：uvicorn 18934、Vite 15934，已關閉，沒有殘留行程或在聽的連接埠。
- **其他限制**：未碰既有資料庫與 `statscenter_rv_t35_*`；沒有 git 寫入（只用 `git diff`／`git show`）；handoff 沒有新的 `__pycache__`；scratch 複本已刪除。
- **golden 圖片**：`fixtures/golden/01_standard_7inning_game/scoreboard.png`、`06_walkoff_game/scoreboard.png` 仍為已修改（後端全套中的 `test_golden_dataset.py` 會重寫），只記錄不還原；`11_excel_import_edge_cases/expected.json` 屬 T35。
- **截圖**：`/private/tmp/claude-501/s/169030549867/scratchpad/t37/shots/`（`inv2_*`）。

## T39 — 審查 1

- **結果**：**PASS**
- **發現**：嚴重 0、重要 0、細節 4
- **必修項目**：無

### 審查範圍
只審 T39（帳號身分顯示名稱統一：`super_admin`「系統管理員」、`admin`「聯盟管理員」、`power`「球隊管理員」、`user`「球員」；名單職稱領隊／教練／隊長／隊員維持不變）：
- 修改：`frontend/src/lib/roles.ts`、`frontend/src/pages/AcceptInvitePage.tsx`、`frontend/src/pages/MyTeamPage.tsx`、`frontend/src/pages/TeamRosterPage.tsx`、`frontend/src/api/errorMessages.ts`、`frontend/src/pages/admin/LeaguesPage.tsx`、`frontend/src/pages/life/admin/AuditSection.tsx`、`frontend/src/pages/life/admin/CapabilitiesSection.tsx`
- 新增：`frontend/src/lib/roles.test.ts`
- 更新測試：`frontend/src/components/AppLayout.test.tsx`、`frontend/src/components/LeagueSwitcher.test.tsx`、`frontend/src/pages/admin/LeaguesPage.test.tsx`、`frontend/src/pages/TeamRosterPage.test.tsx`
- 後端：未修改（以下已獨立掃描 `backend/app/` 驗證）。
- 排除範圍：工作目錄內同期的 T37（密碼規則）與既有已審的 T33–T36 未提交改動不在本次審查範圍。

### 實跑指令與結果
| 指令 | 結果 |
|---|---|
| `cd frontend && npx tsc --noEmit` | 通過（0 errors，退出碼 0） |
| `cd frontend && npm run lint` | 通過（0 errors；6 個既有 react-refresh warnings，退出碼 0） |
| `cd frontend && npx vitest run src/lib/roles.test.ts src/components/LeagueSwitcher.test.tsx src/components/AppLayout.test.tsx src/pages/admin/LeaguesPage.test.tsx src/pages/TeamRosterPage.test.tsx` | 全過（含新增 `roles.test.ts`） |
| `cd frontend && npm test` | **47 test files / 458 passed, 0 failed**（退出碼 0） |
| `cd frontend && npx vite build` | 通過（2.13s，退出碼 0） |
| 本機實機 Playwright 走查（暫存庫 `statscenter_rv_t39_live_20261220`、uvicorn `127.0.0.1:18839`、Vite `127.0.0.1:15839`，產出 14 張截圖並逐張目視檢查） | 全數符合預期（註：腳本自動化斷言 `c1a` 因 `[role="menu"].first` 命中「查看聯盟」選單而非頭像選單而誤報，已直接目視 `01_sa_menu.png` 確認頭像選單正確顯示「系統管理員」） |

### 逐項檢查結論

#### (a) 只改文字、未改行為與測試有效性
- 逐檔比對 `git diff`：`roles.ts` 僅修改 `ROLE_LABELS` 顯示字串；`AcceptInvitePage.tsx` 與 `MyTeamPage.tsx` 移除重複的區域 `ROLE_LABELS` 改用共用 `roleLabel`；其餘 6 個前端頁面／錯誤訊息檔僅改動畫面與提示文字。完全未修改角色代碼（`super_admin`／`admin`／`power`／`user`）、權限判斷、API 路徑／參數、路由或版面結構。
- `AppLayout.test.tsx`、`LeagueSwitcher.test.tsx`、`LeaguesPage.test.tsx`、`TeamRosterPage.test.tsx` 只更新角色顯示字串斷言，沒有刪除或放寬任何檢查；新增的 `frontend/src/lib/roles.test.ts` 直接驗證四種角色的對應字串與未知值 fallback。

#### (b) 獨立全庫掃描與後端權限對照
獨立掃描 `frontend/src/`（排除 `*.test.*`）與 `backend/app/`：
1. **`進階使用者`／`一般使用者`**：前後端皆為 **0 筆**，已完全清除。
2. **`隊長`（共 3 處）**：`frontend/src/pages/PlayerPage.tsx:28`、`frontend/src/pages/TeamRosterPage.tsx:51`、`backend/app/services/roster_import.py:33`，三處皆為球員名單「職稱」，未誤改。
3. **`隊員`（共 4 處）**：`frontend/src/pages/PlayerPage.tsx:29`、`frontend/src/pages/TeamRosterPage.tsx:52`、`backend/app/services/roster_import.py:28, 33`，皆為球員名單「職稱」與 Excel 匯入範例值，未誤改。
4. **未帶「系統／聯盟／球隊」前綴的 `管理員`**：
   - `frontend/src/`（非測試）：**0 筆**（已全部具體化為系統管理員／聯盟管理員／球隊管理員）。
   - `backend/app/`：僅 `backend/app/db/seed.py:312`（種子資料顯示名稱 `f"{league.name} 管理員"`）與 migration `0022` 的 docstring 註解 2 處，後端 API 回應與匯入／匯出訊息無需改動的使用者可見角色名稱。
5. **所有「聯盟管理員」對應後端實際權限核對**：
   - `frontend/src/api/errorMessages.ts:92`（「只有上傳者或聯盟管理員可以刪除這則內容。」）：對照 `backend/app/api/media.py:153-163`，該端點使用 `Depends(get_current_league_id)`（`super_admin` 403）且檢查 `user.role != "admin"`，確實僅限聯盟管理員。
   - `frontend/src/pages/life/admin/AuditSection.tsx:35`、`CapabilitiesSection.tsx:57`（`聯盟管理員 #N`）：`/api/v1/life/admin/*` 全線拒絕 `super_admin`（403），僅聯盟管理員可寫入稽核紀錄，說法正確。
   - `frontend/src/pages/admin/LeaguesPage.tsx`（11 處）與 `frontend/src/api/errorMessages.ts:42, 55`：皆對應聯盟 `admin` 帳號指派／建立／撤銷流程，說法正確。
   - 既有未動檔案 `frontend/src/pages/public/PublicLayout.tsx:66` 寫「或聯盟管理員尚未開放公開檢視」，但後端 `public_enabled` 實際由 `super_admin` 控制（`backend/app/api/admin_leagues.py:61`），非 T39 引入，列於細節 3。

#### (c) 本機實機操作與 14 張截圖目視檢查（1280px／768px／390px）
截圖位於 `/var/folders/ms/3lctz_rx1sq1c8fxt99_r9j80000gn/T/rv_t39_shots_93g06no2/`，逐張確認結果：
- **四種身分頭像選單與聯盟切換**（`01_sa_menu.png`、`06_multi_switcher.png`）：`super_admin` 顯示「系統管理員」；多聯盟帳號頭像選單顯示「聯盟管理員 · 晨光社區棒球聯盟」，切換清單清楚列出「聯盟管理員」「球隊管理員」「球員」。
- **球隊名單頁**（`07_roster_desktop_1280.png`、`08_roster_create_captain_dialog.png`、`09_roster_invite_dialog.png`、`10_roster_tablet_768.png`、`11_roster_mobile_390.png`）：
  - 桌機按鈕為「產生球隊管理員邀請連結」「直接建立球隊管理員帳號」，對話框為「建立球隊管理員帳號／球隊管理員 Email」與「球隊管理員邀請連結」。
  - 名單「職稱」欄保留「隊長」「隊員」，表單預設維持「隊員」。
  - 最窄桌機寬度 **768px**（隊名「晨光海豚社區棒球隊」9 字元）時 `scrollWidth=768, clientWidth=768`，兩顆較長按鈕與標題並排無換行破版、無裁切、無水平溢出；手機 **390px** 時 `scrollWidth=390`，管理按鈕依 `isDesktop` 隱藏，職稱正常顯示。
- **接受邀請頁**（`12_invite_power_390.png`、`13_invite_user_390.png`）：390px 手機畫面清楚顯示「你正在以「球隊管理員」的身分加入 晨光社區棒球聯盟 晨光海豚社區棒球隊。」與「你正在以「球員」的身分加入 晨光社區棒球聯盟 港灣鯨魚隊，球員：王四。」無溢出。
- **我的球隊頁**（`14_my_team_mobile_390.png`）：390px `scrollWidth=390`，邀請紀錄「身分」欄顯示「球員」（非「隊員」）；無所屬球隊的 `power` 帳號實測顯示「找不到你擔任球隊管理員的球隊。」。
- **聯盟管理頁**（`02_leagues_desktop.png`、`03_leagues_assign_create.png`、`04_leagues_assign_promote.png`、`05_leagues_mobile_390.png`）：表格欄名「聯盟管理員」、空值「尚無聯盟管理員」、按鈕「指派聯盟管理員」、對話框「建立聯盟管理員帳號」「從這個聯盟已有的球隊管理員或球員帳號中指派…」「指派為聯盟管理員」全數清晰無裁切；390px 頁面層級 `scrollWidth=390`（表格在卡片內水平捲動）。

#### (d) 語意混淆檢查（「球員」帳號身分 vs 名單球員；「隊長」職稱 vs 「球隊管理員」）
- 「隊長」（名單職稱）與「球隊管理員」（帳號權限）改名後徹底區分，反而在 `TeamRosterPage` 上大幅降低先前的歧義。
- 「球員」同時指帳號身分與名單球員的同頁場景共三處：
  1. `AcceptInvitePage.tsx:114-126`（「你正在以「球員」的身分加入 …，球員：王四。」）：同句重複出現兩次「球員」，但語意仍可分辨（身分 vs 綁定球員名），列細節 1。
  2. `MyTeamPage.tsx:102, 159`：上方卡片標題「球員名單」與下方邀請紀錄「身分：球員」分屬不同區塊，語境清楚不致誤解。
  3. `LeaguesPage.tsx:369`（「從這個聯盟已有的球隊管理員或球員帳號中指派」）：加上「帳號」後完全無歧義。

#### (e) 野球人生頁面與文案一致性
- 已確認 `AuditSection.tsx:35`、`CapabilitiesSection.tsx:57` 已改為 `聯盟管理員 #${...}`；掃描 `frontend/src/life/` 與 `frontend/src/pages/life/`，無殘留舊角色名稱（進階使用者／一般使用者／未冠前綴的管理員／將權限稱為隊長）。

### 細節（非必修，供後續整理參考）
1. **`frontend/src/pages/AcceptInvitePage.tsx:114-126`**：受邀身分為 `user` 且有綁定球員時，畫面顯示「你正在以「球員」的身分加入 …，球員：王四。」，同句「球員」出現兩次；可讀不誤導，後續若想更流暢可考慮後半改「綁定球員：王四」或「對應名單：王四」。
2. **`frontend/src/pages/TeamRosterPage.tsx:293`**：兩顆管理按鈕容器為 `className="flex items-center gap-2"` 未加 `flex-wrap`；實測 768px 搭配 9 字元隊名正常，但若聯盟有超長隊名（>15 字元）在 768px 附近可能略擠，可順手補 `flex-wrap`。
3. **`frontend/src/pages/public/PublicLayout.tsx:66`（既有問題，非 T39 引入）**：文案為「連結可能有誤，或聯盟管理員尚未開放公開檢視。」，實際上 `public_enabled` 由 `super_admin` 於 `backend/app/api/admin_leagues.py:61` 控制，建議日後順手修正為「系統管理員」或中性說法。
4. **`frontend/src/pages/TeamRosterPage.test.tsx`**：部分 `describe`／`it` 測試名稱仍寫「隊長」（斷言已全數更新為「球隊管理員」），不影響使用者介面與測試效力。

### 未驗證事項
- 未重新執行後端全套 pytest（T39 未改動後端程式，已獨立掃描 `backend/app/` 並透過實機 uvicorn 驗證各相關端點；且同目錄有 T37 後端改動由另一位審查者獨立驗證）。

### 執行方式與環境
- **暫存庫**：自建 `statscenter_rv_t39_live_20261220`，走查結束已於 `finally` 刪除並以 `psql` 確認已不存在；未讀取 `backend/.env`，未碰既有資料庫或 `statscenter_t37_*`。
- **本機服務**：uvicorn `127.0.0.1:18839`、Vite `127.0.0.1:15839`，走查結束皆已關閉，`lsof` 確認無殘留行程。
- **回退方法**：T39 全為前端純文字／共用常數整理且無資料或契約變更，回退僅需還原上述 8 個修改檔、4 個測試檔並刪除 `frontend/src/lib/roles.test.ts`。

## T40 — 審查 1

- **結果**：**PASS**
- **發現**：嚴重 0、重要 0、細節 0
- **必修項目**：無

### 審查範圍
僅審 T40（承接 T39 細節的兩處文案修正與對應測試）：
- 修改：`frontend/src/pages/AcceptInvitePage.tsx`（第 123 行）、`frontend/src/pages/public/PublicLayout.tsx`（第 66 行）、`frontend/src/pages/AcceptInvitePage.test.tsx`（新增第 85–89 行測例）、`frontend/src/pages/public/public.test.tsx`（第 240–241 行新增斷言）
- 確認近期修改時間（`find -mmin -20`）：僅上述 4 檔於本次任務被修改，未動到任何其他程式或後端檔案。

### 實跑指令與結果
| 指令 | 結果 |
|---|---|
| `cd frontend && npx tsc --noEmit` | 通過（0 errors，退出碼 0） |
| `cd frontend && npm run lint` | 通過（0 errors；6 個既有 react-refresh warnings，退出碼 0） |
| `cd frontend && npm test` | **47 test files / 459 passed, 0 failed**（含 `AcceptInvitePage.test.tsx` 10 項、`public.test.tsx` 3 項，退出碼 0） |
| `cd frontend && npx vite build` | 通過（2.08s，退出碼 0） |
| Playwright 390px 手機寬度實機畫面驗證（Vite dev `127.0.0.1:15840` + API 模擬四種狀態，4 張截圖逐張目視檢查） | 全數通過，四張皆 `scrollWidth=390, clientWidth=390`，無溢出、無破版 |

### 逐項檢查結論
1. **只改這兩句文字、未動行為或 T37 密碼邏輯**：
   - `AcceptInvitePage.tsx:123` 僅將「`，球員：`」改為「`，綁定球員：`」；T37 的 `INVITE_PASSWORD_HINT`、`NEW_PASSWORD_ERROR_CODES`、`inviteErrorMessage`、表單流程與 9 個既有密碼測例完全未被更動且全數通過。
   - `PublicLayout.tsx:66` 僅將「`連結可能有誤，或聯盟管理員尚未開放公開檢視。`」改為「`連結可能有誤，或系統管理員尚未開放這個聯盟的公開檢視。`」，其餘邏輯與版面未動。
2. **第 (2) 句對象與後端權限相符**：
   - 掃描 `backend/app/` 所有 `public_enabled` 參照，唯一可修改 `leagues.public_enabled` 的端點為 `PATCH /api/v1/admin/leagues/{league_id}`（`backend/app/api/admin_leagues.py:25, 62-77`），權限為 `_require_super_admin = require_role("super_admin")`。文案寫「系統管理員」與後端權限完全一致。
3. **三種邀請情境與公開頁 404 文案通順與 390px 手機排版**（截圖位於 `/var/folders/ms/3lctz_rx1sq1c8fxt99_r9j80000gn/T/rv_t40_shots_cb92ugsy/`）：
   - 球員有綁定（`01_invite_user_bound_390.png`）：「你正在以「球員」的身分加入 晨光社區棒球聯盟 港灣鯨魚隊，綁定球員：王小明。」— 身分與綁定名單明確區分，語氣自然，390px 無破版。
   - 球隊管理員（`02_invite_power_390.png`）：「你正在以「球隊管理員」的身分加入 晨光社區棒球聯盟 晨光海豚社區棒球隊。」— 完整通順，390px 無破版。
   - 球員無綁定（`03_invite_user_unbound_390.png`）：「你正在以「球員」的身分加入 晨光社區棒球聯盟 港灣鯨魚隊。」— 完整通順，390px 無破版。
   - 公開頁未開放（`04_public_closed_390.png`）：「此聯盟未開放公開頁面」搭配「連結可能有誤，或系統管理員尚未開放這個聯盟的公開檢視。」— 390px 單行置中顯示，清晰無溢出。
4. **公開頁其餘文字全面檢查**：
   - 逐檔讀完 `frontend/src/pages/public/` 全部 4 個非測試檔（`PublicLayout.tsx`、`PublicLeaguePage.tsx`、`PublicReportPage.tsx`、`PublicReportsPage.tsx`），除上述第 66 行外無任何其他提及角色／管理員／操作對象的文字，沒有其他說錯對象的句子。

### 未驗證事項
- 無（本次純前端兩處文案與測試，均已靜態檢查、全套 vitest、production build 與 390px 瀏覽器實繪確認）。

### 執行方式與環境
- 本機 Vite dev 伺服器（`127.0.0.1:15840`）已於腳本結束時終止，`lsof` 確認無殘留行程；未使用或修改任何資料庫；未執行 git 寫入操作；僅追加 `handoff/REVIEW.md`。
- **回退方法**：還原 `AcceptInvitePage.tsx:123`、`PublicLayout.tsx:66` 與兩份測試檔對應新增行即可。

## T37 — 審查 3

**結果：PASS。無必修，細節 4 項（都是修改前就存在的行為）。**

第二輪的必修已修好：接受邀請時，「空白＋既有 Email」會走既有帳號分支、需要該帳號的密碼；新帳號分支也不再呼叫 `record_success`。所以即使某種輸入讓查詢和限流器的鍵不一致，也已經沒有能清除失敗計數的路徑。細節 3（孤立代理字元）在所有密碼路徑都不再 500。這次沒有 coder 的完成回報，以下都以工作目錄的實際內容為準。

### (a) 必修複審（本機實測）
- **重做上次的攻擊**：對 `legacy3@rv.invalid` 猜錯 9 次後，用邀請連結送 `" legacy3@rv.invalid"` 加合規密碼 → **401**（走既有帳號分支，密碼不符）；第 10 次猜測 → **429**，失敗計數沒有被清除（上次是可以再猜 9 次）。資料庫沒有多出帶空白的帳號。
- **其他繞法**（目標帳號為既有帳號，都送合規的新密碼）：

| 變體 | 結果 | 說明 |
|---|---|---|
| 前置 Tab、後置換行、全形空白 `　`、NBSP、`\x1c`、`\x85`、` `、` ` | 401 | 去空白後找到既有帳號，走既有帳號分支 |
| 前後空白＋全大寫 | 401 | 同上（`citext`） |
| Kelvin 符號 `K` 取代 `k`（`kk@…`） | 401；建立球員帳號 409 | fallback 用 Postgres `lower` 對照 Python `lower`，找到既有帳號 |
| 前置零寬空格 `​`、前置 BOM `﻿`、`@` 前插入空白 | 200，建立新帳號 | Python `strip()` 不去除這些字元，所以限流器的鍵也和受害者不同；新分支也不再 `record_success`，**無法清除受害者的計數**。只是外觀相似的另一個帳號，修改前就能這樣建立（細節 2） |

- **查詢鍵與限流器的鍵**：兩者都以 Python `str.strip()` 去空白（`normalize_account_email` 和 `rate_limit._normalize_email`），大小寫分別由 `citext` 和 `.lower()` 處理。我找不到能讓兩者在「既有帳號」上不一致、又讓新分支清除計數的輸入。關鍵在於新分支已移除 `record_success`，即使將來出現不一致，也只會建立相似帳號，不能重置計數。

### (b) `services/users.py` 與建立帳號的入口
- **內容**：
  - `normalize_account_email`：`strip()` 後檢查空字串、NUL、無法以 UTF-8 編碼，不合格回 422 `invalid_input`。
  - `find_user_by_email`：先以 `citext` 完全比對；找不到時再以 `lower(btrim(email, ' \t\r\n\v\f　')) = 輸入.lower()` 比對，找出修改前建立、前後帶空白的帳號。
- **使用的入口**：接受邀請、建立隊長帳號、建立球員帳號、建立聯盟管理員、`bootstrap_superadmin`。**登入與 change-password 沒有使用**，維持原樣（以原字串比對）。聯盟管理員的 promote 也仍以原字串查詢，這不是建立帳號的入口，未改。
- **與修改前的差異**：
  - teams／admin_leagues 多了「Email 已存在」的事先檢查，訊息與原本 `IntegrityError` 路徑相同（409 `conflict`）。
  - 前後帶空白的 Email 會以去空白後的值儲存。前端的接受邀請、隊長、球員表單本來就會 `trim()`，登入頁是 `type="email"`（瀏覽器會去掉前後空白），所以**從介面操作不受影響**，只有直接呼叫 API 的情況有差異（細節 4）。
  - 空白 Email 回 422。
- **修改前建立、前後帶空白的帳號**（用 HEAD 版雜湊直接寫入：`" spaced@…"`、`"tabbed@…\t"`、`" nbsp@…"`）：
  - 用原字串登入都是 200，去空白後登入都是 401，與修改前相同，**仍能照常登入**。
  - 用去空白的 Email 接受邀請：`spaced`、`tabbed` 透過 fallback 找到原帳號，以原密碼加入（200）。用原字串再接受一次回 409 `already_member`（已是該聯盟成員）。
  - 用去空白的同名 Email 建立隊長／球員帳號：409，**不會被頂替，也沒有 500**。
  - **NBSP 開頭的舊帳號是例外**：fallback 的 `btrim` 字元集只有 7 個，不含 NBSP，所以可以建立一個 `nbsp@…` 新帳號與它並存（實測 200）。舊帳號仍可登入、不受影響，但兩者共用同一個限流鍵（細節 1）。修改前任何人都能直接輸入 `nbsp@…` 建立同樣的帳號，所以不是 T37 造成的。

### (c) 孤立代理字元（`\ud800`）

| 路徑 | 結果 |
|---|---|
| 登入（密碼） | 401 |
| 修改密碼：目前密碼 | 400 `invalid_current_password` |
| 修改密碼：新密碼 | 422 `password_invalid_char` |
| 接受邀請：既有帳號分支 | 401 |
| 接受邀請：新帳號分支 | 422 `password_invalid_char` |
| 建立球員帳號、建立隊長帳號 | 422 `password_invalid_char` |
| 建立聯盟管理員 | 422（`test_bootstrap_league_admin_rejects_bad_password[abcd\ud800efgh…]`） |
| 接受邀請、建立球員帳號：Email 欄 | 422 `invalid_input` |
| **登入的 Email 欄、接受邀請的姓名欄** | **500**：psycopg 寫入時 `UnicodeEncodeError`。修改前就是如此，登入未改動、姓名從未檢查（細節 3） |

### (d) 舊雜湊交叉驗證
`verify_password` 這次又改了（新增孤立代理字元判斷），所以重跑：13 種密碼 × 新舊雜湊 × 新舊驗證全部成功，錯誤密碼全部失敗；附加 NUL 或 `\ud800` 的變體一律回 `False`。`hash_password` 與 `_bcrypt_secret` 未改。

### (e) 前兩輪項目沒有迴歸
- **6 個入口**：仍都呼叫 `validate_new_password`。
- **不受影響的路徑**：100 bytes 舊密碼帳號登入 200；修改密碼時目前密碼錯＋新密碼不合規 400、新密碼不合規 422、合規 204，之後舊密碼 401、新密碼 200。3 碼舊帳號的登入與接受邀請在 (a) 中仍正常（猜錯前）。
- **change-password 順序**：仍是 `check_blocked` → 驗證目前密碼 → `validate_new_password` → `password_unchanged`。
- **接受邀請頁**：仍是單一表單，沒有分頁，也沒有送出前的密碼檢查；說明文字不變。前端這一輪沒有 T37 改動。

### (f) 測試與檢查
- **新測試在修改前會失敗**：在 scratch 複本把本輪修正改回去（拿掉孤立代理字元判斷、`normalize_account_email` 不去空白、`find_user_by_email` 只做完全比對、新分支加回 `record_success`）後，相關 17 項中 **11 項失敗**，包括：5 個入口的 `\ud800` 案例、驗證路徑不 500 兩項、`…success_does_not_clear_failures`、`test_whitespace_padded_existing_email_uses_existing_branch_and_cannot_reset_rate_limit`、`test_account_creation_endpoints_strip_email_whitespace`、`test_legacy_padded_email_account_still_logs_in_and_cannot_be_shadowed`。其餘 6 項是合規密碼的正常案例。
- **未弱化**：上一輪的 `…rate_limited_without_locking_normal_typos` 改名為 `…success_does_not_clear_failures`，並把斷言反過來，這符合 Kris 指定的新行為。`test_admin_leagues.py` 仍只有第一輪那一行密碼調整；其他既有測試未變。
- **結果**：

| 項目 | 結果 |
|---|---|
| 後端 `ruff check` | 通過 |
| 後端全套 | **903 passed** |
| 前端 `tsc -b` | 通過 |
| 前端 `vitest` | 47 檔、459 項全過 |
| 前端 `npm run build` | 成功 |

### 細節（不阻擋，都是修改前就存在）
1. **以 NBSP 等 Unicode 空白開頭的舊帳號，仍可被建立去空白的「雙胞胎」帳號**：`find_user_by_email` 的 `btrim` 字元集（7 個）比 Python `strip()`（29 個）窄。雙胞胎帳號與舊帳號共用同一個限流鍵，雙胞胎持有人每次成功登入都會清掉舊帳號的失敗計數。這需要正式環境真的有這種 Email 的帳號（極不可能），而且修改前任何人都能直接建立雙胞胎。若要補，可把 fallback 改為與 Python 相同的空白集合（例如 `regexp_replace`），或部署前先查正式資料有沒有前後帶空白的 Email。
2. **外觀相似的 Email 可以建立獨立帳號**：零寬字元、BOM、Email 中間的空白等。限流鍵不同，不影響其他帳號的鎖定；系統本來就沒有 Email 格式檢查。
3. **登入的 Email 欄、接受邀請的姓名欄含孤立代理字元會 500**。
4. **直接呼叫 API 時，前後帶空白的 Email 會以去空白的值儲存，但登入端點不去空白**：所以用帶空白的 Email 登入會 401。介面不會送出帶空白的 Email，因此實際不受影響；依指示登入端點維持現況。

### 執行方式與環境
- **暫存庫**：本輪由 `scratchpad/t37/withdb.sh` 建立 3 個 `statscenter_rv_t37_` 開頭的資料庫（實機、全套、「修改前會失敗」各一），建立前確認不存在，結束都已刪除；不讀 `backend/.env`。
- **既有帳號**：以 HEAD 版 `security.py` 產生雜湊直接寫入暫存庫，包括 3 個前後帶空白 Email 的帳號。
- **本機服務**：uvicorn 18934、Vite 15934，已關閉，沒有殘留行程或在聽的連接埠。
- **其他限制**：未碰既有資料庫與其他審查的資料庫；沒有 git 寫入（只用 `git diff`／`git show`／`git status`）；handoff 沒有新的 `__pycache__`；scratch 複本已刪除。
- **golden 圖片**：`fixtures/golden/01_standard_7inning_game/scoreboard.png`、`06_walkoff_game/scoreboard.png` 仍為已修改（後端全套中的 `test_golden_dataset.py` 會重寫；coder 卡在還原這兩個檔案的權限確認），只記錄、不還原。`11_excel_import_edge_cases/expected.json` 屬 T35。

## T38 — 審查 1

- **結果**：**FAIL**
- **發現**：嚴重 1、重要 1、細節 4
- **必修項目**：2 項（詳見下方「必修項目」）

### 給 Kris 的白話摘要
這次改動的整體設計方向是對的：在 `users` 加一個 `token_version` 欄位、每次改密碼加 1，並在每個登入驗證請求順手比對 JWT 裡的 `tv`，實測在兩個不同裝置上操作時，A 改密碼後 B 的下一個操作就會立刻被踢回登入頁，A 自己和同一瀏覽器的其他分頁都不會被登出；migration 從正式站目前的 0017 升到 0023 再降回 0022 也都乾淨安全，舊程式配新資料庫完全正常。
**但這次審查抓出 2 個必須先修再上線的問題**：
1. **並發安全漏洞（嚴重）**：登入、換發 token、切換聯盟、接受邀請這四個地方，都是在「資料庫交易提交、鎖放開之後」才去讀 `user.token_version`；SQLAlchemy 預設會在提交後把物件清空重查，實測證明如果這瞬間剛好有人改密碼，原本用舊密碼登入或已被撤銷的裝置反而會讀到「改密碼後的新版本號」，拿到一張改密碼後還能用 15 分鐘的合法 token。修法很單純：把版本號在 `db.commit()` 之前先存成區域變數即可。
2. **上線文件缺關鍵防呆（重要）**：`handoff/t38/ROLLOUT.md` 沒有明確警告「**一定要先在本機跑完 migration 確認成功，才可以 `git push` 觸發 Render 自動部署**」（如果先推程式，Render 自動上線的新後端撞上還沒加欄位的資料庫，全站登入會立刻 500）；此外文件第 57 行把「新前端配舊後端」寫成舊後端會回 204，但正式站現在的版本連改密碼 API 都還沒有，實際會回 404，需要照實更正並補上 Supabase 連線字串與 venv 指令提醒。

---

### 必修項目

#### 必修 1（嚴重）：`db.commit()` 釋放 `FOR SHARE` 並觸發 `expire_on_commit` 後才讀取 `token_version`，四處簽發點在並發改密碼時會簽出新版 `tv`
- **位置**：
  - `backend/app/api/auth.py:132-138`（`login`：`db.commit()` 在第 132 行，第 137 行才讀 `user.token_version`，第 140 行才讀 `user.role`）
  - `backend/app/api/auth.py:213-219`（`refresh`：`db.commit()` 在第 213 行，第 217 行才讀 `record.league_id` 與 `user.token_version`）
  - `backend/app/api/auth.py:267-273`（`switch_league`：`db.commit()` 在第 267 行，第 271 行才讀 `user.token_version`）
  - `backend/app/api/invitations.py:253-261`（`accept_invitation`：`db.commit()` 在第 253 行，第 260 行才讀 `account.token_version`）
- **原因**：`backend/app/db/session.py:18` 的 `SessionLocal` 採用預設 `expire_on_commit=True`。上述四個端點雖已對 `users` 列加 `FOR SHARE` 鎖，但 `db.commit()` 會**立即釋放 `FOR SHARE` 列鎖並將 `user`／`account`／`record` 標為過期**。下一行存取 `user.token_version`（或 `account.token_version`）時，SQLAlchemy 會啟動一條**新的無鎖交易重新 `SELECT users`**。若另一台裝置的 `change_password` 剛好在這短短幾微秒內取得 `FOR UPDATE` 並提交（改密碼、撤銷該裝置的 refresh token、將 `token_version` 由 0 升至 1），這四個端點重新 `SELECT` 讀到的就是 **`token_version = 1`**，直接簽發一張**改密碼後仍有效的 15 分鐘 `tv=1` access token** 給舊密碼登入者或已撤銷工作階段的裝置！（對照 `auth.py:335` 的 `change_password` 自己有先寫 `new_version = user.token_version` 再 `db.commit()`，其餘四處漏做。）此外，即使沒有並發，這也會導致每次登入／refresh／切換聯盟／接受邀請在 commit 後多送 1–2 條無謂的 `SELECT` 查詢。
- **獨立實測重現（100% 觸發，EXP 1）**：在 `set_refresh_cookie`（剛好位於 `db.commit()` 與 `create_access_token` 之間）觸發另一台裝置 `change_password`，四處全數漏發 `tv=1` 且改密碼後呼叫 `/api/v1/me` 回 `200`（同時其 refresh token 已被撤銷回 `401`）：
  ```
  RACE[refresh]:           action_status=200 change_status=200 change_tv=1 leaked_tv=1 me_after_change=200 refresh_after_change=401
  RACE[login]:             action_status=200 change_status=200 change_tv=1 leaked_tv=1 me_after_change=200 refresh_after_change=401
  RACE[switch_league]:     action_status=200 change_status=200 change_tv=1 leaked_tv=1 me_after_change=200 refresh_after_change=401
  RACE[accept_invitation]: action_status=200 change_status=200 change_tv=1 leaked_tv=1 me_after_change=200 refresh_after_change=401
  ```
- **修正要求**：
  1. 在四處的 `db.commit()` **之前**，把要簽進 JWT（與回傳回應）的欄位全部取出成區域變數（例如 `token_version = user.token_version`、`user_id = user.id`、`is_super_admin = user.role == "super_admin"`、`target_league_id = record.league_id`、`account_version = account.token_version`），確保 `create_access_token` 簽發的一定是在持有 `FOR SHARE` 鎖當時的 `token_version`（若 `change_password` 在 commit 後立刻執行，對方拿到的是舊版 `tv=0`、下一個請求立刻 401，且不會多送額外 `SELECT`）。
  2. 在 `backend/tests/test_token_version.py` 補上至少涵蓋 `refresh` 與 `login` 在 `db.commit()` 之後、`create_access_token` 之前插入 `change_password` 的回歸測試，確認簽出的 `tv` 為舊版且立刻被 `/api/v1/me` 拒絕（401）。

#### 必修 2（重要）：`handoff/t38/ROLLOUT.md` 缺少「先 migrate 完才能 `git push` 觸發自動部署」的明確警告，且「新前端配舊後端」行為與正式站實際版本（`ab53fb5`）不符
- **位置**：`handoff/t38/ROLLOUT.md:33-58`
- **問題**：
  1. **Render／Vercel 自動部署順序陷阱**：步驟 2–4 在本機跑 `alembic upgrade head`，步驟 6–7 寫「部署後端（Render）」「部署前端（Vercel）」，但未明確警告「**Render／Vercel 會在 `git push` 到 `main` 時自動開始部署；務必在本機跑完步驟 1–5 並確認正式資料庫已是 `20261220_0023` 後，才能 `git push`**」。若 Kris 先 push 再跑 migration，新後端會搶先上線並撞上缺欄位的資料庫，導致全站所有登入與認證請求立即 500（本機實測 `ProgrammingError: column users.token_version does not exist`）。
  2. **第 57 行「新前端配舊後端」與正式站現況矛盾**：第 28 行明載正式站是 `ab53fb5`（T31，尚無 T36 的 `/auth/change-password` 端點），但第 57 行稱「新前端配舊後端：舊後端回 204 時，新前端只是不更新 token，仍然顯示『密碼已更新』」。實際上若 Vercel 比 Render 早 1–2 分鐘上線，舊後端（`ab53fb5`）沒有 `/auth/change-password`，會回 **404**，前端顯示「修改密碼失敗，請稍後再試。」（204 只適用已含 T36 但未含 T38 的舊後端）。應照實更正並建議等後端部署完成（或提示過渡 1–2 分鐘內點修改密碼會短暫失敗）。
  3. **步驟 2–3 指令可執行性細節（一併補齊）**：步驟 2–4 僅寫 `alembic current`／`alembic upgrade head`，建議註明須先啟動 venv 或使用 `.venv/bin/alembic`；註明 `DATABASE_URL` 需以 `postgresql+psycopg://` 開頭並使用 Supabase Direct／Session 連線（避免 Transaction Pooler port 6543 執行 DDL）；並備註若密碼含 `%` 字元，因 `backend/app/migrations/env.py:18` 使用 `config.set_main_option`，須先寫成 `%%` 或 URL 編碼後再轉義。

---

### 審查範圍與實跑指令結果

#### 審查範圍
- 後端新增：`backend/app/migrations/versions/20261220_0023_users_token_version.py`、`backend/tests/test_token_version.py`
- 後端修改：`backend/app/models/tenancy.py`、`backend/app/core/security.py`、`backend/app/api/deps.py`、`backend/app/api/auth.py`、`backend/app/api/invitations.py`、`backend/app/db/seed.py`、`backend/tests/test_migrations.py`、`backend/tests/test_life_settlement.py`、`backend/tests/test_change_password.py`、`backend/tests/test_password_policy.py`、`backend/tests/conftest.py`、`backend/tests/life_helpers.py`、`backend/tests/test_memberships_auth.py`、`backend/tests/test_life_admin.py`、`backend/tests/test_games_list_scores.py`
- 前端修改：`frontend/src/api/client.ts`、`frontend/src/pages/ChangePasswordPage.test.tsx`
- 文件新增：`handoff/t38/ROLLOUT.md`

#### 實跑指令與結果
| 指令／實驗 | 結果 |
|---|---|
| `cd backend && .venv/bin/ruff check app tests` | 通過（0 errors） |
| 後端全套 `pytest -q`（專用暫存庫 `statscenter_rv_t38_pytest_20261220`，`STORAGE_BACKEND=local`，跑完已刪除） | **923 passed, 0 failed**（1 warning，348.88s） |
| `cd frontend && npx tsc --noEmit` | 通過（0 errors） |
| `cd frontend && npm run lint` | 通過（0 errors，6 既有 warnings） |
| `cd frontend && npm test` | **47 test files / 461 passed, 0 failed** |
| `cd frontend && npx vite build` | 通過（2.09s） |
| 獨立後端實驗 `verify_t38_backend_exps.py`（暫存庫 `statscenter_rv_t38_exp/mig/0022_20261220`，結束全數刪除） | EXP 1 抓出 4 處 `expire_on_commit` 並發漏洞（必修 1）；EXP 2–6 全數驗證通過 |
| 實機瀏覽器 E2E `verify_t38_live_e2e.py`（uvicorn `18838` + Vite `15838`，暫存庫 `statscenter_rv_t38_live_20261220` 已刪，4 張截圖目視檢查） | 裝置 A/B 實機與同瀏覽器雙分頁（A1/A2）行為全數符合預期 |

---

### 逐項審查細節（對應審查項目 a–h）

#### (a) 正確性與安全
- **全站路由與 JWT 解碼盤點**：以程式遞迴掃描 `app.routes` 全部 **112 條 `APIRoute`**（0 WebSocket）。其中 **100 條**（包含所有下載、匯出、報表圖片 `/games/{id}/report/image`、媒體、野球人生全部端點）皆經由 `get_current_user`（`backend/app/api/deps.py:51` 比對 `token_version_of(payload) != user.token_version`）；其餘 **12 條** 皆為合理免 Bearer 驗證端點（`/health`、`/auth/login`、`/auth/logout`、`/auth/refresh`、邀請預覽與接受、6 條 `/public/leagues/{slug}/*`）；`/media` 為本地靜態檔掛載。全庫只有 `security.py:decode_token` 一處解 JWT，無任何可選登入相依或繞過路徑。
- **簽發點盤點**：`create_access_token` 將 `token_version: int` 設為無預設值的必填關鍵字參數；全庫 6 處簽發點（`auth.py` 4 處、`invitations.py` 1 處、`seed.py` 1 處）皆已傳入（但其中 4 處在 `db.commit()` 之後才讀，見必修 1）。
- **Claim `tv` 型別與邊界（EXP 2）**：`token_version_of`（`security.py:104-107`）正確以 `isinstance(value, int) and not isinstance(value, bool)` 過濾；實測 `"0"`、`None`、`True`、`False`、`0.0`、`1.0`、`-1`、`-99`、`10**30`、`[0]`、`{"v": 0}`、版本超前 `5` 全數回 `401 invalid_token`，缺 `tv` 在版本 0 時回 `200`、升版後回 `401`。
- **實機雙瀏覽器操作**：於真實 uvicorn + Vite 上以兩個隔離 context 模擬裝置 A、B（截圖位於 `/var/folders/ms/3lctz_rx1sq1c8fxt99_r9j80000gn/T/rv_t38_shots_icx3ua9a/01–03`）：A 改密碼後取得新 token、切頁並重新整理均維持登入；B 下一操作 `/teams` 與 `/me` 立即 `401`，接著 `/auth/refresh` 也 `401`，`sc_access_token` 被清空並自動導向 `/login`。

#### (b) 鎖與並行
- **取鎖順序與死結分析**：所有會同時碰 `users` 與 `refresh_tokens` 的流程（`change_password`、`login`、`refresh`、`switch_league`、`accept_invitation`）皆嚴格先鎖 `users`（`FOR UPDATE` 或 `FOR SHARE`）再讀寫 `refresh_tokens`；`refresh` 的 `_lock_token_owner` 僅以無鎖 `SELECT user_id` 查擁有者後即先鎖 `users` 再呼叫 `rotate()`；`logout` 只更新 `refresh_tokens.revoked_at` 不修改 FK `user_id` 也不鎖 `users`。不同流程之間無反向鎖循環，無死結路徑。
- **同帳號高並行 `FOR SHARE` 與 `DbGateMiddleware`（EXP 3）**：PostgreSQL `FOR SHARE` 與 `FOR SHARE` 相容。實測同一帳號單次登入 `0.194s`，**8 筆並行登入僅 `0.237s`（全部 200）**、**15 筆並行 refresh 僅 `0.046s`（全部 200）**，完全不會互相阻塞。僅在該帳號**正在執行改密碼**（持 `FOR UPDATE` 約 200–400ms，見細節 4）的瞬間，同帳號的登入／refresh 會短暫排隊等待並暫占 `DbGateMiddleware` 名額，屬短暫有界等待、不影響其他帳號。
- **補測移除 `login` 的 `FOR SHARE`（EXP 4）**：將 `backend/app` 複製到 `mktemp -d` 移除 `auth.py:112` 的 `.with_for_update(read=True)` 後重跑並發情境：當 `change_password` 已撤銷既有 refresh token 並持 `FOR UPDATE` 尚未 commit 時，舊密碼登入在 `READ COMMITTED` 下讀到舊密碼雜湊通過驗證、插入全新的未撤銷 refresh token 並回 `200`，改密碼後攻擊者的 refresh 仍回 `200`（`live_tokens=3`）。確認 `login` 的 `FOR SHARE` 為必要防線。
- **但因 `expire_on_commit`（必修 1）**：四處 `FOR SHARE` 保護在 `db.commit()` 後功虧一簣，必須補上 commit 前先讀變數。

#### (c) Migration（EXP 5）
- 在專用暫存庫從 `20261208_0017` 建立既有用戶後實測：
  - `upgrade head`（0017 → 0023）：`users.token_version` 為 `integer NOT NULL DEFAULT 0`；既有用戶值為 `0`；查詢 `pg_attribute` 得 `atthasmissing=True, attmissingval='{0}'`，確認在 PostgreSQL 15 走的是 PG11+ **純中繼資料即時加欄（不重寫資料表）**，僅需極短的 `ACCESS EXCLUSIVE` 鎖更新系統目錄，大表也不會長時間鎖表。
  - `downgrade 20261219_0022`：`token_version` 欄位移除、原用戶資料完整保留。
  - 再次 `upgrade head`：欄位加回且原用戶皆為 `0`。

#### (d) 上線文件 `handoff/t38/ROLLOUT.md`（EXP 6）
- **實測相容性**：以 `git archive` 解出 `ab53fb5` 與 `HEAD`（`163a7b7`）到 `mktemp -d` 連上已套 `0023` 的資料庫實測，兩版舊程式的登入、`/me`、refresh、建立邀請、接受邀請建立新帳號（INSERT `users`）、ORM 更新 `users` 全數成功，新資料列 `token_version` 均為 `0`；新程式連上 `0022`（無欄位）資料庫時 `/health` 為 `200`、`/auth/login` 直接 `500`（`UndefinedColumn`）。與文件實測表格相符。
- **0018–0022 影響核對**：逐檔檢查 `20261219_0018` 至 `20261219_0022`，全數僅新建 `life_*` 表並啟用 RLS、未修改任何既有核心資料表；`LIFE_ENABLED` 預設 `false`，套用後為空表不影響核心功能。
- **缺漏與偏差**：見 **必修 2**（缺少「不可先 `git push` 觸發 Render 自動部署」警告，以及第 57 行「舊後端回 204」與正式站 `ab53fb5` 實況不符）。

#### (e) `test_life_settlement.py` 與其他既有測試修改
- `test_life_settlement.py:903-940, 1032, 1042`：該測試原本將 DB 降版至 `0018` 以模擬 BL10 六張結算表不存在時核心定稿與重開仍正常。由於 `0023` 位在 `0018` 之後，降版會連帶移除 `users.token_version` 導致核心登入失敗；測試在降版後補回 `token_version`、升回 head 前再透過 `_drop_token_version_added_above` 移回，完整保留原本要測的 O01 情境，斷言一字未減。
- 其餘既有測試（`test_change_password.py`、`test_password_policy.py`、`conftest.py`、`life_helpers.py`、`test_memberships_auth.py`、`test_life_admin.py`、`test_games_list_scores.py`）僅配合 `change-password` 由 `204` 改 `200` 與補必填參數 `token_version`，無任何弱化。

#### (f) 前端行為與多分頁
- `frontend/src/api/client.ts:340-349`：`changePassword` 收到 `200` 且含 `access_token` 時立刻呼叫 `setToken()` 寫入 `localStorage["sc_access_token"]`；若收到 `204`（`undefined`）則保留原 token，與 T32 的 `fetchWithAuth`／單次並行 refresh／`TemporaryAuthError` 完全相容。
- **同瀏覽器多分頁實測（截圖 `04_same_browser_tab_a2_ok.png`）**：分頁 A1 改密碼後寫入共享的 `localStorage`，分頁 A2 下一次操作直接讀取新版 token（全部核心 API 回 `200`，連一次 `401` 都沒有）；即便 A2 剛好有一筆 in-flight 請求送出舊版 token 拿到 `401`，也會觸發 `refreshAccessToken()` 用保留中的 `sc_refresh` cookie 換回新版 token 而不被登出。

#### (g) T36、T37 既有行為回歸檢查
- 比對 `security.py`、`auth.py`、`invitations.py` 與 `ChangePasswordPage.tsx`：密碼 8 碼與 72 位元組規則、錯誤目前密碼 400 與先驗密碼再檢 `password_unchanged` 的限流順序、Email 去空白正規化、接受邀請單一表單皆未被改動，`test_change_password.py`、`test_password_policy.py`、`AcceptInvitePage.test.tsx`、`ChangePasswordPage.test.tsx` 全數通過。

---

### 細節（非必修）
1. **`backend/tests/test_life_settlement.py:903-940`**：現行「降版至 0018 後手動加回 `token_version`、升版前再刪」可行且未弱化測試，但之後每新增一個核心 migration 都會再撞到同問題；未來若有機會整理，可改為在 head 上只 drop 六張 `life_*` 結算表做 O01 測試（或拆 migration 分支）。
2. **`backend/app/migrations/versions/20261220_0023_users_token_version.py`**：`users.token_version` 未加 `CHECK (token_version >= 0)`；雖然程式僅從 0 遞增，不會變成 `-1`，但因 `token_version_of` 以 `-1` 當錯誤 sentinel，補上非負約束會更嚴謹（或改回傳 `None` 當 sentinel）。
3. **`handoff/t38/ROLLOUT.md:64`（回退方案 A）**：寫「若再部署新程式，改過密碼帳號的無 `tv` 舊 token 會被拒絕、需要重新登入一次」——實際上只要其 `sc_refresh` cookie 仍有效，前端收到 401 會自動 refresh 換發新版 `tv` 的 access token，不一定要重新登入；原文屬偏保守描述，無害。
4. **`backend/app/api/auth.py:309-326`**：`change_password` 在持有該列 `FOR UPDATE` 期間執行兩次 bcrypt（`verify_password` + `hash_password`），單一帳號改密碼期間會使同帳號並發登入／refresh 等約 200–400ms，已在 `ROLLOUT.md:74` 如實說明。

### 未驗證事項
- 未連線正式環境或 Supabase（遵守硬性限制；已以 `git archive` 抽離 `ab53fb5` 與 `HEAD` 在本機 Postgres 實測模擬）。
- 執行後端全套 pytest 時，`test_golden_dataset.py` 依既有行為重寫了 `fixtures/golden/01_standard_7inning_game/scoreboard.png` 與 `fixtures/golden/06_walkoff_game/scoreboard.png`（依硬性限制未執行任何 git 還原，僅此註明）。

### 執行方式與環境
- 全部 5 個暫存資料庫（`statscenter_rv_t38_pytest_20261220`、`exp`、`mig`、`0022`、`live`）建前均確認不存在，結束後皆已刪除並以 `psql` 確認只剩原有 4 座資料庫；未讀 `backend/.env`，未碰既有資料庫。
- 本機服務（uvicorn `18838`、Vite `15838`）已終止，`lsof` 確認無殘留行程；未執行任何 git 寫入操作；未於 `handoff/` 新增 `__pycache__`。
- 截圖輸出：`/var/folders/ms/3lctz_rx1sq1c8fxt99_r9j80000gn/T/rv_t38_shots_icx3ua9a/`（`01`–`04`）。

## T38 — 審查 2

- **結果**：**PASS**
- **發現**：嚴重 0、重要 0、細節 3
- **必修項目**：無

### 給 Kris 的白話摘要
上次審查列出的 2 個必修項目都已經修好並實測驗證完成，這次可以放行：
1. **並發漏洞已完全補上**：登入、換發 token、切換聯盟、接受邀請、以及改密碼本身，現在全部改成在資料庫交易提交（放鎖）**之前**就把 access token 和整個回應組好；重跑上次 4 組並發攻擊實驗，全數不再漏出新版本 token，改密碼後舊裝置的下一個請求立即被拒絕（401）。
2. **上線手冊已可直接照做**：`handoff/t38/ROLLOUT.md` 開頭已放醒目警告「先跑完本機 migration 才可 `git push`」、正式站版本已更正為 `163a7b7`（也照實說明新前端早 1–2 分鐘上線時修改密碼會短暫 404）。手冊裡那段自動把特殊字元密碼轉成 `%%` 並避開歷史紀錄的指令，我已在本機另開需要密碼驗證的真實 Postgres，用含 `%`、`#`、`@` 和空白的密碼在互動終端機從頭跑到尾實測通過：密碼不印在螢幕、不進 shell 歷史、不寫檔，整套 `current` → `upgrade head` → `downgrade 0022` → `upgrade head` 與全部 SQL 確認指令都一次成功。

---

### 審查範圍（本輪修改）
- `backend/app/api/auth.py`（`login`、`refresh`、`switch_league`、`change_password` 改在 `db.commit()` 前組好回應與 token）
- `backend/app/api/invitations.py`（`accept_invitation` 改在 `db.commit()` 前組好回應與 token）
- `backend/app/core/security.py`（`token_version_of` 格式錯誤時改回傳 `None`）
- `backend/tests/test_token_version.py`（新增 4 個 commit 後插入改密碼的回歸測試）
- `handoff/t38/ROLLOUT.md`（完整重寫上線與回退手冊）
- 確認未改動前端檔案、migration 0023 或其他既有業務邏輯。

### 實跑指令與結果
| 指令／實驗 | 結果 |
|---|---|
| `cd backend && .venv/bin/ruff check app tests` | 通過（0 errors） |
| 後端全套 `pytest -q`（暫存庫 `statscenter_rv_t38_r2_pytest_20261220`，跑完已刪） | **928 passed, 0 failed**（1 warning，353.58s） |
| `cd frontend && npx tsc --noEmit` | 通過（0 errors） |
| `cd frontend && npm run lint` | 通過（0 errors；8 既有 warnings） |
| `cd frontend && npm test` | **47 test files / 461 passed, 0 failed** |
| `cd frontend && npx vite build` | 通過（2.17s） |
| 獨立後端實驗 `verify_t38_r2.py`（EXP 1–4，暫存庫 `statscenter_rv_t38_r2_exp_20261220` 已刪） | EXP 1 四處全數修好（`issued_tv=0, me_after=401, refresh_after=401`）；EXP 2–4 全數通過 |
| `ROLLOUT.md` 實戰演練 `verify_t38_r2_pty.py`（自建 `scram-sha-256` 暫存 Postgres `127.0.0.1:15439` + 互動 `zsh` PTY + 密碼 `Rv%Test#1@ 2`，結束已停機並刪除自有暫存目錄） | 步驟 1–5、回退 B 與步驟 8 SQL 全數通過；密碼與 URI 零螢幕回顯、零 `HISTFILE` 洩漏、零寫檔 |

---

### 逐項複審結果

#### (a) 必修 1 複查、ORM 盤點與 `token_version_of`
1. **重跑 EXP 1（四處 commit 後插入改密碼）**：
   ```
   RACE[refresh]:           action=200 change={'status': 200, 'tv': 1} issued_tv=0 me_after=401 refresh_after=401
   RACE[login]:             action=200 change={'status': 200, 'tv': 1} issued_tv=0 me_after=401 refresh_after=401
   RACE[switch_league]:     action=200 change={'status': 200, 'tv': 1} issued_tv=0 me_after=401 refresh_after=401
   RACE[accept_invitation]: action=200 change={'status': 200, 'tv': 1} issued_tv=0 me_after=401 refresh_after=401
   ```
   四處均簽發鎖內讀到的舊版 `tv=0`，改密碼後下一個 `/api/v1/me` 與 `/auth/refresh` 全部立即 401。新增於 `test_token_version.py:509-551` 的 4 個回歸測試確實直擊此視窗。
2. **盤點 `auth.py`、`invitations.py` 與其他回應使用者資料端點**：
   - `auth.py` 的 `login`（135–144）、`refresh`（216–223）、`switch_league`（271–280）、`change_password`（340–347）與 `invitations.py` 的 `accept_invitation`（256–264）：`db.commit()` 之後完全不再讀取任何 ORM 屬性，只用純字串 `issued.raw_token` 設定 cookie 並回傳已建好的 `body`。
   - 其餘會 `db.commit()` 後回傳物件的端點（`invitations.py` 建立邀請、`admin_leagues.py` 指派／升格管理員、`teams.py` 建立隊長／球員帳號）均不簽發 access token，沒有憑證版本不一致問題。
3. **「commit 之前建好 token」無新風險**：
   - `db.commit()` 失敗時：`body` 留在區域變數不會送出、`set_refresh_cookie` 不會執行、請求以例外結束，token 不會外洩。
   - cookie 與 access token 一致性：兩者同屬同一交易與同一鎖定快照，且 `set_refresh_cookie` 在 `db.commit()` 成功後才寫入回應標頭。
   - 到期時間：簽發與 commit 相隔僅數毫秒，對 900 秒（15 分鐘）TTL 無影響。
4. **`token_version_of` 改回傳 `None`（`security.py:104-108`）**：
   - 缺 `tv` 回 `0`（版本 0 通過、升版後 401）；12 種畸形／超前值（`"0"`、`None`、`True`、`False`、`0.0`、`1.0`、`-1`、`-99`、`10**30`、`5`、`[0]`、`{"v": 0}`）全回 `401 invalid_token`，且 `None != user.token_version` 永不與任何非空整數碰撞。
5. **重跑 EXP 2–4**：EXP 2（12 畸形＋缺 `tv`）全過；EXP 3（單筆 login `0.189s`、8 筆並行 login `0.233s`、15 筆並行 refresh `0.044s`）確認 `FOR SHARE` 不互相阻塞；EXP 4（移除 `login` 的 `FOR SHARE` 後舊密碼登入回 200 且改後 refresh 仍 200）再次確認鎖的必要性。

#### (b) 必修 2 複查：`handoff/t38/ROLLOUT.md` 逐節檢核與實作演練
- **順序與防呆**：開頭警告明確要求步驟 1–6 完成前絕不可 `git push`；步驟 1（現況）→ 2（`backup_20261220` 備份）→ 3（確認 `.venv/bin/alembic` 與 `0023`）→ 4（安全輸入 `DATABASE_URL` 與 `current` 確認）→ 5（`upgrade head` 與三道 SQL 確認）→ 6（`unset DATABASE_URL`、關終端機、測舊程式登入）→ 7（commit + `git push origin main`）→ 8（雙瀏覽器驗證＋確認 `LIFE_ENABLED` 關閉＋清備份），順序嚴謹無事故風險。
- **先 push 的兩種補救與「不用 Render Shell」**：
  - 補救 1（立刻本機跑 migration，新後端馬上恢復免重部署）與補救 2（Render Rollback 到 `163a7b7`）皆技術正確可行。
  - 「不要用 Render Shell」的結論完全正確；理由細節微調見細節 1。
- **互動 `export DATABASE_URL` 指令實測（含 `%`、`#`、`@`、空白）**：
  - 於另起之 `scram-sha-256` 密碼驗證 Postgres（實測錯密碼會被 `FATAL: password authentication failed` 擋下）搭配密碼 `Rv%Test#1@ 2`，在互動 `zsh` PTY 中原字執行 `ROLLOUT.md:108-116` 指令，再依序執行 `.venv/bin/alembic current`（`20261208_0017`）→ `upgrade head`（`20261220_0023 (head)`）→ `downgrade 20261219_0022` → `upgrade head` → `unset DATABASE_URL` 全數成功。
  - 檢查完整 PTY 輸出與 `zsh` `HISTFILE` 二進位內容：密碼與連線字串**未印出螢幕、未進歷史紀錄、未寫入任何檔案**。
  - 步驟 1、2、5、8 的所有 SQL 均在本機 0017→0023 環境原字執行通過且輸出與文件預期完全一致。
- **0018–0022 影響、正式站版本與 commit 說明**：
  - 正式站現況已更正為 `163a7b7`（T32），並如實說明新前端先上線時點「修改密碼」會短暫得 404。
  - 0018–0022 為野球人生空表、`LIFE_ENABLED` 預設 `false`、`/api/v1/life` 維持 404，寫得很清楚。
  - 步驟 7 有提到 commit 後 `git push origin main`（未逐一列舉本次合併發版的檔案清單，見細節 2）。
- **回退步驟（A 與 B）**：皆先退程式再決定是否 downgrade，方案 A 第 223 行亦已更正為自動 refresh 換發新 token，步驟安全無誤。
- **Supabase 連線方式說明與本機無法驗證項目**：
  - 說明 Session pooler（5432，`postgres.<專案代號>`）與 Direct connection（預設 IPv6）適用 DDL、不可用 Transaction pooler（6543），以及 Free 方案無自動備份與會自動暫停，均符合 Supabase 已知架構。
  - **無法在本機驗證的項目**：未實際連線 Supabase／Render／Vercel，故後台實際按鈕與頁籤名稱（如 Supabase `Connect`／`Restore`、Render `Events`/`Deploys`、`statscenter-api` 服務名稱與網址 `https://statscenter-api.onrender.com/api/v1/health`、Vercel `Deployments`/`Promote`）、實際自動部署耗時與正式環境 `LIFE_ENABLED` 值，需由 Kris 操作時依實際畫面對照確認。

#### (c) 無迴歸
- 後端 `ruff` 0 errors、全套 pytest **928 passed, 0 failed**；前端 `tsc`、`eslint` 0 errors、`vitest` **461 passed, 0 failed**、`vite build` 成功。

#### (d) 系統暫存區註記
- sc-coder 先前測試密碼驗證所建之已停止暫時 Postgres 資料目錄留在系統暫存區，本輪審查遵守限制未觸碰亦未刪除；本輪審查自行啟動的暫存 Postgres（port `15439`）已於腳本結束時停機並自行清除，無殘留行程或資料庫。

---

### 細節（非必修）
1. **`handoff/t38/ROLLOUT.md:15`（不要用 Render Shell 的理由補充）**：若「先 push 了」且 Render 尚未換版完成，Render 上確為 `163a7b7` 沒有 0023；若新程式已部署完畢（網站已開始 500），Render 容器裡其實已有 0023，但仍不該用 Render Shell（Free 方案可能無 Shell，且 Render 的 `DATABASE_URL` 多為 Transaction pooler 6543 且為單 `%` URL 編碼、直接跑 alembic 會報 `invalid interpolation syntax`）。結論「一律在本機跑」無誤。
2. **`handoff/t38/ROLLOUT.md:178`（步驟 7 commit 清單）**：寫「把程式 commit 後 `git push origin main`」，但未提示工作目錄尚有未追蹤的 `handoff/`、`docs/`、`mockups/`、`範例圖/` 與測試產生的 golden PNG；發版前建議搭配 `git status` 確認僅提交正式程式碼。
3. **`handoff/t38/ROLLOUT.md:151-153`（步驟 5 第二句 SQL）**：`WHERE table_name = 'users' AND column_name = 'token_version'` 雖在 `backup_20261220.users` 與 Supabase `auth.users` 共存時仍只會命中 `public.users`（因另兩表無此欄），加上 `AND table_schema = 'public'` 會更明確。

### 執行方式與環境
- 暫存資料庫 `statscenter_rv_t38_r2_pytest_20261220` 與 `statscenter_rv_t38_r2_exp_20261220` 建前皆確認不存在，結束均已刪除，`psql` 確認只剩原有 4 座資料庫；未讀 `backend/.env`，未連正式環境與 Supabase；未執行任何 git 寫入操作；無殘留服務連接埠。
- 註：後端全套 `test_golden_dataset.py` 依既有行為改寫了 `fixtures/golden/01_standard_7inning_game/scoreboard.png` 與 `06_walkoff_game/scoreboard.png`（未還原）。

## M02 — 審查 1

- **結果**：**PASS**
- **發現**：嚴重 0、重要 0、細節 6
- **必修項目**：無

### 審查範圍
僅審 M02（`docs/manual/` 更新至 T33–T40 後的系統）：
- `docs/manual/StatsCenter使用手冊.pdf`（45 頁）、`docs/manual/manual.html`、`docs/manual/manual.css`、`docs/manual/README.md`、`docs/manual/images/`（52 張截圖）、`docs/manual/tools/`（`capture.py`、`seed.py`、`stack.py`）。
- 依 `find -mmin -45` 與 `git status --short` 確認：M02 作業期間（18:20–18:31）**只更動 `docs/manual/`**，未改動任何 `backend/` 或 `frontend/` 程式碼。

### 實跑指令與結果
| 指令／驗證 | 結果 |
|---|---|
| `swift docs/manual/tools/pdftool.swift render docs/manual/StatsCenter使用手冊.pdf <mktemp -d> all 1.5` | 退出碼 0，輸出 **45 張** `page-001.png`～`page-045.png`（於 `/var/folders/ms/3lctz_rx1sq1c8fxt99_r9j80000gn/T/tmp.FTHj6HwAFo/`） |
| `swift docs/manual/tools/pdftool.swift text docs/manual/StatsCenter使用手冊.pdf` + Python 全文掃描 | 退出碼 0；8 組舊名詞全部 **0 筆**、8 組敏感／內部字串全部 **0 筆**、52 張截圖引用 100% 對應且 0 孤檔 0 缺檔 |
| 逐頁目視檢查全部 **45 頁** PDF 渲染圖 + 逐張目視檢查全部 **52 張** `docs/manual/images/*.jpg` | 0 安全洩漏、0 舊用語、0 缺字／亂碼、0 近乎空白頁、目錄 55 項頁碼與內文全數吻合；發現 1 處跨頁孤立表頭（細節 1）與若干輕微排版細節 |
| 本機實機 Playwright 18 步驟走查（uvicorn `127.0.0.1:18842` + Vite `127.0.0.1:15842`，暫存庫 `statscenter_rv_m02_live_20261220` 以 `docs/manual/tools/seed.py` 建資料，結束已關服刪庫） | **18 / 18 全部通過**，涵蓋系統管理員、聯盟管理員、球隊管理員、球員四種身分與 T33–T40 全部更新項目 |

### 逐項審查結論（對應項目 a–g）

#### (a) PDF 45 頁重轉與逐頁目視檢查
- 頁數 **45 頁**（p.1 封面與 p.2–3 目錄無頁碼，p.4–45 頁碼連續、頁首一致為 `StatsCenter 使用手冊`）。
- 目錄頁碼（55 個條目）全部對應正確，無偏移。
- 無近乎空白頁（>75% 空白）、無元素重疊、無裁切或糊到無法辨識之截圖、無中文字缺字或亂碼；所有 `_1`/`_2` 手機分段截圖皆在區塊邊界乾淨切分且標籤在圖片上方。
- 唯一明顯分頁瑕疵：p.16 最底部 3.4 節三欄表格僅印出孤立表頭列，兩筆資料列落至 p.17 頂部且未重複表頭（列於細節 1，文字皆清晰可讀未裁切）。

#### (b) 截圖與全文安全／隱私檢查
- 全文掃描與 52 張截圖逐張目視結果：**0 處外洩**。
- 無 `localhost`、`127.0.0.1`、內部埠號、真實邀請 token（`invite_link_dialog.jpg` 為 `https://stats.example.com/invite/範例連結代碼`）、內部路徑（`/api/v1`）、內部代號（T33–T40、BL01–BL17、M01–M02）、資料庫名稱。
- 檢查 `docs/manual/tools/seed.py` 全部虛構聯盟、球隊與 52 組人名（`example.test` 網域），皆為虛構中文姓名，未與真實職棒球員、公眾人物或真實公司衝突；公開網址皆為 `https://stats.example.com/...`。

#### (c) 內容正確性（程式碼對照＋18 步驟實機驗證）
逐一核對 T33–T40 所有更新與 15 句以上引用畫面文字，並於本機實機驗證 18 個步驟（涵蓋四種身分）：
- **T33**：系統管理員登入導向 `/admin/leagues`（Step 1）；唯讀檢視橫幅正確且進 `/schedule` 被導回（Step 3）；球隊管理員進 `/schedule` 被導回 `/games`（Step 12）；已完成比賽的計分表唯讀且 `儲存` 停用（Step 8）；3.7 節對「資料已被其他人更新，無法直接儲存。」與「這場比賽已完賽，無法直接儲存。」＋重開確認視窗描述與 `ScoreEntryPage.tsx:732, 744` 完全一致。
- **T34**：賽程管理「+ 建立新賽季」、「設為目前賽季」確認視窗與每場局數／門檻係數（Step 6）；賽程頁賽季選單與比分顯示（Step 5）；手機排行榜 `排序項目` 選單（Step 13）。
- **T35**：全篇「發布」「賽季」「比賽紀錄表」「盜壘失敗」（Step 8）、Excel 匯入逐列中文錯誤表（`roster_import_errors.jpg`）、登入／離線／忙碌錯誤訊息皆與 `errorMessages.ts`、`OfflineBanner.tsx`、`roster_import.py`、`schedule_import.py` 一字不差。
- **T36／T37／T38**：頭像選單「修改密碼」（Step 10）；密碼規則三條件（至少 8 字元不可全空白、最多 72 英數字／約 24 中文字、不可與目前密碼相同）與適用四處（1.5 節、Step 2、Step 14、Step 16）；改密碼成功訊息逐字相符，且改後另一裝置下一操作立即被踢回 `/login`（Step 15）。
- **T39／T40**：四種身分名稱（系統管理員／聯盟管理員／球隊管理員／球員）與名單職稱（領隊／教練／隊長／隊員）清楚區分（Step 7、10、11）；邀請頁「，綁定球員：游家諭。」與密碼提示逐字相符（Step 16）；公開頁未開放顯示「連結可能有誤，或系統管理員尚未開放這個聯盟的公開檢視。」（Step 4）。
- 另有兩處小準確度可微調：8.1 節「球隊管理員要建立角色，需要另外用自己的球員邀請連結加入」（細節 2）與 8.4 節「角色首頁上的歷代角色」（細節 4）。

#### (d) 舊用詞全文與截圖掃描
- PDF 全文掃描：`球季`（0）、`隊長帳號`（0）、`進階使用者`（0）、`一般使用者`（0）、`發佈`（0）、`Boxscore`/`boxscore`（0）、`阻殺`（0）、未冠前綴的裸 `管理員`（0）。
- 全部 52 張截圖目視檢查：**0 處舊用詞**（確認已全面重拍；保留的名單職稱「隊長」「隊員」與畫面上實際存在的「本季」皆合理）。

#### (e) M01 兩輪問題回歸檢查
- M01 兩輪指出的 7 項必修與 6 項細節全部維持修正狀態，無任何回歸。

#### (f) 文字品質與標點
- 繁體中文台灣用語、敘述自然清楚、名詞全篇一致；唯一半形標點殘留為 p.27、p.37 的 `(未達門檻)`（實際畫面為全形 `（未達門檻）`，列細節 3）。

#### (g) 修改範圍
- 確認僅改動 `docs/manual/`，未碰任何系統程式碼。

### 細節（非必修）
1. **p.16 底部 → p.17 頂部（3.4 節表格孤立表頭）**：`manual.html:308-312` 的三欄對照表在 p.16 最底只印出表頭列、兩筆資料列落至 p.17 頂部且未重複表頭；且 p.15 下半部因 p.16 長截圖推頁有約 55–60% 留白。若在 `manual.css` 讓短表加 `break-inside: avoid`（或讓 `thead` 自動重複）可消除。
2. **`docs/manual/manual.html:626`（p.39，第 8.1 節試辦功能）**：寫「球隊管理員要建立角色，需要另外用自己的球員邀請連結加入」。依 `backend/app/api/invitations.py:238-241` 與 `league_memberships` 唯一鍵，同一帳號無法在同一聯盟重複加入（會回 409 `already_member`），須改寫為「需要另外用不同的 Email 透過球員邀請連結建立球員帳號」才不會讓未來的試辦球隊管理員碰壁（因第 8 章標明試辦尚未開放，列細節）。
3. **`docs/manual/manual.html:442, 590`（p.27、p.37）**：寫半形「`(未達門檻)`」，與實際畫面 `LeaderboardsPage.tsx:288` 的全形「`（未達門檻）`」略有出入。
4. **`docs/manual/manual.html:668`（p.45 vs p.42）**：寫「角色首頁上的『歷代角色』也會打開同樣的清單」，但 `LifeHomePage.tsx:70-87` 僅在封季（`archived`）後才會在角色首頁顯示該連結（進行中賽季看不到，故 p.42 截圖無此鈕），加註「封季後」更精確。
5. **`docs/manual/manual.html:545`（p.35）**：寫「可以用『篩選賽季』只看某一季」，但 `PublicReportsPage.tsx:36-38` 該欄位設 `isLabelHidden`，畫面上僅見「全部賽季」下拉選單字樣。
6. **截圖中的原網頁排版與內部 README 細節**：`schedule_no_season.jpg`（p.12）窄卡片中「打擊／投手門檻係數… · 必填」折行交錯、`public_home.jpg`（p.34）右上下拉 `2026 年度聯賽（本...` 略截斷、`my_team_mobile.jpg`（p.29）「球隊管理員」折兩行、`life_admin_overview.jpg`（p.39）底緣露出「能力開關」標題；另 `docs/manual/README.md:3` 內部說明首句仍寫「球隊隊長」（未進 PDF）。

### 未驗證事項
- sc-coder 回報中另列的「4 件待決定的事與 8 個產品問題」並未寫入 `docs/manual/` 或 `handoff/` 檔案，本輪無法看到原文故無法逐條覆核其對錯（其中 `schedule_no_season.jpg` 的必填折行與 `public_home.jpg` 的賽季選單截斷已在上方視覺檢查中獨立觀察到）。
- 本輪未重跑 `build_pdf.py`（避免覆寫成品 PDF 產生差異；已使用 `pdftool.swift` 獨立渲染全部 45 頁並抽出文字驗證成品）。

### 執行方式與環境
- 暫存資料庫 `statscenter_rv_m02_live_20261220` 建前確認不存在，結束已刪除，`psql` 確認只剩原有 4 座資料庫；本機服務（uvicorn `18842`、Vite `15842`）已終止，`lsof` 確認無殘留行程；PDF 渲染圖與文字輸出於 `mktemp -d` 目錄 `/var/folders/ms/3lctz_rx1sq1c8fxt99_r9j80000gn/T/tmp.FTHj6HwAFo/`；未讀 `backend/.env`，未執行 git 寫入操作。

## T41 — 審查 1

- **結果**：**PASS**
- **發現**：嚴重 0、重要 0、細節 3
- **必修項目**：無

### 審查範圍
只審 T41（賽季建立後修改每場局數與兩個門檻係數，基準 commit `f77e733`，無 migration）：
- 後端修改：`backend/app/schemas/season.py`（新增 `SeasonUpdate`）、`backend/app/api/seasons.py`（新增 `PATCH /seasons/{season_id}` 與 `_season_has_scored_games`）、`backend/tests/test_seasons_management.py`（新增 T41 測試）
- 前端新增：`frontend/src/components/SeasonSettingsDialog.tsx`、`frontend/src/components/SeasonSettingsDialog.test.tsx`
- 前端修改：`frontend/src/api/client.ts`（`updateSeason` 與 `SeasonUpdateInput`）、`frontend/src/pages/SchedulePage.tsx`（每列賽季新增「編輯」按鈕與掛載 `SeasonSettingsDialog`）
- 排除範圍：工作目錄內同期的 T42（`SchedulePage.tsx` 表格寬度、用詞／日期／版面調整等）不在本次審查範圍；已確認 T42 改動未破壞 T41。

### 實跑指令與結果
| 指令／實驗 | 結果 |
|---|---|
| `cd backend && .venv/bin/ruff check app tests` | 通過（0 errors） |
| 後端全套 `pytest -q`（專用暫存庫 `statscenter_rvt41_pytest_20261220`，`STORAGE_BACKEND=local`，結束已刪） | **952 passed, 0 failed**（1 warning，409.35s） |
| `cd frontend && npx tsc --noEmit` | 通過（0 errors） |
| `cd frontend && npm run lint` | 通過（0 errors；8 既有 warnings） |
| `cd frontend && npm test` | **50 test files / 473 passed, 0 failed**（含 `SeasonSettingsDialog.test.tsx` 5 項） |
| `cd frontend && npx vite build` | 通過（2.81s） |
| 獨立後端實驗＋實機 Playwright E2E `verify_t41_exps.py`（uvicorn `18841` + Vite `15841`，暫存庫 `statscenter_rvt41_live_20261220` 結束已刪，桌機 1280px 與手機 390px 截圖於 `/var/folders/ms/3lctz_rx1sq1c8fxt99_r9j80000gn/T/rv_t41_shots_pae8le8d/`） | **EXP 1–3 全數通過** |

### 逐項審查結論
1. **權限與跨聯盟隔離**：
   - `PATCH /api/v1/seasons/{season_id}`（`backend/app/api/seasons.py:137-158`）使用 `_require_admin = require_role("admin")` 與 `get_current_league_id`，查詢條件含 `Season.league_id == league_id` 並取 `FOR UPDATE`。
   - 未登入 401；`user`、`power`、`super_admin` 皆 403；跨聯盟或不存在的 `season_id` 回 404 且目標資料不變。
2. **範圍驗證與建立一致、有變動才寫稽核**：
   - `SeasonUpdate`（`backend/app/schemas/season.py:27-37`）與 `SeasonCreate` 的限制完全一致：`innings_per_game` 1–20、`pa_qualifier_factor`／`ip_qualifier_factor` 0–99.99 且 `max_digits=4, decimal_places=2`。
   - 實測 `7.5`、`NaN`、`Infinity`、`2.123`、越界值皆回 422；空 `{}`、顯式 `null` 或與原值相同時回 200 且不寫 `AuditLog`；實際有變動才寫 `AuditLog(entity="season", action="update_settings", before=..., after=...)`。
3. **每場局數安全條件（`_season_has_scored_games`）漏洞檢查**：
   - 條件檢查三項：`status in ("in_progress", "final", "reopened")`、該賽季任一場存在 `GameInning`、該賽季任一場存在 `PitchingLine`（`seasons.py:123-134`）。
   - **僅存過打者／打序／球隊失誤殘壘／MVP／媒體的 `scheduled` 比賽（EXP 2a）**：實測允許修改每場局數（200）。確認無資料不一致風險：這些表與 `innings_per_game` 無關，計分表（`ScoreEntryPage.tsx:185-188`）因無已存逐局比分只會以新局數顯示空白格、不會截斷任何已存局數；無投手紀錄所以不影響防禦率；戰報計分板圖片只對 `final` 比賽產生（已被擋下）。
   - **已作廢（`void`）但曾存過逐局比分或投手成績的比賽（EXP 2b）**：因 `GameInning`／`PitchingLine` 查詢不排除 `void`，仍被 409 擋下，保護已存資料安全。
   - **僅 `postponed`/`cancelled` 且無比分／投球資料，或同聯盟其他賽季有完賽比賽**：允許修改（200）。
   - **既有跨季說明**：`backend/app/services/player_stats.py:10-27` 的 `_resolve_innings_per_game` 原先即以「目前賽季」的 `innings_per_game` 算生涯防禦率，這在建立新賽季時本就如此，非 T41 新引入。
4. **時間差（檢查與他人首次儲存未同鎖）嚴重度評估**：
   - `update_season` 鎖 `seasons` 列，而 `put_innings`／`put_pitching_lines` 鎖 `games` 列，未對 `seasons` 取 `FOR SHARE`。
   - **判斷：低風險、可接受（非必修，列細節 2）**。觸發條件須兩位聯盟管理員在全新賽季第一場比賽首次存局數／投手成績的同一毫秒同時在 `/schedule` 修改局數；若為此在每次高頻計分儲存都對 `seasons` 加 `FOR SHARE`，屬於過度設計。在社區聯盟使用情境下此取捨合理。
5. **門檻係數修改後排行榜、公開頁、Excel 匯出即時反映（EXP 1）**：
   - 確認 `mv_batting_season`／`mv_pitching_season` 只存原始累計值，達標與否與防禦率都在查詢時由 `leaderboard.py:110-112, 131-136` 即時讀取 `season.pa_qualifier_factor`／`ip_qualifier_factor`；公開頁（`public.py:175, 215`）與 Excel 匯出（`exports.py:44-50`）皆共用同一函式。
   - 實測於已有完賽比賽的賽季調高係數（`2.00/1.00 → 4.00/3.00`）再調低（`→ 0.00/0.00`）：`/leaderboards/*`、`/public/leagues/{slug}/leaderboards/*`、`/exports/leaderboards.xlsx`（「達標」欄）三處**全部立即反映新門檻**（註：公開頁 API 帶 `Cache-Control: public, max-age=60`，既有快取最多 60 秒內更新）。
6. **前端 Dialog 桌機與手機實測（EXP 3）**：
   - 桌機（1280px）與手機（390px，`scrollWidth=390, clientWidth=390` 無溢出）均實測操作與目視截圖通過。
   - 目前賽季與非目前賽季皆有「編輯」按鈕並預填現值；網路攔截確認**只送出有變動的欄位**（先送 `{"innings_per_game":9}` 得 409 中文錯誤留在對話框內不關閉，還原局數改打擊門檻只送 `{"pa_qualifier_factor":3.5}` 成功並於排行榜立即生效）；無變動按儲存不發請求直接關閉；輸入 3 位小數（`2.123`）由後端 422 轉出中文錯誤「輸入的資料格式不正確，請檢查後再試。」。

### 細節（非必修）
1. **`frontend/src/components/SeasonSettingsDialog.tsx:65-72`**：前端驗證只檢 `0` 到 `99.99`，未檢小數最多兩位；輸入三位小數（如 `2.123`）會送到後端回 422，經 `apiErrorMessage` 顯示通用中文「輸入的資料格式不正確，請檢查後再試。」（安全且為中文，若前端順便提示最多兩位小數更直覺）。
2. **`backend/app/api/seasons.py:168`**：如 coder 自述，`_season_has_scored_games` 檢查與並發的首次 `put_innings`/`put_pitching_lines` 未共用鎖，有極窄毫秒級時間差；實務風險低，可接受。
3. **`backend/app/schemas/season.py:31`**：沿用 Pydantic v2 非嚴格 `int`，JSON 布林值 `true` 會被轉成 `1`（與既有 `SeasonCreate` 相同）；前端 `NumberInput` 不會送布林，不影響實際使用。

### 執行方式與環境
- 暫存資料庫 `statscenter_rvt41_pytest_20261220` 與 `statscenter_rvt41_live_20261220` 建前皆確認不存在，結束均已刪除（未碰任何既有或他任務資料庫）；本機服務（uvicorn `18841`、Vite `15841`）已終止無殘留；`fixtures/golden/` 無改動；未讀 `backend/.env`、未連正式環境、未做 git 寫入。


## T43 — 審查 1

- **審查結論**：**FAIL**
- **發現**：嚴重 0、重要 1、細節 2
- **審查範圍**（基準 commit `f77e733`）：
  - 後端：`backend/app/schemas/invitation.py`、`backend/app/api/invitations.py`、`backend/tests/test_invitation_records.py`
  - 前端：`frontend/src/components/TeamInvitationsCard.tsx`、`frontend/src/components/TeamInvitationsCard.test.tsx`、`frontend/src/pages/TeamRosterPage.tsx`（僅 T43 區塊；同檔 `flex-wrap` 屬 T42）、`frontend/src/api/types.ts`、`frontend/src/api/client.ts`、`frontend/src/components/StatusBadge.tsx`（`expired: "已過期"`；同檔 `GameStatusBadge` 屬 T42）、`frontend/src/api/errorMessages.ts`
  - 不在本次範圍：已通過的 T41、審查中的 T42、進行中的 T44 與 T45。

### 實跑指令與結果
1. **後端靜態檢查**：`cd backend && .venv/bin/ruff check app tests` → **All checks passed!**（0 錯誤）
2. **後端完整測試**：於本次新建之專屬暫存庫 `statscenter_rvt43_pytest_20261220`（`STORAGE_BACKEND=local` + 暫存 `MEDIA_LOCAL_DIR`）執行 `.venv/bin/pytest -q` → **950 passed, 2 failed**（含 `test_invitation_records.py` 全部與 `test_invitations.py` 全部通過；完畢已 `DROP DATABASE`）。
   - **2 項失敗歸屬判定（非 T43）**：`tests/test_db_gate.py::test_env_reaches_gate_in_fresh_process` 與 `test_gate_disabled_restores_original_middleware_stack`，失敗原因皆為 `At index 2 diff: 'RejectInvalidTextMiddleware' != 'DbGateMiddleware'`，係並行進行中的 **T44** 新增 `RejectInvalidTextMiddleware` 尚未同步更新 `test_db_gate.py` 中介層斷言所致，與 T43 無關。
   - **Golden PNG 狀態（未執行 `git checkout`）**：跑完後端測試後，`git status --short fixtures/` 顯示 2 個檔案被改寫（因 T45 進行中，依限制未還原）：
     - `fixtures/golden/01_standard_7inning_game/scoreboard.png`
     - `fixtures/golden/06_walkoff_game/scoreboard.png`
3. **前端檢查（全數通過）**：
   - `cd frontend && npx tsc --noEmit` → **0 錯誤**
   - `cd frontend && npm run lint` → **0 錯誤**（8 個既有 warnings）
   - `cd frontend && npm test` → **51 test files / 477 passed, 0 failed**（含 `TeamInvitationsCard.test.tsx` 4 項與 `MyTeamPage.test.tsx`）
   - `cd frontend && npx vite build` → **成功**（`built in 2.50s`）
4. **獨立實驗與實機瀏覽器走查**（暫存庫 `statscenter_rvt43_live_20261220`，uvicorn `18843` + Vite `15843`，跑畢已停機並刪除暫存庫）：
   - **EXP 1a／1b（撤銷與接受並發實測）**：以兩條獨立 Postgres 連線重現兩種競態，**皆確認觸發資料不一致**（詳見必修 1）。
   - **EXP 2（權限與資料外洩補充驗證）**：重複 `DELETE /invitations/{id}` 回 `204`（冪等）；同聯盟他隊球隊管理員（`power`）呼叫 `GET /teams/{team1}/invitations` 與 `DELETE /invitations/{id}` 皆回 `403`；列表 4 筆回傳皆無 `token` 欄位、無建立者 Email（`created_by_name` 只取 `User.display_name`）。
   - **EXP 3（Playwright 實機操作與目視截圖，桌機 1280px 與手機 375px）**：
     - 桌機 1280px 聯盟管理員 `/teams/1`：四種狀態（待接受、已接受、已過期、已撤銷）、日期格式 `2026-03-07`、建立者顯示姓名 `林聯盟` 全部正確；產生新球員邀請後列表自動重新整理出現新列；按「撤銷」開確認視窗（列出身分與綁定球員姓名），確認後顯示中文成功訊息「已撤銷邀請，這個連結無法再使用。」。
     - 實機 409 中文錯誤：背景透過 API 接受尚顯示於畫面上的待接受邀請後，於畫面點擊「撤銷 → 確認撤銷」，畫面正確顯示中文錯誤「這個邀請已經被使用，無法撤銷。」。
     - 手機 375px 聯盟管理員 `/teams/1`（目視截圖確認）：整頁無水平捲動（`scrollWidth=375, clientWidth=375`）；`邀請紀錄` 卡片於手機寬度正常顯示（未受桌機限定名單表單影響），表格在 `.data-table-wrap` 內水平捲動（`tblW=416, wrapW=327`），與上方 `球員名單` 一致；確認對話框在 375px 內完整無裁切。
     - `super_admin` 唯讀檢視 `/teams/1`：不顯示「邀請紀錄」卡片，且網路攔截確認發送 **0 次** `/invitations` 請求。
     - 球隊管理員（`power`）手機 375px `/my-team`：頁面與型別正常運作、日期顯示 `2026-03-07`，無破版或回歸。

### 必修項目（重要 1）
1. **[重要] 撤銷邀請與接受邀請缺少列鎖，並發時會出現「已撤銷仍成功接受」與「已接受又被覆寫成已撤銷」兩種資料損毀**
   - **位置**：`backend/app/api/invitations.py:146-155`（`revoke_invitation`）與 `backend/app/api/invitations.py:194-276`（`accept_invitation`）。
   - **原因**：`revoke_invitation` 用 `db.get(Invitation, invitation_id)` 讀取後檢查 `invitation.status == "accepted"` 再設為 `"revoked"`；`accept_invitation` 用 `db.query(Invitation).filter(Invitation.token == token).one_or_none()` 讀取，且中間執行 `hash_password`／`verify_password`（bcrypt 約 150–300ms），全程未對 `invitations` 列加 `FOR UPDATE` 鎖，也未使用條件式原子更新。
   - **獨立重現證據（兩條真實 Postgres 連線）**：
     - **EXP 1a**（`accept_invitation` 讀到 `pending` 並在 bcrypt 階段暫停 → `revoke_invitation` 提交 `204` → `accept_invitation` 繼續完成提交）：結果 `revoke=204`、`accept=200`，資料庫最終 `status='accepted'`、`accepted_at IS NOT NULL`、`player.user_id=5`。管理員收到撤銷成功，但邀請仍被接受並綁定帳號。
     - **EXP 1b**（`revoke_invitation` 讀到 `pending` 並暫停 → `accept_invitation` 完整提交 `200` → `revoke_invitation` 執行 `UPDATE invitations SET status='revoked'` 並提交）：結果 `accept=200`、`revoke=204`，資料庫最終出現矛盾狀態：**`status='revoked'` 且同時 `accepted_at IS NOT NULL`、`accepted_by_user_id=6`、`player.user_id=6`**（已被接受建帳綁定的邀請竟被標記為已撤銷）。
   - **建議修法**：
     - 在 `revoke_invitation`（`invitations.py:146`）與 `accept_invitation`（`invitations.py:194`）讀取 `Invitation` 時皆加列鎖：`db.get(Invitation, invitation_id, with_for_update=True)` 與 `db.query(Invitation).filter(Invitation.token == token).with_for_update().one_or_none()`（鎖順序分析：`accept_invitation` 為 `invitations (FOR UPDATE) → users (FOR SHARE) → refresh_tokens`，`revoke_invitation` 僅鎖 `invitations (FOR UPDATE)`，`change_password` 為 `users (FOR UPDATE) → refresh_tokens`，無循環死結風險）。
     - 於 `backend/tests/test_invitation_records.py` 補上兩條獨立連線的並發回歸測試，驗證撤銷與接受同時發生時必為嚴格二選一（要嘛 `204 + 409` 且未建帳未綁定，要嘛 `200 + 409` 且 `status == "accepted"`）。

### 驗收條件逐項確認
- **Token 不再外洩**：`InvitationRecord`（`backend/app/schemas/invitation.py:30-45`）不含 `token`；`list_team_invitations` 顯式組裝欄位並以 `response_model=list[InvitationRecord]` 序列化；僅建立邀請當下（`POST /teams/{id}/captain-invitation`、`POST /players/{id}/invitation`）回傳 `InvitationOut` 含 `token`。通過。
- **權限與跨聯盟隔離**：`list_team_invitations` 與 `revoke_invitation` 皆驗證 `league_id`、`_get_team_or_404` 與 `_require_admin_or_own_captain`；跨聯盟管理員 `404`、`super_admin` `403`、球員 `403`、同聯盟他隊球隊管理員 `403`（EXP 2b 實測）。通過。
- **狀態與撤銷行為**：已使用撤銷回 `409`（`"invitation has already been used"`）、過期未使用可撤銷回 `204`、重複撤銷冪等回 `204`（EXP 2a）。通過。
- **並發（撤銷與接受同時發生）**：**未通過**（詳見必修 1）。
- **`MyTeamPage` 既有行為與型別**：`frontend/src/pages/MyTeamPage.tsx` 已切至 `InvitationRecord`，Vitest 與 375px 實機操作皆正常（EXP 3f）。通過。
- **建立者名稱隱私**：`list_team_invitations` 以 `outerjoin(User, User.id == Invitation.created_by_user_id)` 只取 `User.display_name`（無 Email）；建立者無名稱或為空時前端顯示 `—`。通過。
- **前端桌機與 375px 手機畫面與互動**：桌機與 375px 目視確認無破版、確認視窗與中文錯誤訊息正確、產生邀請後自動刷新、`YYYY-MM-DD` 日期格式正確、`super_admin` 唯讀不顯示且不發請求（EXP 3a–3g）。通過。

### 細節（非必修）
1. **`frontend/src/pages/MyTeamPage.tsx:171, 177`**：球隊管理員的「我的球隊」頁仍直接將原始 `inv.status` 傳給 `InvitationStatusBadge`，對「過期但尚未撤銷」的邀請顯示「待接受」而非「已過期」，且保留「撤銷」按鈕（與 `TeamInvitationsCard.tsx:101, 111` 行為略有落差；屬既有頁面未在 T43 改動範圍，功能與型別未壞）。
2. **`frontend/src/components/TeamInvitationsCard.tsx:111`**：對已過期邀請（`displayStatus === "expired"`）隱藏「撤銷」按鈕，與後端允許 `DELETE` 過期邀請的寬容行為有設計分工（已過期連結本就無法使用，隱藏撤銷按鈕符合使用直覺，記錄備查）。

### 執行方式與環境
- 暫存庫 `statscenter_rvt43_pytest_20261220`、`statscenter_rvt43_live_20261220` 結束均已刪除（`psql -lqt` 確認無殘留）；測試伺服器（`18843`、`15843`）已終止無殘留；未讀 `backend/.env`、未連正式環境、未做任何 git 寫入或 `git checkout`。

## T42 — 審查 1

**結果：FAIL。必修 1 項，細節 7 項。**

用詞、日期、MVP、進行中狀態與 Boxscore 重開確認視窗都正確，檢查全過。唯一的必修是版面第 (7) 項中 Kris 回報的「賽程頁主隊選單超出」：**修改後與 HEAD 完全相同，沒有修好**，手機與平板上仍選不到先攻／後攻球隊。

基準 `f77e733`。工作目錄同時有 T41、T43 的改動，我以檔案與差異內容區分，只審 T42；沒有發現 T42 與 T41、T43 互相弄壞。

### 必修
1. **賽程頁「手動新增賽程」的欄位仍被裁掉，主隊選單超出的問題沒有修好**（`SchedulePage.tsx` 手動新增賽程卡片）。
   - **改了什麼**：表格加了 `density="compact"`、各欄 `w-20`／`w-36`／`min-w-36` 與 `whitespace-nowrap`、外層 `min-w-0`。但表格內的輸入框和選單有固定寬度，表格總寬仍約 1060px，而外層 `astryx-table-scroll-wrapper` 與卡片都是 `overflow-x: clip`，**沒有可以橫向捲動的容器**。
   - **實測**（本機 Playwright，HEAD 版前端用 `git archive` 解到 scratch 另開一組連接埠對照）：

| 寬度 | 被裁掉、無法操作的欄位 | HEAD |
|---|---|---|
| 375px | 日期（部分）、時間、場地、先攻（客隊）、後攻（主隊），以及刪除列按鈕 | 完全相同 |
| 768px | 場地、先攻（客隊）、後攻（主隊），以及刪除列按鈕 | 完全相同 |
| 1320px | 後攻（主隊）選單右半被裁（仍點得到） | 完全相同 |

   - **影響**：手機與平板上無法選擇兩隊，手動新增賽程完全無法使用；桌機上主隊選單仍超出卡片，也就是 Kris 回報的原問題（`BASEBALL_LIFE_TASKS.md` T42 列：「賽程頁主隊選單超出」）。
   - **建議**：讓表格外層可以橫向捲動（例如包一層 `overflow-x-auto` 的容器），或在窄螢幕改成每列一張卡片的直式排版；同時把輸入框改成 `width="100%"`，讓欄寬設定真正生效。

### 逐項檢查

**(1) Boxscore「重新開放修訂」改用 ConfirmDialog**（本機實測，390px，攔截 `/reopen` 請求並監聽原生對話框）
- 對話框顯示標題、說明（「比賽會改為『修訂中』，並暫時從排行榜與戰績移除…」）與必填的原因欄。
- 原因空白時按確認：顯示「請填寫重開修訂原因。」，**沒有送出請求**。
- 按取消會關閉；再開一次時原因欄已清空。
- **版本衝突**：頁面開著時用 API 讓比賽重開並再完賽（`data_version` 10 → 11），再從畫面送出，對話框顯示「資料已被其他人更新，請重新載入最新資料後再試。」，留在原頁。另外，若比賽已不是已完賽，顯示「只有已完賽的比賽可以重新開放修訂。」。
- **成功時**：送出內容為 `{"reason":"補登四壞","data_version":11}`，原因去掉前後空白，格式與修改前 `window.prompt` 版相同；比賽變成 `reopened`，`reopen_reason` 正確；**沒有任何原生對話框**。
- **與計分表一致**：計分表的重開也用 `ConfirmDialog`（固定原因「於計分表重新開放修訂」），兩邊都是確認後才送出、處理中不能關閉。
- **手機上的導向**：成功後導向計分表，手機寬度會再轉回 `/games`。這是計分表本來就只支援桌機的設計，HEAD 相同。

**(2)(4)(5) 用詞**
- **前端**：全站搜尋 `保送`、`盜壘刺`、`盜壘出局`、`尚未設定`，畫面字串都已改掉（「故意四壞」不變）。
  - 改掉的範圍：計分輸入格、用語說明、交叉檢查訊息、Boxscore、排行榜、球員頁、公開頁、野球人生（賽後卡欄位、挑戰「選到四壞」、徽章、能力開關說明、管理頁欄位）。
  - 剩下的只有程式註解（`cardCodes.ts`、`fakeLifeServer.ts`、`api/life.ts`，以及後端 `life/engine.py`、`challenge_engine.py`、`schemas_cards.py`）。
- **後端**：Excel 匯出的「盜壘刺」→「盜壘失敗」（`test_exports.py` 有斷言）。戰報模板本來就是「四壞」，沒有用到盜壘失敗與 MVP 未設定，所以 golden 不需要變。
- **錯誤訊息**：`errorMessages.ts` 沒有這些舊詞。
- **MVP**：Boxscore 改為「未設定」。

**(3) 日期**
- **殘留檢查**：前端已沒有 `toLocaleDateString`、`toLocaleString`、`Intl.DateTimeFormat`（除了工具本身）或自組 `/` 日期的地方。原本 `2026/4/5`、`2026年12月19日` 格式的野球人生各處都改用 `dateFormat.ts`。後端匯出與戰報模板一律用 ISO `YYYY-MM-DD`。
- **工具實測**（`npx tsx` 執行實際模組，`TZ` 分別設為 Asia/Taipei、UTC、America/Los_Angeles，結果相同）：
  - `formatTaipeiDateTime("2026-12-20T16:30:00Z")` → `2026-12-21 00:30`（台北跨日正確）；`15:59:59Z` → 當日 23:59；帶 `+08:00` 的輸入正確。
  - 純日期字串 `2026-4-5` → `2026-04-05`，不受時區影響。
  - 無效輸入：`formatDateTime` 回 `—`；`formatDate` 回原字串（見細節 4）。

**(6) 進行中**
- **後端狀態**：`in_progress` 從第一版 schema 就有（`models/enums.py`），可經 `PATCH status` 設定，但一般流程不會自動設；存計分資料只增加 `data_version`，狀態仍是 `scheduled`。所以前端以 `status==scheduled && data_version>0` 判斷是合理的作法。
- **哪些動作會增加 `data_version`**：查過 `games.py`，只有打序、逐局、團隊合計、打擊、投球五個寫入端點與 finalize。**只改賽程（`PATCH` 場地、時間）不會增加**，實測仍為 0，顯示「未開賽」。
- **實測各情況**（列表 375／768／1320px 截圖）：

| 比賽 | 顯示 |
|---|---|
| 純賽程、只改賽程 | 未開賽 |
| 有逐局比分 | 進行中 |
| 明確 `in_progress` | 進行中 |
| 有資料後改延賽 | 延賽 |
| 取消 | 取消 |
| 已完賽 | 已完成 |
| 修訂中 | 修訂中 |
| 作廢 | 已作廢 |
| 有資料後再清空 | 進行中（細節 2） |

- **一致性**：只有比賽列表與 Boxscore 顯示比賽狀態，兩處都傳 `data_version`。公開頁不顯示比賽狀態，沒有不一致。

**(7) 其他版面項目**
- **戰績排名頁**：375px 時隊名欄 sticky 有效。表格容器 `overflow-x: auto`，捲動時隊名欄背景為 `bg-card`（不透明，截圖確認不透底），`whitespace-nowrap` 讓欄位不折行。
- **我的球隊**：手機邀請表不折行，375px 無溢出。
- **球員名單頁**：按鈕加了 `flex-wrap`；375／768／1320px 沒有被裁掉的欄位或按鈕。
- **公開頁**：賽季選單加寬到 220／260px，完整顯示「2026 球季（本季）」。但整頁溢出與 sticky 的問題見細節 1。

**計分輸入格**：1320px 下 HEAD 與 T42 的計分表格，原生 `input`／`select` 數量逐表相同（16、162+9、22、162+9、22），沒有自訂下拉。

**golden**：T42 沒有改戰報模板或計算，`expected.json` 與圖片都不需要變。

### 測試與檢查
- **測試**：
  - 新增 `dateFormat.test.ts`；`BoxscorePage.test.tsx` 新增重開對話框測試；`GamesListPage.test.tsx` 新增進行中判斷；`test_exports.py` 斷言「盜壘失敗」且不含「盜壘刺」。
  - 野球人生測試的期望值從舊詞、舊日期格式改成新的。其中三處「不可出現『失敗』等負面字」的防護，改成只排除「盜壘失敗」這四個字後再檢查，並另外對挑戰區塊做原樣檢查，**防護沒有被拿掉**。
- **結果**：

| 項目 | 結果 |
|---|---|
| 後端 `ruff check` | 通過 |
| 後端全套 | **952 passed**（含 T41、T43 在工作目錄中的改動） |
| 前端 `tsc -b` | 通過 |
| 前端 `eslint` | 0 錯 8 警告（與前幾輪相同，都不在 T42 檔案） |
| 前端 `vitest` | 51 檔、477 項全過 |
| 前端 `npm run build` | 成功 |

### 細節（不阻擋）
1. **公開頁在手機上整頁橫向溢出，隊名欄 sticky 在這裡沒有作用**：375px 溢出 614px，768px 溢出 221px，HEAD 也一樣（618／225）。公開頁的表格外層是 `clip`，沒有可捲動的容器，所以 sticky 是相對整個頁面；個人排行榜的寬表格把整頁撐寬。這不是 T42 造成的，但第 (7) 項的「手機戰績表」在公開頁沒有達到效果。
2. **「進行中」只看 `data_version`**：計分資料存過再全部清空，仍顯示「進行中」；只存打序也算。另外野球人生封季檢查的未完成比賽清單（`seasonCodes.ts`）仍依後端狀態顯示「未開賽」，同一場比賽在列表顯示「進行中」、在封季清單顯示「未開賽」。
3. **邀請到期日用瀏覽器時區**：`MyTeamPage`、`InvitationLinkDialog`、`TeamInvitationsCard` 用 `formatDate(expires_at)`，沒有指定台北時區；其他時間都用台北時間。例如 `2026-12-27T16:30Z` 在 UTC 瀏覽器顯示 12-27、在台北顯示 12-28。修改前也是用瀏覽器時區。
4. **`formatDate` 遇無效字串回原字串**，`formatDateTime` 則回 `—`，兩者不一致；純日期字串也不檢查是否真的存在（`2026-02-30` 原樣輸出）。後端只會給合法日期，實際影響很小。
5. **非畫面處的舊詞**：`fixtures/cross_checks/cases.json` 的測試案例標題「保送加觸身」；`docs/manual/manual.html` 仍有「保送」「選到保送」。使用手冊已排入 M03。
6. **野球人生頁面現在會出現「失敗」二字**（「盜壘失敗」）。這是 Kris 指定的統一用詞，測試防護已精確排除這四個字；記錄下來，供設計上「不出現負面字」的原則參考。
7. **重開修訂成功後在手機上回到比賽列表**：因為計分表只支援桌機，HEAD 相同。

### 執行方式與環境
- **暫存庫**：由 `scratchpad/t42/withdb.sh` 建立 2 個 `statscenter_rvt42_` 開頭的資料庫（實機一個、全套一個），建立前確認不存在，結束都已刪除；在沒有 `.env` 的暫存目錄執行，不讀 `backend/.env`。
- **本機服務**：uvicorn 18942、Vite 15942；HEAD 對照版前端 Vite 15943，搭配第二個 uvicorn 18943（同一個暫存庫）。都已關閉，沒有殘留行程或在聽的連接埠；HEAD 前端的 scratch 副本已刪除。
- **其他限制**：未碰其他資料庫；沒有 git 寫入。唯一的例外是依授權，用 `git checkout` 還原 `fixtures/golden/01_standard_7inning_game/scoreboard.png` 與 `06_walkoff_game/scoreboard.png`：它們在審查開始時未修改，是被我跑的後端全套（`test_golden_dataset.py`）重寫的，現已還原，`fixtures` 無改動。handoff 沒有新的 `__pycache__`。
- **截圖**：`/private/tmp/claude-501/s/169030549867/scratchpad/t42/shots/`（`games_*`、`standings_*`、`sched_card_*`、`cmp_sched_*`、`public_*`、`myteam_*`、`roster_*`、`reopen_*`）。


## T45 — 審查 1

- **審查結論**：**FAIL**（版面調整本身完全通過，但追加的範本版本號升版 `"2" → "3"` 漏改既有測試 `test_report_image.py:16`，導致後端測試直接失敗）
- **發現**：嚴重 0、重要 1、細節 2
- **審查範圍**（基準 commit `f77e733`）：
  - `backend/app/services/report_template.py`（版面 CSS／HTML 與追加的 `TEMPLATE_VERSION = "3"`）
  - `fixtures/golden/01_standard_7inning_game/scoreboard.png`、`fixtures/golden/06_walkoff_game/scoreboard.png`
  - `fixtures/golden/10_reopen_correction_refinalize/expected.json`（追加的 `"template_version": "3"`）
  - 相關快取與呈現對照：`backend/app/services/report_image.py`、`backend/app/services/report_render.py`、`backend/app/api/public.py`、`backend/tests/test_golden_dataset.py`、`backend/tests/test_report_image.py`、`frontend/src/pages/BoxscorePage.tsx`、`frontend/src/pages/public/PublicReportPage.tsx`

### 實跑指令與結果
1. **後端靜態檢查**：`cd backend && .venv/bin/ruff check app tests` → **All checks passed!**（0 錯誤；含 `TEMPLATE_VERSION = "3"` 落地後複跑通過）
2. **後端完整測試（`TEMPLATE_VERSION = "3"` 落地前啟動）**：於暫存庫 `statscenter_rvt45_pytest_20261220` 執行 `.venv/bin/pytest -q` → **973 passed, 0 failed**（完畢已 `DROP DATABASE`；註：本次啟動於 `00:06`、`report_template.py` 升版寫入於 `00:07:31`，因此程序內載入的是升版前的 `"2"`）。
3. **針對 `TEMPLATE_VERSION = "3"` 落地後之獨立複跑**：於暫存庫 `statscenter_rvt45_ver3_20261220` 執行 `.venv/bin/pytest -q tests/test_report_image.py tests/test_report_image_pregen.py tests/test_public_api.py tests/test_golden_dataset.py` → **37 passed, 1 failed**（完畢已 `DROP DATABASE`）：
   - **失敗項目（T45 造成）**：`tests/test_report_image.py::test_report_image_generates_and_caches` — `AssertionError: assert '3' == '2'`（`backend/tests/test_report_image.py:16`）。
   - **Golden PNG 狀態（未執行 `git checkout`）**：
     - 審查期間 `test_golden_dataset.py` 重寫 `fixtures/golden/01_standard_7inning_game/scoreboard.png`（sha1 `180885a4626c9f68505008d8a8edc2cf5c3451b7`）與 `fixtures/golden/06_walkoff_game/scoreboard.png`（sha1 `be57c630c7ff9b567f2a295c2f34062a9172dd45`），與審查開始前 T45 交付版本**位元組完全一致**；`fixtures/golden/10_reopen_correction_refinalize/expected.json` 僅 `template_version` 由 `"2"` 變 `"3"`，無其他檔案被改寫。
4. **獨立渲染、DOM 幾何與逐像素比對（29 組：14 組 Golden 比賽 + 15 組自製極端情境）**：
   - 輸出目錄：`/var/folders/ms/3lctz_rx1sq1c8fxt99_r9j80000gn/T/rv_t45_cmp_2oa4h0qj/`（`report.json` 與 29 張 `cmp_*.png`；建於暫存庫 `statscenter_rvt45_render_20261220`，結束已刪）。
   - 全部 29 組以 `git show f77e733:backend/app/services/report_template.py`（改前）對照工作樹（改後）並以 Chromium 2048×1280 實拍與逐張目視檢查：
     - **畫布與差異邊界**：29/29 尺寸皆為 `2048×1280`；29/29 `outside_panels=False`（逐像素證明頁首、計分板、背景、外距 **0 像素變動**，差異 100% 限於下方兩張卡片內部）。
     - **零回歸驗證**：29/29 `overlap=0`；溢出狀態 29/29 與改前完全相同（`p1_ov`: 僅 `ex07_p4x4_overflow`、`ex10_p6x6_max` 為 `1→1`；`p2_ov` 與 `mvp_clip`: 僅 `ex11_hl_overflow_mvp` 為 `1→1`）。
       - 實測 `ex07_p4x4_overflow`、`ex10_p6x6_max` 左卡（投手滿版）與改前 **0 像素差異**；`ex11_hl_overflow_mvp` 右卡（亮點滿版＋MVP）與改前 **0 像素差異**，證明 `margin: auto 0`／`margin-top: auto` 在無多餘空間時退回 `0px`，塞滿時不會把 MVP 擠出更遠。
     - **涵蓋極端案例**：投手 0×0（棄權）、1×0、1×1（無/有 MVP）、2×2、3×3、4×4、5×1 與 1×5 懸殊人數、6×6 上限；亮點 0 到爆量、臨界滿版＋MVP；12 局延長和局；5 局扣殺提前結束＋MVP；超長聯盟／場地／隊名／球員名＋複合勝敗救標記＋Ghost #1/#2。
     - **視覺自然度**：1v1／2v2 投手與 0～中量亮點不再留下卡片下半部大片空白，兩隊分組與三個亮點群組均勻分散，有 MVP 時深色 MVP 條穩貼卡片底部，視覺自然且不顯突兀；長隊名、Ghost、12 局皆無裁切或破版。
     - **Golden 01 與 06 比對**：自產 `golden_01_standard_7inn`、`golden_06_walkoff` 與 `fixtures/golden/01`、`06` 的 `scoreboard.png` 逐像素差異皆為 `0`。
     - **外部資源與前端相容**：HTML 掃描確認無 `http(s)://`、`@font-face`、`@import`，未引入新字型或外部資源（背景仍為本機內嵌 base64 `dawn-field.jpg`）；`BoxscorePage.tsx:336` 與 `PublicReportPage.tsx:78` 皆以 `w-full` 顯示靜態 PNG，手機與公開頁版面不受影響。

### 必修項目（重要 1）
1. **[重要] `TEMPLATE_VERSION` 升為 `"3"` 後漏改既有測試斷言，造成 `test_report_image.py` 失敗**
   - **位置**：`backend/tests/test_report_image.py:16`
   - **現象**：`assert body["template_version"] == "2"` 寫死舊版號，在 `report_template.py:36` 改為 `TEMPLATE_VERSION = "3"` 後，實跑 `pytest tests/test_report_image.py` 直接失敗（`AssertionError: assert '3' == '2'`）。
   - **建議修法**：更新 `backend/tests/test_report_image.py:16` 為 `"3"`（或直接 import 並比對 `TEMPLATE_VERSION`，與 `test_report_image_pregen.py:140`、`test_public_api.py:414` 一致），並重跑後端測試確認全綠。

### 驗收條件與追加升版確認
- **版面只改兩張卡片、不動資料／文字／字型／畫布尺寸**：`report_template.py` diff 僅改 `.pitcher-cards`、新增 `.team-group`／`.team-label`、`.highlight-section` 加 `margin: auto 0`、`.mvp-box` 加 `margin-top: auto`，以及將兩隊投手分別包進 `.team-group`。逐像素驗證外部零差異。通過。
- **`test_golden_dataset.py` 比對方式與 01／06 足夠性**：13 個 golden 測試中僅 `01`（`test_golden_dataset.py:79-104`）與 `06`（`387-406`）呼叫 `_render_png()` 並輸出 `scoreboard.png`，其餘 11 個案例不產圖（`expected.json` 註明 `not_applicable`）；該測試以 `write_golden_fixture` 直接覆寫夾具檔，不於測試內做像素 diff，因此只更新 `01`、`06` 的 `scoreboard.png`（加上升版後的 `10/expected.json`）完全正確且足夠。通過。
- **追加項目（範本版本號升版 `"2" → "3"`）**：已落地並一併審查。
  - `report_template.py:36` 只改 `TEMPLATE_VERSION = "3"` 與註解；`10/expected.json` 只改兩處 `"template_version": "3"`；無 migration，部署當下不會批次重算。
  - 經讀 `report_image.py:39-91` 確認：已登入端點 `GET /games/{id}/report/image` 與完賽背景工作皆透過 `ensure_report_image` 比對 `row.template_version == TEMPLATE_VERSION`，不符時於**下次檢視時才惰性重產**並取代快取列、刪除舊檔（見下方細節 1 關於公開頁的連動行為）。
  - 惟因漏改 `test_report_image.py:16`（必修 1），升版尚未完整收尾。

### 細節（非必修 2）
1. **升版 `"2" → "3"` 對已發布公開戰報頁的影響（建議 Kris／planner 知悉）**：`backend/app/api/public.py:378-387` 查詢公開戰報圖時有條件 `ReportImage.template_version == TEMPLATE_VERSION` 且依設計絕不觸發 Playwright。因此 `TEMPLATE_VERSION = "3"` 上線後，**既有的公開戰報頁會暫時回傳 `image_url: null`（頁面上不顯示戰報圖）**，直到有登入使用者開啟該場比賽的比賽紀錄表（觸發 `GET /games/{id}/report/image` 重產並寫回 `template_version="3"`）才會重新顯示。若正式環境已有對外分享的舊公開戰報，上線後可視需要由管理員開一次既有場次暖機，或另行評估公開頁是否允許回退顯示同 `data_version` 的舊版快取圖。
2. **極端 0 投手場次（如棄權 `ex01_p0x0_forfeit`、`ex02_p1x0_missing`）**：某隊無任何投手資料時，原本就會印出空隊名標籤；改為 `margin: auto 0` 後，孤立的隊名會浮在卡片中段／下段（無溢出或重疊，屬極少見資料狀態，可接受）。

### 最值得 Kris 親自看的 3 張並排比對圖
1. `/var/folders/ms/3lctz_rx1sq1c8fxt99_r9j80000gn/T/rv_t45_cmp_2oa4h0qj/cmp_golden_01_standard_7inn.png` — 標準 7 局 1v1 投手完賽（Golden 01），最直觀呈現改前下半部大片空白與改後平均分散的對比。
2. `/var/folders/ms/3lctz_rx1sq1c8fxt99_r9j80000gn/T/rv_t45_cmp_2oa4h0qj/cmp_ex05_p2x2_mid_mvp.png` — 實戰常見的 2v2 投手、中量亮點加上 MVP，呈現 MVP 條貼底、三個亮點區均勻呼吸的整體視覺平衡。
3. `/var/folders/ms/3lctz_rx1sq1c8fxt99_r9j80000gn/T/rv_t45_cmp_2oa4h0qj/cmp_ex11_hl_overflow_mvp.png` — 亮點爆量＋MVP 滿版壓力測試，直觀驗證右卡塞滿時與改前 0 像素差異（MVP 不被多擠出），同時左卡有餘裕時照常均勻分散。

### 執行方式與環境
- 暫存庫 `statscenter_rvt45_pytest_20261220`、`statscenter_rvt45_render_20261220`、`statscenter_rvt45_ver3_20261220` 結束皆已刪除（`psql -lqt` 確認無殘留）；預覽與比對圖置於 `/var/folders/ms/3lctz_rx1sq1c8fxt99_r9j80000gn/T/rv_t45_cmp_2oa4h0qj`；未讀 `backend/.env`、未連正式環境、未執行任何 git 寫入或 `git checkout`。

## T44 — 審查 1

**結果：PASS。無必修，細節 7 項。**

這個全域 middleware 經實測沒有破壞既有請求：
- 分段 body 重播正確，client 中途斷線也不會出錯。
- multipart 上傳不經過它。
- CORS、`/api/v1/life` 的 no-store、401、404 都照常。
- 每個請求增加的成本只有毫秒等級。

常見的 JSON 寫法（大小寫、巢狀、鍵名、陣列、原始位元組）都會被擋成 422；合法輸入（emoji、代理對、反斜線文字、換行與 Tab）不會被誤擋。

仍有三條路徑會回 500：multipart 文字欄位、超過 2 MiB 的 JSON、UTF-16LE 編碼的 JSON。都需要刻意構造，而且修改前就是 500，所以列細節，並建議加一層資料庫錯誤的兜底處理。

NBSP 等 Unicode 空白開頭或結尾的舊帳號：照常登入，也不會被去空白後的同名新帳號頂替；限流鍵沒有改變。

### 範圍
基準 `f77e733`。T44 的檔案：`backend/app/core/text_validation.py`（新）、`main.py`（掛 middleware）、`api/auth.py`（登入 Email 檢查）、`services/users.py`（29 個空白與共用檢查）、`tests/test_input_sanitization.py`（新）、`tests/test_db_gate.py`（middleware 順序斷言），以及 `frontend/src/api/errorMessages.ts` 的 `invalid_characters` 一行（同檔另一行「invitation has already been used」屬 T43）。

工作目錄同時有 T41、T42、T43、T45 的改動，不在審查範圍。

### 實測（本機暫存庫，uvicorn 18944，以原始 HTTP／socket 送出）

**JSON 會被擋的寫法**（`PATCH /teams/2` 的 `name`）：

| 輸入 | 結果 |
|---|---|
| `\u0000`、`\ud800`、`\uD800`（大寫）、孤立低位 `\uDC00` | 422 `invalid_characters` |
| 巢狀物件的鍵名 `{"x":{"\u0000":1}}`、陣列元素 | 422 |
| 原始孤立代理位元組 `ED A0 80` | 422（非合法 UTF-8） |
| 原始 NUL 位元組 | 422（FastAPI 的 JSON 解析錯誤，修改前相同） |
| NUL 跳脫被拆在三個 chunked 片段之間 | 422 |
| Content-Type 為 `APPLICATION/JSON`、帶 `charset`、`+json`、沒有 Content-Type | 422 |
| Content-Type 偽造成 `text/plain`、`multipart/form-data`、`x-www-form-urlencoded`，內容仍是 JSON | FastAPI 不會當 JSON 解析，回 422 model 驗證錯誤，**不會繞到端點** |

**合法輸入不被誤擋**：代理對 `\ud83d\ude00`、原始 emoji、含反斜線的文字（`C:\\users\\u0000x`、`a\\u0000` 這類雙重跳脫，存成字面文字）、換行與 Tab 都回 200，存入的內容正確。

**其他欄位與路徑**：
- query `?status=%00` → 422；path `/players/%00` → 422；urlencoded 表單含 `%00` → 422。
- 登入：Email 含 NUL 或孤立代理字元 → 401 並計入限流；密碼含孤立代理字元 → 401。不在最上層的 `email`（例如 `meta.email`）照樣檢查，回 422。路徑多一個斜線 `/auth/login/` 時 Email 改由 middleware 擋（422），無害。
- 邀請的姓名欄含孤立代理字元 → 422（T37 審查 3 細節 3 已修好）。
- **密碼欄位放行**：其他端點帶同名欄位（例如 `PATCH /teams/2` 加 `"password":"\u0000"`），Pydantic 會忽略多餘欄位，回 200，不會寫入資料庫；目前只有登入、修改密碼、接受邀請、建立隊長／球員／聯盟管理員帳號這些 schema 有密碼欄位，都已有自己的檢查（見細節 4）。

**body 緩衝、重播與斷線**：
- 用 chunked 傳輸分 3 段送出合法 JSON → 200，內容完整。
- 2.4 MB 的合法 JSON 分 10 段送出 → 200（超過 2 MiB 時只緩衝前段，其餘從原始 receive 繼續讀，`more_body` 正確）。
- 3 MB 一次送出 → 200。
- 送一半就關閉連線：伺服器日誌沒有例外，之後的請求正常。
- 程式碼：收到 `http.disconnect` 時改用原始 receive 交給 app，app 會再收到 disconnect，與修改前的行為一致。

**multipart 與上傳**：`multipart/*` 直接略過（不讀 body），媒體上傳與 Excel 匯入的串流與大小行為不變（後端全套的上傳與匯入測試都通過）。

**記憶體、限制與逾時**：只對 JSON／urlencoded 緩衝，最多 2 MiB 加一個片段；沒有新增大小限制或逾時。修改前 Starlette 解析 JSON 時本來就會把整個 body 讀進記憶體，所以這裡最多多一份 2 MiB 的副本，相對 512 MB 可忽略。

**middleware 順序**（`test_db_gate.py` 已斷言）：LifeNoStore → CORS → RejectInvalidText → DbGate。
- 422 回應帶 `Access-Control-Allow-Origin`；`/api/v1/life` 的 422 帶 `private, no-store`。
- 壞字元請求在進 DbGate 前就被擋，不佔資料庫名額；JSON body 也是在進 DbGate 前讀完，慢速上傳不會佔住名額。
- 401（未登入）、404 與修改前相同。

**效能**：一份 570 KB、不含 `\u` 的 JSON，走快速路徑（UTF-8 解碼加子字串檢查）約 0.56 ms；1 MB 全是 `\u` 跳脫、要完整解析加走訪的最壞情況約 2.7 ms。

**限流鍵與 NBSP 等舊帳號**：
- `LoginRateLimiter._normalize_email` **這次沒有修改**（`git diff` 為空），仍是 `strip().lower()`。Python 的 `strip()` 去掉的正好就是這 29 個空白（我掃描整個 Unicode 範圍比對，`users._STRIP_CHARS` 與 `str.isspace()` 完全相同），所以**既有的鎖定鍵沒有改變**。
- 用目前的雜湊直接寫入 3 個舊帳號：`"\u00a0nbsp@…"`、`"\u2003em@…"`、`"x1c@…\x1c"`。
  - 用原字串登入都是 200；去空白後登入 401，與修改前相同。
  - 用去空白的同名 Email 建立隊長帳號（`NBSP@…`）或球員帳號（`" em@…"`）→ 409，**不會建立雙胞胎帳號**（T37 審查 3 細節 1 已修好）。
  - 用 `x1c@…` 接受邀請時找到原帳號（回 409 `already_member`，因為原帳號已在該聯盟）。
  - 對 `"\u00a0nbsp@…"` 錯 10 次後，原字串與去空白的 Email 都回 429，兩者共用同一個鍵。
- **Postgres `btrim`**：在暫存庫直接執行 `btrim(E'\u00a0 x\u3000\u2028', 29 個字元)` = `'x'`，多位元組字元集正常。這個 fallback 查詢沿用 T37，只在完全比對找不到時才執行，會全表掃描、用不到索引；users 表很小，可接受。

### 是否有更小、更安全的做法
- **只在 Pydantic 層處理**：需要在每個 schema 的字串欄位加自訂型別，改動面更大，也容易漏掉新欄位，不比 middleware 好。
- **只在資料庫錯誤處理層處理**：攔截 `sqlalchemy.exc.DataError`（NUL）與 `UnicodeEncodeError`（孤立代理字元）轉成 422。這樣最小，而且能涵蓋所有來源，包括下面三條 middleware 漏掉的路徑。但壞請求會先進 DbGate、開交易才失敗，也不能讓登入維持 401 並計入限流。
- **我的評估**：這個 middleware 實作正確、沒有破壞既有行為，風險不高於效益，**不需要退回**。建議再加上資料庫錯誤處理層作為兜底（細節 1），兩者互補。

### 測試與檢查
- **新測試在修改前會失敗**：在 scratch 複本拿掉 middleware、登入 Email 檢查、`ensure_valid_text`，並把空白集合改回 T37 的 7 個字元後，`test_input_sanitization.py` 與 `test_db_gate.py` 共 49 項中 **15 項失敗**。
- **既有斷言沒有弱化**：`test_db_gate.py` 只在 middleware 清單中加入新的一項。
- **結果**：

| 項目 | 結果 |
|---|---|
| 後端 `ruff check` | 通過 |
| 後端全套 | **972 passed、1 failed** |
| 前端 `tsc -b` | 通過 |
| 前端 `eslint` | 0 錯 8 警告（與前幾輪相同） |
| 前端 `vitest` | 51 檔、479 項全過 |
| 前端 `npm run build` | 成功 |

- **那 1 項失敗屬於 T45**：失敗的是 `test_report_image.py::test_report_image_generates_and_caches`（期望 `template_version` 為 `"2"`，實際為 `"3"`）。當時 T45 正在修改 `report_template.py`；稍後我單獨重跑 `test_report_image.py` 與 `test_input_sanitization.py`，**24 項全過**。與 T44 無關。

### 細節（不阻擋）
1. **三條路徑仍會回 500**（修改前也是 500，都要刻意構造）：
   - multipart 文字欄位：`POST /media` 的 `url` 含 NUL，因為 multipart 整個略過。
   - 超過 2 MiB 的 JSON：超出上限就不檢查。
   - UTF-16LE 編碼的 JSON 含 `\u0000`：沒有 BOM 時，UTF-16 的 NUL 位元組本身也是合法 UTF-8，middleware 解析失敗就放行；FastAPI 卻能辨識 UTF-16 並解析成功。

   建議加一個全域 exception handler，把 `sqlalchemy.exc.DataError`（NUL）與 `UnicodeEncodeError` 轉成 422 `invalid_characters` 作為兜底。
2. **UTF-16、UTF-32 編碼的合法 JSON 現在回 422**：修改前 FastAPI 會自動辨識並接受。瀏覽器與前端都送 UTF-8，實際不受影響。
3. **測試沒有涵蓋 middleware 的串流行為**：分段重播、超過 2 MiB 的直通、client 斷線、multipart 略過，以及 Content-Type 偽造。我以實測補上，建議補成測試。
4. **密碼欄位的放行不分路徑與深度**：任何端點、任何層級的 `password`／`current_password`／`new_password` 字串都不檢查。目前無害（只有上述 auth schema 有這些欄位，而且都自行檢查），但將來若有非帳號用途的同名欄位會漏掉。可考慮限定在最上層與相關路徑。
5. **query 中的無效 UTF-8 百分比編碼**（例如 `%ED%A0%80`）會被 `parse_qsl` 換成 U+FFFD 後放行，不是孤立代理字元，不會造成 500。但 `GET /games?status=任何非法值`（例如 `foo`）會因 Postgres enum 轉型失敗回 500，修改前就是如此，與 T44 無關。
6. **派工說明與實作不符**：派工寫「`LoginRateLimiter._normalize_email` 一致」，實際沒有修改。因為 Python `strip()` 本來就去掉這 29 個字元，結果仍一致，不需要修改；記錄下來避免誤會。
7. **`find_user_by_email` 的 fallback 查詢會全表掃描**（沿用 T37），users 表小，可接受。

### 執行方式與環境
- **暫存庫**：由 `scratchpad/t44/withdb.sh` 建立 4 個 `statscenter_rvt44_` 開頭的資料庫（實機、全套、「修改前會失敗」、單獨重跑各一），建立前確認不存在，結束都已刪除；在沒有 `.env` 的暫存目錄執行，不讀 `backend/.env`。
- **本機服務**：uvicorn 18944、Vite 15944，已關閉，沒有殘留行程或在聽的連接埠；scratch 複本已刪除。
- **其他限制**：沒有任何 git 寫入（也沒有 checkout golden），handoff 沒有新的 `__pycache__`。
- **golden 圖片**：結束時 `fixtures/golden/01_standard_7inning_game/scoreboard.png` 與 `06_walkoff_game/scoreboard.png` 為已修改；我跑的後端全套中的 `test_golden_dataset.py` 會重寫這兩張，T45 也有意更新它們，依指示只列出檔名、不還原。審查開始時 `fixtures/golden/10_reopen_correction_refinalize/expected.json` 為已修改，結束時已不在修改清單（推測是 T45 所為，與我無關）。


## T43 — 審查 2

- **審查結論**：**PASS**
- **發現**：嚴重 0、重要 0、細節 1（純記錄備查，不阻擋）
- **複審範圍**：
  - 必修 1 修正：`backend/app/api/invitations.py`（`revoke_invitation:148`、`accept_invitation:201`）、`backend/tests/test_invitation_records.py`（新增 2 項雙連線並發回歸測試）
  - 細節 1 修正：`frontend/src/utils/invitationStatus.ts`（新）、`frontend/src/components/TeamInvitationsCard.tsx`、`frontend/src/pages/MyTeamPage.tsx`、`frontend/src/pages/MyTeamPage.test.tsx`
  - 附註（T41 細節 1 修正）：`frontend/src/components/SeasonSettingsDialog.tsx`、`frontend/src/components/SeasonSettingsDialog.test.tsx`

### 複審項目逐項確認
1. **必修 1（撤銷與接受並發列鎖）— 通過**：
   - `revoke_invitation`（`backend/app/api/invitations.py:148`）已改為 `db.get(Invitation, invitation_id, with_for_update=True, populate_existing=True)`；`accept_invitation`（`invitations.py:201`）已改為 `.with_for_update().one_or_none()`。
   - **重跑 EXP 1a／1b（獨立雙連線腳本，暫存庫 `statscenter_rvt43b_race_20261220`，跑畢已刪）**：
     - **EXP 1a**（接受暫停於 `hash_password` → 撤銷到達）：`revoke_waited=True`、`accept=200`、`revoke=409`，最終資料庫 `status='accepted'`、`accepted_at IS NOT NULL`、`player.user_id == accepted_by_user_id`、`users=1`。嚴格二選一。
     - **EXP 1b**（撤銷取鎖後暫停 → 接受到達）：`accept_waited=True`、`revoke=204`、`accept=409`，最終資料庫 `status='revoked'`、`accepted_at IS NULL`、`accepted_by_user_id IS NULL`、`player.user_id IS NULL`、`users=0`。不再出現矛盾狀態。
   - **鎖順序與死結分析（涵蓋 `change_password`、`login`、`refresh`、`switch_league`）**：
     - 全域所有認證／邀請端點遵守單一嚴格有向無環順序：**`invitations (FOR UPDATE)` → `users (FOR SHARE / FOR UPDATE)` → `refresh_tokens`**。
       - `revoke_invitation`：僅鎖 `invitations (FOR UPDATE)`（不改 FK、不鎖 `users`）。
       - `accept_invitation`：`invitations (FOR UPDATE)` →（既有帳號）`users (FOR SHARE)`（`invitations.py:252`）→ `refresh_tokens (INSERT)`。
       - `login`（`auth.py:119`）、`refresh`（`auth.py:206` `_lock_token_owner`）、`switch_league`（`auth.py:264`）：`users (FOR SHARE)` → `refresh_tokens`。
       - `change_password`（`auth.py:321`）：`users (FOR UPDATE)` → `refresh_tokens (UPDATE)`，絕不碰 `invitations`。
     - **EXP 2（三方同時間並發實測：`accept_invitation`（既有跨聯盟帳號）＋ `revoke_invitation`（同邀請）＋ `change_password`（同帳號））**：三條執行緒以 `Barrier(3)` 同時送出，全數於時限內完成無死結，`statuses={'accept': 200, 'revoke': 409, 'chg_pw': 200}`，無 500、無雙勝。
   - **T38 先組回應再 `commit` 的順序未被破壞**：`invitations.py:278-286` 仍於 `db.commit()` 前呼叫 `create_access_token(..., token_version=account.token_version)` 組完 `body`，`commit` 後才 `set_refresh_cookie` 與回傳。
   - **拿掉鎖時新測試必敗驗證（EXP 3，記憶體內暫時 monkeypatch 關閉 `with_for_update`，未動 repo 檔）**：
     - `test_revoke_during_an_accept_waits_and_is_refused` 實測失敗（撤銷未等待直接回 `204` 而非 `409`）。
     - `test_accept_during_a_revoke_waits_and_is_refused` 實測失敗（接受未等待直接回 `200` 並簽發 token 而非 `409`）。
     - 證明 `test_invitation_records.py:250-283` 兩項新測試確實能抓到缺鎖回歸，且 `finally` 完整清理測試聯盟資料。
2. **細節 1（`MyTeamPage` 已過期顯示與共用函式）— 通過**：
   - `frontend/src/utils/invitationStatus.ts:4-6` 抽成共用函式 `invitationDisplayStatus(inv, now)`，當 `inv.status === "pending" && Date.parse(inv.expires_at) < now` 回傳 `"expired"`；`TeamInvitationsCard.tsx:45, 94` 與 `MyTeamPage.tsx:170` 均共用此函式，過期未撤銷顯示「已過期」且隱藏「撤銷」鈕。
   - `MyTeamPage.test.tsx:131-175` 新增回歸測試驗證過期列顯示「已過期」且無撤銷鈕、未過期列顯示「待接受」且可撤銷。
   - **時間基準確認**：兩處皆傳入 `invitationsQuery.dataUpdatedAt`（TanStack Query 資料更新當下的瀏覽器 UTC epoch 毫秒），與後端回傳的 UTC ISO 字串 `Date.parse(inv.expires_at)` 同為 UTC epoch 毫秒，無時區偏移問題且保持 React render 純粹性（細節記錄：以瀏覽器時鐘且固定於抓資料時間點判定，頁面久留跨過到期秒數須重新整理才會切換，屬合理設計取捨）。
3. **附註（T41 細節 1：`SeasonSettingsDialog` 小數位檢查）— 通過**：
   - `frontend/src/components/SeasonSettingsDialog.tsx:23-25, 78-85` 以 `hasMoreThanTwoDecimals(value)`（`Math.abs(value * 100 - Math.round(value * 100)) > 1e-9`）在呼叫 `updateSeason` 前阻擋超過兩位小數的輸入，分別提示「打擊門檻係數最多兩位小數。」、「投手門檻係數最多兩位小數。」且不發送 API；二位小數如 `0.29`、`1.15`、`2.15`、`99.99` 不受 IEEE-754 浮點誤差誤判。
   - `SeasonSettingsDialog.test.tsx:122-144` 新增測試涵蓋兩欄逾兩位小數被擋且未呼叫 API，修正為兩位小數後正常送出。

### 實跑指令與結果
- 後端 `cd backend && .venv/bin/ruff check app tests`：**All checks passed!**（0 錯誤）
- 後端全套 `pytest -q`（暫存庫 `statscenter_rvt43b_pytest_20261220`，結束已刪）：**972 passed, 1 failed**（`test_invitation_records.py` 全部通過）
  - 唯一失敗為 `tests/test_life_bl14.py::test_season_close_all_four_exceptions_unfinished_details_and_closed_reason`（`data_version: 1 != 0`），係並行進行中之 **T42 修正 1** 所致，非 T43／T45／T41。
- 前端檢查（全數通過）：
  - `cd frontend && npx tsc --noEmit`：**0 錯誤**
  - `cd frontend && npm run lint`：**0 錯誤**（6 warnings）
  - `cd frontend && npm test`：**51 test files / 481 passed, 0 failed**（含 `MyTeamPage.test.tsx` 2 項、`TeamInvitationsCard.test.tsx` 4 項、`SeasonSettingsDialog.test.tsx` 6 項）
  - `cd frontend && npx vite build`：**通過（2.63s）**
- 獨立並發與鎖驗證（`statscenter_rvt43b_race_20261220`，結束已刪）：EXP 1a、1b、EXP 2 三方並發、EXP 3 關鎖必敗全數通過。

### 細節（非必修 1）
1. **`frontend/src/utils/invitationStatus.ts:4-6`**：到期判斷以 `invitationsQuery.dataUpdatedAt`（瀏覽器 UTC 時間、抓取資料當下）為準；若使用者本機時鐘嚴重偏差，或頁面停開跨過到期瞬間未重抓，畫面狀態可能與伺服器有些許時間差（實際按撤銷或接受仍由後端裁決，無安全或資料風險）。

### 執行方式與環境
- 暫存庫 `statscenter_rvt43b_pytest_20261220`、`statscenter_rvt43b_race_20261220` 結束均已刪除（`psql -lqt` 確認無殘留）；未讀 `backend/.env`、未連正式環境、未執行任何 git 寫入或 `git checkout`。

## T45 — 審查 2

- **審查結論**：**PASS**
- **發現**：嚴重 0、重要 0、細節 0
- **複審範圍**：確認撤回範本版本號升版後之差異乾淨度與既有測試回復。

### 複審項目逐項確認
1. **三處撤回版本號升版與 `f77e733` 完全一致 — 通過**：
   - `backend/app/services/report_template.py:33`：`TEMPLATE_VERSION = "2"` 已還原，整檔對 `f77e733` 的 `git diff` 物件雜湊為 `c3dd68a`，與審查 1 通過之版面改動逐行完全一致（僅 `.pitcher-cards`、`.team-group`、`.team-label`、`.highlight-section`、`.mvp-box` 及 HTML 兩隊分組，無任何版本號或額外改動）。
   - `git diff f77e733 -- fixtures/golden/10_reopen_correction_refinalize/expected.json`：**空**（完全與 `f77e733` 相同）。
   - `git diff f77e733 -- backend/tests/test_report_image.py`：**空**（完全與 `f77e733` 相同）。
2. **`fixtures/` 狀態與新版面確認 — 通過**：
   - `git status --short fixtures/` 僅剩 2 檔修改：
     - `fixtures/golden/01_standard_7inning_game/scoreboard.png`（sha1 `180885a4626c9f68505008d8a8edc2cf5c3451b7`）
     - `fixtures/golden/06_walkoff_game/scoreboard.png`（sha1 `be57c630c7ff9b567f2a295c2f34062a9172dd45`）
   - 兩張圖之雜湊與審查 1 逐像素驗證通過（`diffPx=0`）之 T45 新版面完全一致，本次 `pytest` 重跑 `test_golden_dataset.py` 後仍維持相同位元組（未執行 `git checkout`）。

### 實跑指令與結果
- 後端 `cd backend && .venv/bin/ruff check app tests`：**All checks passed!**（0 錯誤）
- 後端全套 `pytest -q`（同上方 `statscenter_rvt43b_pytest_20261220`，結束已刪）：**972 passed, 1 failed** — `tests/test_report_image.py`（5 項）、`tests/test_report_image_pregen.py`、`tests/test_public_api.py`、`tests/test_golden_dataset.py`（13 項）**全數通過**；唯一失敗 `tests/test_life_bl14.py::test_season_close_all_four_exceptions_unfinished_details_and_closed_reason` 屬並行進行中之 **T42 修正 1**，非 T45。
- 審查 1 所列公開戰報頁快取副作用因撤回升版已一併消除；無新增必修或細節。

## T42 — 審查 2

**結果：PASS。無必修，細節 4 項（都是修改前就存在，或非常輕微）。**

第一輪的必修已修好：「手動新增賽程」在 375、768、1320px 都能看到並操作所有欄位，實際新增、填寫、選兩隊、移除中間列並送出，賽程都正確建立。細節 1 到 4 也都修好；第一輪通過的項目（重開修訂流程、進行中狀態）重測沒有被改壞。

本輪沒有參考 coder 自述的截圖，全部自行實測。工作目錄同時有 T41、T43、T44、T45（已通過）與進行中的 T46，不在範圍。

### 必修複審：手動新增賽程（本機 Playwright，三種寬度）
- **版面**：
  - 375px 每列一欄、768px 兩欄、1320px 三欄，每個欄位都有看得見的標籤。
  - 三種寬度整頁都沒有溢出；第一輪被裁掉的先攻／後攻選單都完整顯示。
- **操作流程**（每種寬度各做一次）：
  - 按兩次「+ 新增一列」，三列逐欄填寫：場次、日期（輸入後按 Enter）、時間、場地、先攻、後攻（從下拉選隊）。
  - 按「移除第 2 列」後，原第 3 列的六個欄位完整移到第 2 列（包括日期、時間與兩個隊伍下拉的顯示），沒有錯位；剩兩列時沒有「移除第 3 列」。
  - 按「全部建立」，畫面顯示「已建立 2 場比賽。」。用 API 確認建立的 6 場（每種寬度 2 場）日期、時間、場地、客隊、主隊都與輸入一致，被移除的那列沒有建立。
- **標籤關聯與鍵盤**：
  - 每個 `<label>` 的 `for` 都指向對應欄位；無障礙名稱為「第 N 列場次」「第 N 列先攻（客隊）」等，多列時不會混淆，而且名稱包含畫面上的標籤文字。
  - Tab 順序依序為：場次 → 行事曆按鈕 → 日期 → 時間 → 場地 → 先攻 → 後攻 → 下一列的「移除」→ 下一列場次，符合畫面順序。
- **錯誤訊息**：第 1 列合法、第 2 列主客同隊、第 3 列只填場次。實際送出兩個請求（201、422），畫面顯示「主隊與客隊不能是同一隊。（已成功建立 1 場）」。這段送出邏輯與 HEAD 完全相同（本輪只改版面），所以錯誤一直都不標示是哪一列（細節 1）。
- **原有功能**：場次、日期、時間、場地、先攻、後攻六欄，以及新增列、全部建立、跳過未填完的列，都與原本的橫表相同；新增的只有每列的「移除」按鈕。

### 細節複審
- **細節 1：公開頁**。375、768、1320px 的 `/p/<slug>` 與 `/p/<slug>/reports` 整頁溢出都是 0（第一輪 375px 溢出 614px）。戰績表與個人排行榜各自在 `overflow-x: auto` 的容器內捲動（375px：508/341、858/341）。把戰績表往右捲 170px 後，隊名欄仍固定在卡片左側，背景為不透明白色，截圖確認不透底。
- **細節 2：「進行中」判斷**。
  - 新增 `utils/gameStatus.ts` 的 `effectiveGameStatus`，`StatusBadge` 與 `seasonCodes.unfinishedGameStatus` 共用。
  - 後端 `CloseUnfinishedGameOut` 新增 `data_version: int = 0`，`seasons.py`／`admin.py` 會填入。這是新增欄位，不影響既有的 API 使用者；內容只是版本號，不含私人資料。
  - `test_life_bl14.py` 的明細斷言把 `data_version` 加進比對的 dict，並新增「`data_version=2` 時會帶出」的斷言，**原有斷言都保留**。`SeasonCloseSection.test.tsx` 新增「scheduled 且 `data_version>0` 顯示進行中」的測試。
  - 野球人生測試中「不可出現負面字」的防護沒有變動。
  - 實測：有逐局比分的未開賽比賽在列表和 Boxscore 都顯示「進行中」，純賽程顯示「未開賽」。
- **細節 3：到期日**。`MyTeamPage`、`InvitationLinkDialog`、`TeamInvitationsCard` 都改用 `formatTaipeiDate`。第一輪已實測 `2026-12-27T16:30Z` 會顯示 `2026-12-28`，在任何瀏覽器時區都一樣。
- **細節 4：`formatDate`**。
  - 無效輸入改回「—」，並檢查純日期是否真的存在（`2026-02-30` 回「—」）；合法的純日期仍直接補零，不經過時區轉換。
  - **回歸檢查**：只有 `cardCodes.gameDateText` 直接呼叫 `formatDate`，它的輸入都來自後端的 `game_date`。唯一可能傳入非日期的是成長曲線最右端的 `gameDateText(last.label)`：只有創角點時 label 會是「創角時」，但那種情況整張圖不會顯示（`games === 0` 時改顯示說明文字），所以不會出現「—」。其他地方都是 `formatTaipeiDate`／`formatTaipeiDateTime`，傳入的是 ISO 時間。

### 第一輪通過的項目沒有被改壞（重測）
- **Boxscore 重開修訂**：
  - 空白原因時顯示錯誤，0 次請求；按取消會關閉；再開時原因欄已清空。
  - 版本衝突時顯示「資料已被其他人更新…」。
  - 成功時送出 `{"reason":"補登四壞","data_version":10}`，比賽變成 `reopened`；全程沒有原生對話框。
- **用詞、日期、計分輸入格**：本輪沒有改動這些檔案的相關部分。前端 vitest 全過，涵蓋第一輪的字詞與日期斷言。

### 測試與檢查
- `SchedulePage.test.tsx` 新增「新增與移除列、每欄都可用標籤找到」的測試，沒有刪除任何既有斷言。

| 項目 | 結果 |
|---|---|
| 後端 `ruff check` | 通過 |
| 後端全套 | **984 passed** |
| 前端 `tsc -b` | 通過 |
| 前端 `eslint` | 0 錯 8 警告（與前幾輪相同） |
| 前端 `vitest` | 51 檔、481 項全過 |
| 前端 `npm run build` | 成功 |

### 細節（不阻擋）
1. **手動新增賽程送出失敗時**（邏輯與 HEAD 相同）：錯誤不標示是哪一列；已成功建立的列仍留在表單中，直接再按一次「全部建立」會重複建立那幾場。可以在失敗時移除已建立的列，或在訊息中寫出第幾列。
2. **沒填完的列會被靜默跳過**（與 HEAD 相同）：例如只填場次的列，不會有任何提示。
3. **用詞不一致**：每列標題寫「第 N 場」，移除按鈕與欄位的無障礙名稱寫「第 N 列」。
4. **公開頁的個人排行榜**可以在容器內橫向捲動，但球員欄沒有 sticky（不在這次要求內）。

### 執行方式與環境
- **暫存庫**：由 `scratchpad/t42b/withdb.sh` 建立 2 個 `statscenter_rvt42b_` 開頭的資料庫（實機、全套各一），建立前確認不存在，結束都已刪除。產生腳本時曾因字串替換多出一個字母（`rvt42bb`），**在建立任何資料庫之前**就已更正。在沒有 `.env` 的暫存目錄執行，不讀 `backend/.env`。
- **本機服務**：uvicorn 18946、Vite 15946，已關閉，沒有殘留行程或在聽的連接埠。
- **其他限制**：沒有任何 git 寫入，handoff 沒有新的 `__pycache__`。
- **golden 圖片**：`fixtures/golden/01_standard_7inning_game/scoreboard.png` 與 `06_walkoff_game/scoreboard.png` 為已修改（T45 有意修改；我跑的後端全套也會重寫這兩張），依指示不還原。
- **截圖**：`/private/tmp/claude-501/s/169030549867/scratchpad/t42b/shots/`（`manual_*`、`manual_error_375`、`public_*`、`reopen_*`）。


## T46 — 審查 1

- **審查結論**：**PASS**
- **發現**：嚴重 0、重要 0、細節 2（非必修，記錄備查）
- **審查範圍**（基準 commit `f77e733`，建立於已 PASS 的 T44 之上）：
  - `backend/app/core/text_validation.py`（新增檔尾第 217–264 行全域 exception handler；原 T44 middleware 程式第 1–215 行未改）
  - `backend/app/main.py`（第 69–70 行註冊 `DataError` 與 `UnicodeEncodeError` handler）
  - `backend/app/api/games.py`（第 96、104 行：`GET /games` `status` 查詢參數於驗證層檢查）
  - `backend/tests/test_invalid_text_fallback.py`（新檔，11 項測試）
  - 無 migration（`git status --short backend/app/migrations/` 為空）。

### 實跑指令與結果
1. **後端靜態檢查**：`cd backend && .venv/bin/ruff check app tests` → **All checks passed!**（0 錯誤）
2. **後端完整測試**：於本次新建之專屬暫存庫 `statscenter_rvt46_pytest_20261220`（`STORAGE_BACKEND=local` + 暫存 `MEDIA_LOCAL_DIR`）執行 `.venv/bin/pytest -q` → **984 passed, 0 failed**（含 `test_invalid_text_fallback.py` 11 項全過；完畢已 `DROP DATABASE`）。
   - **Golden PNG 狀態（未執行 `git checkout`）**：`git status --short fixtures/` 仍為 T45 有意更新的 2 檔（`fixtures/golden/01_standard_7inning_game/scoreboard.png`、`fixtures/golden/06_walkoff_game/scoreboard.png`，sha1 與測試前完全一致）。
3. **獨立實驗驗證（暫存庫 `statscenter_rvt46_exp_20261220`，使用真實 `SessionLocal`/`engine`/`DbGate`，結束已刪）**：
   - **EXP 1（三條路徑改前 500 vs 改後 422、資料未寫入、CORS 與日誌）**：
     - 記憶體內移除兩支 T46 handler 對照實測：multipart 文字欄位含 NUL（`POST /api/v1/media`）、超過 2 MiB JSON 含 `\u0000`／`\ud800`（`PATCH /api/v1/teams/{id}`）、UTF-16LE JSON 含 `\u0000`／`\ud800` → **5 項改前全為 `500`**。
     - 啟用 T46 handler 後重跑：**5 項改後全為 `422`** 且回應一致為 `{"detail": "input contains invalid characters", "code": "invalid_characters"}`；帶允許來源 `Origin` 時正確回傳 `access-control-allow-origin`；資料庫 `media_cnt=0`、`team.name='原始隊名'`（未寫入）；`app.core.text_validation` 記錄 5 筆 `WARNING`（含 method 與 path，不外洩輸入內容／PII）；結束時 `idle in transaction=0`、`engine.pool.checkedout()=0`、`db_gate.in_use=0`。
   - **EXP 2（多寫入交易 rollback、真實 PG `22021`/`22003`、`StreamingResponse`、`BackgroundTasks`）**：
     - **EXP 2a（多筆寫入 rollback）**：先 `flush` 一筆合法球隊再寫入含 NUL 球隊觸發 422 → 兩筆全數回滾（`leaked=0`），`pool.checkedout()=0`、`db_gate.in_use=0`。
     - **EXP 2b（真實 PG 伺服器端 SQLSTATE `22021`）**：`SELECT convert_from(E'\\xff'::bytea, 'UTF8')` → 正確轉為 `422 invalid_characters`。
     - **EXP 2c（真實 PG 非字元 `DataError`，SQLSTATE `22003` 整數溢位）**：`SELECT (99999999999999999999999::integer)` → 維持 `500`（未被誤轉 422），且 `pool.checkedout()=0`、`db_gate.in_use=0`。
     - **EXP 2d（`StreamingResponse` 中途失敗）**：已送出 `chunk1`（`response_started=True`）後拋出 NUL `DataError` → Starlette 不會把已開始的 `200` 串流硬改寫成 422 JSON，例外正常中斷串流，結束後 `pool.checkedout()=0`、`db_gate.in_use=0`。（另盤點全站 4 處 `StreamingResponse` — `exports.py`、`games.py`、`schedule_import.py`、`roster_import.py` — 皆先於記憶體組完整個 `BytesIO` 才建立串流，實際不會在串流中查詢資料庫。）
     - **EXP 2e（`BackgroundTasks` 失敗）**：回應 `200` 後背景工作拋出 NUL `DataError` → 不影響已送出之 `200`、不被誤裝成 422，例外照常紀錄／上拋（既有唯一背景工作 `generate_report_image_job` 本身亦已 `try/except` 紀錄），結束後 `pool.checkedout()=0`、`db_gate.in_use=0`。
   - **EXP 3（`GET /games?status=` 與資料庫 `pg_enum` 比對及邊界值）**：
     - 直接查詢遷移後資料庫 `pg_enum`（`typname='game_status'`），與 `game_status_enum.enums` 集合完全相等（7 值：`scheduled`, `in_progress`, `final`, `reopened`, `postponed`, `cancelled`, `void`）。
     - 邊界值實測：`"foo"`、`""`、`"FINAL"`、**`"final\n"`**（確認 Pydantic v2 Rust regex 不會被 Python `re` 的 `$` 容忍尾換行坑到）、`"final "`、`" final"`、`"final\x00"` 全數回 `422`；7 個合法值與不帶 `status` 全數回 `200`。
     - 前端盤點：`frontend/src/api/client.ts:388-395`（`fetchGames`）與 `GamesListPage.tsx:39` 目前呼叫不傳 `status` 或只傳合法狀態，不受影響。

### 驗收條件與關鍵風險評估
1. **分類精準度（不遮蔽 bug、不過窄）**：
   - `is_invalid_text_db_error`（`text_validation.py:235-244`）只放行兩類：(a) SQLSTATE `22021`（`character_not_in_repertoire`）與 `22P05`（`untranslatable_character`），(b) `sqlstate is None and isinstance(orig, psycopg.DataError) and "cannot contain NUL (0x00) bytes" in str(orig)`。其他所有 `DataError`（如 enum `22P02`、整數溢位 `22003`、字串過長 `22001`、日期格式 `22007`、除以零 `22012`）皆 re-raise 維持 500。
   - `is_invalid_text_encode_error`（`text_validation.py:247-250`）只放行 UTF-8 編碼遇 `surrogates not allowed`（孤立代理字元）；`latin-1`／其他編碼或不同 reason 皆 re-raise 維持 500。
2. **版本與語系相依性（含 Supabase 正式環境）**：
   - SQLSTATE `22021`/`22P05` 為 PostgreSQL 標準碼，不受 Postgres／Supabase 版本或 `lc_messages` 語系影響。
   - `_PSYCOPG_NUL_MESSAGE` 來自 `psycopg` 3.3.4 客戶端 `_StrDumper.dump`（`psycopg/types/string.py:52`，本環境 `psycopg.pq.__impl__ == "binary"` 實測相同訊息），在送往伺服器前即於 Python/C 驅動層拋出，不受 Postgres／Supabase 伺服器版本或語系影響；即便未來 psycopg 改寫該英文訊息，條件回 `False` 後 re-raise **安全退回 500**，絕不誤把無關錯誤偽裝成 422。
   - `UnicodeEncodeError` 的 `"surrogates not allowed"` 為 CPython 內建 UTF-8 編碼器固定字串，不受語系影響。
3. **交易、連線池、`DbGate`、CORS、`LifeNoStoreMiddleware`**：
   - `main.py` 疊層順序由外到內為 `ServerErrorMiddleware → LifeNoStoreMiddleware → CORSMiddleware → RejectInvalidTextMiddleware → DbGateMiddleware → ExceptionMiddleware → Router`。
   - 請求失敗時 FastAPI 先透過 `get_db()` 的 `finally: db.close()` 回滾交易並歸還連線，再進 `ExceptionMiddleware` 產生 422 回應，往外依序經過 `DbGateMiddleware`（`finally: gate.release()`）、`CORSMiddleware`（補 CORS 標頭）、`LifeNoStoreMiddleware`（`/api/v1/life` 補 `Cache-Control: private, no-store`）。全數實測驗證無洩漏。
4. **日誌除錯能力**：
   - 轉為 422 時以 `_log.warning("invalid characters reached the database: %s %s", request.method, request.url.path)` 記錄，足供追蹤端點且不記錄惡意／敏感內容；未辨識的錯誤 re-raise 由伺服器照常記錄完整 traceback。

### 細節（非必修 2）
1. **`backend/tests/test_invalid_text_fallback.py:115`**：`test_other_data_errors_stay_500` 目前用 `PATCH /api/v1/teams/{id}` 帶 `{"status": "foo"}` 觸發非字元 `DataError` 驗證維持 500；並行進行中的 T47 若將 `TeamUpdate.status` 改於 schema 層驗證 422，此測試需改用其他非字元 `DataError`（例如整數溢位或改打單元／暫時路由）以免被 T47 影響（提醒備查，不屬 T46 問題）。
2. **`backend/app/api/games.py:96, 104`**：`_GAME_STATUS_PATTERN` 用 `pattern=f"^({'|'.join(game_status_enum.enums)})$"`；目前 Pydantic v2 預設 Rust `regex` 實測可安全拒絕 `"final\n"`，且 7 個 enum 值皆無 regex 特殊字元，運作正確。日後若新增含特殊字元的 enum 值或切 `regex_engine="python-re"`，改用 `Literal[...]` 或 `re.escape` + `\Z` 會更免疫（現況安全，不需為此修改）。

### 執行方式與環境
- 暫存庫 `statscenter_rvt46_pytest_20261220`、`statscenter_rvt46_exp_20261220` 結束均已刪除（`psql -lqt` 確認無殘留）；未讀 `backend/.env`、未連正式環境、未執行任何 git 寫入或 `git checkout`。

## T48 — 審查 1

**結果：FAIL。必修 2 項，細節 4 項。**

改動的大方向正確，以下都實測過：
- 正常情況下部分失敗後再按一次，不會重複建立。
- 只填一部分的列會提示缺少哪些欄位；全空白時提示至少填一列。
- `key` 改用 id 後，各輸入元件的狀態正確。
- 401 會自動更新 token 後重送。
- 送出中無法重複按鈕。

但有兩個錯誤行為：
- **錯誤訊息的列號，與成功列移除後畫面上重新編號的列號對不上**，會讓使用者改錯列。
- **送出期間表單仍可編輯**：送出中移除的列仍會被建立，送出中做的修改會被丟掉。

範圍：只有 `frontend/src/pages/SchedulePage.tsx` 與 `SchedulePage.test.tsx`（`git status` 確認），後端未改。工作目錄同時有 T46（審查中）與 T47（進行中），不在範圍。

### 必修
1. **錯誤訊息的列號是送出前的編號，成功的列移除後畫面重新編號，兩者對不上**（`handleSubmitManual`：`rowNumber = i + 1` 依送出時的位置產生，之後 `setRows` 濾掉成功的列，卡片標題與欄位名稱用新的 `i + 1`）。
   - **實測 1**（375、1320px 結果相同）：第 1 列合法、第 2 列主客同隊、第 3 列合法、第 4 列只填場次、第 5 列空白。送出後畫面剩 3 列：原第 2 列變成**第 1 列**，原第 4 列變成**第 2 列**，外加空白列。錯誤區塊卻寫：
     - 「第 2 列：主隊與客隊不能是同一隊。」——現在的第 2 列是只填場次的那列。
     - 「第 4 列：尚未填完…」——畫面上沒有第 4 列。
   - **實測 2**：三列中第 2 列失敗，畫面只剩一列（標題「第 1 列」），錯誤仍寫「第 2 列：主隊與客隊不能是同一隊。」（截圖 `single_error_375.png`）。網路錯誤的情況也一樣。
   - **影響**：這正是 T48 要解決的「錯誤要對應到正確的列」，現在反而會引導使用者去改錯的列。`SchedulePage.test.tsx` 第 297–300、346–348 行斷言的正是這個不一致的結果（成功列移除後仍寫原列號）。
   - **建議**：以列的 `id` 記錄錯誤，在對應的列卡片內直接顯示（例如卡片標題旁），或在設定新的列清單後依 `id` 換算成新列號再組訊息；同時更新測試斷言。

2. **送出期間表單仍可編輯，移除的列照樣建立、修改被丟棄**（迴圈用的是送出當下的 `rows`，按鈕與輸入框在送出中沒有停用）。
   - **實測**（每個 `POST /games` 延遲 1.5 秒，模擬慢速網路）：4 列送出後，在「建立中…」期間把第 4 列場次改成「E-4改過」、按「移除第 3 列」、再新增一列。
     - 結果送出的仍是 `E-1`～`E-4`，**被移除的 E-3 也建立了**。
     - E-4 用的是修改前的值，使用者的修改隨著該列被移除而消失。
     - 新增的空白列有保留。
   - **影響**：使用者以為已移除或已修改，實際建立的是另一份資料。正式環境每個請求約數百毫秒，列數多時送出會持續好幾秒，這種操作並不罕見。
   - **建議**：送出中停用整個表單（例如用 `<fieldset disabled>` 包住各列，以及新增、移除按鈕），送出結束再開放。

### 其他驗證項目
- **部分失敗後再送一次**：修正同隊那列、移除只填場次的列後再送，只建立那一列，**沒有重複**（375、1320px 各一次）。
- **網路錯誤**（請求未到伺服器，用 `route.abort` 模擬）：該列保留，訊息「建立賽程失敗，請檢查網路連線後再試。」，其他列照常建立。
- **回應遺失但後端已建立**（用 `route.fetch()` 送到伺服器後中斷連線）：該列保留並顯示同樣的網路錯誤訊息，再按一次就**重複建立**（`C2-2` 出現兩次）。後端建立比賽沒有冪等鍵，`code` 也沒有唯一限制，前端無法分辨（細節 1）。
- **401 過期**：前端自動呼叫 `/auth/refresh` 後重送，三列都建立，沒有重複、沒有錯誤訊息。
- **送出中重複點擊**：按鈕變成「建立中…」且無法點擊，不會重複送出；`handleSubmitManual` 開頭也有 `manualSubmitting` 檢查。
- **一列失敗後繼續送其餘列**：各列互相獨立，繼續送出是合理的，成功的列也會明確列出；但必須先修好必修 1，否則剩餘列的對應會錯。
- **成功與錯誤同時顯示**：錯誤區塊在上（兩則以上用 Banner，標題「以下 N 列尚未建立，請修正後再送出：」，逐列列出），成功訊息「已建立 N 場比賽，已自表單移除。」在下，兩者都看得到。
- **key 改用 id**：部分成功後剩下的列，六個欄位（包括日期、時間元件與兩個隊伍下拉的顯示）都是該列原本的值，沒有錯位。
- **無障礙**：多則錯誤的外層是 `role="alert"`，單則錯誤用 `FormError`（也是 alert），會被報讀。送出後焦點留在「全部建立」按鈕（見細節 3）。
- **T42 審查 2 通過的版面**：375px 一欄、1320px 三欄，所有欄位可操作，整頁不溢出；標籤與 Tab 順序不變。

### 測試與檢查
- 新增的測試涵蓋部分成功、只填一部分的列、全部空白等情況，但如必修 1 所述，列號的斷言鎖住了錯誤的行為。

| 項目 | 結果 |
|---|---|
| 前端 `tsc -b` | 通過 |
| 前端 `eslint` | 0 錯 8 警告（與前幾輪相同） |
| 前端 `vitest` | 51 檔、483 項全過 |
| 前端 `npm run build` | 成功 |
| 後端全套 | **990 passed、1 failed** |

- **後端那 1 項失敗屬於 T46**：失敗的是 `test_invalid_text_fallback.py::test_other_data_errors_stay_500`（期望 500，實際 422）。這是 T46 的測試檔，在我執行期間被修改（mtime 00:57）；稍後單獨重跑該檔 **11 項全過**。T48 沒有改後端。

### 細節（不阻擋）
1. **回應遺失時重送會重複建立**：這需要後端支援（冪等鍵或唯一的 `code`）才能根本解決。前端至少可以在網路錯誤時改寫訊息，例如「連線中斷，這場可能已經建立，請先到比賽列表確認再重送」，避免使用者直接重按。
2. **錯誤訊息在下一次送出時才清除**：修改欄位時不會清除，可能看到已修正列的舊錯誤。
3. **送出後焦點留在按鈕上**：可以把焦點移到錯誤區塊（或第一個出錯的列），鍵盤使用者比較好找到要修正的地方。
4. **列 id 用模組層級的遞增計數器**（`nextManualRowId`）：單頁使用沒有問題；若同頁出現多個表單實例也不會衝突，記錄即可。

### 執行方式與環境
- **暫存庫**：由 `scratchpad/t48/withdb.sh` 建立 3 個 `statscenter_rvt48_` 開頭的資料庫（實機、全套、單獨重跑各一），建立前確認不存在，結束都已刪除；在沒有 `.env` 的暫存目錄執行，不讀 `backend/.env`。
- **本機服務**：uvicorn 18948、Vite 15948，已關閉，沒有殘留行程或在聽的連接埠。
- **其他限制**：沒有任何 git 寫入，handoff 沒有新的 `__pycache__`。
- **golden 圖片**：`fixtures/golden/01_standard_7inning_game/scoreboard.png` 與 `06_walkoff_game/scoreboard.png` 為已修改（T45 有意修改；我跑的後端全套也會重寫），依指示不還原。
- **截圖**：`/private/tmp/claude-501/s/169030549867/scratchpad/t48/shots/`（`partial_375`、`partial_1320`、`single_error_375`）。


## T47 — 審查 1

- **審查結論**：**PASS**
- **發現**：嚴重 0、重要 0、細節 1（純記錄備查，不屬 T47 範圍）
- **審查範圍**（基準 commit `f77e733`）：
  - 新增：`backend/app/schemas/enum_fields.py`、`backend/tests/test_enum_body_fields.py`
  - 修改：`backend/app/schemas/team.py`、`media.py`、`league.py`、`position.py`、`game.py`、`player.py`（僅 6 個請求輸入欄位）；`backend/tests/test_invalid_text_fallback.py`（更新 `test_other_data_errors_stay_500`）
  - 確認未改端點、未改 T46 handler、無 migration（`git status --short backend/app/migrations/` 為空）。

### 實跑指令與結果
1. **後端靜態檢查**：`cd backend && .venv/bin/ruff check app tests` → **All checks passed!**（0 錯誤）
2. **後端完整測試**：於本次新建之專屬暫存庫 `statscenter_rvt47_pytest_20261220`（`STORAGE_BACKEND=local` + 暫存 `MEDIA_LOCAL_DIR`）執行 `.venv/bin/pytest -q` → **991 passed, 0 failed**（含 `test_enum_body_fields.py` 7 項與更新後的 `test_invalid_text_fallback.py` 11 項全過；完畢已 `DROP DATABASE`）。
   - **Golden PNG 狀態（未執行 `git checkout`）**：`git status --short fixtures/` 仍為 T45 有意更新之 `01` 與 `06` `scoreboard.png`（sha1 與測試前完全一致）。
3. **前端測試**：`cd frontend && npm test` → **51 test files / 483 passed, 0 failed**。
4. **獨立盤點與實測（暫存庫 `statscenter_rvt47_exp_20261220`，結束已刪）**：
   - **全站 PostgreSQL ENUM 欄位盤點（9 個 ENUM 型別／15 個資料表欄位，對照 OpenAPI 全部 91 條路由、174 個 schema）— 零遺漏**：
     - `entity_status_enum`（`active`/`inactive`）：`League.status`、`Team.status`、`Position.status`、`Media.status` 四處 JSON 輸入全由 T47 收斂；`User.status`、`LeagueMembership.status`、`RosterChangeRequest.status` 無 JSON 輸入點。
     - `sport_type_enum`（`baseball`/`softball`）：`LeagueCreate.sport` 原本已為 `Literal["baseball", "softball"]`；`LeagueUpdate` 不可改 `sport`。
     - `game_status_enum`（7 值）：`PATCH /games/{id}` 由 T47 收斂、`GET /games?status=` 已由 T46 收斂；`schedule_import` 不寫入 `status`（用預設 `scheduled`）。
     - `player_title_enum`（4 值）：`POST /teams/{id}/players` 由 T47 收斂；`roster_import` 已於 `services/roster_import.py:162-171` 驗證。
     - `media_type_enum`（3 值）：`POST /media`（multipart）已於 `api/media.py:76-77` 驗證回 422。
     - `player_status_enum`、`user_role_enum`、`invitation_status_enum`：皆僅由伺服器端設定，無 JSON 輸入點；`pitch_decision_enum` 未於任何模型使用。
     - 野球人生（`app/life/models.py`）全用 `TEXT` 加 `CHECK`（無 PG ENUM）；公開端點全為 `GET`；`batting`/`pitching`/`innings`/`lineups`/`team-totals` 批次寫入皆無 ENUM 欄位。
   - **DB `pg_enum` 一致性**：直接查詢遷移後資料庫 `pg_enum`，`entity_status`、`game_status`、`player_title` 三組值與 `EntityStatus`、`GameStatus`、`PlayerTitle` 集合完全一致。
   - **既有邊界行為與非字串輸入實測**：
     - 4 個可選 PATCH 省略 `status` 維持 200；`MediaStatusUpdate`（非空）省略或傳 `null` 回 422。
     - `POST /teams/{id}/players`：`title` 省略／`null`／`""` 全數 201 且為 `"member"`；`" "`、`"MEMBER"`、`"coach "`、`123`、`true`、`[]` 全數 422。
     - `PATCH /games/{id}`：送 `status="final"` 仍進端點回 `422 invalid_input`（`"use POST /games/{id}/finalize to mark a game final"`）；對 `postponed` 比賽送 `status="scheduled"` 仍回 `409 conflict`（既有鎖定規則未變）。
     - 其餘 5 端點傳 `123`/`true`/`[]` 全數 422。
   - **回應 schema（輸出）未收緊**：`TeamOut`、`MediaOut`、`LeagueOut`、`PositionOut`、`GameOut`、`PlayerOut` 之 `status`/`title` 均維持 `str`，既有資料序列化不受影響。
   - **前端相容與 422 中文訊息**：盤點前端全部呼叫點（`MediaWall.tsx:77` 送 `"active"`/`"inactive"`、`TeamRosterPage.tsx:49-56, 219` 送四種合法職稱、`LeaguesPage.tsx:105` 送 `public_enabled`、`BoxscorePage.tsx:166` 送 `mvp_roster_id`）皆合法；Pydantic 422 陣列經 `frontend/src/api/errorMessages.ts:163, 182`（`errorMessages.test.ts:46-50` 已涵蓋）統一顯示中文「輸入的資料格式不正確，請檢查後再試。」；`PATCH /games` 的 `final` 錯誤亦對應中文「請用「完賽」按鈕完成比賽。」（`errorMessages.ts:75`）。
   - **T46 測試調整確認**：`test_invalid_text_fallback.py:113-128`（`test_other_data_errors_stay_500`）改用暫時路由對真實資料庫執行 `SELECT 'foo'::game_status`，確實觸發真實 PG `InvalidTextRepresentation`（`22P02`）`DataError` 並走完整 FastAPI handler 堆疊驗證維持 `500`，有效且未弱化原驗證。

### 細節（非必修 1）
1. **既有非空欄位顯式傳 `null` 與 `CHECK` 欄位（非 T47 範圍，純記錄備查）**：
   - 本次刻意維持 `TeamUpdate`/`LeagueUpdate`/`PositionUpdate`/`GameUpdate` 的 `| None = None` 以保既有行為；其中 `LeagueUpdate` 與 `PositionUpdate` 的端點若收到顯式 `{"status": null}` 仍會觸發 NOT NULL `IntegrityError`（500，既有行為未變）。
   - `PlayerCreate.bats`／`throws` 對應資料表 `CHECK` 約束（非 PG ENUM），端點已有 `except IntegrityError` 轉為 409（`teams.py:233-237`），不會 500。

### 執行方式與環境
- 暫存庫 `statscenter_rvt47_pytest_20261220`、`statscenter_rvt47_exp_20261220` 結束均已刪除（`psql -lqt` 確認無殘留）；未讀 `backend/.env`、未連正式環境、未執行任何 git 寫入或 `git checkout`。

## T48 — 審查 2

**結果：PASS。無必修，細節 4 項。**

第一輪的兩項必修都已修好：
- 錯誤改以列 id 記錄，直接顯示在對應的列卡片內；彙總訊息的列號與畫面上重新編號後的列號一致。
- 送出期間 `fieldset` 停用，輸入、移除、新增都被擋下；即使用程式強制觸發事件，處理函式也會直接返回，列不會改變。

細節 1 到 3（連線錯誤訊息、修改時清除錯誤、焦點移動）也都做到了。

範圍：`git status` 確認 T48 只改 `SchedulePage.tsx` 與 `SchedulePage.test.tsx`。

### 必修 1 複審：列號（重做實測 1、實測 2）
- **實測 1**（375、1320px 結果相同）：第 1 列合法、第 2 列主客同隊、第 3 列合法、第 4 列只填場次、第 5 列空白。送出後建立 2 場，畫面剩 3 列：
  - **第 1 列**（同隊）卡片內顯示「主隊與客隊不能是同一隊。」。
  - **第 2 列**（只填場次）卡片內顯示「尚未填完（缺少日期、先攻（客隊）、後攻（主隊）），未建立。」。
  - 彙總寫「以下 2 列尚未建立…｜第 1 列：主隊與客隊不能是同一隊。｜第 2 列：尚未填完…」，**與畫面一致**。
  - 焦點移到第 1 列卡片（`role="group"`，名稱「第 1 列」）。
  - 每列的六個欄位都以 `aria-describedby` 指向該列的錯誤。
- **修改時清除錯誤**：改第 2 列場次後，該列錯誤消失，彙總只剩第 1 列。
- **移除列時清除錯誤**：再移除第 1 列，剩下的列重新編號，畫面上已沒有任何錯誤或彙總殘留。
- **實測 2 加網路與伺服器錯誤**（375px，六列：合法、同隊、回應遺失、500、502、逾時）：建立後畫面剩 5 列，第 1 到第 5 列卡片內各自顯示對應的錯誤，彙總列號一致：

| 情況 | 訊息 | 後端實際 |
|---|---|---|
| 同隊 | 主隊與客隊不能是同一隊。 | 未建立 |
| 回應遺失（`route.fetch` 後中斷） | 連線中斷，這一場可能已經建立，請先到比賽列表確認後再重送。 | **已建立** |
| 500 | 建立賽程失敗，請稍後再試。 | 已建立（模擬） |
| 502 | 建立賽程失敗，請稍後再試。 | 已建立（模擬） |
| 逾時（`route.abort("timedout")`） | 連線中斷，這一場可能已經建立… | 未送到 |

  連線類錯誤（回應遺失、逾時）都歸到新的提醒訊息；5xx 則見細節 1。

### 必修 2 複審：送出中的操作（慢速網路）
- **測法說明**：第一輪我在 Playwright 的 route handler 裡用 `time.sleep` 延遲，同步 API 會因此暫停其他操作，所以我的動作其實落在兩個請求之間（仍在送出中，第一輪的結論不受影響）。這輪改在瀏覽器端包一層 `fetch`，讓每個 `POST /games` 延遲 1.5 秒，確保動作發生在請求進行中。
- **結果**（4 列，在第一個請求進行中操作）：
  - `fieldset.disabled` 為 true。
  - 填寫第 4 列、點「移除第 3 列」：Playwright 判定元件停用，無法操作。
  - 以 `dispatch_event` 強制觸發「移除第 3 列」與「+ 新增一列」：事件有送出，但處理函式直接返回，列數仍是 4。「+ 新增一列」用的是 `aria-disabled="true"`，加上 `addRow` 開頭的檢查。
  - 用鍵盤在第 4 列打字：值沒有改變。
  - 送出的是 `S-1`～`S-4` 共 4 次，沒有重複；全部成功後表單只剩一列空白。
- **回應遺失**：該列保留，並顯示「這一場可能已經建立，請先到比賽列表確認」，使用者被明確提醒不要直接重送。冪等性本身仍需後端支援，屬已知限制。

### 其他確認
- **切換目標賽季**：先產生兩列的錯誤，再切到 2027 賽季，列內錯誤與彙總都清除，填寫的內容保留。
- **多個 `role="alert"`**：見細節 2。
- **第一輪通過的項目**：部分失敗後再送一次不重複；401 自動更新 token 後重送；重複點擊被擋；key 改用 id 後欄位狀態正確。本輪的實測流程都重新走過，結果相同。
- **T42 版面**：375px 一欄、1320px 三欄，整頁不溢出，所有欄位可操作（上述實測皆在這兩種寬度完成）。

### 測試與檢查
- `SchedulePage.test.tsx` 共 10 項：第一輪鎖住錯誤列號的斷言已改成新列號，並新增列內錯誤、送出中停用、焦點、修改後清除錯誤等測試。

| 項目 | 結果 |
|---|---|
| 前端 `tsc -b` | 通過 |
| 前端 `eslint` | 0 錯 **9** 警告（多出的 1 個在 T48，見細節 3） |
| 前端 `vitest` | 51 檔、485 項全過 |
| 前端 `npm run build` | 成功 |
| 後端全套 | **991 passed**（後端未改；含 T47 在工作目錄中的改動） |

### 細節（不阻擋）
1. **5xx 的訊息可能誤導**：500、502、504 顯示「建立賽程失敗，請稍後再試。」，暗示可以直接重送。但 Render 代理逾時回 502／504 時，後端可能已經完成建立；照訊息重送就會重複。建議 `status >= 500` 也用「可能已經建立，請先確認」的訊息。
2. **讀屏會重複報讀**：每列的錯誤是 `role="alert"`，彙總外層也是 `role="alert"`，同一則錯誤會被報讀兩次；焦點移到列卡片時，又會透過 `aria-describedby` 再讀一次。建議只保留其中一處用 `alert`（例如列內錯誤改成一般文字，靠焦點與 `aria-describedby` 帶出）。表單裡另有日期／時間元件內部的空白 `role="alert"`，內容是空的，不會報讀。
3. **新增一個 eslint 警告**：`SchedulePage.tsx:245` `react-hooks/set-state-in-effect`（focus effect 裡呼叫 `setPendingFocus(null)`）。不影響功能；可以改用 ref 記錄待聚焦目標，避免在 effect 中 setState。
4. **回應遺失後重送仍可能重複建立**：現在有明確提醒，根本解決需要後端的冪等鍵或唯一的 `code`。

### 執行方式與環境
- **暫存庫**：由 `scratchpad/t48b/withdb.sh` 建立 2 個 `statscenter_rvt48b_` 開頭的資料庫（實機、全套各一），建立前確認不存在，結束都已刪除；在沒有 `.env` 的暫存目錄執行，不讀 `backend/.env`。
- **本機服務**：uvicorn 18950、Vite 15950，已關閉，沒有殘留行程或在聽的連接埠。
- **其他限制**：沒有任何 git 寫入，handoff 沒有新的 `__pycache__`。
- **golden 圖片**：`fixtures/golden/01_standard_7inning_game/scoreboard.png` 與 `06_walkoff_game/scoreboard.png` 為已修改（T45 有意修改；我跑的後端全套也會重寫），依指示不還原。
- **截圖**：`/private/tmp/claude-501/s/169030549867/scratchpad/t48b/shots/`（`r2_partial_375`、`r2_partial_1320`、`r2_errors_375`）。


## M03 — 審查 1

- **審查結論**：**PASS**
- **發現**：嚴重 0、重要 0、細節 3
- **必修項目**：無
- **審查範圍**：`docs/manual/`（`StatsCenter使用手冊.pdf` 49 頁、`manual.html`、`manual.css`、`README.md`、`images/` 60 張截圖、`tools/`）。確認 M03 只更動 `docs/manual/`（工作樹其餘變更均屬已通過之 T41–T48 與先前 pytest 重寫之 golden PNG）。

### 實跑指令與結果
| 驗證項目 | 結果 |
|---|---|
| `swift docs/manual/tools/pdftool.swift render docs/manual/StatsCenter使用手冊.pdf <mktemp -d> all 1.5` | 退出碼 0，產出 **49 張** `page-001.png`～`page-049.png`（於 `/var/folders/ms/3lctz_rx1sq1c8fxt99_r9j80000gn/T/tmp.OFxox5j3Sp`） |
| `pdftool.swift text`＋Python 自動化掃描（安全／舊用詞／目錄頁碼／截圖引用） | 8 組敏感／內部字串 **0 筆**、14 組舊用詞與半形中文括號 **0 筆**、`README.md` 舊用詞 **0 筆**、目錄 53 條目頁碼 **0 誤差**、60 張截圖 100% 對應（0 缺檔 0 孤檔） |
| 逐頁目視檢查全部 **49 頁** PDF＋逐張目視檢查全部 **60 張**截圖 | 0 安全洩漏、0 舊用語、0 缺字／亂碼、0 孤立表頭／孤立標題、0 文字重疊或裁切 |
| README 重產指令乾跑（暫存副本執行 `backend/.venv/bin/python <tmp>/manual/tools/build_pdf.py`） | 退出碼 0，重產 PDF 為 **49 頁**（與交付版一致，未改動 repo 檔案） |
| 本機 4 種身分實機瀏覽器走查（暫存庫 `statscenter_rvm03_live_20261220`、uvicorn `18849`、Vite `15849`，結束已關服刪庫） | **9 大項目全數通過**，涵蓋系統管理員、聯盟管理員、球隊管理員、球員、公開頁與 T41–T48／M02 全部更新 |

### 逐項審查結果
1. **PDF 49 頁逐頁目視檢查**：
   - p.1 封面與 p.2–3 目錄無頁碼，p.4–49 頁碼連續且頁首一致為 `StatsCenter 使用手冊`；目錄全部 53 個條目起頁與內文 100% 吻合。
   - **M02 孤立表頭已修正**：原 M02 p.16 的 3.4 節表格已完整移至 p.17 頁首，不再有表頭落單；全書無孤立標題、無缺字亂碼、無圖片被切斷。
   - 僅 p.43 底部因 p.44 整頁高手機截圖（`選擇出身`）推頁而留白約 70%（p.43 含 8.2 節步驟 4–9 共 6 條完整步驟，列為細節 1）。
2. **安全、隱私與舊用詞掃描（全文＋60 張截圖）**：
   - **安全／隱私 0 筆外洩**：無 `localhost`、`127.0.0.1`、內部埠號、真實邀請 token（`invite_link_dialog.jpg` 為 `https://stats.example.com/invite/範例連結代碼`）、`/api/v1`、內部代號（T41–T48、BLxx、M03）、資料庫名稱、真實人名或職棒球員名（`seed.py` 示範信箱皆為 `example.test`）。
   - **舊用詞 0 筆殘留**：`保送`、`盜壘刺`、`盜壘出局`、`尚未設定`、`YYYY/MM/DD` 斜線日期、`球季`、`Boxscore`、`隊長帳號`、`阻殺`、`發佈`、`進階使用者`、`一般使用者`、未冠前綴的裸 `管理員`、中文半形括號皆為 **0**（全文與 60 張截圖全數確認）。
3. **新內容實機四種身分逐項核對（全部與實際畫面一字不差）**：
   - **T41（3.1 節，p.13–14）**：實測只有聯盟管理員能開「編輯賽季設定」，門檻係數隨時可改且小數逾兩位顯示「打擊門檻係數最多兩位小數。」；已有比賽成績時改局數顯示「這個賽季已有比賽輸入過比分或投手成績，無法修改每場局數。門檻係數仍可修改。」；儲存成功顯示「已更新「2026 年度聯賽」的賽季設定。」— 與手冊及 `season_edit_dialog.jpg` 完全一致。
   - **T42（1.6、3.6、3.7、3.9、3.10、5.1、6.1 節）**：實測比賽紀錄表「重新開放修訂」確認視窗「確定要重新開放修訂這場比賽？」與空白原因「請填寫重開修訂原因。」（`boxscore_reopen_dialog.jpg`）、四壞、盜壘失敗（計分表與 Excel 匯出）、MVP「未設定」、日期 `2026-03-07`、賽程狀態「進行中」（`games_status_mobile.jpg`）、手動新增賽程 375px 手機卡片（`schedule_manual_mobile.jpg`，`scrollWidth=375`）、公開頁 375px 手機版（`public_home_mobile.jpg`，戰績排名省略得分與失分、個人排行可橫滑、`scrollWidth=375`）— 全部一致。
   - **T43（1.6、3.4、4.1、4.2 節）**：實測名單頁下方「邀請紀錄」卡片（`roster_invitations.jpg`）於桌機與手機皆對聯盟管理員顯示、四種狀態齊備、僅待接受有撤銷鈕、確認視窗（`invite_revoke_dialog.jpg`）與系統管理員唯讀不顯示；「我的球隊」（`my_team_mobile.jpg`）已過期邀請顯示「已過期」且無撤銷鈕、球隊管理員不折行— 全部一致。
   - **T45（3.9、6.2 節）**：實測戰報計分板圖 2048×1280 呈現新版面（`boxscore_admin_2.jpg`、`public_report.jpg` 皆為 T45 均勻分散版面），且 3.9 節（`manual.html:447`）已清楚註明更新前已產生的舊戰報圖沿用舊版面、之後新完賽才用新版面。
   - **T48（3.6 節，p.20–21）**：實測全空提示、部分成功自動移除並顯示「已建立 1 場比賽，已自表單移除。」、列內缺欄與同隊錯誤、底部紅框「以下 2 列尚未建立，請修正後再送出：」與重編列號、送出中表單停用、模擬斷線顯示「連線中斷，這一場可能已經建立，請先到比賽列表確認後再重送。」— 與手冊及 `schedule_manual_errors.jpg` 逐字一致。
   - **T44／T46 無效字元（7.7 節，p.40）**：實測送含 NUL 字元時畫面顯示「輸入內容包含無效字元，請重新輸入。」與手冊一字不差。
   - **M02 審查 1 全部 6 項細節皆已修妥**：
     - (1) p.16 孤立表頭已消除（3.4 移至 p.17 完整呈現）；
     - (2) **8.1 節**（`manual.html:686`）已改寫為「用另一個 Email 建立球員帳號」，並經實機確認同 Email 走球員邀請確實回「你已經是這個聯盟的成員。」；
     - (3) 3.13 與 7.7 節已改全形「（未達門檻）」；
     - (4) 8.4 節（`manual.html:728`）已改為精確描述「封季後角色首頁也會出現『本季已封季，角色已封存』的說明，以及『看本季的年度球探報告』與『歷代角色』兩個連結」，與 `LifeHomePage.tsx:67-76` 一字不差；
     - (5) 6.2 節（`manual.html:603`）已改為「右上方的賽季選單預設是『全部賽季』」，不再提隱藏標籤「篩選賽季」；
     - (6) `README.md:3` 已改為「球隊管理員」且 `life_admin_overview.jpg` 底部不再露半截「能力開關」標題、`my_team_mobile.jpg`「球隊管理員」已不折行、`public_home.jpg` 賽季選單已完整顯示。

### 細節（非必修 3）
1. **p.43 底部留白較多（約 70%）**：8.2 節步驟 4–9 佔頁頂約 30%，下一組手機截圖（`選擇出身`）因單張高度接近整頁 A4 被整組推至 p.44（屬第 8 章試辦功能，閱讀流暢無破版，可接受）。
2. **p.46（`life_home`）、p.48（`life_challenge`）等高並排外框灰底**：左右分段截圖高度不同時，較短的左段框內下方有灰底留白，不影響閱讀。
3. **截圖內原網站既有前端／戰報排版觀察（非 M03 手冊問題，記錄供產品參考）**：`schedule_no_season.jpg`（p.12）窄卡片中門檻係數標籤與「· 必填」折行交錯（同 M02 備註）；`boxscore_admin_2.jpg`／`public_report.jpg` 戰報圖中深綠計分板上排 `得分 安打 四壞 三振 失誤` 欄標與下方格線略有微偏移；手機版 `boxscore_mobile_1/2`、`leaderboards_mobile` 窄表有若干中文字折行。

### 執行方式與環境
- 暫存庫 `statscenter_rvm03_live_20261220` 結束已刪除（`psql -lqt` 確認無殘留）；本機服務（`18849`、`15849`）已終止（`lsof` 確認無殘留）；PDF 轉圖輸出於 `/var/folders/ms/3lctz_rx1sq1c8fxt99_r9j80000gn/T/tmp.OFxox5j3Sp`；`build_pdf.py` 乾跑於獨立暫存副本並已刪除；未讀 `backend/.env`、未連正式環境、未執行任何 git 寫入或 `git checkout`。

## T49 — 審查 1

**結果：PASS。無必修，細節 5 項，另附畫面文字變動清單（手冊要跟著改）。**

各項都實測過：
- **作廢比賽**：改為站內對話框，必填、空白阻擋、取消、Esc、版本衝突、成功後狀態都正確；送出格式與改前相同。
- **計分表重開**：原因必填，原因確實寫入後端 `audit_logs`。
- **我的球隊撤銷**：有確認視窗，取消、確認、錯誤訊息都正確；已過期的邀請不顯示撤銷按鈕。
- **第一次建立賽季**：375、768、1320px 標籤不再折行交錯。
- **T48 三個細節**：都修好，T48 審查 2 通過的行為沒有退步。
- **原生對話框**：全站已沒有 `window.prompt`／`confirm`／`alert`。
- **eslint**：回到 8 個警告（全是既有的）。

### 範圍
- 工作目錄有多個未提交任務，以 mtime（01:27–01:29）與 `git diff` 判定 T49 實際改的檔案：
  - 新增：`components/GameLifecycleDialogs.tsx`、`components/RevokeInvitationDialog.tsx`。
  - 修改：`BoxscorePage.tsx`／`.test.tsx`、`ScoreEntryPage.tsx`／`.test.tsx`、`MyTeamPage.tsx`／`.test.tsx`、`TeamInvitationsCard.tsx`、`SchedulePage.tsx`／`.test.tsx`。
- 後端沒有改動。
- `ScoreEntryPage.tsx` 對 HEAD 的 diff 只有重開相關的 25 行：拿掉固定原因與 ConfirmDialog，改用 `ReopenGameDialog`。計分表格與原生 `input`／`select` 都沒動（實測 `INPUT type=number` 385 個、`select` 18 個）。
- `SeasonSettingsDialog.tsx`（T41 的編輯對話框）沒有被 T49 修改（mtime 00:07）。

### 作廢比賽（比賽紀錄表，375、1320px 結果相同）
- **對話框內容**：「確定要作廢這場比賽？」，說明「作廢後這場比賽的資料仍會保留，但不會列入排行榜與戰績統計。」，欄位「作廢原因・必填」，按鈕「取消」「作廢比賽」。
- **阻擋與取消**：
  - 空白或只填空格送出時，顯示「請填寫作廢原因。」，沒有送出請求。
  - 按「取消」或 Esc 會關閉；再打開時原因欄已清空。
- **版本衝突**：開著對話框時，在背景 reopen 再 finalize 讓 `data_version` 變成 2，此時送出回 409。對話框保持開啟，顯示「資料已被其他人更新，請重新載入最新資料後再試。」，比賽仍是 final。
- **成功**：重新載入後送出，對話框關閉，停留在比賽紀錄表；狀態變為「已作廢」，作廢與重開按鈕消失。
- **送出格式**：`POST /games/{id}/void`，內容 `{"reason":"雨天沒打完","data_version":N}`，前後空白已去掉。和改前 `voidGame(game.id, reason.trim(), game.data_version)` 一致。
- **權限**：仍是 `role === "admin"` 且 `status === "final"` 才顯示。
- **比賽紀錄表的重開**（改用共用元件）：原因「補登盜壘」送到 `/reopen`。1320px 導向計分表；375px 依既有設計被帶回 `/games`。
- 整個流程中 `page.on("dialog")` 沒有捕捉到任何原生對話框。

### 計分表重開（完賽衝突入口，1320px）
- **觸發**：在計分表輸入時，於背景 finalize；按「儲存」後出現「這場比賽已完賽，無法直接儲存。」，再按「重新開放修訂」。
- **對話框**：文字與比賽紀錄表相同，多了「重開修訂原因・必填」。空白送出顯示「請填寫重開修訂原因。」，沒有發出請求；按「取消」後狀態不變，橫幅仍在。
- **衝突**：背景先 bump 一次，再送出回 409。對話框保持開啟，顯示同樣的「資料已被其他人更新…」，比賽未被重開。
- **成功**：原因填「  記錄員漏記  」後送出。
  - 送出內容 `{"reason":"記錄員漏記","data_version":1}`；`audit_logs` 出現 `reopen｜記錄員漏記`，不再是固定的「於計分表重新開放修訂」。
  - 狀態變成 reopened，橫幅消失，欄位可以編輯；之後儲存成功。
  - 重開前未儲存的輸入不會保留（重新載入最新資料），和改前相同。

### 撤銷邀請
- **「我的球隊」**（用隊長帳號實測，經邀請建立）：
  - 共 5 筆邀請：1 筆已接受、3 筆待接受，另 1 筆把到期日改成昨天。
  - 已過期那筆顯示「已過期」，沒有撤銷按鈕；只有 3 筆待接受有按鈕。
  - 按「撤銷」後跳出「確定要撤銷這個邀請？」，說明「撤銷後，這個球員邀請連結（林智勝）就不能再使用；需要時可以重新產生。」，按鈕「取消」「確認撤銷」。
  - 按「取消」不會送出請求；按「確認撤銷」送出 `DELETE /invitations/4`，該列變成「已撤銷」。
  - **錯誤訊息**：用 route 模擬 403，頁面頂端顯示「你沒有權限進行這項操作。」；模擬網路中斷，顯示「撤銷邀請失敗，請檢查網路連線後再試。」，視窗關閉。若背景先撤銷同一筆，後端回 204（冪等），畫面只會更新成已撤銷，不會出錯。
  - 375、1320px 整頁不溢出。
- **管理員的球隊頁**（`TeamInvitationsCard`）：共用的視窗文字相同；確認後顯示「已撤銷邀請，這個連結無法再使用。」。

### 第一次建立賽季表單
- **測法**：攔截 `GET /seasons` 回傳空陣列，模擬尚無賽季。
- **量測結果**：

| 寬度 | 尚無賽季 | 已有賽季（「+ 建立新賽季」） |
|---|---|---|
| 375px | 五欄各占一行 | 五欄各占一行 |
| 768px | 年度、名稱一行兩欄；其餘三欄各占一行 | 同左 |
| 1320px | 第一行兩欄，第二行三欄 | 同左 |

  - 同一行的標籤 y 值都相同、高度都是 20px（單行，沒有折行交錯），整頁都不溢出。
  - 已有賽季時，表單下方的「設為目前賽季」與「取消」都在。
- **截圖**：`season_first_*`、`season_new_*`。

### T48 三個細節與退步檢查
- **細節 1（5xx 訊息）**：500、502、503 都顯示「伺服器暫時發生錯誤，這一場可能已經建立，請先到比賽列表確認後再重送。」；回應遺失仍是「連線中斷…」。
- **細節 2（只留一處 alert）**：列內錯誤改成一般 `<p>`，透過 `aria-describedby` 關聯。表單裡唯一有內容的 `role="alert"` 是彙總（多則時用外層 div，單則時用 `FormError`）。
- **細節 3（eslint）**：焦點改用 ref 記錄，`set-state-in-effect` 警告消失。
- **退步檢查**（375、1320px）：
  - **實測 1**：列號對應正確，焦點移到「第 1 列」，修改後清除該列錯誤，移除列後沒有殘留。
  - **實測 2**：每列錯誤顯示在自己的卡片。
  - **送出中**：在瀏覽器端延遲請求，欄位、移除、新增都被擋下；強制觸發事件也不會改變列；只送出 4 次。

### 原生對話框搜尋
- `grep -rnE "\b(window\.)?(prompt|confirm|alert)\("`：非測試程式碼只剩 `LifeCreatePage.tsx:249` 的區域函式 `function confirm()`，不是瀏覽器 API。
- 沒有 `beforeunload`。剩下的 `window.print()`（比賽紀錄表、報導頁）是列印，不是對話框。
- 以上實測流程中都沒有出現原生對話框。

### 測試與檢查

| 項目 | 結果 |
|---|---|
| 前端 `tsc -b` | 通過 |
| 前端 `eslint` | 0 錯 **8** 警告（T48 新增的那個已消除；T49 相關檔案只剩 `ScoreEntryPage.tsx:184` 既有的 seeding effect） |
| 前端 `vitest` | 51 檔、489 項全過 |
| 前端 `npm run build` | 成功 |
| 後端全套 | **991 passed**，沒有失敗，無需分辨歸屬（工作目錄含 T47 的後端改動；M03 只改 docs） |

### 細節（不阻擋）
1. **「我的球隊」撤銷成功沒有任何訊息**，只是狀態變成已撤銷；管理員卡片則會顯示「已撤銷邀請，這個連結無法再使用。」，兩邊不一致。另外，錯誤顯示在頁面頂端，名單長時可能在畫面外（仍會被報讀）；邀請紀錄表也沒有姓名欄，幾筆待接受的列看起來一樣，只能靠視窗裡的姓名辨認。
2. **503「伺服器忙碌」也套用「可能已經建立」**：T32 的資料庫閘門回 503 時請求還沒被處理，比賽一定沒建立。訊息過度保守，也蓋掉了原本的「伺服器忙碌中，請稍後再試。」。可以讓 503 保留原訊息。
3. **計分表重開時遇到 409**：使用者照提示關掉視窗並重新載入後，比賽是 final 唯讀、衝突橫幅也消失，要改成績只能到比賽紀錄表重開。這是既有行為，手冊可以補一句。
4. **`handleConfirmReopen` 的提前返回**：若正好有其他動作進行中（`busyRef`），或衝突狀態已改變，函式會直接 return，視窗會像成功一樣關閉，但其實沒有重開。實務上很難遇到。
5. **焦點**：對話框打開時焦點在標題，不是原因欄，要多按一次 Tab 才能輸入。另外，已有賽季時的建立表單在 768px 從三欄變成一欄（`sm:` 改 `lg:` 的副作用），版面更寬鬆，但手冊截圖可能要重拍。

### 畫面文字變動清單（手冊要跟著改）

**1. 比賽紀錄表「作廢比賽」**（手冊 3.10「作廢比賽」第 461–466 行，目前寫的是瀏覽器輸入框與再次確認，要整段改）
- 刪除：「作廢原因（必填，資料仍會保留但不列入排行榜）：」（瀏覽器輸入框）、「確定要將這場比賽作廢嗎？」（瀏覽器確認）。
- 新增：
  - 視窗標題「確定要作廢這場比賽？」。
  - 說明「作廢後這場比賽的資料仍會保留，但不會列入排行榜與戰績統計。」。
  - 欄位「作廢原因」（必填）。
  - 按鈕「取消」「作廢比賽」。
  - 空白時「請填寫作廢原因。」；失敗時的預設訊息「作廢失敗，請稍後再試。」，衝突時「資料已被其他人更新，請重新載入最新資料後再試。」，顯示在視窗內。
- 原本作廢失敗時顯示在按鈕旁的錯誤，改為顯示在視窗內。

**2. 計分表「重新開放修訂」**（手冊第 423 行與圖 `score_reopen_dialog.jpg`）
- 視窗多了欄位「重開修訂原因」（必填），空白時「請填寫重開修訂原因。」。
- 失敗訊息改為顯示在視窗內（原本是關閉視窗後顯示在頁面）。
- 稽核紀錄的原因改成使用者填的內容，不再是「於計分表重新開放修訂」。
- 比賽紀錄表的重開視窗文字沒變（手冊第 454–455 行已正確）。

**3. 「我的球隊」撤銷邀請**（手冊 4.2 第 521 行目前寫「按下後會立即撤銷，不會再詢問」，要改）
- 新增確認視窗：
  - 標題「確定要撤銷這個邀請？」。
  - 說明「撤銷後，這個球員邀請連結（姓名）就不能再使用；需要時可以重新產生。」。
  - 按鈕「取消」「確認撤銷」。
- 成功時沒有訊息，只有狀態變成「已撤銷」（不要照抄第 349 行管理員卡片的成功訊息）。
- 管理員卡片的視窗文字沒變。

**4. 手動新增賽程**
- 新增訊息「伺服器暫時發生錯誤，這一場可能已經建立，請先到比賽列表確認後再重送。」（伺服器 5xx 時）。

**5. 建立賽季表單**
- 文字沒有變動，但版面改了：
  - 尚無賽季時容器變寬。
  - 欄位改為第一行年度、名稱兩欄，第二行三欄（寬螢幕）；768px 只有年度、名稱並排。
- 手冊第 255 行附近若有截圖需要重拍。

### 執行方式與環境
- **暫存庫**：由 `scratchpad/t49/withdb.sh` 建立 2 個 `statscenter_rvt49_` 開頭的資料庫（實機、全套各一），建立前確認不存在，結束都已刪除；在沒有 `.env` 的暫存目錄執行，不讀 `backend/.env`。
  - 實機庫內做過的手動資料調整：把一筆邀請的到期日改成昨天；兩筆被撤銷的邀請改回 pending 以便重跑；試圖刪除 league B 的賽季時因外鍵失敗而回滾（league B 的 3 場比賽已刪除）。都只發生在自己的暫存庫，已隨暫存庫刪除。
- **本機服務**：uvicorn 18952、Vite 15952，已關閉，沒有殘留行程或在聽的連接埠。
- **其他限制**：沒有任何 git 寫入，handoff 沒有新的 `__pycache__`，沒有連正式環境。
- **golden 圖片**：`fixtures/golden/01_standard_7inning_game/scoreboard.png` 與 `06_walkoff_game/scoreboard.png` 為已修改（T45 有意修改；我跑的後端全套也會重寫），依指示不還原。
- **截圖**：`/private/tmp/claude-501/s/169030549867/scratchpad/t49/shots/`（作廢對話框與衝突、計分表重開、我的球隊與錯誤、賽季表單 3 種寬度、T48 回歸）。


## M03 — 審查 2

- **審查結論**：**PASS**
- **發現**：嚴重 0、重要 0、細節 2（純視覺字級微註記，不阻擋）
- **必修項目**：無
- **審查範圍**：M03 補充 2（配合 T49 更新並重拍全部 61 張截圖），僅改動 `docs/manual/`（`StatsCenter使用手冊.pdf` 49 頁、`manual.html`、`images/` 61 張截圖、`tools/`）。確認未改動任何 `backend/` 或 `frontend/src/` 程式碼。

### 實跑指令與結果
| 驗證項目 | 結果 |
|---|---|
| `swift docs/manual/tools/pdftool.swift render docs/manual/StatsCenter使用手冊.pdf <mktemp -d> all 1.5` | 退出碼 0，輸出 **49 張** `page-001.png`～`page-049.png`（於 `/var/folders/ms/3lctz_rx1sq1c8fxt99_r9j80000gn/T/tmp.M7lpnRARVW`） |
| `pdftool.swift text`＋Python 自動化掃描 | 8 組敏感／內部字串 **0 筆**、14 組舊用詞與半形中文括號 **0 筆**、目錄 53 條目頁碼 **0 誤差**、61 張截圖 100% 對應（0 缺檔 0 孤檔） |
| 逐頁目視檢查全部 **49 頁** PDF＋逐張目視檢查全部 **61 張**重拍截圖 | 0 安全外洩、0 舊用詞、0 缺字／亂碼、0 孤立標題／表頭、0 重疊或裁切；原 p.43 留白已完全消除 |
| 本機實機瀏覽器核對 5 項 T49 更新（暫存庫 `statscenter_rvm03b_live_20261220`、uvicorn `18850`、Vite `15850`，結束已關服刪庫） | **5 / 5 全數通過**，與手冊文字逐字一致 |

### 複審項目逐項確認
1. **PDF 49 頁與 61 張截圖品質**：
   - 封面（p.1）與目錄（p.2–3）無頁碼；p.4–49 頁碼連續、頁首一致；目錄 53 個條目起頁與實際頁碼 100% 吻合。
   - **審查 1 細節 1（p.43 留白）已完全改善**：將 `life_identity_mobile` 與 `life_origin_mobile` 調為 `42mm` 後，p.43（約 88% 滿）與 p.44（約 88% 滿，步驟 4–9 加雙圖同頁呈現）完全消除大片空白；兩張圖文字與表格仍清晰可辨（列輕微字級註記於細節 2）。
   - `schedule_manual_errors.jpg`（p.21，縮為 75% 寬）無模糊或裁切，列內紅字、紅框彙總與綠框提示皆逐字可讀（列細節 1 註記）。
   - 審查 1 通過的所有內容（T41–T48、M02 6 項細節、安全與舊用詞為 0）均完整保留無回歸。
2. **五處 T49 更新本機實機逐字核對（全數通過）**：
   - **3.10 節 作廢比賽**（`manual.html:461-469`，p.27–28，`boxscore_void_dialog.jpg`）：實測站內對話框標題「確定要作廢這場比賽？」、說明「作廢後這場比賽的資料仍會保留，但不會列入排行榜與戰績統計。」、欄位「作廢原因」（空白提示「請填寫作廢原因。」）、409 衝突顯示「資料已被其他人更新，請重新載入最新資料後再試。」、作廢後狀態變「已作廢」且兩顆按鈕消失，全程 **0 次**瀏覽器原生 `prompt`/`confirm`。
   - **3.7 節 計分表完賽衝突重開**（`manual.html:424-426`，p.24，`score_reopen_dialog.jpg`）：實測「這場比賽已完賽，無法直接儲存。」→「重新開放修訂」站內對話框含必填「重開修訂原因」（空白提示「請填寫重開修訂原因。」）；確認重開後畫面載入最新資料，重開前輸入未儲存的 `7` 確實**不保留**（恢復為伺服器值 `0`）。
   - **4.2 節 我的球隊撤銷邀請**（`manual.html:524`，p.32）：實測球隊管理員按「撤銷」開啟「確定要撤銷這個邀請？」視窗並顯示球員姓名「邱信叡」，按「取消」維持「待接受」，按「確認撤銷」後狀態變「已撤銷」且撤銷鈕消失。
   - **3.1 節 第一次建立賽季表單**（`schedule_no_season.jpg` p.12、`season_new_form.jpg` p.13）：實機 DOM 量測五個欄位標籤高度皆為 `20px`（單行對齊，`打擊門檻係數（每場打席） ∙ 必填` 與 `投手門檻係數（每場局數） ∙ 必填` 不再異常折行），與重拍截圖一致。
   - **3.6 節 手動新增賽程伺服器錯誤訊息**（`manual.html:386`，p.21）：實機模擬 `POST /api/v1/games` 回 `500`，該列顯示「伺服器暫時發生錯誤，這一場可能已經建立，請先到比賽列表確認後再重送。」與手冊一字不差。

### 細節（非必修 2）
1. **p.21 `schedule_manual_errors.jpg`（75% 寬度）**：螢幕檢視全部紅／綠字皆清晰可讀，實體列印 100% 檢視時最小號紅字略偏小，屬取捨範圍內，可接受。
2. **p.44 `life_origin_mobile.jpg`（42mm 寬度）**：螢幕放大閱讀清晰無模糊，因原圖較長縮至 42mm 後副標小字略小（換得 p.43 留白徹底消除，整體排版明顯更好）。

### 執行方式與環境
- 暫存庫 `statscenter_rvm03b_live_20261220` 結束已刪除（`psql -lqt` 確認無殘留）；本機服務（`18850`、`15850`）已終止（`lsof` 確認無殘留）；PDF 轉圖輸出於 `/var/folders/ms/3lctz_rx1sq1c8fxt99_r9j80000gn/T/tmp.M7lpnRARVW`；未讀 `backend/.env`、未連正式環境、未執行任何 git 寫入或 `git checkout`。

## T50 — 審查 1

**結果：FAIL。必修 1 項，細節 4 項。**

對話框本身做得完整：
- 確認、取消、Esc、處理中鎖定都正常，403 與網路中斷的錯誤也正確。
- 超長網址在 375px 不溢出，預覽圖載入失敗時有替代文字。
- 權限、隱藏與顯示切換、上傳都沒有被動到，全站沒有原生對話框。

但「已被他人刪除（404）」之後，畫面列表仍留著那筆，而且無法再刪除（必修 1）。

### 範圍
- `git diff` 與 mtime（03:05–03:06）確認 T50 只改 `frontend/src/components/MediaWall.tsx`（+84／−5），並新增 `MediaWall.test.tsx`（4 項）。後端沒有改動。
- **媒體牆出現的頁面**：`grep` 結果只有比賽紀錄表（`BoxscorePage`）使用 `MediaWall`，加上 `ViewMode.test.tsx` 這個測試檔。計分表與公開頁（`/p/:slug`）都沒有媒體牆，公開報導頁只顯示報導圖片，所以只有一處，不存在不一致的問題。

### 必修
1. **404（已被他人刪除）之後，列表仍顯示那筆，再刪除只會一直出現同樣的錯誤**（`handleConfirmDelete` 的 `catch` 只設定錯誤，沒有呼叫 `refresh()`）。
   - **實測**（375、1320px 結果相同）：
     - 開啟影片連結的刪除視窗後，在背景用 API 刪掉同一筆（204）。
     - 再按「確認刪除」，視窗保持開啟，顯示「找不到這則照片或影片，可能已被刪除。」。
     - 後端只剩 2 筆，關閉視窗後畫面卻仍是 **3 張卡片**；那筆影片連結還在，按「刪除」再確認，只會重複出現同一個 404 錯誤，要重新整理頁面才會消失。
   - **影響**：planner 指定要驗證的「404 已被他人刪除後的畫面與列表狀態」不正確；錯誤訊息說「可能已被刪除」，畫面卻還留著。
   - **建議**：失敗時也呼叫 `refresh()`，至少 404 時要刷新列表。404 時也可以直接關閉視窗，並提示「這則內容已被刪除」。同時補一項 404 測試。

### 實測（375、1320px，管理員帳號）
- **對話框文字**（三種類型）：
  - **照片**：標題「確定要刪除這張照片？」；說明「刪除後會永久移除這張照片與檔案，無法復原。」；顯示縮圖預覽（`alt="即將刪除的照片預覽"`，載入成功，`naturalWidth` 為 320）。
  - **影片連結**：標題「確定要刪除這個影片連結？」；說明「刪除後會從媒體牆永久移除這個影片連結，無法復原。」；顯示完整網址。
  - **其他連結**：標題「確定要刪除這個連結？」；說明「刪除後會從媒體牆永久移除這個連結，無法復原。」；顯示完整網址。
  - 按鈕「取消」「確認刪除」（處理中變成「處理中…」）。
- **取消與 Esc**：視窗關閉，沒有送出任何 DELETE，媒體數不變。
- **處理中**（瀏覽器端讓 DELETE 延遲 1.5 秒）：
  - 「取消」與「處理中…」按鈕都停用。
  - 強制觸發確認、取消的 click 事件，或按 Esc，視窗都不會關閉。
  - 只送出 **1 次** DELETE；成功後視窗關閉，列表更新，後端也已刪除。
  - 右上角 × 沒有停用，但 `onOpenChange` 在處理中會直接返回，所以不會關閉。
- **失敗**：以下兩種情況，視窗都保持開啟並顯示錯誤，列表不變（正確）：
  - **403**（用 route 模擬）：「只有上傳者或聯盟管理員可以刪除這則內容。」
  - **網路中斷**：「刪除失敗，請檢查網路連線後再試。」
  - 404 見必修 1。
- **超長網址**（約 400 字元）在 375px：網址折行顯示（`break-all`），對話框左右邊界為 16／359，在 375 以內；對話框與整頁都沒有水平溢出（截圖 `del_link_375.png`）。
- **預覽圖載入失敗**（照片網址被攔成 404）：顯示瀏覽器的破圖圖示與替代文字「即將刪除的照片預覽」，高度約 22px，版面不會壞，仍可確認或取消（截圖 `broken_preview_375.png`）。
- **無障礙**：開啟時焦點在標題（`H2`，例如「確定要刪除這張照片？」）；對話框以 `aria-labelledby` 指向標題；錯誤是 `role="alert"`。
- **隱藏與顯示切換**：仍是按下立即生效、不跳確認；卡片會顯示「（已隱藏）」，切回後恢復。
- **權限**：
  - **隊長**（上傳者，以邀請建立的 power 帳號）：可以上傳照片，只有自己上傳的那筆有「刪除」，管理員的連結沒有；看不到「隱藏」按鈕。刪除自己的照片成功。
  - **管理員**：每筆都有「隱藏」與「刪除」。
  - 判斷式和改前相同（`!isSuperAdmin && (isAdmin || uploader_id === myUserId)`）。
- **上傳**：照片、影片連結、其他連結都能新增。
- 整個流程中 `page.on("dialog")` 沒有捕捉到任何原生對話框。

### 原生對話框與「按下即執行」清單
- `grep -rnE "\b(window\.)?(prompt|confirm|alert)\("`：非測試程式碼只剩 `LifeCreatePage.tsx:249` 的區域函式 `function confirm()`，不是瀏覽器 API。
- 我沒有拿到 coder 列的清單原文，所以改從 API 層盤點。列出所有會寫入的 API 函式（POST／PATCH／PUT／DELETE），再檢查不可復原或影響大的動作的呼叫處：
  - **DELETE** 只有 `deleteMedia`（本次）與 `revokeInvitation`（T49 已加確認）。
  - **有確認視窗或確認步驟的**：
    - `voidGame`、`reopenGame`：T49 的對話框。
    - `finalizeGame`：「完賽前確認」alertdialog。
    - `publishReport`：`confirmPublishOpen`。
    - `setCurrentSeason`：切換目前賽季的確認。
    - `transferPlayer`：TransferPlayerDialog。
    - `promoteLeagueAdmin`：在 Dialog 表單內。
    - `closeSeason`（Baseball Life）：SeasonCloseSection 的 ConfirmDialog。
    - `importRoster`、`importSchedule`：先預覽再確認。
    - `confirmLifeCharacter`：在獨立的確認頁步驟按下。
  - **按下即執行、但可復原或屬一般編輯的**：`updateMediaStatus`（隱藏與顯示）、`setTeamDivision`、`patchCard`（釘選與已讀）、`rollLifeDice`（擲骰屬遊戲流程）。
  - **結論**：沒有發現遺漏的不可復原操作。

### 測試與檢查
- `MediaWall.test.tsx` 共 4 項，涵蓋：照片預覽與取消、網址顯示與防重複並在成功後刷新、失敗後保留視窗並可重試（使用一般錯誤）、隱藏切換不跳確認。**沒有 404 的情境**。

| 項目 | 結果 |
|---|---|
| 前端 `tsc -b` | 通過 |
| 前端 `eslint` | 0 錯 8 警告（與 T49 相同；`MediaWall` 兩個檔案 0 警告） |
| 前端 `vitest` | 52 檔、493 項全過（`MediaWall` 4 項） |
| 前端 `npm run build` | 成功 |
| 後端全套 | **991 passed**，沒有失敗 |

### 細節（不阻擋）
1. **預覽圖失敗時是瀏覽器的破圖樣式**：可以加 `onError` 改顯示「無法載入預覽」的文字框，比較一致。
2. **焦點在標題**：對於破壞性操作，這比把焦點放在「確認刪除」安全，維持現狀即可。
3. **既有問題（非 T50）**：`handleToggleHide` 沒有 try/catch，隱藏或顯示失敗時沒有任何訊息（會出現未處理的 rejection）；媒體牆的照片卡片在圖片失敗時只剩按鈕。
4. **刪除失敗時不會刷新列表**：403 時保留列表是合理的；但如必修 1 所述，404 應該刷新。

### 最終畫面文字（媒體牆刪除）

| 項目 | 文字 |
|---|---|
| 卡片按鈕 | 「刪除」（不變） |
| 照片：標題 | 確定要刪除這張照片？ |
| 照片：說明 | 刪除後會永久移除這張照片與檔案，無法復原。 |
| 照片：預覽圖替代文字 | 即將刪除的照片預覽 |
| 影片連結：標題 | 確定要刪除這個影片連結？ |
| 影片連結：說明 | 刪除後會從媒體牆永久移除這個影片連結，無法復原。（下方顯示完整網址） |
| 其他連結：標題 | 確定要刪除這個連結？ |
| 其他連結：說明 | 刪除後會從媒體牆永久移除這個連結，無法復原。（下方顯示完整網址） |
| 按鈕 | 「取消」「確認刪除」；處理中為「處理中…」 |
| 錯誤（顯示在視窗內） | 預設「刪除失敗，請稍後再試。」；網路「刪除失敗，請檢查網路連線後再試。」；403「只有上傳者或聯盟管理員可以刪除這則內容。」；404「找不到這則照片或影片，可能已被刪除。」 |

### 執行方式與環境
- **暫存庫**：由 `scratchpad/t50/withdb.sh` 建立 2 個 `statscenter_rvt50_` 開頭的資料庫（實機、全套各一），建立前確認不存在，結束都已刪除；媒體檔放在 mktemp 目錄，一併刪除。在沒有 `.env` 的暫存目錄執行，不讀 `backend/.env`。
  - 實機庫中為了重跑，清空過自己上傳的 media 資料列。
- **本機服務**：uvicorn 18954、Vite 15954，已關閉，沒有殘留行程或在聽的連接埠。
- **其他限制**：沒有任何 git 寫入，handoff 沒有新的 `__pycache__`，沒有連正式環境。
- **golden 圖片**：`fixtures/golden/01_standard_7inning_game/scoreboard.png` 與 `06_walkoff_game/scoreboard.png` 為已修改（T45 有意修改；我跑的後端全套也會重寫），依指示不還原。
- **截圖**：`/private/tmp/claude-501/s/169030549867/scratchpad/t50/shots/`（`del_photo|video|link_375|1320`、`del_404_*`、`broken_preview_375`）。

## T50 — 審查 2

**結果：PASS。無必修，細節 3 項。**

必修 1 已修好：
- 404（已被他人刪除）時會關閉視窗、刷新列表，並在媒體牆顯示「這則內容已被刪除。」；下一次操作時清除。
- 403 後重新讀取列表期間沒有閃動，視窗內容維持一致。

細節 1 也已修好：預覽圖失敗時改為顯示「無法載入預覽」。

審查 1 通過的行為都重跑過，沒有退步。只有「回應遺失但後端已刪除」時，視窗會短暫指向列表中已不存在的項目（細節 1），但再按一次就會得到正確的 404 提示，不會造成資料錯誤。

範圍：`MediaWall.tsx`（mtime 03:17）與 `MediaWall.test.tsx`（03:19，現有 6 項）。後端沒有改動。

### 必修 1 複審：404（375、1320px 結果相同）
- **實測**：開啟影片連結的刪除視窗後，在背景用 API 刪掉同一筆，再按「確認刪除」。
  - 視窗關閉。
  - 卡片從 3 張變成 **2 張**，與後端一致（審查 1 時仍是 3 張）。
  - 媒體牆上方出現 `role="status"` 的 Banner「這則內容已被刪除。」（截圖 `notice_375.png`）。
- **下次操作時清除**：分別做四種操作，Banner 都會消失：
  - 開啟另一筆的刪除視窗；
  - 按隱藏或顯示；
  - 新增連結；
  - 上傳照片。

  （操作後 `role="status"` 只剩下載入中的 spinner 與 FileInput 自己的「已選取 1 個檔案」，都和這個提示無關。）

### 失敗後 refresh 會不會不同步
- **403**：我在瀏覽器端讓 `GET /media` 延遲 1.2 秒、DELETE 回 403，並在這段期間每 20ms 取樣卡片數。
  - 卡片數始終是 3（最小 3、最大 3）。react-query 重新讀取時保留舊資料，所以沒有閃動，也沒有出現空白。
  - 視窗保持開啟，顯示「只有上傳者或聯盟管理員可以刪除這則內容。」，預覽圖正常。
- **網路中斷**：用 abort 模擬、請求沒有到伺服器時，視窗保持開啟並顯示「刪除失敗，請檢查網路連線後再試。」，列表不變（沿用審查 1 的結果）。
- **回應遺失**（DELETE 已送到伺服器，回應途中中斷）：
  - 視窗保持開啟，顯示「刪除失敗，請檢查網路連線後再試。」。
  - 但因為 refresh，背後列表已少了那張照片（卡片從 3 張變成 2 張）。視窗仍顯示那張照片的預覽（瀏覽器快取的圖），也就是視窗指向已不存在的項目。
  - 再按「確認刪除」會得到 404，視窗關閉並顯示「這則內容已被刪除。」，最後狀態正確。見細節 1。

### 細節 1 複審：預覽圖載入失敗
- 把照片網址攔成 404 後，視窗中不再顯示破圖，改為文字框「無法載入預覽」（沒有 `<img>`）。
- 之後重新整理並開啟另一張正常的照片，預覽恢復正常（`naturalWidth` 320），表示 `previewFailed` 在每次開啟時都會重設。

### 審查 1 通過項目重跑（375、1320px）
- 三種類型的標題、說明、預覽或完整網址都和審查 1 相同。
- 取消、Esc 都不會送出 DELETE。
- 處理中按鈕停用，Esc 不會關閉，只送出 1 次；成功後列表更新。
- 403、網路中斷時保留視窗並顯示中文錯誤。
- 超長網址不溢出；隱藏與顯示切換正常。
- 整個流程中 `page.on("dialog")` 沒有捕捉到任何原生對話框。
- 權限判斷式與 `role` 相關程式沒有變動（diff 只動到刪除、提示與預覽）。

### 測試與檢查
- `MediaWall.test.tsx` 新增兩項：404 時關閉、刷新並顯示提示；預覽失敗時顯示替代文字。

| 項目 | 結果 |
|---|---|
| 前端 `tsc -b` | 通過 |
| 前端 `eslint` | 0 錯 8 警告（與之前相同；`MediaWall` 兩個檔案 0 警告） |
| 前端 `vitest` | 52 檔、495 項全過 |
| 前端 `npm run build` | 成功 |
| 後端全套 | **991 passed**，沒有失敗 |

### 細節（不阻擋）
1. **回應遺失時，視窗會指向已不存在的項目**（見上）。可以在 refresh 完成後檢查 `pendingDelete` 是否還在列表中，不在就比照 404 的處理：關閉視窗，並顯示「這則內容已被刪除。」。目前要多按一次才會得到正確提示，資料不會出錯。
2. **404 關閉視窗後，焦點落到 `BODY`**：觸發的那張卡片已經消失，所以焦點沒有地方可以回去。建議把焦點移到提示 Banner，或媒體牆的標題，讓鍵盤和讀屏使用者知道發生了什麼事。
3. **提示的 `role="status"` 容器與內容同時插入**：部分讀屏軟體可能不會報讀。較穩的做法是讓 `role="status"` 的容器常駐，只替換裡面的內容。

### 執行方式與環境
- **暫存庫**：
  - 第一次準備腳本時，sed 又重複替換，暫存庫前綴變成 `statscenter_rvt50bb_`，在任何實測之前就已執行：
    - 啟動服務的那次被 hold.sh 的安全檢查擋下（`unsafe`）。
    - 全套測試那次由我中止。
    - 兩個 `rvt50bb` 資料庫都已由腳本自行刪除（log 有「dropped own」）。
  - 修正後，由 `scratchpad/t50b/withdb.sh` 建立 2 個 `statscenter_rvt50b_` 開頭的資料庫（實機、全套各一），建立前確認不存在，結束都已刪除；媒體檔放在 mktemp 目錄，一併刪除。
  - 結束時查詢 `statscenter_rvt50%` 已沒有任何資料庫。
- **中止全套測試的方式要說明**：我用了 `pkill -f "pytest /Users/kris/statscenter/backend/tests"`，這個模式也會比對到其他審查者同時在跑的同一套 pytest。執行後立刻查 `pgrep`，沒有任何 pytest 或 `withdb.sh` 行程，但無法排除當下有其他人的 pytest 被一起中止。**若 sc-reviewer-agy 在 03:21 左右（本機時間）有 pytest 異常中斷，可能是我造成的，請重跑。**
- **本機服務**：uvicorn 18956、Vite 15956，已關閉，沒有殘留行程或在聽的連接埠。
- **其他限制**：沒有任何 git 寫入，handoff 沒有新的 `__pycache__`，不讀 `backend/.env`，沒有連正式環境。
- **golden 圖片**：`fixtures/golden/01_standard_7inning_game/scoreboard.png` 與 `06_walkoff_game/scoreboard.png` 為已修改（T45 有意修改；我跑的後端全套也會重寫），依指示不還原。
- **截圖**：`/private/tmp/claude-501/s/169030549867/scratchpad/t50b/shots/`（`notice_375`、`lost_375|1320`、`preview_fail_375|1320`、`del_*`）。


## M03 — 審查 3

- **審查結論**：**PASS**
- **發現**：嚴重 0、重要 0、細節 0
- **必修項目**：無
- **審查範圍**：M03 補充 3（配合已通過之 T50 媒體牆刪除確認視窗），僅改動 `docs/manual/`（`StatsCenter使用手冊.pdf` 49 頁、`manual.html` 3.12 與 5.4 節、`images/` 62 張截圖含新增 `media_delete_dialog.jpg` 與重拍圖、`tools/`）。確認未改動任何 `backend/` 或 `frontend/src/` 程式碼（工作樹內 `MediaWall.tsx`/`MediaWall.test.tsx` 屬 T50）。

### 實跑指令與結果
| 驗證項目 | 結果 |
|---|---|
| `swift docs/manual/tools/pdftool.swift render docs/manual/StatsCenter使用手冊.pdf <mktemp -d> all 1.5` | 退出碼 0，輸出 **49 張** `page-001.png`～`page-049.png`（於 `/var/folders/ms/3lctz_rx1sq1c8fxt99_r9j80000gn/T/tmp.FcfNAVph0M`） |
| `pdftool.swift text`＋Python 自動化掃描 | 8 組敏感／內部字串 **0 筆**、15 組舊用詞（含「不會再詢問」）與半形中文括號 **0 筆**、目錄 53 條目頁碼 **0 誤差**、62 張截圖 100% 對應（0 缺檔 0 孤檔） |
| 目視檢查 PDF **p.25–40**＋封面／目錄（p.1–3）＋抽查（p.12、21、41、44、49，共 24 頁）＋全部 11 張新增／重拍截圖 | 0 安全洩漏、0 舊用語、0 孤立標題／表頭、0 缺字或裁切；`media_delete_dialog.jpg`（p.30）與 10 張重拍圖清晰無異常 |
| 本機實機瀏覽器核對 3.12 與 5.4 節（暫存庫 `statscenter_rvm03c_live_20261220`、uvicorn `18851`、Vite `15851`，結束已關服刪庫） | **4 / 4 全數通過**，三種類型確認視窗、取消／確認、已被他人刪除提示、球隊管理員權限與手冊逐字一致 |

### 複審項目逐項確認
1. **PDF 版面與目錄（p.25–40、p.1–3、抽查頁）**：
   - 目錄全部 53 條目起頁與實際頁碼 100% 吻合（含 `3.12` p.29、`3.13` p.30、`4` p.32、`5.4` p.36、`6` p.37、`7` p.40）。
   - p.29–30（3.12 節）完整說明照片、影片連結與其他連結確認視窗，p.30 頂部 `media_delete_dialog.jpg` 清楚呈現標題「確定要刪除這張照片？」、說明「刪除後會永久移除這張照片與檔案，無法復原。」、置中縮圖預覽與「取消」「確認刪除」按鈕；p.36（5.4 節）已移除「不會再詢問」並改為引用確認視窗與「確認刪除」。
   - 全書無空白頁、無孤立標題／表頭、無安全外洩、無舊用詞；62 張截圖檔名與 `manual.html` 一一對應。
2. **本機實機核對（3.12 與 5.4 節）**：
   - **照片刪除（聯盟管理員）**：跳出「確定要刪除這張照片？」、「刪除後會永久移除這張照片與檔案，無法復原。」並附縮圖預覽；按「取消」保留、按「確認刪除」移除（0 原生 `confirm`）。
   - **影片連結刪除（聯盟管理員）**：跳出「確定要刪除這個影片連結？」、「刪除後會從媒體牆永久移除這個影片連結，無法復原。」並顯示完整網址，按「確認刪除」移除。
   - **其他連結與已被他人刪除（聯盟管理員）**：跳出「確定要刪除這個連結？」並顯示完整網址；視窗開啟期間由背景 API 先刪除該則媒體後再按「確認刪除」，視窗關閉並顯示「這則內容已被刪除。」。
   - **球隊管理員權限（5.4 節）**：於含 4 則媒體（3 則聯盟管理員上傳、1 則自己上傳）的媒體牆僅對自己上傳那 1 則顯示「刪除」按鈕；確認視窗顯示完整網址，取消保留、確認刪除移除。

### 執行方式與環境
- 暫存庫 `statscenter_rvm03c_live_20261220` 結束已刪除（`psql -lqt` 確認無殘留）；本機服務（`18851`、`15851`）已終止（`lsof` 確認無殘留）；PDF 轉圖輸出於 `/var/folders/ms/3lctz_rx1sq1c8fxt99_r9j80000gn/T/tmp.FcfNAVph0M`；未讀 `backend/.env`、未連正式環境、未執行任何 git 寫入或 `git checkout`。


## T51 — 審查 1
- **結論**：**PASS**
- **發現**：嚴重 0、重要 0、細節 2
- **必修項目**：無
- **審查範圍**：T51（`public.invitations` 啟用 RLS）。工作樹內 `backend/` 與 `frontend/` 改動僅限以下 T51 檔案（基準 `025b9f7`）：
  - 新增：`backend/app/migrations/versions/20261221_0024_enable_rls_invitations.py`、`handoff/t38/migrate_0024.sql`
  - 修改：`backend/tests/test_migrations.py`、`backend/tests/test_life_settlement.py`（另 `handoff/BASEBALL_LIFE_TASKS.md` 僅新增 T51 追蹤列）
  - 確認無其他 `backend/` 或 `frontend/` 改動。

### 實跑指令與結果
| 驗證項目 | 結果 |
|---|---|
| `cd backend && .venv/bin/ruff check app tests` | 通過（`All checks passed!`） |
| 全套 `pytest -q`（專用暫存庫 `statscenter_rvt51_pytest_20261221`、`STORAGE_BACKEND=local`、暫存 `MEDIA_LOCAL_DIR`，結束已刪庫） | **992 passed**, 1 warning（Starlette `httpx` deprecation）in 384.51s |
| `alembic upgrade 20261220_0023:head --sql` 離線輸出比對 | 與 `handoff/t38/migrate_0024.sql` L22–26 逐字一致，無手改 |
| 本機暫存庫實測 `migrate_0024.sql`（`statscenter_rvt51_sql_20261221` vs `statscenter_rvt51_alembic_20261221`，含模擬 `backup_20261221` 與 `public.roster_change_requests`） | 從 `20261220_0023` 執行成功；40 個 `public` relation 狀態與 `pg_dump --schema-only`（3,940 行，除隨機 `\restrict` token 外）與 `alembic upgrade head` **完全一致**；第二次重跑於 L18 被擋（exit code 3，維持 `20261221_0024`） |
| 負面與回滾實測（不開 `ON_ERROR_STOP`，模擬 SQL Editor 執行到 `COMMIT;`） | (a) 版本 `0022` 觸發 L18 `RAISE EXCEPTION` → `ROLLBACK`；(b) 新增 `public.adhoc_no_rls` 觸發 L44 結尾檢查 → `ROLLBACK`，`ver=20261220_0023`、`invitations.relrowsecurity=f`；(c) `public.users` 設 `FORCE` 觸發 L44 結尾檢查 → `ROLLBACK`，`ver=20261220_0023`、`invitations.relrowsecurity=f` |
| RLS 角色實測（`rvt51_anon_test` 與 `rvt51_owner_test`，皆為 `NOSUPERUSER NOBYPASSRLS`） | 非擁有者 `anon` 具完整表權限仍 `SELECT=0`、`INSERT` 報 RLS 違規（exit 1）、`UPDATE 0`、`DELETE 0`；非 superuser 表擁有者 `owner` 可正常 `SELECT=1`、`UPDATE 1` |
| 防回歸負面測試（`statscenter_rvt51_neg_20261221`） | 建 `public.future_forgot_rls` 不開 RLS → `_public_tables_without_rls` 立刻抓出 `{'future_forgot_rls'}`；加 `FORCE` → `_public_tables_with_forced_rls` 立刻抓出 `{'future_forgot_rls'}` |

### 逐項審查結果
1. **Migration `0024` 與 downgrade 正確性**：
   - `revision = "20261221_0024"`、`down_revision = "20261220_0023"`，銜接正確。
   - `upgrade()` 僅執行 `ALTER TABLE public.invitations ENABLE ROW LEVEL SECURITY`（不建 policy、不設 `FORCE`），與 `0010`/`0011`/`0014`/`0015`/`0018`–`0022` 完全一致；`downgrade()` 執行 `ALTER TABLE public.invitations DISABLE ROW LEVEL SECURITY`，不動任何資料，升降循環已在 `test_0024_enables_rls_on_invitations_and_downgrades_cleanly` 與獨立實驗驗證通過。
2. **「後端連線角色不受 RLS 影響」判斷查證**：
   - 對照 `DEPLOY.md:35`、`backend/.env.example:8`、`handoff/t38/ROLLOUT.md:96`，後端透過 `DATABASE_URL` 以 Supabase `postgres`（`postgres.<project_ref>`）連線；`backend/app/db/session.py` 走純 SQLAlchemy 連線，`backend/app/services/storage.py` 僅於圖片儲存使用 `SUPABASE_URL`/`SUPABASE_SERVICE_KEY`，全後端未經 PostgREST 查資料表。
   - 既有 33 張 `public` 資料表（`0010`、`0014`、`0015`、`0018`–`0022`）皆採相同「開啟 RLS、無 policy、無 `FORCE`」模型並在正式環境正常運作；獨立實測亦驗證即使非 superuser 且 `NOBYPASSRLS`，只要為表擁有者且未設 `FORCE`，讀寫 `public.invitations` 均不受限，而模擬 PostgREST `anon` 角色完全無法讀寫。此判斷成立。
   - 附註：此前提仰賴後端持續以表擁有者（或具 `BYPASSRLS` 角色）連線；若未來改用低權限非 owner DB role，將影響全站所有表（不只 `invitations`），需另行設計 policy 或角色屬性。
3. **`backend/tests/test_life_settlement.py` 改動**：
   - 僅修改 `_drop_token_version_added_above`（L903–915），由硬編碼 `!= "20261220_0023"` 改為以 `ScriptDirectory.iterate_revisions(current, "base")` 檢查 `"20261220_0023" not in applied`。原因正確：`test_o01_...` 在 `finally` 重複呼叫該輔助函式時，若 `head` 已是 `0024`，舊寫法會誤將 `0023` 正常建立的 `users.token_version` 刪除。測試本體與所有斷言完全未改動、未削弱。
4. **`backend/tests/test_migrations.py` 新測試防回歸能力**：
   - `test_upgrade_head_on_empty_db` 與 `test_downgrade_base_then_upgrade_head_is_clean` 皆斷言 `_public_tables_without_rls(conn) == set()`（查詢 `pg_class` 條件為 `n.nspname = 'public' AND c.relkind IN ('r', 'p') AND NOT c.relrowsecurity`，涵蓋 `alembic_version` 與任何新建一般表／分區表），加上 `test_upgrade_head_on_empty_db` 同時斷言 `_public_tables_with_forced_rls(conn) == set()`。
   - 負面測試確認未來任何 migration 新增 `public` 資料表漏開 RLS 或誤設 `FORCE` 皆會立即失敗。
5. **`handoff/t38/migrate_0024.sql` 結尾全表檢查對正式環境非 migration 表的影響與回滾安全性**：
   - **`backup_*` 與 Supabase 系統 schema（`auth`/`storage`/`realtime`/`extensions` 等）**：結尾檢查限定 `n.nspname = 'public'`，不會掃到其他 schema，已實測 `backup_20261221` 含未開 RLS 表不影響升級。
   - **Materialized view／view（如 `mv_batting_season`、`mv_pitching_season`）**：`relkind IN ('r', 'p')` 已正確排除非表物件。
   - **`public.roster_change_requests`**：`20260903_0011` 已於 `0011` 對其 `ENABLE ROW LEVEL SECURITY`（不設 `FORCE`），且 Kris 已在 Supabase 後台確認正式庫除 `invitations` 外其餘表皆已開啟 RLS，實測不會誤擋。
   - **萬一正式庫 `public` 仍有未知的未開 RLS 表（或手動建表／裝在 `public` 的 extension 表）而觸發結尾檢查**：整份腳本包在 `BEGIN; ... COMMIT;` 單一交易內，實測即使未設 `ON_ERROR_STOP` 一路跑到 `COMMIT;`，Postgres 仍會把已中止的交易轉為 `ROLLBACK`，`alembic_version` 維持 `20261220_0023`、`invitations.relrowsecurity` 維持 `false`，零殘留變更，並直接印出缺漏表名供判斷處理。

### 細節（非必修）
1. `backend/tests/test_migrations.py:64-68`：`test_downgrade_base_then_upgrade_head_is_clean` 在二次 `upgrade head` 後驗證了 `_public_tables_without_rls(conn) == set()`，可選擇性一併補上 `_public_tables_with_forced_rls(conn) == set()` 與 `test_upgrade_head_on_empty_db:47` 對齊。
2. `backend/tests/test_life_settlement.py:912`：`_drop_token_version_added_above` 若在資料庫為空（`current is None`）時被呼叫，Alembic `iterate_revisions(None, "base")` 會展開全部 revisions（含 `0023`）而跳過 DROP；雖現行呼叫路徑必定已有 revision（`0018` 或 `head`），若要更防呆可在 `current is None` 時直接視為空集合。

### 執行方式與環境
- 專用暫存庫（`statscenter_rvt51_pytest_20261221`、`statscenter_rvt51_sql_20261221`、`statscenter_rvt51_alembic_20261221`、`statscenter_rvt51_neg_20261221`）與暫存測試角色（`rvt51_anon_test`、`rvt51_owner_test`）皆已刪除，已透過 `psql` 確認零殘留。
- 未讀取 `backend/.env`、未連正式環境、未執行任何 git 寫入或 `git checkout`；`git status --short` 確認 `fixtures/golden/` 未受改動。

## T52 — 審查 1

審查者：sc-reviewer（Claude）。範圍：sc-coder2 的 T52（純前端），即 `lib/roles.ts`、`RequireRole.tsx`、`App.tsx`、`AppLayout.tsx`、`LoginPage.tsx`、`api/client.ts`、`auth/viewLeague.ts`、`auth/AuthContext.tsx` 與 `RequireRole.test.tsx`。

### 結論：PASS

沒有必修。super_admin 從各入口進站都會到 `/admin/leagues`，不顯示「無法載入賽程」，也不發出缺 league 的請求。另外三種角色與訪客，在正常路由上的行為和修改前相同。細節 3 項，不擋。

### 實測方式
- 本機建暫存庫 `statscenter_rvt52_20261221T143342_4daecf09`（alembic upgrade 加 seed），已刪除。
- 在暫存庫裡建了一個 super_admin `root@rv.demo`（直接寫入 users），並用邀請流程建立 power `cap@rv.demo` 與 user `usr@rv.demo`；admin 用 seed 的 `admin@demo-league-a.demo`。
- 後端跑在 18952 埠，新版前端跑在 Vite 15952 埠。
- 對照組：把修改前的 8 個檔案用 `git show HEAD:` 讀出，放進 scratch 的一份前端複本，用 Vite 15953 埠啟動（瀏覽器用 `--disable-web-security` 繞過 CORS）。新舊兩版跑同一組腳本比較。
- 工具是 Playwright（Chromium），寬度 1320 與 375 各跑一輪 super_admin 全流程，兩種寬度結果相同。
- 判斷「缺 league 的請求」的方式：super_admin 沒在檢視聯盟時，除了 `/me`、`/admin/leagues*`、`/auth/*` 之外，任何 GET 都算違規。結果每一項都是 0 筆。
- 全程沒有原生對話框。

### 1. super_admin 的各個入口
- **已登入直接開 `/`、重新整理**：到 `/admin/leagues`。
- **直接輸入下列網址**，全部到 `/admin/leagues`，沒有錯誤訊息，也沒有聯盟範圍的請求：
  - `/games`、`/schedule`、`/standings`、`/leaderboards`、`/teams`、`/teams/1`、`/players/1`
  - `/games/1/boxscore`、`/reports/1`、`/games/new`、`/games/1/score-entry`、`/my-team`
  - `/life`、`/life/collection`、`/admin/life`
  - `/nope`、`/foo/bar/baz`、`/games/abc/xyz`
- **`/account/password`**：留在原頁。
- **品牌標誌**：連結是 `/admin/leagues`，點擊後也到那裡。
- **檢視聯盟 A 時**：
  - 頁首有唯讀 Banner，品牌連結是 `/games`。
  - `/` 與 `/nope` 到 `/games`；`/standings` 正常顯示。
  - `/schedule`、`/my-team`、`/games/new` 都回到 `/games`。
  - 所有 GET 都帶 `league_id=1`。
  - 在 `/standings` 重新整理，仍在檢視中（`viewLeagueId=1`）。
- **結束檢視**：到 `/admin/leagues`，`viewLeagueId` 被清除。之後開 `/`、`/games`、`/nope`，以及點品牌標誌，都到 `/admin/leagues`。
- **未登入時開下列網址，再以 super_admin 登入**：
  - `/`、`/games`、`/schedule`、`/nope`、`/admin/leagues` 都到 `/admin/leagues`。
  - `/account/password` 回到 `/account/password`。

### 2. 其他三種角色與訪客
- **admin、power、user 的首頁與兜底**：`/`、未知網址、品牌標誌都到 `/games`。
- **被 RequireRole 擋下後的去處**（都是 `/games`）：
  - power：`/schedule`、`/games/new`、`/admin/leagues`、`/admin/life`。
  - user：上述網址再加上 `/my-team`。
  - admin：`/my-team`、`/admin/leagues`。
- **有權限的頁面**照常開啟：admin 的 `/schedule`、`/games/new`、`/admin/life`；power 的 `/my-team`。
- **登入後回到原頁 `from`**：
  - `/teams/1`、`/standings`、`/account/password` 都回到原頁。
  - admin 的 `/schedule` 回到 `/schedule`。
  - 沒權限的頁面先回原頁，再被擋到 `/games`。
  - `/` 與 `/nope` 到 `/games`。
- **與修改前對照**：對照組跑出的結果相同。

### 3. 新增的 `path="*"`
- **沒有吃掉既有路由**：所有已定義的路由都照常匹配。
- **公開頁與分享連結**：先把 A 聯盟設為公開，並發佈一篇戰報。`/p/demo-league-a`、`/p/demo-league-a/reports`、`/p/demo-league-a/reports/1` 不論訪客或已登入都正常顯示，`/invite/abc` 也正常。新舊兩版相同。
- **唯一的行為變化：不存在的網址**（屬於預期內）。
  - 例如 `/nope`、`/p`、`/invite`、`/p/<slug>/nope`、`/p/<slug>/reports/1/x`。
  - 以前任何人開都是整頁空白。
  - 現在訪客會被帶到 `/login`，已登入者會到自己的首頁。
  - 這算改善，但嚴格來說「未登入訪客」的這部分行為有改變，請 planner 知悉。
  - 戰報分享連結打錯字時，訪客會看到登入頁，而不是「找不到」的頁面（見細節 1）。

### 4. 等待 `/me` 與 `/me` 失敗時
- **`/me` 延遲 2 秒時**：super_admin 從 `/`、`/games`、`/nope`、`/schedule` 進站，都靠 token 角色立刻導到 `/admin/leagues`。過程中只有短暫空白再接頁面內容，沒有閃出錯誤，也沒有聯盟範圍的請求。admin 的 `/` 立刻到 `/games`。
- **`/me` 持續回 500 時**（新舊對照，觀察 20 秒）：
  - **修改前**：super_admin 在 `/games` 與 `/admin/leagues` 之間來回導向，20 秒內導航 9 到 12 次、`/me` 打了 11 次，還出現一次 403，畫面一直是骨架。
  - **修改後**：不再來回跳。`/me` 依預設重試，共 4 次（約 7 秒）後停在 `/admin/leagues`。
  - **但停下後畫面是空的**：主區塊沒有內容，也沒有錯誤訊息或重試按鈕；頁首只剩品牌（沒有導覽列）。原因是 `RequireRole` 把它導回自己所在的頁，畫面就沒有內容（見細節 2）。
  - **其他角色**：admin 與 user 在 `/schedule` 遇到 `/me` 失敗時，會一直停在骨架，修改前也是如此，和 T52 無關。

### 5. 清除 `viewLeagueId` 的範圍
- **清除時機**：`clearViewLeague()` 只在 `clearAccountData` 裡呼叫，也就是登入、登出、`markAuthenticated`（接受邀請）、登入過期（refresh 失敗）四個時點。
- **正常操作時不會被清掉**：
  - 重新整理不會清。
  - 換 access token 不會清。實測方式是把 access token 改壞，讓它觸發 401、`/auth/refresh`、拿到新 token；之後 `viewLeagueId` 仍是 1，Banner 也還在。
- **登入過期**：檢視 B 聯盟時登入過期，會被帶到 `/login`，`viewLeagueId` 已清除；再以 super_admin 登入，回到 `/admin/leagues`。
- **同分頁換帳號**：檢視 B 聯盟時登入過期，改用 A 聯盟 admin 登入，到 `/games`，`viewLeagueId` 為 null。以 30 毫秒間隔取樣，沒有看到 B 聯盟的舊資料閃現（新舊兩版相同）。
- **沒有超出需要**：`clearViewLeague` 只清 sessionStorage 並通知訂閱者，不呼叫 `queryClient.clear()`。sessionStorage 以分頁為單位，不會影響其他分頁。

### 6. `tokenRole`
- **修改正確**：先把 Base64URL 轉回標準 Base64，再補 `=` 到 4 的倍數。
- **測試結果**：用 Node 測了長度除以 4 餘 0、2、3 的 payload（含 `-`、`_` 與中文），新舊版本都正確取得角色。空字串、沒有第二段、亂碼、`role` 不是字串時都回 null。
- **實際影響**：瀏覽器與 Node 的 `atob` 本來就接受沒補 `=` 的輸入，所以這個修改在實務上沒有行為差異，屬於防呆，無害。

### 7. 改動範圍
- **只動前端**：T52 只改了前端 9 個檔案。
- **工作樹裡其他改動不屬於 T52**：`backend/app/api/reports.py`、`report_render.py`、`report_template.py`、`test_report_image.py`、`DEPLOY.md`、golden 圖片、`10_reopen_correction_refinalize/expected.json`、`handoff/BASEBALL_LIFE_TASKS.md`，屬於 T53 或其他工作，不在本次範圍。
- **多餘但無害**：`RedirectSuperAdmin` 改用 `homePathFor`。所有掛著它的路由都在 `RequireLeagueForSuperAdmin` 之內，所以「沒在檢視」這條分支實際上走不到。
- **測試**：`RequireRole.test.tsx` 新增的測試涵蓋以下情境：
  - 未登入的 super_admin 從 `/` 或 `/games` 登入。
  - admin 登入後回到 `/schedule`。
  - 品牌連結在三種狀態下的目標。
  - 非 JWT token 時改靠 `/me` 判斷。
  - 檢視中開不存在的網址。

### 細節（不擋）
1. **不存在的網址一律走登入**：`path="*"` 放在 `RequireAuth` 之內，所以訪客開到不存在的網址（含打錯字的 `/p/<slug>/…` 公開連結）都會被帶到登入頁。如果希望公開連結打錯時顯示「找不到」，可在 `/p/:slug` 底下另加 `*`，或在 RequireAuth 之外放一個公開的 NotFound 頁。
2. **`/me` 失敗後畫面空白**：super_admin 在 `/admin/leagues` 遇到 `/me` 失敗、重試用盡後，`RequireRole` 會導回自己所在的頁，畫面空白，沒有任何提示。建議在 `meQuery.isError` 時顯示錯誤訊息與「重試」，不要導向。這是既有問題（修改前是無限來回跳），T52 已有改善。
3. **`RedirectSuperAdmin` 的修改**：「沒在檢視」的分支目前走不到。保留無害，也可以還原以縮小改動。

### 實跑檢查
| 項目 | 結果 |
|---|---|
| 前端 `tsc -b` | rc=0 |
| 前端 `eslint .` | 0 錯誤，8 個警告（和之前相同） |
| 前端 `vitest run` | 52 個檔案，505 項全過（T50 審查 2 時為 495） |
| 前端 `npm run build` | 成功 |

後端全套本次沒有指定，也沒有跑。T53 正在同一工作樹修改後端與 golden 圖片。

### 環境
- **暫存庫**：`statscenter_rvt52_20261221T143342_4daecf09` 已由腳本自行刪除，`statscenter_rvt52%` 開頭的資料庫已一個不剩。
- **服務**：18952、15952、15953 三個埠已關閉。對照用的前端複本已刪除。
- **限制遵守**：
  - 沒有任何 git 寫入（只用了 `git diff`、`git show`、`git status`）。
  - 沒有讀 `backend/.env`；沒有連正式環境。
  - handoff 沒有留下新的 `__pycache__`。
- **golden 圖片**：仍是已修改狀態，依指示沒有還原（T53 的改動）。
- **截圖**：在 `/private/tmp/claude-501/s/169030549867/scratchpad/t52/shots/`。


## T53 — 審查 1
- **結論**：**PASS**
- **發現**：嚴重 0、重要 0、細節 4
- **必修項目**：無
- **審查範圍**：T53（含補充 1，戰報圖字型改為隨程式附帶、CSP＋`file://`、`ReportFontError` 503、`TEMPLATE_VERSION = "3"`）。
  - 修改：`backend/app/services/report_template.py`、`backend/app/services/report_render.py`、`backend/app/api/reports.py`、`backend/tests/test_report_image.py`、`fixtures/golden/01_standard_7inning_game/scoreboard.png`、`fixtures/golden/06_walkoff_game/scoreboard.png`、`fixtures/golden/10_reopen_correction_refinalize/expected.json`、`DEPLOY.md`
  - 新增：`backend/app/assets/fonts/`（3 字型＋3 OFL 授權檔＋`README.md`）、`backend/tests/test_report_fonts.py`、`handoff/t53/`（`README.md`、`compare/` 25 張、`proof/` 4 檔、`deploy/` 3 張）
  - 確認未改動 `render.yaml`、`backend/Dockerfile`、`.github/`（CI）；工作樹中 T52 前端檔案不在本次範圍。

### 實跑指令與結果
| 驗證項目 | 結果 |
|---|---|
| `cd backend && .venv/bin/ruff check app tests` | 通過（`All checks passed!`） |
| 全套 `pytest -q`（專用暫存庫 `statscenter_rvt53_pytest_20261221`、`STORAGE_BACKEND=local`、暫存 `MEDIA_LOCAL_DIR`，結束已刪庫） | **999 passed**, 1 warning in 389.99s；重跑後兩張 golden PNG SHA-1 與 `handoff/t53/README.md` 逐字相符（`c8ac180a…`、`fabce9b4…`） |
| 官方來源 SHA-256 獨立比對（從 GitHub raw `notofonts/noto-cjk@Sans2.004`、`jpt/barlow@v1.408`、`JetBrains/JetBrainsMono@v2.304` 下載至暫存目錄比對後刪除） | **6 / 6 全數相符**（3 個字型檔＋3 個 OFL 授權檔皆與官方原檔逐位元一致） |
| EXP 1：CDP `CSS.getPlatformFontsForNode` 掃描全部 DOM 節點（含 `.status-pill`「提前結束・扣殺(超過分差)」）＋移除全部系統字型名稱比對 | 全部 476 個字形（Noto Sans CJK TC 286、JetBrains Mono 162、Barlow Condensed 28）皆 `isCustomFont=True`、系統字型 `0`；移除所有系統字型備援名後 PNG **SHA-256 逐位元完全相同** |
| EXP 2：紅隊 `file://`＋CSP 注入（inline/external/`file://` `script`、`img`、`iframe`、`link stylesheet`、`style` 內 `@import` 與 `background-image`、`object`、指向 `secret.txt` 的 `@font-face`）＋暫存目錄權限與清理實測 | 外部本機 HTTP server 收到 **0 個請求**；DOM 探針確認 `0` 本機檔讀取、`0` 外部資源載入、`0` script 執行、`0` CSS 套用（14 條 CSP 違規攔截），3 個附帶字型仍全數 `loaded`；`@font-face` 指向 `secret.txt` 觸發 `ReportFontError` 拒絕出圖；暫存目錄權限 `0o700`，正常結束與損毀字型拋 `ReportFontError` 後 `$TMPDIR` 皆 `[]` 零殘留 |
| EXP 3：獨立記憶體與時間基準（`HEAD` 改前 5 次 vs `T53` 改後連續 6 次） | 單次耗時中位數：改前 **0.924s** → 改後 **0.440s**（快約 2×）；process tree 峰值 RSS（Python＋driver＋Chromium）：改前 **574.0 MiB** → 改後 **619.5 MiB**（**+45.5 MiB**）；連續 6 張 Python RSS 穩定於 `66.3–70.5 MB`，無累積洩漏 |
| EXP 4：非 editable wheel 打包驗證（`pip wheel --no-deps backend`） | 建出 `statscenter_backend-0.1.0-py3-none-any.whl`（144 檔），其中 `app/assets/` 為 **0 檔**；`backend/Dockerfile` 使用 `pip install -e ".[dev]"` + `COPY . .`，確認找得到字型檔 |
| EXP 5：本機實機前後端驗證（暫存庫 `statscenter_rvt53_live_20261221`、uvicorn `18853`、Vite `15853`，模擬 `template_version='2'` 舊快取與 `stale-v2-tofu.png`，截圖存於 `/var/folders/ms/3lctz_rx1sq1c8fxt99_r9j80000gn/T/tmp.OZSbSOnEm4`） | 公開戰報 API 回 `image_url=None`、`Cache-Control: public, max-age=60`；公開戰報頁於 **375px** 與 **1320px** 無圖時均 `imgs=0`、`overflowX=False`、0 console error、0 4xx/5xx；登入成員開 Boxscore 自動重產（`template_version="3"`、`cached=False`、`naturalWidth=2048`）並從 storage 刪除 `stale-v2-tofu.png`；重產後公開頁於 375px／1320px 正常顯示中文戰報圖 |
| 視覺逐張檢查（共 31 張：`handoff/t53/compare/` 25 張、`proof/missing_glyph_mac.png` 1 張、`deploy/` 3 張、`fixtures/golden/01,06` 2 張＋本次實機 375/1320 截圖 4 張） | 全數無豆腐字／亂碼；14 張 golden 對照圖、2 張 golden 原圖與 9 張 layout variant 皆無退步（`names_mixed_rare` 縮減截斷優於改前）；僅 `p4x4`/`p6x6` 既有溢位有底緣半字裁切微差（見細節 1） |

### 九項審查要求逐項判定
1. **獨立驗證使用附帶字型與無系統字型環境限制**：
   - CDP `CSS.getPlatformFontsForNode` 確認全頁文字（含 `.status-pill`）100% 來自 3 個附帶字型（`isCustomFont=True`），且拿掉所有系統字型備援名後產出 PNG 逐位元完全相同。
   - **環境限制說明**：審查機為 macOS 且未安裝 Docker；macOS Chromium 透過 CoreText 載入系統字型，不受 `FONTCONFIG_FILE` 控制，因此本機無法以 fontconfig 或無字型 Linux 容器直接停用系統字型。但透過上述「全節點 CDP `isCustomFont=True`」＋「移除系統字型名稱後 PNG 逐位元相同」＋「缺檔／損毀檔時 `_check_fonts_present()` 與 `_LOAD_FONTS_JS` 均拒絕出圖」，已充分證明執行期不依賴主機字型。
2. **字型官方 SHA-256 與授權合規**：
   - 獨立從三個官方 GitHub tag 下載原檔計算 SHA-256，6 個檔（3 字型＋3 OFL 授權檔）100% 吻合，未經竄改。
   - 三份皆為完整 **SIL Open Font License 1.1**（`OFL-NotoSansCJK.txt`、`OFL-Barlow.txt`、`OFL-JetBrainsMono.txt`），條款第 2 條明確允許未修改原檔連同授權與版權聲明一併隨軟體散布。
3. **`file://` 暫存檔安全性**：
   - **HTML escape 全盤檢查**（`report_template.py`）：所有使用者輸入字串（`league_name`、`game_code`、`game_date`、`venue`、`home_team_name`、`away_team_name`、`end_reason`、投手 `name`/`badge`/`ip`/`era`、亮點 `player`/數值、`mvp_name`）皆經 `_e()`（`html.escape(..., quote=True)`），且完全不進 `<style>` 或 HTML 屬性；僅 DB 整數欄位（局數、分數、統計整數）直接插值。
   - **CSP 第二道防線**：`_CSP = "default-src 'none'; font-src file:; img-src data:; style-src 'unsafe-inline'"` 經紅隊實測完全阻擋 `script`、`img`、`iframe`、`link`、`style`/`@import`/`background-image`、`object` 存取 `file:///` 或外部 URL；即使將 `@font-face` 指向本機非字型檔也會因字型載入失敗拋 `ReportFontError` 而中止出圖。
   - **暫存檔生命週期**：`tempfile.TemporaryDirectory(prefix="report-")` 建立於 `$TMPDIR`，實測權限為 `0o700`、隨機目錄名且受 `render_lock` 序列化無併發衝突；正常完成或拋 `ReportFontError`／例外離開 `with` 後皆立即刪除零殘留（僅行程遭 `SIGKILL`/OOM 強殺時最多遺留 1 個目錄）。
4. **`ReportFontError` 與其他產圖失敗的 API／前端行為**：
   - `ReportFontError` 由 `backend/app/api/reports.py:85-90` 轉為 JSON `503`（`code: "report_image_unavailable"`，經 `ApiError` handler 帶 CORS 標頭）並寫 error log；發生於 `db.commit()` 前，**不快取壞圖、不刪既有舊快取**。
   - 字型檔不存在時 `_check_fonts_present()` 在啟動 Chromium 前即失敗，不耗記憶體；字型損毀時單次啟動受 `render_lock` 序列化。
   - 前端 `BoxscorePage.tsx:254-277` 設定 `retry: false`（覆蓋 `queryClient.ts` 全域 retry），單次載入不反覆自動重試，失敗顯示中文「戰報圖產生失敗，請稍後再試。」；背景預產 `generate_report_image_job` 攔截例外僅記 log 不影響完賽。
5. **`TEMPLATE_VERSION = "3"` 影響（實機 375px / 1320px 驗證）**：
   - 公開 API `backend/app/api/public.py:377-387` 只回傳 `template_version == "3"` 的快取，且註明匿名訪客永不觸發 Playwright；未重產前 `image_url: null`（`Cache-Control: public, max-age=60`）。
   - 實機驗證 375px 手機與 1320px 桌機公開戰報頁無圖時版面乾淨自然、無破圖／無錯誤／無水平捲動（系統無獨立 OG／分享預覽頁，分享連結即 `/p/:slug/reports/:reportId`）。
   - 登入成員開啟 Boxscore 會自動重產為 `"3"`，並以新 UUID key 儲存（無覆寫衝突）後刪除舊檔；永遠沒被開啟的舊場次其 v2 檔案會留在 storage 直到下次有人開啟 Boxscore 或重開修訂，但公開頁已不會引用。
6. **對照圖與 11 種 layout variant 視覺檢查**：
   - 14 張 golden 對照圖、2 張重產 golden 原圖、9 張 layout variant、`missing_glyph_mac.png`、`deploy/*.png` 全部清晰無豆腐字、無新增退步（`names_mixed_rare` 英文隊名截斷反而少於改前）。僅既有溢位案例 `p4x4`/`p6x6` 有細節 1 所述底緣半字裁切微差。
7. **記憶體與時間（512 MB 主機風險）**：
   - 耗時減半（0.924s → 0.440s）；進程樹峰值 RSS 增加約 45.5 MiB（574.0 → 619.5 MiB），連續產 6 張無累積洩漏。見細節 3。
8. **`pip install -e .` 以外的安裝方式**：
   - `backend/Dockerfile` 採用 `pip install -e ".[dev]"` + `COPY . .`，可正確找到字型檔。
   - 非 editable 安裝（`pip install .` / wheel）目前不會包含 `app/assets/`，見細節 2。
9. **改動範圍**：
   - `render.yaml`、`backend/Dockerfile`、`.github/` 皆未改動；`backend/` 變更嚴格限於 T53。

### 細節（非必修）
1. **既有溢位圖底緣半字裁切**（`handoff/t53/compare/cmp_ex_p4x4.png`、`cmp_ex_p6x6.png`）：原本改前就已超出投手卡區域被裁掉；改後因每張投手卡矮約 1px，原本完全落在視窗外的下一位投手姓名頂部約 4–5px 露進卡片底緣被水平腰斬。不影響正常容量（3×3、5×1 均完整容納），僅為既有溢位場景之微幅視覺差異。
2. **非 editable 安裝未納入 `app/assets/`**（`backend/pyproject.toml`）：實測 `pip wheel --no-deps backend` 建出之 wheel 不含 `app/assets/fonts/*` 與既有 `app/assets/dawn-field.jpg`。現行 Render 與 `Dockerfile` 皆用 editable 安裝不受影響，且 `backend/app/assets/fonts/README.md:38` 已註明；若日後改用 `pip install .` 或 wheel 部署，需先在 `pyproject.toml` 補上 `package-data`。
3. **512 MB 實例記憶體餘裕**：附帶完整版 30.7 MB Noto CJK 使單次產圖進程樹峰值 RSS 增加約 45.5 MiB（macOS 含重複計算共用記憶體）。雖 `render_lock` 防止多 Chromium 併發且連續產圖不累積，仍建議部署後於 Render 後台觀察實際產圖時的 Memory 峰值，若逼近 512 MB 可退回 `handoff/t53/README.md` 已測過的 10 MB `NotoSansTC` 子集。
4. **防禦深度與其他例外微調空間**：
   - `backend/app/services/report_template.py:65`：若把 CSP `font-src file:` 進一步收斂為 `FONTS_DIR.as_uri() + "/"`，可連非字型目錄的本機 `file:` 讀取嘗試也直接阻斷（現行雖已由全欄位 HTML escape 與 `ReportFontError` 防護）；另註記若未來有人在 `<head>` 引入未跳脫輸入，CSP 依瀏覽器規範不擋 `<meta http-equiv="refresh">`，維持 `<head>` 零使用者輸入即可避免。
   - `backend/app/api/reports.py:85-90`：目前僅攔截 `ReportFontError` 轉 503；若 Chromium 逾時（`PlaywrightError`）或儲存上傳失敗（`StorageError`）仍會回 500（不帶 CORS，既有機制），可作為後續小改進項目。

### 執行方式與環境
- 專用暫存庫（`statscenter_rvt53_pytest_20261221`、`statscenter_rvt53_live_20261221`）已刪除，本機服務（`18853`、`15853`）已終止，均已透過 `psql` 與 `lsof` 確認零殘留。
- 實機 375px／1320px 截圖存於 `/var/folders/ms/3lctz_rx1sq1c8fxt99_r9j80000gn/T/tmp.OZSbSOnEm4`。
- 未讀 `backend/.env`、未連正式環境、未做任何 git 寫入或 `git checkout`（golden 圖保留 T53 產出）。
