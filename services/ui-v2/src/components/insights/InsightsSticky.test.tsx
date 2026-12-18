import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { InsightsPage } from "@/pages/Insights";
import { platformSummary } from "@/components/insights/platform/__fixtures__/summary";
import { insightsPlatformApi } from "@/lib/insightsPlatformApi";
import { insightsTicketsApi } from "@/lib/insightsTicketsApi";

vi.mock("@/lib/useCapability", () => ({
  useCapabilitySet: () => ({ can: () => true, resolved: true, loading: false }),
  useCapability: () => ({ allowed: true, resolved: true, loading: false }),
}));
vi.mock("@/lib/insightsTicketsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/insightsTicketsApi")>();
  return { ...actual, insightsTicketsApi: { departments: vi.fn(), summary: vi.fn(), items: vi.fn(), exportBlob: vi.fn() } };
});
vi.mock("@/lib/insightsPlatformApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/insightsPlatformApi")>();
  return { ...actual, insightsPlatformApi: { summary: vi.fn() } };
});

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/insights/:tab" element={<InsightsPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(insightsTicketsApi.departments).mockResolvedValue({
    can_pick: true, can_all: true, items: [{ id: "ams", name: "AMS", configured: true }],
  });
  vi.mocked(insightsPlatformApi.summary).mockResolvedValue(platformSummary());
});

describe("khối đầu dính của trang Insights (#3399)", () => {
  it("phòng + kỳ, dãy tab, dòng 'Kỳ này…' và bộ lọc pháp nhân cùng nằm trong một khối sticky; thân dashboard nằm ngoài", async () => {
    renderAt("/insights/overview?department=all");
    const body = await screen.findByTestId("platform-panel");
    const head = screen.getByTestId("insights-sticky-header");
    expect(head.className).toContain("sticky");
    expect(head.className).toContain("top-0");
    expect(head.className).toContain("bg-bg");
    expect(within(head).getByTestId("department-picker")).toBeTruthy();
    expect(within(head).getByRole("tablist")).toBeTruthy();
    expect(within(head).getByTestId("platform-header").textContent).toContain("Kỳ này:");
    expect(within(head).getByTestId("platform-tenant-filter")).toBeTruthy();
    expect(head.contains(body)).toBe(false);
    expect(insightsPlatformApi.summary).toHaveBeenCalledTimes(1);
  });

  it("phòng thường: khối đầu vẫn dính nhưng không có dòng kỳ / bộ lọc của dashboard nền tảng", async () => {
    vi.mocked(insightsTicketsApi.summary).mockResolvedValue({
      department: "ams", window: "7", as_of: "2026-12-18T02:40:00Z",
      period: { from: "2026-12-12", to: "2026-12-18" }, previous: { from: "2026-12-05", to: "2026-12-11" },
      status: null, projects: null, request_types: null, reminders: null,
      approvals: { auto: 0, human: 0, previous: { auto: 0, human: 0 } },
    });
    renderAt("/insights/overview?department=ams");
    await screen.findByTestId("overview-panel");
    const head = screen.getByTestId("insights-sticky-header");
    expect(head.className).toContain("sticky");
    expect(within(head).queryByTestId("platform-header")).toBeNull();
    expect(insightsPlatformApi.summary).not.toHaveBeenCalled();
  });
});
