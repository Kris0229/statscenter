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
