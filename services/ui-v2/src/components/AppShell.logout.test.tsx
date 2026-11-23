/**
 * #1638 — nút Đăng xuất phải có ở MỌI kích thước màn hình.
 *
 * Mobile (< lg): nút nằm ở chân `<aside>` sau `<nav>`; trước đây cả footer nằm trong `hidden … lg:block`
 * ⇒ ở 390px `display:none`, không còn control nào để kết thúc phiên. jsdom không chạy Tailwind nên test
 * chốt bằng class: không tổ tiên nào của nút (tới aside) mang tiện ích `hidden` trần. Đỏ khi khôi phục
 * `hidden … lg:block`.
 *
 * Desktop (spec portal-shell-layout R-3d): chân sidebar không còn nút; Đăng xuất nằm trong menu avatar
 * của thanh trên cùng. jsdom không có `matchMedia` ⇒ coi là desktop; mobile giả `matchMedia` → false.
 */
import { afterEach, describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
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

function stubMobile() {
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener: () => undefined, removeEventListener: () => undefined }));
}

describe("AppShell — Đăng xuất trên mobile (#1638)", () => {
  beforeEach(() => { vi.clearAllMocks(); stubMobile(); });
  afterEach(() => vi.unstubAllGlobals());

  it("nút Đăng xuất có tên truy cập, nằm trong aside và không bị ẩn ở viewport hẹp", () => {
    renderShell();
    const btn = screen.getByRole("button", { name: "Đăng xuất" });
    let el: HTMLElement | null = btn;
    for (; el && el.tagName !== "ASIDE"; el = el.parentElement) {
      expect(el.classList.contains("hidden"), `<${el.tagName}> .${el.className}`).toBe(false);
    }
    expect(el?.tagName).toBe("ASIDE");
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

describe("AppShell — Đăng xuất trên desktop (menu avatar)", () => {
  beforeEach(() => vi.clearAllMocks());

  it("chân aside không còn nút Đăng xuất; nút nằm trong menu avatar và đăng xuất về /login", () => {
    renderShell();
    expect(screen.queryByRole("button", { name: "Đăng xuất" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Menu tài khoản" }));
    const dialog = screen.getByRole("dialog", { name: "Menu tài khoản" });
    const btn = within(dialog).getByRole("button", { name: "Đăng xuất" });
    expect(document.getElementById("app-sidebar")?.contains(btn)).toBe(false);
    fireEvent.click(btn);
    expect(logout).toHaveBeenCalledTimes(1);
    expect(screen.getByText("trang-dang-nhap")).toBeTruthy();
  });
});
