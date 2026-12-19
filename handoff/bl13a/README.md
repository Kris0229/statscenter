# handoff/bl13a — BL13a 里程碑、挑戰、徽章後端與前端契約

本任務實作 `BASEBALL_LIFE_DESIGN.md` §11（§11.1–§11.6），包含：
- **A 部分（BL12 審查事項）**：上限只擋增加不砍既有成長；Python 與 SQL 版本歸屬一致；`create_ruleset_version` 拒收未來生效時間；作廢後重開更新 `revision.reason = "game_reopened"`；修訂資料搬移至 `life_game_results.revision` 獨立欄位並附上一版個人成績快照 `previous_stats`。
- **B 部分（里程碑、挑戰、徽章）**：純函式推導模組（`milestones.py`、`challenge_engine.py`）、結算整季重播整合（`settlement.py`）、migration `20261219_0021` 與本人端點（`challenges.py`、卡片與 `/me` 整合）。

所有 `/api/v1/life/*` 回應均帶 `Cache-Control: private, no-store`；不含其他球員資料、`roll_log` 或內部 `batch_id`/`job_id`/`result_hash`。

---

## 1. 端點與請求／回應範例

### 1.1 `GET /api/v1/life/characters/{character_id}/challenge`
回傳目前進行中挑戰、本聯盟五種目標能否自動判定，以及近期（最多 20 筆）已結算／已取代／已封存紀錄。

```json
{
  "character_id": 42,
  "character_status": "active",
  "personal_goal_only": true,
  "personal_goal_reason": "unreliable_game_time",
  "current": {
    "choice_id": 108,
    "target_code": "hit",
    "status": "personal_goal_only",
    "reason_code": "unreliable_game_time",
    "selected_at": "2026-04-05T08:00:00Z",
    "effective_after": "2026-04-05T08:00:00Z",
    "game_id": null,
    "waiting_game": null
  },
  "last_result": {
    "choice_id": 101,
    "target_code": "walk",
    "status": "not_achieved",
    "reason_code": "target_not_met",
    "selected_at": "2026-04-01T12:00:00Z",
    "game_id": 502,
    "game_date": "2026-04-02"
  },
  "available_targets": [
    { "target_code": "plate_appearance", "can_auto_judge": false, "reason_code": "unreliable_game_time" },
    { "target_code": "hit", "can_auto_judge": false, "reason_code": "unreliable_game_time" },
    { "target_code": "walk", "can_auto_judge": false, "reason_code": "unreliable_game_time" },
    { "target_code": "strikeout", "can_auto_judge": false, "reason_code": "unreliable_game_time" },
    { "target_code": "appearance", "can_auto_judge": false, "reason_code": "unreliable_game_time" }
  ],
  "recent_results": [
    {
      "choice_id": 101,
      "target_code": "walk",
      "status": "not_achieved",
      "reason_code": "target_not_met",
      "selected_at": "2026-04-01T12:00:00Z",
      "game_id": 502,
      "game_date": "2026-04-02"
    }
  ]
}
```
- `current.waiting_game`：僅當 `current.status === "waiting_previous"` 時為 `{ "game_id": int, "game_date": "YYYY-MM-DD", "opponent": str | null }`。該值直接讀取結算時由推導函式記錄的 `life_challenge_results.waiting_game_id` 與 `waiting_opponent_team_id`（對應當時實際阻擋結算的本人所屬球隊比賽與對手，即使球員季中轉隊或同日為兩隊出賽亦精準無誤，不洩漏他隊資訊）；其餘狀態一律為 `null`。
- `last_result`：最近一筆**已結算**的挑戰結果（`status` 為 `"achieved"` 或 `"not_achieved"`，結構同 `recent_results` 元素，自動略過 `superseded`；即使最近 20 筆全為改選或略過，後端仍會補查更早的最近一筆已結算結果）；尚無已結算挑戰時為 `null`。

### 1.2 `PUT /api/v1/life/characters/{character_id}/challenge`
選擇、改選或略過下一場挑戰。**必須帶 `Idempotency-Key` 標頭**（最長 128 字元）。
只新增一筆選擇紀錄，**不遞增角色 `version`、不觸發重播**。

