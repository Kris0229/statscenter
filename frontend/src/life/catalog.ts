// 創角的靜態對照（設計 §5、§6.1；規格 §2.2–§2.5、§15.1）。BL06 沒有目錄 API，
// 出身、流派的名稱、說明與數值由前端維護這一份。數值必須與後端 creation.py、
// r1_params.py 相同：catalog.test.ts 拿這裡和 __fixtures__/creation-catalog.shared.json
// 比對，後端 test_life_creation.py 也拿同一份 JSON 和 creation.py 比對。
import type { AttributeCode, LineageCode, OriginCode } from "@/api/life";

export const BASE_VALUE = 30;
export const DICE_PER_SET = 5;
export const MAX_DICE_PER_ATTRIBUTE = 12;

/** 標準順序：顯示、同分排序都照這個（規格 §13.1）。 */
export const ATTRIBUTE_ORDER: AttributeCode[] = ["POW", "CON", "EYE", "SPD", "DEF", "ARM", "CTL", "STA"];

export const ATTRIBUTE_LABELS: Record<AttributeCode, string> = {
  POW: "力量",
  CON: "接觸",
  EYE: "選球",
  SPD: "速度",
  DEF: "守備",
  ARM: "肩力",
  CTL: "控球",
  STA: "續航",
};

export const ATTRIBUTE_HINTS: Record<AttributeCode, string> = {
  POW: "把球打遠的能力",
  CON: "咬中球、不揮空",
  EYE: "好球帶判斷與耐心",
  SPD: "跑壘與盜壘",
  DEF: "守備穩定與範圍",
  ARM: "傳球力量與球威",
  CTL: "投球控制力",
  STA: "體力與穩定度",
};

export function attributeName(code: AttributeCode): string {
  return `${ATTRIBUTE_LABELS[code]}（${code}）`;
}

export interface OriginInfo {
  code: OriginCode;
  name: string;
  style: string;
  bonus: Partial<Record<AttributeCode, number>>;
}

export const ORIGINS: OriginInfo[] = [
  { code: "harbor", name: "海線漁港", style: "力量型", bonus: { POW: 6, ARM: 4 } },
  { code: "mountain", name: "山線部落", style: "速度型", bonus: { SPD: 6, DEF: 4 } },
  { code: "city", name: "城市球場", style: "技巧型", bonus: { CON: 6, EYE: 4 } },
  {
    code: "campus",
    name: "校園球隊",
    style: "均衡型",
    bonus: { POW: 2, CON: 2, EYE: 2, SPD: 2, DEF: 2, ARM: 2, CTL: 2, STA: 2 },
  },
  { code: "town", name: "鄉鎮球場", style: "韌性型", bonus: { STA: 6, CTL: 4 } },
];

export function originInfo(code: OriginCode | null | undefined): OriginInfo | undefined {
  return ORIGINS.find((o) => o.code === code);
}

/** 出身帶來的初始值（還沒擲骰）：每項 30 + 出身加成。 */
export function originBaseline(code: OriginCode): Record<AttributeCode, number> {
  const bonus = originInfo(code)?.bonus ?? {};
  return Object.fromEntries(ATTRIBUTE_ORDER.map((a) => [a, BASE_VALUE + (bonus[a] ?? 0)])) as Record<
    AttributeCode,
    number
  >;
}

export function sumAttributes(values: Record<AttributeCode, number>): number {
  return ATTRIBUTE_ORDER.reduce((total, a) => total + values[a], 0);
}

export interface LineageInfo {
  code: LineageCode;
  name: string;
  imagery: string;
  summary: string;
  cap: number;
  /** 各屬性的成長權重；素人出身依賽季階段變化，改用 phaseWeights。 */
  weights?: Record<AttributeCode, number>;
  phaseWeights?: [number, number, number];
}

function weights(favored: AttributeCode[], favoredWeight: number, opposed: AttributeCode[], opposedWeight: number, other: number) {
  return Object.fromEntries(
    ATTRIBUTE_ORDER.map((a) => [a, favored.includes(a) ? favoredWeight : opposed.includes(a) ? opposedWeight : other]),
  ) as Record<AttributeCode, number>;
}

