# handoff/bl12 — BL12 修訂重播與規則版本逐場生效

本任務實作 `BASEBALL_LIFE_DESIGN.md` §9（§9.1 規則版本逐場生效、§9.2 修訂重播完整情境與修訂前後差額），並新增 migration `20261219_0020_life_card_ruleset`。

## 1. 情境對照表（§9.1 與 §9.2）

| 編號／類別 | 情境說明 | 測試名稱 | 驗證結果 |
|---|---|---|---|
| §9.1 單調生效時間與早於 v1 | `create_ruleset_version` 拒收早於最新版之 `effective_at`（簽名不變）；早於 v1 生效的比賽仍用 v1；規格算例 45.51 → 44.47 逐位不變 | `test_life_bl12.py::test_ruleset_monotonic_effective_at_and_early_game_uses_v1` | PASS（含全季重跑比對） |
| §9.1 季中建 v2 與新舊版改判 | 季中建立 v2 開啟盜壘：舊比賽維持 v1 與舊 `not_recorded`、新比賽用 v2；改判舊場仍用 v1、改判新場仍用 v2 | `test_life_bl12.py::test_mid_season_v2_enables_steals_old_vs_new_games_and_revisions` | PASS（含全季重跑比對） |
| §9.1 引擎逐場參數 | 引擎 `params_by_game` 逐場切換參數（`hit_gain` 0.80 → 1.20、`r1.v1` → `r1.v2`），跨場屬性、高點與觀察窗延續 | `test_life_bl12.py::test_engine_per_game_params_carries_cross_game_state` | PASS（含全季重跑比對） |
| §9.1 同日新舊版交界 | 兩版皆開可信開賽時間與雙重賽順序，同日中午切版：上午歸 v1、下午歸 v2，依開賽時間排序 | `test_life_bl12.py::test_same_day_ruleset_boundary_with_reliable_start_time` | PASS（含全季重跑比對） |
| §9.1 反例 A | `reliable_start_time` 維持開，同日中午切換 `reliable_doubleheader_order` → 同日兩場分屬兩版且排序開關相反，整組退回 `(game_date, game_id)`（聚合、列表與 `/me` 一致） | `test_life_bl12.py::test_counterexample_a_same_day_doubleheader_switch_flipped` | PASS（含全季重跑比對） |
| §9.1 反例 B | 同日中午把 `reliable_start_time` 由開改關 → 上午歸 v1（開）、下午歸 v2（關），整組退回 `(game_date, game_id)`（聚合、列表與 `/me` 一致） | `test_life_bl12.py::test_counterexample_b_same_day_reliable_start_time_turned_off` | PASS（含全季重跑比對） |
| §9.1 反例 C | 同日中午把 `reliable_start_time` 由關改開（並開雙重賽與盜壘）→ 當天當日版為 v1，故當天上午與下午仍歸 v1；隔天 00:00 起歸 v2 | `test_life_bl12.py::test_counterexample_c_same_day_reliable_start_time_turned_on_afternoon_stays_old_version` | PASS（含全季重跑比對） |
| §9.2 #1 重開／再定稿／作廢 | 重開轉 `revising` 保留快照、再定稿重算並對照重開前快照產出差額、作廢轉 `cancelled` 移除貢獻並重算後續近五場／一致性／高點，新場次不再改寫已取消卡雜湊 | `test_life_bl12.py::test_scenario_1_reopen_refinalize_void_cascades_consistency_and_peaks` | PASS（含全季重跑比對） |
| §9.2 #2 改名單（新舊聯集） | 球員甲被移出、球員乙被加入：甲卡轉 `cancelled` + `removed_from_game`（保留 `pinned`/`seen_at`、舊事件標 `superseded_at`、移除貢獻）；乙產生新卡 | `test_life_bl12.py::test_scenario_2_roster_change_remove_and_add_union_replay` | PASS（含全季重跑比對） |
| §9.2 #3 補登舊場與 D02 | 先結算較晚場與雙重賽第 2 場，後補舊場與同日第 1 場 → 全季依實際先後重播，下游卡帶 `upstream_replayed` 差額 | `test_life_bl12.py::test_scenario_3_backfill_older_game_and_d02_reverse_doubleheader` | PASS（含全季重跑比對） |
| §9.2 #4 轉隊、同日兩隊與幽靈綁定 | 季中轉隊（`inactive`/`active` 跨隊歸人）、同日分別代表兩隊出賽、幽靈球員後續經改判或 `reconcile` 綁定補算 | `test_life_bl12.py::test_scenario_4_transfer_same_day_two_teams_and_ghost_binding` | PASS（含全季重跑比對） |
| §9.2 #5 創角前改判 | 創角前比賽有卡不計屬性（`before_activation`），改判後更新快照與版本仍不計屬性 | `test_life_bl12.py::test_scenario_5_pre_activation_game_revised_still_skips_growth` | PASS（含全季重跑比對） |
| §9.2 #6 D03 與並發 | 舊工作晚回來不覆蓋已移出名單的新批次（`discarded_stale`）；兩 worker 並發處理同角色不拋例外；改判與 `PATCH pinned`/`preferences` 並行雙方保留 | `test_life_bl12.py::test_scenario_6_d03_stale_worker_concurrent_workers_and_prefs` | PASS（雙連線含鎖與語句逾時） |
| §9.2 #7 增量與全季重跑一致 | 共用函式 `assert_incremental_matches_full_replay` 於上述每個情境比對增量重播與清空六張衍生表全季重跑逐欄相同，並驗證有效事件合計等於卡片增量 | `test_life_bl12.py::assert_incremental_matches_full_replay` | 全部情境 PASS |
| §9.2 #8 修訂前後差額 API | 單張卡回傳 `revision`（`revised_at`/`reason`/`previous_data_version`/`previous_after_attrs`/`after_diffs`）、列表回傳 `revised`/`revised_at`；冪等重跑不更動 `revised_at` | `test_life_bl12.py::test_scenario_8_revision_diff_api_fields_and_idempotent_rerun` | PASS |
| Migration 0020 | 空庫升到 `head` + `compare_metadata` 零差異；0019 帶資料升 0020 回填各自 `batch.ruleset_id` → 降版 0019 → 再升 0020 | `test_life_bl12_migration.py`（2 項） | PASS |

