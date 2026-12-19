# handoff/TASKS.md — 第 2 輪任務清單

- 規格：`handoff/SPEC.md` v1（以下「§」都指 SPEC.md 的章節）
- 流程與角色：`HERDR-ROLES.md`。一次只指派一個任務 ID；完成後 coder 把該任務狀態改成 `done` 並回報改了哪些檔案。
- 不 commit、不碰 `render.yaml`／`vercel.json`／Dockerfile／CI、不對正式 DB 做任何事。

## 共用驗收指令

每個任務的驗收條件裡，「後端全套」「前端全套」指的是：

```bash
# 後端全套 —— 一定要明確指定本機 DB（conftest 會 DROP SCHEMA public，見 §0.4）
cd backend
export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/statscenter
ruff check app tests
pytest -q

# 前端全套
cd frontend
npm run lint && npm run build && npm test
```

每個任務除了自己列的測試，都要附上對應那一套的完整輸出結果。既有測試不可為了過關而改斷言，除非該任務的說明明講要改。

## 風險等級

- **高**：動到 migration／schema、登入與 token、權限判斷、成績計算。REVIEW.md 規定這類變更上線前要先問 Kris；本輪只做到本機。
- **中**：會改變使用者看到的資料範圍或既有 API 行為。
- **低**：純畫面或純測試。

## 總覽

| ID | 任務 | 批次 | 依賴 | 風險 | 狀態 |
|---|---|---|---|---|---|
| T01 | Ghost：migration 0013＋model | A | — | 高 | done |
| T02 | Ghost：打序／打擊／投球 API | A | T01 | 高 | done |
| T03 | Ghost：Boxscore／戰報／戰報圖顯示與總分 | A | T02 | 高 | done |
| T04 | Ghost：統計規則測試＋Golden 13 | A | T03 | 中 | done |
| T05 | Ghost：成績輸入前端 | A | T02 | 中 | done |
| T06 | Ghost：Boxscore／戰報頁前端 | A | T03、T05 | 低 | done |
| T07 | 多聯盟：migration 0014 `league_memberships` | B | T01 | 高 | done |
| T08 | 多聯盟：Principal 與 `deps.py` | B | T07 | 高 | done |
| T09 | 多聯盟：各 API 改用 membership＋取得第二聯盟 | B | T08 | 高 | done |
| T10 | A-11：補 6 支 super_admin 可讀 GET＋防寫測試 | B | T08 | 中 | done |
| T11 | 認證：migration 0015 `refresh_tokens`＋服務 | B | T07 | 高 | done |
| T12 | 認證：cookie／rotation／登出／切換聯盟端點 | B | T09、T11 | 高 | done |
| T13 | 認證：登入限速 | B | T12 | 中 | done |
| T14 | 前端：cookie 版登入流程＋SW 快取清除 | B | T12 | 高 | done |
| T15 | 前端：切換聯盟 | B | T14 | 中 | done |
| T16 | 前端：super_admin 唯讀檢視 | B | T10、T15 | 中 | done |
| T17 | 轉隊：migration 0016＋排行榜／球員頁多列處理 | B | T11 | 高 | done |
| T18 | 轉隊：API＋名單快照調整＋Golden 09 | B | T08、T17 | 高 | done |
| T18b | 轉隊：inactive 名單列只限這場比賽原本就有的 `roster_id` | B | T18 | 高 | done |
| T19 | 前端：轉隊對話框 | B | T16、T18 | 低 | done |
| T20 | 公開頁：migration 0017 `public_enabled` | C | T17 | 高 | done |
| T21 | 公開頁：公開 API＋白名單測試 | C | T03、T20 | 高 | done |
| T22 | 前端：公開頁 | C | T21 | 中 | done |
| T23 | 前端：聯盟管理的公開頁開關 | C | T19、T20 | 低 | done |
| T24 | Astryx：換皮前截圖＋升 React 19 | D | T06、T19、T22、T23 | 中 | done |
| T25 | Astryx：安裝鎖版＋外殼與共用元件 | D | T24 | 中 | done |
| T26 | Astryx：管理類頁面 | D | T25 | 中 | done |
| T27 | Astryx：瀏覽類頁面與公開頁 | D | T25 | 中 | done |
| T28 | Astryx：成績輸入頁 | D | T25 | 高 | done |
| T29 | Astryx：清理舊相依＋截圖＋對比掃描 | D | T26、T27、T28 | 中 | done |
| T30 | 修 bug：匯出排行榜檔名含中文造成 500 | 獨立 | 無 | 低 | done |
| T31 | 戰報圖：定稿時背景預先產生＋渲染鎖 | 獨立 | 無 | 中 | done |

## 可以平行的組合（給 coder2）

平行的條件是「依賴都已 PASS」且「不碰同一批檔案」。含 migration 的任務（T01、T07、T11、T17、T20）因為 Alembic 是單線，彼此**不能**平行，且必須照這個順序做。

| 主力 coder 在做 | coder2 可同時做 | 為什麼不衝突 |
|---|---|---|
| T03（後端 services） | T05（前端成績輸入） | 一個只動 `backend/`，一個只動 `frontend/` |
| T07（migration＋model） | T04（只新增測試與 fixture） | T04 不動 `app/`；注意 T04 不可動 `conftest.py`（T07 會改） |
| T09（teams／admin_leagues／invitations） | T10（exports／media／reports） | 動的 API 檔案完全不同；兩者都不動 `deps.py` |
| T12（auth 端點） | T06（前端 Boxscore／戰報頁） | 後端 vs 前端 |
| T14（前端 client／auth） | T17（後端 migration＋services） | 前端 vs 後端 |
| T18（後端轉隊 API） | T15 或 T16（前端） | 後端 vs 前端 |
| T18b（後端 `roster_snapshot.py`、`games.py`） | T16 或 T19（前端） | 後端 vs 前端 |
| T19（TeamRosterPage＋`client.ts`） | T22（公開頁，全在新檔＋`App.tsx`） | T22 規定不動 `client.ts`／`types.ts` |
| T26 | T27 | 各自的頁面檔不重疊；共用元件已在 T25 定案，T26／T27／T28 不得修改 |

**不能平行**（會改同一個檔）：
- T05 → T06（都改 `frontend/src/api/types.ts`）
- T14 → T15 → T16 → T19 → T23（都改 `frontend/src/api/client.ts`，前三個還都改 `AppLayout.tsx`）
- T12 → T13（都改 `backend/app/api/auth.py`、`invitations.py`）
- T08 → T09／T10（T08 先把 `deps.py` 定案）
- T28 建議由主力 coder 做，不交給 coder2。

---

## 批次 A：Ghost Player（§2）

### T01 Ghost：migration 0013＋model
- **狀態**：done
- **依賴**：無
- **風險**：高（schema）
- **會動到**：
  - 新增 `backend/app/migrations/versions/20261208_0013_ghost_players.py`
  - `backend/app/models/game.py`
  - `backend/tests/test_constraints.py`
- **內容**：照 §2.2 修改 `game_lineups`、`pitching_lines`（可 NULL 欄位、`ghost_no`、3 個 CHECK、2 個部分唯一索引）。downgrade 遇到 Ghost 資料要中止並印訊息。檔頭寫 How to revert。
- **驗收條件**：
  1. `pytest -q tests/test_migrations.py tests/test_constraints.py` 通過。
  2. `test_constraints.py` 新增案例，每個約束各一個「應被 DB 拒絕」的測試：同時有 `roster_id` 與 `ghost_no`；兩者皆 NULL；`ghost_no = 0`；同場同隊重複 `ghost_no`（打序）；Ghost 投手 `is_win = true`；Ghost 投手 `is_save = true`。另有一個「合法 Ghost 列可寫入」的測試。
  3. 新增測試：有 Ghost 列時呼叫 downgrade 到 `20260905_0012` 會失敗且資料還在；刪掉 Ghost 列後 downgrade 成功。
  4. 後端全套通過（既有測試不需修改）。

