# BL01 盤點與量測基準

2026-12-18 · sc-coder · 依 [BASEBALL_LIFE_TASKS.md](BASEBALL_LIFE_TASKS.md) BL01、[規格 v1.2](../BASEBALL_LIFE_SPEC_v1.2.md) §9.2、§17.2。

本文只記錄觀察，沒有修改任何應用程式碼、測試、migration 或部署設定。所有數字都來自本機實跑，原始輸出在 [`bl01/results/`](bl01/results/)，這個目錄保留原樣、不再改寫。可用 [`bl01/run_tests.sh`](bl01/run_tests.sh)、[`bl01/run_all.sh`](bl01/run_all.sh) 重跑；重跑一律寫到新的輸出目錄（見附錄）。

> 2026-12-19 依「BL01 — 審查 1」修正：
> - `run_tests.sh` 改成在隔離環境跑：不讀 `backend/.env`、強制本機 storage、用專屬資料庫、不覆寫既有輸出、失敗時以非 0 結束。
> - 更正卡住的場次（第 9 場起）。
> - §4.3 改寫為審查確認的原因。
> - §7 補一列多位記錄員同時定稿。

## 摘要

- **測試基準**：後端 ruff 0 錯誤、pytest **382 passed**（126.7 秒），與交接紀錄的 382 相同，差異 0。前端 lint 0 錯誤 8 警告、vitest 12 檔 82 項通過、build 成功。
- **T31**：在本機實際起服務驗證，背景預產與渲染鎖都照 SPEC §9 運作。定稿後約 1 秒圖片就緒，之後查看一律命中快取；多個請求同時現場產圖時，同一時間只有一個 Chromium。
- **合成賽事**：達到 §17.2 規模，20 場、每場 30 人，全部是合成球員。
- **完賽延遲**：定稿 POST 本身開或關背景預產都在 30 毫秒內。但**開啟背景預產後連續定稿時，從第 9 場起（第 1–8 場正常），伺服器上其他需要資料庫的請求都會被卡住，每次約等一張圖的渲染時間**。本機約 0.9 秒；模擬慢 CPU（每張圖多 3 秒）時約 4 秒。原因是資料庫連線池被背景工作佔滿（詳見 §4.3）。
- **記憶體**：本機程序樹 RSS 加總的峰值約 **620 MB**，其中 Python 約 107–126 MB，渲染時加上 Chromium。這個數字不等於 512 MB 容器內的數字。
- **OOM 初判**：有實質風險，無法排除，需要容器內量測（見 §8）。

---

## 1. 既有測試基準

**機器**：macOS 27.2.1、Apple M5（10 核）、16 GB；Python 3.13.2、Node v23.9.0、npm 11.14.1、PostgreSQL 15.18（Homebrew）。HEAD 是 06397ab，加上暫存中的 T31。

**指令**：見 [`bl01/run_tests.sh`](bl01/run_tests.sh)。下表是 2026-12-18 首次實跑的數字，當時用的是舊版腳本：在 `backend/` 目錄下對共用的 `statscenter` 資料庫執行。新版腳本的執行方式和實跑結果見 §1.1。

| 項目 | 實跑指令 | 結果 | 耗時（`/usr/bin/time` real） |
|---|---|---|---|
| 後端 lint | `cd backend && .venv/bin/ruff check app tests` | All checks passed | 0.03 秒 |
| 後端全套 | `cd backend && .venv/bin/pytest -q` | **382 passed**、1 warning（starlette 的 httpx 棄用警告） | 126.7 秒（pytest 自報 125.65 秒） |
| 前端 lint | `cd frontend && npm run lint` | 0 errors、8 warnings（`react-refresh/only-export-components`，既有） | 2.1 秒 |
| 前端測試 | `cd frontend && npx vitest run` | 12 files、**82 passed** | 3.0 秒 |
| 前端 build | `cd frontend && npm run build`（`tsc -b && vite build`） | 成功；主 JS `index-*.js` 1,684.42 kB（gzip 536.68 kB），有「chunk 超過 500 kB」提示 | 3.6 秒 |

