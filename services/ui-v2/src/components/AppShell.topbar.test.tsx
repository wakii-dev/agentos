/**
 * Thanh trên cùng + menu avatar (spec portal-shell-layout R-3): sticky, chiều cao từ biến, thứ tự
 * nút thu gọn → chuông → avatar, hộp thoại không-modal (Esc/mousedown ngoài/Tab trap), đăng xuất.
 */
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AppShell } from "@/components/AppShell";
import { PageFrame } from "@/components/PageFrame";
import { PageHeader } from "@/components/ui";
import { usePageTitle } from "@/components/shell/ShellPageContext";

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

function renderShell(page: ReactNode = <div>noi-dung</div>) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/overview"]}>
        <Routes>
          <Route path="/login" element={<div>trang-dang-nhap</div>} />
          <Route path="*" element={<AppShell>{page}</AppShell>} />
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
    const bar = screen.getByTestId("shell-topbar");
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

function Titled() {
  usePageTitle({ title: "Giới thiệu chung" });
  return <div>noi-dung</div>;
}

describe("AppShell — tiêu đề trang trên thanh trên (spec portal-topbar-dashboard-overview R-2)", () => {
  it("PageHeader từ lg: h1 + ⓘ nằm trên thanh trên, thứ tự nút thu gọn → tiêu đề → ⓘ → chuông → avatar; không h1 trong trang; actions ở lại trang", async () => {
    renderShell(<PageHeader title="Phiếu duyệt" desc="Mô tả trang." actions={<button type="button">Tạo mới</button>} />);
    const bar = screen.getByTestId("shell-topbar");
    const h1s = screen.getAllByRole("heading", { level: 1 });
    expect(h1s).toHaveLength(1);
    const h1 = h1s[0];
    expect(bar.contains(h1)).toBe(true);
    expect(h1.textContent).toBe("Phiếu duyệt");
    expect(h1.getAttribute("title")).toBe("Phiếu duyệt");
    expect(h1.className).toContain("truncate");
    const info = screen.getByRole("button", { name: "Giới thiệu trang: Phiếu duyệt" });
    const [toggle] = [screen.getByRole("button", { name: "Thu gọn thanh bên" })];
    const [bell] = await screen.findAllByRole("button", { name: "Thông báo, 4 chưa đọc" });
    const order = [toggle, h1, info, bell, avatar()];
    for (let i = 0; i < order.length - 1; i++) expect(order[i].compareDocumentPosition(order[i + 1]) & FOLLOWING).toBeTruthy();
    expect(bar.contains(info)).toBe(true);
    expect(bar.contains(screen.getByRole("button", { name: "Tạo mới" }))).toBe(false);
  });

  it("descInline giữ dòng dữ liệu trong trang, không có ⓘ; titleIsUserContent gắn data-i18n trên h1 thanh trên", () => {
    renderShell(<PageHeader title="Quy trình A" desc="Bắt đầu lúc 10:00" descInline titleIsUserContent />);
    const h1 = screen.getByRole("heading", { level: 1 });
    expect(h1.getAttribute("data-i18n")).toBe("user-content");
    expect(screen.getByTestId("shell-topbar").contains(screen.getByText("Bắt đầu lúc 10:00"))).toBe(false);
    expect(screen.queryByRole("button", { name: /Giới thiệu trang/ })).toBeNull();
  });

  it("trang tự khai tiêu đề (usePageTitle) ⇒ h1 trên thanh trên", () => {
    renderShell(<Titled />);
    expect(screen.getByTestId("shell-topbar").contains(screen.getByRole("heading", { level: 1, name: "Giới thiệu chung" }))).toBe(true);
  });

  it("dưới lg: tiêu đề + ⓘ ở trong trang như cũ", () => {
    vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener: () => undefined, removeEventListener: () => undefined }));
    renderShell(<PageHeader title="Phiếu duyệt" desc="Mô tả trang." />);
    expect(screen.queryByTestId("shell-topbar")).toBeNull();
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Giới thiệu trang: Phiếu duyệt" })).toBeTruthy();
  });
});

describe("AppShell — một thanh cuộn (spec portal-topbar-dashboard-overview R-1)", () => {
  const main = () => screen.getByRole("main");
  it("trang bọc PageFrame ⇒ <main> không cuộn và không lề dưới từ lg; thân khung nhận khoảng chừa nút Báo lỗi", () => {
    renderShell(<PageFrame head={<div>dau</div>}><p>ds</p></PageFrame>);
    expect(main().className).toContain("lg:overflow-hidden");
    expect(main().className).toContain("lg:pb-0");
    expect(screen.getByTestId("page-frame-body").className).toContain("lg:pb-24");
  });

  it("trang không bọc khung ⇒ <main> giữ cuộn + pb-24 như cũ", () => {
    renderShell();
    expect(main().className).toContain("overflow-y-auto");
    expect(main().className).toContain("pb-24");
    expect(main().className).not.toContain("lg:overflow-hidden");
    expect(main().className).not.toContain("lg:pb-0");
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