### T02 Ghost：打序／打擊／投球 API
- **狀態**：done
- **依賴**：T01
- **風險**：高（成績輸入）
- **會動到**：
  - 新增 `backend/app/services/ghost.py`
  - `backend/app/schemas/lineup.py`、`schemas/batting.py`、`schemas/pitching.py`
  - `backend/app/api/games.py`
  - 新增 `backend/tests/test_ghost_entry.py`
- **內容**：照 §2.3。不改 `services/boxscore.py` 等顯示層（那是 T03）。
- **驗收條件**（`pytest -q tests/test_ghost_entry.py tests/test_score_entry.py`）：
  1. 打序可混合正式球員與 Ghost 存入並讀回；Ghost 列 `is_ghost=true`、`name == "Ghost #1"`、`roster_id`／`player_id`／`number` 為 null。
  2. 同一列同時給 `number` 與 `ghost_no`、兩者都沒給、`ghost_no=0`、同隊 `ghost_no` 重複 → 各回 422。
  3. Ghost 打序列可以存打擊成績並讀回。
  4. Ghost 投手列可存可讀；六個決定旗標任一為 true → 422，且資料庫沒有被寫入。
  5. 同一隊可存 5 名 Ghost（無人數上限）。
  6. 每次成功的 PUT 仍會讓 `data_version` 加 1；用舊 `data_version` 仍回 409。
  7. 以聯盟 admin 身份即可完成以上操作，沒有額外權限檢查；`power`／`user` 角色仍是 403。
  8. `GET /games/{id}/lineups/{team}`、`/batting`、`/pitching` 在有 Ghost 列時回 200（不可 500）。
  9. 後端全套通過。

### T03 Ghost：Boxscore／戰報／戰報圖顯示與總分
- **狀態**：done
- **依賴**：T02
- **風險**：高（比分計算）
- **會動到**：
  - `backend/app/services/boxscore.py`、`services/reports.py`、`services/report_template.py`、`services/exports.py`
  - 新增 `backend/tests/test_ghost_display.py`
- **內容**：照 §2.4。四處 INNER JOIN 改 OUTER JOIN、總分含 Ghost、`TEMPLATE_VERSION` 加一號。
- **驗收條件**（`pytest -q tests/test_ghost_display.py tests/test_boxscore.py tests/test_reports.py tests/test_report_image.py tests/test_exports.py tests/test_mvp.py`）：
  1. 一場主隊有 Ghost 得 2 分的定稿比賽：`boxscore.line_score.home_totals.r`、`report-highlights.home_score`、`build_report_data` 的主隊 R，三者都等於逐局比分加總。
  2. Boxscore 打擊與投球表都列出 Ghost，`name == "Ghost #n"`、`player_id is None`、`is_ghost is True`、打擊率為 null、投手 `decision is None`。
  3. Ghost 打全壘打時，`batting_notes.HR` 與 highlights 的 `home_runs` 出現 `Ghost #n`。
  4. 戰報 HTML（`render_report_html`）含 `Ghost #1` 字樣；Boxscore Excel 匯出成功且含 Ghost 列。
  5. 沒有 Ghost 的比賽，以上輸出與修改前完全相同（既有測試不改即通過）。
  6. 後端全套通過。

### T04 Ghost：統計規則測試＋Golden 13
- **狀態**：done
- **依賴**：T03
- **風險**：中（只新增測試；若測試失敗代表 T02／T03 有錯，退回該任務）
- **會動到**：
  - 新增 `backend/tests/test_ghost_stats.py`
  - `backend/tests/test_golden_dataset.py`（只新增一個測試函式）
  - 新增 `fixtures/golden/13_ghost_player/`；`fixtures/golden/manifest.json` 加一筆
  - **不可**修改 `backend/app/` 與 `tests/conftest.py`
- **內容**：把 §2.5 表格的每一列寫成測試；新增 Golden 情境 13。
- **驗收條件**（`pytest -q tests/test_ghost_stats.py tests/test_golden_dataset.py`）：
  1. 打擊、投球排行榜回應中沒有任何 Ghost 列。
  2. 同一組正式球員數據，「該隊有 Ghost」與「沒有 Ghost」兩種比賽設定下，每位正式球員的 `qualified` 與所有率值相同。
  3. 對方投手對 Ghost 的三振計入該投手排行榜 SO；我方打者對 Ghost 投手的安打計入該打者排行榜 H。
  4. 戰績排名的勝負與得失分含 Ghost 得分。
  5. 含 Ghost 且數字平衡的比賽，`POST /validate` 四項核對全部 ok。
  6. 兩場都有 `Ghost #1`：球員相關 API 與排行榜都沒有任何跨場合計的 Ghost 數據。
  7. Golden 13 fixture 產生，內容包含：比分與勝負、Boxscore 的 Ghost 標示、排行榜（無 Ghost）、對手成績。既有 12 個 Golden 測試不變。
  8. 後端全套通過。

### T05 Ghost：成績輸入前端
- **狀態**：done
- **依賴**：T02
- **風險**：中
- **會動到**：
  - `frontend/src/api/types.ts`（Ghost 相關型別**全部在這個任務改完**，含 Boxscore 列的 `player_id` 可 null 與 `is_ghost`）
  - `frontend/src/pages/scoreEntry/BattingGrid.tsx`、`PitchingGrid.tsx`、`validation.ts`、`validation.test.ts`、`ScoreEntryPage.css`
  - `frontend/src/pages/ScoreEntryPage.tsx`
- **內容**：照 §2.7 前四點。儲存格維持原生 `<input>`／`<select>`。
- **驗收條件**：
  1. 新增 vitest：`g` 鍵切換某列為 Ghost；預設 n 為該隊未使用的最小正整數（打序與投手合看）；Ghost 列送出的 payload 是 `{ghost_no: n}` 且不含 `number`；Ghost 投手列的決定勾選框為 disabled。
  2. 既有 `validation.test.ts`、`App.test.tsx` 通過。
  3. 前端全套通過。
  4. 手動（本機起前後端）：建一場比賽，一隊放 2 名 Ghost 打者＋1 名 Ghost 投手，全程只用鍵盤輸入並儲存，重新整理後資料還在；每格儲存狀態顯示正常。回報時附操作步驟與結果。

### T06 Ghost：Boxscore／戰報頁前端
- **狀態**：done
- **依賴**：T03、T05
- **風險**：低
- **會動到**：`frontend/src/pages/BoxscorePage.tsx`、`ReportPage.tsx`（不動 `types.ts`，T05 已改好）
- **內容**：§2.7 最後一點；MVP 選單不列 Ghost。
- **驗收條件**：
  1. 新增 vitest：Boxscore 的 Ghost 列顯示 `Ghost #1`、不是連結、打擊率欄為「—」；MVP 選單選項不含 Ghost。
  2. 前端全套通過。

---

## 批次 B：跨聯盟權限模型＋認證＋轉隊（§3、§4、§5）

