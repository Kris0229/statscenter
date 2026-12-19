# 野球人生 M1｜實作設計決定

sc-planner 維護。產品規則以 [規格 v1.2](../BASEBALL_LIFE_SPEC_v1.2.md) 為準，任務與驗收以 [任務表](BASEBALL_LIFE_TASKS.md) 為準。這份只記錄規格沒有寫死、需要統一的工程決定。標「待 Kris 確認」的是我先採的保守預設。

## 1. 共同規則

### 1.1 程式位置

| 位置 | 內容 | 建立任務 |
|---|---|---|
| `backend/app/life/__init__.py` | 空檔（最多一行 docstring，不可 import 任何子模組） | BL08 |
| `backend/app/life/capabilities.py` | 能力開關三態與試辦預設值 | BL08 |
| `backend/app/life/aggregation.py` | 正式賽事聚合（唯讀） | BL08 |
| `backend/app/life/models.py` | 野球人生全部資料表的 ORM | BL05 起 |
| `backend/app/life/schemas.py` | API 的 Pydantic schema | BL05 起 |
| `backend/app/life/access.py` | 開關與本人身分判定 | BL05 |
| `backend/app/life/api.py` | `/api/v1/life` 路由 | BL05 起 |
| `backend/tests/test_life_*.py`、`backend/tests/life_helpers.py` | 測試與測試輔助 | 各任務 |
| `frontend/src/life/` | 前端頁面、元件、API 呼叫 | BL07 起 |

- 野球人生的程式不得被核心模組 import。核心（`app/api`、`app/services`、`app/models` 既有檔案）只允許兩處接點：`app/models/__init__.py` 註冊 model、`app/main.py` 掛上路由。
- 核心的完賽、重開、作廢流程不得呼叫野球人生的程式（BL10 用獨立掃描，不在定稿交易裡做事）。

### 1.2 Migration

- 只寫成程式檔並在本機測試。正式資料庫的任何操作、seed、刪表都不在範圍內，由 Kris 決定。
- 目前 head 是 `20261208_0017`。野球人生的 migration 依序接在後面，一次只有一個任務可以新增 migration：BL05 → BL10 → BL13 → BL14。
- 每支都要有可用的 downgrade，檔頭寫 How to revert。只新增 `life_` 開頭的表，不改任何既有表的欄位或約束。
- 新表比照 `20260903_0010` 啟用 RLS。
- 狀態欄用 `TEXT` 加 `CHECK`，不建立 PostgreSQL enum 型別。
- 每張表都有 `league_id`，並有外鍵到 `leagues.id`。

### 1.3 測試與隔離

- 後端測試會清空 `DATABASE_URL` 指向的資料庫。一律用腳本自己新建、名稱唯一的本機暫存庫，只清自己成功建立的；`STORAGE_BACKEND=local`；在沒有 `.env` 的暫存目錄執行。不可對任何既有資料庫跑測試。
- `backend/tests/conftest.py` 在 T31 暫存區，不修改。需要的輔助函式放 `backend/tests/life_helpers.py`。
- 測試資料只用合成球員。

### 1.4 開關（全域、試辦名單、聯盟）

1. **全域**：設定 `LIFE_ENABLED`，預設 `false`。關閉時 `/api/v1/life` 底下所有路由回 404，就像不存在。
   - 判定順序（2026-12-19 補充）：先驗證登入（未登入 401），再擋 super_admin（403），最後才看全域開關（404）。原因：既有的 `test_super_admin_readonly.py` 會動態列出所有寫入路由，要求 super_admin 一律得到 403；這個測試不可為野球人生開例外。
2. **試辦名單**（2026-12-19 新增，來自「BL05 — 審查 1」的獨立判斷 b）：設定 `LIFE_PILOT_LEAGUE_IDS`，逗號分隔的聯盟 id，預設空白＝沒有任何聯盟獲准。只有 Kris 能改（環境變數）。
   - 不在名單內的聯盟：`GET /life/me` 與在聯盟開關關閉時相同，回 `{"enabled": false}`；聯盟 admin 的 `PUT /life/admin/settings` 若要把 `enabled` 設為 `true` 回 403（`forbidden`，訊息說明聯盟尚未獲准試辦），其他欄位照常可改；`GET /life/admin/settings` 多回一個 `pilot_allowed` 布林。
   - 原因：全域開關一旦為了某個試辦聯盟打開，其他聯盟的 admin 不應該能自行開啟。
   - **待 Kris 確認**：之後是否改成由 super_admin 在後台核准（需要動核心的 admin 路由，M1 先不做）。