- 請求（選擇或改選）：
  ```json
  { "target_code": "hit" }
  ```
- 請求（略過／清除進行中挑戰）：
  ```json
  { "target_code": null }
  ```
- 回應（`200 OK`）：
  ```json
  {
    "choice_id": 109,
    "target_code": "hit",
    "status": "selected",
    "reason_code": null,
    "selected_at": "2026-04-05T08:30:00Z",
    "effective_after": "2026-04-05T08:30:00Z"
  }
  ```
  - `effective_after` 即該筆選擇的伺服器時間：只套用於「在此時間之後開賽」的比賽（開賽後才選或晚補登不套用）。
  - 同一個 `Idempotency-Key`＋相同 `target_code` 重送 → `200` 回原筆（不重複新增）。
  - 同一個 `Idempotency-Key`＋不同 `target_code` → `409` `idempotency_conflict`。

### 1.3 `GET /api/v1/life/characters/{character_id}/badges`
回傳角色收藏室的有效徽章與四種季里程碑進度。

```json
{
  "character_id": 42,
  "character_status": "active",
  "badges": [
    {
      "badge_code": "season_first_hit",
      "scope_key": "season:7",
      "kind": "milestone",
      "game_id": 501,
      "game_date": "2026-04-02",
      "awarded_at": "2026-04-02T14:05:00Z"
    },
    {
      "badge_code": "challenge_hit",
      "scope_key": "game:505",
      "kind": "challenge",
      "game_id": 505,
      "game_date": "2026-04-06",
      "awarded_at": "2026-04-06T16:10:00Z"
    }
  ],
  "milestones": [
    {
      "code": "season_first_hit",
      "current": 12,
      "target": 1,
      "remaining": 0,
      "achieved": true,
      "game_id": 501,
      "game_date": "2026-04-02",
      "observable": true,
      "reason_code": null
    },
    {
      "code": "season_hits_20",
      "current": 12,
      "target": 20,
      "remaining": 8,
      "achieved": false,
      "game_id": null,
      "game_date": null,
      "observable": true,
      "reason_code": null
    },
    {
      "code": "season_first_so",
      "current": null,
      "target": 1,
      "remaining": null,
      "achieved": false,
      "game_id": null,
      "game_date": null,
      "observable": false,
      "reason_code": "league_not_recorded"
    },
    {
      "code": "season_games_10",
      "current": 6,
      "target": 10,
      "remaining": 4,
      "achieved": false,
      "game_id": null,
      "game_date": null,
      "observable": true,
      "reason_code": null
    }
  ]
}
```

### 1.4 賽後卡片與列表新增／填入欄位（既有欄位不變）
- `GET /characters/{id}/games`（`CardSummaryOut`）與 `GET /characters/{id}/games/{game_id}`（`CardDetailOut`）：
  - `badges: list[str]`：該場的有效徽章代碼清單（非 `ready` 時為 `[]`）。
  - `challenge: CardChallengeOut | None`：該場結算的挑戰摘要（`{ choice_id, target_code, status, reason_code }`；該場未結算挑戰或非 `ready` 時為 `null`）。
- `CardDetailOut.revision` 新增欄位：
  - `reason` 值域新增 `"game_reopened"`（作廢或移出後又重開時更新為此值）。
  - `previous_stats: CardStatsOut | None`：上一版結算時的個人成績快照（含上一版規則集的 `not_recorded`），讓前端可直接比對呈現例如「安打 2 → 1」。無上一版快照時為 `null`。

### 1.5 `GET /api/v1/life/me` 新增欄位（既有欄位不變）
- `active_challenge: MeChallengeSummaryOut | None`：目前進行中的挑戰摘要（`{ choice_id, target_code, status, reason_code, selected_at, waiting_game }`，其中 `waiting_game` 僅於 `status === "waiting_previous"` 時帶出 `{ game_id, game_date, opponent }`，其餘為 `null`）；草稿、封存、無進行中挑戰或已略過時為 `null`。
- `next_milestone: MilestoneProgressOut | None`：最接近達成且可觀測的未完成里程碑進度；全部完成、皆不可觀測、草稿或無角色時為 `null`。