### T07 多聯盟：migration 0014 `league_memberships`
- **狀態**：done
- **依賴**：T01（migration 順序）
- **風險**：高（schema＋backfill）
- **會動到**：
  - 新增 `backend/app/migrations/versions/20261208_0014_league_memberships.py`
  - `backend/app/models/tenancy.py`、`models/__init__.py`
  - 新增 `backend/app/services/memberships.py`
  - `backend/tests/conftest.py`（`make_user` 同時建 membership）
  - `backend/app/db/seed.py`、`backend/tests/test_seed.py`
  - `backend/tests/test_migrations.py`（`EXPECTED_TABLES`）
- **內容**：照 §3.2；`services/memberships.py` 照 §3.3 列的五個函式。**這個任務不改任何授權邏輯**（`deps.py` 不動），只把資料與輔助函式備好。
- **驗收條件**：
  1. `pytest -q tests/test_migrations.py tests/test_seed.py` 通過。
  2. 新增 migration 測試：在 0013 版 schema 下建 1 個 super_admin、2 個不同聯盟的一般帳號（不同角色、其中一個 inactive），升到 0014 後 `league_memberships` 恰有 2 列，`league_id`／`role`／`status` 與 `users` 一致；super_admin 沒有列。
  3. 新增 migration 測試：升級後把某帳號的 membership 角色改成 admin，downgrade 到 0013 後 `users.role` 為 admin，表已不存在。
  4. `role='super_admin'` 的 membership、重複的 `(league_id, user_id)` 會被 DB 拒絕（寫進 `test_constraints.py` 或新檔）。
  5. 新表已開 RLS（查 `pg_class.relrowsecurity`）。
  6. 後端全套通過。

### T08 多聯盟：Principal 與 `deps.py`
- **狀態**：done
- **依賴**：T07
- **風險**：高（所有端點的身份判斷）
- **會動到**：
  - `backend/app/api/deps.py`
  - `backend/app/api/auth.py`（只改 `/me` 與 login 發 token 時的聯盟／角色來源；cookie 是 T12）
  - `backend/app/schemas/user.py`、`schemas/auth.py`
  - 各 API 檔中 `user: User = Depends(get_current_user)` 的型別註記（機械式替換成 `Principal`）；`backend/app/services/player_privacy.py` 的型別註記
  - 新增 `backend/tests/test_memberships_auth.py`
- **內容**：照 §3.3 前半（Principal、`get_current_user`）與 §3.4 的 login 聯盟選擇規則、`/me` 的 `memberships`。login 回應此時仍保留 body 裡的 `refresh_token`（T12 才移除）。
- **驗收條件**（`pytest -q tests/test_memberships_auth.py tests/test_auth.py tests/test_tenant_isolation.py tests/test_user_accounts.py`）：
  1. 同一帳號在聯盟 A 是 admin、在聯盟 B 是 user：用 A 的 token 可建比賽；用 B 的 token 建比賽得 403；用 A 的 token 讀 B 聯盟的球隊／比賽／球員得 404。
  2. **角色取自資料庫**：手工簽一個 `role="admin"`、`league_id=B` 的 token（該帳號在 B 實際是 user）→ 寫入端點仍得 403。
  3. 手工簽一個 `league_id` 為「沒有 membership 的聯盟」的 token → 401。
  4. membership 改成 inactive 後，原本有效的 token 立刻得到 401。
  5. login 帶 `league_id`：有 membership → `active_league_id` 等於它；沒有 → 403。不帶 → 用預設聯盟。回應含 `memberships`。
  6. `/me` 回傳目前聯盟的 `role`／`league_id`／`league_name` 與 `memberships`；super_admin 的 `memberships` 為 `[]`。
  7. 單一聯盟帳號的所有既有測試不改斷言即通過；後端全套通過。

### T09 多聯盟：各 API 改用 membership＋取得第二聯盟
- **狀態**：done
- **依賴**：T08
- **風險**：高（帳號與角色指派）
- **會動到**：
  - `backend/app/api/teams.py`、`api/admin_leagues.py`、`api/invitations.py`
  - `backend/app/schemas/league.py`、`schemas/invitation.py`
  - `backend/tests/test_admin_leagues.py`、`tests/test_invitations.py`、`tests/test_user_accounts.py`（新增案例）
  - **不動** `deps.py`、`auth.py`、`exports.py`、`media.py`、`reports.py`
- **內容**：照 §3.3 的「必須清掉的舊寫法」表（teams、admin_leagues、invitations 三個檔的列）與 §3.5。
- **驗收條件**（`pytest -q tests/test_admin_leagues.py tests/test_invitations.py tests/test_user_accounts.py tests/test_teams_crud.py`）：
  1. 聯盟 A 的既有帳號用正確密碼接受聯盟 B 的隊長邀請 → 200；該帳號現在有兩個 membership；B 聯盟該隊 `captain_user_id` 是他；回傳 token 的聯盟是 B；他在 A 的角色不變。
  2. 同上但密碼錯 → 401，沒有新增 membership，邀請仍是 pending。
  3. 已是 B 聯盟成員再接受 B 的邀請 → 409；super_admin 帳號接受邀請 → 409。
  4. 球員邀請同理：既有帳號接受後，B 聯盟的 `players.user_id` 連到他；他在 A 聯盟連結的球員不受影響。
  5. `promote` 用 `email` 指定另一聯盟的既有帳號 → 該帳號取得本聯盟 admin membership，原聯盟角色不變；`user_id` 與 `email` 同時給或都沒給 → 422。
  6. 建隊長帳號、建球員帳號、bootstrap admin 之後，該帳號有對應的 membership 且能登入操作。
  7. 列 admin、列可升級帳號的結果以 membership 為準（在 A 是 admin、在 B 是 user 的帳號：出現在 A 的 admin 清單、B 的可升級清單）。
  8. `grep -rn "\.league_id [!=]= league_id" backend/app/api` 沒有對使用者物件的比對；`grep -rn "user.role = \|\.role = \"admin\"" backend/app/api` 無結果。把 grep 輸出附在回報裡。
  9. 後端全套通過。

### T10 A-11：補 6 支 super_admin 可讀 GET＋防寫測試
- **狀態**：done
- **依賴**：T08
- **風險**：中
- **會動到**：
  - `backend/app/api/exports.py`、`api/media.py`、`api/reports.py`
  - 新增 `backend/tests/test_super_admin_readonly.py`
  - **不動** `deps.py`、`teams.py`、`admin_leagues.py`、`invitations.py`
- **內容**：照 §3.6。
- **驗收條件**（`pytest -q tests/test_super_admin_readonly.py tests/test_media.py tests/test_reports.py tests/test_exports.py tests/test_report_image.py`）：
  1. 6 支 GET：super_admin 帶 `?league_id=` → 200 且資料屬於該聯盟；不帶 → 422；帶不存在的聯盟 → 404。
  2. 一般角色帶別的聯盟的 `?league_id=` → 參數被忽略，只拿到自己聯盟的資料。
  3. super_admin 看得到未發布戰報與已下架媒體；`report-highlights` 對 `power`／`user` 仍是 403。
  4. **防寫測試**：從 `app.routes` 動態列舉所有 POST／PUT／PATCH／DELETE 路由（排除 `/admin/leagues`、`/auth/`、`/invitations/{token}/accept`），用 super_admin token（含帶 `?league_id=`）逐一呼叫，全部得到 403。測試要斷言列舉到的路由數大於 0。
  5. 後端全套通過。

### T11 認證：migration 0015 `refresh_tokens`＋服務
- **狀態**：done
- **依賴**：T07（migration 順序）
- **風險**：高（schema＋token）
- **會動到**：
  - 新增 `backend/app/migrations/versions/20261208_0015_refresh_tokens.py`
  - 新增 `backend/app/models/auth.py`；`models/__init__.py`
  - 新增 `backend/app/services/refresh_tokens.py`
  - `backend/tests/test_migrations.py`（`EXPECTED_TABLES`）
  - 新增 `backend/tests/test_refresh_tokens.py`