- **與交接紀錄的差異**：後端 382 項與交接紀錄相同，差異 0。同一天稍早另一次全套跑出 382 passed、128.9 秒，可見耗時穩定在約 2 分鐘多。
- **Golden 測試會改寫 PNG**：`fixtures/golden/01_standard_7inning_game/scoreboard.png` 和 `06_walkoff_game/scoreboard.png` 會被重寫。新版 `run_tests.sh` 只還原被改寫的這幾個 PNG 路徑，其他未暫存改動只列出、不碰（見 §1.1）。
- **`results/baseline_tests.log` 是審查時重跑的版本**：這個檔在審查時被重跑覆寫過一次（Kris 同意），內容是審查者的執行結果（382 passed、real 127.75 秒），不是上表首次執行的原始輸出。之後不再改動這個檔。
- **本機環境與 CI 不同**：本機是 Node 23.9 和 Python 3.13，CI 是 Node 20 和 Python 3.11，這次沒有在 Node 20 或 Python 3.11 重跑。

### 1.1 新版 run_tests.sh（審查 1 之後）

```bash
bash handoff/bl01/run_tests.sh                                  # 輸出寫到新的 mktemp 目錄，最後印出完整路徑
BL01_TEST_LOG=/絕對路徑/baseline.log bash handoff/bl01/run_tests.sh   # 指定輸出檔；檔案已存在就中止
```

- **不讀 `backend/.env`**：在 mktemp 建的空工作目錄執行，用 `PYTHONPATH` 指到 `backend/`；pytest 和 ruff 都用完整路徑。執行前先確認工作目錄沒有 `.env`。
- **強制本機 storage**：`STORAGE_BACKEND=local`，`MEDIA_LOCAL_DIR` 指到 mktemp 暫存目錄，`JWT_SECRET=bl01-test-only`；結束時用 trap 清掉暫存目錄。執行前印出 app 實際生效的 `STORAGE_BACKEND` 和資料庫名稱，不符就中止。
- **專用資料庫 `statscenter_bl01_test`**：
  - 由腳本建立、跑完 DROP。
  - `DATABASE_URL` 不是 localhost，或資料庫名稱不是 `statscenter_bl01_test`，就在任何連線之前中止（退出碼 2）。
  - 不會碰共用的 `statscenter`，也不會碰量測用的 `statscenter_bl01`。
- **輸出**：預設寫到新的 mktemp 目錄，完整 log 是 `baseline_tests.log`，各段輸出在 `steps/`；指定位置已存在就中止，也拒絕寫入 `handoff/bl01/results/`。
- **退出碼**：ruff、pytest、lint、vitest、build 任何一段失敗，腳本就以 1 結束。完整輸出寫進 log，畫面只印各段的結束碼、耗時和摘要。
- **Golden PNG**：
  - 執行前如果 golden PNG 已經有未暫存改動，就中止，避免誤還原。
  - 執行後只對「被改寫的 `fixtures/golden/*/scoreboard.png` 路徑」執行 `git checkout --`；其他未暫存改動（例如目前的 `handoff/REVIEW.md`）只列出、不碰。
  - 除此之外沒有任何 git 寫入。

**2026-12-19 實跑結果**：

**退出碼 0**。完整 log 在 `/var/folders/ms/3lctz_rx1sq1c8fxt99_r9j80000gn/T/bl01-tests.i5tgOrz6T2/baseline_tests.log`，是系統暫存目錄，可能被清除。

| 段落 | 結束碼 | 結果 | 耗時 |
|---|---:|---|---|
| 後端 ruff | 0 | All checks passed | 0.02 秒 |
| 後端 pytest | 0 | **382 passed**、1 warning | 129.7 秒 |
| 前端 lint | 0 | 0 errors、8 warnings | 2.0 秒 |
| 前端 vitest | 0 | 12 files、**82 passed** | 3.0 秒 |
| 前端 build | 0 | 成功 | 3.6 秒 |