## 2. 規則版本行為說明與例子（§9.1）

### 二段歸屬演算法（`rulesets.resolve_game_ruleset`）
1. 先找出 `effective_at <= local(game_date, 00:00)`（聯盟時區）的最新一版，稱為**當日版 `v_day`**（若早於第 1 版則取第 1 版）。
2. 唯有 `v_day` 的 `reliable_start_time == complete` 且該場 `start_time` 非空時，才改用 `local(game_date, start_time)` 再取一次最新版 `v_exact`；否則直接採用 `v_day`。

### 同日排序（聚合層與卡片 API 一致）
- 同日分組（本人當日所有 `final` 場次 ∪ 本人當場球隊當日所有 `final` 場次，非 `final` 不進分組）中，**每一場**各自歸屬的版本都必須同時滿足 `reliable_start_time == complete` 與 `reliable_doubleheader_order == complete`，且分組內全部場次的 `start_time` 非空且互異，才依開賽時間排序；否則整組退回 `(game_date, game_id)` 並標示 `ordering_reliable = False`。

### 範例
- **季中開盜壘**：v1（04-01）未開 `batting_steals`，4/05 場次以 v1 結算（`ruleset_version=1`，`batting.sb` 列於 `not_recorded`）。管理員於 4/10 12:00 建立 v2 開啟 `batting_steals`。4/15 場次以 v2 結算（`ruleset_version=2`，盜壘計分且不列於 `not_recorded`）。日後若改判 4/05 舊場，仍以 v1 重算；改判 4/15 新場仍以 v2 重算。
- **同日中午由關改開 `reliable_start_time`（反例 C）**：4/10 00:00 的當日版仍是 v1（開關關），因此 4/10 15:00 的比賽仍歸 v1；4/11 00:00 起當日版為 v2，4/11 的比賽才開始用 v2 與開賽時間排序。
- **版本生效時間單調性**：`rulesets.create_ruleset_version` 簽名維持不變（與 BL15 相容）；同聯盟同 `code` 已有版本時，新版本的 `effective_at` 不可早於最新一版，否則丟出 `ValueError`。

## 3. 新增的卡片 API 回應欄位（向下相容，既有欄位不變）

### `CardSummaryOut`（`GET /life/characters/{id}/games` 與 `GET /life/me.latest_card`）
- `ruleset_version: int | None = None`：已結算卡片使用的規則集版次（如 `1`、`2`）；非 `ready` 時為 `null`。
- `revised: bool = False`：此卡片是否曾經歷修訂重算（有修訂紀錄時為 `true`）。
- `revised_at: datetime | None = None`：最近一次修訂重算時間（UTC ISO-8601）；未曾修訂或 `pending` 時為 `null`。

