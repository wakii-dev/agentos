import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { VerifyClusterCard } from "@/components/wizard/steps/VerifyClusterCard";
import type { VerifyCluster } from "@/lib/types";

// #1681: nhãn lý do là Badge `wrap`; mã lạ từ máy chủ không in thô.
describe("VerifyClusterCard — nhãn lý do", () => {
  const base = { rows: [], severity: "warning" } as unknown as VerifyCluster;

  it("mã đã biết ⇒ nhãn tiếng Việt, trong Badge cho phép xuống dòng", () => {
    render(<VerifyClusterCard cluster={{ ...base, reason_code: "unmatched_key" } as VerifyCluster} applying={false} onApply={() => {}} />);
    const badge = screen.getByText("Chưa ghép được khóa");
    expect(badge.className).toContain("whitespace-normal");
  });

  it("mã lạ ⇒ mã đã làm đẹp, KHÔNG in nguyên mã máy", () => {
    render(<VerifyClusterCard cluster={{ ...base, reason_code: "brand_new_reason" } as VerifyCluster} applying={false} onApply={() => {}} />);
    expect(screen.getByText("Brand new reason")).toBeTruthy();
    expect(screen.queryByText("brand_new_reason")).toBeNull();
  });
});