- **內容**：照 §4.2 建表；服務提供 `issue`（新 family）、`rotate`、`revoke_family`、`purge_expired`，含 §4.3 的重複使用偵測與 10 秒寬限。時間來源要能在測試中注入。**不改端點**（T12）。
- **驗收條件**（`pytest -q tests/test_refresh_tokens.py tests/test_migrations.py`）：
  1. 資料庫只存雜湊：`token_hash` 不等於原始 token，長度 64。
  2. rotate 有效 token → 回新 token，舊的 `rotated_at` 有值，同 `family_id`。
  3. 舊 token 在 10 秒內再用 → 成功再發一個；超過 10 秒再用 → 失敗，且整個 family 的 `revoked_at` 都有值，連最新那個也不能再用。
  4. 過期、已撤銷、不存在的 token → 失敗。
  5. `revoke_family` 後該 family 全部失效；`purge_expired` 只刪過期列。
  6. 新表已開 RLS；upgrade／downgrade 測試通過。
  7. 後端全套通過。

### T12 認證：cookie／rotation／登出／切換聯盟端點
- **狀態**：done
- **依賴**：T09、T11
- **風險**：高（登入）
- **會動到**：
  - `backend/app/api/auth.py`、`api/invitations.py`（accept 的回應與 cookie）
  - `backend/app/core/security.py`、`core/config.py`、`backend/app/main.py`（CORS credentials 規則）
  - `backend/app/schemas/auth.py`、`schemas/invitation.py`
  - `backend/.env.example`
  - `backend/tests/test_auth.py`、`tests/test_invitations.py`、`tests/conftest.py`（如需輔助函式）
- **內容**：照 §3.4（switch-league）、§4.3。
- **驗收條件**（`pytest -q tests/test_auth.py tests/test_invitations.py tests/test_memberships_auth.py`）：
  1. login 成功：回應 body **沒有** `refresh_token`；`Set-Cookie` 有 `sc_refresh`，屬性含 `HttpOnly`、`Path=/api/v1/auth`、`Max-Age`、`SameSite=lax`。
  2. `/auth/refresh` 只靠 cookie：成功回新 access token 並換發 cookie（值與舊的不同）；沒帶 `X-Requested-With: statscenter` → 403；沒 cookie → 401。
  3. 用換發前的舊 cookie 值（超過寬限時間）再 refresh → 401，之後連新 cookie 也 401（family 已撤銷）。
  4. `/auth/logout` → 204、cookie 被清除、原 cookie 不能再 refresh；沒 cookie 呼叫也回 204。
  5. `/auth/switch-league`：有 membership → 新 access token 的聯盟是目標聯盟，之後 `/auth/refresh` 拿到的 access token 仍是目標聯盟；沒 membership → 404；super_admin → 403；沒 cookie → 401。
  6. membership 被停用後，refresh → 401。
  7. 接受邀請成功也會設 cookie，body 沒有 `refresh_token`。
  8. `COOKIE_SECURE=true`、`COOKIE_SAMESITE=none` 時 cookie 屬性跟著變（用設定覆寫測試）。
  9. `CORS_ORIGINS="*"` 時 `allow_credentials` 為 False；明確來源時為 True（單元測試檢查 middleware 設定或回應標頭）。
  10. `grep -rn "create_refresh_token" backend/app` 無結果。
  11. 後端全套通過（既有 `test_auth.py` 中依賴 body `refresh_token` 的測試，依本任務規格改寫，並在回報中列出改了哪幾個）。

### T13 認證：登入限速
- **狀態**：done
- **依賴**：T12
- **風險**：中
- **會動到**：
  - 新增 `backend/app/services/rate_limit.py`
  - `backend/app/api/auth.py`、`api/invitations.py`
  - `backend/app/core/config.py`、`backend/.env.example`
  - `backend/tests/conftest.py`（autouse 重設計數器）
  - 新增 `backend/tests/test_rate_limit.py`
- **內容**：照 §4.5。
- **驗收條件**（`pytest -q tests/test_rate_limit.py tests/test_auth.py tests/test_invitations.py`）：
  1. 同一 Email 連續 10 次錯誤密碼後，第 11 次（即使密碼正確）→ 429、`code == "rate_limited"`、有 `Retry-After` 標頭。
  2. 把時間往後推 15 分鐘（注入時間，不可 `sleep`）→ 可以正常登入。
  3. 9 次失敗後成功登入 → 計數歸零（之後再失敗 9 次不會被鎖）。
  4. Email 大小寫不同視為同一個；A 帳號被鎖不影響 B 帳號。
  5. 接受邀請的「既有帳號密碼錯誤」分支也計數並受同一限制。
  6. `RATE_LIMIT_TRUST_XFF` 預設 False 時，不同 Email 的大量失敗不會觸發 IP 層級的 429；設為 True 時第 51 次失敗 → 429。
  7. 後端全套通過（確認沒有其他測試因限速互相干擾）。

### T14 前端：cookie 版登入流程＋SW 快取清除
- **狀態**：done
- **依賴**：T12
- **風險**：高（登入）
- **會動到**：
  - `frontend/src/api/client.ts`、`frontend/src/auth/AuthContext.tsx`
  - `frontend/src/pages/AcceptInvitePage.tsx`、`pages/LoginPage.tsx`、`components/AppLayout.tsx`（登出改為呼叫 API）
  - `frontend/public/sw.js`、`frontend/src/pwa/registerServiceWorker.ts`
  - 新增 `frontend/src/api/client.test.ts`
- **內容**：照 §4.4。
- **驗收條件**：
  1. 新增 vitest（mock `fetch`）：login 後 `localStorage` 沒有 `sc_refresh_token`；啟動時殘留的 `sc_refresh_token` 會被刪除；401 時呼叫 `/auth/refresh` 帶 `credentials: "include"` 與 `X-Requested-With`、不帶 body 的 refresh token；三個同時發生的 401 只觸發一次 refresh；refresh 失敗會觸發登出事件；`logout()` 會打 `/auth/logout`，API 失敗時本機狀態仍被清掉。
  2. `grep -rn "sc_refresh_token\|refresh_token" frontend/src` 只剩「刪除舊 key」那一處。
  3. `sw.js`：`CACHE_VERSION` 已加一號；收到 `CLEAR_API_CACHE` 會刪除 runtime 快取；既有 `SKIP_WAITING` 行為不變。
  4. 前端全套通過。
  5. 手動（本機，前端 `localhost:5173`、後端 `localhost:8000`、`CORS_ORIGINS=http://localhost:5173`）：登入 → 開發者工具確認 cookie 為 HttpOnly → 把 `sc_access_token` 手動刪掉或改壞後操作任一頁，會自動 refresh 不被登出 → 登出後按上一頁無法再取得資料。回報附步驟與結果。

### T15 前端：切換聯盟
- **狀態**：done
- **依賴**：T14
- **風險**：中
- **會動到**：`frontend/src/api/client.ts`、`api/types.ts`、`components/AppLayout.tsx`、`hooks/useMe.ts`；新增 `frontend/src/components/LeagueSwitcher.tsx` 與測試
- **內容**：照 §3.7「切換聯盟」。
- **驗收條件**：
  1. 新增 vitest：`memberships` 只有 1 個時不顯示切換選單；2 個時顯示並標出目前聯盟；點選另一個會呼叫 `/auth/switch-league`、存新 token、呼叫 `queryClient.clear()`、送 `CLEAR_API_CACHE`、導到 `/games`。
  2. 前端全套通過。
  3. 手動：用一個兩聯盟帳號（本機 seed 或手動建立）切換，比賽、排行榜、球隊三頁的資料都換成另一個聯盟；頁首聯盟名稱與角色標示跟著變；在 A 是 admin、在 B 是 user 時，切到 B 後看不到管理按鈕。

