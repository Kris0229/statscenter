import { QueryClient, QueryClientProvider, onlineManager } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { CardDetail } from "@/api/life";
import {
  battingCard,
  beforeActivationCard,
  cancelledCard,
  pendingCard,
  revisedSpecCard,
  specExampleCard,
  voidedCard,
} from "@/life/testing/cardFixtures";
import { FakeLifeServer, milestone } from "@/life/testing/fakeLifeServer";

import { LifeCardPage } from "./LifeCardPage";
import { LifeCollectionPage } from "./LifeCollectionPage";
import { LifeHomePage } from "./LifeHomePage";

// BL13b 驗收 1、2、6、7、8、10、11：賽後卡的徽章、挑戰、修訂、規則版次；首頁入口與摘要；收藏室；
// 規格 §9.2 的兩個案例。回應由 FakeLifeServer 控制。

vi.mock("@/hooks/useMe", () => ({
  useMe: () => ({
    data: {
      id: 1, email: "player@life.test", display_name: "測試球員甲", role: "user",
      league_id: 1, league_name: "晨光測試聯盟", status: "active", memberships: [],
    },
  }),
}));

const INITIAL = { POW: 34, CON: 42, EYE: 37, SPD: 32, DEF: 30, ARM: 30, CTL: 30, STA: 31 };
let server: FakeLifeServer;

function activeServer(): FakeLifeServer {
  const s = new FakeLifeServer();
  s.seed({ status: "active", rolls: [[6, 4, 3, 2, 1]], initial: INITIAL, activatedAt: "2026-04-01T04:00:00Z" });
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
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { queryClient, ...view };
}

function withBadges(card: CardDetail, badges: string[], extra: Partial<CardDetail> = {}): CardDetail {
  return { ...card, badges, ...extra };
}

beforeEach(() => {
  sessionStorage.clear();
  onlineManager.setOnline(true);
  Object.defineProperty(navigator, "onLine", { configurable: true, value: true });
  server = activeServer();
});
afterEach(() => {
  vi.unstubAllGlobals();
});

describe("賽後卡：徽章、挑戰、規則版次", () => {
  it("里程碑章與挑戰章：文字＋圖示；說明不改變屬性；挑戰顯示目標與結果", async () => {
    server.putCard(
      withBadges(specExampleCard(24), ["season_first_hit", "challenge_hit"], {
        challenge: { choice_id: 7, target_code: "hit", status: "achieved", reason_code: null },
        ruleset_version: 2,
      }),
    );
    renderAt("/life/games/24");
    const list = await screen.findByRole("list", { name: "這場的紀念章" });
    for (const label of ["本季首安", "挑戰達成：敲出安打"]) {
      const chip = within(list).getByText(label);
      expect(chip.closest("[data-badge]")!.querySelector("svg")).not.toBeNull();
    }
    expect(screen.getByText(/紀念章只是紀錄，不會改變任何屬性/)).toBeInTheDocument();
    const challenge = screen.getByTestId("card-challenge");
    expect(within(challenge).getByText("下一場挑戰：敲出安打")).toBeInTheDocument();
    expect(within(challenge).getByText("目標：安打至少 1 支。")).toBeInTheDocument();
    expect(within(challenge).getByText("挑戰達成")).toBeInTheDocument();
    expect(screen.getByText(/規則第/)).toHaveTextContent("規則第 2 版");
  });

  it("未達成：中性的「這場未達成」與「再試一次」連到挑戰頁，沒有失敗、扣分字眼", async () => {
    server.putCard({
      ...specExampleCard(25, "2026-04-06"),
      challenge: { choice_id: 8, target_code: "walk", status: "not_achieved", reason_code: "target_not_met" },
    });
    const { container } = renderAt("/life/games/25");
    const challenge = await screen.findByTestId("card-challenge");
    expect(within(challenge).getAllByText(/這場未達成/).length).toBeGreaterThan(0);
    expect(within(challenge).getByText(/不影響任何屬性/)).toBeInTheDocument();
    expect(within(challenge).getByRole("link", { name: "再試一次" })).toHaveAttribute("href", "/life/challenge");
    expect(challenge.textContent).not.toMatch(/失敗|懲罰|扣分|錯誤/);
    expect((container.textContent ?? "").replaceAll("盜壘失敗", "")).not.toMatch(/失敗|懲罰|扣分|錯誤/);
  });

  it("創角前（不計成長）的卡片也可以有里程碑章，並說明原因", async () => {
    server.putCard(withBadges(beforeActivationCard(3, "2026-03-20"), ["season_first_hit"]));
    renderAt("/life/games/3");
    expect(await screen.findByText(/這場不計入屬性成長，但里程碑依本季全部正式比賽計算（包括創角前的比賽）/)).toBeInTheDocument();
  });

  it("待結算時不顯示徽章、挑戰與舊的修訂說明", async () => {
    const revised = revisedSpecCard(specExampleCard(24));
    server.putCard(pendingCard(withBadges(revised, ["season_first_hit"])));
    renderAt("/life/games/24");
    await screen.findByText(/這一頁會自動更新/);
    expect(screen.queryByText("本季首安")).not.toBeInTheDocument();
    expect(screen.queryByTestId("revision")).not.toBeInTheDocument();
  });

  it("「本聯盟未記錄」逐張依卡片自己的 not_recorded：舊版卡未記錄、新版卡有數字", async () => {
    const old = battingCard(10, "2026-04-02", 1, { ruleset_version: 1 });
    old.stats!.not_recorded = [...old.stats!.not_recorded, "batting.sb"];
    const fresh = battingCard(11, "2026-04-20", 1, { ruleset_version: 2 });
    fresh.stats!.not_recorded = fresh.stats!.not_recorded.filter((f) => f !== "batting.sb");
    fresh.stats!.batting.sb = 2;
    server.putCard(old);
    server.putCard(fresh);
    const first = renderAt("/life/games/10");
    const battingOld = await screen.findByRole("region", { name: "打擊" });
    expect(battingOld.querySelector('[data-stat="batting.sb"]')).toBeNull();
    expect(within(battingOld).getByTestId("stat-not-recorded")).toHaveTextContent(/、盜壘、|：盜壘、|、盜壘$/);
    expect(screen.getByText(/規則第/)).toHaveTextContent("規則第 1 版");
    first.unmount();
    renderAt("/life/games/11");
    const sbNew = (await screen.findByText("盜壘")).closest("div")!;
    expect(sbNew).toHaveTextContent("2");
    expect(sbNew).not.toHaveTextContent("本聯盟未記錄");
    expect(screen.getByText(/規則第/)).toHaveTextContent("規則第 2 版");
  });
});