- **執行時的環境**：工作目錄是暫存目錄、沒有 `.env`；實際生效的是 `STORAGE_BACKEND=local`、資料庫 `statscenter_bl01_test`，跑完已 DROP。
- **Golden PNG**：只還原了被改寫的 2 個 PNG；未暫存的 `handoff/REVIEW.md` 只列出、沒有動。
- **`results/` 沒被動到**：15 個檔的修改時間、大小、SHA1 與修正前的快照完全相同。
- **失敗路徑**：故意讓前端找不到 npm／npx（PATH 只留 node 和 git）實跑一次。前端三段結束碼都是 127，腳本以 **1** 結束，資料庫照樣 DROP。
- **負面測試**：下面各種情況都在連線前中止，退出碼 2，不建立任何暫存目錄或資料庫。執行前後 `statscenter` 的連線數都是 0，交易計數（`pg_stat_database` 的 commit 加 rollback）前後都是 341199。
  - `DATABASE_URL` 指到 `statscenter`。
  - `DATABASE_URL` 指到 `statscenter_bl01`。
  - `DATABASE_URL` 指到非本機主機 `192.0.2.1`。
  - `BL01_TEST_LOG` 指到已存在的檔案，或指到 `handoff/bl01/results/`。
  - `run_all.sh` 的 `BL01_OUT` 指到 `results/` 或其子目錄。

## 2. T31 現況

### 2.1 暫存中的 T31 變更

`git diff --cached --stat` 共 10 個檔：

| 檔案 | 變更 |
|---|---|
| `backend/app/services/report_image.py` | 新增：`ensure_report_image`、`generate_report_image_job`、`session_factory` |
| `backend/app/services/report_render.py` | 模組層級 `render_lock = threading.RLock()`，實際渲染移到 `_render` |
| `backend/app/api/reports.py` | `GET /games/{id}/report/image` 改呼叫共用函式 |
| `backend/app/api/games.py` | `finalize_game` 在 commit 後用 `BackgroundTasks` 排背景工作 |
| `backend/tests/conftest.py` | autouse fixture，預設關掉背景工作 |
| `backend/tests/test_report_image_pregen.py` | 新增 13 個測試 |
| `backend/tests/test_super_admin_readonly.py` | 只改 monkeypatch 的目標 |
| `handoff/REVIEW.md`、`handoff/SPEC.md`、`handoff/TASKS.md` | T31 的規格、任務與審查紀錄（REVIEW 是「T31 — 審查 1：PASS」） |

### 2.2 本機實際運作（SPEC §9）

除了 pytest 的 13 個 T31 測試都通過，還用 `run_all.sh` 起了一個真的 uvicorn 單程序服務（和 `render.yaml` 一樣沒有 `--workers`）、真的開 Chromium 驗證：

| SPEC 條目 | 觀察 | 證據 |
|---|---|---|
| §9.4 定稿後背景產圖 | 開啟預產時 60 次單場定稿全部產出圖片，定稿送出到 `report_images` 寫入 p50 972、p95 984、最大 1,069 毫秒 | `finalize_on.json` 的 single 階段 |
| §9.2 快取命中直接回傳 | 預產後逐場 GET 20 次、4 執行緒並行 GET 20 次，全部 `cached: true`，p95 9／18 毫秒 | on 組的 get_image、get_parallel |
| §9.2 GET 仍是備援 | 關閉預產時 GET 20 次全部 `cached: false`、現場產圖，p50 930 毫秒 | off 組的 get_image |
| §9.3 渲染鎖序列化 | 關閉預產、4 執行緒同時 GET 20 張沒快取的圖：p50 3,704 毫秒，約等於 4 張的渲染時間，代表在排隊。整段同時存在的 Chromium 程序數最多 4，和單獨渲染一張時相同（一個 headless shell 本身就有 4 個程序），所以同時只有一個瀏覽器 | off 組的 get_parallel |
| §9.4 背景失敗不影響定稿 | 量測期間三組伺服器 log 都沒有 `report image pre-generation failed`、Traceback 或連線池逾時。失敗情境由 pytest 覆蓋，這次沒有在活服務上注入失敗 | `server_*.log`、`summary.json` 的 `server_log` |
| §9.3 已知限制 | 鎖只在單一程序內有效；`render.yaml` 目前是單一 worker，所以成立 | 見 §6 |

另外有一項 SPEC §9 沒有提到的副作用，影響延遲，詳見 §4.3。

## 3. 合成賽事

腳本是 [`bl01/seed.py`](bl01/seed.py)，在本機另一個資料庫 `statscenter_bl01` 建立資料（與 pytest 用的 `statscenter` 分開，每組量測前重建，跑完 DROP）。

