# handoff/SPEC.md — Statscenter 第 2 輪實作規格

- 版本：v1（2026-12-07，planner）
- 基準：main @ `1e2b0d4`，Alembic head = `20260905_0012`
- 需求來源：`SPEC_UPDATE_2026-10-26.md` §9.1、§9.2、§9.3；審查規則 `REVIEW.md`；參考 `files/BUILD_SPEC.md`、`files/DESIGN_SPEC.md` 與現有程式碼
- 只有 planner 可以改這份文件。coder 發現規格與程式衝突時，停下來回報，不要自行改規格。
- 任務拆分見 `handoff/TASKS.md`。

---

## 0. 範圍與共同規則

### 0.1 本輪要做的 7 件事

| # | 項目 | 章節 |
|---|---|---|
| 1 | Ghost Player | §2 |
| 2 | A-11 super_admin 跨聯盟唯讀查看（前端 UI＋補後端 GET） | §3.6、§3.7 |
| 3 | A-4 轉隊 API | §5 |
| 4 | A-10 認證強化（cookie、rotation、登出、登入限速） | §4 |
| 5 | A-3 一個帳號多聯盟＋切換 | §3 |
| 6 | A-6 免登入公開排行榜與戰報頁 | §6 |
| 7 | §9.1 前端全站換 Astryx（最後一批） | §7 |

### 0.2 不在本輪範圍

- 忘記密碼、任何寄信功能（寄信服務未選）。
- 正式 DB 的任何操作：跑 migration、刪表（A-9 `roster_change_requests`）、seed 到正式環境（A-7）。
- 刪檔（A-8：`files/`、`範例圖/`、`dawn-field.png`）。
- `render.yaml`、`vercel.json`、`backend/Dockerfile`、`frontend/Dockerfile`、`.github/workflows/*` 一律不動。
- B-14（既有 `invitations` 表補 RLS）尚未核准，不做。本輪**新建**的表會在建表的 migration 裡一併開 RLS（沿用 0010 的作法），這不算 B-14。
- BUILD_SPEC §3 的三層球員身份（`players → league_players → season_rosters`）不做；`players.person_id` 繼續保留為 NULL。
- 稽核紀錄全面補齊不做（只有轉隊會新增一筆稽核）。
- git commit、合併、push 都由 Kris 做。

### 0.3 Migration 共同規則

1. 只寫成 `backend/app/migrations/versions/` 下的程式檔，只在本機 DB 測試。
2. 每支都要有可執行的 `downgrade()`，檔頭 docstring 要有一段 **How to revert**（指令、會失去什麼資料、執行前要備份什麼）。
3. 不可在 upgrade 裡刪除既有資料或既有欄位。遇到既有資料違反新約束時，migration 要**中止並印出清楚訊息**，不可自動刪資料或改資料。
4. 新建的表要 `ENABLE ROW LEVEL SECURITY`（不加 policy，理由見 0010 檔頭）。
5. revision 編號與順序固定如下，不得更動；因為 Alembic 是單線，**含 migration 的任務不能平行做**：

| revision | down_revision | 內容 | 任務 |
|---|---|---|---|
| `20261208_0013` | `20260905_0012` | Ghost 欄位 | T01 |
| `20261208_0014` | `20261208_0013` | `league_memberships` | T07 |
| `20261208_0015` | `20261208_0014` | `refresh_tokens` | T11 |
| `20261208_0016` | `20261208_0015` | 轉隊約束＋排行榜 MV 唯一索引 | T17 |
| `20261208_0017` | `20261208_0016` | `leagues.public_enabled` | T20 |

6. `tests/test_migrations.py` 的 upgrade→downgrade base→upgrade 測試必須持續通過；有新表就加進 `EXPECTED_TABLES`。

### 0.4 本機測試指令（所有任務共用）

**安全警告**：`backend/tests/conftest.py` 和 `test_migrations.py` 會對 `DATABASE_URL` 指到的資料庫執行 `DROP SCHEMA public CASCADE`。`backend/.env` 的內容沒有檢視過，可能指向任何地方。所以跑後端測試時**一律在指令上明確指定本機 DB**，不可依賴 `.env`：

```bash
# 後端（本機 Postgres 15；啟動方式見專案記憶，需先 export LC_ALL=en_US.UTF-8）
cd backend
export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter
ruff check app tests
pytest -q

# 前端
cd frontend
npm run lint && npm run build && npm test
```

驗收條件裡寫「後端全套」＝上面後端三行全部通過；「前端全套」＝前端那一行全部通過。

### 0.5 相容性原則

- 既有非 Ghost、單一聯盟帳號的行為不變；既有測試除非本規格明講要改，否則不可為了讓新程式過關而改斷言。
- API 錯誤格式維持 `{"detail": "...", "code": "..."}`。
- 跨聯盟存取維持回 404（不是 403），不洩漏資源是否存在。

---

## 1. 需要 Kris 確認的事項（彙整）

以下都已採保守預設寫進規格，可以先照預設開工；Kris 改主意時由 planner 改這份文件。

| # | 事項 | 目前預設 | 章節 |
|---|---|---|---|
| Q1 | 公開頁要公開哪些欄位 | 只放聯盟名、賽季名、球隊名、球員姓名、成績數字、已發布戰報的標題與內文、戰報計分板圖。不放照片、Email、電話、背號、內部 ID、球隊 logo、媒體牆 | §6 |
| Q2 | 公開頁由誰開啟 | 每個聯盟預設關閉，只有 super_admin 能開 | §6.1 |
| Q3 | 公開頁要不要讓搜尋引擎收錄 | 不收錄（`noindex`） | §6.4 |
| Q4 | 公開頁球員姓名要不要遮蔽（例如「陳○文」） | 顯示全名 | §6.2 |
| Q5 | 正式環境的 refresh cookie 怎麼過跨站限制 | 本輪只在本機驗收；正式環境需要 Kris 另外決定（改 `vercel.json` 做同站代理，或接受 Safari／iOS 每 15 分鐘要重新登入） | §4.6 |
| Q6 | 「記錄員」是誰 | 目前系統沒有記錄員角色，成績輸入只有聯盟 admin 能做。預設解讀為「能輸入成績的人就能登錄 Ghost，不需要額外權限」，不新增角色 | §2.6 |
| Q7 | Ghost 投手除了勝、敗、救援，中繼／救援失敗／救援機會是否也不記 | 一律不記（六個決定旗標全部禁止） | §2.2 |
| Q8 | 球員季中轉隊後，排行榜怎麼列 | 同一球員在同一賽季依球隊分成兩列，各自計算規定打席／局數 | §5.4 |
| Q9 | 登入限速門檻 | 同一 Email 15 分鐘內失敗 10 次就鎖 15 分鐘 | §4.5 |
| Q10 | Astryx 用哪個主題代表「Meta 風格」 | `@astryxdesign/theme-neutral` | §7.2 |
| Q11 | Astryx 換皮後 Tailwind 去留 | 保留 Tailwind v4 做版面排列，元件一律用 Astryx；shadcn／radix 全部移除 | §7.3 |
| Q12 | super_admin 能不能看未發布的戰報草稿 | 可以（定位是支援除錯） | §3.6 |

---

## 2. Ghost Player（§9.3）

### 2.1 規則（Kris 已定案，照寫）

