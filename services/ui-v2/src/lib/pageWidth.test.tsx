import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AppShell } from "@/components/AppShell";
import { PAGE_WIDTH_CLASS, pageWidthTier } from "@/lib/pageWidth";

vi.mock("@/lib/useCapability", () => ({ useCapabilitySet: () => ({ can: () => true, loading: false, resolved: true }) }));
vi.mock("@/lib/api", () => ({ api: { currentUser: () => ({ username: "u", name: "U" }), logout: vi.fn() } }));

describe("pageWidthTier — bậc độ rộng theo route ở MỘT nơi (#1680)", () => {
  it("trang làm việc ⇒ wide (Dạy việc, chạy quy trình, nhật ký, sơ đồ tổ chức, bảng quản trị)", () => {
    for (const path of [
      "/workflows/new", "/workflows/new/abc123", "/workflows/drafts", "/workflows/wf-1/run", "/templates/t-1/run",
      "/runs", "/runs/r-1/audit", "/audit", "/workforce/org-chart", "/kb-admin", "/content-safety",
      "/admin/users", "/admin/mcp-servers", "/admin/rbac",
      "/recording-studio/sk-1/recordings/rec-1/edit", // #1693
      "/insights", "/insights/overview", // #3323 R-14: tab Tổng quan (dashboard ticket theo phòng)
    ]) expect(pageWidthTier(path), path).toBe("wide");
  });

  it("/insights/overview rộng, ba tab còn lại của màn Giá trị & điểm nghẽn giữ standard (R-14)", () => {
    for (const path of ["/insights/value", "/insights/bottlenecks", "/insights/goals"]) {
      expect(pageWidthTier(path), path).toBe("standard");
    }
  });

  it("luồng kể việc Đăng ký Oshin số ⇒ bleed (spec work-intake AD-13); màn Portal của nó giữ standard", () => {
    for (const path of ["/work-intake", "/work-intake/new", "/work-intake/wi-1/story", "/work-intake/wi-1/questions", "/work-intake/wi-1/six-clear"]) {
      expect(pageWidthTier(path), path).toBe("bleed");
    }
    for (const path of ["/work-intake/mine", "/work-intake/wi-1", "/work-intake/manage", "/work-intake/manage/wi-1"]) {
      expect(pageWidthTier(path), path).toBe("standard");
    }
  });

  it("trang chưa khai ⇒ standard, y như max-w-6xl cũ (không phá trang đang ổn)", () => {
    for (const path of [
      "/overview", "/workflows", "/workflows/wf-1", "/workflows/wf-1/detail", "/runs/r-1", "/settings",
      "/kb-chat", "/my-connections", "/workforce", "/workforce/w-1", "/templates", "/unknown",
      // #1693: chỉ màn Sửa các bước ghi là wide; trang kỹ năng và Xem lại bản ghi giữ standard.
      "/recording-studio/sk-1", "/recording-studio/sk-1/recordings/rec-1/review", "/recording-studio/sk-1/recordings/rec-1/edit/x",
    ]) expect(pageWidthTier(path), path).toBe("standard");
  });

  it("lớp độ rộng là token ngữ nghĩa, không phải max-w thô", () => {
    expect(PAGE_WIDTH_CLASS).toEqual({ standard: "max-w-page", wide: "max-w-page-wide", bleed: "max-w-none" });
  });
});

describe("AppShell áp bậc độ rộng cho khung nội dung", () => {
  function renderAt(path: string) {
    render(
      <MemoryRouter initialEntries={[path]}>
        <Routes><Route path="*" element={<AppShell><div>noi-dung</div></AppShell>} /></Routes>
      </MemoryRouter>,
    );
    return screen.getByText("noi-dung").parentElement as HTMLElement;
  }

  it("/workflows/new ⇒ khung wide; /overview ⇒ khung standard", () => {
    const wide = renderAt("/workflows/new");
    expect(wide.dataset.widthTier).toBe("wide");
    expect(wide.className).toContain("max-w-page-wide");
    expect(wide.className).not.toContain("max-w-6xl");
  });

  it("/recording-studio/…/edit ⇒ khung wide (#1693)", () => {
    const wide = renderAt("/recording-studio/sk-1/recordings/rec-1/edit");
    expect(wide.dataset.widthTier).toBe("wide");
    expect(wide.className).toContain("max-w-page-wide");
  });

  it("/insights/overview ⇒ khung wide (R-14)", () => {
    const wide = renderAt("/insights/overview");
    expect(wide.dataset.widthTier).toBe("wide");
    expect(wide.className).toContain("max-w-page-wide");
  });

  it("/insights/value ⇒ khung standard (R-14)", () => {
    const std = renderAt("/insights/value");
    expect(std.dataset.widthTier).toBe("standard");
    expect(std.className).not.toContain("max-w-page-wide");
  });

  it("trang đọc giữ khung standard", () => {
    const std = renderAt("/overview");
    expect(std.dataset.widthTier).toBe("standard");
    expect(std.className).toContain("max-w-page");
    expect(std.className).not.toContain("max-w-page-wide");
  });
});