3. **聯盟**：`life_league_settings.enabled`，預設 `false`，沒有設定列等同關閉。

三層都通過才算開啟。不論哪一層關閉，核心功能完全不受影響。

緊急停用時把 `LIFE_ENABLED` 設回 `false` 即可，資料保留；**不要**用 migration downgrade 來停用，那會刪掉所有 `life_` 表的資料。

## 2. BL05：life 模組、開關、本人授權、角色與規則表、`GET /life/me`

### 2.1 資料表（migration `20261219_0018_life_core`）

**`life_league_settings`**：一個聯盟一列。

| 欄位 | 型別 | 說明 |
|---|---|---|
| `league_id` | BIGINT PK，FK | |
| `enabled` | BOOLEAN NOT NULL DEFAULT false | 聯盟開關 |
| `timezone` | TEXT NOT NULL DEFAULT 'Asia/Taipei' | §14 時間基準 |
| `capabilities` | JSONB NOT NULL DEFAULT '{}' | 只存與預設值不同的能力開關；鍵與值必須是 `capabilities.py` 認得的 |
| `updated_at`、`updated_by` | | |

**`life_rulesets`**：規則與能力快照，只增不改。

| 欄位 | 說明 |
|---|---|
| `id`、`league_id` | |
| `code` | 例如 `R1` |
| `version` | 同聯盟同 code 遞增；唯一鍵 `(league_id, code, version)` |
| `params` JSONB | §15 的數值參數 |
| `capabilities` JSONB | 當時生效的完整能力開關（合併預設值後） |
| `effective_at`、`created_at`、`created_by` | |

BL05 只建表與 ORM，並提供「取得聯盟目前生效規則集，沒有就建立第 1 版」的函式；參數內容由 BL09 填。

**`life_characters`**：依規格 §7 與 §16.2。

| 欄位 | 說明 |
|---|---|
| `id`、`league_id`、`season_id`、`player_id` | 唯一鍵 `(league_id, season_id, player_id)` |
| `status` | `draft`、`active`、`archived` |
| `version` INT NOT NULL DEFAULT 1 | 樂觀鎖 |
| `origin_code`、`lineage_code` | 草稿階段可為 NULL |
| `roll_log` JSONB NOT NULL DEFAULT '{}' | 骰子與配點紀錄（BL06 使用） |
| `initial_attributes` JSONB | 確認後才有值 |
| `activated_at` | 確認時間（UTC） |
| `hidden`、`paused` BOOLEAN NOT NULL DEFAULT false | |
| `created_at`、`updated_at` | |

`season_id` 與 `player_id` 必須屬於同一個 `league_id`，在寫入時由程式檢查。

**`life_audit`**：操作者、時間、對象、動作、版本差異、原因。BL05 在聯盟開關變更時寫入。

BL05 不建立 `life_attributes`、`life_events`、`life_game_results`、`life_jobs` 等衍生與工作表，那些屬於 BL10 之後。

### 2.2 本人身分

- 「本人」的唯一來源：登入者的 `Principal.id` 加 `Principal.league_id`，對應到 `players` 中 `league_id` 與 `user_id` 都相符的那一列（既有唯一索引保證最多一列）。
- 任何野球人生的路由都**不接受**用戶端傳入的 `player_id` 或 `user_id` 來指定對象。
- 帶 `{character_id}` 的路由：角色不存在、屬於別人、屬於別的聯盟，一律回相同的 404。
- super_admin 沒有聯盟範圍，所有 `/life` 路由回 403。
- 聯盟管理員沒有任何讀取他人角色的路由。管理員自己若有綁定球員，以球員身分看自己的。
- 撤銷綁定（`players.user_id` 被清掉或換人）後，原帳號立即看不到該球員的角色資料；資料保留不刪，重新綁定同一球員時仍是同一個角色。

### 2.3 `GET /api/v1/life/me?season_id=`

- `season_id` 省略時用聯盟的目前賽季；指定的賽季不屬於目前聯盟回 404。
- 回應一律帶 `Cache-Control: private, no-store`。