1. Ghost 打出的分數算進球隊得分和勝負，只是個人成績不計。
2. Ghost 出現在 Boxscore 和戰報（含公開戰報頁與戰報圖），標成 `Ghost #n`，不記真名。
3. 排除於所有個人排行榜，以及規定打席和投球局數計算。
4. 登錄只記 `Ghost #n`，系統不蒐集、不儲存真實姓名。
5. 對手面對 Ghost 的投打成績算進該對手個人成績。
6. 每場每隊 Ghost 人數不限制。
7. Ghost 可以當投手。
8. 記錄員就可以登錄 Ghost；跨場不視為同一人。
9. 投手的勝、敗、救援若依一般規則會記給 Ghost，一律不記給任何人。

### 2.2 資料模型（migration `20261208_0013`）

Ghost **不建立** `players` 或 `season_rosters` 資料列。用「沒有 roster、只有 Ghost 編號」來表示：

`game_lineups`
- `roster_id` 改為可 NULL。
- `number_snapshot` 改為可 NULL。
- 新增 `ghost_no SMALLINT NULL`。
- 新增 CHECK `ck_game_lineups_ghost_xor`：
  `(roster_id IS NOT NULL AND number_snapshot IS NOT NULL AND ghost_no IS NULL) OR (roster_id IS NULL AND number_snapshot IS NULL AND ghost_no >= 1)`
- 新增部分唯一索引 `ux_game_lineups_ghost (game_id, team_id, ghost_no) WHERE ghost_no IS NOT NULL`。

`pitching_lines`
- `roster_id` 改為可 NULL；新增 `ghost_no SMALLINT NULL`。
- 新增 CHECK `ck_pitching_lines_ghost_xor`：`(roster_id IS NOT NULL AND ghost_no IS NULL) OR (roster_id IS NULL AND ghost_no >= 1)`
- 新增 CHECK `ck_pitching_lines_ghost_no_decision`：
  `ghost_no IS NULL OR NOT (is_win OR is_loss OR is_save OR is_hold OR is_blown_save OR is_save_opportunity)`
- 新增部分唯一索引 `ux_pitching_lines_ghost (game_id, team_id, ghost_no, seq) WHERE ghost_no IS NOT NULL`。

編號規則：`ghost_no` 以「同一場、同一隊」為範圍，從 1 起算。同一場同一隊的打序 `Ghost #1` 和投手 `Ghost #1` 是同一個人；不同場的 `Ghost #1` 沒有任何關聯（資料上本來就無法關聯，因為沒有 player 列）。

排行榜物化視圖（`mv_batting_season`、`mv_pitching_season`）**不需要改**：它們用 INNER JOIN `season_rosters`，`roster_id` 為 NULL 的列自然被排除。這一點要用測試釘住（§2.5）。

**downgrade**：若資料庫裡有任何 `ghost_no IS NOT NULL` 的列，downgrade 要中止並印出筆數與涉及的 game_id，不可自動刪除（刪掉會改變球隊比分）。沒有 Ghost 資料時，移除索引、CHECK、欄位，並把 `roster_id`、`number_snapshot` 恢復 NOT NULL。
**How to revert**（寫進檔頭）：先 `SELECT` 匯出所有 Ghost 列備份；由 Kris 決定這些場次怎麼處理（改登錄為正式球員或刪除該列）後，再 `alembic downgrade 20260905_0012`。

### 2.3 API 變更（`backend/app/api/games.py`、schemas）

Ghost 顯示名稱由後端單一函式產生：新增 `app/services/ghost.py` 的 `ghost_label(n: int) -> str`，回傳 `f"Ghost #{n}"`。其他地方不得自己組字串。

**打序** `PUT /games/{id}/lineups/{team_id}`
- `LineupRowIn`：`number: int | None = None`、新增 `ghost_no: int | None = None`。兩者必須恰好給一個，否則 422 `invalid_input`。`ghost_no < 1` → 422。同一次請求裡同隊 `ghost_no` 重複 → 422。
- Ghost 列：不查 roster、`roster_id=None`、`number_snapshot=None`。`position_id` 仍可填。
- `LineupRowOut`：`roster_id`、`player_id`、`number` 改為 `int | None`；新增 `is_ghost: bool`、`ghost_no: int | None`。Ghost 列的 `name = ghost_label(n)`。

**打擊** `GET /games/{id}/batting`、`PUT /games/{id}/batting/{team_id}`
- 輸入不變（以 `lineup_id` 對應）。輸出 `BattingLineOut` 同上述可 NULL 欄位與 `is_ghost`、`ghost_no`。

**投球** `GET /games/{id}/pitching`、`PUT /games/{id}/pitching/{team_id}`
- `PitchingLineIn`：`number: int | None = None`、新增 `ghost_no: int | None = None`，恰好給一個。
- Ghost 投手列若任何一個決定旗標（`is_win`、`is_loss`、`is_save`、`is_hold`、`is_blown_save`、`is_save_opportunity`）為 true → 422，`detail` 用「Ghost 投手不記勝敗救援」這類明確訊息。不要默默改成 false。
- `PitchingLineOut` 同打序的可 NULL 欄位與 `is_ghost`、`ghost_no`。

所有既有的 `_lineup_row_out`、`_batting_line_out`、`_pitching_line_out` 都要處理 `roster_id is None`，不可丟 500。

**MVP**：`games.mvp_roster_id` 是 `season_rosters` 外鍵，Ghost 不可能被選為 MVP。前端 MVP 選單不列 Ghost。

### 2.4 顯示（Boxscore、戰報、戰報圖、Excel）

以下四處目前都用 INNER JOIN 到 `players`，Ghost 列會整列消失，**而且球隊得分會少算**（`reports.py` 的 `home_score`、`report_template.py` 的 `_team_batting_totals`、`boxscore.py` 的 `line_score.*_totals` 都是加總打擊列）。全部要改成 OUTER JOIN 並把 Ghost 列算進去：

- `app/services/boxscore.py`：`_batting`、`_pitching`。Ghost 列 `player_id=None`、`name=ghost_label(n)`、`avg=None`（不計算累計打擊率）、投手 `decision=None`。新增欄位 `is_ghost`。`batting_notes`（2B／3B／HR／SB 名單）照樣列出 `Ghost #n`。
- `app/services/reports.py`：`_team_batting`、`_team_pitching`。`home_score`／`away_score` 必須含 Ghost 的得分。`home_runs`、`multi_hit_batters`、`big_strikeout_pitchers` 名單可出現 `Ghost #n`。`winning_pitcher`／`losing_pitcher`／`save_pitcher` 依 DB 約束不可能是 Ghost。
- `app/services/report_template.py`：`_team_batting_totals`、`_pitcher_cards` 含 Ghost。因為輸出內容的邏輯變了，`TEMPLATE_VERSION` 要加一號，讓既有快取圖重產。
- `app/services/exports.py` 的 Boxscore Excel：走 `build_boxscore`，確認 `player_id=None` 不會出錯。

任何輸出都不得出現真實姓名——系統根本沒有存，測試只需確認顯示字串等於 `Ghost #n`。

### 2.5 統計規則怎麼落地