---

## 2. 所有代碼完整值域與建議中文說明

### 2.1 徽章代碼（`badge_code`）
| 代碼 | 類型 (`kind`) | `scope_key` 格式 | 建議中文名稱 | 觸發條件 |
|---|---|---|---|---|
| `season_first_hit` | `milestone` | `season:{season_id}` | 本季首安 | 該季累計安打 ≥ 1（含創角前，須 `batting_core=complete`） |
| `season_hits_20` | `milestone` | `season:{season_id}` | 單季 20 安 | 該季累計安打 ≥ 20（含創角前，須 `batting_core=complete`） |
| `season_first_so` | `milestone` | `season:{season_id}` | 本季首次奪三振 | 該季累計投手三振 ≥ 1（含創角前，須 `pitching_core=complete`） |
| `season_games_10` | `milestone` | `season:{season_id}` | 本季第 10 場出賽 | 該季正式出賽（`appeared`）≥ 10 場（含創角前） |
| `challenge_plate_appearance` | `challenge` | `game:{game_id}` | 挑戰達成：踏上打擊區 | 挑戰 `plate_appearance` 於該場達成 |
| `challenge_hit` | `challenge` | `game:{game_id}` | 挑戰達成：敲出安打 | 挑戰 `hit` 於該場達成 |
| `challenge_walk` | `challenge` | `game:{game_id}` | 挑戰達成：選到保送 | 挑戰 `walk` 於該場達成 |
| `challenge_strikeout` | `challenge` | `game:{game_id}` | 挑戰達成：拿下三振 | 挑戰 `strikeout` 於該場達成 |
| `challenge_appearance` | `challenge` | `game:{game_id}` | 挑戰達成：一起上場 | 挑戰 `appearance` 於該場達成 |

### 2.2 挑戰目標代碼（`target_code`）
| 代碼 | 建議中文名稱 | 達成條件 | 所需能力開關 |
|---|---|---|---|
| `plate_appearance` | 踏上打擊區 | 正式出賽且 `PA ≥ 1`（含犧牲打） | `batting_core`＋兩時間開關 |
| `hit` | 敲出安打 | 正式出賽且 `H ≥ 1` | `batting_core`＋兩時間開關 |
| `walk` | 選到保送 | 正式出賽且 `BB ≥ 1`（觸身球不計） | `batting_core`＋`batting_bb_separate`＋兩時間開關 |
| `strikeout` | 拿下三振 | 正式出賽、當場有投球且投手 `SO ≥ 1` | `pitching_core`＋兩時間開關 |
| `appearance` | 一起上場 | 有正式出賽事實（`appearance_status = appeared`） | 兩時間開關 |

### 2.3 挑戰狀態（`status`）與前端呈現指引
| 狀態代碼 | 建議中文標籤 | 前端該顯示什麼 |
|---|---|---|
| `selected` | 已選定，等待下一場 | 顯示已選目標、生效時間 `effective_after`，提供「改選」與「略過」按鈕。 |
| `personal_goal_only` | 個人目標（不自動判定） | 顯示為玩家自己的下場目標提醒，**明確說明不自動授章**（依 `reason_code` 區分開賽時間開關未開或同日場序不可靠），不顯示失敗或扣分訊息。 |
| `waiting_previous` | 等待前場結果 | 提示「球隊尚有較早場次未定稿，定稿後將依實際比賽順序判定」；仍允許改選下一場目標。 |
| `achieved` | 挑戰達成 | 顯示達成場次日期與獲得的挑戰章（對應卡片 `badges`）。 |
| `not_achieved` | 未達成（不扣屬性） | 中性語氣呈現「本場未達成，不影響任何屬性」，引導選擇下一場新目標。 |
| `superseded` | 已替換／已略過 | 於歷史清單以淡化狀態顯示「已改選其他目標」或「已略過」。 |
| `archived` | 季末封存 | 季末未結算之選擇（由結算推導函式依賽季封季時間寫入），歷史區唯讀顯示。 |

