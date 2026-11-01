/** #1692 — bảng "Tách theo › Theo quy trình" hiện TÊN quy trình, id chỉ là chú thích phụ; không tra được thì id nhỏ. */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { ValuePanel } from "@/components/insights/ValuePanel";
import { insightsApi } from "@/lib/insightsApi";
import { api } from "@/lib/api";

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, api: { ...actual.api, listWorkflows: vi.fn() } };
});
vi.mock("@/lib/useCapability", () => ({
  useCapability: () => ({ allowed: true, resolved: true }),
  useCapabilitySet: () => ({ can: () => true, loading: false, resolved: true }),
}));
vi.mock("@/lib/insightsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/insightsApi")>();
  return {
    ...actual,
    insightsApi: {
      valueSummary: vi.fn(), valueTrend: vi.fn(), valueBreakdown: vi.fn(), valueDefinitions: vi.fn(), putAssumptions: vi.fn(),
    },
  };
});

const row = (group: string) => ({ group, automation_rate: 0.5, escalation_rate: 0.1, cycle_time_p50_seconds: 60, net_value_usd: 10, cost_usd: 1 });

function renderPanel() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter><ValuePanel from="2026-09-17T00:00:00Z" to="2026-10-17T00:00:00Z" /></MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.mocked(insightsApi.valueSummary).mockRejectedValue(new Error("x"));
  vi.mocked(insightsApi.valueTrend).mockRejectedValue(new Error("x"));
  vi.mocked(insightsApi.valueDefinitions).mockResolvedValue({ definitions: [] } as never);
  vi.mocked(insightsApi.valueBreakdown).mockResolvedValue({
    tenant_id: "ho", group_by: "workflow_id",
    groups: [row("wf_093dc535ee72"), row("wf_unknown_999")],
  } as never);
});

describe("ValuePanel — cột Quy trình hiện tên (#1692)", () => {
  it("tra được ⇒ tên + id nhỏ phụ; không tra được ⇒ id thu nhỏ (không nổ)", async () => {
    vi.mocked(api.listWorkflows).mockResolvedValue({
      items: [{ id: "wf_093dc535ee72", name: "Lấy tỷ giá qua API" }], page: 1, page_size: 100, total: 1,
    } as never);
    renderPanel();
    const name = await screen.findByText("Lấy tỷ giá qua API");
    const cell = name.closest("td")!;
    expect(within(cell).getByText("wf_093dc535ee72")).toBeTruthy(); // id là chú thích phụ
    const fallback = screen.getByText("wf_unknown_999");
    expect(fallback.closest("td")!.textContent).toBe("wf_unknown_999");
    expect(fallback.className).toContain("font-mono");
  });

  it("lỗi tải danh sách quy trình ⇒ bảng vẫn hiện, mọi hàng dùng id (không sập)", async () => {
    vi.mocked(api.listWorkflows).mockRejectedValue(new Error("boom"));
    renderPanel();
    expect(await screen.findByText("wf_093dc535ee72")).toBeTruthy();
    expect(screen.getByText("wf_unknown_999")).toBeTruthy();
  });

  it("danh sách phân trang: gom đủ các trang để tra tên", async () => {
    vi.mocked(api.listWorkflows).mockImplementation((async (p: { page?: number }) =>
      p.page === 2
        ? { items: [{ id: "wf_unknown_999", name: "Quy trình ở trang 2" }], page: 2, page_size: 100, total: 2 }
        : { items: [{ id: "wf_093dc535ee72", name: "Quy trình ở trang 1" }], page: 1, page_size: 100, total: 2 }) as never);
    renderPanel();
    expect(await screen.findByText("Quy trình ở trang 2")).toBeTruthy();
    expect(screen.getByText("Quy trình ở trang 1")).toBeTruthy();
  });
});