| 規則 | 落地方式 | 要有的測試 |
|---|---|---|
| 球隊得分、勝負含 Ghost | 戰績排名用 `game_innings`（不受影響）；Boxscore／戰報總分用打擊列加總（§2.4 要修） | 一場有 Ghost 得分的比賽：standings 勝負、boxscore `line_score.*_totals.r`、report highlights 比分三者一致 |
| 個人排行榜排除 Ghost | MV 的 INNER JOIN | 打擊、投球排行榜都沒有 Ghost 列；`g`／`pa` 等數字不含 Ghost |
| 規定打席、局數不受 Ghost 影響 | `team_games_by_team` 只算球隊場次；Ghost 不是排行榜的列 | 同一份正式球員數據，在「有 Ghost」與「沒有 Ghost」兩種情況下，`qualified` 與各項率值完全相同 |
| 對手面對 Ghost 的成績照算 | 成績是單場彙總，投手那一列本來就含對 Ghost 的三振／被安打；打者那一列本來就含對 Ghost 投手的安打。不可做任何扣除 | 對方投手對 Ghost 三振 2 次：該投手排行榜 SO 含這 2 次；我方打者對 Ghost 投手 2 安：該打者排行榜 H 含這 2 支 |
| 定稿四項交叉核對 | `game_validation.py` 直接加總 `batting_lines`／`pitching_lines`，不經過 player，已含 Ghost，不用改 | 含 Ghost 且數字平衡的比賽，四項核對全過 |
| 球員頁、gamelog | 以 `player_id` 查詢，Ghost 不會出現 | 既有測試維持通過即可 |
| 跨場不累積 | 沒有 player 列，無法累積 | 兩場都有 `Ghost #1`：沒有任何 API 回傳兩場合計的 Ghost 數據 |

另外新增 Golden Dataset 情境 `13_ghost_player`（依 `tests/test_golden_dataset.py` 既有寫法與 `fixtures/golden/manifest.json`），作為 §9.3 驗收條件 10 的範例場次：至少一隊有 2 名 Ghost 打者（其中 1 名有得分）、1 名 Ghost 投手；固定比分、勝負、Boxscore 標示、排行榜排除、對手成績有計入。

### 2.6 權限

不新增角色。現行成績輸入端點都是 `require_role("admin")`，Ghost 登錄沿用同一組端點與同一權限，不加任何額外檢查（見 §1 Q6）。

### 2.7 前端（成績輸入）

- `BattingGrid`、`PitchingGrid` 的背號欄：新增「Ghost」切換。在背號欄按 `g` 鍵或點該列的小按鈕「G」，該列變成 Ghost：背號欄顯示唯讀的 `Ghost #n`，再按一次還原。必須能全程鍵盤操作（BUILD_SPEC Phase 4 DoD）。
- n 的預設值：該隊在這場比賽（打序＋投手兩個表合看）尚未使用的最小正整數。投手表新增 Ghost 時，要能選「沿用打序裡已有的 Ghost #n」或「新的 Ghost」。
- Ghost 投手列的勝／敗／救援等勾選框停用。
- 成績輸入表格**必須繼續使用原生 `<input>`／`<select>`**（鍵盤導覽 `gridNavigation.ts` 依賴它），Astryx 換皮時也一樣。
- Boxscore、戰報頁：Ghost 列的名字不是連結（沒有球員頁），打擊率欄顯示「—」。

---

## 3. 跨聯盟權限模型（A-3、A-4、A-11 共用）

### 3.1 核心概念：Principal

每個請求的身份＝**Principal**，由四個值組成：

| 欄位 | 來源 |
|---|---|
| `user_id` | access token 的 `sub` |
| `is_super_admin` | `users.role == 'super_admin'` |
| `league_id`（目前所在聯盟） | access token 的 `league_id`；super_admin 為 `None` |
| `role`（在目前聯盟的角色） | **每次請求都從 `league_memberships` 查**，不信任 token 裡的 `role` |

一條規則貫穿三個功能：**資料一律用 Principal 的 `league_id` 過濾；寫入只允許在自己有 membership 的目前聯盟；super_admin 沒有目前聯盟，所以任何聯盟資料都不能寫。**

| 身份 | 讀 | 寫 |
|---|---|---|
| 一般帳號（有 1 個以上 membership） | 只有目前聯盟 | 只有目前聯盟，依該聯盟的角色 |
| super_admin | 任一聯盟，必須明確帶 `?league_id=` | 只能寫 `/admin/leagues/*`（聯盟本身與指派 admin），不能寫任何聯盟內資料 |
| 未登入 | 只有 §6 的公開端點，且該聯盟有開啟公開 | 無 |

### 3.2 資料模型（migration `20261208_0014`）

新表 `league_memberships`（命名沿用 BUILD_SPEC §3）：

| 欄位 | 型別 |
|---|---|
| `id` | BIGSERIAL PK |
| `league_id` | BIGINT NOT NULL → `leagues.id` |
| `user_id` | BIGINT NOT NULL → `users.id` |
| `role` | `user_role` enum NOT NULL，CHECK `role <> 'super_admin'` |
| `status` | `entity_status` NOT NULL DEFAULT `'active'` |
| `created_at` | TIMESTAMPTZ NOT NULL DEFAULT now() |

- `UNIQUE (league_id, user_id)`；索引 `idx_league_memberships_user (user_id, status)`；開 RLS。
- **Backfill**：`INSERT INTO league_memberships (league_id, user_id, role, status) SELECT league_id, id, role, status FROM users WHERE role <> 'super_admin'`。
- `users.league_id`、`users.role` 欄位**保留不動**（不刪欄位，CHECK `ck_users_tenancy` 也不動）。語意改為：
  - `users.role`：之後只用來判斷是不是 `super_admin`。
  - `users.league_id`：帳號的「預設聯盟」（登入時沒指定聯盟就進這個）。新帳號建立時照舊填入第一個聯盟。
  - 非 super_admin 帳號的實際角色**只看 membership**。`users.role` 之後可能與 membership 不一致，程式不得再拿它做授權判斷。在 `User` model 上加註解說明。
- **downgrade**：先把預設聯盟的角色寫回 `users`（`UPDATE users u SET role = m.role FROM league_memberships m WHERE m.user_id = u.id AND m.league_id = u.league_id`），再 drop 表。
- **How to revert**：downgrade 後，帳號在「預設聯盟以外」的所有 membership 會消失（回到一個帳號一個聯盟）。執行前先匯出 `league_memberships` 全表。

### 3.3 後端依賴（`app/api/deps.py`）

- 新增 `Principal`（frozen dataclass）：`id`、`email`、`display_name`、`status`、`role`、`league_id`、`is_super_admin`。欄位名稱刻意與現有 `User` 用法相容（`user.id`、`user.role`、`user.league_id`），讓各路由改動最小。
- `get_current_user` 保留名稱，改為回傳 `Principal`：
  1. 解 access token；`users` 查無或非 active → 401 `invalid_token`。
  2. `users.role == 'super_admin'` → `Principal(role='super_admin', league_id=None, is_super_admin=True)`。
  3. 否則以 `(user_id, token.league_id)` 查 `league_memberships`；查無或非 active，或該聯盟 `leagues.status != 'active'` → 401 `invalid_token`。角色取自 membership。
- `require_role`、`get_current_league_id`、`get_readable_league_id` 的對外行為不變，內部改吃 `Principal`。
- 新增 `app/services/memberships.py`，是唯一讀寫 membership 的地方：`get_active_membership(db, user_id, league_id)`、`list_active_memberships(db, user_id)`、`is_member(db, user_id, league_id)`、`add_membership(db, user_id, league_id, role)`、`set_role(db, user_id, league_id, role)`。

**必須清掉的舊寫法**（任務完成後，`grep -rn "\.league_id" backend/app/api` 不得再出現對 `User` 物件的 `league_id` 比對；`User.role` 只允許出現在 super_admin 判斷）：