### 2.4 原因碼（`reason_code`）
| 代碼 | 適用位置 | 建議中文說明 |
|---|---|---|
| `unreliable_game_time` | 挑戰狀態／`available_targets`／`personal_goal_reason` | 本聯盟尚未啟用可信開賽時間與雙重賽場序，挑戰僅作為個人目標顯示。 |
| `unreliable_game_order` | 挑戰狀態 | 該日賽事缺少開賽時間或雙重賽場序不可靠，本場不自動判定。 |
| `league_not_recorded` | `available_targets`／`milestones[].reason_code` | 本聯盟未記錄此項數據（例如未獨立區分四壞球，或未記錄投球核心）。 |
| `target_not_met` | 挑戰 `not_achieved` | 該場具備完整紀錄但未達標，正常結束且不扣任何屬性。 |
| `previous_game_not_final` | 挑戰 `waiting_previous` | 同隊尚有較早開賽且未定稿（`scheduled`／`in_progress`／`reopened`）的比賽。 |
| `replaced_by_new_choice` | 挑戰 `superseded` | 順延期間已改選新目標。 |
| `skipped_by_player` | 挑戰 `superseded` | 玩家略過原本進行中的挑戰。 |
| `skipped` | 略過動作列本身（`target_code=null`） | 玩家選擇略過本次挑戰。 |
| `season_archived` | 挑戰 `archived` | 賽季封存時仍未結算之選擇，由結算推導函式依封季時間標記封存。 |

---

## 3. 「只顯示個人目標」條件、聯盟啟用自動判定條件、草稿／封存行為與錯誤碼

- **「只顯示個人目標（`personal_goal_only`）」的條件**：
  1. 聯盟目前最新已生效規則集未同時將 `reliable_start_time` 與 `reliable_doubleheader_order` 設為 `complete`（**試辦預設即為此狀態**），此時 `GET /challenge` 回 `personal_goal_only: true`、`personal_goal_reason: "unreliable_game_time"`，且五個 `available_targets` 的 `can_auto_judge` 皆為 `false`。
  2. 即使兩個時間開關已開，若特定比賽日因缺 `start_time` 或同日時間重複導致 `ordering_reliable = false`，該場亦不自動判定，挑戰轉為 `personal_goal_only`（`reason_code: "unreliable_game_order"`）。
- **聯盟要開啟哪些開關、比賽要填什麼，挑戰才會自動判定**：
  聯盟必須同時滿足以下三件事，挑戰才會自動判定並發放挑戰章：
  1. **開啟兩個時間開關並建立新規則集版本**：於管理頁（BL15）將 `reliable_start_time` 與 `reliable_doubleheader_order` 皆設為 `complete`，並按「建立新版本」讓設定生效。新版只套用於生效之後開賽的比賽；若在比賽日當天中午才將 `reliable_start_time` 由關改開，當天比賽仍歸舊版，隔天 00:00 起才用新版（§9.1）。
  2. **每場比賽必須填寫開賽時間且同日不重複**：比賽的 `start_time` 不可為空；同日多場（雙重賽）各場開賽時間必須互異，否則整組同日場次會退回 `unreliable_game_order` 而不自動判定。
  3. **確認目標對應的資料開關已開啟**：「選到保送（`walk`）」另須開啟 `batting_bb_separate` 並建立新版本；「拿下三振（`strikeout`）」須維持 `pitching_core = complete`（預設已開）；「踏上打擊區（`plate_appearance`）」與「敲出安打（`hit`）」須維持 `batting_core = complete`（預設已開）；「一起上場（`appearance`）」僅依正式出賽事實。
- **里程碑進度欄位**：當 `observable === false` 時，`current` 與 `remaining` 均為 `null`、`reason_code === "league_not_recorded"`，前端應顯示「本聯盟未記錄」，**不可顯示 `0 / N`**。
- **草稿與封存角色**：
  - `draft`：`GET /challenge` 回 `200`（`current: null`、`recent_results: []`、`available_targets` 照常提供）；`GET /badges` 回 `200`（`badges: []`、`milestones: []`）；`PUT /challenge` 回 `409 character_not_active`；`/me` 的 `active_challenge` 與 `next_milestone` 皆為 `null`。
  - `archived`：`GET /challenge` 與 `GET /badges` 回 `200` 唯讀；`PUT /challenge` 回 `409 character_archived`。
