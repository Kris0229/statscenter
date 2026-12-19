# BL16 — 野球人生 M1 歷史試算、整合壓測、復原演練與准入評審報告

> 任務依據：`handoff/BASEBALL_LIFE_DESIGN.md` §7.4、§13；`BASEBALL_LIFE_SPEC_v1.2.md` §9.2、§17.1、§17.2、§18。
> 測試原則：**零修改產品程式碼**（`backend/app/`、`frontend/src/`、migration、既有測試皆未動），所有壓測與演練均在獨立唯一名稱暫存庫（`statscenter_bl16_*`）、無 `.env` 暫存目錄、`STORAGE_BACKEND=local` 下以真實行程執行，結束即清理。

---

## 1. 執行摘要與准入評審結論（SPEC §17.2 & §18）

### 1.1 指標實測對照總表

| 驗收項目 | 目標門檻 | 實測結果 | 判定 | 備註 |
|---|---|---|---|---|
| 合成一季完整流程（影子試算替代） | §18 影子試算需至少一季獲准之真實歷史資料 | 合成 20 場×30 人×36 角色全流程通過（360 卡、108 徽章、20 挑戰、36 報告）；**不作平衡結論** | **未滿足真實資料條件** | 正式試辦前須以核准之真實歷史資料補跑，或由 Kris 明確豁免並記錄（見 §2.2） |
| 定稿延遲增幅（交錯 A/B、每組 210 樣本、B 並行跑 Worker） | p95 增幅 ≤ +10% | 組 A p95 `10.75ms`〔95% CI 10.47–10.97〕；組 B p95 `11.47ms`〔11.19–12.07〕；增幅 **`+6.76%`**（95% Bootstrap CI **`[+2.79%, +13.85%]`**） | **無法判定（`inconclusive`）** | 95% CI 橫跨 10% 門檻；點估計雖低於 10%，但本機無法以 95% 信心判定達標，須於 Render＋Supabase 預備環境複測（見 §3.1） |
| 100 並行回顧讀取（單一 uvicorn、產品預設連線池） | p95 < 1,000ms、0 錯誤 | **100 並行**：3 輪 **300/300 全部逾時**（`QueuePool limit of size 5 overflow 10 reached, timeout 30.00`）；同環境 20 並行 p95 `86.46ms`、35 並行 p95 `160.05ms`（審查另實測 45/60/80 並行全 200，且**野球人生關閉打核心端點 100 並行同樣死鎖**） | **未達標（既有全站核心缺陷）** | 非野球人生造成，屬既有全站連線池過小（5+10）在高併發下飢餓死鎖；不阻擋小規模試辦但建議試辦前調高連線池並縮短 `pool_timeout`（見 §3.2、§8 #1） |
| 定稿到個人結果出現延遲（排程 `--once`） | 95% ≤ 2 分鐘（120s） | 本機 20 場積壓 1 輪清完 `2.35s`；推算下限：每 1 分鐘 p95 `59.35s`（可達標）；每 2 分鐘 p95 `116.35s`（僅 3.6s 餘裕，雲端極易超標）；每 5 分鐘 p95 `287.35s`（不達標） | **須採每 1 分鐘排程（待 Render 實測冷啟動）** | 59s 僅為本機下限，不含 Render 容器冷啟動與 Supabase 網路延遲；1000 角色初算需 3 輪將超過 2 分鐘（見 §3.3、§4.1） |
| 記憶體峰值 RSS（組 B：API 與 Worker 分別對照） | 各行程 < 400 MB | API 行程 `135.78 MB`〔135.69–136.62〕；Worker `--once` `120.64 MB`〔120.52–120.67〕（1000 角色重算 `131.86 MB`） | **達標（本機）** | 兩者分屬獨立服務／排程，分別對照 400 MB；**Worker 絕不可放進 Web 容器**（見 §3.4） |
| 記憶體峰值 RSS（組 C：含 T31 真實 Chromium 戰報產圖） | < 400 MB（對照 Render 512 MB） | 本機 macOS API 行程樹 RSS 加總 `632.80 MB`〔630.27–639.16〕（API `137.05 MB` + Chromium 子行程） | **既有 T31 風險（待查 Render 曲線）** | macOS RSS 加總會重複計算共用記憶體頁、屬偏高上限；T31 風險**今日正式環境已存在**，須先看 Render Web 儀表板實際曲線（見 §3.4 與 §8 缺陷 #2） |
| 300 / 1000 角色封季持鎖與重算 | 不長鎖核心表、重算可完成 | 300 角色封季 `7.22ms`（擋定稿 `6.03ms`）、重算 `426.15ms` / 967 SQL；1000 角色封季 `11.18ms`（擋定稿 `9.62ms`）、重算 `791.31ms` / 3,109 SQL / `131.86 MB` | **達標（千角有規模注意事項）** | 1000 角色初算在預設 `max_jobs=1000` 需 3 輪清完，每 1 分鐘排程下初期約 3 分鐘才全部出現（見 §4.1） |
| 3 分鐘多連線並發壓測＋破壞自我驗證 | 0 未預期錯誤、0 死結、主動不變量全過且可抓錯 | 實測 `185.14s`：雙 Worker `2,687` 輪、比賽翻轉 `1,987` 次、封季前創角 `4` 名、封季後對 8 名保留未創角球員嘗試創角被產品 `check_can_create` 擋下 **`72,103` 次**（`0` 名新增）、封季 `1` 成功／`5` 擋下／`610` 已封季；**0 錯誤、0 死結、10/10 不變量全過**；20s 破壞自測停用檢查立即抓到 `8` 筆違規（`sabotage_caught=true`） | **達標** | 詳見 §4.3（明分 4 項 DB 唯一鍵保證 vs 6 項主動驗證） |
| 新舊季並存並發隔離 | 舊季修訂不影響新季結算 | 舊季修訂至報告 v4、新季 30 卡逐位不變、0 報告、0 錯誤 | **達標** | 詳見 §4.4 |
| 驗收矩陣（§17.1 11 項 M1 + §9.2 7 列） | 100% 對應自動化測試且全綠 | 全部 18 列已對應既有測試＋新增 4 項測試（`test_life_bl16_acceptance.py`），後端全套 `705 passed, 0 failed` | **達標** | 詳見 §5 |
| 四項復原與 0022→0017 真實 CLI 降版還原演練 | 全部通過、7 不可重算表與報告歷史逐列一致、核心表無損、開關防呆有效 | 4/4 `all_passed=True`；演練 3 以止血前置（`LIFE_ENABLED=false`）執行 `rollback_0022_to_0017.sh`，反向驗證未設開關／漏列聯盟皆非 0 退出，臨時帶開關重播後 7 表＋多版報告歷史＋7 個 sequence＋12 核心表資料與 DDL 全數無損 | **達標** | 詳見 §6 |
| 告警盤點與日誌隱私稽核（§17.2 #3） | 5 項告警到位、日誌無私人內容 | 靜態 AST 盤點 `app/life/*.py` 全部 15 處 `logger.*` 0 敏感參數；INFO 等級異常與錯誤路徑動態實測 0 外洩；5 項告警中 **2 項缺專用代碼** | **部分達標（低風險缺口）** | 詳見 §7 |

### 1.2 准入評審總結（SPEC §18）

