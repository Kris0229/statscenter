import { describe, expect, it } from "vitest";

import { hitsInconsistent, rowHasError } from "./validation";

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