| 位置 | 現況 | 改為 |
|---|---|---|
| `teams.py` 建隊／改隊的隊長檢查（2 處） | `captain.league_id != league_id` | `not is_member(db, captain.id, league_id)` |
| `teams.py` `add_player` 的 `user_id` 檢查 | `linked_user.league_id != league_id` | 同上 |
| `teams.py` 建隊長帳號、建球員帳號 | 只建 `User` | 同時 `add_membership` |
| `admin_leagues.py` 列 admin、列可升級帳號 | 以 `User.league_id`／`User.role` 過濾 | JOIN `league_memberships` |
| `admin_leagues.py` bootstrap admin | 只建 `User` | 同時 `add_membership(role='admin')` |
| `admin_leagues.py` promote | `user.role = "admin"` | `set_role(...)`；見 §3.5 |
| `invitations.py` accept | 只建 `User` | 見 §3.5 |
| `auth.py` `/me`、login、refresh | 用 `user.role`／`user.league_id` 發 token | 見 §3.4、§4 |
| `tests/conftest.py` `make_user` | 只建 `User` | 非 super_admin 同時建 membership |
| `app/db/seed.py` | 只建 `User` | 同時建 membership（seed 只用在本機） |

### 3.4 登入、切換聯盟、`/me`

- `POST /auth/login`：請求可多帶選填 `league_id`。
  - 一般帳號：目前聯盟＝請求指定的（需有 active membership，否則 403 `forbidden`）→ 否則 `users.league_id`（若該 membership 仍 active）→ 否則第一個 active membership。沒有任何 active membership → 403 `no_active_membership`。
  - 回應 body：`{access_token, token_type, active_league_id, memberships: [{league_id, league_name, role}]}`。（refresh token 不在 body，見 §4。）
- `POST /auth/switch-league`，body `{league_id}`，需登入：
  - 目標聯盟需有 active membership，否則 **404** `not_found`（不洩漏聯盟是否存在）。super_admin 呼叫 → 403。
  - 回傳新的 access token（`league_id` 換成目標聯盟），並輪替 refresh token（§4.3），新 refresh token 綁目標聯盟。
- `GET /me`：`league_id`、`league_name`、`role` 都是「目前聯盟」的值；新增 `memberships` 陣列（同登入回應）。super_admin 的 `memberships` 為空陣列。
- access token 的 claims 維持 `sub`、`role`、`league_id`、`type`、`iat`、`exp`；`role` 只作顯示用途。

### 3.5 帳號怎麼取得第二個聯盟

1. **邀請連結**（主要途徑）：`POST /invitations/{token}/accept`
   - Email 不存在：照舊建立新帳號，並 `add_membership`。
   - Email 已存在：驗證密碼。密碼錯 → 401 `invalid_credentials`（套用 §4.5 限速）。密碼對：
     - 該帳號是 super_admin → 409。
     - 已是該聯盟成員 → 409 `already_member`（本輪不做同聯盟內的角色變更）。
     - 否則 `add_membership(role=invitation.role)`，照舊連結隊長或球員，回傳以該聯盟為目前聯盟的 token。
2. **super_admin 指派 admin**：`POST /admin/leagues/{id}/admins/promote` 的請求改為 `user_id` 或 `email` 二擇一。
   - `user_id`：必須已是該聯盟成員（現行行為）。
   - `email`：任一既有帳號（非 super_admin）。不是成員就新增 admin membership；已是成員就把角色改成 admin。
   - 既有 `POST /admin/leagues/{id}/admins`（建新帳號）遇到 Email 已存在仍回 409，訊息提示改用 promote。
3. 聯盟 admin 直接建隊長／球員帳號時 Email 已存在：維持 409（請改用邀請連結）。

球員與帳號的關係：`players` 仍是每個聯盟各自一列。同一個帳號可以在不同聯盟各連結一個 `players` 列，這就是「球員可註冊在不同聯盟」（A-4）。各聯盟的成績完全獨立，不合併、不互相顯示。

### 3.6 A-11 後端：補齊 super_admin 可讀的 GET

以下 6 支目前用 `get_current_league_id`，super_admin 會被 403。改用 `get_readable_league_id`：

| 端點 | 備註 |
|---|---|
| `GET /exports/leaderboards.xlsx` | |
| `GET /media` | super_admin 視同 admin：看得到已下架項目 |
| `GET /games/{id}/report-highlights` | 目前限 admin；改為 admin 或 super_admin |
| `GET /games/{id}/report/image` | 會寫入 `report_images` 快取列（`league_id` 用目標聯盟）。這是快取，不算跨聯盟寫入業務資料 |
| `GET /reports` | super_admin 看得到草稿（Q12） |
| `GET /reports/{id}` | 同上 |

不開放給 super_admin 的 GET：`GET /teams/{id}/invitations`（管理操作）、名單／賽程匯入的範本下載（寫入流程的一部分）。

必須新增一個**防退化測試**：以參數化方式對所有「聯盟內寫入端點」（POST／PUT／PATCH／DELETE，`/admin/leagues/*`、`/auth/*`、`/invitations/{token}/accept` 除外）用 super_admin token 呼叫，一律得到 403；帶 `?league_id=` 也一樣。端點清單從 `app.routes` 動態列舉，之後新增寫入端點會自動被涵蓋。

### 3.7 前端：切換聯盟與 super_admin 檢視

**切換聯盟（A-3）**
- 右上角使用者選單：`memberships` 超過 1 個時顯示「切換聯盟」清單，標出目前聯盟與各自角色。
- 切換流程：呼叫 `POST /auth/switch-league` → 存新 access token → `queryClient.clear()` → 通知 Service Worker 清掉 API 快取（§4.4）→ 導回 `/games`。
- 登入後若 `memberships` 超過 1 個，直接進預設聯盟即可，不另做選擇頁。

**super_admin 檢視（A-11）**
- `/admin/leagues` 每個聯盟新增「查看」按鈕；頁首新增「查看聯盟」下拉選單。
- 選了聯盟就進入**唯讀檢視模式**：`viewLeagueId` 存在 `sessionStorage`；`api/client.ts` 集中處理——super_admin 且有 `viewLeagueId` 時，對所有 **GET** 請求自動加上 `league_id` 查詢參數。非 GET 請求不加。
- 檢視模式下，導覽列顯示一般聯盟頁（比賽、排行榜、戰績排名、球隊），並在頁首下方固定顯示橫幅「唯讀檢視：〈聯盟名稱〉」與「結束檢視」按鈕。
- 檢視模式下不得出現任何寫入控制項（新增比賽、成績輸入、匯入、邀請、上傳、編輯戰報等）。成績輸入、`/games/new`、`/schedule`、`/my-team` 路由對 super_admin 直接導回 `/games`。
- 切換檢視聯盟或結束檢視時 `queryClient.clear()` 並清 SW 的 API 快取。

---

## 4. 認證強化（A-10）

### 4.1 範圍

要做：refresh token 改 httpOnly cookie、rotation、登出、登入限速。不做：忘記密碼、寄信、啟用信。

### 4.2 資料模型（migration `20261208_0015`）

新表 `refresh_tokens`：

