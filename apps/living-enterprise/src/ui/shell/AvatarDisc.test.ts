import { describe, expect, it } from "vitest";
import { initialsOf } from "./AvatarDisc";

describe("initialsOf", () => {
  it("skips the shared 'An' prefix so colleagues stay distinguishable", () => {
    expect(initialsOf("An Điều Tra Đơn Hàng Thanh Toán")).toBe("ĐT");
    expect(initialsOf("An Đối Soát Thanh Toán")).toBe("ĐS");
    expect(new Set(["An Điều Tra Đơn Hàng", "An Đối Soát Công Nợ", "An Tổng Hợp Báo Cáo"].map(initialsOf)).size).toBe(3);
  });
  it("keeps 'An' when it is the given name: nothing else would identify the person", () => {
    expect(initialsOf("An Khang")).toBe("AK");
    expect(initialsOf("An")).toBe("A");
  });
  it("uses the first two words of any other name", () => {
    expect(initialsOf("Minh Quân")).toBe("MQ");
    expect(initialsOf("Thanh")).toBe("T");
  });
  it("degrades to a placeholder for an empty name", () => {
    expect(initialsOf("   ")).toBe("?");
  });
});
