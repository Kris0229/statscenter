import { describe, expect, it } from "vitest";

import {
  buildLineupRows,
  buildPitchingLines,
  cellState,
  hitsInconsistent,
  nextGhostNo,
  rowHasError,
  rowIdentityKey,
  sortByBattingOrder,
} from "./validation";

describe("hitsInconsistent", () => {
  it("is false when h >= 2b+3b+hr", () => {
    expect(hitsInconsistent({ h: 2, b2: 1, b3: 0, hr: 1 })).toBe(false);
  });

  it("is true when h < 2b+3b+hr", () => {
    expect(hitsInconsistent({ h: 1, b2: 1, b3: 0, hr: 1 })).toBe(true);
  });
});

describe("rowHasError", () => {
  it("flags a row whose hits are inconsistent", () => {
    expect(rowHasError({ h: 2, b2: 0, b3: 0, hr: 0 })).toBe(false);
    expect(rowHasError({ h: 0, b2: 0, b3: 0, hr: 1 })).toBe(true);
  });
});

describe("cellState", () => {
  it("is neutral for an untouched blank cell with no snapshot", () => {
    expect(cellState(0, undefined, false, 0, false, false)).toBe("neutral");
  });

  it("is neutral when current and saved are both still blank", () => {
    expect(cellState(0, 0, true, 0, false, false)).toBe("neutral");
  });

  it("is dirty for a new non-blank value with no snapshot yet", () => {
    expect(cellState(3, undefined, false, 0, false, false)).toBe("dirty");
  });

  it("is saved when the current value matches the last-saved snapshot", () => {
    expect(cellState(3, 3, true, 0, false, false)).toBe("saved");
  });

  it("is dirty when the current value diverges from the saved snapshot", () => {
    expect(cellState(4, 3, true, 0, false, false)).toBe("dirty");
  });

  it("is dirty when a previously-saved value is cleared back to blank", () => {
    expect(cellState(0, 3, true, 0, false, false)).toBe("dirty");
  });

  it("error takes precedence over dirty/saved", () => {
    expect(cellState(3, 3, true, 0, true, false)).toBe("error");
  });

  it("readonly takes precedence over error", () => {
    expect(cellState(3, 3, true, 0, true, true)).toBe("readonly");
  });
});

function row(bat_order: number | null, sub_index = 0, tag = "") {
  return { line: { bat_order, sub_index }, tag };
}

describe("sortByBattingOrder", () => {
  it("sorts rows added out of order back into ascending bat_order", () => {
    const rows = [row(1, 0, "a"), row(4, 0, "d"), row(2, 0, "b"), row(3, 0, "c")];
    expect(sortByBattingOrder(rows).map((r) => r.tag)).toEqual(["a", "b", "c", "d"]);
  });

  it("breaks bat_order ties by sub_index (pinch-hit slots)", () => {
    const rows = [row(2, 1, "pinch"), row(1, 0, "leadoff"), row(2, 0, "starter")];
    expect(sortByBattingOrder(rows).map((r) => r.tag)).toEqual(["leadoff", "starter", "pinch"]);
  });

  it("sorts blank (null bat_order) rows to the end, preserving their order", () => {
    const rows = [row(null, 0, "blank1"), row(2, 0, "b"), row(null, 0, "blank2"), row(1, 0, "a")];
    expect(sortByBattingOrder(rows).map((r) => r.tag)).toEqual(["a", "b", "blank1", "blank2"]);
  });

  it("does not mutate the input array", () => {
    const rows = [row(2, 0, "b"), row(1, 0, "a")];
    sortByBattingOrder(rows);
    expect(rows.map((r) => r.tag)).toEqual(["b", "a"]);
  });
});

describe("nextGhostNo", () => {
  it("starts at 1 when neither batting nor pitching has any Ghost", () => {
    expect(nextGhostNo([{ ghostNo: null }], [{ ghostNo: null }])).toBe(1);
  });

  it("picks the smallest unused positive integer across both batting and pitching", () => {
    expect(
      nextGhostNo([{ ghostNo: 1 }, { ghostNo: 3 }], [{ ghostNo: 2 }]),
    ).toBe(4);
    expect(
      nextGhostNo([{ ghostNo: 2 }], [{ ghostNo: 3 }]),
    ).toBe(1);
    expect(
      nextGhostNo([{ ghostNo: 1 }], [{ ghostNo: 3 }]),
    ).toBe(2);
  });
});

describe("buildLineupRows and buildPitchingLines (Ghost payloads)", () => {
  it("emits { ghost_no } without number key for Ghost lineup rows, and { number } for rostered rows", () => {
    const payload = buildLineupRows([
      {
        numberText: "10",
        ghostNo: null,
        line: { bat_order: 1, sub_index: 0, is_pinch: false, position_id: 2 },
      },
      {
        numberText: "",
        ghostNo: 1,
        line: { bat_order: 2, sub_index: 0, is_pinch: false, position_id: 3 },
      },
      {
        numberText: "",
        ghostNo: null,
        line: { bat_order: 3, sub_index: 0, is_pinch: false, position_id: null },
      },
    ]);

    expect(payload).toEqual([
      { number: 10, bat_order: 1, sub_index: 0, is_pinch: false, position_id: 2 },
      { ghost_no: 1, bat_order: 2, sub_index: 0, is_pinch: false, position_id: 3 },
    ]);
    expect("number" in payload[1]).toBe(false);
    expect("ghost_no" in payload[0]).toBe(false);
  });

  it("emits { ghost_no } without number key and clears decision flags for Ghost pitching rows", () => {
    const baseLine = {
      seq: 1,
      outs: 6,
      np: 30,
      bf: 8,
      ab: 7,
      h: 2,
      hr: 0,
      bb: 1,
      hp: 0,
      so: 3,
      r: 1,
      er: 1,
      wp: 0,
      gs: true,
      cg: false,
      sho: false,
      is_win: true,
      is_loss: false,
      is_save: false,
      is_hold: false,
      is_blown_save: false,
      is_save_opportunity: false,
    };

    const payload = buildPitchingLines([
      { numberText: "", ghostNo: 2, line: baseLine },
      { numberText: "18", ghostNo: null, line: { ...baseLine, seq: 2 } },
    ]);

    expect(payload).toHaveLength(2);
    expect(payload[0].ghost_no).toBe(2);
    expect("number" in payload[0]).toBe(false);
    expect(payload[0].gs).toBe(true);
    expect(payload[0].is_win).toBe(false);
    expect(payload[1].number).toBe(18);
    expect("ghost_no" in payload[1]).toBe(false);
    expect(payload[1].is_win).toBe(true);
  });

  it("distinguishes Ghost identity tokens from blank and rostered numbers for save-state", () => {
    expect(rowIdentityKey({ numberText: "", ghostNo: null })).toBe("");
    expect(rowIdentityKey({ numberText: "12", ghostNo: null })).toBe("12");
    expect(rowIdentityKey({ numberText: "", ghostNo: 1 })).toBe("G:1");
  });
});
