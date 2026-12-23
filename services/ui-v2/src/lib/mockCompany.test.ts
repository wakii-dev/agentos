import { describe, expect, it } from "vitest";
import { createMockCompany } from "@/lib/mockCompany";

describe("mockCompany — deterministic (bubble=bot)", () => {
  it("cùng seed + step ⇒ data giống hệt", () => {
    const a = createMockCompany(42).snapshot(3);
    const b = createMockCompany(42).snapshot(3);
    expect(a.bots).toEqual(b.bots);
    expect(a.source).toBe("mock");
  });

  it("khác seed ⇒ trạng thái khác nhau ở một số bot", () => {
    const a = createMockCompany(1).snapshot(5).bots.map((b) => b.status);
    const b = createMockCompany(2).snapshot(5).bots.map((b) => b.status);
    expect(a).not.toEqual(b);
  });

  it("bot pinned giữ nguyên trạng thái mọi step (kẹt/gate dai)", () => {
    const m = createMockCompany(7);
    for (const step of [1, 2, 9]) {
      const scout = m.snapshot(step).bots.find((b) => b.name === "scout");
      expect(scout?.status).toBe("blocked");
    }
  });

  it("shape: enum orca verbatim, có kind terminal lẫn chat, có nhãn repo", () => {
    const s = createMockCompany(1).snapshot(0);
    expect(s.bots.length).toBeGreaterThan(0);
    for (const b of s.bots) {
      expect(["working", "blocked", "waiting", "done"]).toContain(b.status);
      expect(["terminal", "chat"]).toContain(b.kind);
      expect(b.repo.length).toBeGreaterThan(0);
    }
    expect(s.bots.some((b) => b.kind === "terminal")).toBe(true);
    expect(s.bots.some((b) => b.kind === "chat")).toBe(true);
  });
});
