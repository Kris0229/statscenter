# BL14a：封季、歷代角色、年度球探報告與模板比對（後端契約）

本文件為 **BL14a（後端）** 交付契約，供 **BL14b（前端）** 與維運參考。所有端點皆回傳 `Cache-Control: private, no-store`，屬性數值一律以字串回傳（如 `"44.47"`），文案代碼由前端對照顯示。§2 所有回應範例均取自程式實跑輸出，與 [schemas_admin.py](file:///Users/kris/statscenter/backend/app/life/schemas_admin.py) 及 [schemas_summaries.py](file:///Users/kris/statscenter/backend/app/life/schemas_summaries.py) 逐欄一致。

---

## 1. 端點總覽與授權矩陣

| 端點 | 角色權限 | 三層開關 | 未授權／不符回應 |
|---|---|---|---|
| `GET /api/v1/life/admin/seasons/{season_id}/close-check` | 該聯盟 `admin` | 全域開 + 試辦名單（**聯盟開關關閉時仍可用**） | 未登入 `401`、`super_admin` `403`、非管理員／他聯盟／不存在或格式錯 id `404` |
| `POST /api/v1/life/admin/seasons/{season_id}/close` | 該聯盟 `admin`（必填 `Idempotency-Key`，上限 200 字元） | 全域開 + 試辦名單（**聯盟開關關閉時仍可用**） | 同上；輸入／鍵錯誤 `422`；擋住／過期／重複封季／鍵衝突 `409`；等鎖逾時 `503 busy` |
| `GET /api/v1/life/characters` | 聯盟登入會員（未綁定球員回 `200 {"items": []}`） | 全域開 + 試辦名單 + 聯盟開 | 未登入 `401`、`super_admin` `403`、三層開關任一層未過 `404` |
| `GET /api/v1/life/characters/{character_id}/summary` | 角色本人（`active` 或 `archived`） | 全域開 + 試辦名單 + 聯盟開 | 未登入 `401`、`super_admin` `403`、非本人／他聯盟／不存在 `404`；未封季或未確認草稿 `409`；報告產製中 `202` |

> **隱私邊界（P01）**：管理端 `close-check` 與 `close` 僅回傳識別碼、公開賽程摘要、計數與時間，不含任何球員姓名、角色數值、徽章或私人內容（草稿僅計數與 `ids`）；玩家端僅回傳本人資料，不含其他球員資料、`roll_log`、`ref_player_id`、`batch_id` 或 `job_id`。

---

## 2. 端點請求與實跑回應範例

### 2.1 `GET /api/v1/life/admin/seasons/{season_id}/close-check`

檢查賽季是否可封季；列出擋住項目（`blockers`）、須逐項確認的例外（`exceptions`）、角色各狀態計數（`character_counts`）與未完成比賽公開賽程明細（`unfinished_games`，最多 50 筆）。

未封季實跑回應（`200 OK`）：
```json
{
  "season_id": 1,
  "season_name": "2026 春季",
  "season_year": 2026,
  "already_closed": false,
  "closed_at": null,
  "closed_reason": null,
  "can_close": true,
  "character_counts": {
    "active": 1,
    "draft": 1,
    "archived": 0
  },
  "blockers": [],
  "exceptions": [
    {
      "code": "unfinished_games",
      "count": 1,
      "ids": [2]
    },
    {
      "code": "draft_characters",
      "count": 1,
      "ids": [2]
    }
  ],
  "unfinished_games": [
    {
      "game_id": 2,
      "game_date": "2026-04-20",
      "home_team_name": "合成紅隊",
      "away_team_name": "合成藍隊",
      "status": "scheduled"
    }
  ]
}
```

已封季後實跑回應（`200 OK`，附 `closed_at` 與 `closed_reason`）：
```json
{
  "season_id": 1,
  "season_name": "2026 春季",
  "season_year": 2026,
  "already_closed": true,
  "closed_at": "2026-12-19T19:22:30.290993+08:00",
  "closed_reason": "2026 春季例行賽結束，正式封季",
  "can_close": false,
  "character_counts": {
    "active": 0,
    "draft": 0,
    "archived": 2
  },
  "blockers": [
    {
      "code": "open_jobs",
      "count": 1,
      "ids": [4]
    }
  ],
  "exceptions": [
    {
      "code": "unfinished_games",
      "count": 1,
      "ids": [2]
    }
  ],
  "unfinished_games": [
    {
      "game_id": 2,
      "game_date": "2026-04-20",
      "home_team_name": "合成紅隊",
      "away_team_name": "合成藍隊",
      "status": "scheduled"
    }
  ]
}
```
- `blockers` 與 `exceptions` 每項為 `{ "code": str, "count": int, "ids": list[int] }`（`ids` 最多 50 筆）。
- `unfinished_games` 為公開賽程資料（`game_id`、`game_date`、`home_team_name`、`away_team_name`、`status`），最多 50 筆、依 `(game_date, game_id)` 排序；草稿角色僅在 `exceptions` 與 `character_counts` 回傳計數與 `ids`，絕不含球員姓名。
- `already_closed === true` 時，`can_close` 必為 `false`，並帶出 `closed_at` 與 `closed_reason`。

### 2.2 `POST /api/v1/life/admin/seasons/{season_id}/close`

執行封季。**必須帶 `Idempotency-Key` 標頭**（最長 **200** 字元；缺少、空白或超過 200 字元回 `422`）與非空 `reason`（最長 500 字元）。

請求（`extra="forbid"`，不可夾帶額外欄位）：
```json
{
  "reason": "2026 春季例行賽結束，正式封季",
  "accepted_exceptions": [
    { "code": "unfinished_games", "count": 1 },
    { "code": "draft_characters", "count": 1 }
  ]
}
```

實跑回應（`200 OK`）：
```json
{
  "closure_id": 1,
  "season_id": 1,
  "closed_at": "2026-12-19T19:22:30.290993+08:00",
  "character_count": 1,
  "archived_draft_count": 1,
  "accepted_exceptions": [
    { "code": "draft_characters", "count": 1 },
    { "code": "unfinished_games", "count": 1 }
  ]
}
```
- `accepted_exceptions` 必須**逐項精準對齊鎖定後當下檢查結果的 `(code, count)` 集合**，不符回 `409 close_check_stale` 並附最新 `check` 物件。
- 仍有擋住項目回 `409 season_close_blocked` 並附最新 `check` 物件。
- 同一個 `Idempotency-Key`＋相同內容重送 → `200` 回傳原封季結果（同 `closure_id`）；不同內容 → `409 idempotency_conflict`；已封季後用新鍵重送 → `409 season_already_closed`。

### 2.3 `GET /api/v1/life/characters`

列出本人在本聯盟的歷代角色（依 `season_year DESC, season_id DESC` 倒序）。**尚未綁定球員時回傳 `200 {"items": []}`**。

實跑回應（`200 OK`）：
```json
{
  "items": [
    {
      "character_id": 3,
      "season_id": 2,
      "season_name": "2026 秋季",
      "season_year": 2026,
      "is_current_season": true,
      "status": "active",
      "is_confirmed": true,
      "origin_code": "city",
      "lineage_code": "batter",
      "activated_at": "2026-08-01T09:00:00+08:00",
      "season_closed": false,
      "season_closed_at": null,
      "has_summary": false,
      "summary_version": null,
      "summary_generated_at": null
    },
    {
      "character_id": 1,
      "season_id": 1,
      "season_name": "2026 春季",
      "season_year": 2026,
      "is_current_season": false,
      "status": "archived",
      "is_confirmed": true,
      "origin_code": "city",
      "lineage_code": "batter",
      "activated_at": "2026-04-01T10:00:00+08:00",
      "season_closed": true,
      "season_closed_at": "2026-12-19T19:22:30.290993+08:00",
      "has_summary": true,
      "summary_version": 1,
      "summary_generated_at": "2026-12-19T19:23:30.306482+08:00"
    }
  ]
}
```
- **前端注意**：封季後在核心系統尚未切換當季以前，`is_current_season` 仍可能為 `true`；判斷賽季是否已封季應一律以 `season_closed` 為準。

### 2.4 `GET /api/v1/life/characters/{character_id}/summary`

讀取該角色的最新版年度球探報告（只讀、不觸發計算，讀取當下即時驗證模板顯示授權）。

- **未封季**：`409 Conflict`，`code: "season_not_closed"`。
- **未確認的封存草稿**：`409 Conflict`，`code: "character_not_confirmed"`。
- **已封季但 worker 尚未產出報告（`202 Accepted`，附 `Retry-After: 5` 標頭；回傳完整 `SeasonSummaryOut` 結構，其餘欄位為 `null`／`[]`）**：
  ```json
  {
    "character_id": 1,
    "season_id": 1,
    "season_name": "2026 春季",
    "season_year": 2026,
    "status": "pending",
    "version": null,
    "is_updated": false,
    "generated_at": null,
    "trigger_reason": null,
    "algorithm_version": null,
    "sample_size": null,
    "retry_after_seconds": 5,
    "attributes": null,
    "curve": [],
    "highlights": null,
    "reality_stats": null,
    "style": null
  }
  ```
- **已產出實跑回應（`200 OK`）**：
  ```json
  {
    "character_id": 1,
    "season_id": 1,
    "season_name": "2026 春季",
    "season_year": 2026,
    "status": "ready",
    "version": 1,
    "is_updated": false,
    "generated_at": "2026-12-19T19:23:30.306482+08:00",
    "trigger_reason": "season_closed",
    "algorithm_version": "tm.v1",
    "sample_size": 0,
    "retry_after_seconds": null,
    "attributes": {
      "initial":      { "ARM": "30.00", "CON": "42.00", "CTL": "30.00", "DEF": "30.00", "EYE": "37.00", "POW": "34.00", "SPD": "32.00", "STA": "31.00" },
      "final":        { "ARM": "30.24", "CON": "44.47", "CTL": "30.24", "DEF": "30.30", "EYE": "37.39", "POW": "34.39", "SPD": "32.30", "STA": "33.48" },
      "season_peaks": { "ARM": "30.24", "CON": "44.47", "CTL": "30.24", "DEF": "30.30", "EYE": "37.39", "POW": "34.39", "SPD": "32.30", "STA": "33.48" },
      "deltas":       { "ARM": "0.24",  "CON": "2.47",  "CTL": "0.24",  "DEF": "0.30",  "EYE": "0.39",  "POW": "0.39",  "SPD": "0.30",  "STA": "2.48" }
    },
    "curve": [
      {
        "game_id": 1,
        "game_date": "2026-04-05",
        "opponent": "合成藍隊",
        "data_version": 1,
        "counts_for_growth": true,
        "after_attrs": { "ARM": "30.24", "CON": "44.47", "CTL": "30.24", "DEF": "30.30", "EYE": "37.39", "POW": "34.39", "SPD": "32.30", "STA": "33.48" }
      }
    ],
    "highlights": {
      "milestone_badges": [
        { "badge_code": "season_first_hit", "game_id": 1, "game_date": "2026-04-05", "opponent": "合成藍隊", "awarded_at": null }
      ],
      "challenge_badges": [
        { "badge_code": "challenge_hit", "game_id": 1, "game_date": "2026-04-05", "opponent": "合成藍隊", "awarded_at": null }
      ],
      "top_growth_games": [
        { "game_id": 1, "game_date": "2026-04-05", "opponent": "合成藍隊", "total_delta": "6.81", "top_attr": "STA", "top_attr_delta": "2.48" }
      ],
      "mvp_games": [
        { "game_id": 1, "game_date": "2026-04-05", "opponent": "合成藍隊" }
      ],
      "mvp_observable": true
    },
    "reality_stats": {
      "games_appeared": 1,
      "games_settled": 1,
      "pitching_appearances": 0,
      "batting": {
        "pa": 4, "ab": 4, "h": 2, "b2": null, "b3": null, "hr": null,
        "r": null, "rbi": null, "bb": null, "hp": null, "bb_hp": 0, "so": 0,
        "sb": null, "cs": null, "sh": null, "sf": null, "e": null
      },
      "pitching": {
        "outs": 0, "bf": null, "h": null, "hr": null,
        "bb": null, "hp": null, "so": 0, "r": null, "er": null
      },
      "not_recorded": [
        "batting.b2", "batting.b3", "batting.hr", "batting.r", "batting.rbi",
        "batting.bb", "batting.hp", "batting.sb", "batting.cs", "batting.sh",
        "batting.sf", "batting.e",
        "pitching.bf", "pitching.h", "pitching.hr", "pitching.bb", "pitching.hp",
        "pitching.r", "pitching.er"
      ]
    },
    "style": {
      "algorithm_version": "tm.v1",
      "positioning_notice_code": "template_style_comparison_notice",
      "tracks": [
        {
          "side": "batter",
          "outcome": "insufficient_sample",
          "sample_actual": 4,
          "sample_required": 20,
          "sample_unit": "pa",
          "cohort_size": 0,
          "ref_pool_size": 0,
          "display_name": null,
          "name_visible": false,
          "ref_source": null,
          "ref_data_season": null,
          "pool_tier": null,
          "similarity": null,
          "closest_dimensions": [],
          "style_code": "growth_sta_con",
          "top_growth_attributes": ["STA", "CON"],
          "evidence_stats": ["games_appeared", "batting.h", "batting.ab"]
        }
      ]
    }
  }
  ```
  - `is_updated`：`version > 1` 時為 `true`，前端可標示「本報告因賽後紀錄修訂已於 `{generated_at}` 更新」。
  - `curve`、`top_growth_games`、`mvp_games`、`milestone_badges`、`challenge_badges` 皆附 `opponent`（僅限本人實際出賽場次的對手隊名，未出賽場次為 `null`）。
  - 報告內容以比賽日（`game_date`）為準，不納入會隨重建變動的 `awarded_at`（`awarded_at` 欄位保留為 `null` 以維持相容），且 `curve[].data_version` 不納入報告內容雜湊，確保只改版本號或清空衍生表全季重跑皆不產生多餘版本。
  - `reality_stats` 凡列於 `not_recorded` 的欄位一律為 `null`，前端須顯示「本聯盟未記錄」而不可顯示為 `0`。
  - `highlights.mvp_observable === false` 時，前端不可顯示「0 次 MVP」，應改顯示「本聯盟未記錄」或隱藏。

---

## 3. 所有代碼完整值域與建議中文對照

### 3.1 封季檢查 `blockers[].code`（存在即擋住封季，回 `409 season_close_blocked`）

| 代碼 | 建議中文說明 |
|---|---|
| `reopened_games` | 仍有已重開尚未重新定稿的比賽 |
| `open_jobs` | 仍有待處理或執行中的結算工作 |
| `unsettled_final_games` | 仍有已定稿尚未結算，或曾結算後改為作廢／取消但尚未掃描同步的比賽 |
| `lagging_characters` | 仍有已確認角色尚未跟上最新結算進度 |

### 3.2 封季檢查 `exceptions[].code`（可逐項確認後封季）

| 代碼 | 建議中文說明 |
|---|---|
| `unfinished_games` | 仍有未開打（`scheduled`）、進行中（`in_progress`）或延賽（`postponed`）的場次（提醒：其中可能包含曾已結算、之後改期為延賽的比賽） |
| `failed_jobs` | 仍有失敗的結算工作 |
| `needs_review_jobs` | 仍有待人工檢視的結算工作 |
| `draft_characters` | 仍有尚未確認創角的草稿角色（封季時將一併封存） |

### 3.3 年度報告 `status` 與 `trigger_reason`

| 欄位 | 代碼 | 建議中文說明 |
|---|---|---|
| `status` | `ready` | 報告已就緒（HTTP 200） |
| `status` | `pending` | 報告產製中，請稍候重試（HTTP 202） |
| `trigger_reason` | `season_closed` | 封季首度產製 |
| `trigger_reason` | `game_revised` | 賽後比賽修訂或補登觸發更新 |
| `trigger_reason` | `character_replayed` | 角色重播觸發更新 |
| `trigger_reason` | `reconcile` | 系統對帳觸發更新 |

> 註：參照池變動不會自動觸發重產報告，因此值域不含 `template_refreshed`；授權下架／過期／撤權只靠讀取當下即時隱藏姓名並降級為原創風格。

### 3.4 模板比對與風格代碼

| 欄位 | 代碼 | 建議中文說明 |
|---|---|---|
| `side` | `batter` / `pitcher` | 打者面 / 投手面（二刀流同時產出兩筆） |
| `outcome` | `matched` | 命中模板（`name_visible === true` 時才顯示 `display_name`） |
| `outcome` | `unique` | 獨特型球風（最高相似度 < 0.80，改顯示原創風格） |
| `outcome` | `insufficient_sample` | 本季樣本數未達門檻（打者 < 20 PA 或投手 < 30 出局數），仍呈現球季事實與原創風格代碼 |
| `outcome` | `original_style` | 無可用參照資料、樣本／維度不足或授權撤下，呈現原創風格描述 |
| `outcome` | `season_facts_only` | 尚無明顯屬性成長，呈現球季事實摘要 |
| `pool_tier` | `base` / `expanded` | 基礎參照池 / 擴充參照池（綜合百分位達聯盟前 5% 時啟用） |
| `closest_dimensions`（打者） | `slg` / `contact_proxy` / `bb_rate` / `sb_rate` | 長打火力 / 擊球掌握 / 選球耐心 / 壘間侵略性 |
| `closest_dimensions`（投手） | `so_rate` / `bb_hp_rate` / `h_rate` / `outs_per_app` | 三振壓制 / 控球穩定 / 壓制安打 / 吃局續航 |
| `style_code` | `growth_<a1>_<a2>` / `growth_<a1>` / `season_facts_only` | 依本季成長最多的前兩項（或單項）屬性組合（如 `growth_con_eye`），皆零成長則為 `season_facts_only` |
| `positioning_notice_code` | `template_style_comparison_notice` | **必須使用規格 §5.4 第 5 點原文**：「模板為系統依公開統計資料所做的風格比對，非該球員本人參與或授權，與其所屬球團無關。」 |

### 3.5 風格依據代碼（`style.tracks[].evidence_stats`）完整值域與本次變動

`evidence_stats` 依 track 的 `side`（`batter` / `pitcher`）分別對應，且僅輸出**聯盟有記錄（不在 `not_recorded`）且本人實際數值 > 0** 的欄位（`pitching_appearances == 0` 時絕不列任何投球欄位；`batting.pa == 0` 時絕不列任何打擊欄位；`DEF` 與打者 `ARM` 目前無對應正向計數欄位，過濾後為空陣列時前端僅顯示風格描述、不列數字）。

> **給前端（BL14b）的代碼白名單變動提醒（共 16 個代碼）**：
> - **前次新增（4 個）**：`pitching_appearances`（取值 `reality_stats.pitching_appearances`）、`batting.b3`、`batting.sh`、`batting.sf`。
> - **前次移除（2 個）**：`batting.e`（失誤數與守備成長語意相反）、`batting.position_codes`（非數值欄位）。
> - **本次（小修 2）移除（2 個）**：`pitching.bb`、`pitching.h`（四壞與被安打數字越大代表控球越差，與 `CTL` 成長語意相反；`CTL` 改為只列 `pitching.bf` 作為樣本量依據）。白名單總數由 18 個減為 **16 個**，前端 `EVIDENCE_STATS` 與對照測試須同步移除此兩項。

| 代碼 | 適用 track | 對應屬性 | `reality_stats` 取值路徑 | 建議中文與格式 | 狀態 |
|---|---|---|---|---|---|
| `games_appeared` | `batter` | `STA` | `games_appeared` | `出賽 {n} 場` | 既有 |
| `pitching_appearances` | `pitcher` | `STA` | `pitching_appearances` | `投球出賽 {n} 場` | 新增 |
| `batting.h` | `batter` | `CON` | `batting.h` | `安打 {n}` | 既有 |
| `batting.ab` | `batter` | `CON` | `batting.ab` | `打數 {n}` | 既有 |
| `batting.b2` | `batter` | `POW` | `batting.b2` | `二壘安打 {n}` | 既有 |
| `batting.b3` | `batter` | `POW` | `batting.b3` | `三壘安打 {n}` | 新增 |
| `batting.hr` | `batter` | `POW` | `batting.hr` | `全壘打 {n}` | 既有 |
| `batting.rbi` | `batter` | `POW` | `batting.rbi` | `打點 {n}` | 既有 |
| `batting.bb` | `batter` | `EYE` | `batting.bb` | `四壞保送 {n}` | 既有 |
| `batting.bb_hp` | `batter` | `EYE` | `batting.bb_hp` | `四壞＋觸身 {n}` | 既有 |
| `batting.sb` | `batter` | `SPD` | `batting.sb` | `盜壘成功 {n}` | 既有 |
| `batting.sh` | `batter` | `STA` | `batting.sh` | `犧牲觸擊 {n}` | 新增 |
| `batting.sf` | `batter` | `STA` | `batting.sf` | `高飛犧牲打 {n}` | 新增 |
| `pitching.outs` | `pitcher` | `STA` | `pitching.outs`（除以 3 轉局數） | `投球局數 {ip}` | 既有 |
| `pitching.bf` | `pitcher` | `CTL` | `pitching.bf` | `面對打席 {n}` | 既有 |
| `pitching.so` | `pitcher` | `ARM` | `pitching.so` | `奪三振 {n}` | 既有 |

### 3.6 錯誤碼

| HTTP | `code` | 意義 |
|---|---|---|
| `422` | `idempotency_key_required` / `invalid_idempotency_key` | 缺少、空白或超過 200 字元的 `Idempotency-Key`（其餘 schema 檢核錯如空白原因、未知代碼、`count=0`、多餘欄位亦回 `422`） |
| `409` | `season_close_blocked` | 封季檢查仍有擋住項目（回應含最新 `check`） |
| `409` | `close_check_stale` | 送出的 `accepted_exceptions` 與鎖定後當下檢查結果不符，須重新 `close-check`（回應含最新 `check`） |
| `409` | `season_already_closed` | 該賽季已經封季 |
| `409` | `season_closed` | 該賽季已封季，不可再創角或修改草稿 |
| `409` | `season_not_closed` | 該賽季尚未封季，尚無年度報告 |
| `409` | `character_not_confirmed` | 角色封存時仍為未確認草稿，無年度報告 |
| `409` | `character_archived` | 封存角色不可修改挑戰（`PUT /challenge`） |
| `409` | `idempotency_conflict` | 同 `Idempotency-Key` 帶入不同封季內容 |
| `503` | `busy` | 等鎖逾時（附 `Retry-After` 標頭，可重試） |

---

## 4. 封季流程與封季後行為

1. **封季前檢查**：管理員呼叫 `GET /admin/seasons/{season_id}/close-check`。
2. **處理擋住項目**：若有 `blockers`（含重開比賽、待辦／執行中工作、未結算之定稿比賽、曾結算後改作廢／取消尚未掃描同步的比賽、角色版本落後），須先排除並等 worker 掃描結算完成。
3. **確認例外並封季**：若有 `exceptions`，前端顯示每項代碼與計數（`unfinished_games` 可展開公開賽程明細；草稿僅顯示計數）由管理員逐項確認、填寫原因，送出 `POST /admin/seasons/{season_id}/close`（帶 `Idempotency-Key`）。
4. **原子鎖定與封存**：單一交易內依序取 `advisory_xact_lock` → `games FOR SHARE` → `life_characters FOR UPDATE`，重跑檢查確保與並發重開／定稿／創角結果一致；通過後將該季 `active` 與 `draft` 角色轉為 `archived`，寫入 `life_season_closures`、建立一筆 `reconcile` 工作與 `life_audit`。
5. **非同步產出報告**：worker 執行 `reconcile` 對所有已確認封存角色整季重播：
   - 傳入 `season_closed_at` 給挑戰推導函式，由推導函式產生未結算挑戰的 `archived` / `season_archived`。
   - 分批（50 角色／批）從 `life_game_results`、`life_character_state`、`life_badges` 彙總產出報告（不載入全季 `life_events`）；內容雜湊排除 `curve[].data_version` 且不含 `awarded_at`，僅實際內容變動時才寫入新版本（`v2+`），舊版本完整保留。
   - 封季後不凍結修訂：舊季改判／作廢／補登會觸發舊季報告產生新版本，且完全不影響新一季角色的任何資料。
6. **封存角色玩家端權限**：可讀卡片、徽章、狀態、年度報告，置頂仍可修改；`PUT /challenge` 回 `409 character_archived`；該季不可再創角（`/me.player.can_create === false`、`POST /characters` 回 `409 season_closed`）；新賽季創角不受影響。

---

## 5. 模板比對與姓名顯示授權（S01）

- 參照資料存於全域表 `life_ref_players`（**M1 正式環境為空表，不匯入任何真實球員資料**；App 中無任何寫入參照池的端點）。
- 參照球員的百分位嚴格依「**同一 `data_season`、同一 `player_type`**」分組計算（該組須 >= 10 名有效樣本才參與比對，不跨季混算）。
- 讀取 `GET /characters/{id}/summary` 當下，對每個 `outcome === "matched"` 軌道依 `ref_player_id` 即時檢查 `life_ref_players` 四項條件：
  1. `enabled === true`
  2. `taken_down_at IS NULL`
  3. `expires_at IS NULL` 或 `expires_at > now`
  4. `"personal_view" in allowed_uses`
- 任一條件不符時，讀取回應立即隱藏姓名（`display_name: null`、`name_visible: false`、清空相似度與維度）並降級為 `original_style`（保留原創風格代碼與依據欄位）；參照池變動不自動觸發重產報告，直到後續因其他原因重產時才會換掉儲存的命中結果。

---

## 6. Migration `20261219_0022` 上線與回退

- **檔案**：[20261219_0022_life_season_closure_summaries.py](file:///Users/kris/statscenter/backend/app/migrations/versions/20261219_0022_life_season_closure_summaries.py)（`down_revision = "20261219_0021"`）。
- **內容**：
  - 升級前自動清理 BL13a 時期可能遺留的 `life_game_results.revision = 'null'::jsonb` 為 SQL `NULL`（同時 [20261219_0021](file:///Users/kris/statscenter/backend/app/migrations/versions/20261219_0021_life_milestones_challenges_badges.py) 降版亦已防禦非 object JSONB）。
  - `life_challenge_results` 新增可空外鍵 `waiting_game_id`、`waiting_opponent_team_id`。
  - 新增 `life_season_closures`、`life_season_summaries`（`batch_id ON DELETE SET NULL`）、`life_ref_players`（全域無 `league_id`、空表）；三張表全數啟用 RLS 且零 policy。
- **上線建議**：於非比賽時段執行並設定 `SET lock_timeout = '5s'`（外鍵建立會短暫對相關表取鎖）。
- **回退方式**：`alembic downgrade 20261219_0021`。
  > **警告（降版前必先備份與封存角色後果）**：
  > 1. 降版將永久刪除 `life_season_closures`（封季決定、操作者、原因、例外清單）、`life_season_summaries`（報告版本歷史）與 `life_ref_players`（授權參照資料）。降版前務必先備份此三張表。
  > 2. **回退後原已被封季的 `life_characters` 仍維持 `status='archived'`，但不再有對應的 `life_season_closures` 紀錄**：
  >    - 玩家呼叫 `GET /summary` 會回 `409 season_not_closed`；
  >    - 同季仍不可重新創角（`409 character_locked`）；
  >    - `close-check` 會顯示 `already_closed=false`、`can_close=true`；
  >    - 僅靠重播在未封季狀態下**不會**自動產生年度報告。
  > 3. **復原處理方式**：重新升級回 `20261219_0022` 後，必須先匯回先前備份的 `life_season_closures`（或由管理員重新執行封季），再執行 worker 重播／對帳才會重新產出年度球探報告。

---

## 7. 效能與查詢次數實測

- **30 角色 × 20 場未封季單筆結算**（對照 BL13a 基準 `42 queries / 303.8ms`）：**`43 queries / ~372ms`**。
- **端點固定查詢次數（獨立新 session、含認證）**：
  - `GET /life/admin/seasons/{season_id}/close-check`：**8 次**
  - `POST /life/admin/seasons/{season_id}/close`：**19 次**
  - `GET /life/characters`：**6 次**（不隨歷代賽季數增加）
  - `GET /life/characters/{character_id}/summary`：**8–9 次**（未命中參照池或 202 時 **8 次**；有命中參照球員須即時驗授權時 **9 次**）

---

## 8. 已知限制（M1）

1. **試辦預設開關下無法進行模板比對（細節 10）**：
   - 在試辦預設開關下，打者 4 維度中僅 `contact_proxy` 可算、投手 4 維度中僅 `outs_per_app` 可算，均低於規格 §15.2 至少 3 個共同維度的門檻；因此即使匯入參照池，試辦聯盟一律呈現原創風格（`original_style`）或球季事實（`season_facts_only`）。
   - 若未來要啟用模板比對：**打者面**至少須開啟 `batting_extra_base`、`batting_bb_separate`、`batting_steals` 其中兩項（搭配已開啟的 `batting_core`）；**投手面**須開啟 `pitching_bf_control`（搭配已開啟的 `pitching_core`），且同季有效樣本與該資料季同類型參照池皆達 >= 10 人。
2. **參照池預設為空**：M1 正式環境不匯入真實球員資料，待法務與授權確認後再由維運匯入 `life_ref_players`。
3. **「獨特型（`unique`）」出現率極低（細節 9）**：因百分位向量皆為非負值，餘弦相似度普遍偏高（實測隨機 400 筆完整打者中位數約 `0.966`），低於 `0.80` 的比例極低；此為規格 §15.2 餘弦公式本身之數學特性。
4. **大量角色報告寫入為逐角色查詢（細節 6）**：報告產生時不載入 `life_events`，但寫入階段每個角色須做 3 次查詢（取鎖、讀最新版、寫入；300 角色約 950 次、約 247 ms），且當參照池非空時每次封季後結算皆載入同季同儕卡片；將於 BL16 壓測驗證大規模表現。
5. **封季時等待中挑戰於封季後仍可能改判（細節 11）**：封季時處於 `waiting_previous` 的選擇會由推導函式標為 `archived`（`season_archived`）；因封季後不凍結修訂，若先前阻擋的比賽於封季後定稿，該挑戰仍可能被重新推導為 `achieved` 或 `not_achieved`，前端文案須能自然處理此變化。
6. **不提供取消封季與分享圖匯出**：M1 封季為單向操作，且僅提供個人端 JSON 報告。
