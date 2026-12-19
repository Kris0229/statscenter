# BL04 聯盟資料能力盤點與試算資料說明

2026-12-19 · 依 `handoff/BASEBALL_LIFE_TASKS.md` BL04、`BASEBALL_LIFE_SPEC_v1.2.md`（§2.4、§3.1.2、§3.1.3、§3.4、§3.6、§10.1、§14、§15.1）盤點現有後端程式。

本文只盤點現況、規則草案、降級方式與決策清單，不修改任何應用程式碼、資料庫結構或既有測試；亦**不建議新增任何記錄員必填欄位**。對應的合成試算資料與驗證腳本放在 [`handoff/bl04/`](bl04/)。

---

## 判定口徑定義

依規格 §14，每個來源欄位與事件分為三類：

- **有完整記錄**：資料庫欄位型別、寫入路徑與跨隊／模型檢核足以區分有效值與缺漏，且語意與野球人生所需一致。
- **未記錄**：目前資料庫與 API 完全沒有對應欄位或資料表。
- **無法判定**：欄位存在，但因預設值為 `0`（`NOT NULL`）、缺少跨隊檢核、可 `force=true` 繞過、或語意與真實事實不同（例如表定時間不等於實際開賽時間），系統無法僅憑資料庫內容區分「未填／未記」與「真實值為 0／真實發生」。

---

## 1. 聯盟資料能力清單

### 1.1 §14 核心資料來源與欄位盤點