### T16 前端：super_admin 唯讀檢視
- **狀態**：done
- **依賴**：T10、T15
- **風險**：中
- **會動到**：`frontend/src/api/client.ts`、`components/AppLayout.tsx`、`App.tsx`、`pages/admin/LeaguesPage.tsx`、`components/RequireRole.tsx`（如需）；新增 `frontend/src/auth/viewLeague.ts` 與測試
- **內容**：照 §3.7「super_admin 檢視」。
- **驗收條件**：
  1. 新增 vitest：檢視模式下 GET 請求的 URL 帶 `league_id=<所選>`（原本已有查詢參數的 URL 也正確）；POST／PUT／PATCH／DELETE 不帶；非 super_admin 即使 `sessionStorage` 有值也不帶。
  2. 新增 vitest：檢視模式顯示「唯讀檢視：〈聯盟名稱〉」橫幅；super_admin 進 `/games/new`、`/games/:id/score-entry`、`/schedule`、`/my-team` 會被導回 `/games`。
  3. 前端全套通過。
  4. 手動：super_admin 登入 → 選聯盟 → 逐頁（比賽清單、Boxscore、戰報、排行榜、戰績排名、球隊、名單、球員頁、匯出排行榜 Excel）都能看到該聯盟資料，且沒有任何新增／編輯／上傳／邀請／匯入按鈕；換另一個聯盟後資料跟著換；結束檢視回到聯盟管理。回報附每一頁的結果。

### T17 轉隊：migration 0016＋排行榜／球員頁多列處理
- **狀態**：done
- **依賴**：T11（migration 順序）
- **風險**：高（schema＋成績彙總）
- **會動到**：
  - 新增 `backend/app/migrations/versions/20261208_0016_transfer_constraints.py`
  - `backend/app/models/roster.py`
  - `backend/app/services/player_stats.py`、`services/leaderboard.py`
  - `backend/tests/test_constraints.py`、`tests/test_migrations.py`；新增 `backend/tests/test_midseason_team_split.py`
- **內容**：照 §5.2、§5.4 的排行榜與球員頁兩點。這個任務還沒有轉隊 API，測試用 ORM 直接造出「同一球員同一賽季在兩隊各有定稿比賽」的資料。
- **驗收條件**（`pytest -q tests/test_midseason_team_split.py tests/test_constraints.py tests/test_migrations.py tests/test_leaderboards.py tests/test_player_stats.py`）：
  1. 同一球員同一賽季在兩隊都有定稿比賽時，定稿（含 MV refresh）成功，不丟例外。（在 0015 版 schema 下這個情境會失敗——在回報中說明已確認。）
  2. 排行榜該球員有兩列（各隊一列），數字各自正確；`team_id` 篩選只回對應那一列；名次計算不出錯。
  3. 球員頁 `per_season` 該賽季只有一列，數字是兩隊加總，率值由加總後的數字計算。
  4. 兩個部分唯一索引會擋下：同聯盟兩個球員連到同一帳號；同賽季同球員兩筆 active 名單。
  5. 既有資料有重複時 upgrade 中止且資料沒被改動（測試：在 0015 版先塞重複資料再升級，預期失敗）。
  6. 後端全套通過。

### T18 轉隊：API＋名單快照調整＋Golden 09
- **狀態**：done
- **依賴**：T08、T17
- **風險**：高（名單與成績歸屬）
- **會動到**：
  - `backend/app/api/players.py`（或 `teams.py`，擇一，回報註明）、`backend/app/schemas/player.py`
  - `backend/app/services/roster_snapshot.py`
  - 新增 `backend/tests/test_player_transfer.py`
  - `backend/tests/test_golden_dataset.py`（Golden 09）、`fixtures/golden/09_player_transfer_preserves_past_totals/`、`fixtures/golden/manifest.json`
- **內容**：照 §5.3、§5.4 的 roster_snapshot 兩點與 Golden 09。
- **驗收條件**（`pytest -q tests/test_player_transfer.py tests/test_golden_dataset.py tests/test_tenant_isolation.py tests/test_score_entry.py`）：
  1. §5.3 表格的每一列各一個測試（404×2、422×2、409、200）。
  2. 轉到**其他聯盟**的球隊 → 404，球員資料沒變。
  3. `power`、`user`、super_admin 呼叫 → 403。
  4. 成功後：`players.team_id`／`number` 已更新；目前賽季原本 active 的 `season_rosters` 變 inactive；其他賽季的列不變；有一筆 `audit_logs`（`entity="player"`、`action="transfer"`、before／after 正確）。
  5. 轉隊前已定稿的比賽：Boxscore 與該賽季排行榜仍把舊成績算在原球隊。
  6. 轉隊後在新球隊出賽並定稿：成功；該球員在該賽季有兩筆 `season_rosters`（一 inactive、一 active）。
  7. 同季轉回原隊再出賽：原本那筆 inactive 列變回 active，沒有新增第三筆。
  8. 重開一場轉隊前的舊比賽並用原背號重存打序 → 200，仍對應到原本的名單列。
  9. Golden 09 改用轉隊 API 並通過；fixture 描述已更新。
  10. 後端全套通過。

### T18b 轉隊：inactive 名單列只限這場比賽原本就有的 `roster_id`
- **狀態**：done
- **依賴**：T18
- **風險**：高（成績歸屬；會改到所有比賽儲存打序／投手列都會走的路徑）
- **來源**：REVIEW.md「T18 — 審查 1」的「規格層面的風險」，lead 採用建議 (a)。
- **會動到**：
  - `backend/app/services/roster_snapshot.py`（`resolve_roster_by_number`：多收一個「這場比賽原本就有的 `roster_id`」參數，並更新函式註解）
  - `backend/app/api/games.py`（儲存打序、儲存投手列兩個呼叫端：在刪除舊資料**之前**取得該場該隊既有的 `roster_id`，再傳進去）
  - `backend/tests/test_player_transfer.py`（新增測試；既有測試不可刪、不可放寬）
  - 不動 migration、不動 `get_or_create_season_roster`、不動前端
- **內容**：照 §5.4 `resolve_roster_by_number` 修訂後的 1–3 點。
- **驗收條件**（`pytest -q tests/test_player_transfer.py tests/test_golden_dataset.py tests/test_score_entry.py tests/test_ghost_entry.py`）：
  1. 球員 X（#15）從 A 隊轉到 B 隊後，A 隊在一場**新比賽**的打序填 #15 → 422 `invalid_input`；資料庫裡這場比賽沒有任何指向 X 舊名單列的 `game_lineups`。
  2. 同上情境，在新比賽的**投手列**填 #15 → 422，沒有新增 `pitching_lines`。
  3. 重開一場**轉隊前**、X 有出賽的舊比賽，用原背號重新儲存打序 → 200，`roster_id` 等於原本那筆（現在是 inactive 的）名單列。T18 原本的這個測試維持通過。
  4. 同一場舊比賽，X 當時也有投球：重新儲存投手列 → 200，`roster_id` 不變。
  5. 一場轉隊前就存在、但 X **沒有出賽**的 A 隊舊比賽，重開後在打序填 #15 → 422。
  6. X 只在舊比賽的打序裡（沒投球）：重開後在投手列填 #15 → 200（兩張表取聯集）。
  7. A 隊有新的 active 球員沿用 #15 時，行為與 T18 相同（對應到新球員）；函式註解仍寫明這個已知限制。
  8. Golden 09 與後端全套通過。

