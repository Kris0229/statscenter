# Statscenter 規格書（更新版）2026-10-26

- 基準：GitHub `Kris0229/statscenter` main @ `1e2b0d4`（與 Kris 本機 `/Users/kris/statscenter` 一致）
- 最後 commit：2026-09-05 19:22（台北時間），距今約 7 週沒有新的變更
- 草稿由 Claude Haiku（`claude-haiku-5-5`）產出，再逐條對照 repo 修正
- 標示：【已確認】有檔案、commit 或程式碼佐證，括號內註明出處；【推論】是根據已確認的事實所做的判斷，還沒有驗證
- 出處代號：規格書 = `棒壘聯盟成績管理系統規格書.md` v2.0（2026-08-24）；BUILD = `BUILD_SPEC.md` v2.0；DESIGN = `DESIGN_SPEC.md` v1.3；PROGRESS = `PROGRESS.md`（最後更新 2026-08-29）；DEPLOY = `DEPLOY.md`；實查 = 直接讀程式碼

---

## 1. 專案目標

【已確認】
- 給業餘棒壘球聯盟用的多租戶成績管理系統，涵蓋聯盟、賽季、球隊、名單、逐場成績、排行榜、Boxscore、媒體與戰報。（規格書 §1）
- 核心流程：建立比賽 → 出賽名單 → 補登成績 → 交叉核對 → 定稿 → Boxscore → 戰報與分享圖。（規格書 §1.1）
- 成績採「單場彙總」，不做逐球（play-by-play）紀錄。（規格書 §12）
- 電腦版 Web 提供完整功能（含成績輸入）；手機用 PWA，只能觀看，原生 App 延後。（規格書 v2.0、BUILD v2.0）
- 視覺採 DESIGN v1.3「清晨球場」淺色主題。（DESIGN）

【推論】
- 現階段定位是「給客戶試用的免費 Demo 環境」，還沒進入正式營運。（DEPLOY 開頭說明；正式環境仍在免費方案）

## 2. 目前已完成

【已確認】（PROGRESS、commit 紀錄、實查）
- 帳號與權限：super_admin、admin、power（隊長）、user 四種角色；所有資料依 `league_id` 隔離，跨聯盟存取一律回 404。
- super_admin 只能用一次性腳本建立（`python -m app.db.bootstrap_superadmin`）。
- 帳號管理：可以把聯盟裡既有的帳號升為 admin。（`9be7a99`）
- 邀請連結：admin 邀請隊長、隊長邀請自己的球員；連結 7 天後過期、可撤銷；前端有 `/my-team`、`/invite/:token`。（`c103215`）
- super_admin 可以在所有唯讀 API 加上 `?league_id=` 查看任一聯盟；目前只有 API，沒有前端 UI。（`1e2b0d4`）
- 名單：手動新增、Excel 匯入（附加或取代）、範本下載、賽程匯入、依棒球或壘球區分的守位主表。
- 成績輸入：用 `data_version` 樂觀鎖，衝突時回 409；每一格都會顯示儲存狀態；空白列預設 1–9 棒；不追蹤殘壘（LOB）。
- 定稿四項交叉核對（安打、得分、三振、保送＋觸身），不一致時可二次確認強制定稿；完賽 → 重開 → 修正 → 重新定稿的流程已完整。
- 穩定性：access token 過期時自動 refresh（`fb4c9f3`）；每個儲存步驟都更新 dataVersion（`01fa45f`）。
- Boxscore 中文化；2048×1280 戰報計分板 PNG（Playwright 產圖，有快取，資料改了會自動重產）；MVP；戰報草稿編輯與發布；照片上傳與媒體牆。
- 個人打擊與投手排行榜；球隊勝負排名，可依分組分開排（`f16b3d3`）；Excel 匯出排行榜與 Boxscore。
- A4 列印版；手機寬度在路由層擋掉成績輸入與名單管理。
- PWA：可加到主畫面、有離線橫幅、有新版本時提示更新。
- Golden Dataset：`/fixtures/golden` 下 12 個情境都已建立。
- 示範資料：`python -m app.db.seed` 會建立「示範聯盟 A／B」。
- CI（`.github/workflows/ci.yml`）：後端跑 ruff＋pytest，前端跑 lint＋build＋vitest；最近 5 次 run 全部成功（最後一次對應 `1e2b0d4`）。
- 測試數量：`backend/tests` 共 31 個檔案、約 190 個測試函式；前端約 18 個 vitest。（實查；PROGRESS 寫 163 個，是 08-29 的舊數字）
- Supabase 所有 public 資料表都啟用了 RLS，擋掉 PostgREST 直接讀寫。（`dc063eb`、`82056fa`）
- 正式環境：後端 `statscenter-api.onrender.com`、前端 `statscenter-kappa.vercel.app`。2026-10-26 實測：後端 `/api/v1/health` 回 200、前端回 200。