- **規模**：達到 §17.2 目標，**20 場、每場 30 人**。
  - 4 隊 × 15 名合成球員（名字如「合成A01」），共 60 人。
  - 每隊每場 15 人上場：9 名先發加 6 名代打。
  - 每隊 2 名投手：先發 1 號、救援 15 號，兩人也在打擊名單裡（投打兼任）。
- **資料**：用固定亂數種子 `20261218` 產生，並讓安打、得分、三振、四死球四項跨隊核對全部通過，所以 20 場的 `POST /validate` 都是 `ok`，定稿不會停在 `needs_confirmation`。
- **寫入方式**：
  - 聯盟、帳號、賽季、球隊、球員、賽程用 ORM 直接建立。
  - 打擊順序、打擊、投球、每局得分、全隊合計走真正的 API（in-process TestClient），和記錄員的路徑相同。
- **不含**：沒有幽靈球員、轉隊、雙重賽、明確零與未知的區別等 §14 情境，那是 BL04 的範圍。也沒有任何真實資料。

## 4. 完賽延遲

### 4.1 量測方法

- **流程**：[`bl01/run_all.sh`](bl01/run_all.sh) 跑三組，每組都重建資料庫並重新產生合成賽事，再起一個新的單程序 uvicorn。
  - **off**：關閉背景預產。由 `serve.py` 在量測程序內把 `report_image.generate_report_image_job` 換成不做事，和 conftest 的做法相同，沒改應用程式碼。
  - **on**：開啟背景預產，即目前暫存中的 T31 行為。
  - **on-slow**：開啟背景預產，並把 `report_render._render` 包一層，先睡 3 秒再真的渲染（仍在鎖內），用來模擬正式環境較慢的 CPU。這是模擬，不是正式環境的實測值。
- **計時**：客戶端（`measure.py`）用 `time.perf_counter()` 量 HTTP 來回時間，同一台機器。
  - 每個定稿樣本記三個數字：`POST /finalize` 本身、POST 前取 `data_version` 的 `GET /games/{id}`、以及兩者合計的「週期」。
  - 要重複定稿同一批比賽，會先 `reopen`，這一步不計時。
- **單場定稿**：一次定稿一場；開啟預產時等圖片寫入，關閉時靜置 0.5 秒，才做下一場。off／on 各 3 輪 × 20 場 = 60 個樣本，on-slow 1 輪 20 個樣本。
- **多場連續定稿**：20 場一場接一場，不等背景工作。分兩種：
  - **consecutive**：共用同一條 keep-alive 連線，像同一個瀏覽器分頁。
  - **consecutive_fresh**：每場都開新連線，像不同使用者。
  - 樣本數同上。
- **百分位**：用最近秩法（nearest-rank）。

### 4.2 結果（單位：毫秒）

**定稿 `POST /finalize` 本身：**

| 組 | 情境 | 樣本 | p50 | p95 | 最大 |
|---|---|---:|---:|---:|---:|
| off | 單場 | 60 | 13 | 18 | 25 |
| off | 連續（同連線） | 60 | 7 | 11 | 14 |
| off | 連續（新連線） | 60 | 8 | 11 | 16 |
| on | 單場 | 60 | 8 | 10 | 12 |
| on | 連續（同連線） | 60 | 14 | 17 | 28 |
| on | 連續（新連線） | 60 | 13 | 14 | 15 |
| on-slow | 單場 | 20 | 10 | 12 | 12 |
| on-slow | 連續（同連線） | 20 | 11 | 16 | 26 |
| on-slow | 連續（新連線） | 20 | 10 | 12 | 14 |

**定稿週期（`GET /games/{id}` 加上 `POST /finalize`），也就是使用者在伺服器上實際排到的時間：**

| 組 | 情境 | 樣本 | GET p50 | GET p95 | 週期 p50 | 週期 p95 | 週期最大 |
|---|---|---:|---:|---:|---:|---:|---:|
| off | 單場 | 60 | 3 | 5 | 16 | 22 | 30 |
| off | 連續（同連線） | 60 | 2 | 3 | 9 | 14 | 19 |
| off | 連續（新連線） | 60 | 2 | 4 | 10 | 15 | 21 |
| on | 單場 | 60 | 2 | 2 | 10 | 12 | 15 |
| on | 連續（同連線） | 60 | **899** | **928** | **914** | **942** | 959 |
| on | 連續（新連線） | 60 | **902** | **926** | **916** | **940** | 943 |
| on-slow | 單場 | 20 | 2 | 3 | 12 | 15 | 15 |
| on-slow | 連續（同連線） | 20 | **3,940** | **4,008** | **3,952** | **4,020** | 4,060 |
| on-slow | 連續（新連線） | 20 | **3,937** | **3,980** | **3,947** | **3,991** | 3,991 |