| 欄位 | 型別 | 說明 |
|---|---|---|
| `id` | BIGSERIAL PK | |
| `user_id` | BIGINT NOT NULL → `users.id` | |
| `league_id` | BIGINT NULL → `leagues.id` | 這個 session 的目前聯盟；super_admin 為 NULL |
| `family_id` | UUID NOT NULL | 同一次登入衍生的所有 token 共用 |
| `token_hash` | TEXT NOT NULL UNIQUE | 原始 token 的 SHA-256 十六進位；**資料庫不存原始 token** |
| `expires_at` | TIMESTAMPTZ NOT NULL | 發出時間＋`JWT_REFRESH_TTL` |
| `created_at` | TIMESTAMPTZ NOT NULL DEFAULT now() | |
| `rotated_at` | TIMESTAMPTZ NULL | 被換掉的時間 |
| `revoked_at` | TIMESTAMPTZ NULL | 登出或偵測到重複使用時填入 |

索引 `idx_refresh_tokens_user (user_id)`、`idx_refresh_tokens_family (family_id)`；開 RLS。
downgrade：drop 表。**How to revert**：downgrade 後所有人需重新登入；沒有業務資料損失。舊版程式（JWT refresh）要一起退回。

### 4.3 Token 與 cookie 行為

- refresh token 改為不透明隨機字串（`secrets.token_urlsafe(48)`），不再是 JWT。`create_refresh_token` 與 `decode_token(expected_type="refresh")` 的 refresh 路徑移除。
- Cookie：名稱 `sc_refresh`；`HttpOnly`；`Path=/api/v1/auth`；`Max-Age=JWT_REFRESH_TTL`；`Secure` 與 `SameSite` 由設定決定：
  - 新設定 `COOKIE_SECURE: bool = False`、`COOKIE_SAMESITE: str = "lax"`（寫進 `core/config.py` 與 `.env.example`）。本機預設值即可運作（`localhost:5173` 與 `localhost:8000` 屬同站）。
- 端點（新邏輯集中在新檔 `app/services/refresh_tokens.py`）：

| 端點 | 行為 |
|---|---|
| `POST /auth/login` | 驗證成功 → 新 `family_id`、發 refresh token、Set-Cookie。回應 body 不含 refresh token。順便刪除該使用者已過期的 `refresh_tokens` 列 |
| `POST /auth/refresh` | 不吃 body，只讀 cookie。有效 → 舊 token 標 `rotated_at`、發同 family 的新 token、Set-Cookie、回 `{access_token}`。新 access token 的聯盟＝該 refresh token 的 `league_id`，並重新確認 membership 仍 active（否則 401 並撤銷 family） |
| `POST /auth/logout` | 讀 cookie，把該 family 全部標 `revoked_at`，清除 cookie，回 204。沒有 cookie 或 token 無效也回 204（冪等） |
| `POST /auth/switch-league` | 見 §3.4；必須帶有效 cookie，否則 401 |
| `POST /invitations/{token}/accept` | 成功時同 login 發 cookie；body 不含 refresh token |

- **重複使用偵測**：拿到「已 `rotated_at`」的 token：
  - 距離 `rotated_at` 不超過 10 秒 → 視為多分頁同時 refresh 的競態，正常發一個同 family 的新 token。
  - 超過 10 秒 → 視為外洩：整個 family 標 `revoked_at`，回 401 `invalid_token`，清除 cookie。
- 已撤銷、已過期、查無 → 401 `invalid_token`，清除 cookie。
- **CSRF 防護**：所有讀 cookie 的端點（refresh、logout、switch-league）必須帶標頭 `X-Requested-With: statscenter`，沒有就 403 `forbidden`。（自訂標頭會讓跨來源請求先過 CORS preflight。）
- **CORS**（`app/main.py`）：`allow_credentials` 只有在 `CORS_ORIGINS` 是明確來源清單時才為 True；`CORS_ORIGINS="*"` 時設為 False。不可出現「任意來源＋帶 cookie」的組合。

### 4.4 前端

- `api/client.ts`：
  - 移除 `sc_refresh_token` 的所有讀寫；啟動時刪掉 localStorage 裡殘留的舊 key。
  - refresh／logout／switch-league／login／接受邀請的請求加 `credentials: "include"`；前三者加 `X-Requested-With: statscenter`。
  - 保留現有「多個 401 共用一次 refresh」的單飛機制。
  - `logout()` 改為呼叫 `POST /auth/logout`（失敗也照樣清本機狀態）。
  - access token 維持放 localStorage（`sc_access_token`）。BUILD_SPEC Phase 8 只禁止 refresh token 放 localStorage；access token 15 分鐘過期。這是刻意的取捨，不要順手改成只放記憶體。
- Service Worker（`frontend/public/sw.js`）：目前會把跨來源 API 的 GET 回應以 URL 為 key 存進快取，換聯盟或換帳號後離線時可能顯示上一個聯盟／帳號的資料。新增訊息 `CLEAR_API_CACHE`：收到就刪除 `RUNTIME_CACHE`。前端在登入、登出、切換聯盟、切換 super_admin 檢視聯盟時送出。`CACHE_VERSION` 加一號。不改動「有新版本」提示的既有行為。
- 既有已登入的使用者：升級後舊的 JWT refresh token 失效，access token 到期時會被登出一次，需要重新登入。這是預期行為。

### 4.5 登入限速

- 新檔 `app/services/rate_limit.py`：程序內記憶體的滑動視窗計數器，不加新套件、不建表。
- 規則（門檻用設定值，預設如下）：
  - 同一 Email（轉小寫）在 15 分鐘內登入失敗達 10 次 → 之後的登入請求回 **429** `rate_limited`，帶 `Retry-After` 秒數，直到視窗過去。被鎖期間即使密碼正確也回 429。登入成功會清除該 Email 的計數。
  - 設定 `RATE_LIMIT_TRUST_XFF: bool = False`。設為 True 時才另外啟用「同一 IP 15 分鐘內失敗 50 次 → 429」，IP 取 `X-Forwarded-For`。預設關閉，因為 Render 前面有代理，沒實測過取哪一段才是真實 IP 之前，啟用它可能把所有人一起鎖住。
- 套用端點：`POST /auth/login`，以及 `POST /invitations/{token}/accept` 的「Email 已存在、驗證密碼」分支。
- 已知限制（接受，Demo 階段）：計數存在記憶體，服務重啟就歸零（Render 免費方案閒置會休眠）；知道 Email 的人可以故意讓某帳號被鎖 15 分鐘。
- 測試要能注入時間或直接重設計數器，不可用 `sleep`。`conftest.py` 加 autouse fixture 在每個測試前重設計數器，避免測試互相影響。

### 4.6 上線前置條件（不在本輪，待 Kris 決定）

本輪只保證本機可用。正式環境前端在 `vercel.app`、後端在 `onrender.com`，是**跨站**，cookie 會遇到兩個問題：

1. 跨站 cookie 需要 `SameSite=None; Secure`（Render 設 `COOKIE_SAMESITE=none`、`COOKIE_SECURE=true`），且 `CORS_ORIGINS` 必須是明確的前端網址，不能是 `*`。
2. 即使如此，Safari／iOS（含加到主畫面的 PWA）預設封鎖第三方 cookie，refresh 會失敗，使用者每 15 分鐘就要重新登入。

兩個選項：
- **A（建議）**：在 Vercel 加一條 `/api/*` 轉到 Render 的 rewrite，並把 `VITE_API_BASE_URL` 改成同站路徑。cookie 變成第一方，所有瀏覽器都可用。需要改 `vercel.json` 和 Vercel 環境變數——本輪禁止碰，需要 Kris 另外核准。
- **B**：只設 `SameSite=None`，接受 Safari／iOS 的限制。

