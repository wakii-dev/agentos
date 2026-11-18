/**
 * Chuông thông báo nằm trong shell (spec portal-notifications T-2): một chuông duy nhất ở thanh mảnh
 * trên <main> (jsdom không có matchMedia ⇒ bố cục desktop), không thêm mục nav nào.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AppShell } from "@/components/AppShell";
import { NAV_ITEMS } from "@/lib/nav";

vi.mock("@/lib/useCapability", () => ({
  useCapabilitySet: () => ({ can: () => true, loading: false, resolved: true }),
}));
vi.mock("@/lib/api", () => ({
  api: { currentUser: () => ({ username: "finance.lead", name: "Lead" }), logout: vi.fn() },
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

describe("AppShell — chuông thông báo", () => {
  it("đúng MỘT chuông, đặt trước <main>, không đổi số mục nav", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/overview"]}>
          <AppShell><div>noi-dung</div></AppShell>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const bells = await screen.findAllByRole("button", { name: "Thông báo, 4 chưa đọc" });
    expect(bells).toHaveLength(1);
    const main = screen.getByRole("main");
    expect(main.contains(bells[0])).toBe(false);
    expect(bells[0].compareDocumentPosition(main) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    const nav = screen.getByRole("navigation", { name: "Điều hướng chính" });
    expect(nav.querySelectorAll("a").length).toBeLessThanOrEqual(NAV_ITEMS.length);
  });
});
