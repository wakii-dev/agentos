import { describe, expect, it } from "vitest";
import { capabilityAllowed, NAV_ITEMS } from "@/lib/nav";

describe("capabilityAllowed", () => {
  it("không khai cổng ⇒ qua", () => {
    expect(capabilityAllowed(undefined, () => false)).toBe(true);
  });

  it("chuỗi ⇒ can(chuỗi); mảng ⇒ có MỘT trong các quyền", () => {
    expect(capabilityAllowed("kb.read", (p) => p === "kb.read")).toBe(true);
    expect(capabilityAllowed(["a", "b"], (p) => p === "b")).toBe(true);
    expect(capabilityAllowed(["a", "b"], () => false)).toBe(false);
  });

  it("bộ khung: NAV_ITEMS rỗng", () => {
    expect(NAV_ITEMS).toHaveLength(0);
  });
});
