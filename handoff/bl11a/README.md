# handoff/bl11a — BL11a 本人賽後卡片、角色現值與個人偏好 API

本任務實作 `BASEBALL_LIFE_DESIGN.md` §8 定義的後端 API（BL11 的後端部分，不含前端與 migration），提供本人查詢角色目前屬性現值、賽後回顧卡列表／詳情、置頂與已讀，以及設定隱藏／停玩偏好，並接通 `GET /api/v1/life/me` 的 `latest_card` 與 `unread_count`。

## 端點總覽（前綴 `/api/v1/life`）

所有端點皆受 `LifeNoStoreMiddleware` 覆蓋（成功與錯誤回應一律帶 `Cache-Control: private, no-store`），並繼承統一判定順序：未登入 `401` → `super_admin` `403` → 全域開關關閉 `404` → 聯盟開關／試辦名單／非本人／跨聯盟／不存在／畸形 ID 一律 `404 {"detail": "not found", "code": "not_found"}`。

| 方法與路徑 | 查詢／請求參數 | 成功狀態碼 | 用途 |
|---|---|---|---|
| `GET /characters/{id}/state` | 無 | `200` | 角色目前八項屬性、本季高點、初始值（皆字串）、已結算卡片數（整數）、最後結算時間 |
| `GET /characters/{id}/games` | `cursor`（選填）、`limit`（預設 20，最大 50）、`pinned`（`true`/`false`/省略） | `200` | 依比賽實際先後倒序（對齊 `aggregation.py:947-958` 同日分組與規則集快照）的卡片摘要與穩定鍵集分頁 |
| `GET /characters/{id}/games/{game_id}` | 無 | `200`（已完成／已取消／待核實）或 `202`（待結算／修訂中） | 單場完整回顧卡：日期、對手、比分、個人投打（含 `batting.bb_hp` 合計與 `not_recorded`）、八項屬性前後值與事件來源（含 `base_value` 與實際 `contribution`）、規則代碼 |
| `PATCH /characters/{id}/games/{game_id}` | `{"pinned"?: StrictBool, "seen"?: StrictBool}`（至少擇一） | `200` | 更新個人置頂與已讀，不動比賽版本、不動屬性、不寫結算表 |
| `PATCH /characters/{id}/preferences` | `{"hidden"?: StrictBool, "paused"?: StrictBool}`（至少擇一；不需 `version`，帶整數會被忽略，帶非整數仍回 `422`） | `200` | 直接設定隱藏與停玩（後送覆蓋、重送冪等、**不遞增 `character.version`**、不觸發結算重播） |
| `GET /me`（既有端點補值） | `season_id`（選填） | `200` | `latest_card` 回最新有效已完成卡片摘要、`unread_count` 回未讀有效卡數（排除 `pending`／`revising`／`cancelled`）；草稿或無有效卡維持 `null` 與 `0` |

## 請求與回應範例

### 1. `GET /api/v1/life/characters/{id}/state`（`200 OK`）
```json
{
  "character_id": 10,
  "status": "active",
  "initial_attributes": {
    "POW": "34.00", "CON": "42.00", "EYE": "37.00", "SPD": "32.00",
    "DEF": "30.00", "ARM": "30.00", "CTL": "30.00", "STA": "31.00"
  },
  "current_attributes": {
    "POW": "34.39", "CON": "45.51", "EYE": "37.39", "SPD": "32.30",
    "DEF": "30.30", "ARM": "30.24", "CTL": "30.24", "STA": "32.52"
  },
  "season_peaks": {
    "POW": "34.39", "CON": "45.51", "EYE": "37.39", "SPD": "32.30",
    "DEF": "30.30", "ARM": "30.24", "CTL": "30.24", "STA": "32.52"
  },
  "settled_games_count": 1,
  "last_settled_at": "2026-04-05T10:00:00Z"
}
```
- `initial_attributes`、`current_attributes`、`season_peaks` 內的八項數值一律為小數兩位字串（如 `"45.51"`）。
- `settled_games_count` 型別為**整數（`int`）**，代表**已結算的卡片數（含創角前、未知出賽等不計成長的已完成卡片）**，並非只算有成長的場數。
- 尚未有任何已結算卡片時，`current_attributes` 與 `season_peaks` 回傳初始值、`settled_games_count` 為 `0`、`last_settled_at` 為 `null`；草稿角色則三項屬性物件皆為 `null`、`settled_games_count` 為 `0`。