| 來源 | 欄位 | 型別／預設值／NULL | 寫入 API | 檢核／約束 | 能力判定 | 說明與風險 |
|---|---|---|---|---|---|---|
| `Game` | `season_id` | `BigInteger` / 無 / `NOT NULL` (`models/game.py:38-40`) | `POST /games` (`games.py:125-129`), `POST /seasons/{id}/games/import` (`schedule_import.py:93-97`) | FK `seasons.id`，同 `league_id` 檢查 (`games.py:111-115`) | **有完整記錄** | 場次必歸屬單一聯盟與賽季。 |
| `Game` | `game_date` | `Date` / 無 / `NOT NULL` (`models/game.py:41`) | 同上 | Pydantic `date` 驗證 (`schemas/game.py:29`) | **有完整記錄** | 僅存日期、無時區；台灣試辦視同 `Asia/Taipei` 日曆日。 |
| `Game` | `start_time` | `Time` / 無 / `NULL` (`models/game.py:42`) | `POST /games`, `PATCH /games/{id}`, `import_schedule` | 無；`Time` 不含時區；可不填 | **無法判定** | 實務多為表定開賽時間，未驗證為實際開球時間，且多數場次可為 `NULL`（詳 §2.b）。 |
| `Game` | `status` | `game_status_enum` / `'scheduled'` / `NOT NULL` (`models/game.py:53-55`, `enums.py:23-26`) | `POST /games`, `PATCH /games/{id}`, `POST /finalize`, `POST /reopen`, `POST /void` | `PATCH` 禁止直接設 `'final'` (`games.py:160-161`)；`finalize` 與 `reopen`/`void` 驗證 `data_version` | **有完整記錄** | 只有 `status == 'final'` 可計入正式成績與角色結算。 |
| `Game` | `data_version` | `Integer` / `0` / `NOT NULL` (`models/game.py:58`) | 每次 `PUT lineup/innings/team-totals/batting/pitching` 與 `POST finalize` 遞增 (`games.py:315,368,417,502,595,653`) | 寫入端點一律 `_require_current_version` 409 擋舊版 (`games.py:79-83`) | **有完整記錄（含已知缺口）** | **注意**：`PATCH /games/{id}` 改 `mvp_roster_id`、`POST /reopen`、`POST /void` **均不遞增 `data_version`**（`games.py:166-188,674-730`），BL10/BL12 不可只靠 `data_version` 偵測這三種異動。 |
| `Game` | `mvp_roster_id` | `BigInteger` / 無 / `NULL` (`models/game.py:61-63`) | `PATCH /games/{id}` (`games.py:170-180`) | FK `season_rosters.id`；只驗同聯盟且屬主客隊之一 (`games.py:171-177`) | **無法判定** | 可於 `final` 後直接修改、不遞增 `data_version`；API 未檢核該員是否同賽季或實際出賽；未設時為 `NULL`，無法分辨「聯盟未評 MVP」與「本場從缺」。 |
| `Game` | `finalized_at` | `DateTime(tz=True)` / 無 / `NULL` (`models/game.py:73`) | `POST /finalize` (`games.py:652`) | 寫入伺服器 UTC 時間 | **無法判定（不可代開賽時間）** | 代表記錄員按完賽時間，且 `reopen` 後再定稿會被覆寫，不可當作實際開賽時間。 |
| `Game` | `code` | `Text` / 無 / `NULL` (`models/game.py:69`) | `POST /games`, `PATCH`, `import_schedule` | 無唯一性或格式約束 | **無法判定（不可代場序）** | 自由文字，無法保證可解析為同日場序（詳 §2.c）。 |
| `SeasonRoster` | `id` (`roster_id`) → `player_id` | `BigInteger` / 無 / `NOT NULL` (`models/roster.py:178-182`) | 由 `put_lineup`／`put_pitching_lines` 透過 `resolve_roster_by_number` 惰性建立 (`roster_snapshot.py:16-49`) | `UNIQUE (season_id, team_id, player_id)` + partial unique `active` per `(season_id, player_id)` (`models/roster.py:167-175`) | **有完整記錄** | 能將任何非 Ghost 列可靠對應到唯一 `player_id` 與該場 `team_id`。但為惰性建立，未上場者不會有列（詳 §2.g）。 |
| `SeasonRoster` | `status` (`active`/`inactive`) | `entity_status_enum` / `'active'` / `NOT NULL` (`models/roster.py:185-187`) | `POST /players/{id}/transfer` 設舊列為 `'inactive'` (`players.py:126-132`)；轉回原隊時重新設 `'active'` (`roster_snapshot.py:36-40`) | 僅反映目前當季狀態，無生效起訖日期 | **無法判定（歷史轉隊日）** | 可跨 `active`/`inactive` 歸人，但無法只靠 `SeasonRoster` 得知未出賽日期時球員在原隊或新隊（詳 §2.d）。 |
| `GameLineup` | `id` (`lineup_id`), `roster_id`, `ghost_no`, `bat_order`, `sub_index`, `is_pinch` | `roster_id` 可 `NULL`（僅 Ghost）；`sub_index` 預設 `0`；`is_pinch` 預設 `false` (`models/game.py:140-154`) | `PUT /games/{id}/lineups/{team_id}` (`games.py:257-323`) | `ck_game_lineups_ghost_xor` 強制 `roster_id` 與 `ghost_no` 二擇一；`uq_game_lineups_slot (game_id, team_id, bat_order, sub_index)` | **有完整記錄（歸人）／無法判定（出場事實）** | 僅代表「排入打序」，不保證實際上場；`is_pinch` 不區分代打、代跑、代守；Ghost 行無法對應 `player_id`（詳 §2.e、§2.f）。 |
| `GameLineup` | `position_id` | `BigInteger` / 無 / `NULL` (`models/game.py:154`) | `PUT /games/{id}/lineups/{team_id}` (`games.py:288-289`) | FK `positions.id`，須屬同聯盟；可 `NULL` | **無法判定** | 可不填；每列僅存單一守位、無守備局數或換守紀錄；聯盟可透過 `POST /positions` 自訂守位代碼（`api/positions.py:39-57`）。 |
| `BattingLine` | `pa` | `SmallInteger` `Computed("ab+bb+hp+sh+sf", persisted=True)` / `NOT NULL` (`models/game.py:180-182`) | DB 計算生成，隨 `PUT /games/{id}/batting/{team_id}` 寫入 (`games.py:469-510`) | 非負 CHECK (`ck_batting_nonneg`) | **有完整記錄** | 核心計算值；`pa > 0` 為最可靠的打擊出賽證據。 |
| `BattingLine` | `ab`, `h`, `so`, `bb`, `hp`, `r` | `SmallInteger` / `0` / `NOT NULL` (`models/game.py:175-190`) | `PUT /games/{id}/batting/{team_id}` (`schemas/batting.py:6-21`) | `ck_batting_nonneg`、`ck_batting_h_min`；`game_validation.py` 跨隊核對 `h`、`r`、`so`、`bb+hp`（但可 `force=true` 繞過，`games.py:647`） | **有完整記錄（`ab/h/so/bb+hp/r`）** | 跨隊四項檢核提供強驗證；惟 `bb` 與 `hp` 僅核對合計，若聯盟不拆記需留意（見 §1.2 保送）。前端新列皆預設 `0`（`BattingGrid.tsx:42-48`）。 |
| `BattingLine` | `b2`, `b3`, `hr`, `rbi`, `sh`, `sf`, `sb`, `cs`, `gidp` | `SmallInteger` / `0` / `NOT NULL` (`models/game.py:178-193`) | `PUT /games/{id}/batting/{team_id}` | 僅 `h >= b2+b3+hr` 與非負 CHECK；**無任何跨隊檢核** | **無法判定** | 預設皆為 `0`，無法從資料本身分辨「聯盟未記錄長打／打點／盜壘／犧牲打」與「該場確實為 0」（詳 §2.a）。 |
| `BattingLine` | `e`（個人失誤） | `SmallInteger` / `0` / `NOT NULL` (`models/game.py:194`) | `PUT /games/{id}/batting/{team_id}` (`schemas/batting.py:21` 註解 `optional`) | `_check_errors_advisory` 在兩隊總和皆為 `0` 時直接跳過 (`game_validation.py:125-128`) | **無法判定** | 規格與程式已明言只記團隊失誤的聯盟會把個人 `e` 全部留 `0`，絕不可當作「零失誤」（詳 §2.a）。 |
| `PitchingLine` | `roster_id`, `ghost_no`, `seq` | `roster_id` 可 `NULL`（僅 Ghost）；`seq` 預設 `1` (`models/game.py:232-234`) | `PUT /games/{id}/pitching/{team_id}` (`games.py:540-603`) | `ck_pitching_lines_ghost_xor`、`uq_pitching_lines_game_roster_seq`、`ck_pitching_lines_ghost_no_decision` | **有完整記錄** | 獨立於 `game_lineups`，不打擊的投手也可獨立記列；同場可多筆 `seq`（需先按人聚合）。 |
| `PitchingLine` | `outs`, `so`, `r`, `h`, `bb`, `hp` | `SmallInteger` / `0` / `NOT NULL` (`models/game.py:235-244`) | `PUT /games/{id}/pitching/{team_id}` (`schemas/pitching.py:10-21`) | `ck_pitching_nonneg`、`ck_pitching_er_le_r`；`h`/`r`/`so`/`bb+hp` 有跨隊檢核（可 `force=true`）；`outs` 無跨隊檢核 | **有完整記錄（`outs > 0`、`so`）／無法判定（`outs == 0` 或零值事件）** | 局數換算只用 `outs`；但全部預設 `0`（`PitchingGrid.tsx:49-56`），若記錄員未填被安打或四死球而強制完賽，零值不可視為「零安打／零保送」。 |
| `PitchingLine` | `bf`, `ab`, `np`, `hr`, `er`, `wp` | `SmallInteger` / `0` / `NOT NULL` (`models/game.py:236-246`) | `PUT /games/{id}/pitching/{team_id}` | 僅 `er <= r` 與非負 CHECK；**無 `bf >= ab+bb+hp` 或 `bf >= outs` 檢核** | **無法判定** | `bf` 預設 `0` 且無檢核，未記面對打者數時會是 `0`；影響 CTL 事件與「0 出局投手出賽」判定。 |
| 團隊正式比分 | `GameInning.away_runs`, `home_runs` | `away_runs` `NOT NULL`；`home_runs` 可 `NULL`（下半局未打，`models/game.py:77-79,95-96`） | `PUT /games/{id}/innings` (`games.py:345-376`) | `inning_no > 0`, `>= 0`, `uq_game_innings_game_inning`；`_check_runs` 核對逐局總分與個人 R 及對手投手 R | **有完整記錄** | 戰績表正式勝負即由 `GameInning` 加總（`standings.py:41-56,92-100`）。**注意**：`boxscore.py:153-162` 的 `home_totals.r`/`away_totals.r` 是用 `sum(batting.r)` 計算，若以 `force=true` 跳過得分核對會與 `GameInning` 不一致；BL08 必讀 `game_innings`。 |
| 團隊失誤／殘壘 | `GameTeamTotals.errors`, `lob` | `errors` 預設 `0` `NOT NULL`；`lob` 可 `NULL` (`models/game.py:113-114`) | `PUT /games/{id}/team-totals` (`games.py:395-426`) | `errors >= 0`；團隊失誤不可攤給個人 | **無法判定（失誤，因預設 0）／未記錄（個人守備）** | 團隊失誤與個人無關，依 §14 不可攤派給個人。 |
| 守備延伸 | 守備局數、實際換守、捕手盜壘阻殺 | 無欄位 | 無 | 無 | **未記錄** | `models/game.py` 無守備局數、無守位異動表、無捕手阻殺欄位（`BattingLine.cs` 是**跑者盜壘失敗被阻殺**，非捕手阻殺）。 |
| 出勤／賽季 | 當場可出賽名單（板凳）、`Season` 起訖日與封季狀態 | 無欄位／無表 (`models/roster.py:48-73`) | 無 | 無 | **未記錄** | 無法證明確定缺賽，也無法由 `Season` 可靠切分賽季三等分（詳 §2.g、§2.h）。 |