describe("賽後卡：修訂說明（BL12 審查 1 判斷 b）", () => {
  it("原因、時間、八項「上一版 → 目前（差額）」、個人成績「安打 2 → 1」", async () => {
    server.putCard(revisedSpecCard(specExampleCard(24)));
    renderAt("/life/games/24");
    const block = await screen.findByTestId("revision");
    expect(within(block).getByText("比賽紀錄更正")).toBeInTheDocument();
    expect(within(block).getByText(/2026-04-06.*10:15.*台北時間/)).toBeInTheDocument();
    const con = within(block).getByRole("row", { name: /CON/ });
    expect(con).toHaveTextContent("45.51");
    expect(con).toHaveTextContent("44.47");
    expect(con).toHaveTextContent("-1.04");
    expect(within(block).getByRole("row", { name: /POW/ })).toHaveTextContent("±0");
    expect(within(block).getAllByRole("row")).toHaveLength(9);
    const stats = within(block).getByRole("list", { name: "個人成績：上一版 → 目前" });
    expect(stats).toHaveTextContent("打擊・安打：2 → 1");
    expect(within(stats).getAllByRole("listitem")).toHaveLength(1);
  });

  it("作廢的卡片：用修訂資料說明被移除的貢獻（負差額），目前欄位是「不列入」", async () => {
    server.putCard(voidedCard(specExampleCard(24)));
    renderAt("/life/games/24");
    const block = await screen.findByTestId("revision");
    expect(within(block).getByText("比賽作廢")).toBeInTheDocument();
    expect(within(block).getByText(/這場原本計入的成長已經移除/)).toBeInTheDocument();
    const con = within(block).getByRole("row", { name: /CON/ });
    expect(con).toHaveTextContent("45.51");
    expect(con).toHaveTextContent("不列入");
    expect(con).toHaveTextContent("-3.51");
    expect(within(block).getByRole("list", { name: "個人成績：上一版 → 目前" })).toHaveTextContent("打擊・安打：2 → 不列入");
  });

  it("每一種修訂原因都有中文（含 game_reopened）；不認得的原因用通用說明", async () => {
    const reasons: [string, string][] = [
      ["game_reopened", "比賽重新開啟修訂"],
      ["removed_from_game", "已從這場的出賽名單移除"],
      ["upstream_replayed", "先前場次更正，連帶重新計算"],
      ["ruleset_changed", "比賽時間異動，改用另一版規則"],
      ["brand_new_reason", "紀錄更新後重新計算"],
    ];
    for (const [code, text] of reasons) {
      const card = revisedSpecCard(specExampleCard(24));
      card.revision!.reason = code;
      card.revision!.previous_stats = null;
      server.putCard(card);
      const view = renderAt("/life/games/24");
      const block = await screen.findByTestId("revision");
      expect(within(block).getByText(text)).toBeInTheDocument();
      expect(within(block).getByText("沒有上一版的個人成績可以對照。")).toBeInTheDocument();
      expect(view.container.textContent).not.toMatch(/brand_new/);
      view.unmount();
    }
  });
});