### 2. `GET /api/v1/life/characters/{id}/games/{game_id}`（結算完成 `200 OK`）
```json
{
  "game_id": 24,
  "game_code": "SPEC-G1",
  "game_date": "2026-04-05",
  "team": {"id": 1, "name": "紅隊"},
  "opponent": {"id": 2, "name": "藍隊"},
  "score": {
    "home_runs": 1,
    "away_runs": 3,
    "team_runs": 1,
    "opponent_runs": 3,
    "has_innings": true,
    "is_tie": false,
    "team_result": "loss"
  },
  "state": "ready",
  "data_version": 1,
  "counts_for_growth": true,
  "skip_growth_reason": null,
  "stats": {
    "appearance_status": "appeared",
    "is_two_way": false,
    "is_mvp": false,
    "batting": {"pa": 4, "ab": 3, "h": 2, "bb": 0, "hp": 0, "bb_hp": 0, "sh": 1, "r": 1, "e": 0, "...": 0},
    "pitching": {"outs": 0, "bf": 0, "...": 0},
    "not_recorded": [
      "batting.bb", "batting.hp",
      "batting.b2", "batting.b3", "batting.hr",
      "batting.rbi", "batting.sb", "batting.cs",
      "batting.e", "batting.position_codes",
      "pitching.bf", "pitching.h", "pitching.bb", "pitching.hp",
      "is_mvp",
      "batting.r", "pitching.hr", "pitching.r", "pitching.er"
    ]
  },
  "attributes": [
    {
      "code": "CON",
      "before": "42.00",
      "delta": "3.51",
      "after": "45.51",
      "season_peak": "45.51",
      "observable": true,
      "events": [
        {"code": "appearance", "count": 1, "base_value": "0.30", "contribution": "0.39"},
        {"code": "hit", "count": 2, "base_value": "1.60", "contribution": "2.08"},
        {"code": "sacrifice", "count": 1, "base_value": "0.80", "contribution": "1.04"}
      ],
      "skipped_events": [],
      "consistency_mult": "1.0",
      "lineage_weight": "1.3",
      "diminishing_mult": "1.0",
      "was_capped": false,
      "was_floored": false,
      "absence_adjustment_applied": false
    }
  ],
  "pinned": false,
  "seen": false,
  "seen_at": null,
  "ruleset": "R1",
  "ruleset_version": 1,
  "params_version": "r1.v1",
  "revision": null,
  "retry_after_seconds": null,
  "badges": [],
  "challenge": null
}
```
- **`events[].base_value` 與 `events[].contribution` 的區別**：
  - `base_value` 是該來源事件「單次基礎值乘上 `count` 後、乘各項倍率（一致性／流派／遞減）前」的合計（例如 2 支安打為 `"1.60"`）。
  - `contribution` 取自有效 `life_events`（`superseded_at IS NULL`），為乘完所有倍率並套用上限後的實際貢獻值；同一屬性下全部 `events[].contribution` 合計必精確等於該屬性的 `delta`（例如 CON：`0.39 + 2.08 + 1.04 = 3.51`）。
- **`stats.batting.bb_hp`**：保送加觸身的合計值；當該場卡片規則集版本的 `batting_core` 為 `complete` 時輸出整數 `bb + hp`，否則為 `null` 並將 `"batting.bb_hp"` 列入 `not_recorded`。當 `batting_bb_separate` 未開啟時，`batting.bb` 與 `batting.hp` 皆列入 `not_recorded`，前端應改顯示 `batting.bb_hp`。
- **BL12 新增向下相容欄位**：
  - `CardSummaryOut` 新增 `ruleset_version: int | None`、`revised: bool`（預設 `false`）、`revised_at: datetime | None`。
  - `CardDetailOut` 新增 `ruleset_version: int | None`、`revision: CardRevisionOut | None`（未曾修訂或 `pending` 時為 `null`；曾修訂時含 `revised_at`、`reason`、`previous_data_version`、`previous_after_attrs`、`after_diffs`，詳見 `handoff/bl12/README.md`）。

### 3. `GET /api/v1/life/characters/{id}/games/{game_id}`（待結算／重算中 `202 Accepted`）
回應標頭另帶 `Retry-After`（預設 `5` 秒；`revising` 為 `10` 秒）；`attributes` 為空陣列 `[]`：
- 當 `state == "pending"`（包含尚未建卡、改判重定稿、以及**重開後再定稿**但 worker 尚未補算新版）：`skip_growth_reason` 為 `null`，`stats` 與 `score` 由唯讀 BL08 聚合層即時帶出最新正式紀錄。
- 當 `state == "revising"`（比賽目前處於 `reopened` 編輯中）：`skip_growth_reason` 為 `"game_reopened"`，`stats` 與 `score` 顯示上次定稿快照，待記錄員再次定稿後即自動轉為 `pending` 並顯示即時最新成績。

