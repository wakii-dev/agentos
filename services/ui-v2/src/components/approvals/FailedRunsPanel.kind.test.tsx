/**
 * Tab "Cần xử lý": loại dòng đọc từ `?kind=needs_review|system` (spec portal-topbar-dashboard-overview R-6) —
 * URL là nguồn, "Tất cả" bỏ lọc, giá trị lạ bị bỏ.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { FailedRunsPanel } from "@/components/approvals/FailedRunsPanel";
import { failedRunsApi, type FailedRunItem } from "@/lib/failedRunsApi";

vi.mock("@/lib/failedRunsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/failedRunsApi")>();
  return { ...actual, failedRunsApi: { list: vi.fn(), detail: vi.fn(), rerun: vi.fn(), resolve: vi.fn() } };
});

const BASE: FailedRunItem = {
  id: 1, item_key: "TADS-1", ticket_url: null, workflow_id: "wf", workflow_name: "Quy trình",
  run_id: "run_1", summary_code: "schema", summary_step: "s1", summary_tool: "x.y",
  hint_code: null, hint_system: null, hint_person: null, can_act: false,
  created_at: "2026-11-20T09:12:00Z", kind: "system", rerun_count: 0, last_rerun_at: null, last_rerun_by: null,
};
const SYSTEM = { ...BASE, id: 1, item_key: "SYS-1" };
const REVIEW = { ...BASE, id: 2, item_key: "REV-2", kind: "needs_review" as const, summary_code: "read_unconfirmed" };

function Where() {
  const loc = useLocation();
  return <output data-testid="where">{loc.pathname + loc.search}</output>;
}

function renderAt(url: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[url]}><FailedRunsPanel /><Where /></MemoryRouter>
    </QueryClientProvider>,
  );
}

const keys = () => screen.getAllByTestId("failed-run-row").map((row) => row.textContent ?? "");

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(failedRunsApi.list).mockResolvedValue([SYSTEM, REVIEW]);
});

describe("FailedRunsPanel — ?kind= trên URL", () => {
  it("?kind=needs_review chỉ hiện dòng AI chưa chắc", async () => {
    renderAt("/approvals?tab=failed&kind=needs_review");
    await screen.findAllByTestId("failed-run-row");
    expect(keys()).toHaveLength(1);
    expect(keys()[0]).toContain("REV-2");
    expect(screen.getByTestId("failed-kind-needs_review").getAttribute("aria-pressed")).toBe("true");
  });

  it("?kind=system chỉ hiện dòng lỗi hệ thống", async () => {
    renderAt("/approvals?tab=failed&kind=system");
    await screen.findAllByTestId("failed-run-row");
    expect(keys()).toHaveLength(1);
    expect(keys()[0]).toContain("SYS-1");
  });

  it("bấm 'Tất cả' bỏ lọc và bỏ kind khỏi URL, giữ tham số khác", async () => {
    renderAt("/approvals?tab=failed&kind=system");
    await screen.findAllByTestId("failed-run-row");
    fireEvent.click(screen.getByTestId("failed-kind-all"));
    await waitFor(() => expect(keys()).toHaveLength(2));
    expect(screen.getByTestId("where").textContent).toBe("/approvals?tab=failed");
  });

  it("chọn một loại ghi kind lên URL; giá trị lạ trên URL = Tất cả", async () => {
    renderAt("/approvals?tab=failed&kind=zzz");
    await screen.findAllByTestId("failed-run-row");
    expect(keys()).toHaveLength(2);
    fireEvent.click(screen.getByTestId("failed-kind-needs_review"));
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/approvals?tab=failed&kind=needs_review"));
    expect(keys()).toHaveLength(1);
  });
});