## 3. 進行中

【已確認】
- 沒有開著的 issue 或 PR，也沒有未合併的分支。repo 裡找不到明確「做到一半」的項目。
- PROGRESS 列為「正式環境待驗證」的一項：Render 原生 Python 環境產出的戰報圖，中文字型能不能正常顯示。（PROGRESS；DEPLOY FAQ）

【推論】
- 9/5 之後沒有任何 commit，專案目前看起來是暫停狀態，不是還在開發。
- super_admin 跨聯盟查看是「後端完成、前端沒做」，commit 訊息自己寫了 follow-up。（`1e2b0d4`）
- 正式 DB 上 migration `0010`–`0012` 有沒有跑過，目前不知道：PROGRESS 記錄的 head 還停在 `0009`，而且 migration 需要手動執行。commit `82056fa` 提到這張表只存在 Supabase，所以 `0010`／`0011` 很可能是針對正式 DB 寫的；`0012`（邀請功能）如果沒跑，正式環境的邀請功能會壞掉。

## 4. 尚未做／與規格的落差

【已確認】（實查，對照規格書與 BUILD）
- 一個帳號跨多個聯盟、登入後切換聯盟：還沒做。`users` 表只有單一 `league_id`，再加上 CHECK 約束。（`app/models/tenancy.py`；PROGRESS 已列為已知差異）
- `players → league_players → season_rosters` 三層身份：還沒做。`season_rosters` 是球員第一次出賽時才建立的快照。（PROGRESS）
- 球員轉隊沒有 API（沒有 `PATCH /players/{id}`），目前只能直接改資料庫。（PROGRESS）
- 認證功能不完整：`auth.py` 只有 login、refresh、me 三個端點。沒有登出、忘記／重設密碼、啟用信；refresh 不會換發新的 refresh token（沒有 rotation）；也沒看到登入限速。（實查）
- refresh token 存在 localStorage（`frontend/src/api/client.ts`），違反 BUILD Phase 8 DoD 的「refresh token not persisted in localStorage」。
- 稽核紀錄（AuditLog）只有 `games.py` 會寫；名單、帳號、媒體下架、戰報發布都沒有留稽核。（實查；規格書 §8 有要求）
- 沒有結構化日誌、correlation id、錯誤追蹤。（實查；BUILD §8）
- repo 裡沒有備份、還原演練、效能測試（1 萬筆資料 P95 < 2 秒）、iOS／Android 實機安裝驗證、UAT 簽核的紀錄。（BUILD Phase 6／8／9 DoD）
- 程式裡的 `TODO(confirm)`：
  - `storage.py`：Supabase 上傳沒有用真實專案測過，S3 後端也沒實作
  - `position_seed.py`：壘球守位的變體
  - `materialized_views.py`：排行榜物化視圖在請求當下刷新
  - `player_stats.py`：聯盟改過每場局數時，生涯 ERA 的定義