### T19 前端：轉隊對話框
- **狀態**：done
- **依賴**：T16、T18
- **風險**：低
- **會動到**：`frontend/src/api/client.ts`、`api/types.ts`、`pages/TeamRosterPage.tsx`；新增 `frontend/src/components/TransferPlayerDialog.tsx` 與測試
- **內容**：照 §5.5。
- **驗收條件**：
  1. 新增 vitest：只有 admin 看得到「轉隊」；目標球隊選單不含目前球隊；送出呼叫 `POST /players/{id}/transfer`；409 時背號欄顯示錯誤訊息且對話框不關。
  2. 前端全套通過。
  3. 手動：把一名球員從 A 隊轉到 B 隊，兩隊名單頁都正確更新。

---

## 批次 C：免登入公開頁（§6）【欄位預設待 Kris 確認】

> 欄位白名單若在開工前被 Kris 調整，planner 會先更新 §6；coder 以當時的 SPEC.md 為準。

### T20 公開頁：migration 0017 `public_enabled`
- **狀態**：done
- **依賴**：T17（migration 順序）
- **風險**：高（schema）
- **會動到**：
  - 新增 `backend/app/migrations/versions/20261208_0017_league_public_enabled.py`
  - `backend/app/models/tenancy.py`、`backend/app/schemas/league.py`、`backend/app/api/admin_leagues.py`
  - `backend/tests/test_admin_leagues.py`、`tests/test_migrations.py`
- **內容**：照 §6.1。
- **驗收條件**（`pytest -q tests/test_admin_leagues.py tests/test_migrations.py`）：
  1. 升級後既有聯盟 `public_enabled` 全為 false；新建聯盟預設 false。
  2. super_admin 可用 `PATCH /admin/leagues/{id}` 開關；聯盟 admin 呼叫 → 403。
  3. `LeagueOut` 含 `public_enabled`。
  4. upgrade／downgrade 測試通過；後端全套通過。

### T21 公開頁：公開 API＋白名單測試
- **狀態**：done
- **依賴**：T03、T20
- **風險**：高（未登入可讀）
- **會動到**：
  - 新增 `backend/app/api/public.py`、`backend/app/schemas/public.py`
  - `backend/app/main.py`（掛 router）
  - 新增 `backend/tests/test_public_api.py`
  - 可重用 `services/leaderboard.py`、`standings.py`、`boxscore.py` 的函式，但**不可修改**它們的回傳內容
- **內容**：照 §6.2、§6.3。
- **驗收條件**（`pytest -q tests/test_public_api.py`）：
  1. 6 支端點在聯盟已開啟時不帶 token 可得 200。
  2. 聯盟未開啟、slug 不存在、聯盟 inactive → 三者回應的狀態碼與 body 完全相同（404）。
  3. **白名單**：每支端點斷言回應的 key 集合（含巢狀物件與陣列元素）完全等於 §6.2 列的欄位。另外把整個回應序列化成字串，斷言不含測試資料中的球員 Email、電話、`photo_url` 的值，也不含 `player_id`、`team_id`、`user_id`、`roster_id`、`photo_url`、`email`、`phone`、`logo_url` 這些 key。
  4. 未發布的戰報不在清單、直接用 id 取 → 404；別的聯盟的戰報 id 配這個 slug → 404；非 `final` 的比賽不計入排行榜與戰績。
  5. A 聯盟開啟、B 聯盟未開啟：A 的所有公開回應都不含 B 的任何球隊名或球員名。
  6. 公開戰報的 Boxscore 中 Ghost 顯示 `Ghost #n`；公開排行榜沒有 Ghost。
  7. 沒有圖片快取時 `image_url` 為 null，且測試確認沒有呼叫 `render_html_to_png`（mock 並斷言未被呼叫）；有有效快取時回傳其網址。
  8. `limit` 超過 50 → 422 或被截到 50（擇一，測試釘住）。
  9. 回應有 `Cache-Control: public, max-age=60`。
  10. `/api/v1/public` 底下沒有任何非 GET 路由（測試列舉 `app.routes` 斷言）。
  11. 後端全套通過。

### T22 前端：公開頁
- **狀態**：done
- **依賴**：T21
- **風險**：中
- **會動到**：
  - 新增 `frontend/src/api/public.ts`、`frontend/src/pages/public/`（`PublicLeaguePage.tsx`、`PublicReportsPage.tsx`、`PublicReportPage.tsx`、`PublicLayout.tsx` 與測試）
  - `frontend/src/App.tsx`（只新增 3 條路由）
  - **不動** `api/client.ts`、`api/types.ts`、`AppLayout.tsx`
- **內容**：照 §6.4 前六點。
- **驗收條件**：
  1. 新增 vitest：未登入（`localStorage` 無 token）進 `/p/demo` 不會被導到 `/login`；公開頁的請求不帶 `Authorization` 標頭；API 回 404 時顯示「此聯盟未開放公開頁面」；頁面掛載時 `document.head` 有 `robots noindex`，卸載後移除；球員姓名不是連結。
  2. 前端全套通過。
  3. 手動：本機開啟一個聯盟的公開頁，用無痕視窗看三個頁面（桌機與手機寬度）；關閉後三頁都顯示未開放。

### T23 前端：聯盟管理的公開頁開關
- **狀態**：done
- **依賴**：T19、T20
- **風險**：低
- **會動到**：`frontend/src/api/client.ts`、`api/types.ts`、`pages/admin/LeaguesPage.tsx`
- **內容**：§6.4 最後一點。
- **驗收條件**：
  1. 新增 vitest：開關呼叫 `PATCH /admin/leagues/{id}` 帶 `public_enabled`；開啟後顯示 `<origin>/p/<slug>` 與複製按鈕。
  2. 前端全套通過。

---

## 批次 D：Astryx 換皮（§7）—— 最後做

> 開工前提：批次 A–C 的前端任務（T05、T06、T14、T15、T16、T19、T22、T23）全部 PASS。批次 D 完全不動 `backend/`。

### T24 Astryx：換皮前截圖＋升 React 19
- **狀態**：done
- **依賴**：T06、T19、T22、T23
- **風險**：中
- **會動到**：`frontend/package.json`、`frontend/package-lock.json`；為相容 React 19 必要的最小程式修改；新增 `handoff/screenshots/before/`
- **內容**：先在目前的畫面拍下每個路由的截圖（桌機 1440 寬；可在手機寬度檢視的頁面加拍 390 寬）；再把 `react`、`react-dom`、`@types/react`、`@types/react-dom` 升到 19，並把因此需要升級的相依（`@testing-library/react`、`@vitejs/plugin-react` 等）升到相容版本。這個任務**不裝 Astryx**、不改畫面。
- **驗收條件**：
  1. `handoff/screenshots/before/` 有以下路由的截圖：登入、接受邀請、比賽清單、新增比賽、成績輸入、Boxscore、戰報、排行榜、戰績排名、球員頁、球隊清單、球隊名單、我的球隊、賽程管理、聯盟管理、super_admin 檢視模式、3 個公開頁。
  2. `npm ls react react-dom` 顯示 19.x 且沒有 peer dependency 錯誤（附輸出）。
  3. 前端全套通過，console 沒有 React 19 的棄用警告造成的測試失敗。
  4. 手動走一遍：登入、成績輸入存檔、Boxscore、排行榜，行為與升級前一致。
  5. 回報列出每個升版的套件與版號。

