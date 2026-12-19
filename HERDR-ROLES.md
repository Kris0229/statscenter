# Herdr 協作規則（lead 讀這份，照著用 hc 指派）

## 角色與模型
| 角色 | 標籤 | 啟動指令 | 用途 |
|---|---|---|---|
| 規劃 | planner | `claude --model fable` | 寫 handoff/SPEC.md、拆 handoff/TASKS.md、架構決策 |
| 主力 coder | coder | `claude --model opus`（在 /model 選 Opus 5.5） | 實作任務 |
| 副手 coder | coder2 | `agy`（模型選 gemini-4-neon-high） | 小任務、平行任務、主力卡住時接手 |
| 驗證 | reviewer | claude與agy互相驗證，claude的code由agy驗證，反之亦然 | code review、跑測試、寫 handoff/REVIEW.md |

## 流程
1. 只委託規劃時，planner 交付規格與任務表。Kris 指派 planner 主導開發時，planner 接續負責派工、審查流轉與里程碑回報。statscenter 野球人生的負責角色為 `sc-planner`。
2. planner 逐項派工，訊息寫明任務 ID、交付物、驗收條件及回報角色。planner 用 hc read 核對受派角色已開始處理指定 ID，更新 doing 或 review。可平行且檔案獨立的任務才交給第二位 coder。
3. coder 完工或受阻時，在自己的終端輸出 ID、結果及證據位置，由 planner 讀取。planner 指派另一家的 reviewer；reviewer 將 PASS／FAIL、實跑指令與必修項目寫入 handoff/REVIEW.md，並在自己的終端輸出任務 ID 與審查結果。planner 主動讀取，角色間傳訊為選用。
4. planner 在等待期間使用 `hc wait <受派角色>`，結束後用 `hc read <受派角色>` 核對任務 ID 與本輪結果。若 task 仍為 doing／review 而角色已 done，立即比對任務表、終端回覆與最新審查。先查是否已有人接手，避免重複派工。終端重新啟動時也執行這項核對。
5. 首次 FAIL 退回原 coder，修完送複審。PASS 後更新 pass 並派下一個可做任務。第二次 FAIL 回報 Kris。權限阻塞時說明具體命令、風險與所需決策；可用已授權方式完成時，改用該方式。
6. 每次結束工作回合前，planner 從下一位的終端確認已接手並安排等待，或已向 Kris 回報明確阻塞或里程碑完成。最後由 Kris 決定 commit 和合併。

## hc 指令用法
- 開新角色：`hc run --bg "<啟動指令>"`，再用 `hc label <id> <標籤>` 命名
- 指派：`hc send <標籤> "依 handoff/TASKS.md 只做 T0X，在自己的終端寫明任務 ID、狀態與證據位置"`
- 等待和讀結果：`hc wait <標籤>`，接著 `hc read <標籤>`
- 查看所有角色：`hc ls`

## 鐵則
- 寫的和審的不能是同一家
- 只有 reviewer 可以改 REVIEW.md；只有 planner 可以改 SPEC.md。
- 不要 git commit、不要合併到 main、不要 force push，這些由 Kris 自己做。
- 不要替其他 agent 按確認。碰到需要權限、花錢、上線或刪資料的步驟，停下來問 Kris。
- 公司機密資料不要貼進任何提示詞。
- 額度：Fable 很耗 Claude Pro 的額度，只在規劃階段用。Opus 額度用完時，coder 改用 `claude --model sonnet`，或把任務交給 coder2。

## Gemini 額度用盡時由 Codex 接手

- sc-planner 在派工與等待結束時讀取 Gemini 終端。出現明確的額度耗盡訊息且無法繼續時，將未完成的開發工作與後續原排給 Gemini 的開發任務改派 Codex。低額度提醒、權限提示與 idle 各依原流程處理。
- 先核對原任務、變更檔案（含未追蹤檔）、已跑測試與待辦，確認原工作已停止。在 statscenter 工作目錄重用本專案的 sc-codex；若尚未建立，執行 `hc run --bg "codex"`，以 `hc label <id> sc-codex` 命名。用同一任務 ID 派工，附可修改範圍、未完成項目與驗收條件。已完成的工作直接進入原定審查。
- planner 從 Codex 終端核對接手情況並更新任務負責人。Codex 的實作交由獨立的 Claude reviewer 審查。若 Gemini 無法審查 Claude 實作，可另設 Codex reviewer，並核對其未參與該任務實作。