在 Kris 決定之前，這批認證變更**不應部署到正式環境**。部署時還要記得 migration 不會自動跑。

---

## 5. 轉隊 API（A-4）

### 5.1 規則

- 球員可以註冊在不同聯盟（§3.5：每個聯盟各一列 `players`，可連結同一個帳號）。
- 同一聯盟、同一賽季，一個球員不能同時掛兩隊。
- 轉隊不得改變過去比賽的成績歸屬（過去的比賽指向當時的 `season_rosters` 快照）。

### 5.2 資料模型（migration `20261208_0016`）

1. `players`：部分唯一索引 `ux_players_league_user (league_id, user_id) WHERE user_id IS NOT NULL` —— 一個帳號在一個聯盟只能連結一個球員。
2. `season_rosters`：部分唯一索引 `ux_season_rosters_active_player (season_id, player_id) WHERE status = 'active'` —— 一個球員在一個賽季只能有一筆有效名單。
3. 排行榜物化視圖的唯一索引，從 `(player_id, season_id)` 改為 `(player_id, season_id, team_id)`（`mv_batting_season`、`mv_pitching_season` 都要）。**這是必要修正**：MV 是依 `(player_id, season_id, team_id)` 分組，季中轉隊後同一球員會有兩列，現有唯一索引會讓 `REFRESH MATERIALIZED VIEW` 失敗，連帶讓定稿失敗。

upgrade 開頭先檢查既有資料：若有違反 1 或 2 的重複列，中止並印出重複的 `(league_id, user_id)` 或 `(season_id, player_id)`，不自動處理。
downgrade：還原三項索引。若此時已有季中轉隊造成的 MV 多列，建回舊唯一索引會失敗 —— 中止並印出訊息。
**How to revert**：若已有季中轉隊紀錄，需先由 Kris 決定如何處理那些球員的名單列，才能 downgrade。

### 5.3 API

`POST /players/{player_id}/transfer`（聯盟 admin；一律以目前聯盟過濾）

請求：`{"to_team_id": int, "number": int | null}`

| 情況 | 回應 |
|---|---|
| 球員不在目前聯盟 | 404 `not_found` |
| `to_team_id` 不在目前聯盟（含其他聯盟的球隊） | 404 `not_found` |
| `to_team_id` 等於目前球隊 | 422 `invalid_input` |
| 目標球隊非 active，或球員 `status != 'active'` | 422 `invalid_input` |
| 新背號（沒給就沿用原背號）在目標球隊已被使用 | 409 `conflict`，訊息提示帶 `number` 換背號 |
| 成功 | 200，回 `PlayerOut` |

成功時在同一個交易內：
1. `players.team_id` 改為目標球隊，`players.number` 改為新背號。
2. 該球員在**目前賽季**（`seasons.is_current`）若有 active 的 `season_rosters` 列，改為 `inactive`（不刪除，過去比賽仍指向它）。其他賽季的列不動。
3. 寫一筆 `AuditLog`：`entity="player"`、`action="transfer"`、`before`／`after` 記錄 team_id 與 number、`actor_id`。

不提供跨聯盟轉隊：跨聯盟是「在另一個聯盟另外註冊」，不是轉隊。

### 5.4 連帶修改

- `app/services/roster_snapshot.py`
  - `get_or_create_season_roster`：若 `(season, team, player)` 已有一筆 `inactive` 列（同季轉回原隊），改回 `active` 並更新背號，不新增。
  - `resolve_roster_by_number`（2026-12-08 修訂，依 REVIEW.md「T18 — 審查 1」的規格風險，lead 採用建議 (a)；實作在 T18b）：
    1. 先找「目前在這隊、這個背號的 active 球員」，找到就照原本流程（不變）。
    2. 找不到時，**只有這場比賽在這次儲存之前就已經有這筆 `roster_id`**，才允許對應到 `season_rosters` 中 `(season_id, team_id, number)` 的既有列（含 inactive）。
       - 「這場比賽已經有」的定義：同一個 `game_id`、同一個 `team_id`，在 `game_lineups` 或 `pitching_lines` 任一張表裡出現過的 `roster_id`（兩張表取聯集，所以先存打序、後存投手列也能對應）。
       - 儲存打序與投手列都是「先刪後建」，所以這份名單必須在**刪除舊資料之前**取得，再傳給 `resolve_roster_by_number`。
    3. 其他情況一律回 `None`，由呼叫端回 422 `invalid_input`「找不到這個背號的 active 球員」（沿用現有訊息）。
    - 用途不變：重開轉隊前的舊比賽、重存打序或投手列時，已轉走的球員仍能以原背號對應到原本的快照。
    - 要擋掉的情況：球員轉走之後，原隊在**新的比賽**（或這名球員沒出賽過的比賽）填了他的舊背號，不可以默默對應到他的 inactive 名單列，否則他轉走後還會被記上原隊的成績。
    - 仍然存在的已知限制（寫進函式註解）：背號已被新的 active 球員沿用時，以目前的 active 球員為準，舊比賽重存會對應到新球員。
- 排行榜（`app/services/leaderboard.py`）：季中轉隊的球員在該賽季會有兩列（各隊一列），各自以該隊場次計算規定打席／局數（Q8）。確認排序、名次、`team_id` 篩選在這種情況下不出錯。
- 球員頁（`app/services/player_stats.py` `build_per_season_stats`）：目前以 `season_id` 為 key，兩列會互相覆蓋。改為同一賽季的多列**加總成一列**後再算率值。
- Golden 09（`09_player_transfer_preserves_past_totals`）目前是直接改 `Player.team_id`；改為呼叫轉隊 API，並新增同季轉隊的斷言。fixture 描述文字裡「no transfer endpoint exists yet」要更新。

### 5.5 前端

`TeamRosterPage`（admin）：球員列新增「轉隊」動作，開對話框選目標球隊（同聯盟、排除目前球隊）與背號（預填原背號），409 時在背號欄顯示錯誤。成功後重新抓兩隊名單。手機寬度本來就擋掉名單管理，不另處理。

---

## 6. 免登入公開頁（A-6）—— 欄位預設【待 Kris 確認】

Kris 已同意要做公開頁，但**公開哪些欄位尚未定案**。以下是最保守的預設（不放照片和個資）；Kris 確認或調整後由 planner 更新本節。對應 §1 的 Q1–Q4。

### 6.1 開關（migration `20261208_0017`）

- `leagues` 新增 `public_enabled BOOLEAN NOT NULL DEFAULT false`。所有既有聯盟預設**關閉**。
- 只有 super_admin 能改：`PATCH /admin/leagues/{id}` 的 `LeagueUpdate` 新增 `public_enabled`；`LeagueOut` 回傳該欄位。
- downgrade：drop 欄位。**How to revert**：downgrade 後公開頁全部失效（回 404），無其他資料損失。

### 6.2 公開端點

全部在新檔 `app/api/public.py`，前綴 `/api/v1/public`，不需要 token，以聯盟 `slug` 定位。聯盟不存在、非 active、或 `public_enabled = false`，**一律回相同的 404**。

