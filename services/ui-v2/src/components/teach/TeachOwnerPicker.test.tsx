/**
 * Bộ chọn nhân viên số phụ trách — ô tìm chỉ hiện khi danh sách đủ dài + danh sách cuộn trong khung (U-5,
 * spec ui-ux-polish-wave-1 R-A5).
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { TeachOwnerPicker } from "@/components/teach/TeachOwnerPicker";
import type { OwnerCandidates } from "@/components/wizard/ownerCandidates";
import type { Worker } from "@/lib/workforceApi";

function worker(n: number): Worker {
  return {
    worker_id: `wk_${n}`, display_name: `Nhân viên ${n}`, job_role: null, org_unit: null, owner_sub: null,
    manager_sub: null, visibility: "tenant", workplace: "cluster", delegation_level: 2, status: "active",
    workflows: [], usage: null, open_issues: 0, created_at: null, updated_at: null,
  };
}
function owners(count: number, partial: Partial<OwnerCandidates> = {}): OwnerCandidates {
  return {
    candidates: Array.from({ length: count }, (_, i) => worker(i + 1)), viewerGroups: [], loading: false,
    error: null, truncated: false, query: "", setQuery: vi.fn(), ...partial,
  };
}
function renderPicker(o: OwnerCandidates) {
  return render(<TeachOwnerPicker owners={o} value="" onChange={() => {}} />);
}

describe("TeachOwnerPicker — ô tìm theo độ dài danh sách (U-5)", () => {
  it("7 ứng viên ⇒ có ô tìm", () => {
    renderPicker(owners(7));
    expect(screen.getByRole("searchbox")).toBeTruthy();
  });
  it("6 ứng viên ⇒ chưa cần ô tìm (ngưỡng là > 6)", () => {
    renderPicker(owners(6));
    expect(screen.queryByRole("searchbox")).toBeNull();
  });
  it("5 ứng viên ⇒ không có ô tìm", () => {
    renderPicker(owners(5));
    expect(screen.queryByRole("searchbox")).toBeNull();
  });
  it("đang tìm: ô tìm không biến mất dù kết quả lọc chỉ còn 2", () => {
    renderPicker(owners(2, { query: "Nhân" }));
    expect(screen.getByRole("searchbox")).toBeTruthy();
  });
  it("danh sách radio nằm trong khung cuộn có scrollbar-ui", () => {
    const { container } = renderPicker(owners(7));
    const box = container.querySelector(".overflow-y-auto");
    expect(box).not.toBeNull();
    expect(box!.className).toContain("max-h-72");
    expect(box!.className).toContain("scrollbar-ui");
    expect(box!.querySelectorAll('input[type="radio"]').length).toBe(7);
  });
});