| 情況 | 回應 |
|---|---|
| 未登入 | 401 |
| super_admin | 403（即使全域開關關閉） |
| 全域開關關閉（已登入、非 super_admin） | 404 |
| 聯盟開關關閉 | 200，`{"enabled": false}`，不帶其他欄位 |
| 開啟、未綁定球員 | 200，`enabled: true`、`binding.state: "unbound"`、`binding.message` 為規格 §13.1 的引導文字；不帶角色 |
| 開啟、已綁定、尚未創角 | 200，`binding.state: "bound"`、`player`（id、姓名、球隊名）、`season`、`character: null`、`capabilities` |
| 開啟、已綁定、有角色 | 同上，`character` 帶 id、status、version、origin_code、lineage_code、initial_attributes、activated_at、hidden、paused |

`latest_card` 固定回 `null`、`unread_count` 固定回 `0`，欄位先保留，BL11 接上。

### 2.4 聯盟開關的管理端點

- `GET /api/v1/life/admin/settings`、`PUT /api/v1/life/admin/settings`：只有該聯盟的 `admin` 可用，範圍取自 token 的聯盟。
- `PUT` 可改 `enabled`、`timezone`、`capabilities`；不認得的能力鍵或值回 422。每次變更寫一筆 `life_audit`。
- 回應不含任何球員或角色資料。
- 聯盟 admin 能否把 `enabled` 設為 `true`，另受 §1.4 的試辦名單限制。
- 首次寫入設定列、建立規則集版本都必須能承受並發：兩個請求同時進來不可回 500，結果要一致。
- 所有 `/api/v1/life` 的回應（含 401、403、404、422 錯誤）都帶 `Cache-Control: private, no-store`。

### 2.5 BL05 不做的事

創角、擲骰、配點、確認（BL06）；前端（BL07）；任何成長計算與工作排程；管理頁（BL15）。

## 4. BL09：R1 計算引擎

### 4.1 範圍與位置

- 新檔 `backend/app/life/engine.py`（計算）與 `backend/app/life/r1_params.py`（R1 的數值參數與版本）。
- 純函式：輸入是角色快照、依序排好的每場聚合結果（BL08 的輸出）、參數、能力開關；輸出是逐場的成長明細與屬性前後值。**不讀寫資料庫**，不 import `models.py`、`api.py`。寫入由 BL10 負責。
- 全部用 `Decimal` 計算。事件明細不先捨入；每場每項屬性套上限後以十進位四捨五入（ROUND_HALF_UP）到小數第二位。
- 同樣的輸入必須得到逐位元相同的輸出（不可依賴 dict 順序、現在時間、亂數）。

### 4.2 規則落地（規格 §3.5、§15.1 沒寫死的部分）

| 項目 | 決定 |
|---|---|
| 哪些場次計入能力成長 | 只計「確認創角之後開賽」的場次。`reliable_start_time` 不是 complete 時，只比日期：比賽日（聯盟時區）晚於創角日才計，同日不計（§14 時間基準）。不計成長的場次仍輸出一筆「不計成長」的明細，供卡片顯示。 |
| 出賽狀態 | 已出賽才有任何成長。未知：不成長、不算缺賽、並中斷缺賽連續計數。沒有紀錄等同未知。 |
| 能力開關 | 事件對應的開關不是 complete 就跳過該事件，不視為失敗。某屬性的專項事件在該場全部不可觀測時，該場不進入該屬性的一致性觀察窗。 |
| 一致性的觀測機會（2026-12-19 修訂，來自「BL09 — 審查 1」需決定 #1） | 規格 §15.1 寫的是「本場無該項觀測機會」，所以除了聯盟開關，還要看**本人當場有沒有機會**：CON、POW、EYE 需要該場有打席；ARM 需要該場有投球，或守外野且外野 ARM 事件可觀測；CTL 需要該場有投球；SPD、DEF 維持以開關判定；STA 不變。沒有機會的場次不進入該屬性的觀察窗。由 BL10 一併修改引擎並補測試。 |
| 階梯 | 遞減係數與一致性門檻都以該場的賽前值選階；跨過 60 或 80 從下一場起生效。 |
| 流派 | 打擊組 POW、CON、EYE；投球組 ARM、CTL、STA。投手世家：投球組 1.3、打擊組 0.8、SPD 與 DEF 為 1。打者世家：打擊組 1.3、投球組 0.8、SPD 與 DEF 為 1。野手世家：DEF、SPD、ARM 為 1.3，其餘 0.9。素人出身：依開季凍結的賽季起訖日均分三段為 0.7、1、1.5；`season_frozen_dates` 不是 complete 時全季為 1。二刀流：全部 1，上限 85。 |
| 上限 | 二刀流 85，其餘 99。 |
| 道具倍率 | M1 固定 1。 |
| 球隊勝利 | 只有球隊結果是「勝」才給勝利成長；和局、未知都不給。 |
| 缺賽退化 | 只有「確定缺賽」才累計；連續第 3 場起每場 STA −1、其餘 −0.5，不乘任何係數；下限是 max(初始值, 本季高點 × 0.85)；回歸出賽時計數清零，不補回。`game_available_roster` 不是 complete 時永遠不會觸發。 |
| 趨勢試算 | 依 §15.1 算出候選並輸出，標示「僅試算」，不改任何屬性值。 |
| 版本 | 輸出帶規則代碼 `R1` 與參數版本；參數內容可序列化成 JSON，給 BL10 存進 `life_rulesets.params`。 |