- 文件過時：根目錄沒有 README（舊版放在 `archieve/README.md`）；DESIGN §10「目前進度」還寫排行榜、球員頁沒完成；PROGRESS 的測試數字和 migration head 都是舊的。

## 5. 架構與技術

【已確認】
- 後端：Python 3.11、FastAPI、SQLAlchemy、Alembic（12 支 migration，head 是 `20260905_0012_invitations`）、PostgreSQL（Supabase）、排行榜用物化視圖、戰報用 Playwright Chromium 產圖。
- API 模組：auth、admin_leagues、teams、players、positions、seasons、roster_import、schedule_import、games、leaderboards、standings、exports、reports、media、invitations、health。
- 前端：React 18、Vite、TypeScript、TanStack Query、react-router、Tailwind v4、shadcn/radix、自寫的 Service Worker（PWA）。
- 部署：Render 免費方案（`render.yaml`）、Vercel（`vercel.json`，SPA rewrite）、Supabase 免費方案（DB＋Storage）；本機開發用 `docker/docker-compose.yml`；`backend/Dockerfile` 內建 `fonts-noto-cjk`。
- 推到 main 會自動部署前後端，但 migration 要手動到 Render Shell 跑 `alembic upgrade head`。（PROGRESS、DEPLOY）
- `.claude/launch.json` 存在；最近的 commit 都標有 Co-Authored-By Claude，代表主要是用 Claude Code 開發。

【推論】
- 架構已經足夠支撐「單一聯盟的 Demo」。要正式營運，主要的缺口在認證安全、維運（日誌、備份）和免費方案的限制，不在功能本身。

## 6. 已知問題與風險

| # | 問題 | 依據 | 風險 |
|---|---|---|---|
| R1 | 正式 DB 的 migration 可能落後（`0012` 邀請功能沒跑的話，邀請會壞） | 推論（PROGRESS head=0009、手動 migration、曾經落後 5 版） | 高 |
| R2 | refresh token 存在 localStorage、沒有 rotation、沒有登出，14 天內無法撤銷 | 已確認（實查） | 高 |
| R3 | 沒有登入限速、沒有忘記密碼 | 已確認（實查） | 中高 |
| R4 | Supabase 閒置會自動暫停（曾經造成全站 500）；Render 冷啟動要 30–50 秒 | 已確認（PROGRESS、DEPLOY） | 高（停了 7 週，很可能又被暫停過；今天 health 是 200） |
| R5 | 沒有備份與還原演練紀錄 | 已確認（repo 無紀錄） | 高 |
| R6 | 戰報圖在 Render 原生環境可能變豆腐字 | 已確認（待驗證） | 中 |
| R7 | 稽核紀錄覆蓋不足；沒有錯誤追蹤 | 已確認 | 中 |
| R8 | `roster_change_requests` 表只存在 Supabase、不在 repo schema 裡（舊流程的殘留） | 已確認（`82056fa`） | 中 |
| R9 | 本機有未入版控的檔案：兩個 `dawn-field.png`、`files/`、`範例圖/`（內容未檢視）。如果是建置需要的檔案，clone 下來可能無法重現 | 已確認存在；影響是推論 | 中 |
| R10 | 規格和實作有落差（跨聯盟帳號、三層身份），文件沒有同步 | 已確認 | 中 |
| R11 | 物化視圖在請求時刷新，資料量大了會變慢 | 推論（`TODO(confirm)`） | 低 |
| R12 | git 作者是自動偵測的 placeholder | 已確認（PROGRESS） | 低 |

## 7. 下一步建議與優先順序【推論／建議】

P0（重新啟動時先做，大約半天）
1. 到 Supabase 確認專案還活著，並在 Render Shell 檢查 `alembic current`，必要時補跑 `upgrade head`。（R1、R4）
2. 用正式環境跑一次完整流程：登入、建比賽、輸入成績、定稿、Boxscore、戰報 PNG、邀請連結，順便確認中文字型。（R6）
3. 決定未入版控檔案的去留，並更新 PROGRESS、README、DESIGN §10。（R9、文件）