---

### 1.2 §15.1 每場事件表（試算組 R1）能力判定

| # | §15.1 事件條件 | 屬性與基礎值（上限） | 依賴欄位 | 目前系統判定 | 證據與試辦處理說明 |
|---|---|---|---|---|---|
| 1 | 正式出賽 | 八項各 `0.30`，STA 再 `+0.80`（1 次） | `BattingLine.pa`、`PitchingLine.outs`/`bf`、非零投打列 | **有完整記錄（有打席或投球者）／無法判定（純代跑／純守備）** | `pa > 0` 或 `outs > 0` 或 `bf > 0` 可靠判定；僅排入 `game_lineups` 且全 0 歸為「未知」，不發（詳 §3）。 |
| 2 | 出賽且球隊勝 | 八項各 `0.05`，STA 再 `+0.20`（1 次） | 正式出賽 + `GameInning` 總分 + `SeasonRoster.team_id` | **有完整記錄** | 依 `game_innings` 正式比分判勝負（同 `standings.py:41-56,92-100`），和局不發；跨隊以當場 `SeasonRoster.team_id` 判定。 |
| 3 | 安打 | CON `0.80`/支（上限 3） | `BattingLine.h` | **有完整記錄** | `models/game.py:185`；`_check_hits` 跨隊核對 (`game_validation.py:45-57`)。 |
| 4 | 二壘打、三壘打、全壘打 | POW `0.80`/`1.00`/`1.50`（取最高 2 筆，另計安打） | `BattingLine.b2`, `b3`, `hr` | **無法判定** | 皆 `NOT NULL server_default="0"` (`models/game.py:186-188`)，無跨隊檢核；雖 `h >= b2+b3+hr`，但聯盟若只記總安打 `h` 不填長打明細，全為 `0` 與真無長打無法分辨。須聯盟開關確認有記長打明細才啟用。 |
| 5 | 打點 | POW `0.80`（有打點計 1 次） | `BattingLine.rbi` | **無法判定** | 預設 `0` (`models/game.py:189`)，無任何檢核；未記 RBI 的聯盟會全為 `0`。須聯盟開關確認後啟用。 |
| 6 | 保送或觸身 | EYE `0.80`/次（合計上限 2） | `BattingLine.bb`, `hp` | **有完整記錄** | 兩欄合計受 `_check_bb_hp` 跨隊核對 (`game_validation.py:99-113`)。惟 §3.1.3「選到保送」挑戰排除觸身球，若聯盟未拆記 `bb` 與 `hp` 須由開關停用該挑戰。 |
| 7 | 盜壘成功 | SPD `1.00`/次（上限 2） | `BattingLine.sb` | **無法判定** | 預設 `0` (`models/game.py:191`)，無任何檢核；未記盜壘時不得把 `sb=0` 判為 SPD 未達標。須聯盟開關確認後啟用。 |
| 8 | 確認守備且個人零失誤 | DEF `0.80`（1 次） | `BattingLine.e` + 守備出場證據 | **無法判定** | 雙重缺口：(1) `e` 預設 `0` 且 `_check_errors_advisory` 把全 0 當未填 (`game_validation.py:125-128`)；(2) 無守備局數或實際守備出場證據。**試辦預設停用**。 |
| 9a | 奪三振（投手） | ARM `0.80`/K（上限 3） | `PitchingLine.so` | **有完整記錄** | `models/game.py:243`；`_check_so` 跨隊核對 (`game_validation.py:84-96`)。 |
| 9b | 外野出場 | ARM `0.80`（上限 1） | `GameLineup.position_id` → `Position.code` (`LF`/`CF`/`RF`) | **無法判定** | `position_id` 可為 `NULL` (`models/game.py:154`)、無守備局數、無法確認實際有守外野而非純排先發，且壘球 `SF`（自由手，`position_seed.py:37`）及自訂守位歸類未定。**試辦預設停用**。 |
| 10 | 面對至少 3 人，四死球為 0 且被安打 ≤ 1 | CTL `1.00`（1 次） | `PitchingLine.bf`, `bb`, `hp`, `h` | **無法判定** | `bf` 預設 `0` 且無任何檢核 (`models/game.py:237`)；`h/bb/hp` 預設 `0` 且可 `force=true` 完賽，無法區分未填與零。**試辦預設停用**，須聯盟開關確認 `bf` 與投球明細完整記錄才啟用。 |
| 11 | 投球取得出局數 | STA 每滿 3 出局 `0.80`（上限 3） | `PitchingLine.outs` | **有完整記錄（正值）** | `outs >= 3` 必為記錄員顯式輸入（預設為 `0`），局數換算只用 `outs` (`models/game.py:235`, `boxscore.py:116`)。 |
| 12 | 犧牲觸擊或高飛犧牲打 | CON、STA 各 `0.80`/次（合計上限 2） | `BattingLine.sh`, `sf` | **無法判定** | 皆預設 `0` (`models/game.py:178-179`)，無跨隊檢核；雖計入 `pa`，但記錄員若習慣全填進 `ab` 而不拆記 `sh`/`sf` 會全為 `0`。須聯盟開關確認後啟用。 |
| 13a | 單場 ≥ 3 安（猛打賞） | CON `2.00`（1 次） | `BattingLine.h >= 3` | **有完整記錄** | 同事件 #3，`h` 受 `_check_hits` 覆蓋。 |
| 13b | 正式 MVP | STA `2.00`（1 次） | `Game.mvp_roster_id` | **無法判定** | `models/game.py:61-63`；定稿後可經 `PATCH /games/{id}` 設定且**不遞增 `data_version`** (`games.py:166-188`)，API 未檢查當場出賽與同賽季。**試辦預設停用**（或待 MVP 變更觸發重算機制完成且聯盟啟用）。 |

---

## 2. 八種邊界情況逐節盤點

### 2.a 未知與零的區別

- **目前資料長相**：
  - `BattingLine` 全部 16 個輸入整數欄（`ab, bb, hp, sh, sf, r, h, b2, b3, hr, rbi, so, sb, cs, gidp, e`）皆為 `SmallInteger, nullable=False, server_default="0"`。
  - `PitchingLine` 全部 12 個輸入整數欄（`outs, np, bf, ab, h, hr, bb, hp, so, r, er, wp`）皆為 `SmallInteger, nullable=False, server_default="0"`。
  - Pydantic schema（`BattingLineIn`、`PitchingLineIn`）與前端新增空白列函式（`blankBattingLine`、`blankPitchingLine`）一律預填 `0`。
  - 全系統只有 `GameInning.home_runs` 與 `GameTeamTotals.lob` 以 `NULL` 區分「未進行／未填」與 `0`。
