/**
 * Sidebar thu gọn (spec portal-shell-layout R-2): nút thu/mở, độ rộng, tên truy cập còn nguyên khi chỉ
 * còn icon, tooltip tự dựng, nhớ trạng thái, và mobile (< lg) bỏ qua tất cả. jsdom không chạy Tailwind
 * nên chốt bằng class/DOM. jsdom không có `matchMedia` ⇒ desktop; mobile giả `matchMedia` → false.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { AppShell } from "@/components/AppShell";
import { NAV_ITEMS } from "@/lib/nav";
import { SIDEBAR_COLLAPSED_KEY } from "@/lib/shellLayout";

vi.mock("@/lib/useCapability", () => ({
  useCapabilitySet: () => ({ can: () => true, loading: false }),
}));
vi.mock("@/lib/api", () => ({
  api: { currentUser: () => ({ username: "finance.lead", name: "Lead" }), logout: vi.fn() },
}));

let data: Map<string, string>;
function installStore(initial: Record<string, string> = {}) {
  data = new Map(Object.entries(initial));
  vi.stubGlobal("localStorage", {
    getItem: (k: string) => (data.has(k) ? data.get(k)! : null),
    setItem: (k: string, v: string) => { data.set(k, v); },
    removeItem: (k: string) => { data.delete(k); },
  });
}
function stubMobile() {
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener: () => undefined, removeEventListener: () => undefined }));
}
function renderShell() {
  render(
    <MemoryRouter initialEntries={["/overview"]}>
      <AppShell><div>noi-dung</div></AppShell>
    </MemoryRouter>,
  );
}
const aside = () => document.getElementById("app-sidebar") as HTMLElement;
const labels = () => NAV_ITEMS.map((i) => i.label);

beforeEach(() => installStore());
afterEach(() => vi.unstubAllGlobals());

describe("AppShell — sidebar thu gọn (desktop)", () => {
  it("nút Thu gọn: aria-expanded/aria-controls; bấm ⇒ aside lg:w-16, nút đổi tên, trạng thái được lưu", () => {
    renderShell();
    const btn = screen.getByRole("button", { name: "Thu gọn thanh bên" });
    expect(btn.getAttribute("aria-expanded")).toBe("true");
    expect(btn.getAttribute("aria-controls")).toBe("app-sidebar");
    expect(aside().classList.contains("lg:w-64")).toBe(true);
    expect(aside().classList.contains("lg:w-16")).toBe(false);
    fireEvent.click(btn);
    const open = screen.getByRole("button", { name: "Mở rộng thanh bên" });
    expect(open.getAttribute("aria-expanded")).toBe("false");
    expect(aside().classList.contains("lg:w-16")).toBe(true);
    expect(aside().classList.contains("lg:w-64")).toBe(false);
    expect(aside().className).toContain("transition-[width]");
    expect(aside().className).toContain("motion-reduce:transition-none");
    expect(data.get(SIDEBAR_COLLAPSED_KEY)).toBe("1");
    fireEvent.click(open);
    expect(aside().classList.contains("lg:w-64")).toBe(true);
    expect(data.get(SIDEBAR_COLLAPSED_KEY)).toBe("0");
  });

  it("khôi phục từ kho: kho = 1 ⇒ dựng lên đã thu gọn", () => {
    installStore({ [SIDEBAR_COLLAPSED_KEY]: "1" });
    renderShell();
    expect(aside().classList.contains("lg:w-16")).toBe(true);
    expect(screen.getByRole("button", { name: "Mở rộng thanh bên" })).toBeTruthy();
  });

  it("thu gọn: mọi mục vẫn là liên kết có tên (sr-only), mục đang mở vẫn aria-current, logo chỉ còn monogram", () => {
    installStore({ [SIDEBAR_COLLAPSED_KEY]: "1" });
    renderShell();
    for (const name of labels()) {
      const link = screen.getByRole("link", { name });
      expect(link.querySelector("span.sr-only")?.textContent).toBe(name);
    }
    const current = screen.getAllByRole("link").filter((el) => el.getAttribute("aria-current") === "page");
    expect(current).toHaveLength(1);
    expect(aside().textContent).not.toContain("AgentOS");
  });

  it("mở rộng: chữ nhãn hiện thật (không sr-only) và logo có chữ AgentOS", () => {
    renderShell();
    const link = screen.getByRole("link", { name: labels()[0] });
    expect(link.querySelector("span.sr-only")).toBeNull();
    expect(aside().textContent).toContain("AgentOS");
  });

  it("tooltip: hover/focus hiện đúng tên mục; mouseleave/blur/Esc ẩn; aria-hidden; không có khi mở rộng", () => {
    installStore({ [SIDEBAR_COLLAPSED_KEY]: "1" });
    renderShell();
    const name = labels()[1];
    const link = screen.getByRole("link", { name });
    expect(screen.queryByTestId("sidebar-tooltip")).toBeNull();
    fireEvent.mouseEnter(link);
    const tip = screen.getByTestId("sidebar-tooltip");
    expect(tip.textContent).toBe(name);
    expect(tip.getAttribute("aria-hidden")).toBe("true");
    expect(tip.className).toContain("fixed");
    expect(screen.getByRole("navigation", { name: "Điều hướng chính" }).contains(tip)).toBe(false);
    fireEvent.mouseLeave(link);
    expect(screen.queryByTestId("sidebar-tooltip")).toBeNull();
    fireEvent.focus(link);
    expect(screen.getByTestId("sidebar-tooltip").textContent).toBe(name);
    fireEvent.blur(link);
    expect(screen.queryByTestId("sidebar-tooltip")).toBeNull();
    fireEvent.focus(link);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByTestId("sidebar-tooltip")).toBeNull();
    fireEvent.mouseEnter(link);
    act(() => { fireEvent.scroll(screen.getByRole("navigation", { name: "Điều hướng chính" })); });
    expect(screen.queryByTestId("sidebar-tooltip")).toBeNull();
  });

  it("mở rộng: rê chuột không hiện tooltip", () => {
    renderShell();
    fireEvent.mouseEnter(screen.getByRole("link", { name: labels()[1] }));
    expect(screen.queryByTestId("sidebar-tooltip")).toBeNull();
  });
});

describe("AppShell — sidebar dưới lg (mobile)", () => {
  beforeEach(() => stubMobile());

  it("không có nút thu gọn; kho = 1 bị bỏ qua; nhãn nav vẫn hiện chữ", () => {
    installStore({ [SIDEBAR_COLLAPSED_KEY]: "1" });
    renderShell();
    expect(screen.queryByRole("button", { name: /thanh bên/ })).toBeNull();
    expect(aside().classList.contains("lg:w-16")).toBe(false);
    expect(aside().classList.contains("lg:w-64")).toBe(true);
    const link = screen.getByRole("link", { name: labels()[0] });
    expect(link.querySelector("span.sr-only")).toBeNull();
    expect(link.textContent).toBe(labels()[0]);
  });
});
