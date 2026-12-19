import { describe, expect, it } from "vitest";

import { FakeLifeServer } from "./fakeLifeServer";

// BL07 審查細節 2：假伺服器和後端一樣，擲骰、配點、確認也檢查能否建立；功能關閉時寫入路由回 404。

async function call(server: FakeLifeServer, method: string, path: string, body?: unknown, headers?: Record<string, string>) {
  const res = await server.fetch(`http://api.test/api/v1${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return { status: res.status, body: await res.json() };
}

describe("FakeLifeServer 與後端協定一致", () => {
  it("不能建立時，擲骰、配點、確認都回 403 player_inactive", async () => {
    const server = new FakeLifeServer({ canCreate: false });
    server.seed({ rolls: [[6, 4, 3, 2, 1]], allocation: [{ die: 1, attribute: "CON" }] });
    for (const [method, path, body] of [
      ["POST", "/life/characters/12/rolls", { version: 1, reroll: false }],
      ["PUT", "/life/characters/12/allocation", { version: 1, allocation: [] }],
      ["POST", "/life/characters/12/confirm", { version: 1 }],
    ] as const) {
      const res = await call(server, method, path, body);
      expect(res.status, path).toBe(403);
      expect(res.body.code).toBe("player_inactive");
    }
  });

  it("聯盟開關關閉（enabled: false）：/me 回 enabled false，四條寫入與卡片路由都回 404", async () => {
    const server = new FakeLifeServer({ enabled: false });
    server.seed({ rolls: [[6, 4, 3, 2, 1]] });
    expect((await call(server, "GET", "/life/me")).body).toEqual({ enabled: false });
    for (const [method, path, body] of [
      ["POST", "/life/characters", { origin_code: "city", lineage_code: "batter" }],
      ["POST", "/life/characters/12/rolls", { version: 1, reroll: false }],
      ["PUT", "/life/characters/12/allocation", { version: 1, allocation: [] }],
      ["POST", "/life/characters/12/confirm", { version: 1 }],
      ["GET", "/life/characters/12/state", undefined],
      ["GET", "/life/characters/12/games", undefined],
    ] as const) {
      const res = await call(server, method, path, body);
      expect(res.status, path).toBe(404);
      expect(res.body.code).toBe("not_found");
    }
  });

  it("單張卡：待結算回 202 與 Retry-After；草稿讀單張卡 404；cursor 壞掉 422", async () => {
    const server = new FakeLifeServer();
    server.seed({ rolls: [[6, 4, 3, 2, 1]] });
    expect((await call(server, "GET", "/life/characters/12/games/1")).status).toBe(404);
    server.state!.status = "active";
    server.putCard({ ...(await import("./cardFixtures")).specExampleCard(), state: "pending", retry_after_seconds: 5 });
    const res = await server.fetch("http://api.test/api/v1/life/characters/12/games/24");
    expect(res.status).toBe(202);
    expect(res.headers.get("Retry-After")).toBe("5");
    expect((await call(server, "GET", "/life/characters/12/games?cursor=bad")).body.code).toBe("invalid_cursor");
  });
});