### 4. `PATCH /api/v1/life/characters/{id}/games/{game_id}`
請求：`{"pinned": true, "seen": true}`（嚴格布林；字串如 `"yes"`、`"true"` 回 `422`）
回應（`200 OK`）：
```json
{
  "game_id": 24,
  "pinned": true,
  "seen": true,
  "seen_at": "2026-04-05T11:00:00Z",
  "state": "ready",
  "data_version": 1
}
```

### 5. `PATCH /api/v1/life/characters/{id}/preferences`
請求：`{"hidden": true, "paused": false}`（嚴格布林；不需要也不檢查 `version`，帶整數 `version` 會被忽略且不遞增 `life_characters.version`；若帶非整數如 `"x"` 仍依欄位型別檢查回 `422`）
回應（`200 OK`）：
```json
{
  "character_id": 10,
  "status": "active",
  "version": 1,
  "hidden": true,
  "paused": false,
  "paused_settlement_note": "試辦期間停玩只暫停互動提示，仍會依正式出賽紀錄結算；隨時可恢復。",
  "updated_at": "2026-04-05T11:05:00Z"
}
```

## 卡片狀態與代碼完整值域

### 1. 卡片 `state`
| `state` | 單張 HTTP 狀態碼 | 含義 | 列表占位 | 計入 `/me` 的 `unread_count` 與 `latest_card` |
|---|---|---|---|---|
| `ready` | `200` | 已結算完成且與比賽最新 `data_version` 一致 | 是 | 是（`seen_at IS NULL` 計入未讀） |
| `pending` | `202`（附 `Retry-After` 與 `retry_after_seconds`） | 比賽已 `final` 但尚未建卡，或比賽 `data_version` 領先卡片（含改判／重開再定稿待 worker 重算） | 是 | **否** |
| `revising` | `202`（附 `Retry-After` 與 `retry_after_seconds`） | 比賽目前為 `reopened` 修訂中（`skip_growth_reason="game_reopened"`） | 是 | **否** |
| `cancelled` | `200` | 比賽已作廢或角色從名單移除（`skip_growth_reason="game_void"`／`"removed_from_game"`） | 是（保留占位） | **否** |
| `needs_review` | `200` | 結算異常待管理員核實 | 是 | **否** |

- **「等待定稿」的比賽（`scheduled`／`in_progress`／`postponed`）**：M1 **不出現在列表**，單張 `GET /games/{game_id}` 回 `404`。
- **列表與 `/me` 的同日排序規則**：完全對齊 `backend/app/life/aggregation.py:947-958`，開關讀角色有效批次綁定的規則集快照；分組統計範圍為「該日、本人當場所屬球隊的所有 `final` 場次（含本人未出賽的）」聯集「本人自己的 `final` 場次」，非 `final` 場次不進入分組統計，本人未出賽場次絕不出現在回應中。

### 2. 全部代碼值域（供前端中文對照）
- **`events[].code`**（R1 共 16 種，未來規則集可能擴充）：
  `appearance`、`team_win`、`hit`、`extra_base_hit`、`rbi`、`walk_or_hbp`、`stolen_base`、`fielding_zero_error`、`pitching_so`、`outfield_appearance`、`pitching_control`、`pitching_outs`、`sacrifice`、`three_hit_game`、`mvp`、`absence_adjustment`
- **`skipped_events[].reason`**：
  `league_not_recorded`（該事件對應之聯盟能力開關非 `complete`）
- **`skip_growth_reason`**（`null` 或以下 7 種）：
  `before_activation`、`appearance_unknown`、`absence_below_threshold`、`absence_capability_disabled`、`game_reopened`、`game_void`、`removed_from_game`
- **`score.team_result`**：
  `win`、`loss`、`tie`、`unknown`
- **`stats.appearance_status`**：
  `appeared`、`unknown`、`absent_verified`

### 3. `stats.not_recorded` 完整對照表（嚴格對齊 `handoff/BL04_DATA_CAPABILITY.md` §4.1）
依該張卡片所屬規則集版本的能力快照（`life_game_results.ruleset_id`；`pending` 或尚未建卡時依該場開賽時間歸屬版本，尚無版本時退回聯盟目前設定），凡所需開關非全部 `complete` 者，即列入 `stats.not_recorded`：