- **能否可靠判定**：
  - **否**（除受跨隊四項檢核覆蓋的正向計數外，對任何「以 0 為利多條件」或無跨隊檢核的欄位皆無法區分「未記錄」與「真實為 0」）。
  - 尤其是 `BattingLine.e`，`_check_errors_advisory` 明確將「兩隊個人 `e` 總和為 0」視為未填而直接跳過，即使 `GameTeamTotals.errors > 0` 也不報警。
  - `PitchingLine.bf` 與 `BattingLine.b2/b3/hr/rbi/sb/cs/sh/sf` 沒有任何跨隊核對。
  - 即使跨隊四項核對（`h`, `r`, `so`, `bb+hp`）失敗，記錄員仍可帶 `force=true` 定稿。
- **程式碼證據**：
  - `backend/app/models/game.py:77-79,96`（`GameInning.home_runs` 可 `NULL`）
  - `backend/app/models/game.py:113-114`（`GameTeamTotals.errors` 預設 `0`、`lob` 可 `NULL`）
  - `backend/app/models/game.py:175-194`（`BattingLine` 全 `NOT NULL server_default="0"`）
  - `backend/app/models/game.py:235-246`（`PitchingLine` 全 `NOT NULL server_default="0"`）
  - `backend/app/schemas/batting.py:6-21`、`backend/app/schemas/pitching.py:10-21`
  - `frontend/src/pages/scoreEntry/BattingGrid.tsx:42-48`、`frontend/src/pages/scoreEntry/PitchingGrid.tsx:49-56`
  - `backend/app/services/game_validation.py:116-140`（`_check_errors_advisory` 全 0 跳過）
  - `backend/app/api/games.py:645-648`（`force=true` 可繞過跨隊檢查）
- **降級方式**（對應規格 **§3.1.2、§14、§15.1**）：
  - 凡無法區分未填與零的欄位，由聯盟能力開關預設為「無法判定」並停用對應事件，介面標示「本聯盟未記錄」。
  - 停用「確認守備且個人零失誤」（DEF）與未開關確認下的 CTL（四死球為 0 且被安打 ≤ 1）。
  - 缺少該項可觀測性的場次不計入 §3.2／§15.1 一致性觀察窗（倍率維持 `1.0`），不視為未達標。
  - 對應挑戰（例如「選到保送」在未拆記 `bb`/`hp` 時）採順延處理，不判失敗。

---

### 2.b 實際開賽時間（`Game.start_time` 與 `finalized_at`）

- **目前資料長相**：
  - `Game.game_date` 必填（`Date`）；`Game.start_time` 選填（`Time`，無時區）；`Game.finalized_at` 為完賽當下伺服器寫入的 UTC 時間戳。
  - 建賽（`POST /games`）與賽程匯入（`POST /seasons/{id}/games/import`）的 `start_time` 是排程階段輸入的「表定開賽時間」，並無「實際開球時間」欄位或開賽按鈕。
- **能否可靠判定**：
  - **否**。`start_time` 既可為 `NULL`，有填時也只是表定時間，延遲開賽或臨時換場時不會自動更新；`finalized_at` 是賽後登錄完賽的時間（甚至可能是隔天補登，且重開再定稿會被覆寫），絕不能代替實際開賽時間。
- **程式碼證據**：
  - `backend/app/models/game.py:41-42,73`（`game_date`, `start_time`, `finalized_at`）
  - `backend/app/schemas/game.py:27-35,38-44`（`start_time: time | None = None`）
  - `backend/app/api/games.py:125-129,652`（`game.finalized_at = datetime.now(timezone.utc)`）
  - `backend/app/api/schedule_import.py:93-97`（匯入表定時間）
- **降級方式**（對應規格 **§3.1.3、§10.1、§14「時間基準」**）：
  - 嚴禁以 `finalized_at` 或 `created_at` 代替開賽時間。
  - 只有可信 `game_date` 而無可信開賽時分時：
    - 季中創角自「創角次日（聯盟時區 `Asia/Taipei`）」起計角色能力成長，避免賽後創角倒填。
    - 「下一場挑戰」只顯示自訂目標，暫不自動鎖定／自動授章（§3.1.3）。
  - 聯盟若能確保 `start_time` 反映實際開賽時間（或後補實際開賽時間），再開啟能力開關並重播。

---

### 2.c 雙重賽與同日場序

- **目前資料長相**：
  - `Game` 沒有 `game_seq`、`doubleheader_no` 或同日順序欄位，也無同日場次唯一約束。
  - `Game.code` 為可 `NULL` 的自由文字（例如 `G1`、`IMP-G1`、中文或空值），沒有強制排序格式。
  - 既有查詢排序：`list_games` 按 `Game.id`；`boxscore._running_avg_as_of` 與 `player_stats.build_gamelog` 按 `(Game.game_date, Game.id)`。
- **能否可靠判定**：
  - **否**（當同一隊或同一球員在同一 `game_date` 有 ≥ 2 場 `final` 比賽，且沒有可信且相異的 `start_time` 時，無法確定哪一場先打）。若管理員先建第二場、後建第一場，或補建賽事，`Game.id` 與實際先後相反。
- **程式碼證據**：
  - `backend/app/models/game.py:26-74`（無場序欄位）
  - `backend/app/api/games.py:101`（`order_by(Game.id)`）
  - `backend/app/services/boxscore.py:23-36`（`(game_date, id)` 截斷順序）
  - `backend/app/services/player_stats.py:200`（`order_by(Game.game_date, Game.id)`）
- **降級方式**（對應規格 **§3.1.3、§3.6、§14「時間基準」**）：
  - 同日有多場且無法確定實際先後時：
    - 屬性試算依 §14 採決定性穩定排序 `(game_date, game_id)` 執行，並在結果中明示 `ordering_reliable = false`（順序待確認）；未啟用可信開賽時間前，表定 `start_time` 不參與預設排序（是否允許表定 `start_time` 參與排序列於 §5 #2 由 Kris／聯盟決定）。
    - **不自動發放依先後判定的挑戰章**，避免雙重賽誤判順序或重複發章；改採自訂目標顯示。
    - 後續補登實際開賽時間或確認場序後，由重播機制（BL12）重算。

---

### 2.d 季中轉隊（`season_rosters` 的 `active` 與 `inactive` 列）

- **目前資料長相**：
  - `SeasonRoster` 採 `(season_id, team_id, player_id)` 唯一，並以部分唯一索引 `ux_season_rosters_active_player` 保證同季同人最多一筆 `status='active'`。
  - 執行 `POST /players/{id}/transfer` 時，系統在同一個交易內更新 `Player.team_id`／`number`，把當季舊 `SeasonRoster` 改為 `status='inactive'`，並寫一筆 `AuditLog(entity='player', action='transfer')`。新球隊的 `SeasonRoster` 要等到該員在新隊第一次排入打序或投球時才惰性建立。
  - 若同季又轉回原隊，`get_or_create_season_roster` 會直接把原 `inactive` 列改回 `active` 並覆寫 `number`/`positions`。
  - 重開轉隊前舊比賽重新存檔時，`resolve_roster_by_number` 透過 `game_team_roster_ids`（先刪前取聯集）允許匹配舊 `inactive` 列；但有一個**文件已載明的已知限制**：若原隊已有新 `active` 球員沿用該舊背號，重存舊比賽會優先對應到新球員。