**背景產圖：**

| 組 | 單場：定稿到圖片寫入 p50／p95／最大 | 連續 20 場：最後一場回應後到 20 張圖都好 | 沒產出的圖 |
|---|---|---|---|
| on | 972／984／1,069 | 7.4–7.5 秒（6 次） | 0 |
| on-slow | 4,040／4,095／4,307 | 31.7–31.8 秒（2 次） | 0 |

### 4.3 觀察：開啟預產後連續定稿會佔滿資料庫連線池

- **現象**：開啟預產後連續定稿，第 1–8 場的週期約 10–33 毫秒；從第 9 場起，每一場 POST 前的 `GET /games/{id}` 都要等約一張圖的渲染時間。on 組 6 輪、on-slow 組 2 輪，共 8 輪原始資料都是這樣。本機約 0.9 秒，on-slow 約 4 秒。
  - 換成每場新開連線，結果一樣，所以這是整台伺服器層級的阻塞，不是單一連線。
  - POST 本身還是十幾毫秒，因為它排到的時候正好有一條連線被釋放出來。
- **證據**：`measure.py` 每 100 毫秒取樣 `pg_stat_activity`。連續定稿期間，伺服器對資料庫的連線峰值是 15–16 條，其中 `idle in transaction` 有 **15 條**，剛好是 SQLAlchemy 預設上限（`pool_size` 5 加 `max_overflow` 10；`app/db/session.py` 沒有另外設定）。關閉預產時峰值只有 1 條。
- **原因**：由審查者獨立重現，並讀原始碼確認（見 `handoff/REVIEW.md`「BL01 — 審查 1」）。審查者另建暫時資料庫，把渲染換成睡 1 秒，連續定稿 12 場，結果也是第 1–8 場快、第 9–12 場每場卡約 1 秒，連線峰值 15、`idle in transaction` 15。原因是三個環節疊加：
  1. **request 的連線要等背景工作結束才釋放，而且停在 `idle in transaction`**：
     - `finalize_game` 的 `Depends(get_db)` 是 FastAPI 0.139.2 預設的 request 範圍，`get_db()` 的 `db.close()` 要等回應連同 `BackgroundTasks` 全部跑完才執行。
     - `games.py` 在 `db.commit()` 之後又呼叫 `db.refresh(game)`，在 `autocommit=False` 下重新開了一個交易，所以這條連線在整段背景產圖期間都停在 `idle in transaction`。
  2. **背景工作在等渲染鎖之前，就借了第二條連線**：`generate_report_image_job` 一開始就建立新的 session，並執行 `db.get(Game, …)` 和 `ensure_report_image` 的快取查詢，然後握著這條連線在 `render_lock` 前排隊。單場定稿時連線峰值是 2（2 條 `idle in transaction`），可直接佐證一場定稿同時佔 2 條。
  3. **連線池上限 15**：`app/db/session.py` 沒有設定 `pool_size`／`max_overflow`，用 SQLAlchemy 預設的 5＋10＝15。前 7 場佔走 14 條，第 8 場用到第 15 條仍能快速完成；從第 9 場起，`GET /games/{id}` 全部要等連線池。
- **影響**：
  - 在這段期間，**任何**需要資料庫的請求（記錄員存檔、看 boxscore、其他聯盟的使用者）都要排隊等連線。
  - 前端定稿成功後會轉到 boxscore 頁，那一頁的請求也會被擋到。
  - SQLAlchemy 取連線的預設逾時是 30 秒。正式環境的 CPU 若讓單張圖渲染超過約 30 秒，排隊的請求可能直接逾時、回錯誤。這次在 3 秒延遲下沒有發生（log 裡 0 次連線池逾時），也沒有正式環境的實測值。
- **與 §17.2 門檻的關係**：門檻是「完賽延遲 p95 增加不逾 10%」。只看 POST 本身大致持平；但看使用者週期，本機連續定稿的 p95 從 14 毫秒變成 942 毫秒，遠超 10%。單場、間隔定稿時不受影響。
- 依指示只記錄，沒有動手修。

