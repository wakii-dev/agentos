import { describe, expect, it } from "vitest";
import { ACKS, TITLE_MAX, ackOf, linkHash, packetTitle } from "./title";

const m = (vi: string, en: string) => ({ vi, en });

describe("packet title", () => {
  it("takes the counted thing when there is one, in vi and en", () => {
    const label = m("Đợt này 12 ticket BHXH, kiểm tra giúp nhé.", "12 BHXH tickets this round. Please check.");
    expect(packetTitle(label, "vi")).toBe("12 ticket BHXH");
    expect(packetTitle(label, "en")).toBe("12 BHXH tickets");
    expect(packetTitle(m("Có 48 giao dịch lỗi, truy vết giúp nhé.", "48 failed. Can you trace them for me?"), "vi")).toBe("48 giao dịch lỗi");
    expect(packetTitle(m("Có 48 giao dịch lỗi, truy vết giúp nhé.", "48 failed. Can you trace them for me?"), "en")).toBe("48 failed");
    expect(packetTitle(m("Kéo giúp nhật ký nhiệt độ 24 giờ qua.", "Please pull the last 24 hours of temps."), "en")).toBe("24 hours of temps");
  });

  it("otherwise the first words of the first clause", () => {
    expect(packetTitle(m("Đây là vết giao dịch, đối chiếu giúp nhé.", "Here are the traces. Please cross-check."), "vi")).toBe("Đây là vết giao");
    expect(packetTitle(m("Đây là vết giao dịch, đối chiếu giúp nhé.", "Here are the traces. Please cross-check."), "en")).toBe("Here are the traces");
  });

  it("is never longer than the card allows, cut on a word", () => {
    const long = packetTitle(m("Chuẩnbịhợpđồngnhânsựđợtmười ngay", "Supercalifragilisticexpialidocious contracts"), "en");
    expect(long.length).toBeLessThanOrEqual(TITLE_MAX);
    expect(long.endsWith("…")).toBe(true);
    const words = packetTitle(m("Rà soát toàn bộ hợp đồng lao động", "Review absolutely every labour contract today"), "en");
    expect(words.length).toBeLessThanOrEqual(TITLE_MAX);
  });

  it("has a fallback when nothing is said", () => {
    expect(packetTitle(undefined, "vi")).toBe("Hồ sơ công việc");
    expect(packetTitle(undefined, "en")).toBe("Work item");
    expect(packetTitle(m("", ""), "en")).toBe("Work item");
  });
});

describe("acknowledgement", () => {
  it("is deterministic per link and one of the replies", () => {
    const l = { from: "w_a", to: "w_b", stepId: "s1" };
    expect(ackOf(l)).toBe(ackOf({ ...l }));
    expect(ACKS).toContain(ackOf(l));
    expect(linkHash(l)).toBe(linkHash({ ...l }));
  });

  it("varies across links", () => {
    const seen = new Set(Array.from({ length: 40 }, (_, i) => ackOf({ from: `w_${i}`, to: "w_z", stepId: `s${i}` })));
    expect(seen.size).toBeGreaterThan(1);
  });

  it("every reply has both languages, no jargon", () => {
    for (const a of ACKS) {
      expect(a.vi.length).toBeGreaterThan(0);
      expect(a.en.length).toBeGreaterThan(0);
      expect(`${a.vi} ${a.en}`.toLowerCase()).not.toMatch(/agent|archetype|op-chain/); // naming-ignore: asserts the banned words are absent
    }
  });
});