describe("列表：已修訂與新修訂提示", () => {
  it("revised 為 true 顯示「已修訂」；修訂時間晚於已讀時間提示「有新的修訂」", async () => {
    const a = revisedSpecCard(specExampleCard(24), "2026-04-06T02:15:00Z");
    a.seen = true;
    a.seen_at = "2026-04-05T12:00:00Z";
    const b = revisedSpecCard(specExampleCard(23, "2026-04-04"), "2026-04-05T02:00:00Z");
    b.seen = true;
    b.seen_at = "2026-04-05T12:00:00Z";
    server.putCard(a);
    server.putCard(b);
    renderAt("/life");
    const list = await screen.findByRole("list", { name: "賽後卡（新的在前）" });
    const items = within(list).getAllByRole("listitem");
    expect(items[0]).toHaveTextContent("已修訂");
    expect(items[0]).toHaveTextContent("有新的修訂");
    expect(items[1]).toHaveTextContent("已修訂");
    expect(items[1]).not.toHaveTextContent("有新的修訂");
  });
});

describe("角色首頁：入口、挑戰摘要、下一個里程碑", () => {
  it("有挑戰頁與收藏室入口；沒選目標時不催促；下一個里程碑顯示還差多少", async () => {
    server.nextMilestone = milestone("season_hits_20", { current: 12, remaining: 8 });
    renderAt("/life");
    expect(await screen.findByRole("link", { name: "下一場挑戰" })).toHaveAttribute("href", "/life/challenge");
    expect(screen.getByRole("link", { name: "收藏室" })).toHaveAttribute("href", "/life/collection");
    expect(screen.getByTestId("active-challenge")).toHaveTextContent("目前沒有選目標。可以不選，不影響成長。");
    expect(screen.getByTestId("next-milestone")).toHaveTextContent("單季 20 安：目前 12／20，還差 8 支安打");
  });

  it("/me 有進行中挑戰：顯示目標與狀態（只顯示個人目標）；等待前場時說在等哪一場", async () => {
    server.challenge.current = {
      choice_id: 3, target_code: "hit", status: "personal_goal_only", reason_code: "unreliable_game_time",
      selected_at: "2026-04-05T08:00:00Z", effective_after: "2026-04-05T08:00:00Z", game_id: null,
    };
    const first = renderAt("/life");
    const summary = await screen.findByTestId("active-challenge");
    await waitFor(() => expect(summary).toHaveTextContent("敲出安打"));
    expect(summary).toHaveTextContent("只顯示個人目標");
    expect(summary).toHaveTextContent("這不是出了問題");
    first.unmount();

    server.challenge.current = { ...server.challenge.current, status: "waiting_previous", reason_code: "previous_game_not_final" };
    server.waitingGame = { game_id: 40, game_date: "2026-04-12", opponent: { name: "黃昏測試隊" } };
    renderAt("/life");
    const summary2 = await screen.findByTestId("active-challenge");
    await waitFor(() => expect(summary2).toHaveTextContent("等待前場結果"));
    expect(summary2).toHaveTextContent("正在等待 2026-04-12 對 黃昏測試隊");
  });

  it("里程碑不可觀測：顯示「本聯盟未記錄」不是 0；全部達成：有對應說明", async () => {
    server.nextMilestone = milestone("season_first_so", { current: null, remaining: null, observable: false, reason_code: "league_not_recorded" });
    const first = renderAt("/life");
    const next = await screen.findByTestId("next-milestone");
    expect(next).toHaveTextContent("本季首次奪三振：本聯盟未記錄");
    expect(next).not.toHaveTextContent(/0／/);
    first.unmount();

    server.nextMilestone = null;
    server.milestones = ["season_first_hit", "season_hits_20", "season_first_so", "season_games_10"].map((c, i) =>
      milestone(c, { achieved: true, remaining: 0, game_id: 20 + i, game_date: "2026-05-01" }),
    );
    renderAt("/life");
    expect(await screen.findByText("本季四個里程碑都已達成。")).toBeInTheDocument();
  });
});