## 5. 記憶體

[`bl01/memwatch.py`](bl01/memwatch.py) 每 100 毫秒用 `ps` 取樣 uvicorn 程序及其所有子孫程序的 RSS 並加總，包含 Playwright driver 和 Chromium 子程序。

| 組 | 整段程序樹峰值 | Python 根程序：閒置起點 → 最高 | 不渲染時的程序樹 | 同時 Chromium 程序數上限 |
|---|---:|---|---:|---:|
| off | 623 MB（出現在現場產圖的 GET） | 107 → 125 MB | 約 105–113 MB | 4 |
| on | 623 MB（出現在定稿後的背景產圖） | 107 → 126 MB | 約 108–111 MB | 4 |
| on-slow | 614 MB | 107 → 119 MB | — | 4 |

- 渲染一張圖時，程序樹會從約 110 MB 升到約 600–620 MB。增加的約 500 MB 是 Playwright driver（Node）加上一個 headless Chromium（4 個程序），畫布是 2048×1280。
- 開或關預產的**峰值相同**：鎖讓同時只有一個瀏覽器。差別在於開啟預產後，**每次定稿都會**經歷一次 Chromium 峰值；原本只在第一次有人看時才會。
- 整段量測後，Python 根程序從 107 MB 漲到約 125 MB，還不足以判斷是否有洩漏，需要長時間觀察。
- **這不等於 512 MB 容器內的數字**：
  1. 本機是 macOS arm64，不是 Linux 容器，也沒有 cgroup 限制。
  2. 各程序的 RSS 直接相加，會把共用頁面（共享函式庫、Chromium 多程序共用的記憶體）重複計算，所以偏高。
  3. 但 cgroup 也會把 page cache 等計入，加上 Linux 版 Chromium 和中文字型（`fonts-noto-cjk`）的行為不同，所以也可能偏低。
  4. 本機沒有 Docker，無法量容器內的峰值。

## 6. 部署設定（只讀）

讀過 `render.yaml`、`backend/Dockerfile`、`frontend/Dockerfile`、`frontend/vercel.json`、`.github/workflows/ci.yml`、`DEPLOY.md`。

| 項目 | 現況 | 對野球人生的意義 |
|---|---|---|
| 後端主機 | Render `type: web`、`plan: free`、`runtime: python`，`rootDir: backend` | 512 MB 是 §17.2 的前提；CPU 規格與閒置休眠依 Render 方案而定，未在本機驗證 |
| 程序數 | `startCommand: uvicorn app.main:app --host 0.0.0.0 --port $PORT`，沒有 `--workers` | **單一 worker**：T31 的程序內渲染鎖因此成立；改成多 worker 鎖就不夠 |
| 背景工作 | 只有一個 web 服務，**沒有獨立的工作程序**（worker／cron 服務） | 戰報背景產圖、未來 BL10 的結算工作都只能和 API 共用同一個程序、同一份記憶體與連線池；程序重啟時，還沒跑完的 `BackgroundTasks` 會消失 |
| Python 版本 | `render.yaml` 沒指定 `PYTHON_VERSION`；`pyproject.toml` 寫 `>=3.11`；Dockerfile 和 CI 是 3.11；本機 3.13.2 | 正式環境實際版本要到 Render 後台確認 |
| Chromium | `buildCommand: pip install -e . && playwright install --with-deps chromium`；`report_render.py` 找不到瀏覽器時會在執行期自行安裝 `--only-shell` | Playwright 版本沒釘死（`>=1.47`），本機是 1.62.0；執行期自我修復安裝本身會吃記憶體（模組註解記載 2026-12-08 曾因此超過 512 MB） |
| 中文字型 | 只有 Dockerfile 裝 `fonts-noto-cjk`；Render 原生 Python 環境沒有（DEPLOY.md 有說明） | 正式環境的渲染結果與記憶體可能和本機不同 |
| 資料庫 | `DATABASE_URL` 由 Render 環境變數提供（Supabase）；程式用 SQLAlchemy 預設連線池（5＋10） | 背景工作會增加同時連線數（見 §4.3）；Supabase 方案的連線上限沒有查證 |
| migration | `render.yaml` 沒有部署前 migration 指令；DEPLOY.md 寫要手動 `alembic upgrade head` | 野球人生新增 migration（BL05、BL10）時，要納入手動上線步驟 |
| Storage | `STORAGE_BACKEND: supabase` | 戰報 PNG 存在 Supabase Storage |
| 前端 | `vercel.json`：`framework: vite`、`npm run build`、輸出 `dist`、SPA rewrite；Node 版本沒指定 | CI 和 `frontend/Dockerfile` 用 Node 20；本機是 23.9 |
| CI | GitHub Actions：後端 Python 3.11 加 `postgres:15-alpine`，跑 `ruff` 和 `pytest -q`；前端 Node 20，跑 lint、build、test | CI 沒有任何效能或記憶體量測 |

