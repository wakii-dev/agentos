/**
 * Ca làm — tab / khoảng thời gian / quy trình sống trên URL (spec portal-topbar-dashboard-overview R-6):
 * link từ tab Tổng quan mở đúng danh sách; vắng tham số ⇒ mặc định cũ; đổi tab/khoảng ⇒ URL đổi theo.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RunsPage } from "@/pages/Runs";
import { api } from "@/lib/api";
import { WAITING_RUN_STATUSES } from "@/lib/labels";
import type { RunBrief } from "@/lib/types";

const NOW = new Date().toISOString();
const RUN: RunBrief = {
  run_id: "r1", workflow_id: "wf_a", workflow_name: "Quy trình A", status: "failed", started_at: NOW,
  finished_at: null, initiator: "u", duration_ms: null, workflow_created_by: "u", created_at: NOW,
};
const resp = { items: [RUN], page: 1, page_size: 20, total: 1 };
const lastArgs = (spy: { mock: { calls: unknown[][] } }) => spy.mock.calls.at(-1)![0] as NonNullable<Parameters<typeof api.listRuns>[0]>;

function Where() {
  const loc = useLocation();
  return <output data-testid="where">{loc.pathname + loc.search}</output>;
}

function renderAt(url: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[url]}><RunsPage /><Where /></MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, "currentUser").mockReturnValue(null);
  vi.spyOn(api, "listWorkflows").mockResolvedValue({ items: [], page: 1, page_size: 100, total: 0 });
});

describe("RunsPage — URL là nguồn của bộ lọc", () => {
  it("?tab=errors&range=30d&workflow=wf_a ⇒ gửi status=failed, since≈30 ngày, workflow_id", async () => {
    const spy = vi.spyOn(api, "listRuns").mockResolvedValue(resp);
    renderAt("/runs?tab=errors&range=30d&workflow=wf_a");
    await screen.findAllByText("Quy trình A");
    const a = lastArgs(spy);
    expect(a.status).toEqual(["failed"]);
    expect(a.workflow_id).toBe("wf_a");
    expect(a.mine).toBeUndefined();
    const days = (Date.now() - new Date(a.since!).getTime()) / 86_400_000;
    expect(days).toBeGreaterThan(29.99);
    expect(days).toBeLessThan(30.01);
  });

  it("?range=90d ⇒ since≈90 ngày; ?tab=pending ⇒ đủ WAITING_RUN_STATUSES", async () => {
    const spy = vi.spyOn(api, "listRuns").mockResolvedValue(resp);
    renderAt("/runs?tab=pending&range=90d");
    await screen.findAllByText("Quy trình A");
    expect(lastArgs(spy).status).toEqual([...WAITING_RUN_STATUSES]);
    const days = (Date.now() - new Date(lastArgs(spy).since!).getTime()) / 86_400_000;
    expect(days).toBeGreaterThan(89.99);
    expect(days).toBeLessThan(90.01);
  });

  it("vắng hoặc sai tham số ⇒ mặc định cũ (Của tôi · 7 ngày · mọi quy trình)", async () => {
    const spy = vi.spyOn(api, "listRuns").mockResolvedValue(resp);
    renderAt("/runs?tab=nope&range=1y");
    await screen.findAllByText("Quy trình A");
    const a = lastArgs(spy);
    expect(a.mine).toBe(true);
    expect(a.workflow_id).toBeUndefined();
    const days = (Date.now() - new Date(a.since!).getTime()) / 86_400_000;
    expect(days).toBeGreaterThan(6.99);
    expect(days).toBeLessThan(7.01);
  });

  it("?tab=team&status=succeeded ⇒ chỉ ca thành công, có nhãn bỏ lọc; bấm bỏ ⇒ hết lọc", async () => {
    const spy = vi.spyOn(api, "listRuns").mockResolvedValue(resp);
    renderAt("/runs?tab=team&range=30d&status=succeeded");
    await screen.findAllByText("Quy trình A");
    expect(lastArgs(spy).status).toEqual(["succeeded"]);
    fireEvent.click(screen.getByTestId("runs-only-succeeded"));
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/runs?tab=team&range=30d"));
    await waitFor(() => expect(lastArgs(spy).status).toBeUndefined());
  });

  it("?status=succeeded ở tab Lỗi bị bỏ qua (tab Lỗi giữ status=failed)", async () => {
    const spy = vi.spyOn(api, "listRuns").mockResolvedValue(resp);
    renderAt("/runs?tab=errors&status=succeeded");
    await screen.findAllByText("Quy trình A");
    expect(lastArgs(spy).status).toEqual(["failed"]);
    expect(screen.queryByTestId("runs-only-succeeded")).toBeNull();
  });

  it("đổi tab / khoảng ghi lên URL; về mặc định thì bỏ khỏi URL", async () => {
    vi.spyOn(api, "listRuns").mockResolvedValue(resp);
    renderAt("/runs");
    await screen.findAllByText("Quy trình A");
    expect(screen.getByTestId("where").textContent).toBe("/runs");
    fireEvent.click(screen.getByRole("button", { name: "Lỗi" }));
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/runs?tab=errors"));
    fireEvent.change(screen.getByLabelText("Khoảng thời gian"), { target: { value: "90d" } });
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/runs?tab=errors&range=90d"));
    fireEvent.change(screen.getByLabelText("Khoảng thời gian"), { target: { value: "7d" } });
    fireEvent.click(screen.getByRole("button", { name: "Của tôi" }));
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/runs"));
  });
});