P1（給客戶正式使用前）
4. 認證強化：refresh token 改成 httpOnly cookie 或做 rotation、加上登出、登入限速、忘記密碼。（R2、R3）
5. 備份與還原演練；如果要正式營運，Supabase 升 Pro（大約 US$25／月）、Render 升 Starter（大約 US$7／月）。（R4、R5）
6. 補齊稽核紀錄，加上錯誤追蹤（例如 Sentry）。（R7）
7. 決定怎麼處理 `roster_change_requests`：刪除，或納入 schema 管理。（R8）

P2（依需求排）
8. 跨聯盟帳號＋切換聯盟、三層球員身份、轉隊 API，或乾脆修改規格書接受現況。（R10）
9. super_admin 跨聯盟查看的前端 UI。
10. iOS／Android 實機安裝驗證、效能測試、UAT 簽核（BUILD Phase 6／8／9）。

分工建議（依 Kris 的偏好）：P0 的查核由我在 box 上做；P1、P2 的程式修改由 Claude（Claude Code）寫，Gemini 做 QA。

## 8. 需要 Kris 決定的問題

1. 專案現在的目標是什麼：繼續給客戶 Demo、準備正式上線，還是暫停？（決定 P1 要不要做）
2. 正式環境是否升級付費方案（Supabase Pro＋Render Starter，大約 US$32／月）？
3. 「一個帳號跨多個聯盟」要補做，還是修改規格書接受「一個帳號只屬一個聯盟」？
4. 球員轉隊要不要做正式的 API（目前只能直接改資料庫）？同一賽季要不要開放雙重註冊？
5. 影片要不要自架（目前只接受 YouTube 或外部連結）？
6. 要不要提供免登入的公開排行榜或戰報頁？
7. 要不要把示範資料放進正式環境？
8. `files/`、`範例圖/`、兩個 `dawn-field.png` 要加入版控、移走，還是刪掉？
9. Supabase 上的 `roster_change_requests` 舊表要刪除嗎？
10. 認證強化（refresh token 改 cookie、忘記密碼要寄信）是否現在做？忘記密碼需要寄信服務。
11. super_admin 需要前端的跨聯盟查看畫面嗎？
12. git 作者要不要改成正式的名字和 Email？

## 9. 規格變更紀錄

### 9.1 前端全站改用 Astryx（Meta 風格）— Kris 2026-12-07 決定
- **Kris 原話**：「網站吃 astryx的repo，做成meta風格」；排程選擇：「全站換Astryx，先寫進規格」。
- **內容**：整個 Web 前端（含所有既有頁面、手機 PWA 檢視）改用 Meta 開源設計系統 Astryx（https://github.com/meta/astryx，MIT 授權，目前 Beta），視覺改走 Meta 風格。
- **取代**：DESIGN_SPEC v1.3「清晨球場」主題不再沿用。IMPECCABLE_AUDIT 2026-10-27 的對比問題改成在換皮後重新掃描，不另外修。
- **技術前提**：
  1. Astryx 需要 React 19 以上，所以先把前端從 React 18 升到 19，並確認 TanStack Query、react-router、vite 等相依套件都相容。
  2. shadcn/radix 元件逐步換成 Astryx 元件；Tailwind v4 是否保留，由 Root 評估後提出。
  3. Astryx 的版本要鎖在固定版號，不用 `^`／`~`。因為還在 Beta，升版要另外審查。
  4. 後端、API、資料庫、Supabase 都不變。
- **驗收條件（草案，待 Kris 確認）**：
  1. 所有既有路由的功能和換皮前一致；既有前端測試、CI 全綠。
  2. 成績輸入、定稿、Boxscore、排行榜流程可以在桌機完整走完；手機 PWA 可正常檢視。
  3. 換皮後重跑 Impeccable 掃描，沒有 error，文字對比符合 WCAG AA。
  4. 附換皮前後截圖對照。