- **能否可靠判定**：
  - **對已出賽場次：可以可靠判定**（每筆 `GameLineup.roster_id` 與 `PitchingLine.roster_id` 都明確指向當時的 `SeasonRoster`，可取得唯一 `player_id` 與該場代表隊 `team_id`）。
  - **對未出賽場次（轉隊精確生效日）：無法僅靠 `SeasonRoster` 可靠判定**（`SeasonRoster` 無 `effective_from`/`effective_to` 日期；且轉回原隊時舊列被覆寫，連 `created_at`/`updated_at` 都不代表轉隊時間）。
- **程式碼證據**：
  - `backend/app/models/roster.py:151-194`（`SeasonRoster` 結構與部分唯一索引）
  - `backend/app/api/players.py:73-153`（`transfer_player` 標記舊列 `inactive` 並寫 `AuditLog`）
  - `backend/app/services/roster_snapshot.py:16-110`（惰性建立、轉回原隊重啟用、重開舊賽解析與 L82-85 已知限制）
  - `backend/app/services/player_stats.py:114-129`（同季多隊合併為一列）
- **降級方式**（對應規格 **§10.1、§14**）：
  - BL08 聚合必透過 `roster_id → SeasonRoster.player_id` 跨 `active` 與 `inactive` 兩者歸人，同聯盟同季同一 `player_id` 保留同一個野球人生角色。
  - 每場的代表隊與勝負一律以當場 `GameLineup.team_id`／`PitchingLine.team_id`（等同 `SeasonRoster.team_id`）為準，絕不可用 `Player.team_id`（目前所屬隊）回推舊比賽。
  - 依 §14 原文「**未列入當時球隊的賽事不進入序列**」（針對隊籍歸屬，而非出賽與否）：因現行 `SeasonRoster` 缺少轉隊生效起訖日、無法回推未出賽當日的隊籍，試辦期搭配 §2.g 關閉缺賽規則，避免因隊籍不明而將非當時所屬球隊的賽事誤納入缺賽序列。

---

### 2.e 代跑與只上場守備（出場證據）

- **目前資料長相**：
  - `GameLineup` 只有 `bat_order`、`sub_index`、`is_pinch`（boolean）與 `position_id`（可 `NULL`）。
  - `is_pinch` 不區分代打（PH）、代跑（PR）或代守；系統沒有守備局數表、沒有代跑／代守事件表。
  - `put_lineup` 與 `put_batting_lines` 是兩支獨立 API，且 `finalize_game` 不檢查打序上每位球員都有 `BattingLine` 或 `pa > 0`。
  - 若一位球員只代跑且未得分也未盜壘／被阻殺，或只上場守備且沒輪到打擊也沒失誤，其 `BattingLine` 全部欄位皆為 `0`（或根本無 `BattingLine` 列），與「排進預備名單但整場沒上場」在資料上完全無法區分。
- **能否可靠判定**：
  - **純守備無失誤、純代跑無數據：否（未記錄）**。
  - **代跑且留下 `r > 0`／`sb > 0`／`cs > 0`（但 `pa == 0`）**：資料上有非零跑壘紀錄可作間接證據，但目前並無「已核實代跑」旗標，需由產品／聯盟規則決定是否視為核實代跑出賽。
- **程式碼證據**：
  - `backend/app/models/game.py:117-155`（`GameLineup` 欄位）
  - `backend/app/models/game.py:157-194`（`BattingLine` 無守備局數、無代跑標記）
  - `backend/app/api/games.py:257-324,469-510,625-672`（打序與打擊分離，完賽不檢核 `pa > 0`）
- **降級方式**（對應規格 **§14「出賽認定」、§3.1.2**）：
  - 僅排入 `game_lineups` 且無投球、打擊全零值（`pa == 0` 且無任何核實非零出場事實）者，一律判為 **`UNKNOWN`（未知）**：不給出賽基礎成長、不累計連續缺賽、並中斷缺賽連續性。
  - 無守備出場證據時，不推算守備局數，不發 DEF（無失誤）與 ARM（外野出場）。
  - 「一起上場」挑戰（§3.1.3）明確規定「名單登錄或排定先發不足以證明出賽」，遇 `UNKNOWN` 順延不授章。

---

### 2.f 幽靈球員（`ghost_no`）

- **目前資料長相**：
  - `GameLineup` 與 `PitchingLine` 均支援 `roster_id IS NULL` 搭配 `ghost_no >= 1`（同場同隊唯一），顯示為 `Ghost #n`。
  - Ghost 列不連結 `season_rosters` 與 `players`，`number_snapshot` 為 `NULL`，且不可設任何勝敗救援旗標，也無法被設為 `Game.mvp_roster_id`（FK 指向 `season_rosters.id`）。
  - 不同場次的 `Ghost #1` 沒有任何跨場關聯。
- **能否可靠判定**：
  - **可 100% 可靠識別為 Ghost（`roster_id IS NULL AND ghost_no IS NOT NULL`）**；但**絕對無法判定其真實球員身分**。
- **程式碼證據**：
  - `backend/app/models/game.py:129-137,147,151-153`（`ck_game_lineups_ghost_xor`、`ux_game_lineups_ghost`）
  - `backend/app/models/game.py:210-222,232-233`（`ck_pitching_lines_ghost_xor`、`ck_pitching_lines_ghost_no_decision`）
  - `backend/app/api/games.py:220-225,290-298,555-582`
  - `backend/app/services/boxscore.py:63-74,111-120`
- **降級方式**（對應規格 **§14**）：
  - BL08 讀取時以 `roster_id IS NULL` 明確識別並排除於個人角色結算之外，不產生角色卡片或 `life_events`。
  - **嚴禁**依背號、打序或姓名猜測歸屬給任何真實球員。
  - Ghost 列的攻守數據仍保留在該場球隊／對手成績中（不影響其他真實球員的勝負與個人統計）；若日後管理員重開比賽將 Ghost 改登錄為真實球員並重新定稿，再透過 BL12 重播補算該球員。

---

### 2.g 板凳名單與缺賽

- **目前資料長相**：
  - `players` 表只記錄各隊「目前在籍（`status='active'`）」與「離隊（`status='left'`）」的球員，沒有歷史入隊／離隊時間軸（`created_at` 只是帳號／名單建檔日，不代表球季入隊日）。
  - `season_rosters` 採惰性建立：整季還沒上場過的球員根本沒有 `season_rosters` 列。
  - 系統沒有任何「當場登錄可出賽名單」「板凳名單」「請假／傷兵紀錄」資料表。
