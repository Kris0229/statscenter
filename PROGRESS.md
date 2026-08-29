# 棒壘聯盟成績管理系統 — 進度摘要

最後更新：2026-08-29

## 已完成功能

**帳號與租戶隔離**
- super_admin / admin / power / user 四種角色；super_admin 建立聯盟並指派各聯盟 admin
- 所有查詢皆以 `league_id` 隔離，跨聯盟存取一律回 404（不洩漏資源是否存在）
- super_admin 帳號透過一次性腳本 `python -m app.db.bootstrap_superadmin`（env 指定帳密）建立，刻意不開放任何 API 建立

**球隊 / 球員名單**
- 手動新增球員、Excel 匯入（附加／取代兩種模式，取代需二次確認）、範本下載
- 球員帳號建立、隊長帳號建立
- 守位主表（每聯盟依運動別 baseball/softball 各自預設清單，壘球用「自由手」取代「短外野手」）

**成績輸入（計分表）**
- 陣容／打擊／投手／逐局比分／隊伍總計，皆以 `data_version` 樂觀鎖控制，衝突回 409
- 打序空白列預設 1~9，代打／延伸第 10 棒以後皆為手動編輯；儲存後依打序重新遞增排序
- 每格即時顯示 未儲存(琥珀)／已儲存(薄荷綠)／錯誤(紅)／唯讀(灰) 狀態，列尾狀態膠囊 + 表尾圖例
- 成績輸入格全面中文標籤（不再是英文縮寫）
- 殘壘（LOB）已移除，不追蹤
- 定稿四項一致性檢查（安打/得分/三振/保送+觸身，皆為 batting vs 對方 pitching 交叉比對），不通過需二次確認強制定稿
- 完賽 → 重開修訂 → 修正 → 重新定稿的完整流程，重開會使戰報快取的 `data_version` 跟著失效

**Boxscore / 戰報**
- Boxscore 全面中文化，行動裝置僅顯示關鍵欄位（其餘於平板/桌機寬度才顯示）
- 2048×1280 戰報計分板 PNG（Playwright 產圖），支援 7/9 局、延長賽、和局、未打半局、長隊名截斷，皆已實際 render 驗證過版面正確
- 戰報圖以 `(game_id, variant, template_version, data_version)` 快取，重開/修正後自動失效重產
- MVP 選擇（僅限已完賽/重開中的比賽，下拉自該場出賽球員中選）
- Excel 匯出：排行榜、單場 Boxscore

**排行榜 / 戰績排名**
- 球員個人打擊／投手排行榜（率值三位小數，ERA/WHIP 兩位，依規定門檻可切換僅顯示達標者）
- 球隊勝負戰績排名（新功能）：全聯盟一起排，或依球隊「分組」（跟著賽季走，逐季可重新設定）分開排；和局不列入勝率分母；admin 可在頁面內直接編輯各隊分組

**列印 / 行動裝置**
- Boxscore、戰報文字頁皆有 A4 白底黑字列印版
- 排行榜／球員頁／Boxscore 行動寬度改key-column優先表格；成績輸入與名單管理頁在行動寬度直接不開放（路由層擋，非僅 CSS 隱藏）

**PWA**
- 可加到主畫面、離線橫幅、有新版本提示更新（不強制 reload）

**Golden Dataset（BUILD_SPEC §9）**
- `/fixtures/golden` 下 12 個情境全部建立完成（標準7局賽、限時5局賽、主隊末局不打下半、延長賽、限時和局無勝敗投手、再見安打、15人打序含代打、雙聯盟同名球員、球員轉隊、完賽-重開-修正-重定稿、Excel匯入邊界情況、跨聯盟存取阻擋）
- `input.json`/`expected.json` 由 `backend/tests/test_golden_dataset.py` 實際跑過真實 API 產生（非手算），DB 自動編號已正規化，重新產生可逐位元組重現
- 標準賽與再見安打兩情境另有實際 render 出的 `scoreboard.png`

**示範資料**
- `python -m app.db.seed`（冪等）建立「示範聯盟 A（棒球）/B（壘球）」，各兩隊、9 名球員、3 場已完賽比賽（老虎隊 2 勝 1 敗）

## 測試現況

- 後端：163 個 pytest 全數通過，ruff 無警告，migration 現行 head 為 `20260827_0009`
- 前端：17 個 vitest 全數通過，`npm run build`／`npm run lint` 皆乾淨（僅 10 個既有、與本次改動無關的警告）

## 正式環境狀態

- 後端：`statscenter-api.onrender.com`（Render 免費方案，Supabase Postgres + Storage）
- 前端：`statscenter-kappa.vercel.app`（Vercel）
- push 到 GitHub main 會自動觸發雙邊重新部署，但 **migration 不會自動套用**，每次含新 migration 的 push 都要手動到 Render Shell 跑 `alembic upgrade head`
- 本次 session 排除的正式環境事故（皆已修復）：
  1. Supabase 免費專案閒置自動 pause，導致所有觸碰 DB 的請求 500（呈現為看似 CORS 被擋，實際是 500 沒帶 CORS header）→ 手動於 Supabase 後台喚醒解決
  2. 正式環境 migration 落後 5 個版本（卡在 `0003`）→ 已確認無既有比賽資料後執行 `alembic upgrade head` 補齊
  3. Render 原生 Python 執行環境的 Playwright Chromium 在 build 階段裝好，但 runtime 讀不到執行檔 → 已修正為執行階段自我修復（偵測到該錯誤時當場補裝再重試一次）

## 已知落後於原始規格書的地方（刻意，非疏漏）

- `users.role='super_admin'` 取代規格書寫的 `users.is_super_admin` 布林欄位
- `season_rosters` 為「首次出賽才建立」的懶惰快照表，而非規格書設想的常態維護表；球隊管理員名單仍是扁平 `players` 表，未做規格書原本設想的 `players → league_players → season_rosters` 三層身份拆分
- 球員跨聯盟識別（規格書設想「一個帳號跨多聯盟」）在現行 schema 下不存在，每個聯盟是獨立身份 — 已知差異，非 bug
- 沒有 `PATCH /players/{id}` 轉隊端點，球員轉隊目前只能直接改資料庫（`Player.team_id`）

## 尚待你決定的事項

- BUILD_SPEC §10 開放項目：影片 MVP 是否要自架（目前僅外部連結）、無登入公開歷史頁是否需要、同賽季雙重註冊是否要開放（需轉隊生效日/資格規則）
- 是否要幫球員轉隊補一個正式的 API 端點（目前只能直接改 DB）
- 是否要把示範資料塞進正式環境（`python -m app.db.seed`，冪等安全）
- 根目錄 `files/`、`範例圖/`、兩個 `dawn-field.png` 原始檔仍未加入版控，等你決定去留
- git commit 作者身份目前是自動偵測的 placeholder（`Kris Cheng <kris@MacBook-Air.local>`），要改的話用 `git config --global user.name/user.email`

## 正式環境功能待驗證

- 戰報圖 CJK 中文字型在 Render 原生 Python 環境是否正確顯示（Chromium 缺執行檔的問題剛修好，還沒實際看過正式環境產出的圖片）