- **錯誤碼**：
  - `401` 未登入、`403 forbidden`（`super_admin`）、`404 not_found`（開關關閉、他人、跨聯盟、管理員讀他人、不存在 ID）。
  - `422 idempotency_key_required`／`invalid_idempotency_key`（`PUT /challenge` 缺標頭或超過 128 字元）。
  - `409 idempotency_conflict`（同 `Idempotency-Key` 重送不同 `target_code`）、`409 character_not_active`、`409 character_archived`。
  - `503 busy`（附 `Retry-After` 與 `Cache-Control: private, no-store`，等鎖逾時 SQLSTATE `55P03`）。

---

## 4. 效能對照（對照 BL12 基準）

| 項目 | BL12 基準 | BL13a 實測 | 說明 |
|---|---|---|---|
| 30 角色 × 20 場結算（`batch_games=10`） | 38 次查詢、339.0 ms | **42 次查詢、303.8 ms** | 多 4 次固定批次查詢（載入有效徽章與挑戰選擇、批次寫入徽章），無逐場／逐人 N+1 |
| 卡片列表 `GET /games`（`use_time=False`） | 7 次（`limit=1` 與 `limit=20` 相同） | **6 次**（`limit=1` 與 `limit=20` 相同） | 合併狀態與隊名查詢並以單支 `UNION ALL` 批次讀取徽章＋挑戰，比 BL12 更省 1 次查詢 |
| 卡片列表 `GET /games`（`use_time=True`） | 7 次（`limit=1` 與 `limit=20` 相同） | **6 次**（`limit=1` 與 `limit=20` 相同） | 維持固定常數 O(1) |

---

## 5. Migration `20261219_0021` 上線與回退

- **檔案**：`backend/app/migrations/versions/20261219_0021_life_milestones_challenges_badges.py`（`down_revision = "20261219_0020"`）。
- **變更範圍（只動 `life_` 表）**：
  - 新增 `life_challenge_choices`、`life_challenge_results`、`life_badges`（皆含 `league_id`、TEXT+CHECK——含 `life_badges.badge_code` 固定 9 種代碼值域 `ck_life_badges_code`、外鍵、部分唯一索引 `uq_life_badges_char_code_scope_active`，並啟用 RLS 無 policy）。
  - `life_game_results` 新增可空 `revision JSONB`，自動將既有 `detail._revision`／`detail._revision_anchor` 搬移至 `revision` 並自 `detail` 移除。
- **上線建議**：建立外鍵時會對 `leagues`、`games`、`life_characters`、`life_batches` 短暫取鎖，建議於非比賽時段並先設 `lock_timeout` 執行。
- **回退**：
  ```bash
  alembic downgrade 20261219_0020
  ```
  - 會先將 `life_game_results.revision` 還原回 `detail._revision`／`detail._revision_anchor`，再移除 `revision` 欄與三張新表。
  - **注意**：`life_challenge_choices` 為玩家輸入資料（無法重算），若正式環境已開放挑戰選擇，降版前請先備份 `life_challenge_choices`。

---

## 6. 已知限制

- `archived` 挑戰狀態已納入模型、CHECK 約束與 API 值域，但季末自動將未結算選擇轉為 `archived` 的邏輯屬於 BL14（封季）。
- 規則集版本更新後若僅修改能力開關（例如由關閉改開 `batting_bb_separate`），對既有已完成比賽仍依該場開賽當時所屬版本判定；新開賽的比賽才套用新版開關（§9.1）。
- 玩家在最後一場已定稿比賽之後透過 `PUT /challenge` 選擇新目標時，不會自動觸發重播（不遞增 `version`），新選擇會於下一場比賽定稿結算時一併寫入 `life_challenge_results`；在此之前 `GET /challenge` 與 `GET /me` 即時推導顯示為 `selected` 或 `personal_goal_only`。