- **排序**：Kris 只先要求寫進規格，還沒下令開工，也還沒交給 Root。跟 §7 的 P0 資料／成績修正誰先做，還要再確認。
- **風險**：Beta 版 API 可能變動；全站換皮的工作量大；React 19 升級可能牽動其他套件。

### 9.2 Kris 2026-12-07 對 HANDOFF §5 的決定

- **時間**：2026-12-07 22:47（台北時間）
- **來源**：Kris 逐題回覆 HANDOFF.md §5 A（即本文件 §8 的 12 題），並另加第 13 項新功能 Ghost Player。
- **題號對照**：Kris 第 1–12 題與 HANDOFF §5 A-1～A-12、本文件 §8 第 1–12 題原文一致，題號無落差。Kris 第 13 題（Ghost Player）是新需求，**不是** HANDOFF §5 B-13（B-13 仍是「24 條建議修改要採納哪些？」，尚未回答）。
- **尚未回答的 HANDOFF §5 題**：B-13、B-14（`invitations` 補 RLS，唯一資安 blocker）、C-15～C-17（Impeccable）、D-18～D-20（REVIEW.md 是否進版控、Oracle 備份、後端是否搬到 Oracle）。§6 建議一併定出的「v1 範圍與驗收」也尚未指定。
- **高風險核准說明**：下列標了「§7 高風險」的項目，本次答覆視為 Kris 已核准「要做這件事」的方向。交給 Root 開工時仍須寫清楚：範圍、備份／確認步驟、寄信服務選型（若涉及金鑰須再請 Kris 決定服務），以及 How to revert。在那之前，本節只寫進規格，尚未交給 Root。

#### 逐題決定

**A-1／§8-1 專案目標**
- **Kris 原話**：「Demo」
- **白話決定**：專案目標是繼續給客戶 Demo，不是準備正式上線，也不是暫停。原題註明這題決定 P1 要不要做，因此本文件 §7 的 P1 整包（認證強化、付費升級、備份演練、Sentry、舊表處理）預設先不做。但 A-9、A-10 本次另有個別指示，以那兩題為準，不因「P1 先不做」而取消。
- **對規格的影響**：確認現階段定位是免費 Demo 環境（與 §1【推論】一致，現改為已決定）。正式營運相關的付費升級、備份演練、Sentry 暫不納入近期範圍。v1 核心功能與試用者、驗收標準仍未指定。
- **需要 Root 實作**：否（方向決定，本身不改程式）。
- **風險等級**：低（決策本身）；連帶影響見下方「需注意」。

**A-2／§8-2 正式環境是否升級付費方案**
- **Kris 原話**：「No」
- **白話決定**：不升級。繼續使用 Supabase 免費方案與 Render 免費方案。
- **對規格的影響**：維持免費方案限制（閒置暫停、Render 冷啟動、Render 免費方案無 Shell／擋 SMTP）。DEPLOY 估算的約 US$32／月不採納。
- **需要 Root 實作**：否。
- **風險等級**：低（不變更）；連帶影響見「需注意」。不屬 §7 高風險動作。

**A-3／§8-3 一個帳號跨多個聯盟**
- **Kris 原話**：「一個帳號可以跨多聯盟」
- **白話決定**：要補做跨聯盟帳號，不是改規格接受「一個帳號只屬一個聯盟」。
- **對規格的影響**：修正既有「一帳號一聯盟」的現況（資料仍須依 `league_id` 隔離）。規格改為：同一帳號可屬於多個聯盟，並需補切換／選擇聯盟的流程。跨聯盟存取仍須隔離，不可越權寫入。
- **需要 Root 實作**：是（後端帳號－聯盟關係、API、前端切換聯盟）。
- **風險等級**：高（§7：DB schema／migration；可能牽動 production 資料與權限模型）。

