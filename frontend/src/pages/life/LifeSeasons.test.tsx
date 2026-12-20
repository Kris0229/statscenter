import { QueryClient, QueryClientProvider, onlineManager } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { specExampleCard } from "@/life/testing/cardFixtures";
import { FakeLifeServer } from "@/life/testing/fakeLifeServer";
import { historyItem, readySummary, styleTrack } from "@/life/testing/summaryFixtures";
import { SUMMARY_POLL_LIMIT } from "@/life/seasonQueries";

import { LifeCardPage } from "./LifeCardPage";
import { LifeCollectionPage } from "./LifeCollectionPage";
import { LifeHomePage } from "./LifeHomePage";
import { LifeReportPage } from "./LifeReportPage";
import { LifeSeasonCardPage, LifeSeasonCollectionPage, LifeSeasonsPage } from "./LifeSeasonPages";

// BL14b 驗收 2–7：歷代角色、歷季回顧（收藏室、成長歷程、徽章、賽後卡）、年度球探報告的各種狀態、
// 風格與模板區塊的合規（規格 §5.4）、首頁的封季狀態。回應由 FakeLifeServer 控制。

vi.mock("@/hooks/useMe", () => ({
  useMe: () => ({
    data: {
      id: 1, email: "player@life.test", display_name: "測試球員甲", role: "user",
      league_id: 1, league_name: "晨光測試聯盟", status: "active", memberships: [],
    },
  }),
}));

const INITIAL = { POW: 34, CON: 42, EYE: 37, SPD: 32, DEF: 30, ARM: 30, CTL: 30, STA: 31 };
const NOTICE = "模板為系統依公開統計資料所做的風格比對，非該球員本人參與或授權，與其所屬球團無關。";
let server: FakeLifeServer;

/** 目前賽季（id 12 的角色）已封季；另有一筆更早賽季的封存草稿。 */
function archivedServer(): FakeLifeServer {
  const s = new FakeLifeServer();
  s.seed({ status: "archived", rolls: [[6, 4, 3, 2, 1]], initial: INITIAL, activatedAt: "2026-03-01T02:00:00Z" });
  s.history = [
    historyItem({ character_id: 12 }),
    historyItem({
      character_id: 5, season_id: 2, season_name: "2025 合成季", season_year: 2025, is_current_season: false,
      is_confirmed: false, activated_at: null, origin_code: null, lineage_code: null, has_summary: false,
      summary_version: null, summary_generated_at: null,
    }),
  ];
  return s;
}