## 6. BL06：創角 API

### 6.1 範圍

- 純邏輯放新檔 `backend/app/life/creation.py`（出身加成表、擲骰、配點檢查、初始值計算）；端點加在 `api.py`，結構加在 `schemas.py`。**不新增 migration**，草稿內容都存在 `life_characters.roll_log`。
- 流派代碼與屬性代碼沿用 `r1_params.py` 的 `LineageCode`、`AttributeCode`。出身代碼：`harbor`（海線漁港）、`mountain`（山線部落）、`city`（城市球場）、`campus`（校園球隊）、`town`（鄉鎮球場），加成照規格 §2.3。
- 骰子由伺服器用 `secrets` 產生；測試用可注入的亂數來源固定結果。

### 6.2 共同規則

- 三層開關任一層未通過：這些端點一律回 404（判定順序仍是 401 → super_admin 403 → 404）。
- 本人身分只由 token 推導。角色不存在、是別人的、是別的聯盟的，都回同樣的 404。
- 只能在聯盟的**目前賽季**建立角色。球員與所屬球隊都必須是 active（§5），否則 403。
- 所有寫入都先鎖住該角色列（`SELECT … FOR UPDATE`）。建立草稿時用交易級鎖加唯一鍵防止並發重複。
- 每次成功變更 `version` 加 1。`version` 不符回 409，並帶目前可見的草稿，讓前端重讀。
- 重送不需要另建冪等表，靠操作本身的性質：見下表。
- `GET /life/me` 的 `character` 在草稿狀態要帶一個 `draft` 物件（出身、流派、目前這組骰子、配點、剩餘重擲次數、各項預覽值、能否確認），讓重整或換裝置回到同一草稿。仍不可直接輸出 `roll_log`。

### 6.3 端點

| 端點 | 行為 |
|---|---|
| `POST /life/characters`（`origin_code`、`lineage_code`） | 沒有角色：建立草稿。已有草稿且還沒擲骰：更新出身與流派。已擲骰：內容相同回原草稿，不同回 409（已鎖定）。已是活躍角色：回 409。 |
| `POST /life/characters/{id}/rolls`（`version`、`reroll`） | `reroll=false`：沒有骰組時擲第一組；已有骰組時直接回目前狀態，不再抽。`reroll=true`：必須帶 `Idempotency-Key` 標頭；只有一組時抽第二組、清空配點、把鍵記在 `roll_log`；已有兩組時，鍵與記錄的相同就回目前狀態（重送），不同就回 409（重擲已用完）。每個角色最多兩組，任何情況不抽第三組。 |
| `PUT /life/characters/{id}/allocation`（`version`、配點清單） | 配點可以不完整（撤回再配）。每顆骰最多用一次、不可拆分。單一屬性由骰子得到的合計超過 12 回 422 並說明原因。回傳八項預覽、合計、能否確認。`version` 過期但內容與目前相同時回目前狀態。 |
| `POST /life/characters/{id}/confirm`（`version`） | 五顆都配完才可確認，否則 422。寫入 `initial_attributes`（八項 = 30 + 出身 + 骰子）、`status=active`、`activated_at`=伺服器時間。已是活躍角色時回同一個角色（重複確認）。回傳初始值、最高的兩項、生效時間、季內鎖定。 |