- **M1 小規模試辦已具備的放行條件**：
  1. §17.1 全部 11 項 M1 案例與 §9.2 全部 7 列皆有通過的自動化測試（後端全套 `705 passed, 0 failed`）。
  2. 權限隔離（P01、撤銷綁定、跨聯盟、管理員唯讀）已通過測試驗證。
  3. 衍生重建、單角色事故、O01（配合 `test_o01_*`）與 `0022→0017` 真實 CLI 備份／降版／升回／還原演練已實跑通過，且回退腳本 [rollback_0022_to_0017.sh](file:///Users/kris/statscenter/handoff/bl16/rollback_0022_to_0017.sh) 與本文件指令逐字一致。
- **M1 小規模試辦仍缺少／待決事項**：
  1. **真實歷史資料影子試算**（§18 前一階段放行條件）：目前僅有合成資料，須補跑或由 Kris 明確豁免並記錄。
  2. **100 並行讀取未達標**（既有全站 `app/db/session.py` 預設連線池 5+10 在約 100 並行時引發 30 秒死鎖，**野球人生關閉時核心端點同樣發生**）：單一小聯盟試辦觸發機率低、不阻擋試辦，但影響全站且修改成本低，建議試辦前調高連線池上限並縮短 `pool_timeout`（由 Kris 決定）。
  3. **定稿 p95 增幅 ≤ 10% 在本機為 `inconclusive`**（95% CI `[+2.79%, +13.85%]`）：須在 Render＋Supabase 預備環境複測。
  4. **無 Linux / Render 實機記憶體與排程冷啟動數據**：須在 Render 實測 Web 服務記憶體曲線與每 1 分鐘排程的冷啟動／月費。

---

## 2. 合成一季全流程試算與真實資料缺口（SPEC §18）

### 2.1 合成一季全流程執行紀錄（不作平衡結論）

來源檔案：[results_shadow_trial.json](file:///Users/kris/statscenter/handoff/bl16/results_shadow_trial.json)（腳本：[synth_data.py](file:///Users/kris/statscenter/handoff/bl16/synth_data.py) `--shadow-trial`，固定種子 `20261219`，零真實姓名／零真實聯盟資料）。

- **資料規模與流程驗證**：20 場正式賽 × 每場 30 名球員出賽 × 36 位已確認角色（4 種出身各 9 人、5 種流派依序輪流分配；1 場季中改判修訂；20 筆賽前挑戰選擇；24 名虛構姓名合成參照球員池；最後執行封季）。
- **產出統計**：初始結算工作 `57` 筆、單場改判後 `2` 筆、封季後 reconcile `1` 筆；有效卡片 `360` 張（每角色平均 10 場）、有效徽章 `108` 枚、挑戰結果（`achieved: 12`、`not_achieved: 6`、`archived: 2`）、年度球探報告 `36` 份（合成參照池配對成功 `33` 份）；最高單項屬性 `61.60`。
- **合成數據摘要（僅供流程檢核，不代表真實聯盟平衡）**：

| 出身（`origin_code`） | 角色數 | 平均總成長（平均 ~10 場） | 最小總成長 | 最大總成長 |
|---|---:|---:|---:|---:|
| `city`（城市球場） | 9 | `57.31` | `40.00` | `64.60` |
| `countryside`（鄉村紅土） | 9 | `55.92` | `49.26` | `67.52` |
| `amateur`（素人出身） | 9 | `55.58` | `50.96` | `60.66` |
| `prestige`（名校科班） | 9 | `53.98` | `47.13` | `60.53` |

> **嚴格限制聲明**：本試算每種出身僅 9 人、所有能力開關全開、且比賽成績由隨機分布合成，**不可作為各出身或流派「平衡」的結論**。事實上，每角色平均僅出賽約 10 場即成長約 `54–57` 點，若外推至規格 §2 預期的 15–20 場賽季將超過 `+60–90` 預期區間（主因之一為本試算開啟全部能力開關，與試辦預設不同），正式成長參數校準**必須以真實歷史資料為準**。

### 2.2 缺口聲明：尚未用真實歷史資料試算（SPEC §18）

- **現況**：本機無獲准使用的真實聯盟歷史資料，亦嚴格禁止連線正式環境或 Supabase 讀取真實資料；因此 §18「至少一季獲准的歷史資料」條件**尚未滿足**。
- **補做所需條件**：
  1. 取得聯盟管理員與 Kris 核准，匯出一季以上**去識別化（姓名與聯絡資料置換為代號）**之核心正式成績切片（`seasons / teams / players / season_rosters / games / game_innings / game_lineups / batting_lines / pitching_lines`）。
  2. 於獨立暫存 PostgreSQL 套用 migration 至 `20261219_0022`，以該聯盟實際能力開關與真實出賽頻率跑完 `worker --once`，檢視季末屬性分布、成長幅度與 `needs_review` 筆數後再由 Kris 核定 R1 參數。
  3. 若試辦前無法取得歷史切片，須由 Kris 明確書面豁免 §18 影子試算條件並記錄於試辦決議。

---

## 3. 基準壓測：交錯定稿增幅、100 並行讀取、排程與記憶體（SPEC §17.2）

### 3.1 定稿延遲增幅重測（交錯 A/B、每組 210 樣本、B 並行跑真實 Worker）

來源檔案：[results_finalize_ab.json](file:///Users/kris/statscenter/handoff/bl16/results_finalize_ab.json)（腳本：[bench_finalize_ab_and_reads100.py](file:///Users/kris/statscenter/handoff/bl16/bench_finalize_ab_and_reads100.py)；原 `results_bench_abc.json` 每組僅 20 樣本含冷啟動且定稿期間無並行 Worker，已廢棄不作增幅依據）。

- **量測設計**：
  - 獨立暫存庫與獨立真實 `uvicorn` 行程（port `18616` 給 A、`18617` 給 B，皆停用 T31 戰報產圖以單獨量測野球人生影響）。
  - 採 **AB / BA 交錯 3 個區塊（共 6 段）**，每段前 **5 次定稿為暖機丟棄**（例如首段暖機第 1 次冷啟動為 `51.8ms` / `48.1ms`，已完整排除），接著量測 **70 次正式定稿**，每組共 **`210` 個有效樣本**（全部 420 筆原始樣本保存於 `results_finalize_ab.json` 的 `raw_samples_ms`）。
  - **組 A**：`LIFE_ENABLED=false`，無角色，不跑 Worker。
  - **組 B**：`LIFE_ENABLED=true`、試辦名單與聯盟開關開啟、36 名活躍角色＋挑戰，且開跑前預先備有 5 場待結算比賽；**在每段 B 定稿期間，背景執行緒持續循環執行真實 `python -m app.life.worker --once` 子行程**（3 段期間實際完成 `3` 輪 `--once`、`0` 失敗）。
  - 以固定種子（`20261219`）進行 **5,000 次 Bootstrap 重抽樣**計算 95% 信賴區間。

| 指標 | 組 A（核心單獨，n=210） | 組 B（啟用遊戲＋並行 Worker，n=210） | B 相對 A 增幅（95% Bootstrap CI） |
|---|---|---|---|
| Finalize p50 (ms) | `9.17`〔95% CI 9.03–9.26〕 | `9.88`〔95% CI 9.80–10.02〕 | `+7.77%`〔+6.11%, +10.03%〕 |
| Finalize **p95 (ms)** | **`10.75`**〔95% CI 10.47–10.97〕 | **`11.47`**〔95% CI 11.19–12.07〕 | **`+6.76%`〔+2.79%, +13.85%〕** |
| Mean / Min / Max (ms) | `9.13` / `7.02` / `22.49` | `9.80` / `7.63` / `15.89` | — |

- **判定：`inconclusive`（無法判定）**。
  - **配對差補充估計與重疊度說明**：3 個交錯區塊整體存在緩慢往上漂移（組 A p50 由 `7.91 → 9.18 → 9.83ms`），若改按 3 對交錯區塊各自計算配對增幅：
    - Block 1：p50 `+7.62%`（7.91→8.51ms）、p95 `+9.56%`（8.35→9.15ms）
    - Block 2：p50 `+7.90%`（9.18→9.90ms）、p95 `+6.87%`（10.50→11.22ms）
    - Block 3：p50 `+7.95%`（9.83→10.61ms）、p95 `+5.45%`（10.94→11.54ms）
    - 3 對平均配對增幅：p50 **`+7.82%`**（分層 Bootstrap 95% CI `[+6.50%, +9.23%]`）、p95 **`+7.29%`**（分層 Bootstrap 95% CI `[-1.06%, +21.64%]`）。
  - 另須註明：B 組每個區塊總長約 `0.75s`、`worker --once` 啟動 import 約 `0.33s`，結算程序的實際資料庫工作與定稿大約重疊一半時間（正式環境為每 1 分鐘執行一次，此重疊度屬合理但偏輕）。
  - 3 對配對結果高度一致，說明本機在並行結算下**確實存在約 7–8% 的實際延遲增加（共用 CPU 與 PostgreSQL 競爭），並非雜訊**；但無論整體或分層 Bootstrap 的 p95 95% CI 皆橫跨 10% 門檻，依法判定為 **`inconclusive`**，須於 Render＋Supabase 預備環境重點觀察資料庫端競爭並複測。

### 3.2 真正 100 並行回顧讀取壓測（揪出既有全站連線池死鎖）

來源檔案：[results_reads_100.json](file:///Users/kris/statscenter/handoff/bl16/results_reads_100.json)（腳本：[bench_finalize_ab_and_reads100.py](file:///Users/kris/statscenter/handoff/bl16/bench_finalize_ab_and_reads100.py)，使用真實 `uvicorn` 單一實例與產品預設連線池 5+10；每筆請求獨立 HTTP 連線，涵蓋 `/me`、卡片列表、單張卡片、徽章、挑戰、年度報告 6 支端點，均已封季結算完成，全部原始樣本已保存）。

| 並行數與測試情境 | 輪數 × 總請求 | 成功數 | 失敗數 | 每輪 p50 中位數 | 每輪 p95 中位數〔範圍〕 | 判定（目標 p95 < 1s、0 錯） |
|---|---:|---:|---:|---:|---|---|
| **20 並行**（本機野球人生 6 端點） | 3 × 100（300） | `300` | `0` | `59.28 ms` | `86.46 ms`〔82.37–87.84〕 | 達標 |
| **35 並行**（本機野球人生 6 端點） | 1 × 100（100） | `100` | `0` | `102.01 ms` | `160.05 ms` | 達標 |
| **30 / 45 / 60 / 80 並行**（審查獨立實測：野球人生關閉、核心 `GET /api/v1/games/{id}`） | 各 1 輪 | 全 200 | `0` | — | `54–125 ms` | 達標 |
| **100 並行（SPEC §17.2 規定）**（本機野球人生 6 端點，預設連線池 5+10） | 3 × 100（300） | **`0`** | **`300`** | — | **全數逾時（>30s）** | **未達標** |
| **100 並行**（審查獨立實測：**野球人生關閉**、核心端點，預設連線池 5+10） | 1 × 100 | `34` | **`66`**（65 逾時＋1 個 500） | — | 逾時（>30s） | **既有核心同樣死鎖** |
| **100 並行**（審查驗證修法：連線池調為 **50 + 10**，核心端點） | 1 × 100 | **`100`** | **`0`** | — | **`167 ms`** | **已驗證有效** |
| **100 並行**（審查驗證反例：預設連線池、限制 AnyIO 執行緒為 **15 或 10**） | 各 1 × 100 | `2` / `5` | **`98` / `95` 逾時** | — | 死鎖且須 SIGKILL | **實測無效（勿採）** |

- **精確根因與觸發機制（既有全站核心問題，非野球人生造成）**：
  - 伺服器 stderr 明確記錄：`sqlalchemy.exc.TimeoutError: QueuePool limit of size 5 overflow 10 reached, connection timed out, timeout 30.00`。
  - **不是「並行 ≥ 40 必定發生」**：45、60、80 並行皆正常通過，實測要到接近 **100 個請求同時在處理中**才穩定觸發（門檻取決於請求同時到達的重疊程度）。
  - **實際死鎖機制**：單一請求在認證身分階段即取走一條資料庫連線，並一直持有到 `get_db()` 收尾才歸還；期間該請求需多次排隊等待 AnyIO 執行緒。一旦同時有超過 15 個請求處於「已持有連線、正在等執行緒」的狀態，而所有工作執行緒又都卡在 `QueuePool.connect` 等待連線，雙方即互相卡死，直到 30 秒連線池逾時（全站所有端點卡住約 30 秒後回 500 再自行恢復）。
  - **限制執行緒數為什麼無效**：持有連線且暫時不在執行緒上（排隊等待下一次排程）的請求數，**不受工作執行緒數上限限制**；審查實測把 AnyIO 執行緒限制為 15 或 10 條時，100 並行依然死鎖（98／95 逾時且行程須 SIGKILL）。
  - **這是既有全站核心問題**：關閉野球人生、僅打核心 `GET /api/v1/games/{id}` 即可穩定重現，現行 `render.yaml`／`Dockerfile` 亦使用單一 uvicorn 與預設連線池（且正式環境連 Supabase 每次查詢延遲較高，單一請求持有連線時間更長）。
  - **已驗證有效修法**：將連線池改為環境變數可調（例如 `pool_size=10, max_overflow=30` 使上限不低於 40，須先向 Kris 確認 Supabase 方案連線上限並扣除 Worker 用量），同時縮短 `pool_timeout`（如 `10` 秒）減少卡住時間；uvicorn `--limit-concurrency` **尚未實測**，僅列為後續評估選項。單一小聯盟試辦流量極難觸發 100 同時請求，不阻擋試辦，但影響全站且修改幅度小，建議試辦前處理（由 Kris 決定）。

### 3.3 積壓清理、整季重算與排程間隔推算

來源檔案：[results_bench_abc.json](file:///Users/kris/statscenter/handoff/bl16/results_bench_abc.json)（組 B／組 C 3 輪中位數〔範圍〕）：

- **20 場積壓清理（36 角色）**：組 B 3 輪皆 **1 輪**清完，Worker `--once` 耗時 **`2,353.48 ms`**〔2,339–2,375〕（組 C `2,458.45 ms`〔2,331–2,465〕）。
- **整季重算（36 角色 × 20 場）**：
  - 單場改判觸發重播：`188.79 ms`〔171.7–207.0〕／`124` 次 SQL。
  - 清空衍生表後全季重跑：`2,782.17 ms`〔2,731–2,821〕／`2,756` 次 SQL。
- **排程間隔推算（公式 `p95 ≈ 0.95T + W`，`W` 為本機清積壓時間 `2.35s`）**：

| 排程間隔 $T$ | 本機下限 p50 | 本機下限 p95 | 本機下限 max | 對照「95% ≤ 120s」結論 |
|---|---:|---:|---:|---|
| 每 **1 分鐘**（60s） | `32.35s` | `59.35s` | `62.35s` | **建議採用**（留有 ~60s 給 Render 冷啟動與 Supabase 網路延遲） |
| 每 **2 分鐘**（120s） | `62.35s` | `116.35s` | `122.35s` | **不建議**（僅 3.65s 餘裕；只要冷啟動＋DB 延遲 > 6s 即破 120s） |
| 每 **5 分鐘**（300s） | `152.35s` | `287.35s` | `302.35s` | **不達標** |

> **本機推算的缺少假設與 Render 實測必要事項（整合審查獨立判斷 c）**：
> 1. 上表 `59.35s` 僅是**本機下限**，不含：(a) Render Cron Job 容器冷啟動與 Python import 時間（可能數秒至數十秒）；(b) 跨網段連 Supabase 的查詢往返延遲（2,756 次 SQL 若每趟 5ms 即多 ~13.8s）；(c) 前一輪尚未跑完時平台是否重疊啟動下一輪（重疊在程式上是安全的，但會增加計費）。
> 2. **上線前在 Render 必量三件事**：(1) 單次 `--once` 從觸發到結束的實際耗時（含冷啟動）；(2) 上一輪未結束時平台是否重疊執行；(3) 每月實付費用（每 1 分鐘約 43,200 次／月 × 單次計費時間）。
> 3. **替代方案取捨**：若 Render 冷啟動＋處理常超過 ~50s 或費用不合理，可改回常駐 Worker（每 20–30 秒輪詢，但將推翻原排程決定、須 Kris 重拍板）；若非比賽日空轉成本高，可評估比賽日／時段每 1 分鐘、其餘時段每 10 分鐘（代價為非比賽日補登與改判變慢，須 Kris 取捨）。

### 3.4 記憶體峰值量測（分別對照 400 MB）與組 C／T31 評估

來源檔案：[results_bench_abc.json](file:///Users/kris/statscenter/handoff/bl16/results_bench_abc.json)、[results_scale_concurrency.json](file:///Users/kris/statscenter/handoff/bl16/results_scale_concurrency.json)。

- **量測方法與限制**：以 `_env.py` 的 `ProcessRssMonitor` 每 `50 ms` 呼叫 POSIX `ps -axo pid=,ppid=,rss=` 遞迴加總根 PID 與全部子孫行程 RSS（KB ÷ 1024）。**重要限制**：在 macOS 上把多個 Chromium 子行程的 RSS 直接加總會**重複計算共用記憶體頁**（因此組 C 的 `632.80 MB` 為偏高上限）；且 Render 為 Linux 環境並只安裝 Playwright `--only-shell`，**不可直接用 macOS 數字推斷 Linux 必 OOM**。
- **各獨立行程分別對照 400 MB 目標**（依設計 §7.4，API 與 Worker 分屬不同服務／排程容器，**不相加**）：

| 獨立行程 | 實測 RSS 中位數〔範圍〕 | 對照 400 MB | 說明 |
|---|---|---|---|
| 組 A：API 行程（僅 20 場 finalize、無讀取／封季） | `121.34 MB`〔121.20–121.39〕 | 達標 | 僅處理核心 finalize |
| 組 B：API 行程（finalize＋讀取＋封季，無 T31 產圖） | `135.78 MB`〔135.69–136.62〕 | 達標 | 不可將兩組差額 14.4 MB 全數歸因於野球人生，因組 B 工作量亦包含讀取與封季 |
| 組 B：Worker `--once`（36 角色 20 場） | `120.64 MB`〔120.52–120.67〕 | 達標 | 獨立排程行程，跑完即釋放 |
| 大型情境：Worker `--once`（300 / 1000 角色重算） | `125.80 MB` / `131.86 MB` | 達標 | 千角下記憶體成長平緩 |
| 組 C：API 行程樹（含 T31 真實 Playwright Chromium） | **`632.80 MB`**〔630.27–639.16〕（API 本身 `137.05 MB`） | **超過 400 MB（偏高上限）** | `render_lock` 限制同時僅 1 個 Chromium，每張圖重啟關閉；實測 20/20 PNG 產出，組 C 連續同連線 finalize p95 為 `943.97ms`（因 Starlette 同步 `BackgroundTasks` 在同 keep-alive 連線延後下一個請求，非定稿本身慢 80 倍） |

- **T31 記憶體風險評估與架構紅線（整合審查獨立判斷 b）**：
  1. **風險今日就已存在**：T31 已於正式環境運作（定稿後在 API 行程內啟動 Chromium 產圖），與野球人生無關。
  2. **先看 Render 儀表板曲線**：若 512 MB 真的已被 T31 打爆，正式環境現在應已有 OOM 重啟紀錄。**Kris 上線前應先檢視 Render Web 服務現有記憶體曲線與重啟紀錄**，這是唯一可信的判斷依據。
  3. **野球人生不應改變 Web 容器風險等級，前提是 Worker 絕不可放進 Web 容器**：野球人生讀取不觸發 Chromium、僅多出路由與模組載入；但**絕不可把 Worker 放進 Web 容器跑迴圈**（否則會平白多佔 ~120 MB）。若 Render 現有峰值已逼近 512 MB，應在野球人生上線前先升級容器或把 T31 產圖拆出 Web 容器；若遠低於 512 MB，可照原計畫上線並將 Web 記憶體峰值列入試辦觀察。

---

## 4. 大型情境與 3 分鐘並發壓測

來源檔案：[results_scale_concurrency.json](file:///Users/kris/statscenter/handoff/bl16/results_scale_concurrency.json)（腳本：[bench_scale_concurrency.py](file:///Users/kris/statscenter/handoff/bl16/bench_scale_concurrency.py)）。

### 4.1 300 與 1000 角色封季及封季後重算

| 情境 | 初始積壓清完輪數（預設 `max_jobs=1000`） | `close-check` 查詢／耗時 | 封季交易查詢／耗時 | 封季期間擋住同季 Game 更新 | 封季後 Reconcile 查詢／耗時 | Worker 峰值 RSS | 產出報告數 |
|---|---:|---|---|---:|---|---:|---:|
| **300 角色**（20 場、無參照池） | 2 輪 | 5 次 / `4.56ms` | 13 次 / `7.22ms` | `6.03ms` | 967 次 / `426.15ms` | `125.80 MB` | 300 |
| **300 角色＋24 名合成參照池** | 2 輪 | 5 次 / `4.46ms` | 13 次 / `7.43ms` | `6.13ms` | 974 次 / `441.09ms` | `127.44 MB` | 300 |
| **1000 角色**（20 場、無參照池） | **3 輪** | 5 次 / `5.41ms` | 13 次 / `11.18ms` | `9.62ms` | 3,109 次 / `791.31ms` | `131.86 MB` | 1,000 |

- **1000 角色規模對 2 分鐘目標的影響（細節紀錄）**：`run_worker_once` 預設 `max_jobs=1000`；當開季初期大量湧入 1,000 名新角色（1,000 筆 `character_replay` + 20 筆 `game_changed`）時，**第一次清空積壓需要 3 輪**。在每 1 分鐘排程下約需 **3 分鐘**才全部出現，大量創角初期會短暫超過 2 分鐘目標；另 `sync_season_summaries_for_characters` 為每角 ~3.1 次 SQL（線性成長，Supabase 跨網段下千角約 ~15–20 秒）。M1 單聯盟試辦規模（≤ 300 角色）則充裕。

### 4.2 300 角色含合成參照池之封季後單場修訂

- 300 角色已封季且 DB 含 24 名合成參照池下，改判第 1 場安打並遞增 `data_version`：耗時 **`127.52 ms`**、SQL **`131` 次**，僅受影響角色產出 `v2` 報告（`updated_summaries_v2_count = 1`），其餘 299 名維持 `v1`。

### 4.3 至少 3 分鐘多連線並發壓測與破壞自我驗證

持續運行 **`185.14 秒`**，以 6 條獨立資料庫連線（2 條獨立真實 `run_worker_once` 結算程序 + 比賽定稿／重開／改判安打執行緒 + 創角執行緒 + 挑戰選擇執行緒 + 封季競爭執行緒）全程並發，全數連線設 `lock_timeout=3000ms`、`statement_timeout=10000ms`：

- **驗證範圍說明**：2 條 Worker 執行緒直接跑真實產品函式 `run_worker_once`、創角執行緒直接呼叫產品 `app.life.api.check_can_create` 與 `season_close_lock_key`、封季執行緒直接呼叫 `app.life.seasons` 的 `lock_season_for_close`／`evaluate_season_close_check`／`execute_season_close`；定稿／重開與挑戰選擇為 DB 層模擬交易（對應產品 HTTP 端點之 409 鎖定行為由 `test_life_bl14.py` 與 `test_life_bl13.py` 測試驗證）。
- **壓測操作計數**：
  - 雙 Worker 結算輪次：`2,687` 輪
  - 比賽定稿／重開／安打改判：`1,987` 次
  - 創角嘗試：`72,271` 次（封季前對 4 名預留球員成功建立 `4` 名；封季後切換至**專留給封季後的 8 名未創角球員**，被產品 `life_api.check_can_create` 真實擋下 **`72,103` 次**、`chars_created_after_close = 0`）
  - 挑戰選擇嘗試：`1,227` 次（封季前 `194` 次成功、封季後攔截 `1,033` 次）
  - 封季競爭嘗試：`616` 次（未完賽擋下 `5` 次、恰成功 **`1` 次**、封季後重複回已封季 `610` 次）
  - 異常計數：`deadlocks = 0`、`lock_timeouts = 0`、`unexpected_errors = 0`
- **不變量分類與驗證結果（10/10 全為 `true`）**：
  - **由資料庫唯一鍵／部分唯一索引硬性保證（4 項，違反會直接被 PG 拒收）**：
    1. `close_succeeded_exactly_once`: `true`（`uq_life_season_closures_league_season`）
    2. `zero_duplicate_cards`: `true`（`uq_life_game_results_character_game`）
    3. `zero_duplicate_active_badges`: `true`（`uq_life_badges_char_code_scope_active`）
    4. `zero_duplicate_challenge_results`: `true`（`uq_life_challenge_results_choice_active`）
  - **由本次並發壓測主動驗證（6 項）**：
    5. `zero_unexpected_errors`: `true`
    6. `zero_deadlocks`: `true`
    7. `post_close_create_actually_blocked`: `true`（`create_blocked_closed = 72,103 > 0`，證實封季後創角保護確實被反覆觸發）
    8. `zero_characters_created_after_close`: `true`（`chars_created_after_close = 0`）
    9. `incremental_equals_full_replay`: `true`（清空衍生表後全季重跑與並發增量結果之屬性、卡片、徽章、挑戰逐欄一致）
    10. `no_extra_summary_versions_after_full_replay`: `true`（全季重跑不額外多出重複的年度報告版本）
- **破壞自我驗證（`sabotage_self_test`，`20.09 秒`）**：暫時停用創角執行緒中的 `life_api.check_can_create` 保護再跑同一套並發流程，腳本立即抓到 **`chars_created_after_close = 8`**，`zero_characters_created_after_close = false`、`post_close_create_actually_blocked = false`、`sabotage_caught = true`，證實檢查具備實質偵錯能力。

### 4.4 新舊季並存並發隔離

- 舊季（S1）封季後持續改判重播 3 輪（報告升至 **`v4`**），同時新季（S2）持續定稿與雙 Worker 結算 6 場比賽：`errors = []`、`new_season_summaries_count = 0`、`new_season_cards_settled = 30`、`new_season_bitwise_unchanged = true`。

---

## 5. 驗收矩陣對照表（SPEC §17.1 & §9.2）

### 5.1 SPEC §17.1 驗收矩陣（M1 全部 11 項；E01 屬 M2 除外）

| 代號 | 規格情境 | 對應自動化測試檔與測試函式 | 狀態 |
|---|---|---|---|
| **C01** | 兩裝置同時擲骰／重骰，最多產生 2 組骰子、冪等一致 | `backend/tests/test_life_creation.py`: `test_c01_two_devices_resend_first_roll_and_reroll`, `test_c01_two_devices_reroll_with_different_keys`, `test_two_devices_confirm_at_once_only_one_takes_effect`, `test_two_devices_create_at_once_one_draft` | 已驗證 |
| **C02** | 單屬性投骰達 +12 上限拒收，退回配點後確認成功 | `backend/tests/test_life_creation.py`: `test_c02_cap_12_then_move_back_and_confirm`, `test_parse_allocation_allows_partial_and_exactly_12`, `test_cap_error_explains_reason` | 已驗證 |
| **G01** | 規格算例（42→45.51）、改判（42→44.47）、重算逐位相同、舊事件失效保留、置頂／已讀保留 | `backend/tests/test_life_engine.py`: `test_g01_spec_worked_example_and_determinism`；`backend/tests/test_life_settlement.py`: `test_finalize_to_card_spec_example_g01_revision_and_idempotency`, `test_multi_session_run_worker_once_end_to_end_finalize_and_g01_revision`；`backend/tests/test_life_cards.py`: `test_end_to_end_finalize_worker_to_card_spec_example_and_revision` | 已驗證 |
| **G02** | 60／80 階梯邊界與同場跨階不切換、85／99 上限截斷標示 | `backend/tests/test_life_engine.py`: `test_g02_tier_boundaries_and_next_game_transition`, `test_g02_caps_two_way_85_and_standard_99_with_truncation_flag` | 已驗證 |
| **G03** | 缺賽第 3 場起扣、未知場中斷、回歸清零、保底 51、無可出賽名單能力時永不扣 | `backend/tests/test_life_engine.py`: `test_g03_absence_decay_unknown_breaks_streak_return_resets_and_spec_floor`, `test_absence_decay_never_triggers_when_capability_disabled` | 已驗證 |
| **D01** | 同場多筆打擊／投球列合併不放大、二刀流只計 1 次出賽、重送不重發 | `backend/tests/test_life_aggregation.py`: `test_d01_multiple_batting_and_pitching_rows_merged_without_multiplication`；**新增** `backend/tests/test_life_bl16_acceptance.py`: `test_spec_9_2_row3_d01_two_way_multi_lines_and_duplicate_job_redelivery` | 已驗證 |
| **D02** | 同日雙重賽反序定稿仍依真實場序判定、挑戰與授章不重複 | `backend/tests/test_life_bl12.py`: `test_scenario_3_backfill_older_game_and_d02_reverse_doubleheader`；`backend/tests/test_life_bl13.py`: `test_d02_reverse_doubleheader_and_waiting_previous_unblock_on_void_integration` | 已驗證 |
| **D03** | 過期工作計算完成但提交前來源或角色已更新（含球員自名單消失）→ 放棄提交並重排、不覆蓋新結果 | `backend/tests/test_life_settlement.py`: `test_d03_stale_job_discarded_and_rescheduled_before_commit`；`backend/tests/test_life_bl12.py`: `test_scenario_6_d03_stale_worker_concurrent_workers_and_prefs`, `test_scenario_2_roster_change_remove_and_add_union_replay` | 已驗證 |
| **P01** | 他人／他聯盟／未綁定／撤銷綁定／管理員均不得存取私人角色資料、全帶 `Cache-Control: private, no-store` | `backend/tests/test_life_core.py`: `test_other_users_character_never_appears_and_id_params_are_ignored`, `test_unbinding_hides_character_and_rebinding_restores_same_one`, `test_every_life_response_has_no_store_including_errors`；`backend/tests/test_life_cards.py`: `test_p01_authorization_switches_admin_cross_league_and_no_store`；`backend/tests/test_life_bl13.py`: `test_api_p01_auth_matrix_and_cross_league_isolation`；`backend/tests/test_life_bl14.py`: `test_s01_synthetic_ref_pool_revocation_and_p01_auth`；**新增** `backend/tests/test_life_bl16_acceptance.py`: `test_spec_17_1_p01_revoked_binding_blocks_all_reads_and_writes_with_no_store` | 已驗證 |
| **S01** | 封季、年度球探報告、合成參照池模板比對、移除參照即隱藏姓名、不影響新季 | `backend/tests/test_life_bl14.py`: `test_s01_synthetic_ref_pool_revocation_and_p01_auth`, `test_template_match_pure_all_spec_15_2_rules`, `test_season_close_flow_blockers_exceptions_summary_versions_and_new_season_isolation`, `test_post_close_revisions_do_not_affect_new_season_explicit` | 已驗證 |
| **O01** | 遊戲開關關閉／表不存在／表被鎖／Worker 停止／戰報產圖崩潰皆不影響核心完賽，恢復自動補漏 | `backend/tests/test_life_settlement.py`: `test_o01_core_finalize_unaffected_by_life_off_missing_tables_locked_or_report_failure`, `test_o01_core_finalize_and_reopen_succeed_when_six_settlement_tables_missing`；演練腳本 `handoff/bl16/recovery_drill.py` Drill 2 | 已驗證 |
| *(E01)* | *(M2 活動系統，非 M1 範圍)* | — | M2（除外） |

### 5.2 SPEC §9.2 七大 M1 驗收案例對照（依規格原文逐列對齊）

| 列號 | SPEC §9.2 原文情境與預期結果 | 對應自動化測試檔與測試函式 | 狀態 |
|---:|---|---|---|
| 1 | **客隊 9 安、主隊投手被打 8 安** → 可返回修正或保留完賽；兩邊各自結算，不修改個人數據 | `backend/tests/test_life_aggregation.py`: `test_bl04_all_15_cases`；**新增** `backend/tests/test_life_bl16_acceptance.py`: `test_spec_9_2_row1_hit_discrepancy_9_vs_8_force_finalize_preserves_each_side` | 已驗證 |
| 2 | **確認提示期間其他人更新成績** → 攔下過期版本，重讀後提示新差異，不沿用舊確認 | **新增** `backend/tests/test_life_bl16_acceptance.py`: `test_spec_9_2_row2_stale_version_rejected_during_confirmation_prompt` | 已驗證 |
| 3 | **同一球員投打兼任，工作重送兩次** → 一次出賽、一張卡，投打事件各計一次 | `backend/tests/test_life_aggregation.py`: `test_d01_multiple_batting_and_pitching_rows_merged_without_multiplication`；**新增** `backend/tests/test_life_bl16_acceptance.py`: `test_spec_9_2_row3_d01_two_way_multi_lines_and_duplicate_job_redelivery` | 已驗證 |
| 4 | **第 24 場前 18 安，該場 2 安，第 25 場 1 安** → 第 24 場取得單季 20 安；第 24 場改為 1 安後徽章移至第 25 場，第 24 場收藏保留 | `backend/tests/test_life_bl13.py`: `test_spec_9_2_hits_20_moves_from_game_24_to_25_preserving_pin_and_disappears` | 已驗證 |
| 5 | **保送挑戰遇缺欄、再遇明確 0 保送** → 前場順延，後場未達成，不另扣屬性 | `backend/tests/test_life_bl13.py`: `test_spec_9_2_walk_challenge_deferred_then_zero_walk_not_achieved_with_version_switch` | 已驗證 |
| 6 | **未登入、戰報截圖失敗或結算服務重啟** → 定稿保留，恢復後補算一次，登入可補看 | `backend/tests/test_life_cards.py`: `test_never_logged_in_player_settled_and_me_latest_card_unread_count`；`backend/tests/test_life_settlement.py`: `test_o01_core_finalize_unaffected_by_life_off_missing_tables_locked_or_report_failure`, `test_restart_catchup_chronological_order_and_expired_lease_takeover`；`handoff/bl16/recovery_drill.py` Drill 2 | 已驗證 |
| 7 | **同人跨聯盟或他人猜到卡片識別碼** → 不混算，不得讀寫其他角色的私人資料 | `backend/tests/test_life_core.py`: `test_cross_league_same_account_sees_only_token_league`, `test_other_users_character_never_appears_and_id_params_are_ignored`；`backend/tests/test_life_settlement.py`: `test_cross_league_worker_isolation`；`backend/tests/test_life_cards.py`: `test_p01_authorization_switches_admin_cross_league_and_no_store`；`backend/tests/test_life_bl13.py`: `test_api_p01_auth_matrix_and_cross_league_isolation` | 已驗證 |

---

## 6. 復原與降版演練紀錄

來源檔案：[results_recovery.json](file:///Users/kris/statscenter/handoff/bl16/results_recovery.json)（腳本：[recovery_drill.py](file:///Users/kris/statscenter/handoff/bl16/recovery_drill.py)，4/4 `all_passed=true`）。

### 6.1 演練 1：清空衍生表重建（全季與單一角色）

- **實測結果**：全季 12 角色 × 6 場重建耗時 **`1,297.69 ms`**（逐欄完全一致、報告不多出版本）；單一角色重建耗時 **`105.35 ms`**（逐欄一致）。
- **可照做指令**（請先暫停 Worker 排程；先將 `DATABASE_URL` 轉為 libpq 格式 `PG_URL`）：
  ```bash
  export PG_URL="${DATABASE_URL/postgresql+psycopg:\/\//postgresql://}"
  export LID=1  # 替換為目標聯盟 ID

  # 1. 備份使用者互動狀態（置頂與已讀，屬不可重算狀態）
  psql "$PG_URL" -v ON_ERROR_STOP=1 -c \
    "\copy (SELECT character_id, game_id, pinned, seen_at FROM life_game_results WHERE league_id = $LID AND (pinned = true OR seen_at IS NOT NULL) ORDER BY character_id, game_id) TO 'backup_card_prefs.csv' WITH (FORMAT csv, HEADER true)"

  # 2. 清空衍生表（單一角色請改於前六張表加上 AND character_id = $CID，不動 life_game_sources/life_jobs 並補一筆 character_replay）
  psql "$PG_URL" -v ON_ERROR_STOP=1 <<SQL
  BEGIN;
  DELETE FROM life_badges            WHERE league_id = $LID;
  DELETE FROM life_challenge_results WHERE league_id = $LID;
  DELETE FROM life_events            WHERE league_id = $LID;
  DELETE FROM life_game_results      WHERE league_id = $LID;
  DELETE FROM life_character_state   WHERE league_id = $LID;
  DELETE FROM life_batches           WHERE league_id = $LID;
  DELETE FROM life_game_sources      WHERE league_id = $LID;
  DELETE FROM life_jobs              WHERE league_id = $LID;
  COMMIT;
  SQL

  # 3. 跑一輪真實結算程序重建衍生表（含封季報告版本去重）
  # 注意：線上 Web 服務可繼續維持 LIFE_ENABLED=false（玩家看不到），僅對這個本機指令臨時傳入 LIFE_ENABLED=true 與 LIFE_PILOT_LEAGUE_IDS。
  # 若目標聯盟在 DB 的 life_league_settings.enabled 原本是 false，須在 Web 保持關閉下先暫時開啟該聯盟開關、跑完重播再關回，否則 worker 不會掃描該聯盟。
  (cd backend && LIFE_ENABLED=true LIFE_PILOT_LEAGUE_IDS="$LID" .venv/bin/python -m app.life.worker --once)

  # 檢核卡片確已重建（不可為 0），再執行回寫偏好
  psql "$PG_URL" -v ON_ERROR_STOP=1 -c "SELECT COUNT(*) AS rebuilt_cards FROM life_game_results WHERE league_id = $LID;"

  # 4. 以可執行 SQL 回寫置頂與已讀
  psql "$PG_URL" -v ON_ERROR_STOP=1 <<SQL
  BEGIN;
  CREATE TEMP TABLE _bl16_card_prefs (
    character_id bigint NOT NULL,
    game_id bigint NOT NULL,
    pinned boolean NOT NULL,
    seen_at timestamptz
  ) ON COMMIT DROP;
  \copy _bl16_card_prefs FROM 'backup_card_prefs.csv' WITH (FORMAT csv, HEADER true)
  UPDATE life_game_results AS r
  SET pinned = p.pinned, seen_at = p.seen_at
  FROM _bl16_card_prefs AS p
  WHERE r.character_id = p.character_id AND r.game_id = p.game_id;
  COMMIT;
  SQL
  ```

### 6.2 演練 2：O01 中斷與恢復補漏

- **演練範圍**：演練腳本實測三層開關逐一關閉（`LIFE_ENABLED=false`、移出 `LIFE_PILOT_LEAGUE_IDS`、`life_league_settings.enabled=false`）、停止 Worker 執行以及 T31 `render_html_to_png` 崩潰拋例外，5 場核心 `POST /api/v1/games/{id}/finalize` 皆回 `200`；恢復後補算 60 張卡與未中斷對照組逐欄一致。（註：規格 O01 的「六張結算表不存在」與「全部 life 表被 `ACCESS EXCLUSIVE` 鎖住」由自動化測試 `test_o01_core_finalize_unaffected_by_life_off_missing_tables_locked_or_report_failure` 與 `test_o01_core_finalize_and_reopen_succeed_when_six_settlement_tables_missing` 覆蓋。）

### 6.3 演練 3：Migration `20261219_0022 → 20261208_0017` 真實 CLI 備份、逐級降版、升回與還原

- **執行前提（Kris 照做前必核對）**：
  1. **執行地點**：腳本預設使用 `backend/.venv/bin/alembic` 與 `.venv/bin/python`，應於**本機 repo 目錄**執行並連向目標資料庫（Render 容器內沒有 `backend/.venv`）。
  2. **本機工具版本**：本機須安裝 `pg_dump` 與 `psql`，且其**主版本不可低於目標 PostgreSQL（Supabase）伺服器主版本**，否則 `pg_dump` 會直接拒絕執行。
  3. **Supabase 連線方式**：`DATABASE_URL` 須使用**直連或 Session Pooler**；不可使用 Transaction Pooler（6543 埠），因不支援 `pg_dump` 與 DDL／session 設定。
  4. **帳號權限**：資料庫帳號須具備 DDL（`CREATE`/`DROP`/`ALTER`）與 `setval` 權限。
  5. **開關狀態規則**：止血、備份、降版、升回與還原期間，**線上 Web 服務維持 `LIFE_ENABLED=false`**（玩家完全看不到）；但最後一步 `replay-and-restore-prefs` 執行 `worker --once` 時，**必須只對這個本機指令臨時設定 `LIFE_ENABLED=true` 與 `LIFE_PILOT_LEAGUE_IDS="<聯盟ID>"`**（不影響線上 Web 服務）。另注意 `worker --once` 會檢查三層開關：若目標聯盟在 DB 的 `life_league_settings.enabled` 先前已被關閉，須在線上 Web 仍維持 `LIFE_ENABLED=false` 的前提下暫時將 DB 該聯盟設為 `true`、重播完成再關回。

本演練**直接透過 `subprocess` 在與 README 相同的止血前置條件（`LIFE_ENABLED=false`、`LIFE_PILOT_LEAGUE_IDS=""`）下執行 [rollback_0022_to_0017.sh](file:///Users/kris/statscenter/handoff/bl16/rollback_0022_to_0017.sh)**（真實 `pg_dump`、`psql`、`alembic`、`python -m app.life.worker --once`），非 Python 記憶體備份。腳本內建四道非 0 防呆（未設 `LIFE_ENABLED=true`／`LIFE_PILOT_LEAGUE_IDS`、DB 無啟用聯盟、worker 處理 0 筆工作或重播後 0 張卡片、實際 `UPDATE` 筆數少於 `card_prefs.csv` 列數），**絕不靜默成功**。

- **反向防呆實測結果**：
  - 於 `LIFE_ENABLED=false`、`LIFE_PILOT_LEAGUE_IDS=""` 下直接呼叫 `replay-and-restore-prefs` → 立即以 **`rc=3`** 退出並提示須臨時帶開關。
  - 於 `LIFE_ENABLED=true` 但 `LIFE_PILOT_LEAGUE_IDS="999999"`（漏列目標聯盟）下呼叫 → `worker --once` 未處理任何工作，腳本立即以 **`rc=5`** 退出並提示檢查名單與聯盟開關。

- **完整降版→升回→還原→臨時開關重播實測**（2 版規則集、12 名角色、2 筆 `life_audit`、12 筆挑戰選擇、24 名參照球員、封季紀錄、13 筆含 `v2` 多版報告歷史與原始 `generated_at`、2 張含 `pinned`／`seen_at` 卡片）：

| 階段 / 步驟 | 真實 CLI 耗時 | 實際遺失的資料表／欄位 | 核心 12 表資料雜湊與結構驗證 |
|---|---:|---|---|
| 備份 7 不可重算表＋報告歷史（`batch_id=NULL`）＋偏好 | `290.43 ms` | — | — |
| `20261219_0022 → 20261219_0021` | `292.31 ms` | 刪 `life_season_closures`, `life_season_summaries`, `life_ref_players` 與 `waiting_game_*` 2 欄 | 12 核心表雜湊 100% 不變 |
| `20261219_0021 → 20261219_0020` | `275.15 ms` | 刪 `life_challenge_choices`, `life_challenge_results`, `life_badges`；`revision` 搬回 `detail` | 12 核心表雜湊 100% 不變 |
| `20261219_0020 → 20261219_0019` | `270.04 ms` | 刪 `life_game_results.ruleset_id`（衍生欄，可重算） | 12 核心表雜湊 100% 不變 |
| `20261219_0019 → 20261219_0018` | `281.89 ms` | 刪 6 張結算表（`pinned`/`seen_at` 須先備份） | 12 核心表雜湊 100% 不變 |
| `20261219_0018 → 20261208_0017` | `273.05 ms` | 刪 `life_league_settings`, `life_rulesets`, `life_characters`, `life_audit` | 12 核心表雜湊不變，且 `pg_dump --schema-only`（排除 `life_*` 與 `alembic_version`）與原始 `0017` **逐行完全一致** |
| 升回 `20261219_0022` | `310.03 ms` | — | — |
| `psql` 還原 7 表＋報告多版歷史＋7 表 `setval` | `215.99 ms` | — | 7 個 sequence 全數 `>= MAX(id)`，且實測 `INSERT life_characters` 草稿（後 rollback）無主鍵衝突 |
| 臨時帶開關執行 `replay-and-restore-prefs` | `931.77 ms` | — | `jobs_processed=19, cards=72, prefs_restored=2/2`；**7 張不可重算表逐列 100% 相同**、**13 筆報告歷史（含 v1+v2 與原始 `generated_at`/`content`）100% 相同且 `batch_id` 全為 `NULL` 無多出 v3**、2 筆 `pinned`/`seen_at` 100% 相同、玩家視角 100% 一致 |

- **可照做指令（與 [rollback_0022_to_0017.sh](file:///Users/kris/statscenter/handoff/bl16/rollback_0022_to_0017.sh) 逐字一致，應於本機 repo 根目錄執行）**：
  ```bash
  # 前置：停用 Render Worker 排程、將線上 Web 服務設為 LIFE_ENABLED=false（玩家全程看不到）
  # 確認 DATABASE_URL 指向目標庫（Supabase 須為直連或 session pooler，且帳號具 DDL 權限）
  export BACKUP_DIR="$PWD/bl16_backup"
  export PG_URL="${DATABASE_URL/postgresql+psycopg:\/\//postgresql://}"

  # 1. 備份（外鍵拓撲順序 7 表 + batch_id=NULL 的完整報告歷史 + 卡片置頂/已讀）
  bash handoff/bl16/rollback_0022_to_0017.sh backup

  # 2. 逐級降版（內部先 cd backend 再執行 PGOPTIONS="-c lock_timeout=5000" alembic -c alembic.ini downgrade ...）
  bash handoff/bl16/rollback_0022_to_0017.sh downgrade-step 20261219_0021
  bash handoff/bl16/rollback_0022_to_0017.sh downgrade-step 20261219_0020
  bash handoff/bl16/rollback_0022_to_0017.sh downgrade-step 20261219_0019
  bash handoff/bl16/rollback_0022_to_0017.sh downgrade-step 20261219_0018
  bash handoff/bl16/rollback_0022_to_0017.sh downgrade-step 20261208_0017

  # 3. 升回 head 並還原 7 張不可重算表＋報告多版歷史＋重設全部 7 個 sequence
  bash handoff/bl16/rollback_0022_to_0017.sh upgrade-head
  bash handoff/bl16/rollback_0022_to_0017.sh restore

  # 4. 僅對這單一指令臨時傳入 LIFE_ENABLED=true 與 LIFE_PILOT_LEAGUE_IDS（線上 Web 仍維持 LIFE_ENABLED=false）
  # 腳本會驗證 worker 有處理工作、卡片數 > 0 且偏好 UPDATE 筆數 == card_prefs.csv 列數，否則非 0 退出不靜默成功
  LIFE_ENABLED=true LIFE_PILOT_LEAGUE_IDS="<試辦聯盟ID清單，如 1 或 1,2>" \
    bash handoff/bl16/rollback_0022_to_0017.sh replay-and-restore-prefs
  ```

### 6.4 演練 4：單一角色事故處理流程

- 關閉聯盟開關（`/me` 回 `enabled=false`、資源端點回 `404`，比賽與工作紀錄保留）→ 清空目標角色衍生列並插入 `character_replay` 單獨重播驗證屬性還原 → 重新開啟入口回 `200`（`passed: true`）。

---

## 7. 告警盤點與日誌隱私稽核（SPEC §17.2 #3）

### 7.1 五項規格告警盤點

| 規格告警項目 | 目前狀態 | 實作位置與代碼 | 缺口說明（本次不修） |
|---|---|---|---|
| 1. 最老未處理工作 > 10 分鐘 | **已實作** | `admin.py:350–351`（`/admin/overview` `oldest_pending_over_threshold`）、`admin.py:999–1000`（`life_worker_cycle` `WARNING`），另含 `scan_possibly_stopped` | 需於部署平台串接外部告警通知 |
| 2. 結算工作終止失敗（`failed` / `needs_review`） | **已實作** | `admin.py:352–355`（`jobs_failed`, `jobs_needs_review`）、`admin.py:1001–1003`、`worker.py:240` | 同上 |
| 3. 規則／資料版本不符（`version_mismatch`） | **部分實作** | `admin.py:1004`（僅寫入 `life_worker_cycle` JSON log） | **未在 `/admin/overview` 的 `warnings` 暴露** |
| 4. 重複發放（`duplicate_award`） | **僅 DB 唯一索引硬擋，缺專用告警** | `models.py` 部分唯一索引；衝突時於 `worker.py:211` 記 `execute_unique_conflict` | 無獨立 `duplicate_award` 告警代碼 |
| 5. 租戶資料異常（`tenant_anomaly`） | **僅攔進 `needs_review`，缺專用告警** | `settlement.py:166`（`cross_league_mismatch`）、`access.py:173` | 無獨立 `tenant_anomaly` 告警代碼，混在 `jobs_needs_review` 中 |

### 7.2 日誌隱私稽核（靜態 AST＋動態 INFO 錯誤路徑）

來源檔案：[results_log_privacy.json](file:///Users/kris/statscenter/handoff/bl16/results_log_privacy.json)（腳本：[audit_log_privacy.py](file:///Users/kris/statscenter/handoff/bl16/audit_log_privacy.py)）。

- **靜態 AST 盤點**：掃描 `backend/app/life/` 全部 **25 個 Python 檔**，共發現 **`15` 處 `logger.*` 呼叫**（`admin.py` 2 處、`worker.py` 13 處），逐一檢視參數皆僅為錯誤代碼、聯盟 ID、工作計數與 `life_worker_cycle` 摘要 JSON，**`0` 處傳入私人欄位**（`static_clean: true`）。
- **動態 INFO 等級實測**：在 `logging.INFO` 下實際觸發正常結算週期、資料不完整 `needs_review`、對 `life_characters` 持 `ACCESS EXCLUSIVE` 鎖引發 `db_lock_timeout` 掃描中斷警告、以及 API `401 / 403 / 404 / 422 / 503 busy` 錯誤路徑，共擷取 **`4` 行 `app.*` 日誌**（API 端點錯誤由 `ApiError` 直接回傳 HTTP 狀態碼、本身不寫 `app.life` 日誌），以 65 個禁止詞（含全部合成球員姓名、email、非整數屬性值、`roll_log`、`initial_attributes`、挑戰目標代碼）比對結果為 **`0` 筆命中**（`dynamic_clean: true`）。
- **檢查範圍聲明**：本靜態與動態稽核**僅涵蓋 `backend/app/life/` 模組**全部 15 處日誌點與上述 4 類實跑路徑；**未涵蓋**核心例外處理器（如 `app/core/errors.py`）、ASGI/uvicorn 未捕捉 500 例外堆疊與資料庫慢查詢日誌。

---

## 8. 發現的缺陷與風險清單（依嚴重程度，均未改產品程式）

| 編號 | 嚴重程度 | 現象與實測證據 | 根因位置 | 建議處置 |
|---:|---|---|---|---|
| **#1** | **高（既有全站核心）** | **真正 100 並行讀取 300/300 全數逾時**（SPEC §17.2 未達標）；20／35／45／60／80 並行則全 200。**關閉野球人生打核心端點於 100 並行同樣死鎖**（審查獨立重現 65 逾時＋`QueuePool` 錯誤）。 | 既有全站 `backend/app/db/session.py:10` 預設 `QueuePool(pool_size=5, max_overflow=10)`（上限 15）：請求於身分驗證即持連線至 `get_db()` 收尾、期間多次排隊等執行緒；當超過 15 個請求持有連線等執行緒且全部執行緒又卡在等連線時互相死鎖 30 秒。 | **已驗證有效**：調高連線池為環境變數可調（如 `pool_size=10, max_overflow=30` 使上限 ≥ 40，須配合 Supabase 方案上限並扣除 Worker）並縮短 `pool_timeout`（如 10 秒）。**實測無效（勿採）**：限制 AnyIO 執行緒數至 10–15 條仍會死鎖。uvicorn `--limit-concurrency` 標為**待測**。不阻擋小規模試辦但建議試辦前處理，修完重跑 `bench_finalize_ab_and_reads100.py --skip-ab`。 |
| **#2** | **高（既有 T31）** | 組 C 啟用 T31 真實 Playwright Chromium 時，本機 macOS 行程樹 RSS 加總峰值達 `632.80 MB`（偏高上限，重複計算共用記憶體頁）。**此風險今日正式環境即已存在**，與野球人生無關。 | `backend/app/services/report_render.py`（定稿後在 API 行程內啟動 Chromium 產圖）。 | 先檢視 Render Web 儀表板現有記憶體曲線與 OOM 重啟紀錄；若逼近 512 MB 須先升級容器或拆出產圖服務。**野球人生 Worker 絕不可放進 Web 容器**。 |
| **#3** | **中** | 交錯 A/B（每組 210 樣本、B 並行跑真實 Worker）定稿 p95 增幅為 `+6.76%`，但 95% Bootstrap CI `[+2.79%, +13.85%]` 橫跨 10%，本機**無法判定是否達標**。 | B 組並行結算程序與定稿共用同一本機 PostgreSQL 與 CPU。 | 於 Render＋Supabase 預備環境以真實網路基線複測。 |
| **#4** | **中** | 組 C 連續同連線 `POST /games/{id}/finalize` p95 延遲至 `943.97ms`（因 Starlette 同步 `BackgroundTasks` 在同一 keep-alive 連線延後下一筆請求，非定稿邏輯本身變慢）。 | `backend/app/api/games.py` 以 `BackgroundTasks` 執行同步 `generate_report_image_job`（既有 T31 行為）。 | 若管理員連續快速定稿感到卡頓，可將產圖移至獨立佇列。 |
| **#5** | **中** | 排程 2 分鐘之理論 p95 已達 `116.35s`（僅剩 3.65s 餘裕），在 Render 冷啟動＋Supabase 延遲下極易突破 120s；5 分鐘必破。 | 設計 §7.4 排程 `--once` 機制。 | 採用 **每 1 分鐘排程** 並於 Render 實測冷啟動與月費（詳見 §3.3）。 |
| **#6** | **低** | 1,000 角色同時進場時預設 `max_jobs=1000` 需 **3 輪**才清完（每 1 分鐘排程下初期約 3 分鐘，超過 2 分鐘目標）；`sync_season_summaries_for_characters` 為每角 ~3.1 SQL（千角 3,109 次）。 | `backend/app/life/worker.py`（`max_jobs=1000`）、`settlement.py`（逐角色彙總報告）。 | M1 單聯盟試辦（≤ 300 角色）無礙；擴至千角前改批次查詢並調高 `--max-jobs`。 |
| **#7** | **低** | 規格 §17.2 #3 的 5 項告警缺 `duplicate_award`、`tenant_anomaly` 專用代碼，`version_mismatch` 未進入 `/admin/overview`。 | `backend/app/life/admin.py`、`worker.py`、`settlement.py`。 | 試辦期監控 `life_worker_cycle` 與 `jobs_needs_review`，M1.5 補齊專用代碼。 |

---

## 9. 上線前檢查清單、回退步驟與尚未驗證事項

### 9.1 Kris 上線前必須做的事（依重要性排序，整合審查獨立判斷 a/b/c）

- [ ] **1. 處理既有全站連線池高併發死鎖（缺陷 #1，建議試辦前由 Kris 決定）**：確認目前 Supabase 方案的連線上限與 `DATABASE_URL` 連線模式（直連或 pooler），改以環境變數調高連線池（如 `pool_size=10, max_overflow=30`，扣除 Worker 用量）並縮短 `pool_timeout`（如 10 秒），再重跑 100 並行壓測確認 `0` 錯誤與 `p95 < 1s`（勿用限制 AnyIO 執行緒數，已實測無效；`--limit-concurrency` 若要用須先實測）。
- [ ] **2. 檢視 Render Web 服務目前的記憶體曲線與 OOM 重啟紀錄（獨立判斷 b）**：確認 T31 Chromium 在現行 512 MB Linux 容器的真實峰值；若逼近上限，先處理 T31 再上線野球人生。確認 **Worker 絕不放進 Web 容器**。
- [ ] **3. 核對回退工具前提並實際預演一次 [rollback_0022_to_0017.sh](file:///Users/kris/statscenter/handoff/bl16/rollback_0022_to_0017.sh)**：確認於本機 repo 執行、本機 `pg_dump`/`psql` 主版本 ≥ Supabase 伺服器主版本、使用 Supabase 直連或 session pooler 與具 DDL 權限帳號，並確認重播步驟以 `LIFE_ENABLED=true LIFE_PILOT_LEAGUE_IDS=<ids>` 臨時開啟（線上 Web 維持 `LIFE_ENABLED=false`）。正式環境第一次需要回退時，絕不能是第一次執行。
- [ ] **4. 決定真實歷史資料影子試算（SPEC §18）**：決定用哪一季去識別化真實資料、何時補跑以校準成長速度，或明確書面豁免並記錄。
- [ ] **5. 在預備環境（Render＋Supabase）複測定稿 p95 增幅**：解決本機 `inconclusive`（95% CI `[+2.79%, +13.85%]`）。
- [ ] **6. 建立每 1 分鐘排程 Worker 並在 Render 實測三項指標（獨立判斷 c）**：實測含冷啟動之單輪總耗時、前一輪未結束時是否重疊、以及每月約 43,200 次執行的實際月費；若耗時常逾 50s 或費用過高，由 Kris 評估改常駐 Worker 或非比賽日降頻。
- [ ] **7. 灰度上線與非比賽時段 Migration**：
  - 非比賽時段設定 `PGOPTIONS="-c lock_timeout=5000"` 執行 `cd backend && alembic upgrade 20261219_0022`；
  - 部署初期維持 `LIFE_ENABLED=false`、`LIFE_PILOT_LEAGUE_IDS=""` 驗證核心正常；
  - 僅先開放單一試辦聯盟並確認 `life_worker_cycle` 日誌進入告警管線。
- [ ] **8. 處理本機開發庫 `statscenter`（目前版本 `0022`、16 張 life 表全空）**：建議維持 `0022` 以對齊工作樹，或依 `REVIEW.md` 步驟先 `pg_dump` 後降回 `0017`。

### 9.2 緊急止血與逐級回退步驟

1. **秒級止血（保留所有資料、不動 DB）**：將 `LIFE_ENABLED=false`（或自 `LIFE_PILOT_LEAGUE_IDS` 移除聯盟、或由管理員關閉聯盟開關）並停用 Worker 排程 → 核心計分、定稿、公開頁零影響。
2. **衍生資料異常修復**：依 §6.1 備份 `pinned / seen_at`、清空衍生表，**在線上 Web 維持 `LIFE_ENABLED=false` 下，對本機指令臨時帶入 `LIFE_ENABLED=true LIFE_PILOT_LEAGUE_IDS="<ids>"` 跑 `worker --once`**（確認卡片數 > 0）並以可執行 SQL 回寫偏好。
3. **資料庫結構回退（0022 → 0017）**：於本機 repo（確認 `pg_dump`/`psql` 主版本 ≥ 伺服器、Supabase 直連或 session pooler、具 DDL 權限）依 §6.3 執行已驗證的 [rollback_0022_to_0017.sh](file:///Users/kris/statscenter/handoff/bl16/rollback_0022_to_0017.sh)（線上 Web 維持 `LIFE_ENABLED=false` 下依序 `backup` → 逐級 `downgrade-step` → 升回時 `upgrade-head` → `restore` → **僅最後一步臨時帶入 `LIFE_ENABLED=true LIFE_PILOT_LEAGUE_IDS="<ids>"` 執行 `replay-and-restore-prefs`**）。

### 9.3 尚未驗證事項

1. **獲准之真實歷史賽季資料影子試算**（SPEC §18）。
2. **Render Linux 容器實機記憶體曲線（含 T31 headless shell）與 Supabase 跨網段真實延遲**。
3. **Render 每 1 分鐘 Cron Job 的容器冷啟動秒數、重疊行為與每月實際費用**。
4. **修復 `app/db/session.py` 連線池死鎖後的 100 並行回顧讀取達標複測**。

---

## 10. 可重跑腳本與證據清單

所有腳本均使用專屬暫存庫 `statscenter_bl16_*`、於檔頭防呆檢查 `app.db.session` 與 `DATABASE_URL`、不讀 `backend/.env`、不碰既有資料庫（注意 `run_pytest.py` 子行程工作目錄為暫存目錄，**測試路徑請傳絕對路徑**）：

| 檔案 | 用途 | 執行指令 |
|---|---|---|
| `handoff/bl16/_env.py` | 隔離暫存庫、啟動防呆、同行程 session 重綁、50ms RSS 監控 | （共用模組） |
| `handoff/bl16/rollback_0022_to_0017.sh` | 真實 CLI 回退／還原腳本（§6.3 唯一來源） | `DATABASE_URL=... bash handoff/bl16/rollback_0022_to_0017.sh <cmd>` |
| `handoff/bl16/uvicorn_entry.py` | 壓測用真實 uvicorn 包裝 | （由壓測腳本啟動） |
| `handoff/bl16/synth_data.py` | 固定種子合成賽季產生器與影子試算 | `/Users/kris/statscenter/backend/.venv/bin/python /Users/kris/statscenter/handoff/bl16/synth_data.py --shadow-trial` |
| `handoff/bl16/bench_finalize_ab_and_reads100.py` | 210+210 交錯 A/B 定稿增幅（Bootstrap CI）＋ 20/35/100 並行讀取 | `/Users/kris/statscenter/backend/.venv/bin/python /Users/kris/statscenter/handoff/bl16/bench_finalize_ab_and_reads100.py` |
| `handoff/bl16/bench_abc.py` | 三組（A/B/C）積壓、重算與 Chromium RSS 基準 | `/Users/kris/statscenter/backend/.venv/bin/python /Users/kris/statscenter/handoff/bl16/bench_abc.py --repeats 3 --port 18616` |
| `handoff/bl16/bench_scale_concurrency.py` | 300/1000 角色封季、參照池修訂、3 分鐘並發＋破壞自測、新舊季隔離 | `/Users/kris/statscenter/backend/.venv/bin/python /Users/kris/statscenter/handoff/bl16/bench_scale_concurrency.py --conc-duration 185` |
| `handoff/bl16/recovery_drill.py` | 四項復原演練（演練 3 直接執行 `rollback_0022_to_0017.sh`） | `/Users/kris/statscenter/backend/.venv/bin/python /Users/kris/statscenter/handoff/bl16/recovery_drill.py` |
| `handoff/bl16/audit_log_privacy.py` | 靜態 AST 15 處 `logger.*` 盤點＋INFO 錯誤路徑動態隱私掃描 | `/Users/kris/statscenter/backend/.venv/bin/python /Users/kris/statscenter/handoff/bl16/audit_log_privacy.py` |
| `handoff/bl16/run_pytest.py` | 於 `statscenter_bl16_pytest_*` 隔離暫存庫跑 pytest | `/Users/kris/statscenter/backend/.venv/bin/python /Users/kris/statscenter/handoff/bl16/run_pytest.py /Users/kris/statscenter/backend/tests` |
| `backend/tests/test_life_bl16_acceptance.py` | 補齊 SPEC §9.2 第 1–3 列、D01、P01 撤銷綁定自動化測試（4 項） | `/Users/kris/statscenter/backend/.venv/bin/python /Users/kris/statscenter/handoff/bl16/run_pytest.py /Users/kris/statscenter/backend/tests/test_life_bl16_acceptance.py -v` |
| `handoff/bl16/results_*.json` | 原始量測與演練證據（含 `results_finalize_ab.json`、`results_reads_100.json`、`results_log_privacy.json`、`results_recovery.json`、`results_scale_concurrency.json`、`results_bench_abc.json`、`results_shadow_trial.json`） | — |