describe("收藏室", () => {
  it("置頂、徽章（比賽日、可點到那場）、四個里程碑、作廢卡占位、歷季回顧的說明", async () => {
    server.putCard(withBadges(specExampleCard(24), ["season_first_hit"], { pinned: true }));
    server.putCard({ ...cancelledCard(26, "2026-04-08"), pinned: true });
    server.badges = [
      { badge_code: "season_first_hit", scope_key: "season:3", kind: "milestone", game_id: 24, game_date: "2026-04-05", awarded_at: "2026-12-01T00:00:00Z" },
    ];
    server.milestones = [
      milestone("season_first_hit", { current: 2, remaining: 0, achieved: true, game_id: 24, game_date: "2026-04-05" }),
      milestone("season_hits_20", { current: 2, remaining: 18 }),
      milestone("season_first_so", { current: null, remaining: null, observable: false, reason_code: "league_not_recorded" }),
      milestone("season_games_10", { current: 2, remaining: 8 }),
    ];
    renderAt("/life/collection");
    const pinned = await screen.findByRole("list", { name: "本季置頂的賽後卡" });
    expect(within(pinned).getAllByRole("listitem")).toHaveLength(2);
    expect(pinned).toHaveTextContent("比賽已取消，這場不列入成果。");
    const badges = await screen.findByRole("list", { name: "本季的有效徽章" });
    // 徽章日期用比賽日，不用 awarded_at。
    expect(within(badges).getByRole("link", { name: /2026-04-05 的賽後卡/ })).toHaveAttribute("href", "/life/games/24");
    expect(badges).not.toHaveTextContent("2026-12-01");
    const ms = screen.getByRole("list", { name: "四個里程碑的進度" });
    expect(ms).toHaveTextContent("本季首安：已達成（2026-04-05）");
    expect(ms).toHaveTextContent("單季 20 安：目前 2／20，還差 18 支安打");
    expect(ms).toHaveTextContent("本季首次奪三振：本聯盟未記錄");
    expect(ms).toHaveTextContent("本季第 10 場出賽：目前 2／10，還差 8 場出賽");
    // 審查細節 1：「看那場賽後卡」整段不斷行（360 px 由走查截圖確認）。
    const msLink = within(ms).getByRole("link", { name: "看那場賽後卡" });
    expect(msLink).toHaveClass("life-nowrap");
    expect(msLink.closest("[data-milestone]")).toHaveClass("life-milestone-row");
    // BL14b：歷季回顧改為列出本人的歷代角色（本季未封季：沒有報告入口）。
    const history = await screen.findByRole("list", { name: "歷代角色（新的賽季在前）" });
    expect(history).toHaveTextContent("2026 合成季（2026）");
    expect(history).toHaveTextContent("目前這一頁");
    expect(history).toHaveTextContent("年度球探報告在封季後產生。");
    expect(within(history).queryByRole("link", { name: /年度球探報告/ })).toBeNull();
  });

  it("取消置頂：送 PATCH pinned=false，卡片從置頂清單移除，不碰屬性", async () => {
    server.putCard({ ...specExampleCard(24), pinned: true });
    renderAt("/life/collection");
    const pinned = await screen.findByRole("list", { name: "本季置頂的賽後卡" });
    fireEvent.click(within(pinned).getByRole("button", { name: "取消置頂：2026-04-05" }));
    await screen.findByText("還沒有置頂的賽後卡。打開一張賽後卡就可以置頂。");
    const patch = server.calls.find((c) => c.method === "PATCH")!;
    expect(patch.body).toEqual({ pinned: false });
    expect(server.cards.get(24)!.attributes.find((a) => a.code === "CON")!.after).toBe("45.51");
  });
});

