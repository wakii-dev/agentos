/** Test trang Giới thiệu chung (/overview), spec portal-topbar-dashboard-overview R-7. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { setLocale } from "@/lib/i18n";
import { NAV_ITEMS, type NavItem } from "@/lib/nav";
import { OverviewPage } from "@/pages/Overview";

const h = vi.hoisted(() => ({ denied: new Set<string>() }));
vi.mock("@/lib/useCapability", () => ({
  useCapabilitySet: () => ({ can: (p: string) => !h.denied.has(p), loading: false, resolved: true }),
}));

beforeEach(async () => {
  h.denied.clear();
  await setLocale("vi");
});
afterEach(async () => {
  await setLocale("vi");
});

function renderPage() {
  render(
    <MemoryRouter>
      <OverviewPage />
    </MemoryRouter>,
  );
}

describe("OverviewPage (vi)", () => {
  it("ô đầu: badge, tiêu đề, mô tả, hai nút đi đúng đường dẫn", () => {
    renderPage();
    expect(screen.getByText("Bắt đầu trong vài phút")).toBeTruthy();
    expect(screen.getByRole("heading", { level: 2, name: "Việc bạn làm mỗi ngày,để Nhân viên số làm cùng." })).toBeTruthy();
    expect(screen.getByText("Dạy một việc mẫu, kiểm tra kết quả, rồi mới cho chạy hằng ngày. Việc quan trọng luôn chờ người duyệt.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Dạy việc" }).getAttribute("href")).toBe("/workflows/new");
    expect(screen.getByRole("link", { name: "Chạy quy trình có sẵn" }).getAttribute("href")).toBe("/workflows");
  });

  it("khung bên phải: 4 chặng theo thứ tự, có ghi chú", () => {
    renderPage();
    expect(screen.getByText("Một việc đi qua hệ thống")).toBeTruthy();
    expect(screen.getByText("Chặng nào cũng có chỗ để bạn kiểm tra")).toBeTruthy();
    const steps = screen.getAllByRole("listitem").map((li) => li.textContent);
    expect(steps).toEqual([
      "1. Dạy việcĐưa việc mẫu, chạy thử",
      "2. Nhân viên số làmTheo lịch hoặc khi có ticket",
      "3. Phiếu duyệtChờ người đồng ý",
      "4. Ca làmXem kết quả, chạy lại",
    ]);
  });

  it("'Bạn muốn làm gì hôm nay?': đúng 4 thẻ, đường dẫn từ nav, không câu giải thích", () => {
    renderPage();
    const section = screen.getByRole("heading", { level: 2, name: "Bạn muốn làm gì hôm nay?" }).closest("section") as HTMLElement;
    const links = within(section).getAllByRole("link");
    expect(links.map((a) => a.getAttribute("href"))).toEqual(["/workflows/new", "/approvals", "/runs", "/kb-chat"]);
    expect(links.map((a) => a.textContent)).toEqual([
      "Dạy việcTự động hoá một việc lặp lại",
      "Phiếu duyệtViệc đang chờ bạn đồng ý",
      "Ca làmKết quả và lỗi của từng lần chạy",
      "Hỏi đáp quy địnhHỏi Tím về quy định, chính sách",
    ]);
    expect(screen.queryByText(/chỉ hiện mục/)).toBeNull();
  });

  it("'Hiểu nhanh': Nhân viên số, Quy trình, Ca làm, Phiếu duyệt; không còn 'Lượt chạy' hay 'Bốn khu vực chính'", () => {
    renderPage();
    const region = screen.getByRole("region", { name: "Khái niệm nhanh" });
    expect(region.textContent).toContain("Nhân viên số — đội máy làm một nhóm việc cho phòng");
    expect(region.textContent).toContain("Quy trình — các bước nối thành một việc trọn vẹn");
    expect(region.textContent).toContain("Ca làm — một lần quy trình chạy");
    expect(region.textContent).toContain("Phiếu duyệt — chỗ dừng chờ người đồng ý");
    expect(screen.queryByText(/Lượt chạy/)).toBeNull();
    expect(screen.queryByText(/Bốn khu vực chính/)).toBeNull();
  });

  it("thẻ lối tắt ẩn khi người dùng không có quyền của mục nav (cùng hàm cổng với menu)", () => {
    // Hiện 4 mục chưa có cổng quyền: gắn tạm cổng vào mục nav để chứng minh trang đọc cổng từ NAV_ITEMS.
    const approvals = NAV_ITEMS.find((i) => i.to === "/approvals") as NavItem;
    approvals.capability = "approvals.read";
    try {
      h.denied.add("approvals.read");
      renderPage();
      const section = screen.getByRole("heading", { level: 2, name: "Bạn muốn làm gì hôm nay?" }).closest("section") as HTMLElement;
      expect(within(section).getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual(["/workflows/new", "/runs", "/kb-chat"]);
    } finally {
      delete approvals.capability;
    }
  });

  it("ngoài AppShell: PageHeader vẽ đúng một h1 'Giới thiệu chung' trong trang", () => {
    renderPage();
    const h1 = screen.getAllByRole("heading", { level: 1 });
    expect(h1.map((e) => e.textContent)).toEqual(["Giới thiệu chung"]);
  });
});