**A-4／§8-4 轉隊 API 與雙重註冊**
- **Kris 原話**：「要API，可註冊在不同聯盟」
- **白話決定**：球員轉隊要做正式 API，不再只靠直接改資料庫。球員可以註冊在不同聯盟（跨聯盟雙重註冊可以）。
- **對規格的影響**：補「轉隊 API」為正式流程。跨聯盟可同時擁有球員身份。同一賽季、**同一聯盟內**是否可同時掛兩隊，Kris 未明示，先視為未開放，待確認後再寫死。
- **需要 Root 實作**：是。
- **風險等級**：高（§7：DB schema／migration、production 資料；轉隊會改名單與成績歸屬）。

**A-5／§8-5 影片是否自架**
- **Kris 原話**：「不要」
- **白話決定**：不自架影片，維持只接受 YouTube 或外部連結。
- **對規格的影響**：維持原規格（v1 不自架）。無變更。
- **需要 Root 實作**：否。
- **風險等級**：低。

**A-6／§8-6 免登入公開排行榜或戰報頁**
- **Kris 原話**：「好」
- **白話決定**：要提供免登入即可看的公開排行榜或戰報頁。
- **對規格的影響**：原規格預設不公開，現改為提供公開頁。Kris 已同意部分球員資料會對外可見，但公開欄位（姓名、照片、成績項目、聯盟／球隊名稱等）尚未定義，寫給 Root 前要補上。
- **需要 Root 實作**：是（公開路由、權限、快取與前端頁）。
- **風險等級**：中（涉及用戶資料公開；若調整未登入可讀的 API，接近 §7 的 auth，交給 Root 時要寫明公開範圍）。本次同意的是「要做公開頁」，不自動等於已核准開放全部欄位。

**A-7／§8-7 示範資料放進正式環境**
- **Kris 原話**：「好」
- **白話決定**：可以把示範資料放到正式環境。
- **對規格的影響**：既有 `seed.py` 註明只能用在 local/dev、不能用在正式環境，不可直接拿去跑正式 DB。需另訂「正式環境可重複、可識別、不覆蓋真實客戶資料」的示範資料作法後，再交 Root。
- **需要 Root 實作**：是（但不能直接把現有 `seed.py` 對正式環境執行）。
- **風險等級**：高（§7：production 資料）。執行前要確認不會覆蓋或混入真實聯盟資料。

**A-8／§8-8 未入版控檔案去留**
- **Kris 原話**：「刪掉」
- **白話決定**：`files/`、`範例圖/`、兩個 `dawn-field.png` 刪掉，不加入版控、也不移走保留。
- **對規格的影響**：關閉 R9 的去留問題。刪前須確認這些檔不是建置或設計規格所需（本文件先前註明內容未檢視，Mac 上實際內容也未確認），並先備份或列出清單。
- **需要 Root 實作**：是（刪檔；若只存在 Kris 本機、未進 GitHub，操作範圍要先盤點）。
- **風險等級**：高（§7：刪除等破壞性操作，不可逆）。執行前要備份／確認。

**A-9／§8-9 刪除 roster_change_requests 舊表**
- **Kris 原話**：「刪」
- **白話決定**：刪除 Supabase 上的 `roster_change_requests` 舊表。這是對 A-1「P1 先不做」的例外，以本項指示為準。
- **對規格的影響**：關閉 R8。repo 裡沒有程式引用；刪的是正式環境資料表。
- **需要 Root 實作**：是（須走 migration 或經核准的正式 DB 操作）。
- **風險等級**：高（§7：DB schema／migration、production 資料、破壞性刪除，不可逆）。執行前要備份，並先確認正式資料沒有仍需保留的列。本次答覆視為方向核准，交給 Root 時要寫明備份與確認步驟。