### T25 Astryx：安裝鎖版＋外殼與共用元件
- **狀態**：done
- **依賴**：T24
- **風險**：中
- **會動到**：
  - `frontend/package.json`、`package-lock.json`
  - `frontend/src/main.tsx`、`src/index.css`
  - `frontend/src/components/AppLayout.tsx`、`LeagueSwitcher.tsx`、`PageHeader.tsx`、`EmptyState.tsx`、`FormField.tsx`、`FormStatus.tsx`、`Loading.tsx`、`ConfirmDialog.tsx`、`StatusBadge.tsx`、`OfflineBanner.tsx`、`InvitationLinkDialog.tsx`、`TransferPlayerDialog.tsx`
  - `frontend/src/pages/LoginPage.tsx`、`pages/public/PublicLayout.tsx`
- **內容**：照 §7.2、§7.3。把上列共用元件的**對外 props 介面定案**——之後 T26／T27／T28 只能使用、不能修改這些共用元件；需要改時回報由主力 coder 處理。`src/components/ui/*` 先不刪（各頁面還在用），T29 才刪。
- **驗收條件**：
  1. `package.json` 中 `@astryxdesign/core` 為 `"0.7.19"`、`@astryxdesign/theme-neutral` 為 `"0.7.19"`、`@stylexjs/stylex` 為不帶 `^`／`~` 的固定版號；沒有無 scope 的 `astryx`。附 `npm ls @astryxdesign/core @astryxdesign/theme-neutral @stylexjs/stylex` 輸出。
  2. 用 Node 20 執行 `npm install && npm run build` 成功（CI 用 Node 20）。若失敗，停下來回報，不改 CI。
  3. 登入頁與登入後的外殼（頁首、導覽、使用者選單、切換聯盟、唯讀檢視橫幅、離線橫幅）已是 Astryx 外觀，功能不變。
  4. 前端全套通過。
  5. 回報列出每個共用元件對應使用的 Astryx 元件，以及 Astryx 沒有對應、暫時自寫的元件。

### T26 Astryx：管理類頁面
- **狀態**：done
- **依賴**：T25
- **風險**：中
- **會動到**：`frontend/src/pages/GamesListPage.tsx`、`NewGamePage.tsx`、`SchedulePage.tsx`、`TeamsPage.tsx`、`TeamRosterPage.tsx`、`MyTeamPage.tsx`、`AcceptInvitePage.tsx`、`pages/admin/LeaguesPage.tsx`（只動這些檔）
- **驗收條件**：
  1. 上列檔案不再 import `@/components/ui/*`（附 grep 輸出）。
  2. 各頁既有功能不變：建比賽、匯入賽程、建球隊、新增球員、匯入名單、轉隊、邀請連結、建聯盟、指派 admin、公開頁開關。回報逐項寫出手動驗證結果。
  3. 前端全套通過。

### T27 Astryx：瀏覽類頁面與公開頁
- **狀態**：done
- **依賴**：T25
- **風險**：中
- **會動到**：`frontend/src/pages/LeaderboardsPage.tsx`、`StandingsPage.tsx`、`PlayerPage.tsx`、`BoxscorePage.tsx`、`BoxscorePage.css`、`ReportPage.tsx`、`ReportPage.css`、`components/MediaWall.tsx`、`pages/public/PublicLeaguePage.tsx`、`PublicReportsPage.tsx`、`PublicReportPage.tsx`（只動這些檔）
- **驗收條件**：
  1. 上列檔案不再 import `@/components/ui/*`（附 grep 輸出）。
  2. 排行榜欄位排序、賽季篩選、匯出 Excel、Boxscore A4 列印版面、戰報編輯與發布、照片上傳、公開頁三頁，功能不變；手機寬度可正常檢視。回報逐項寫出手動驗證結果。
  3. 前端全套通過。

### T28 Astryx：成績輸入頁
- **狀態**：done
- **依賴**：T25
- **風險**：高（計分表資料遺失是 REVIEW.md 第 3 類問題）
- **會動到**：`frontend/src/pages/ScoreEntryPage.tsx`、`pages/scoreEntry/*`（只動這些檔）
- **內容**：只換外觀。儲存格維持原生 `<input>`／`<select>`；`gridNavigation.ts`、`validation.ts` 的邏輯不改。
- **驗收條件**：
  1. `git diff` 中 `gridNavigation.ts` 與 `validation.ts` 沒有邏輯變更；表格儲存格仍是原生元素（附 grep `<input`／`<select` 的輸出）。
  2. 既有與 T05 新增的成績輸入測試不改即通過；前端全套通過。
  3. 手動（全鍵盤）：建打序（含 Ghost）→ 輸入打擊、投球、逐局比分 → 每格儲存狀態正確 → 驗證 → 定稿（含強制定稿的二次確認）→ 重開 → 修正 → 再定稿。開兩個分頁同時編輯，後存的一方看到 409 提示且已輸入的內容沒有消失。回報逐步寫出結果。
  4. 手機寬度仍被擋在成績輸入之外。

### T29 Astryx：清理舊相依＋截圖＋對比掃描
- **狀態**：done
- **依賴**：T26、T27、T28
- **風險**：中
- **會動到**：刪除 `frontend/src/components/ui/`、`frontend/components.json`；`frontend/package.json`、`package-lock.json`、`src/index.css`、`src/lib/utils.ts`（若已無人使用）、`frontend/public/manifest.webmanifest`、`frontend/index.html`（theme-color）；新增 `handoff/screenshots/after/`
  - 這裡刪的是 repo 內已追蹤、且已無任何 import 的前端原始碼，屬於本任務範圍；與 A-8（刪未入版控檔案）無關，`files/`、`範例圖/`、`dawn-field.png` 不可碰。
- **驗收條件**：
  1. `grep -rn "components/ui\|radix-ui\|class-variance-authority\|next-themes\|tw-animate-css" frontend/src` 無結果；這些套件已從 `package.json` 移除（仍被使用的要在回報說明原因）。
  2. `src/index.css` 不再有「清晨球場」色票（amber／paper／stage 等自訂 token）。
  3. `handoff/screenshots/after/` 有與 T24 相同清單、相同檔名的截圖。
  4. 文字對比：對 after 截圖涵蓋的每個頁面跑無障礙檢查（Impeccable；沒有該工具時用 axe 並在回報註明），沒有 error，文字對比符合 WCAG AA。附掃描輸出。
  5. PWA：可加到主畫面的設定仍有效（manifest 可載入、圖示在）、離線橫幅與「有新版本」提示正常。
  6. 前端全套通過；`npm run build` 的產出大小與 T24 當時相比的差異寫在回報裡。
  7. §7.4 的完整流程由 reviewer 在桌機與手機寬度各走一遍。

---

## 獨立修正（不屬於任何批次）

