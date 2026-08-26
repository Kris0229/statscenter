import { describe, expect, it } from "vitest";

import { cellState, hitsInconsistent, rowHasError } from "./validation";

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