確認後出身、流派、初始值都不可再改。

### 6.4 補充決定（2026-12-19，sc-coder 實作時提出，sc-planner 核定）

| 情況 | 行為 |
|---|---|
| 已有草稿，之後球員離隊、被停用，或球隊被停用 | 擲骰、配點、確認都回 403 `player_inactive`。草稿保留，恢復 active 後可繼續。 |
| 草稿所屬的賽季已不是目前賽季 | 422 `season_not_current`，草稿不可再繼續。 |
| 建立時聯盟沒有目前賽季 | 422 `no_current_season`。 |
| 還沒擲第一組就重擲或配點 | 422 `not_rolled`。 |

另：`POST /life/characters` 不接受 `season_id`，一律用目前賽季；建立草稿回 201，其餘回 200；骰子序號從 1 起算；創角操作不寫 `life_audit`（歷程在 `roll_log`）。

## 7. BL10：結算工作、事件、卡片與掃描程序

### 7.1 原則

- **核心不呼叫 life。** 完賽、重開、作廢的程式不加任何一行。結算完全由獨立程序掃描正式資料來發現。life 的資料表、程序、戰報圖片任何一個壞掉，都不影響完賽（§17.1 O01）。
- **一律整季重播。** 引擎只能從該季第一場算起，所以每次都重算該角色整季，再只把有變的場次寫回。一個角色一季約 20 場，成本很低；結果必然與全季重跑相同（BL12 的驗收）。
- **以角色串行。** 重算某角色前先鎖住該角色列。
- **只寫差異。** 每場結果算一個內容雜湊；雜湊沒變的場次不動，所以重跑不會重複產生事件（重送不重算）。

### 7.2 資料表（migration `20261219_0019_life_settlement`，接在 0018 之後）

只新增 `life_` 表，不改既有表（含 0018 的四張）。都有 `league_id`、啟用 RLS、TEXT 加 CHECK、有 downgrade 與 How to revert。

| 表 | 用途與重點欄位 |
|---|---|
| `life_jobs` | 待辦工作。`league_id`、`event_type`（`game_changed`、`character_replay`、`reconcile`）、`game_id`（可空）、`character_id`（可空）、`data_version`、`source_fingerprint`、`state`（`pending`、`running`、`done`、`failed`、`needs_review`）、`attempts`、`lease_until`、`next_run_at`、`last_error_code`。唯一鍵：（聯盟、場次、版本、事件類型）。 |
| `life_game_sources` | 每場比賽上次處理到的來源狀態：`game_id`、`status`、`data_version`、`fingerprint`。掃描器用它判斷有沒有變。 |
| `life_batches` | 每次重算一個角色產生一筆：`character_id`、`job_id`、`ruleset_id`、`character_version`、`state`（`building`、`active`、`superseded`、`discarded`）。 |
| `life_character_state` | 每個角色一列的衍生結果：`active_batch_id`、目前八項屬性、本季高點。讀取端只讀這裡指到的批次。 |
| `life_game_results` | 卡片。（角色、比賽）唯一。`data_version`、`state`、`stat_snapshot`、`before_attrs`、`after_attrs`、`detail`（引擎明細）、`result_hash`、`batch_id`、`pinned`、`seen_at`。重算時原地更新，`pinned` 與 `seen_at` 保留。 |
| `life_events` | 成長事件，只增不改。`character_id`、`game_id`、`data_version`、`batch_id`、`event_seq`、`attr_code`、`source_code`、`delta`、`params_version`、`superseded_at`。舊值可追溯；有效事件是 `superseded_at` 為空的。 |

`fingerprint` 要涵蓋不會遞增 `data_version` 的變更：比賽狀態、MVP、比賽日、開賽時間。名單與綁定的變更由 `reconcile` 補。