| 端點 | 回傳（僅以下欄位） |
|---|---|
| `GET /public/leagues/{slug}` | `name`、`sport`、`seasons: [{id, name, year, is_current}]` |
| `GET /public/leagues/{slug}/standings?season_id=` | 分組名稱；每隊 `team_name`、勝、敗、和、勝率、勝差、得分、失分 |
| `GET /public/leagues/{slug}/leaderboards/batting` | 每列 `rank`、`player_name`、`team_name`、打擊各項數字與率值、`qualified`。參數同登入版，`limit` 上限 50 |
| `GET /public/leagues/{slug}/leaderboards/pitching` | 同上，投球項目 |
| `GET /public/leagues/{slug}/reports` | 已發布戰報清單：`id`、`title`、`published_at`、`game_date`、兩隊隊名、比分 |
| `GET /public/leagues/{slug}/reports/{id}` | `title`、`content`、`published_at`、`game_date`、`venue`、逐局比分、兩隊 Boxscore（姓名、守位代碼、各項數字；Ghost 顯示 `Ghost #n`）、`image_url`（見下） |

**預設公開**：聯盟名稱、賽季名稱、球隊名稱、球員姓名（全名）、成績數字、已發布戰報的標題與內文、戰報計分板圖。

**預設不公開**（公開端點的回應裡完全不得出現這些欄位）：
- 球員照片（`photo_url`）、Email、電話、背號、打擊／投球慣用手。
- 內部 ID：`player_id`、`team_id`、`user_id`、`roster_id`、`game_id`。公開頁不提供球員個人頁。只保留 `season.id` 與 `report.id` 供查詢。
- 球隊 logo、聯盟 logo、媒體牆照片與影片連結、戰報封面圖（`cover_media_id`）。
- 未發布的戰報草稿；狀態不是 `final` 的比賽；非 active 的球隊與球員。
  - **例外（Kris 2026-12-08 決定）**：公開戰報的 Boxscore 會顯示已離隊（`status='left'`）球員的姓名，因為那是他當時出賽的紀錄。這是目前的行為，維持不變、不改程式。
- MVP 姓名以外的任何帳號資訊；作者（`author_id`）。

**戰報計分板圖**：只回傳「已存在且版本仍有效」的快取圖網址；沒有快取就回 `image_url: null`。匿名請求**不得**觸發 Playwright 產圖（避免被拿來耗資源）。

**實作要求**
- 公開端點使用專屬的 Pydantic schema（新檔 `app/schemas/public.py`），逐欄列出允許的欄位，**不得**重用登入版的 schema 或直接回傳 dict。
- 測試要對每支公開端點斷言「回應的 key 集合完全等於白名單」（巢狀物件也要），之後有人在內部 schema 加欄位時不會漏到公開頁。
- 回應加 `Cache-Control: public, max-age=60`。
- 公開端點全部是 GET；不新增任何匿名可寫的端點。

### 6.3 與其他功能的關係

- Ghost：公開戰報頁的 Boxscore 與戰報圖照 §2.4 顯示 `Ghost #n`；公開排行榜不含 Ghost。
- 公開端點不走 Principal，與 §3 的權限模型互不影響；它們自己以 slug → league_id 過濾，每個查詢都必須帶 `league_id` 條件。

### 6.4 前端

- 新路由（不需登入、不套 `RequireAuth`、不顯示登入後的導覽列）：
  - `/p/:slug`：排行榜（打擊／投球分頁）＋戰績排名，可選賽季。
  - `/p/:slug/reports`：已發布戰報清單。
  - `/p/:slug/reports/:reportId`：戰報內容、逐局比分、Boxscore、計分板圖（有才顯示）。
- 404 時顯示「此聯盟未開放公開頁面」。
- 公開頁的 API 呼叫寫在新檔 `src/api/public.ts`（含型別），用不帶 token 的 `fetch`，不經過 `client.ts` 的自動 refresh／導向登入邏輯。
- 公開頁掛載時在 `<head>` 加 `<meta name="robots" content="noindex">`，離開時移除（Q3）。
- 手機寬度可正常閱讀。
- `/admin/leagues`：每個聯盟新增「公開頁面」開關，開啟後顯示可複製的公開網址。

---

## 7. 前端全站換 Astryx（§9.1）—— 最後一批

### 7.1 前提與順序

- 必須在 §2–§6 的前端工作全部完成並通過審查之後才開始，避免同時改同一批畫面。
- 後端、API、資料庫一律不動。
- 順序：拍換皮前截圖 → 升 React 19 → 裝 Astryx 與外殼 → 各頁面 → 清理與驗收。

### 7.2 版本鎖定（2026-12-07 查證）

Astryx 的 npm 套件在 `@astryxdesign` scope 下。**不要安裝沒有 scope 的 `astryx`，那是無關的套件。**

| 套件 | 版號 | 寫法 |
|---|---|---|
| `@astryxdesign/core` | `0.7.19`（npm `latest`） | 固定版號，不加 `^`／`~` |
| `@astryxdesign/theme-neutral` | `0.7.19` | 固定版號 |
| `@stylexjs/stylex` | 符合 core 的 peer `^0.19.0` 的最新版，由 coder 用 `npm view` 查出後寫死 | 固定版號 |
| `react`、`react-dom` | 19.x（core 的 peer 要求 `>=19.0.0`） | 沿用專案慣例 `^` |

- `package-lock.json` 要一併更新並納入變更。
- 不使用 `canary` dist-tag。日後升 Astryx 版本要另外開任務審查。
- `@astryxdesign/cli` 不裝：它要求 Node 22.13 以上，而 CI 用 Node 20，CI 設定本輪不能改。若 `@astryxdesign/core@0.7.19` 本身在 Node 20 上無法 `npm install`／`npm run build`，停下來回報，不要改 CI。
- 主題用 `theme-neutral`（Q10）。

### 7.3 整合方式

- `main.tsx` 依序引入 CSS：`@astryxdesign/theme-neutral/fonts.css` → `@astryxdesign/core/reset.css` → `@astryxdesign/core/astryx.css` → `@astryxdesign/theme-neutral/theme.css`，並用 `<Theme theme={neutralTheme}>`（`@astryxdesign/core/theme`、`@astryxdesign/theme-neutral/built`）包住整個 App。實際匯入路徑以安裝後套件內的 README 為準。
- Tailwind v4 保留，只用於版面排列（flex／grid／間距）；引入 `@astryxdesign/core/tailwind-theme.css` 讓 Tailwind 的色彩與字級對應到 Astryx 的 token（Q11）。
- 所有互動元件（按鈕、輸入框、對話框、下拉選單、分頁、表格、徽章、提示）改用 Astryx 元件。`src/components/ui/*`（shadcn）在最後清理任務中整個刪除，連同 `radix-ui`、`class-variance-authority`、`tw-animate-css`、`next-themes`、`components.json` 等不再使用的相依。Astryx 沒有對應元件時，保留最小的自寫元件並在任務回報中列出。
- `src/index.css` 裡「清晨球場」的色票與 token 移除。DESIGN_SPEC v1.3 的主題不再沿用。
- **例外**：成績輸入表格（`BattingGrid`、`PitchingGrid`、`LineScoreEntry`）的儲存格**維持原生 `<input>`／`<select>`**，只換外觀樣式。鍵盤導覽與每格儲存狀態的行為不得改變。
- 列印樣式（A4）、手機寬度擋成績輸入、PWA（manifest、離線橫幅、更新提示）行為維持不變；`manifest.webmanifest` 的 `theme_color`／`background_color` 配合新主題更新。
- 戰報計分板 PNG 是後端 HTML 產圖，不在換皮範圍。

### 7.4 驗收（沿用 §9.1 草案）

