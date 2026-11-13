/**
 * #1638 — nút Đăng xuất phải có ở MỌI kích thước màn hình.
 *
 * Trước đây cả footer tài khoản nằm trong `hidden … lg:block` ⇒ ở 390px
 * `display:none`, không còn control nào để kết thúc phiên. jsdom không chạy
 * Tailwind, nên test chốt bằng class: không tổ tiên nào của nút (tới aside)
 * được mang tiện ích `hidden` trần (ẩn ở mọi breakpoint dưới `lg`). Đỏ khi
 * khôi phục `hidden … lg:block`.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AppShell } from "@/components/AppShell";

const logout = vi.hoisted(() => vi.fn());

vi.mock("@/lib/useCapability", () => ({
  useCapabilitySet: () => ({ can: () => true, loading: false }),
}));

vi.mock("@/lib/api", () => ({
  api: { currentUser: () => ({ username: "finance.lead", name: "Lead" }), logout },
}));

function renderShell() {
  render(
    <MemoryRouter initialEntries={["/overview"]}>
      <Routes>
        <Route path="/login" element={<div>trang-dang-nhap</div>} />
        <Route path="*" element={<AppShell><div>noi-dung</div></AppShell>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("AppShell — Đăng xuất trên mobile (#1638)", () => {
  beforeEach(() => vi.clearAllMocks());

  it("nút Đăng xuất có tên truy cập và không bị ẩn ở viewport hẹp", () => {
    renderShell();
    const btn = screen.getByRole("button", { name: "Đăng xuất" });
    for (let el: HTMLElement | null = btn; el && el.tagName !== "ASIDE"; el = el.parentElement) {
      expect(el.classList.contains("hidden"), `<${el.tagName}> .${el.className}`).toBe(false);
    }
  });

  it("nút nằm sau thanh điều hướng (thứ tự Tab hợp lý) và bấm thì đăng xuất về /login", () => {
    renderShell();
    const nav = screen.getByRole("navigation", { name: "Điều hướng chính" });
    const btn = screen.getByRole("button", { name: "Đăng xuất" });
    expect(nav.compareDocumentPosition(btn) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    fireEvent.click(btn);
    expect(logout).toHaveBeenCalledTimes(1);
    expect(screen.getByText("trang-dang-nhap")).toBeTruthy();
  });
});