補充（2026-12-19，來自「BL10 — 審查 1」）：
- 代碼類的 TEXT 欄位都加 CHECK（含 `life_game_sources.status`、卡片的 `skip_growth_reason`、事件的 `source_code` 若值域固定）。
- 「每個角色只有一個 active 批次」由部分唯一索引保證：`life_batches(character_id) WHERE state='active'`。
- `character_replay` 與 `reconcile` 沒有 `game_id`，另加部分唯一索引防止並發掃描重複建立待辦工作。
- 掃描程序必須能承受兩個實例同時執行（部署時新舊並存、排程重疊）：任何一輪的例外都不可讓循環結束。

### 7.3 流程

1. **掃描**：只看三層開關都通過的聯盟。把每場比賽目前的狀態與 `life_game_sources` 比，不同就建立或重設一筆 `game_changed` 工作。角色的 `version` 比上次重算時新（例如剛確認創角），建立 `character_replay`。每隔一段時間（設定值，預設 1 小時）對有活躍角色的賽季建立 `reconcile`，重播該季全部角色來補漏。
2. **領取**：用 `FOR UPDATE SKIP LOCKED` 領一筆到期的工作，設租約。租約過期的工作可被接手。
3. **執行**：找出受影響的角色（該場目前的出賽者、已有該場卡片的角色、有可靠缺賽紀錄的角色）。對每個角色：鎖角色列 → 聚合整季（BL08，照它的分批建議）→ 引擎重播 → 比對雜湊。
4. **提交前檢查**：比賽目前的狀態與指紋、角色的 `version`、該角色最新的批次，三者都必須和開始時相同。任何一項變了就整批放棄（`discarded`）並重新排程。
5. **切換**：同一個交易內把有變場次的舊事件標上 `superseded_at`、寫入新事件、更新卡片、把 `life_character_state` 指到新批次。讀取端因此只會看到完整的舊結果或完整的新結果。
6. **失敗**：暫時性錯誤依 1、5、30 分鐘重試，之後轉 `failed` 等人工處理。資料不完整標 `needs_review`，不無限重試。

非 `final` 的比賽不產生成長；已有的卡片依規格 §13.3 轉為修訂中或已取消，該場的事件標為被取代。完整的重開、作廢、改名單情境測試屬於 BL12。

### 7.4 程序

- 進入點 `python -m app.life.worker`：`--once` 跑一輪就結束；不帶參數時循環執行。**不在網頁程序裡啟動**，也不動部署設定。正式環境的執行方式：**Kris 於 2026-12-19 決定用排程執行 `--once`**（不用常駐服務）；排程本身的部署設定尚未建立，上線前另行安排。
- 記憶體：一次只處理一筆工作；聚合照 BL08 建議分批並逐批釋放。
- 全域開關關閉時，程序啟動後不做任何事。

## 8. BL07 與 BL11 的分工（2026-12-19）

BL11 依賴 BL07（前端）與 BL10（結算）。為了不讓後端空等，BL11 拆成兩段：

- **BL11a（後端，只依賴 BL10）**：讀卡片的 API。新檔 `backend/app/life/cards.py`（路由與查詢）與 `schemas_cards.py`；在 `api.py` 只加掛上子路由的一行，以及 `/me` 填入 `latest_card`、`unread_count` 的兩處。
  - `GET /life/characters/{id}/games`（`cursor`、`limit` 預設 20 最大 50、`pinned`）：依比賽實際先後倒序的卡片摘要。
  - `GET /life/characters/{id}/games/{game_id}`：個人成績、八項前後值與來源、狀態、資料版本、規則代碼。徽章與挑戰欄位先回空（BL13）。
  - `PATCH /life/characters/{id}/games/{game_id}`（`pinned`、`seen`）：只改個人偏好，不碰比賽版本、不改任何屬性、不觸發結算。重複送結果相同。
  - `PATCH /life/characters/{id}/preferences`（`hidden`、`paused`）。
  - 只讀 `life_character_state` 指到的有效結果；結算尚未完成時回狀態與建議重查秒數，不回 500。
  - 授權與 BL06 相同：本人、同聯盟；別人的、別的聯盟的、不存在的一律同樣的 404；三層開關未通過 404。
  - 數值一律用字串（`"45.51"`），不用浮點數。