## 7. 未能量測項目

| 項目 | 原因 | 需要誰提供什麼 |
|---|---|---|
| 512 MB 容器內記憶體峰值（cgroup） | 本機沒有 Docker 和 Linux；macOS 程序樹 RSS 不等於容器數字 | 要嘛允許安裝 Docker 或提供 Linux VM，用 `backend/Dockerfile` 加 `--memory=512m` 重跑 `run_all.sh`；要嘛由 Kris 提供 Render 後台的記憶體圖表 |
| 正式環境的單張渲染時間、CPU 限制下的延遲 | 不可碰正式環境；on-slow 的 3 秒只是模擬 | Kris 決定是否開一個與正式環境同規格的 staging 服務，或提供 Render 的 log 和指標 |
| 正式環境的完賽延遲（含 Supabase 網路往返） | 本機資料庫在同一台機器，定稿約 10 毫秒，沒有網路延遲 | staging 環境或正式環境的 APM 指標 |
| Supabase 連線上限與連線池行為 | 沒有 Supabase 權限；§4.3 的連線池佔滿在正式環境的影響未知 | Kris 提供 Supabase 方案與 pooler 設定（只讀） |
| Linux 加中文字型的渲染結果與記憶體 | 本機是 macOS 字型 | 容器內量測（同第一項） |
| UAT（記錄員實際操作） | 沒有 UAT 環境和測試人員 | Kris 安排 UAT 與聯盟記錄員 |
| 一季歷史資料的規模、品質與可用性 | 只用合成資料；不可碰正式資料 | Kris 核准可用的歷史資料來源與去識別方式（§18 影子試算） |
| §17.2 的 100 並行回顧讀取、整季重算、遊戲開關三組比較 | 野球人生的 API 和結算還不存在 | BL16 完成後再量 |
| 程序重啟時遺失的背景工作與補漏時間 | 需要在正式環境的部署與休眠情境下觀察 | staging 環境 |
| Render 閒置休眠後的冷啟動（含第一次啟動 Chromium） | 只有正式或 staging 環境才有 | staging 環境 |
| Node 20／Python 3.11 下的測試與 build | 本機是 Node 23.9 和 Python 3.13；CI 用 20 和 3.11 | 看 CI 下一次的結果；或允許本機用 `npx node@20` 重跑前端 |
| Python 程序長時間記憶體趨勢（是否洩漏） | 每組量測只有幾分鐘 | 長時間浸泡測試（可延伸 `run_all.sh`），或正式環境的指標 |
| 多位記錄員同時 `POST /finalize`（物化視圖 refresh 的鎖競爭與連線池尖峰） | 目前 `consecutive` 和 `consecutive_fresh` 都是單一客戶端依序連發，沒有真正同時送出；每次定稿都會 `REFRESH MATERIALIZED VIEW`，同時定稿時的鎖等待，以及它和 §4.3 連線池佔滿疊加的情況都沒量到 | 由 planner 決定是否在後續任務（例如 BL16 或戰報修復單）加上並行定稿情境；可延伸 `measure.py`，不需要外部資源 |

## 8. OOM 風險初判（只寫觀察）

**判斷：有實質 OOM 風險，目前無法排除。** 依據如下：