1. 所有既有路由（含本輪新增的公開頁、切換聯盟、super_admin 檢視、Ghost、轉隊）功能與換皮前一致；前端全套通過。
2. 桌機可完整走完：登入 → 建比賽 → 打序（含 Ghost）→ 成績輸入 → 定稿 → Boxscore → 戰報 → 排行榜。手機寬度可正常檢視。
3. 文字對比符合 WCAG AA；無障礙掃描沒有 error。（§9.1 指定用 Impeccable 掃描；工具不在 repo 內，由 reviewer 執行或回報無法執行。）
4. 附換皮前後截圖對照，存放在 `handoff/screenshots/before/`、`handoff/screenshots/after/`，檔名用路由命名。

---

## 8. 審查重點（給 reviewer，對照 REVIEW.md）

| REVIEW.md 項目 | 本輪最容易出事的地方 |
|---|---|
| 1 成績算錯 | Ghost 得分沒進球隊總分（§2.4 三處加總）；Ghost 混進排行榜或規定打席；季中轉隊後排行榜重複列或球員頁覆蓋（§5.4） |
| 2 資料越界 | 多聯盟帳號用 A 聯盟 token 讀寫 B 聯盟；角色取自 token 而非 membership；super_admin 能寫；公開端點漏欄位或漏 `league_id` 過濾；換聯盟後前端快取／SW 快取殘留 |
| 3 計分表資料遺失 | Ghost 列儲存後消失或 `data_version` 沒更新；Astryx 換皮改壞成績輸入表格 |
| 4 遷移弄壞 production | 5 支 migration 的 downgrade 與 How to revert；backfill 正確性；不可自動刪資料 |
| 5 登入／邀請失效 | cookie、rotation、重複使用偵測、CSRF 標頭；既有帳號接受邀請取得不該有的角色；限速誤鎖 |
| 6 PWA 卡舊版 | `sw.js` 的 `CACHE_VERSION` 與 `CLEAR_API_CACHE` |

登入、schema／migration 都屬於 REVIEW.md「一定要先問 Kris」的類別：本輪方向已由 Kris 核准，但只限寫程式與本機測試，上線仍須 Kris 逐項同意。

---

## 9. 戰報計分板圖：定稿時背景預先產生＋一次只渲染一張（2026-12-08 追加，Kris 已同意）

### 9.1 為什麼要改

- 現況：`GET /games/{id}/report/image`（`app/api/reports.py`）在第一次有人看的時候才用 Playwright Chromium 截圖，存到 Storage，快取在 `report_images`（比對 `data_version` 與 `template_version`）。公開頁只讀快取、不產圖（§6.2）。
- 問題：正式環境只有 512MB。第一個看的人要等數秒；多場比賽同時沒有快取時會同時開多個 Chromium，可能把記憶體用完。
- 不在範圍：不動 `render.yaml`／`Dockerfile`／CI／前端；不引入 Celery 或 Redis；不處理中文字型（另案）；不新增 migration（`report_images` 表不變）；公開端點仍然不得產圖。

### 9.2 共用函式「確保圖片存在」

新檔 `app/services/report_image.py`：

`ensure_report_image(db, game, variant="template") -> (ReportImage, generated: bool)`

1. 查 `report_images`；`data_version` 與 `template_version` 都符合 → 直接回傳，`generated=False`。**這一步不拿鎖**，快取命中不可以被正在進行的渲染卡住。
2. 沒命中 → 取得渲染鎖（§9.3）。
3. **拿到鎖之後重新查一次**：比賽與快取列都要從資料庫重新讀（不可以用 session 裡的舊物件）。這時命中 → 回傳，`generated=False`，不渲染。比賽這時已經不是 `final` → 丟出例外，由呼叫端處理（端點回 422，背景工作記 log 後結束）。
4. 仍然沒命中 → 組資料、產 HTML、渲染、存檔、新增或更新 `report_images`、commit、刪除舊檔（盡力而為）。寫入的 `data_version` 是**組資料時讀到的版本**。回傳 `generated=True`。
5. 第 3、4 步整段都在鎖裡面。

行為與現在端點裡的那段程式相同，只是搬出來並加上鎖與重查。

`GET /games/{id}/report/image` 改為呼叫這個函式：權限、404、非 `final` 回 422、不支援的 `variant` 回 422、回應欄位都不變；`cached = not generated`。它仍然是備援：背景工作失敗或還沒跑完時，現場產生。

### 9.3 渲染鎖

- 放在 `app/services/report_render.py`，模組層級、程序內。`render_html_to_png` 自己會拿這把鎖，所以任何呼叫者（包含之後新增的）都不可能同時開兩個 Chromium。
- 使用 `threading.RLock`（可重入），不是單純的 `threading.Lock`。原因：`ensure_report_image` 必須握著鎖做「重查＋渲染」，而 `render_html_to_png` 裡面會再拿同一把鎖；用不可重入的鎖會自己卡死自己。對其他執行緒的效果和 `Lock` 一樣。
- 實際開 Chromium 的程式移到同檔的內部函式（例如 `_render`），`render_html_to_png` 只負責「拿鎖 → 呼叫它」，方便測試替換。
- 不設等待逾時。Playwright 的啟動與載入本身有 30 秒逾時，不會無限期佔住鎖。
- 已知限制（寫進模組註解）：鎖只在單一程序內有效。目前正式環境的啟動指令是單一 worker，所以成立；之後如果改成多 worker，這把鎖就不夠。

### 9.4 定稿後的背景工作

- `POST /games/{id}/finalize`（含 `force: true` 的強制定稿，同一個端點）在 `db.commit()` **成功之後**，用 FastAPI `BackgroundTasks` 排入 `generate_report_image_job(game_id)`。
- **不排**的情況：回 `needs_confirmation: true`（沒有真的定稿）、以相同 `Idempotency-Key` 重送（已經定稿過）、任何錯誤回應、reopen、void。
- 重新開啟後再定稿會讓 `data_version` 加一，再定稿時照樣排一次，產生新圖並取代舊圖。
- `generate_report_image_job`（放在 `app/services/report_image.py`）：
  1. **自己開一個新的 DB session**，結束時一定關閉。不可以沿用 request 的 session（回應送出後它就關了）。session 的來源要做成可替換（模組層級的工廠），測試才能換成測試用的連線。
  2. 用 `game_id` 重新讀比賽。比賽不存在或不是 `final` → 直接結束。
  3. 呼叫 `ensure_report_image`。
  4. **任何例外都接住**，用 `logging.getLogger(__name__).exception(...)` 記錄（含 `game_id`），不往外丟。定稿的回應在這之前已經決定，不受影響。
- 端點必須透過模組屬性呼叫（`report_image.generate_report_image_job`），測試才能替換。
- 已知限制：背景工作在同一個程序裡跑，程序重啟時還沒跑完的工作會消失；這時由 GET 端點的備援補上。

### 9.5 測試環境

- `TestClient` 會在回應前同步跑完背景工作。為了不讓既有測試每次定稿都真的開 Chromium、也不改變既有測試「定稿後第一次 GET 是 `cached: false`」的斷言，`backend/tests/conftest.py` 加一個 autouse fixture，**預設把背景工作換成不做事**；T31 的新測試再各自換回真的函式。
- `tests/test_super_admin_readonly.py` 目前替換的是 `reports_api.render_html_to_png`，程式搬走後這個替換目標要跟著改（只改目標，不改斷言）。
- `tests/test_public_api.py` 既有的「公開端點絕不呼叫 Playwright」測試必須維持通過。