- **能否可靠判定**：
  - **否（完全未記錄）**。某球員未出現在某場 `GameLineup`／`PitchingLine`，無法區分「在板凳待命沒被派上場」「請假缺席」「比賽當天尚未加入該隊」或「已轉隊／離隊」。
- **程式碼證據**：
  - `backend/app/models/roster.py:99-194`（`Player`、`SeasonRoster`）
  - `backend/app/services/roster_snapshot.py:1-8,16-49`（明確註解 `season_rosters` 只在首度出賽時惰性建立）
- **降級方式**（對應規格 **§14「出賽認定」、§10.1、§3.4**）：
  - 無法提供「當場可出賽名單」與「可靠未出賽證據」前，**缺賽退化規則預設全面關閉**（對應 §10.1「可靠出勤才啟用缺賽規則」）。
  - 未出現在該場記錄的球員一律視為「未知／未記錄」，**不累計連續缺賽、不扣屬性，且中斷既有的缺賽連續性**。
  - 依硬性原則，**不得要求記錄員額外填寫板凳或請假名單**。

---

### 2.h `Season` 的起訖日期與封季（素人出身流派三等分）

- **目前資料長相**：
  - `Season` 僅有 `id, league_id, year, name, innings_per_game, pa_qualifier_factor, ip_qualifier_factor, is_current, created_at`。
  - **沒有** `start_date`、`end_date`、`closed_at` 或賽季狀態（`open`/`closed`）欄位。
  - `api/seasons.py` 僅提供 `GET /seasons` 與 `POST /seasons`，沒有 `PATCH /seasons/{id}` 與封季 API；新建 `is_current=True` 的賽季時，只會把舊賽季 `is_current` 設為 `False`，不會檢查是否仍有 `in_progress`/`reopened` 場次，也不會鎖定舊賽季。
- **能否可靠判定**：
  - **否（未記錄）**。
  - 不能拿 `Season.created_at` 當開季日（管理員可能提前數月建季，或開季後才補建）；也不能拿已排賽程的 `min(game_date)`～`max(game_date)` 動態切三等分，因為賽季進行中新增補賽或延賽會導致前／中／後三段界線漂移，違反 §15.1「按開季凍結的賽季日期均分三段」與重播一致性要求。
- **程式碼證據**：
  - `backend/app/models/roster.py:48-73`（`Season` model）
  - `backend/app/schemas/season.py:6-24`（`SeasonCreate`/`SeasonOut`）
  - `backend/app/api/seasons.py:23-62`（無修改與封季端點）
- **降級方式**（對應規格 **§15.1「流派」、§13.3**）：
  - 無開季凍結之可靠起訖日期時，**「素人出身」流派全季成長權重降級為 `1.0`**（不套用前 1/3 ×0.7、後 1/3 ×1.5）。
  - 封季流程留待 BL14 於野球人生模組建立獨立的賽季結算／封季狀態與檢查（封季前檢核有無 `reopened`/`in_progress` 比賽，不靜默封季）。

---

## 3. 出賽認定：可實作判定規則草案（供 BL08）

依據規格 §14「出賽認定」，在讀取範圍限定為「同一 `league_id`、同一 `season_id`、且 `Game.status == 'final'`」後，對每一場比賽執行以下兩階段聚合與判定：

### 3.1 聚合前置步驟（避免重複與歸人錯誤）

1. **排除 Ghost 列**：凡 `GameLineup.roster_id IS NULL` 或 `PitchingLine.roster_id IS NULL`（即 `ghost_no IS NOT NULL`），不參與個人歸人，記錄為 `UNIDENTIFIED_GHOST` 供稽核摘要，絕不依背號猜身分。
2. **跨狀態歸人**：透過 `roster_id → SeasonRoster.player_id` 對應真實球員，**不得過濾 `SeasonRoster.status == 'active'`**（保留季中轉隊前 `inactive` 快照）。
3. **先分別聚合再合併**：
   - 打擊面：對同一 `(game_id, player_id)`，彙整所有 `GameLineup` 及其對應 `BattingLine`（若 `GameLineup` 有列但無對應 `BattingLine`，視打擊數值全 `0` 並標記 `has_batting_line = false`）；所有數值欄位加總，收集 `position_codes` 與 `team_id`（取 `GameLineup.team_id`）。
   - 投球面：對同一 `(game_id, player_id)`，彙整所有 `PitchingLine`（涵蓋同場多筆 `seq`）；所有數值欄位加總，旗標取邏輯 OR，收集 `team_id`（取 `PitchingLine.team_id`）。
   - 合併：將兩者依 `(game_id, player_id)` 做 full outer merge，每位球員在同一場比賽**最多產生一筆**出賽判定與一張賽後回顧卡（二刀流只計一次出賽）。
4. **正式比分與代表隊**：代表隊取該球員當場的 `team_id`（投打皆有時必同隊）；該場正式比分一律以 `SUM(GameInning.home_runs)` 對 `SUM(GameInning.away_runs)` 判定勝負（和局為 `tie`，不發勝利成長），絕不使用 `SUM(BattingLine.r)`。

### 3.2 逐條判定規則與現況支撐度

依序套用下列規則（命中第一條即定案）：

| 優先序 | 規則名稱 | 判定條件（針對單一 `final` 場次的單一 `player_id`） | 判定結果 | 現有資料是否撐得住 |
|---|---|---|---|---|
| R1 | 正式打擊出賽 | `batting.pa > 0`（使用 DB 持久化計算欄 `BattingLine.pa`） | **`APPEARED`**（`basis="batting_pa"`） | **撐得住**（`models/game.py:180-182`） |
| R2 | 正式投球出賽 | `pitching.outs > 0` **OR** `pitching.bf > 0` **OR**（存在 `PitchingLine` 且 `pitching.h + pitching.bb + pitching.hp + pitching.so + pitching.r + pitching.er + pitching.wp + pitching.np > 0`） | **`APPEARED`**（`basis="pitching"`；若同時滿足 R1 則標 `two_way=true`，仍只計 1 次出賽） | **撐得住**（涵蓋「未取出局 `outs == 0` 但已投球面對打者」情境） |
| R3 | 間接代跑出賽（條件式） | 不滿足 R1/R2，但存在 `BattingLine` 且 `batting.r + batting.sb + batting.cs > 0` | **若聯盟開關啟用 `accept_indirect_pinch_run` → `APPEARED`（`basis="indirect_pinch_run"`）；預設關閉 → `UNKNOWN`** | **部分撐得住**（僅涵蓋留下得分／盜壘／阻殺數據的代跑；無數據代跑仍無法區分，須 Kris 拍板，見 §5 #4） |
| R4 | 僅排打序／零值／純守備無核實證據 | 存在 `GameLineup` 或 `PitchingLine` 列，但未達 R1–R3（包含 `is_pinch=true` 或有 `position_id` 但數據全 0、或僅有打序無打擊列） | **`UNKNOWN`**（不給出賽分、不累計缺賽、中斷缺賽連續性） | **撐得住降級，撐不住正向認定**（無守備局數與代跑／代守核實旗標） |
| R5 | 確定缺賽 | 未出現於該場 `GameLineup` 與 `PitchingLine`，且具備「當場可出賽名單」＋「可靠未出賽證據」 | **`ABSENT_VERIFIED`** | **目前完全撐不住**（無可出賽名單表；M1 試辦期此規則不觸發，改落入 R6） |
| R6 | 未出現在該場記錄（預設兜底） | 該球員角色活躍，但未出現於該場任何 `GameLineup`／`PitchingLine`，且無當場可出賽名單 | **`UNKNOWN`**（或 `NOT_IN_ROSTER_EVIDENCE`：不計出賽、不累計缺賽、中斷缺賽連續性） | **撐得住降級**（對應 §10.1 停用缺賽退化） |