describe("規格 §9.2 的兩個案例", () => {
  it("第 24 場前 18 安＋2 安得到單季 20 安；改判成 1 安後徽章移到第 25 場，第 24 場收藏（置頂）保留", async () => {
    const g24 = withBadges(battingCard(24, "2026-06-01", 2), ["season_hits_20"], { pinned: true });
    const g25 = battingCard(25, "2026-06-08", 1);
    server.putCard(g24);
    server.putCard(g25);
    server.badges = [{ badge_code: "season_hits_20", scope_key: "season:3", kind: "milestone", game_id: 24, game_date: "2026-06-01", awarded_at: "2026-06-01T12:00:00Z" }];
    const before = renderAt("/life/games/24");
    expect(await screen.findByText("單季 20 安")).toBeInTheDocument();
    before.unmount();

    // 改判：第 24 場 1 安，徽章由整季重播移到第 25 場；第 24 場仍是置頂。
    const revised24 = withBadges(battingCard(24, "2026-06-01", 1), [], { pinned: true, revised: true, revised_at: "2026-06-09T01:00:00Z" });
    revised24.revision = {
      revised_at: "2026-06-09T01:00:00Z", reason: "game_revised", previous_data_version: 1,
      previous_after_attrs: { CON: "42.39" }, after_diffs: { CON: "0.00" }, previous_stats: structuredClone(g24.stats),
    };
    server.putCard(revised24);
    server.putCard(withBadges(g25, ["season_hits_20"]));
    server.badges = [{ badge_code: "season_hits_20", scope_key: "season:3", kind: "milestone", game_id: 25, game_date: "2026-06-08", awarded_at: "2026-06-09T01:00:00Z" }];

    const after24 = renderAt("/life/games/24");
    await screen.findByTestId("revision");
    expect(screen.queryByText("單季 20 安")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "取消置頂" })).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "個人成績：上一版 → 目前" })).toHaveTextContent("打擊・安打：2 → 1");
    after24.unmount();

    renderAt("/life/collection");
    const badges = await screen.findByRole("list", { name: "本季的有效徽章" });
    expect(within(badges).getByRole("link", { name: /2026-06-08 的賽後卡/ })).toHaveAttribute("href", "/life/games/25");
    const pinned = await screen.findByRole("list", { name: "本季置頂的賽後卡" });
    expect(pinned).toHaveTextContent("2026-06-01");
    expect(pinned).toHaveTextContent("已修訂");
  });

  it("四壞挑戰：缺欄的那場順延（卡片沒有挑戰結果），之後明確 0 四壞的那場顯示未達成，不另扣屬性", async () => {
    // 第 30 場：保送沒有分開記錄 → 不適用、順延；挑戰仍在進行中。
    const g30 = battingCard(30, "2026-06-10", 1);
    server.putCard(g30);
    server.challenge.personal_goal_only = false;
    server.challenge.current = {
      choice_id: 5, target_code: "walk", status: "selected", reason_code: null,
      selected_at: "2026-06-09T00:00:00Z", effective_after: "2026-06-09T00:00:00Z", game_id: null,
    };
    const first = renderAt("/life/games/30");
    await screen.findByText(/八項屬性變化/);
    expect(screen.queryByTestId("card-challenge")).not.toBeInTheDocument();
    first.unmount();

    // 第 31 場：保送有分開記錄且為 0 → 未達成。
    const g31 = battingCard(31, "2026-06-17", 0, {
      challenge: { choice_id: 5, target_code: "walk", status: "not_achieved", reason_code: "target_not_met" },
    });
    g31.stats!.not_recorded = g31.stats!.not_recorded.filter((f) => f !== "batting.bb" && f !== "batting.hp");
    server.putCard(g31);
    server.challenge.current = null;
    server.challenge.recent_results = [
      { choice_id: 5, target_code: "walk", status: "not_achieved", reason_code: "target_not_met", selected_at: "2026-06-09T00:00:00Z", game_id: 31, game_date: "2026-06-17" },
    ];
    const { container } = renderAt("/life/games/31");
    const challenge = await screen.findByTestId("card-challenge");
    expect(challenge).toHaveTextContent("下一場挑戰：選到四壞");
    expect(challenge).toHaveTextContent("這場未達成，不影響任何屬性。");
    // 屬性只有正常的出賽成長，沒有因挑戰而減少的項目。
    expect(screen.queryByText("狀態調整期")).not.toBeInTheDocument();
    expect(challenge.textContent).not.toMatch(/失敗|扣分|懲罰/);
    expect((container.textContent ?? "").replaceAll("盜壘失敗", "")).not.toMatch(/失敗|扣分|懲罰/);
  });
});
