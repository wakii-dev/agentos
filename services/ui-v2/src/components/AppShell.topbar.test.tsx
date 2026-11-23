/**
 * Thanh trên cùng + menu avatar (spec portal-shell-layout R-3): sticky, chiều cao từ biến, thứ tự
 * nút thu gọn → chuông → avatar, hộp thoại không-modal (Esc/mousedown ngoài/Tab trap), đăng xuất.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AppShell } from "@/components/AppShell";

const h = vi.hoisted(() => ({
  logout: vi.fn(),
  user: { username: "finance.lead", name: "Lead" } as { username: string; name?: string },
}));

vi.mock("@/lib/useCapability", () => ({
  useCapabilitySet: () => ({ can: () => true, loading: false, resolved: true }),
}));
vi.mock("@/lib/api", () => ({
  api: { currentUser: () => h.user, logout: h.logout },
}));
vi.mock("@/lib/notificationsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/notificationsApi")>();
  return {
    ...actual,
    notificationsApi: {
      list: vi.fn().mockResolvedValue({ items: [], unread: 4, cursor: "c", in_app: true }),
      markRead: vi.fn(),
      markAllRead: vi.fn(),
    },
  };
});
vi.mock("@/components/feedback/FeedbackButton", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/components/feedback/FeedbackButton")>();
  return { ...actual, FeedbackButton: () => null };
});

function renderShell() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/overview"]}>
        <Routes>
          <Route path="/login" element={<div>trang-dang-nhap</div>} />
          <Route path="*" element={<AppShell><div>noi-dung</div></AppShell>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
const avatar = () => screen.getByRole("button", { name: "Menu tài khoản" });
const FOLLOWING = Node.DOCUMENT_POSITION_FOLLOWING;

beforeEach(() => {
  vi.clearAllMocks();
  h.user = { username: "finance.lead", name: "Lead" };
  vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => undefined, removeItem: () => undefined });
});
afterEach(() => vi.unstubAllGlobals());

describe("AppShell — thanh trên cùng", () => {
  it("sticky, cao theo --shell-topbar-h; thứ tự DOM: nút thu gọn → chuông → avatar; đúng một chuông", async () => {
    renderShell();
    const toggle = screen.getByRole("button", { name: "Thu gọn thanh bên" });
    const bells = await screen.findAllByRole("button", { name: "Thông báo, 4 chưa đọc" });
    expect(bells).toHaveLength(1);
    const bar = toggle.parentElement as HTMLElement;
    expect(bar.classList.contains("sticky")).toBe(true);
    expect(bar.classList.contains("h-[var(--shell-topbar-h)]")).toBe(true);
    expect(bar.contains(bells[0]) && bar.contains(avatar())).toBe(true);
    expect(toggle.compareDocumentPosition(bells[0]) & FOLLOWING).toBeTruthy();
    expect(bells[0].compareDocumentPosition(avatar()) & FOLLOWING).toBeTruthy();
    expect(avatar().textContent).toBe("L");
  });

  it("chữ trên avatar: ký tự đầu theo điểm mã, viết hoa (không cắt đôi cặp thay thế)", () => {
    h.user = { username: "x", name: "😀 bạn" };
    renderShell();
    expect(avatar().textContent).toBe("😀");
    expect(screen.queryByText("\ud83d")).toBeNull();
  });

  it("chữ trên avatar viết hoa chữ thường", () => {
    h.user = { username: "finance.lead" };
    renderShell();
    expect(avatar().textContent).toBe("F");
  });

  it("dưới lg: không có thanh trên cùng (không nút thu gọn, không avatar)", () => {
    vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener: () => undefined, removeEventListener: () => undefined }));
    renderShell();
    expect(screen.queryByRole("button", { name: /thanh bên/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Menu tài khoản" })).toBeNull();
  });
});

describe("AppShell — menu avatar", () => {
  it("bấm avatar ⇒ hộp thoại có tên, 'Phiên làm việc an toàn', 'Đăng xuất'; aria-haspopup/expanded đúng", () => {
    renderShell();
    expect(avatar().getAttribute("aria-haspopup")).toBe("dialog");
    expect(avatar().getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByRole("dialog", { name: "Menu tài khoản" })).toBeNull();
    fireEvent.click(avatar());
    expect(avatar().getAttribute("aria-expanded")).toBe("true");
    const dialog = screen.getByRole("dialog", { name: "Menu tài khoản" });
    expect(within(dialog).getByText("Lead").getAttribute("data-i18n")).toBe("user-content");
    expect(within(dialog).getByText("Phiên làm việc an toàn")).toBeTruthy();
    expect(within(dialog).getByRole("button", { name: "Đăng xuất" })).toBeTruthy();
    expect(document.activeElement).toBe(within(dialog).getByRole("button", { name: "Đăng xuất" }));
  });

  it("không có hồ sơ ⇒ tên 'Người dùng' và không gắn data-i18n user-content", () => {
    h.user = { username: "" };
    renderShell();
    fireEvent.click(avatar());
    const name = within(screen.getByRole("dialog")).getByText("Người dùng");
    expect(name.getAttribute("data-i18n")).toBeNull();
  });

  it("Esc đóng và trả focus về avatar", () => {
    renderShell();
    fireEvent.click(avatar());
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(avatar());
    expect(avatar().getAttribute("aria-expanded")).toBe("false");
  });

  it("mousedown ngoài đóng; mousedown bên trong không đóng", () => {
    renderShell();
    fireEvent.click(avatar());
    fireEvent.mouseDown(screen.getByText("Phiên làm việc an toàn"));
    expect(screen.getByRole("dialog")).toBeTruthy();
    fireEvent.mouseDown(document.body);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("Tab ở phần tử cuối quay về đầu (bẫy focus); Shift+Tab ở đầu quay về cuối", () => {
    renderShell();
    fireEvent.click(avatar());
    const dialog = screen.getByRole("dialog");
    const btn = within(dialog).getByRole("button", { name: "Đăng xuất" });
    btn.focus();
    expect(fireEvent.keyDown(btn, { key: "Tab" })).toBe(false);
    expect(fireEvent.keyDown(btn, { key: "Tab", shiftKey: true })).toBe(false);
    expect(document.activeElement).toBe(btn);
  });

  it("bấm Đăng xuất gọi api.logout đúng một lần và đưa về /login", () => {
    renderShell();
    fireEvent.click(avatar());
    fireEvent.click(screen.getByRole("button", { name: "Đăng xuất" }));
    expect(h.logout).toHaveBeenCalledTimes(1);
    expect(screen.getByText("trang-dang-nhap")).toBeTruthy();
  });
});