> **補充邊界**：若記錄員對某場同時在打擊與投球都寫入全 0 列（例如預填投手但未上場），R2 因所有計數皆為 0 不會誤判為 `APPEARED`，正確落入 R4 (`UNKNOWN`)。

---

## 4. 給 BL05、BL08、BL09 的實作建議

### 4.1 給 BL05（`life` 模組、聯盟能力開關與規則集快照）

1. **能力開關設計**：依 §14 與 §16.2，在聯盟能力設定（及每版 `life_rulesets` 快照）至少提供三態值：`complete`（有完整記錄）、`not_recorded`（未記錄）、`undetermined`（無法判定），並保留「按場次覆寫」擴充點。
2. **試辦預設開關建議**（保守預設，不假設記錄員有填選填欄）：

| 能力開關 key（建議） | 試辦預設值 | 對應影響 |
|---|---|---|
| `batting_core` (`pa/ab/h/bb+hp/so`) | `complete`（試辦前需向聯盟確認，見 §5 #3） | 出賽、安打 CON、猛打賞 CON、保送+觸身 EYE |
| `pitching_core` (`outs/so`) | `complete` | 投球出賽、投球局數 STA、奪三振 ARM |
| `official_score_innings` | `complete` | 球隊勝場加成（限讀 `game_innings`） |
| `batting_extra_base` (`b2/b3/hr`) | `undetermined`（聯盟確認有記才改 `complete`） | 二／三壘打、全壘打 POW |
| `batting_rbi` | `undetermined`（同上） | 打點 POW |
| `batting_steals` (`sb/cs`) | `undetermined`（同上） | 盜壘 SPD |
| `batting_sacrifices` (`sh/sf`) | `undetermined`（同上） | 犧牲觸擊／高飛犧牲打 CON、STA |
| `batting_bb_separate`（`bb` 獨立於 `hp`） | `undetermined`（同上） | §3.1.3「選到保送」挑戰 |
| `player_fielding_errors` (`batting.e`) | `undetermined`（**預設關閉**） | 確認守備且個人零失誤 DEF |
| `outfield_appearance` (`position_id` 守位) | `undetermined`（**預設關閉**） | 外野出場 ARM |
| `pitching_bf_control` (`bf` + 零四死/低安打) | `undetermined`（**預設關閉**） | CTL 控球達標事件 |
| `game_mvp` (`mvp_roster_id`) | `undetermined`（**預設關閉**） | 正式 MVP STA 加成（須併同解決 `data_version` 同步） |
| `reliable_start_time` | `not_recorded`（**預設關閉**） | 季中創角精確起算時點、下一場挑戰自動鎖定／授章 |
| `reliable_doubleheader_order` | `not_recorded`（**預設關閉**） | 同日雙重賽排序與挑戰授章 |
| `game_available_roster` | `not_recorded`（**預設關閉**） | 缺賽退化（連續缺賽 ≥ 3 場） |
| `season_frozen_dates` | `not_recorded`（**預設關閉**） | 素人出身流派三等分權重 |
| `accept_indirect_pinch_run` | `undetermined`（待 Kris 決定） | `pa=0` 且 `r+sb+cs > 0` 是否認定出賽 |

3. **聯盟時區與賽季凍結日期欄位**：建議在 BL05（或 BL14）的 `life` 設定表（非修改核心 `Season` 必填）保存聯盟時區（預設 `Asia/Taipei`）與選填的開季凍結起訖日，不動記錄員流程。

### 4.2 給 BL08（正式賽事聚合層）

1. **正式比分來源**：一律從 `game_innings` 彙總，**不可**呼叫 `boxscore.py` 取 `line_score.home_totals.r`（該處實為 `sum(batting.r)`，在 `force=true` 繞過得分核對時會與正式比分不符）。
2. **跨狀態 `SeasonRoster` 歸人**：查詢時不可加 `SeasonRoster.status == 'active'` 過濾，確保季中轉隊前後所有 `final` 場次都歸入同一 `player_id`，同時保留每場各自的 `team_id`。
3. **先分別加總再合併**：先以 `(game_id, player_id)` 分別加總打擊與投球，再外連合併，避免單場多列或二刀流造成乘法重複；二刀流只計一次出賽。
4. **保留攻守差額**：如「客隊打者 9 安 vs 主隊投手被打 8 安」，各自保留個人原始數據，絕不平帳、不扣減。
5. **未取出局投手**：`outs == 0` 但 `bf > 0`（或有投球計數非零）仍認定 `APPEARED`。
6. **明確輸出可觀測性標記**：對每場每人的聚合結果同時輸出各事件／屬性的 `observable` 布林（結合聯盟能力開關＋該場覆寫），讓 BL09 不必猜 `0` 是未知還是零。
7. **直接沿用試算資料**：將 [`handoff/bl04/dataset.json`](bl04/dataset.json) 納入 BL08 自動化測試，逐案驗證 `expected`。

### 4.3 給 BL09（§15 R1 計算引擎）

1. **試辦預設停用事件**（在對應能力開關未為 `complete` 時跳過且不扣分）：
   - 必然預設停用：`確認守備且個人零失誤`（DEF）、`面對至少 3 人且四死球為 0、被安打 ≤ 1`（CTL）、`外野出場`（ARM 外野部分）、`正式 MVP`（在解決 `mvp_roster_id` 不遞增 `data_version` 之前）、`缺賽退化`。
   - 視試辦聯盟實際記錄習慣決定是否開啟：`二／三壘打／全壘打`（POW）、`打點`（POW）、`盜壘成功`（SPD）、`犧牲觸擊／高飛犧牲打`（CON/STA）。