export const LINEAGES: LineageInfo[] = [
  {
    code: "pitcher",
    name: "投手世家",
    imagery: "投球傾向",
    summary: "控球、肩力、續航成長較快，打擊三項較慢。",
    cap: 99,
    weights: weights(["ARM", "CTL", "STA"], 1.3, ["POW", "CON", "EYE"], 0.8, 1.0),
  },
  {
    code: "batter",
    name: "打者世家",
    imagery: "打擊傾向",
    summary: "力量、接觸、選球成長較快，投球三項較慢。",
    cap: 99,
    weights: weights(["POW", "CON", "EYE"], 1.3, ["ARM", "CTL", "STA"], 0.8, 1.0),
  },
  {
    code: "fielder",
    name: "野手世家",
    imagery: "守備傾向",
    summary: "守備、速度、肩力成長較快，其餘略慢。",
    cap: 99,
    weights: weights(["SPD", "DEF", "ARM"], 1.3, [], 0.9, 0.9),
  },
  {
    code: "rookie",
    name: "素人出身",
    imagery: "大器晚成",
    summary: "賽季前段成長較慢，後段較快；八項一視同仁。",
    cap: 99,
    phaseWeights: [0.7, 1.0, 1.5],
  },
  {
    code: "two_way",
    name: "二刀流",
    imagery: "投打雙修",
    summary: "八項成長權重相同，但單項上限是 85。",
    cap: 85,
    weights: weights([], 1.0, [], 1.0, 1.0),
  },
];

export function lineageInfo(code: LineageCode | null | undefined): LineageInfo | undefined {
  return LINEAGES.find((l) => l.code === code);
}

/** 流派加權的屬性（權重大於 1）；素人出身與二刀流沒有特別加權，回空陣列。 */
export function favoredAttributes(lineage: LineageInfo): AttributeCode[] {
  if (!lineage.weights) return [];
  return ATTRIBUTE_ORDER.filter((a) => lineage.weights![a] > 1);
}

// --- 聯盟記錄的訊號（規格 §2.2「每一項屬性都必須有聯盟實際會記錄的數據來源」、§14、§15.1）---
// 鍵是 GET /life/me 的 capabilities；值是 complete、not_recorded、undetermined。

export const CAPABILITY_LABELS: Record<string, string> = {
  batting_core: "打擊基本紀錄（安打、四死球）",
  pitching_core: "投手基本紀錄（出局數、三振）",
  batting_extra_base: "長打（二壘打、三壘打、全壘打）",
  batting_rbi: "打點",
  batting_steals: "盜壘",
  batting_sacrifices: "犧牲打",
  player_fielding_errors: "個人失誤",
  outfield_appearance: "外野守位出場",
  pitching_bf_control: "面對打者數與投手四死球",
  game_mvp: "比賽 MVP",
  season_frozen_dates: "賽季起訖日",
};

/** 每項屬性靠哪些紀錄成長（§15.1 每場事件表）。 */
export const ATTRIBUTE_SIGNALS: Record<AttributeCode, string[]> = {
  POW: ["batting_extra_base", "batting_rbi"],
  CON: ["batting_core", "batting_sacrifices"],
  EYE: ["batting_core"],
  SPD: ["batting_steals"],
  DEF: ["player_fielding_errors"],
  ARM: ["pitching_core", "outfield_appearance"],
  CTL: ["pitching_bf_control"],
  STA: ["pitching_core", "batting_sacrifices", "game_mvp"],
};

export const CAPABILITY_STATE_LABELS: Record<string, string> = {
  not_recorded: "聯盟沒有記錄",
  undetermined: "無法判定是否完整",
};

export interface MissingSignal {
  key: string;
  label: string;
  state: string;
  attributes: AttributeCode[];
}

/** 這個流派在意、但聯盟沒有完整記錄的訊號。素人出身另外依賴賽季起訖日。 */
export function missingSignals(lineage: LineageInfo, capabilities: Record<string, string>): MissingSignal[] {
  const attrs = favoredAttributes(lineage);
  const considered = attrs.length > 0 ? attrs : ATTRIBUTE_ORDER;
  const byKey = new Map<string, MissingSignal>();
  for (const attr of considered) {
    for (const key of ATTRIBUTE_SIGNALS[attr]) {
      const state = capabilities[key];
      if (state === undefined || state === "complete") continue;
      const entry = byKey.get(key) ?? { key, label: CAPABILITY_LABELS[key] ?? key, state, attributes: [] };
      entry.attributes.push(attr);
      byKey.set(key, entry);
    }
  }
  if (lineage.code === "rookie") {
    const state = capabilities.season_frozen_dates;
    if (state !== undefined && state !== "complete") {
      byKey.set("season_frozen_dates", {
        key: "season_frozen_dates",
        label: CAPABILITY_LABELS.season_frozen_dates,
        state,
        attributes: [],
      });
    }
  }
  return [...byKey.values()];
}

/** 最高兩項，同分照標準順序（與後端 creation.top_two 相同）。 */
export function topTwo(values: Record<AttributeCode, number>): AttributeCode[] {
  return [...ATTRIBUTE_ORDER].sort((a, b) => values[b] - values[a] || ATTRIBUTE_ORDER.indexOf(a) - ATTRIBUTE_ORDER.indexOf(b)).slice(0, 2);
}