function renderAt(path: string) {
  vi.stubGlobal("fetch", server.fetch);
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const view = render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/life" element={<LifeHomePage />} />
          <Route path="/life/games/:gameId" element={<LifeCardPage />} />
          <Route path="/life/collection" element={<LifeCollectionPage />} />
          <Route path="/life/challenge" element={<p>挑戰頁</p>} />
          <Route path="/life/seasons" element={<LifeSeasonsPage />} />
          <Route path="/life/seasons/:characterId" element={<LifeSeasonCollectionPage />} />
          <Route path="/life/seasons/:characterId/games/:gameId" element={<LifeSeasonCardPage />} />
          <Route path="/life/seasons/:characterId/report" element={<LifeReportPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { queryClient, ...view };
}

beforeEach(() => {
  sessionStorage.clear();
  onlineManager.setOnline(true);
  Object.defineProperty(navigator, "onLine", { configurable: true, value: true });
  server = archivedServer();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("首頁：本季已封季", () => {
  it("顯示已封存與年度報告、歷代角色的入口；挑戰只能查看", async () => {
    renderAt("/life");
    const box = await screen.findByTestId("season-archived");
    expect(box).toHaveTextContent("本季已封季，角色已封存");
    expect(within(box).getByRole("link", { name: "看本季的年度球探報告" })).toHaveAttribute("href", "/life/seasons/12/report");
    expect(within(box).getByRole("link", { name: "歷代角色" })).toHaveAttribute("href", "/life/seasons");
    expect(screen.getByText(/本季已封季，不能再選挑戰/)).toBeInTheDocument();
    expect(screen.queryByTestId("active-challenge")).toBeNull();
  });

  it("封存的是沒有完成創角的草稿：說明沒有報告，連到歷代角色，不顯示創角入口", async () => {
    server.seed({ status: "archived", activatedAt: null });
    renderAt("/life");
    expect(await screen.findByText(/這一季的角色沒有完成創角/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "看歷代角色" })).toHaveAttribute("href", "/life/seasons");
    expect(screen.queryByRole("link", { name: /創角/ })).toBeNull();
  });

  it("新一季還沒有角色：照常顯示創角入口，不受舊季封存影響；有歷代角色時多一個次要入口", async () => {
    server = new FakeLifeServer();
    server.history = [historyItem({ character_id: 12, is_current_season: false })];
    renderAt("/life");
    expect(await screen.findByRole("link", { name: "開始創角" })).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "看歷代角色" })).toHaveAttribute("href", "/life/seasons");
  });

  it("新一季草稿未完成：繼續創角與看歷代角色；沒有其他季的角色時不顯示次要入口", async () => {
    server = new FakeLifeServer();
    server.seed({ status: "draft" });
    // 本季草稿（與 seed 同一個 id）不算歷代角色；另有一季的角色才顯示
    server.history = [
      historyItem({ character_id: 12, status: "draft", season_closed: false, season_closed_at: null }),
      historyItem({ character_id: 5, season_id: 2, is_current_season: false }),
    ];
    const first = renderAt("/life");
    expect(await screen.findByRole("link", { name: "繼續創角" })).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "看歷代角色" })).toBeInTheDocument();
    first.unmount();

    server = new FakeLifeServer();
    server.seed({ status: "draft" });
    renderAt("/life");
    expect(await screen.findByRole("link", { name: "繼續創角" })).toBeInTheDocument();
    await waitFor(() => expect(server.calls.some((c) => c.path === "/life/characters")).toBe(true));
    expect(screen.queryByRole("link", { name: "看歷代角色" })).toBeNull();
  });
});