### T30 修 bug：匯出排行榜檔名含中文造成 500
- **狀態**：done
- **依賴**：無
- **風險**：低
- **來源**：主力 coder 在 T16 手動測試時發現的既有 bug，一般 admin 也會遇到。
- **問題**：`backend/app/api/exports.py:40` 把賽季名稱直接放進 `Content-Disposition` 的 `filename=`。賽季名稱含中文時，HTTP 標頭無法以 latin-1 編碼，丟出 `UnicodeEncodeError`，回 500。
- **會動到**：只有 `backend/app/api/exports.py` 和 `backend/tests/test_exports.py`。不動 `games.py`（見下方「注意」）、不動前端。
- **可平行**：不碰其他 todo 任務的檔案，可以交給 coder2 和任何任務同時做。
- **內容**：
  1. 標頭改成同時帶兩個參數：`filename="<ASCII 後備檔名>"; filename*=UTF-8''<百分比編碼的 UTF-8 檔名>`（RFC 5987／RFC 6266）。
  2. ASCII 後備檔名：把賽季名稱裡非 ASCII 的字元，以及 `"`、`\`、控制字元去掉或換成 `_`；如果處理後賽季名稱部分是空的，用 `leaderboards-<season_id>.xlsx`。
  3. `filename*` 的值用 `urllib.parse.quote(名稱, safe="")` 編碼，不可以含未編碼的非 ASCII 字元、空白或引號。
  4. 賽季名稱是純 ASCII 時，下載到的檔名要和現在一樣（`leaderboards-<賽季名稱>.xlsx`）。
- **驗收條件**（`pytest -q tests/test_exports.py`，再跑後端全套）：
  1. 新增測試：賽季名稱是中文（例如「2026 春季聯賽」）時，`GET /exports/leaderboards.xlsx` 回 200，內容可以用 openpyxl 開啟。修正前這個測試必須是失敗的（500），回報裡寫明有先確認過。
  2. 同一個測試檢查 `Content-Disposition`：整個標頭值可以用 latin-1 編碼；有 ASCII 的 `filename=`；有 `filename*=UTF-8''`，百分比解碼後等於 `leaderboards-2026 春季聯賽.xlsx`。
  3. 新增測試：同一個中文名稱的賽季底下，`GET /games/{id}/boxscore.xlsx` 回 200，`Content-Disposition` 可以用 latin-1 編碼。
  4. 新增測試：賽季名稱含 `"` 或換行字元時回 200，標頭沒有被截斷或插入多餘的參數。
  5. 既有的 4 個 `test_exports.py` 測試不修改、仍然通過；後端全套通過。
- **注意（需要 lead 決定，不在 T30 範圍）**：Boxscore 匯出的檔名其實組在 `backend/app/api/games.py:756`，用的是 `game.code`（沒有就用 `game.id`），不是賽季名稱。所以驗收 3 在修正前就會通過，它只是防止退步。如果 `game.code` 允許填中文，那裡會有一模一樣的 500；要修就得動 `games.py`，超出「只動 exports.py」的限制。coder 做 T30 時請順手確認 `game.code` 能不能存入中文，把結果寫在回報裡，不要自己改 `games.py`。

### T31 戰報圖：定稿時背景預先產生＋渲染鎖
- **狀態**：done
- **依賴**：無（規格在 SPEC §9）
- **風險**：中。會改到定稿端點；定稿屬於「計分表資料」路徑，背景工作絕對不能讓定稿失敗或改變定稿的回應。
- **會動到**：
  - 新增 `backend/app/services/report_image.py`（`ensure_report_image`、`generate_report_image_job`）
  - `backend/app/services/report_render.py`（鎖＋內部渲染函式）
  - `backend/app/api/reports.py`（`get_report_image` 改呼叫共用函式）
  - `backend/app/api/games.py`（只有 `finalize_game`：加 `BackgroundTasks` 參數，commit 後排工作）
  - `backend/tests/conftest.py`（autouse fixture，預設關掉背景工作）
  - 新增 `backend/tests/test_report_image_pregen.py`
  - `backend/tests/test_super_admin_readonly.py`（只改 monkeypatch 的目標）
  - 不動：`public.py`、migration、`render.yaml`、`Dockerfile`、CI、前端、中文字型
- **不可平行**：會改 `games.py` 與 `conftest.py`，不要和其他正在改這兩個檔的後端任務同時做；可以和純前端任務平行。
- **內容**：照 SPEC §9.2–§9.5。
- **要跑的指令**（`DATABASE_URL` 必須是本機測試資料庫，見「共用驗收指令」；測試會清空該資料庫）：
  ```bash
  cd backend && export DATABASE_URL=<本機測試資料庫>
  .venv/bin/ruff check app tests
  .venv/bin/pytest -q tests/test_report_image_pregen.py tests/test_report_image.py tests/test_public_api.py tests/test_super_admin_readonly.py tests/test_score_entry.py tests/test_golden_dataset.py
  .venv/bin/pytest -q
  git checkout -- '../fixtures/golden/*/scoreboard.png'   # 若 Golden 測試改寫了 PNG，只還原 PNG
  ```
- **驗收條件**（新測試全部放在 `test_report_image_pregen.py`；除了第 9 條，Playwright 一律 mock，不可真的開 Chromium）：
  1. **定稿後背景產圖**：啟用背景工作後定稿 → 200；`report_images` 有該場的一列，`data_version` 等於定稿後的版本、`template_version` 是目前版本、`url` 有值；渲染剛好被呼叫 1 次。接著 `GET /games/{id}/report/image` 回 `cached: true`，渲染次數仍是 1。
  2. **強制定稿**（檢核不過、`force: true`）同樣會產圖。
  3. **不該排工作的情況**：回 `needs_confirmation: true` 時；用相同 `Idempotency-Key` 重送時；兩者渲染次數都不增加。
  4. **背景失敗不影響定稿**：渲染丟例外、Storage 存檔丟例外各測一次 → 定稿仍回 200、比賽狀態是 `final`、`data_version` 已加一、排行榜已更新；`report_images` 沒有新列；有一筆 ERROR 等級的 log（用 `caplog` 斷言，內容含 `game_id`）。之後 `GET …/report/image` 仍可現場產生（`cached: false`）。
  5. **重開再定稿**：第二次定稿後 `report_images` 仍只有一列，`data_version` 是新的，`url` 換新，舊檔有被要求刪除。
  6. **背景工作用自己的 session**：斷言工作裡用的 session 不是 request 的那一個，而且結束後（成功與失敗兩種情況）都有被關閉。
  7. **鎖會序列化並行呼叫**：把內部渲染函式換成「記錄同時進行數、睡一小段時間」的假函式，用 4 個以上的執行緒同時呼叫 `render_html_to_png` → 最大同時進行數是 1，全部都有回傳。
  8. **快取命中不渲染、也不等鎖**：(a) 已有有效快取時呼叫 `ensure_report_image` → 渲染 0 次；(b) 另一個執行緒正握著渲染鎖時，快取命中的呼叫仍然立刻回傳；(c) 第一次查詢沒命中、拿到鎖之後重查已命中（模擬等鎖期間別人已經產好）→ 渲染 0 次，回 `generated=False`。
  9. **既有行為不變**：`test_report_image.py`（5 個）與 `test_golden_dataset.py` 不修改且通過（這兩個會真的開 Chromium，確認加鎖後仍正常）；`test_public_api.py` 的「公開端點絕不呼叫 Playwright」測試通過；`test_super_admin_readonly.py` 只改替換目標、斷言不變。
  10. `ruff` 無錯誤；後端全套通過。
- **回報時請寫明**：`conftest.py` 的 autouse fixture 怎麼關掉背景工作、新測試怎麼換回來；全套測試時間和改動前相比有沒有明顯變慢。

---

## 上線前還需要 Kris 決定的事（不是任務，列在這裡避免遺漏）

1. §1 的 Q1–Q12。其中 Q1–Q4（公開頁欄位）影響 T21／T22；Q5（正式環境 cookie）決定之前，批次 B 的認證變更不應部署。
2. 5 支 migration 要在正式 DB 執行前，各自的備份與執行時機。
3. 正式環境需要新增的環境變數：`COOKIE_SECURE`、`COOKIE_SAMESITE`，以及確認 `CORS_ORIGINS` 不是 `*`。
