/**
 * #1736 — đường dẫn không có không được âm thầm chuyển sang `/workflows`: hiện trang
 * "Không tìm thấy" kèm lối về Giới thiệu chung / Chạy quy trình. Bảng route là bảng THẬT của
 * `App.tsx`; vỏ `AppShell` và các trang đích được thay stub để chỉ kiểm hợp đồng route.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import App from "@/App";

vi.mock("@/lib/api", () => ({ api: { isAuthed: () => true } }));
vi.mock("@/components/AppShell", () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <>{children}</> }));
vi.mock("@/pages/Workflows", () => ({ WorkflowsPage: () => <p>stub-workflows</p> }));
vi.mock("@/pages/Overview", () => ({ OverviewPage: () => <p>stub-overview</p> }));
vi.mock("@/pages/Insights", async () => ({
  InsightsPage: () => <p>stub-insights</p>,
  isInsightsTab: (raw?: string) => ["value", "bottlenecks", "goals"].includes(raw ?? ""),
}));

function Probe() {
  const loc = useLocation();
  return <output data-testid="url">{loc.pathname}</output>;
}

function renderAt(path: string) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
      <Probe />
    </MemoryRouter>,
  );
}

describe("route không tồn tại (#1736)", () => {
  it.each(["/glossary", "/value", "/help", "/khong-ton-tai-xyz"])(
    "%s ⇒ trang Không tìm thấy, giữ nguyên URL, KHÔNG chuyển sang /workflows",
    (path) => {
      renderAt(path);
      expect(screen.getByRole("heading", { name: "Không tìm thấy trang" })).toBeTruthy();
      expect(screen.getByTestId("not-found").textContent).toContain(path);
      expect(screen.getByTestId("url").textContent).toBe(path);
      expect(screen.queryByText("stub-workflows")).toBeNull();
    },
  );

  it("/insights/khong-co ⇒ Không tìm thấy; tab có thật vẫn mở Insights", () => {
    renderAt("/insights/khong-co");
    expect(screen.getByTestId("not-found")).toBeTruthy();
    expect(screen.queryByText("stub-insights")).toBeNull();
  });

  it("/insights/goals và /insights ⇒ trang Insights", () => {
    renderAt("/insights/goals");
    expect(screen.getByText("stub-insights")).toBeTruthy();
  });

  it("hai lối đi: Về Giới thiệu chung / Mở Chạy quy trình", () => {
    renderAt("/glossary");
    fireEvent.click(screen.getByRole("button", { name: /^Mở / }));
    expect(screen.getByTestId("url").textContent).toBe("/workflows");
    expect(screen.getByText("stub-workflows")).toBeTruthy();
  });

  it("lối về Giới thiệu chung", () => {
    renderAt("/glossary");
    fireEvent.click(screen.getByRole("button", { name: /^Về / }));
    expect(screen.getByTestId("url").textContent).toBe("/overview");
  });
});