**A-10／§8-10 認證強化**
- **Kris 原話**：「做掉」
- **白話決定**：現在就要做認證強化：refresh token 改 cookie、補忘記密碼（要寄信）。這是對 A-1「P1 先不做」的例外，以本項指示為準。HANDOFF 建議可拆成多件事；Render 免費方案擋 SMTP，寄信只能用 HTTP API 類的服務。
- **對規格的影響**：要補 refresh token 改為 httpOnly cookie（或等同安全存放，不再放 localStorage）、以及忘記密碼流程。寄信服務尚未選型。
- **需要 Root 實作**：是（但寄信服務由 Kris 決定後才能接）。
- **風險等級**：高（§7：auth／登入；寄信服務可能涉及 secrets／金鑰，服務選型須 Kris 決定，不能在未選定服務時自行申請或寫入金鑰）。

**A-11／§8-11 super_admin 跨聯盟查看畫面**
- **Kris 原話**：「要」
- **白話決定**：super_admin 需要前端的跨聯盟查看畫面。
- **對規格的影響**：目前 super_admin 只能在唯讀 API 加 `?league_id=`，沒有前端 UI；HANDOFF 註明後端也還有 6 支 GET 沒支援。規格改為要做前端畫面，並應一併補齊後端缺口。
- **需要 Root 實作**：是（前端 UI；後端缺的 GET 也要補）。
- **風險等級**：中（權限畫面，不自動列為 §7 高風險；跨聯盟查看仍須維持唯讀，不可變成跨聯盟寫入）。

**A-12／§8-12 git 作者**
- **Kris 原話**：「先不用」
- **白話決定**：現在不改 git 作者的名字和 Email，也不改寫歷史。
- **對規格的影響**：R12 暫不處理。
- **需要 Root 實作**：否。
- **風險等級**：低。

**第 13 項（新功能，非 HANDOFF B-13）Ghost Player**：見 §9.3。方向已核准要做，細節待確認。涉及成績規則與很可能的 schema 變更，屬 §7 高風險（DB schema／migration）。

#### 需注意（項目之間的影響）

1. **Demo＋不付費**：正式環境維持免費方案，Supabase 閒置仍會暫停。先前保活曾不足以維持 ACTIVE（2026-11-03、11-23 都查到暫停）；11-23 起改為每天打心跳 RPC，但官方暫停門檻仍不明、一天一次可能偏緊。Demo 前必須確認 DB 可用，不能假設保活一定成功。
2. **公開排行榜／戰報**：Kris 已同意做免登入公開頁，等於同意部分球員資料會公開，但公開欄位尚未定義，不能直接把登入後才看得到的全部欄位對外開放。
3. **忘記密碼寄信**：需要寄信服務。Render 免費方案擋 SMTP，須選 HTTP API 類服務。選型與金鑰屬 secrets，須 Kris 決定用哪一家，不能由 Bot 自行開通或把金鑰寫進檔案。
4. **刪表與刪檔不可逆**：A-8 刪本機／未版控檔、A-9 刪正式環境舊表，執行前都要備份並確認內容。A-7 示範資料進正式環境也不可直接跑現有 `seed.py`。
5. **跨聯盟相關（A-3、A-4、A-11）應一併規劃**：帳號跨聯盟、球員跨聯盟註冊、super_admin 跨聯盟查看，都會動到隔離模型，適合同一批需求交給 Root，避免權限各做各的。
6. **與既有 P0 的排序尚未決定**：儲存時刪成績、強制定稿、成績正確性、SW 強制重載，以及 §9.1 Astryx 換皮，和本次新需求誰先做，仍待指定。B-14 `invitations` RLS 仍未核准。

### 9.3 新功能：Ghost Player（Kris 2026-12-07 定案）