describe("歷代角色", () => {
  it("收藏室的「歷季回顧」列出本人各季角色；已封季可進入報告，封存草稿說明沒有報告", async () => {
    renderAt("/life/collection");
    const list = await screen.findByRole("list", { name: "歷代角色（新的賽季在前）" });
    const items = within(list).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent("2026 合成季（2026）");
    expect(items[0]).toHaveTextContent("已封存");
    expect(items[0]).toHaveTextContent("目前這一頁");
    expect(within(items[0]).getByRole("link", { name: /年度球探報告/ })).toHaveAttribute("href", "/life/seasons/12/report");
    expect(items[1]).toHaveTextContent("2025 合成季（2025）");
    expect(items[1]).toHaveTextContent("這一季沒有完成創角，所以沒有回顧與年度球探報告。");
    expect(within(items[1]).queryByRole("link")).toBeNull();
    // 本季已封存：置頂區塊說明仍可調整
    expect(await screen.findByRole("heading", { name: "這一季的置頂" })).toBeInTheDocument();
    expect(screen.getByText(/這一季已封存，置頂仍然可以調整/)).toBeInTheDocument();
  });

  it("有新版本的報告：列表顯示版本數與更新日期", async () => {
    server.history = [historyItem({ character_id: 12, summary_version: 2, summary_generated_at: "2026-12-05T03:00:00Z" })];
    renderAt("/life/seasons");
    const list = await screen.findByRole("list", { name: "歷代角色（新的賽季在前）" });
    expect(list).toHaveTextContent("年度球探報告：第 2 版，於 2026-12-05 更新。");
    expect(within(list).getByRole("link", { name: /回顧這一季/ })).toHaveAttribute("href", "/life/seasons/12");
  });

  it("歷季回顧：標出賽季與已封存；成長歷程、徽章連到那一季的賽後卡路由", async () => {
    server.putCard(specExampleCard(24));
    server.badges = [
      { badge_code: "season_first_hit", scope_key: "season:3", kind: "milestone", game_id: 24, game_date: "2026-04-05", awarded_at: "2026-11-30T00:00:00Z" },
    ];
    renderAt("/life/seasons/12");
    expect(await screen.findByRole("heading", { name: "歷季回顧：2026 合成季" })).toBeInTheDocument();
    expect(screen.getByText("2026 合成季（2026）・已封存")).toBeInTheDocument();
    expect(screen.getByText(/這一季於 2026-11-30 封季/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "看這一季的年度球探報告" })).toHaveAttribute("href", "/life/seasons/12/report");
    const growth = await screen.findByRole("list", { name: "賽後卡（新的在前）" });
    expect(within(growth).getByRole("link")).toHaveAttribute("href", "/life/seasons/12/games/24");
    const badges = await screen.findByRole("list", { name: "本季的有效徽章" });
    expect(within(badges).getByRole("link")).toHaveAttribute("href", "/life/seasons/12/games/24");
    expect(screen.getByRole("link", { name: "回到歷代角色" })).toHaveAttribute("href", "/life/seasons");
  });

  it("別人的或不存在的角色網址：顯示找不到，不去讀那個角色的任何資料", async () => {
    renderAt("/life/seasons/999");
    expect(await screen.findByText("找不到這個角色。")).toBeInTheDocument();
    expect(server.calls.some((c) => c.path.includes("/characters/999"))).toBe(false);
  });

  it("封存草稿的網址：說明沒有回顧與報告", async () => {
    renderAt("/life/seasons/5/report");
    expect(await screen.findByText("2025 合成季的角色沒有完成創角，所以沒有回顧與年度球探報告。")).toBeInTheDocument();
    expect(server.calls.some((c) => c.path.includes("/characters/5/summary"))).toBe(false);
  });

  it("歷季的賽後卡：標出賽季、回到那一季；挑戰只能看（沒有「再試一次」）；置頂仍可改並說明", async () => {
    server.putCard({
      ...specExampleCard(25, "2026-04-06"),
      challenge: { choice_id: 8, target_code: "walk", status: "not_achieved", reason_code: "target_not_met" },
    });
    renderAt("/life/seasons/12/games/25");
    const challenge = await screen.findByTestId("card-challenge");
    expect(challenge).toHaveTextContent("這場未達成，不影響任何屬性。");
    expect(within(challenge).queryByRole("link", { name: "再試一次" })).toBeNull();
    expect(screen.getByText("2026 合成季（2026）・已封存")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "回到這一季的回顧" })).toHaveAttribute("href", "/life/seasons/12");
    expect(screen.queryByTestId("next-milestone")).toBeNull();
    expect(screen.getByText(/這一季已封存，置頂仍然可以調整/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "置頂這張卡" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "取消置頂" })).toBeInTheDocument());
    expect(server.calls.some((c) => c.method === "PATCH" && JSON.stringify(c.body) === JSON.stringify({ pinned: true }))).toBe(true);
  });

  it("本季（已封季）從一般路由看賽後卡：挑戰同樣只能看", async () => {
    server.putCard({
      ...specExampleCard(25, "2026-04-06"),
      challenge: { choice_id: 8, target_code: "walk", status: "not_achieved", reason_code: "target_not_met" },
    });
    renderAt("/life/games/25");
    const challenge = await screen.findByTestId("card-challenge");
    expect(within(challenge).queryByRole("link", { name: "再試一次" })).toBeNull();
  });
});

