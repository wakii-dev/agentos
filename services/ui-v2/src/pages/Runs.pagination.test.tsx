/**
 * Ca làm — phân trang theo `total` SAU lọc do máy chủ trả (spec ui-ux-polish-wave-1 R-B4; thay cho #1654
 * khi bộ lọc còn chạy phía client trên từng trang và ghi chú "chỉ áp dụng cho trang đang xem").
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RunsPage } from "@/pages/Runs";
import { api } from "@/lib/api";
import type { RunBrief } from "@/lib/types";

const NOW = new Date().toISOString();
const run = (run_id: string, status: string, workflow_name: string): RunBrief => ({
  run_id, workflow_id: "wf_x", workflow_name, status, started_at: NOW, finished_at: null,
  initiator: "finance.lead", duration_ms: null, workflow_created_by: "finance.lead", created_at: NOW,
});
const PAGE1 = Array.from({ length: 20 }, (_, i) => run(`run_f${i}`, "failed", `Ca lỗi ${i}`));
const PAGE2 = [run("run_wait", "awaiting_approval", "Ca chờ trang hai")];

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, "currentUser").mockReturnValue(null);
  vi.spyOn(api, "listWorkflows").mockResolvedValue({ items: [], page: 1, page_size: 100, total: 0 });
});

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><RunsPage /></MemoryRouter></QueryClientProvider>);
}

describe("RunsPage — phân trang theo total sau lọc", () => {
  it("total=45 ⇒ 'Trang 1 / 3'; bấm Sau gọi page=2", async () => {
    const spy = vi.spyOn(api, "listRuns").mockImplementation(async (p) => (
      p?.page === 2
        ? { items: PAGE2, page: 2, page_size: 20, total: 45 }
        : { items: PAGE1, page: 1, page_size: 20, total: 45 }
    ));
    renderPage();
    await screen.findByText("Ca lỗi 0");
    expect(screen.getByText("Trang 1 / 3")).toBeTruthy();
    expect(screen.queryByText(/Bộ lọc chỉ áp dụng cho trang đang xem/)).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Sau" }));
    await waitFor(() => expect(within(screen.getByRole("table")).getByText("Ca chờ trang hai")).toBeTruthy());
    expect(screen.getByText("Trang 2 / 3")).toBeTruthy();
    expect(spy.mock.calls.at(-1)![0]!.page).toBe(2);
  });

  it("total=1 ⇒ không hiện phân trang", async () => {
    vi.spyOn(api, "listRuns").mockResolvedValue({ items: PAGE2, page: 1, page_size: 20, total: 1 });
    renderPage();
    await screen.findAllByText("Ca chờ trang hai");
    expect(screen.queryByRole("button", { name: "Sau" })).toBeNull();
    expect(screen.queryByText(/Trang \d+ \/ \d+/)).toBeNull();
  });

  it("đang ở trang 2 rồi đổi tab ⇒ về page=1", async () => {
    const spy = vi.spyOn(api, "listRuns").mockResolvedValue({ items: PAGE1, page: 1, page_size: 20, total: 45 });
    renderPage();
    await screen.findByText("Ca lỗi 0");
    fireEvent.click(screen.getByRole("button", { name: "Sau" }));
    await waitFor(() => expect(spy.mock.calls.at(-1)![0]!.page).toBe(2));
    fireEvent.click(screen.getByRole("button", { name: "Lỗi" }));
    await waitFor(() => expect(spy.mock.calls.at(-1)![0]!.status).toEqual(["failed"]));
    expect(spy.mock.calls.at(-1)![0]!.page).toBe(1);
  });
});