| `stats` 欄位 | 依據開關（BL04 §4.1） | 試辦預設下列入 `not_recorded` |
|---|---|---|
| `batting.pa`, `batting.ab`, `batting.h`, `batting.bb_hp`, `batting.so` | `batting_core`（`pa/ab/h/bb+hp/so`） | 否（預設 `complete`） |
| `batting.bb`, `batting.hp` | `batting_core` **AND** `batting_bb_separate`（`bb` 獨立於 `hp`） | **是**（未開時前端改顯示 `batting.bb_hp`） |
| `batting.b2`, `batting.b3`, `batting.hr` | `batting_extra_base` | **是** |
| `batting.rbi` | `batting_rbi` | **是** |
| `batting.sb`, `batting.cs` | `batting_steals` | **是** |
| `batting.sh`, `batting.sf` | `batting_sacrifices` | **是** |
| `batting.e` | `player_fielding_errors` | **是** |
| `batting.position_codes` | `outfield_appearance`（`position_id` 守位） | **是** |
| `pitching.outs`, `pitching.so` | `pitching_core`（僅 `outs/so`） | 否（預設 `complete`） |
| `pitching.bf`, `pitching.h`, `pitching.bb`, `pitching.hp` | `pitching_bf_control`（`bf` + 零四死／低安打） | **是** |
| `is_mvp` | `game_mvp` | **是** |
| `batting.r`, `pitching.hr`, `pitching.r`, `pitching.er` | **BL04 §4.1 無任何開關涵蓋** | **M1 一律列入** |

## 錯誤碼對照

| HTTP | `code` | 觸發條件 |
|---|---|---|
| `401` | 既有未登入錯誤 | 未帶有效登入憑證 |
| `403` | `forbidden` | `super_admin` 呼叫（無論全域開關是否開啟） |
| `404` | `not_found` | 全域／試辦／聯盟開關關閉、未綁定球員、他人角色、跨聯盟、不存在或畸形 ID、聯盟 admin 試圖讀寫他人卡片、未定稿比賽、草稿角色讀單張卡 |
| `409` | `card_not_ready` | 對尚未建卡的 `pending` 比賽呼叫 `PATCH /games/{game_id}` |
| `409` | `character_not_active` | 對 `draft` 角色呼叫 `PATCH /preferences`（附目前 `character`） |
| `409` | `character_archived` | 對 `archived` 角色變更 `paused`（`hidden` 仍允許；附目前 `character`） |
| `422` | `invalid_cursor` | `GET /games` 的 `cursor` 無法解析 |
| `422` | Pydantic 驗證錯誤 | `limit < 1` 或 `limit > 50`、非嚴格布林（如 `"yes"`／`1`）、`preferences.version` 傳入非整數（如 `"x"`）、`PATCH` 空物件 `{}` 或夾帶未定義欄位 |
| `503` | `busy` | `PATCH /games/{game_id}` 或 `PATCH /preferences` 等列鎖超過 `lock_timeout`（SQLSTATE `55P03`）；附 `Retry-After` 與 `Cache-Control: private, no-store`，請前端稍後重試 |

## 給 BL11b（前端）的注意事項

1. **角色首頁八項屬性現值**：呼叫 `GET /api/v1/life/characters/{id}/state` 取得 `current_attributes`、`season_peaks`、`initial_attributes`（皆字串）、`settled_games_count`（整數，含不計成長的已結算卡）與 `last_settled_at`。
2. **數值一律為字串**：屬性 `before`/`delta`/`after`/`season_peak`、`events[].base_value`/`contribution` 與倍率皆為十進位字串，直接呈現或以字串比較，勿轉浮點數做加減。
3. **「本聯盟未記錄」呈現**：個人成績欄先檢查 `stats.not_recorded`（例如 `batting.e`、`pitching.h`、`batting.bb`/`batting.hp`），在清單中就顯示「本聯盟未記錄」而非 `0`；當 `batting.bb`/`batting.hp` 在 `not_recorded` 中而 `batting.bb_hp` 有值時，顯示保送＋觸身合計 `batting.bb_hp`。屬性成長事件則依 `skipped_events[].reason === "league_not_recorded"` 呈現。
4. **202 輪詢策略**：單張卡片回 `202`（`pending` 或 `revising`）時，依 `retry_after_seconds` 輪詢，**離開頁面即停止輪詢**；若 `PATCH` 回 `503 busy`，依 `Retry-After` 提示稍後重試。
5. **`hidden` 與 `paused` 開關**：M1 沒有任何他人可見的公開頁面，且停玩期間依試辦預設仍照常結算，這兩個欄位目前沒有實際可見效果——**BL11b 前端在 M1 先不顯示這兩個開關**。
6. **徽章、挑戰、修訂快照與快取清除**：BL13a 已接上卡片的 `badges`（有效徽章代碼陣列）、`challenge`（當場結算挑戰摘要或 `null`）與詳情 `revision.previous_stats`（上一版個人成績快照）及 `revision.reason = "game_reopened"`，完整值域見 `handoff/bl13a/README.md`；所有 `/api/v1/life/*` 回應均帶 `Cache-Control: private, no-store`，切換帳號或聯盟時前端仍須清掉記憶體／PWA 私人狀態。