- **提出時間**：2026-12-07 22:47（台北時間），與 §9.2 同批提出。
- **定案時間**：2026-12-07 22:53（台北時間），Kris 回覆原開放問題。
- **Kris 原話（功能提出）**：「增加Ghost Play選項，有時比賽人數不夠會找人來湊，這些人成績不計，記錄時登錄為Ghost Player」（原文寫 Ghost Play，以下統一稱 Ghost Player）。
- **已知需求**：
  1. 成績登錄要有 Ghost Player 選項。
  2. 用途：比賽人數不夠時，找人來湊人數。
  3. 這些人的個人成績不計（團隊得分與勝負仍算，見下方規則 1）。
  4. 記錄時登錄為 Ghost Player，不是當成一般正式球員。
- **需要 Root 實作**：是。規則已定案，可整理成需求交給 Root；開工仍須 Kris 指定時程，且尚未交給 Root。需要 DB 欄位或型別區分 Ghost，屬 §7 高風險（DB schema／migration）；功能方向與本節規則已獲 Kris 核准，交給 Root 時仍須寫明 migration 範圍、備份與 How to revert。
- **風險等級**：高（成績規則＋schema 變更）。

#### 已定規則（2026-12-07 22:53）

1. Ghost 打出的分數算進球隊得分和勝負，只是個人成績不計。
2. Ghost 出現在 Boxscore 和戰報（含公開戰報頁與戰報圖），標成 Ghost #n，不記真名。
3. 排除於所有個人排行榜，以及規定打席和投球局數計算。
4. 登錄只記 Ghost #n，不留真實姓名。
5. 對手面對 Ghost 的投打成績算進該對手個人成績。
6. 每場每隊 Ghost 人數不限制。
7. Ghost 可以當投手。
8. 記錄員就可以登錄 Ghost；跨場不視為同一人。

#### 驗收條件（草案）

1. 成績登錄可把出賽者登錄為 Ghost Player；介面上只顯示／儲存「Ghost #n」，系統不蒐集、不儲存真實姓名。
2. 記錄員（不必是隊長或 admin）即可登錄 Ghost；每場每隊人數沒有上限。
3. Ghost 造成的得分計入該隊得分、比賽總分與勝負；定稿後的比數與勝敗，和把這些分數算進球隊時一致。
4. Ghost 的個人打擊、投球等成績不計入任何個人排行榜，也不列入規定打席、投球局數等資格計算；正式球員的排行與資格數字，不因場上有 Ghost 而被 Ghost 本人的成績拉開或灌水。
5. 對手面對 Ghost 的投打成績（例如投手對 Ghost 的三振，或打者從 Ghost 投手打出的安打）計入該對手的個人成績與排行。
6. Boxscore、登入後戰報、免登入公開戰報頁、戰報圖都要列出 Ghost，標示為「Ghost #n」，不得出現真實姓名。
7. Ghost 可擔任投手，並依規則 3、5 計算（Ghost 本人投球成績不進個人排行與資格，打者面對他的成績仍算）。
8. 同一標示（例如兩場都出現 Ghost #1）跨場不視為同一人；各場獨立，不累積生涯成績。
9. 既有非 Ghost 流程（登錄、定稿、Boxscore、排行榜）行為不變；相關測試／CI 通過。
10. 附含 Ghost 的範例場次證明：比分與勝負、Boxscore／戰報標示、排行榜排除、對手成績有計入。

#### 給 Root 的實作提示（非決定）

- 需要以 DB 欄位或型別區分 Ghost 與正式球員（例如出賽名單／成績列的標記）。這屬於 migration，是 §7 高風險，但 Kris 已核准本功能與上述規則；交給 Root 時仍須寫明 schema 變更範圍、備份與還原方式。
- 「Ghost #n」的 n 如何編號（建議每場每隊從 1 起算）由 Root 在實作時選定合理預設，須保證同一場同一隊不重複，且畫面與戰報一致。
- **已定（Kris 2026-12-07 23:01）**：投手的勝、敗、救援若依一般規則會記給 Ghost，一律不記給任何人（不記給該 Ghost，也不改記給其他投手）。