1. **本機數字已經超過上限**：不渲染時程序樹約 110 MB；渲染一張圖時加總約 600–620 MB，超過 512 MB，也超過 §17.2 的 400 MB 門檻。這個加總會重複計算共用頁面，實際的不重複用量應該比較低，但沒有容器內量測，無法證明會在 400 MB 以下。
2. **鎖有效，但是「一個」Chromium 本身就是主要風險**：T31 的鎖確實讓同時只有一個瀏覽器（同時 Chromium 程序數最多 4，等於一個瀏覽器），所以不會因為多場同時產圖而疊加。但只要單一 Chromium 加上 Python 就超過容器上限，鎖也幫不上忙。
3. **預產讓峰值出現得更頻繁**：開啟背景預產後，每次定稿都會啟動一次 Chromium；原本只有第一次有人看才會。峰值高度不變，但暴露的次數變多，而且集中在記錄員剛完賽的時候。
4. **其他會增加記憶體的因素**：
   - `report_render.py` 找不到瀏覽器時會在執行期執行 `playwright install`，模組註解記載 2026-12-08 曾因此超過 512 MB。
   - 正式環境的中文字型和 Linux Chromium 行為與本機不同。
   - Python 根程序在量測中從 107 MB 漲到約 125 MB，趨勢未明。
5. **不屬於 OOM，但同樣影響試辦門檻**：§4.3 的連線池佔滿，會讓連續定稿時整台伺服器的請求延遲增加約一張圖的渲染時間。在正式環境較慢的 CPU 下，可能接近 30 秒的取連線逾時。

依 BASEBALL_LIFE_TASKS.md「若 BL01 發現 OOM，另開戰報修復單」：本次**沒有實際觀察到 OOM**（本機沒有記憶體上限），但上面的數據足以支持先做容器內量測。至於是否另開修復單，由 planner 決定。

## 附錄：腳本與重跑方式

| 檔案 | 用途 |
|---|---|
| `bl01/run_tests.sh` | 既有測試基準（§1、§1.1）。在隔離的工作目錄執行，用專屬資料庫 `statscenter_bl01_test`（建立後 DROP）；輸出預設寫到新的 mktemp 目錄，`BL01_TEST_LOG` 可指定檔案（已存在就中止）；任何一段失敗就以非 0 結束；只還原被改寫的 golden PNG 路徑 |
| `bl01/run_all.sh` | 一鍵跑 §3–§5：重建 `statscenter_bl01`、合成賽事、off／on／on-slow 三組量測、整理結果；跑完 DROP 量測資料庫並刪除臨時目錄（`KEEP_DB=1` 可保留資料庫）。輸出預設寫到新的 mktemp 目錄，`BL01_OUT` 可指定「還不存在」的目錄，拒絕寫入 `results/`。可調 `ROUNDS`（預設 3）、`SLOW_DELAY`（預設 3 秒）、`PORT`（預設 8765） |
| `bl01/_env.py` | 安全檢查：只允許本機的 `statscenter_bl01`，必須明確設定 `STORAGE_BACKEND=local`，工作目錄不能有 `.env`（避免讀到 `backend/.env`）；輸出目錄由 `BL01_RESULTS_DIR` 指定，不可指向 `handoff/bl01/results/` |
| `bl01/setup_db.py` | 重建量測資料庫並跑 `alembic upgrade head` |
| `bl01/seed.py` | 合成聯盟與 20 場賽事 |
| `bl01/serve.py` | 單程序 uvicorn；`--pregen off` 與 `--render-delay` 都只在量測程序內替換 |
| `bl01/measure.py` | 延遲量測，並取樣 `pg_stat_activity` |
| `bl01/memwatch.py` | 程序樹 RSS 取樣 |
| `bl01/summarize.py` | 在輸出目錄產生 `summary.md` 和 `summary.json` |
| `bl01/results/` | 2026-12-18 首次量測的原始輸出，保留原樣、腳本不會再寫入：`machine.txt`、`finalize_*.json`、`mem_*.csv`、`server_*.log`、`summary.*`、`run_all.log`、`manifest.json`；`baseline_tests.log` 是審查時重跑的版本（見 §1） |

```bash
bash handoff/bl01/run_tests.sh   # 約 2.5 分鐘；輸出到新的 mktemp 目錄
bash handoff/bl01/run_all.sh     # 約 10 分鐘；輸出到新的 mktemp 目錄（或 BL01_OUT=<不存在的目錄>）
```

已知瑕疵：on 組 get_parallel 階段的 DB 連線取樣是空的（表中顯示 None），不影響其他階段。
