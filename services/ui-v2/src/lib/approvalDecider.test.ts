/** #2111: MỘT bộ trạng thái "phiếu đã xong" cho mọi bề mặt phiếu duyệt. */
import { describe, expect, it } from "vitest";
import { isApprovalDecided, isApprovalSettled } from "@/lib/approvalDecider";

describe("approvalDecider — phiếu đã xong / đã có quyết định", () => {
  it("cancelled (ca làm đã kết thúc) là đã xong nhưng không có quyết định duyệt/từ chối", () => {
    expect(isApprovalSettled("cancelled")).toBe(true);
    expect(isApprovalDecided("cancelled")).toBe(false);
  });

  it("approved / rejected đã xong và có quyết định; pending / lạ / rỗng thì chưa", () => {
    for (const s of ["approved", "rejected"]) {
      expect(isApprovalSettled(s)).toBe(true);
      expect(isApprovalDecided(s)).toBe(true);
    }
    for (const s of ["pending", "weird", "", null, undefined]) {
      expect(isApprovalSettled(s)).toBe(false);
      expect(isApprovalDecided(s)).toBe(false);
    }
  });
});
