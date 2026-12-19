import { describe, expect, it } from "vitest";

import shared from "./__fixtures__/creation-catalog.shared.json";
import {
  ATTRIBUTE_ORDER,
  BASE_VALUE,
  DICE_PER_SET,
  LINEAGES,
  MAX_DICE_PER_ATTRIBUTE,
  ORIGINS,
  missingSignals,
  originBaseline,
  sumAttributes,
  topTwo,
} from "./catalog";
import type { AttributeCode } from "@/api/life";

// 前端靜態對照必須和後端一致：後端 test_life_creation.py 也拿同一份 JSON 和
// creation.py、r1_params.py、engine.py 比對（BL07 驗收 9）。
describe("創角靜態對照與後端共用資料一致", () => {
  it("基礎值、骰子數、單項上限、屬性順序", () => {
    expect(BASE_VALUE).toBe(shared.base_value);
    expect(DICE_PER_SET).toBe(shared.dice_per_set);
    expect(MAX_DICE_PER_ATTRIBUTE).toBe(shared.max_dice_per_attribute);
    expect(ATTRIBUTE_ORDER).toEqual(shared.attribute_order);
  });

  it("五個出身的代碼與加成", () => {
    expect(Object.fromEntries(ORIGINS.map((o) => [o.code, o.bonus]))).toEqual(shared.origins);
  });

  it("五個流派的上限與權重", () => {
    const fromCatalog = Object.fromEntries(
      LINEAGES.map((l) => [l.code, l.phaseWeights ? { cap: l.cap, phase_weights: l.phaseWeights } : { cap: l.cap, weights: l.weights }]),
    );
    expect(fromCatalog).toEqual(shared.lineages);
  });

  it("規格算例：城市球場、骰子 6、4、3、2、1 → 34、42、37、32、30、30、30、31，合計 266，優勢 CON、EYE", () => {
    const ex = shared.spec_example;
    const values = originBaseline(ex.origin as never);
    for (const p of ex.allocation) values[p.attribute as AttributeCode] += ex.dice[p.die - 1];
    expect(values).toEqual(ex.attributes);
    expect(sumAttributes(values)).toBe(ex.total);
    expect(topTwo(values)).toEqual(ex.top_attributes);
  });

  it("最高兩項同分時照標準順序", () => {
    const values = Object.fromEntries(ATTRIBUTE_ORDER.map((a) => [a, 30])) as Record<AttributeCode, number>;
    values.STA = 40;
    values.DEF = 40;
    values.CON = 40;
    expect(topTwo(values)).toEqual(["CON", "DEF"]);
  });

  it("流派預覽：列出聯盟沒有完整記錄的訊號；素人出身另看賽季起訖日", () => {
    const caps = { batting_core: "complete", batting_extra_base: "not_recorded", batting_rbi: "complete", batting_sacrifices: "undetermined", season_frozen_dates: "not_recorded" };
    const batter = LINEAGES.find((l) => l.code === "batter")!;
    expect(missingSignals(batter, caps).map((m) => [m.key, m.state, m.attributes])).toEqual([
      ["batting_extra_base", "not_recorded", ["POW"]],
      ["batting_sacrifices", "undetermined", ["CON"]],
    ]);
    const rookie = LINEAGES.find((l) => l.code === "rookie")!;
    expect(missingSignals(rookie, caps).map((m) => m.key)).toContain("season_frozen_dates");
    expect(missingSignals(batter, { ...caps, batting_extra_base: "complete", batting_sacrifices: "complete" })).toEqual([]);
  });
});
