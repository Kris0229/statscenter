import { describe, expect, it } from "vitest";
import { roleLabel } from "./roles";

describe("roleLabel (T39)", () => {
  it("shows the four account roles by their unified names", () => {
    expect(roleLabel("super_admin")).toBe("系統管理員");
    expect(roleLabel("admin")).toBe("聯盟管理員");
    expect(roleLabel("power")).toBe("球隊管理員");
    expect(roleLabel("user")).toBe("球員");
  });
});