describe("年度球探報告", () => {
  it("已產生：八項對照、本季高點、曲線（含表格替代）、重要事件連到那場賽後卡、現實成績逐欄未記錄", async () => {
    server.summaries.set(12, { kind: "ready", body: readySummary(12) });
    const { container } = renderAt("/life/seasons/12/report");
    const table = await screen.findByRole("table", { name: "八項屬性：新人時、季末、本季變化與本季高點" });
    const con = within(table).getByRole("row", { name: /接觸/ });
    expect(within(con).getAllByRole("cell").map((c) => c.textContent)).toEqual(["42.00", "51.20", "+9.20", "51.20"]);
    expect(screen.getByText("於 2026-11-30 產生。")).toBeInTheDocument();

    // 曲線：預設顯示成長最多的屬性（接觸），SVG 有文字說明，另有表格
    expect(screen.getByRole("combobox", { name: "屬性" })).toHaveValue("CON");
    expect(screen.getByRole("img", { name: /接觸的成長曲線。接觸從 42.00 到 51.20，共 3 場比賽/ })).toBeInTheDocument();
    const curveTable = screen.getByRole("table", { name: "接觸逐場數值" });
    expect(within(curveTable).getAllByRole("row")).toHaveLength(5);
    // 有對手時「對某隊」；本人沒出賽的那場（opponent=null）只顯示日期
    expect(within(curveTable).getByRole("link", { name: "2026-04-05 對 合成藍隊" })).toHaveAttribute("href", "/life/seasons/12/games/501");
    expect(within(curveTable).getByRole("link", { name: "2026-04-12" })).toHaveAttribute("href", "/life/seasons/12/games/502");
    expect(curveTable).toHaveTextContent("不計入成長");
    fireEvent.change(screen.getByRole("combobox", { name: "屬性" }), { target: { value: "STA" } });
    expect(screen.getByRole("table", { name: "續航逐場數值" })).toBeInTheDocument();

    // 重要事件
    const milestones = screen.getByRole("list", { name: "里程碑" });
    expect(milestones).toHaveTextContent("本季首安");
    expect(within(milestones).getByRole("link")).toHaveAttribute("href", "/life/seasons/12/games/501");
    // 徽章日期用比賽日（awarded_at 是 null），並帶對手
    expect(within(milestones).getByRole("link")).toHaveTextContent("2026-04-05 對 合成藍隊 的賽後卡");
    expect(screen.getByRole("list", { name: "挑戰紀念章" })).toHaveTextContent("挑戰達成：敲出安打2026-04-19 對 合成黃隊 的賽後卡");
    const top = screen.getByRole("list", { name: "單場成長最多的比賽" });
    expect(top).toHaveTextContent("2026-04-05 對 合成藍隊 的賽後卡");
    expect(top).toHaveTextContent("八項合計 +4.21，最多的是接觸（+3.51）");
    // MVP 不可觀測：本聯盟未記錄，不是「0 次」
    const mvp = screen.getByRole("heading", { name: "單場 MVP" }).parentElement!;
    expect(mvp).toHaveTextContent("本聯盟未記錄");
    expect(container.textContent).not.toMatch(/0 次/);

    // 現實成績：列在 not_recorded 的欄位顯示「本聯盟未記錄」，不顯示 0
    const reality = screen.getByRole("region", { name: "現實成績" });
    expect(reality).toHaveTextContent("本季出賽 10 場。");
    // 有記錄的欄位在前、依序；未記錄的收成一行列出欄位名稱；四壞與觸身比照賽後卡合成「四死球」一格
    const batting = within(reality).getByRole("region", { name: "打擊" });
    const shown = [...batting.querySelectorAll("[data-stat]")].map((el) => el.getAttribute("data-stat"));
    expect(shown).toEqual([
      "batting.pa", "batting.ab", "batting.h", "batting.b2", "batting.b3", "batting.hr", "batting.rbi",
      "batting.bb_hp", "batting.so",
    ]);
    expect(batting.querySelector('[data-stat="batting.h"] dd')).toHaveTextContent("14");
    expect(batting.querySelector('[data-stat="batting.bb_hp"] dd')).toHaveTextContent("5");
    expect(within(batting).getByTestId("stat-not-recorded")).toHaveTextContent(
      "本聯盟未記錄：得分、盜壘、盜壘失敗、犧牲觸擊、犧牲高飛、失誤",
    );
    expect(within(batting).queryByText("四壞")).toBeNull();
    expect(within(batting).queryByText("觸身")).toBeNull();
    expect(screen.getByText("這一季沒有投球出賽。")).toBeInTheDocument();

    // M1 沒有分享與匯出
    expect(screen.queryByRole("button", { name: /分享|匯出|下載/ })).toBeNull();
    expect(screen.queryByRole("link", { name: /分享|匯出|下載/ })).toBeNull();
  });

  it("原創風格（沒有參照資料）：由代碼對照中文、列出依據，不顯示姓名、定位說明或任何分數", async () => {
    server.summaries.set(12, { kind: "ready", body: readySummary(12) });
    const { container } = renderAt("/life/seasons/12/report");
    const style = await screen.findByRole("region", { name: "風格" });
    expect(style).toHaveTextContent("這一季的原創風格：接觸與選球（本季成長最多的兩項）");
    expect(style).toHaveTextContent("對應的球季紀錄：安打 14、打數 32、四死球（四壞＋觸身） 5");
    expect(container.textContent).not.toMatch(/template_style_comparison_notice|batting\./);
    expect(style).not.toHaveTextContent("模板是");
    expect(screen.queryByTestId("positioning-notice")).toBeNull();
    expect(container.textContent).not.toMatch(/growth_|original_style|相似度|排名|分數|等級/);
    expect(container.querySelector("img:not(svg)")).toBeNull();
  });

  it("有可顯示的模板姓名：顯示「你這一季的模板是…」並一定同時顯示定位說明；用兩個最接近的維度解釋，不顯示相似度", async () => {
    server.summaries.set(12, {
      kind: "ready",
      body: readySummary(12, {
        style: {
          algorithm_version: "tm.v1",
          positioning_notice_code: "template_style_comparison_notice",
          tracks: [
            styleTrack({
              outcome: "matched", display_name: "虛構甲", name_visible: true, ref_data_season: "1995",
              pool_tier: "base", similarity: "0.9312", closest_dimensions: ["slg", "bb_rate", "contact_proxy"],
            }),
          ],
        },
      }),
    });
    const { container } = renderAt("/life/seasons/12/report");
    const style = await screen.findByRole("region", { name: "風格" });
    expect(style).toHaveTextContent("你這一季的模板是 虛構甲");
    expect(screen.getByTestId("positioning-notice")).toHaveTextContent(NOTICE);
    expect(style).toHaveTextContent("球風最接近的地方：長打火力、選球耐心。");
    expect(style).not.toHaveTextContent("擊球掌握");
    expect(container.textContent).not.toMatch(/0\.93|93%|相似度|基礎參照池|擴充參照池/);
    expect(container.querySelectorAll("img")).toHaveLength(0);
  });

  it("matched 但 name_visible 為 false（授權撤下）：不顯示姓名，改為原創風格", async () => {
    server.summaries.set(12, {
      kind: "ready",
      body: readySummary(12, {
        style: {
          algorithm_version: "tm.v1",
          positioning_notice_code: "template_style_comparison_notice",
          tracks: [styleTrack({ outcome: "matched", display_name: "虛構甲", name_visible: false })],
        },
      }),
    });
    renderAt("/life/seasons/12/report");
    const style = await screen.findByRole("region", { name: "風格" });
    expect(style).not.toHaveTextContent("虛構甲");
    expect(style).toHaveTextContent("這一季的原創風格：接觸與選球");
  });

  it("二刀流兩份；樣本不足用季末語氣；獨特型；不認得的風格代碼只顯示球季紀錄", async () => {
    const base = readySummary(12);
    server.summaries.set(12, {
      kind: "ready",
      body: readySummary(12, {
        reality_stats: {
          ...base.reality_stats!,
          pitching_appearances: 3,
          pitching: { ...base.reality_stats!.pitching, outs: 12, so: 9 },
        },
        style: {
          algorithm_version: "tm.v1",
          positioning_notice_code: "brand_new_notice",
          tracks: [
            styleTrack({ side: "batter", outcome: "unique", style_code: "growth_pow" , top_growth_attributes: ["POW"]}),
            styleTrack({
              side: "pitcher", outcome: "insufficient_sample", sample_actual: 12, sample_required: 30,
              sample_unit: "outs", style_code: "brand_new_style", evidence_stats: ["pitching.so", "pitching.bf"],
            }),
          ],
        },
      }),
    });
    const { container } = renderAt("/life/seasons/12/report");
    const style = await screen.findByRole("region", { name: "風格" });
    const batter = style.querySelector('[data-track="batter"]')!;
    const pitcher = style.querySelector('[data-track="pitcher"]')!;
    expect(within(batter as HTMLElement).getByRole("heading", { name: "打者" })).toBeInTheDocument();
    expect(batter).toHaveTextContent("這一季是獨特型球風");
    expect(batter).toHaveTextContent("這一季的原創風格：力量（本季成長最多的一項）");
    expect(within(pitcher as HTMLElement).getByRole("heading", { name: "投手" })).toBeInTheDocument();
    expect(pitcher).toHaveTextContent("本季累積 12 個出局，達 30 個出局才會進行模板比對；這一季以原創風格與球季紀錄呈現。");
    expect(container.textContent).not.toMatch(/仍在累積/);
    expect(pitcher).toHaveTextContent("這一季以球季紀錄呈現。");
    // 投球的 bf 沒有記錄：依據只列有記錄的奪三振
    expect(pitcher).toHaveTextContent("對應的球季紀錄：奪三振 9");
    expect(container.textContent).not.toMatch(/brand_new/);
  });

  it("風格依據的防禦：打者不列投球類；本人沒有投球出賽時不列投球類；不認得的代碼略過", async () => {
    const base = readySummary(12);
    server.summaries.set(12, {
      kind: "ready",
      body: {
        ...base,
        style: {
          ...base.style!,
          tracks: [
            // 舊版報告可能在打者 track 混入投球欄位（README §3.5 前的「投球局數 0 局」）
            styleTrack({ side: "batter", evidence_stats: ["batting.h", "pitching.outs", "pitching_appearances", "batting.e", "brand.new"] }),
            styleTrack({ side: "pitcher", style_code: "growth_sta", evidence_stats: ["pitching.outs", "pitching_appearances", "pitching.so"] }),
          ],
        },
      },
    });
    renderAt("/life/seasons/12/report");
    const style = await screen.findByRole("region", { name: "風格" });
    const batter = style.querySelector('[data-track="batter"]')! as HTMLElement;
    const pitcher = style.querySelector('[data-track="pitcher"]')! as HTMLElement;
    await waitFor(() => expect(batter).toHaveTextContent("對應的球季紀錄：安打 14"));
    expect(batter).not.toHaveTextContent(/投球|局|失誤|brand/);
    // pitching_appearances = 0：投手 track 也不列任何投球數字
    expect(pitcher).not.toHaveTextContent("對應的球季紀錄");
    expect(pitcher).not.toHaveTextContent(/0 局|投球出賽 0/);
  });

  it("投手依據：投球出賽與局數（README §3.5 新增 pitching_appearances）；舊報告的 pitching.bb、pitching.h 安全略過", async () => {
    const base = readySummary(12);
    server.summaries.set(12, {
      kind: "ready",
      body: {
        ...base,
        reality_stats: {
          ...base.reality_stats!,
          pitching_appearances: 5,
          pitching: { ...base.reality_stats!.pitching, outs: 31, so: 12, bb: 4, h: 9 },
          not_recorded: base.reality_stats!.not_recorded.filter((k) => k !== "pitching.bb" && k !== "pitching.h"),
        },
        style: {
          ...base.style!,
          tracks: [
            styleTrack({
              side: "pitcher", style_code: "growth_sta_arm",
              // 舊版報告：CTL 還帶著已從白名單移除的 pitching.bb、pitching.h（即使聯盟有記錄、值不是 0）
              evidence_stats: ["pitching.outs", "pitching_appearances", "pitching.so", "pitching.bb", "pitching.h"],
            }),
          ],
        },
      },
    });
    const { container } = renderAt("/life/seasons/12/report");
    const style = await screen.findByRole("region", { name: "風格" });
    expect(style).toHaveTextContent("對應的球季紀錄：投球局數 10 又 1/3 局、投球出賽 5 場、奪三振 12");
    expect(style).not.toHaveTextContent(/四壞|被安打/);
    expect(container.textContent).not.toMatch(/pitching\./);
  });

  it("八項雷達圖：新人時與季末畫在同一張，替代文字有兩組數字；表格保留", async () => {
    server.summaries.set(12, { kind: "ready", body: readySummary(12) });
    renderAt("/life/seasons/12/report");
    const attrs = await screen.findByRole("region", { name: "新人與季末" });
    const radar = within(attrs).getByRole("img", { name: /八項屬性雷達圖：新人時與季末對照/ });
    const desc = radar.querySelector("desc")!.textContent!;
    expect(desc).toMatch(/^季末：.*接觸 51\.20/);
    expect(desc).toMatch(/新人時：.*接觸 42\.00/);
    expect(radar.querySelectorAll("polygon.life-radar-baseline")).toHaveLength(1);
    expect(radar.querySelectorAll("polygon.life-radar-shape")).toHaveLength(1);
    expect(within(attrs).getByRole("table")).toBeInTheDocument();
  });

  it("有新版本：顯示「於某日更新」、版本數與原因", async () => {
    server.summaries.set(12, {
      kind: "ready",
      body: readySummary(12, { version: 2, is_updated: true, trigger_reason: "game_revised", generated_at: "2026-12-05T03:00:00Z" }),
    });
    renderAt("/life/seasons/12/report");
    expect(await screen.findByText("於 2026-12-05 更新（第 2 版）")).toBeInTheDocument();
    expect(screen.getByText(/比賽紀錄修訂或補登後更新。/)).toBeInTheDocument();
  });

  it("MVP 有記錄：列出那幾場並帶對手；風格依據的 games_appeared 顯示出賽場數", async () => {
    const base = readySummary(12);
    server.summaries.set(12, {
      kind: "ready",
      body: {
        ...base,
        highlights: { ...base.highlights!, mvp_observable: true, mvp_games: [{ game_id: 503, game_date: "2026-04-19", opponent: "合成黃隊" }] },
        style: { ...base.style!, tracks: [styleTrack({ evidence_stats: ["games_appeared", "batting.h", "batting.ab"] })] },
      },
    });
    renderAt("/life/seasons/12/report");
    const mvp = await screen.findByRole("list", { name: "單場 MVP 的比賽" });
    expect(within(mvp).getByRole("link", { name: "2026-04-19 對 合成黃隊 的賽後卡" })).toHaveAttribute("href", "/life/seasons/12/games/503");
    expect(screen.getByRole("region", { name: "風格" })).toHaveTextContent("對應的球季紀錄：出賽 10 場、安打 14、打數 32");
  });

  it("產生中（202）：顯示產生中，依建議秒數自動重查，產生後直接顯示", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    server.summaries.set(12, [{ kind: "pending", retry: 2 }, { kind: "ready", body: readySummary(12) }]);
    renderAt("/life/seasons/12/report");
    expect(await screen.findByText("年度球探報告產生中")).toBeInTheDocument();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2100);
    });
    expect(await screen.findByRole("table", { name: "八項屬性：新人時、季末、本季變化與本季高點" })).toBeInTheDocument();
  });

  it("產生中超過重查上限：停止自動重查，改為手動重新整理", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    server.summaries.set(12, { kind: "pending", retry: 1 });
    renderAt("/life/seasons/12/report");
    expect(await screen.findByText("年度球探報告產生中")).toBeInTheDocument();
    for (let i = 0; i < SUMMARY_POLL_LIMIT + 2; i += 1) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1100);
      });
    }
    expect(await screen.findByRole("button", { name: "重新整理" })).toBeInTheDocument();
    const reads = server.calls.filter((c) => c.path.endsWith("/summary")).length;
    expect(reads).toBe(SUMMARY_POLL_LIMIT + 1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });
    expect(server.calls.filter((c) => c.path.endsWith("/summary")).length).toBe(reads);
  });

  it("未封季（409）：說明季末才有報告；未確認草稿（409）：說明沒有報告", async () => {
    server.history = [historyItem({ character_id: 12, status: "active", season_closed: false, season_closed_at: null, has_summary: false })];
    const first = renderAt("/life/seasons/12/report");
    expect(await screen.findByText("年度球探報告在賽季封季後才會產生。")).toBeInTheDocument();
    first.unmount();
    server.history = [historyItem({ character_id: 12 })];
    server.summaries.set(12, { kind: "error", status: 409, code: "character_not_confirmed" });
    renderAt("/life/seasons/12/report");
    expect(await screen.findByText("這一季的角色沒有完成創角，所以沒有年度球探報告。")).toBeInTheDocument();
  });
});