### `CardDetailOut`（`GET /life/characters/{id}/games/{game_id}`）
- `ruleset_version: int | None = None`：該場卡片使用的規則集版次（非 `ready` 時為 `null`）。
- `revision: CardRevisionOut | None = None`：未曾修訂或 `pending` 時為 `null`；曾修訂時為：
  ```json
  {
    "revised_at": "2026-04-05T10:15:00Z",
    "reason": "game_revised",
    "previous_data_version": 1,
    "previous_after_attrs": {
      "POW": "34.39", "CON": "45.51", "EYE": "37.39", "SPD": "32.30",
      "DEF": "30.30", "ARM": "30.24", "CTL": "30.24", "STA": "32.52"
    },
    "after_diffs": {
      "POW": "0.00", "CON": "-1.04", "EYE": "0.00", "SPD": "0.00",
      "DEF": "0.00", "ARM": "0.00", "CTL": "0.00", "STA": "0.00"
    }
  }
  ```
  - `reason` 值域：`"game_revised"`（該場改判重定稿）、`"game_void"`（該場作廢）、`"removed_from_game"`（球員自該場名單移除）、`"upstream_replayed"`（先前場次變動或補登連帶重播）、`"ruleset_changed"`（規則版本歸屬變更）。
  - 經歷「`ready` → 重開 `revising` → 再定稿 `ready`」時，差額自動對照重開前最近一次 `ready` 快照，不會誤與重開期間比較。

## 4. 效能對照（對照 BL10 基準）

| 項目 | BL10 基準 | BL12 實測 | 說明 |
|---|---|---|---|
| 30 角色 × 20 場結算（`batch_games=10`） | 37 次查詢、約 336–341 ms | 38 次查詢、339.0 ms | 多 1 次為新聯盟首次執行時預查 `list_ruleset_versions`；已有規則集之日常工作不增加額外查詢，耗時無退步 |
| 卡片列表 `GET /games`（`use_time=False`） | 6 次（`limit=1` 與 `limit=20` 相同） | 7 次（`limit=1` 與 `limit=20` 相同） | 固定常數，不隨頁數或張數成長（多 1 次查詢聯盟規則集版本清單，通常 1–5 列） |
| 卡片列表 `GET /games`（`use_time=True`） | 6 次（`limit=1` 與 `limit=20` 相同） | 7 次（`limit=1` 與 `limit=20` 相同） | 逐場版本時間開關直接於單支 SQL CTE 內完成，查詢次數仍固定 |

## 5. Migration 與回退方法

- **Migration**：`backend/app/migrations/versions/20261219_0020_life_card_ruleset.py`（`down_revision = "20261219_0019"`）。
- **上線內容**：僅在 `life_game_results` 新增可空 `ruleset_id BIGINT REFERENCES life_rulesets(id)`，並以 `life_batches.ruleset_id` 回填既有卡片；不動核心表與其他 `life_` 表。上線前建議於非比賽時段設 `lock_timeout` 執行（建立外鍵會對 `life_rulesets` 與 `life_game_results` 短暫取鎖）。
- **回退**：
  ```bash
  alembic downgrade 20261219_0019
  ```
  僅移除 `life_game_results.ruleset_id` 欄位；不刪除任何卡片、`pinned`/`seen_at`、事件或核心資料。

## 6. 已知限制

- 若記錄員直接修正歷史出賽名單或將幽靈列綁定至正式球員且未透過重開／再定稿遞增 `games.data_version`，該異動會由定期 `reconcile` 工作（預設每小時）補齊，非即時觸發。
- 修訂前後差額（`revision`）屬增量修訂中繼紀錄，若管理員清空衍生表整季從頭重算，歷史修訂差額不會自動重建（與 `pinned`／`seen_at` 相同）。
- BL13a（migration `20261219_0021`）已接上里程碑、挑戰與徽章，並將卡片修訂中繼資料由 `detail._revision` 搬移至獨立欄位 `life_game_results.revision`、新增 `revision.reason = "game_reopened"` 與 `revision.previous_stats`（詳見 `handoff/bl13a/README.md`）；封季報告（BL14）仍不在此範圍內。