- **BL11a 補充（2026-12-19，來自「BL11a — 審查 1」）**：
  - 偏好（`hidden`、`paused`）**不遞增角色的 `version`**，也不需要帶 `version`：直接設定、後送覆蓋、重送結果相同。角色的 `version` 只代表會影響結算的內容。
  - 比賽是 `final` 且比賽的資料版本比卡片新時，不論卡片存的狀態是什麼，一律視為待結算並回即時的正式成績。這類卡片不計入最新一張與未讀數。
  - 等鎖逾時回 503 加 `Retry-After`，代碼 `busy`，不可回 500。
  - 列表與 `/me` 的排序規則必須與引擎相同（`aggregation.py` 的排序鍵），開關讀角色有效批次綁定的規則集快照。
  - 每個來源事件帶實際貢獻值（取自有效的 `life_events`，合計等於該屬性的增量）。
  - 個人成績帶 `not_recorded` 清單，列出本聯盟未記錄的欄位（依規則集快照的能力開關）。
  - `not_recorded` 的對照以 `handoff/BL04_DATA_CAPABILITY.md` §4.1 的開關定義為準（2026-12-19 補，來自「BL11a — 審查 2」）：`pitching_core` 只涵蓋出局數與三振；投手的被安打、保送、觸身屬於 `pitching_bf_control`；打者的保送與觸身分開屬於 `batting_bb_separate`（未開啟時前端顯示保送加觸身的合計）。BL04 沒有任何開關涵蓋的欄位（打者得分、投手被全壘打、失分、自責分）在 M1 一律列為未記錄。
  - 列表排序的同日分組與引擎完全相同：該日本人所屬球隊的所有 final 場次（含本人沒出賽的）加上本人自己的 final 場次；非 final 的場次不進分組。
  - 新端點 `GET /life/characters/{id}/state`：目前八項屬性、本季高點、初始值、已結算場數；尚未結算時回初始值。
  - 「等待定稿」的比賽 M1 不出現在列表，單張回 404。
  - M1 沒有任何他人可見的頁面，`hidden` 與 `paused` 目前沒有實際效果；BL11b 的前端先不顯示這兩個開關。
- **BL07（前端創角）之前的後端小補**：§5 的「BL07 開工前先補的後端小項」，由做 BL07 的同一位先做完。
- **BL11b（前端：角色首頁、逐場卡、置頂、已讀）**：等 BL07 與 BL11a 都通過後再派。

## 5. 給後續任務的提醒

- **BL06**：只有 `players.status` 為 active 且所屬球隊為 active 的球員可以建立新角色；已離隊的球員仍可查看自己既有的角色，但不能開新角色。
- **Migration 上線須知（給 Kris）**：見 `handoff/REVIEW.md`「BL05 — 審查 1」的獨立判斷 (a)：在非比賽時段執行、先設 `lock_timeout`、用與後端相同的資料庫角色執行、downgrade 會永久刪除 `life_` 表資料。

- **BL07 開工前先補的後端小項**（來自「BL06 — 審查 1」的細節 1–4 與獨立判斷 a、c，尚未派工）：兩個並發測試加強；`create_character` 的聯盟開關檢查改成依賴注入，讓開關關閉時一律 404；`player_inactive` 的訊息改成涵蓋「繼續創角」；`GET /life/me` 的 `player` 帶 `status` 或 `can_create`，角色帶 `top_attributes` 與 `total`；README 的待決段落更新。出身與流派的名稱、加成表由前端維護靜態對照。
- **BL07**：`frontend/public/sw.js` 會依網址快取跨來源的 API GET。`/api/v1/life/` 底下的請求必須排除在快取之外，並在切換聯盟或帳號時清掉前端的私人快取。
- **BL15**：(1) 聯盟管理員修改能力開關時，目前不會建立新的規則集版本，結算一直用第 1 版的快照。改能力開關是否建立新版本、是否套用到既有角色，**待 Kris 決定**。(2) 網頁端若要建立規則集版本，要設 `lock_timeout`，因為掃描程序第一次結算時會持有同一把鎖。(3) `season_frozen_dates` 與 `game_available_roster` 兩個開關目前即使設為 complete，結算也不會帶入對應資料（核心沒有賽季起訖日與當場可出賽名單的來源）。
- **BL10**：`PATCH /games/{id}` 改 MVP、`reopen`、`void` 都不會遞增 `data_version`。掃描器要同時比對比賽狀態，不能只比 `(game_id, data_version)`。
- **BL09**：能力開關不是 `complete` 的事件一律跳過，且該場不進入該屬性的一致性觀察窗。