2. **一致性觀察窗保護**：當某屬性的專項事件皆被停用（本場無可觀測機會）時，該場不進入近 5 場觀察窗，倍率固定 `1.0`（§15.1「本場無該項觀測機會時倍率為 1」）。例如預設關閉 `batting.e` 時，DEF 絕不可因 5 場都沒拿到 DEF 事件而跌到 `0.3`！
3. **素人出身流派降級**：無開季凍結賽季起訖日時，權重固定 `1.0`，不可用動態場次日期重切。
4. **版本同步提醒（給 BL10／BL12）**：目前 `PATCH /games/{id}` 修改 `mvp_roster_id`、`POST /reopen`、`POST /void` 皆不遞增 `Game.data_version`（`games.py:166-188,674-730`），若未來要啟用 MVP 加成或掃描重開／作廢，掃描器必須同時比對 `status`（及 `mvp_roster_id`），不能只比對 `(game_id, data_version)`。

---

## 5. 需 Kris 或聯盟決定的事項清單

以下只列問題與可行選項，不代作決定；所有選項均遵守「**不新增記錄員必填欄位**」原則：

1. **實際開賽時間（`Game.start_time`）如何處理？**
   - 選項 A（試辦保守）：維持不依賴開賽時分；季中創角自次日起計，挑戰降級為自訂目標顯示不自動授章（§3.1.3、§14）。
   - 選項 B：由參與試辦的聯盟口頭／書面承諾於賽程表維持準確的 `start_time`，並在野球人生後台替該聯盟開啟 `reliable_start_time` 開關（不改核心必填）。
   - 選項 C：於未來任務在 `life` 模組提供聯盟管理員「選填補記實際開賽時間／場序」介面，補登後重播挑戰章。
2. **雙重賽同日場序如何判定（以及表定 `start_time` 是否可參與排序）？**
   - 依 §14 預設，無法確定同日先後時退路排序鍵為 `(game_date, game_id)`，表定 `start_time` 不參與排序。
   - 選項 A（試辦保守，對齊 §14 預設）：僅於聯盟確認可信實際開賽時間並開啟 `reliable_start_time`／`reliable_doubleheader_order` 時才使用 `start_time` 排序；否則一律以 `(game_date, game_id)` 穩定排序試算屬性、標示順序待確認，且不自動發放依先後判定的挑戰章。
   - 選項 B：由試辦聯盟約定同日雙重賽在排賽程時填入不同表定 `start_time`（選填），並核准在未開啟實際開賽時間開關下仍以表定 `start_time` 參與同日排序（僅供屬性試算排序，不自動開放需精確開賽時分的挑戰鎖定）。
3. **試辦聯盟對打擊／投球欄位的實際記錄習慣（決定哪些能力開關開啟）？**
   - **核心欄位（試辦前需向聯盟確認）**：`batting_core`（`pa/ab/h/bb+hp/so`）雖預設 `complete`，但其依據為跨隊核對，若兩隊皆未填時 `0 = 0` 仍會通過核對，因此試辦前需向聯盟確認每場皆有完整記錄打擊核心欄位（`pitching_core` 的 `outs/so` 亦建議一併確認）。
   - **選填／無跨隊核對欄位**：需向試辦聯盟逐項確認是否每場完整記錄：`b2/b3/hr`（長打明細）、`rbi`（打點）、`sb`（盜壘）、`sh/sf`（犧牲打）、`bb` 與 `hp` 是否分開記、`pitching.bf`（面對打者數）、`batting.e`（個人失誤）、`position_id`（守位）。
   - 選項 A：僅開啟聯盟明確承諾每場完整記錄的欄位，其餘維持 `undetermined` 停用。
   - 選項 B：全聯盟試辦初期統一只開經聯盟確認且具跨隊核對的欄位（安打、保送+觸身、投球出局數、奪三振、勝負），一季後再依真實填報率逐步開放。
4. **代跑留下跑壘數據（`pa == 0` 但 `r > 0` 或 `sb > 0` 或 `cs > 0`）是否計為正式出賽？**
   - 選項 A（嚴格）：預設歸為 `UNKNOWN`，待日後有明確代跑標記再開放。
   - 選項 B（實務）：將 `pa == 0` 且 `r + sb + cs > 0` 視為經核實的代跑出賽，發放出賽基礎成長與盜壘事件；若全為 0 仍歸 `UNKNOWN`。
5. **慢壘「自由手（`SF`）」與聯盟自訂守位是否算入「外野出場（ARM）」？**
   - 選項 A：試辦期停用「外野出場」事件，待守位與守備出場證據齊備再一併定案。
   - 選項 B：若未來啟用，僅限 `LF`/`CF`/`RF`（排除 `SF`），或由聯盟於守位表自行勾選哪些代碼屬於外野。
6. **「素人出身」流派的賽季三等分起訖日如何處理？**
   - 選項 A（試辦保守）：暫不設定賽季起訖日，素人出身全季權重固定 `1.0`（§15.1 明定降級方式）。
   - 選項 B：於 BL05 的野球人生聯盟設定頁，讓聯盟管理員（非記錄員）開季前選填並凍結該季起訖日；未填的聯盟自動走選項 A。
7. **`Game.mvp_roster_id` 正式 MVP 加成於試辦期是否啟用？**
   - 選項 A（試辦保守）：試辦初期停用 MVP 加成（因多數業餘賽未必評 MVP，且目前改 `mvp_roster_id` 不遞增 `data_version`）。
   - 選項 B：由 BL10/BL12 補上 `mvp_roster_id` 變更偵測（或於 `PATCH` 觸發事件），再對有評 MVP 的聯盟開啟。
8. **缺賽退化規則（需當場可出賽名單）的後續方向？**
   - 選項 A（試辦預設，對齊 §10.1）：M1 試辦期完全關閉缺賽退化，待一季實績與球員訪談後再評估是否需要。
   - 選項 B：若未來要開，改由「隊長／球員賽前選填報到」提供出勤來源，仍不增加記錄員任何負擔。

---

## 6. 合成試算資料與證據位置

- 資料集：[`handoff/bl04/dataset.json`](bl04/dataset.json)（共 15 筆獨立案例，涵蓋 §2.a–§2.h 全部八種情況與 §3 出賽認定邊界，全部使用合成聯盟、合成隊名與合成球員）。
- 產生與隔離驗證腳本：[`handoff/bl04/generate_dataset.py`](bl04/generate_dataset.py) 與安全環境閘門 [`handoff/bl04/_env.py`](bl04/_env.py)（每次驗證新建名稱唯一的本機暫存庫 `statscenter_bl04_<YYYYMMDDTHHMMSS>_<8hex>`，同名已存在即中止，結束只 DROP 本次自建庫，不接受外部 `DATABASE_URL`、不碰任何既有資料庫）。
- 使用與案例對照說明：[`handoff/bl04/README.md`](bl04/README.md)。
