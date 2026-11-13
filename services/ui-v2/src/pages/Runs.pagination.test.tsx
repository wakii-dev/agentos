/**
 * Ca làm — bộ lọc client trên từng trang KHÔNG được giấu phân trang (#1654).
 * Fixture theo issue: trang 1 = 20 ca failed, trang 2 = 1 ca awaiting_approval, total 21.
 * Đỏ khi gỡ bản sửa: khối phân trang quay lại điều kiện `!filterActive` ⇒ test đầu đỏ.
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
  vi.spyOn(api, "listRuns").mockImplementation(async (params) => (
    params?.page === 2
      ? { items: PAGE2, page: 2, page_size: 20, total: 21 }
      : { items: PAGE1, page: 1, page_size: 20, total: 21 }
  ));
});

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><RunsPage /></MemoryRouter></QueryClientProvider>);
}

describe("RunsPage — lọc Đang chờ + phân trang (#1654)", () => {
  it("lọc Đang chờ ở trang 1 (không có ca chờ) vẫn còn nút Sau; sang trang 2 thấy ca chờ", async () => {
    renderPage();
    await screen.findByText("Ca lỗi 0");
    fireEvent.click(screen.getByRole("button", { name: "Đang chờ" }));

    await screen.findByText("Không có ca làm nào khớp");
    const next = screen.getByRole("button", { name: "Sau" }) as HTMLButtonElement;
    expect(screen.getByText("Trang 1 / 2")).toBeTruthy();
    expect(screen.getByText(/Bộ lọc chỉ áp dụng cho trang đang xem/)).toBeTruthy();

    fireEvent.click(next);
    // Tên quy trình cũng nằm trong ô lọc ⇒ đối chiếu trong bảng (#1702).
    await waitFor(() => expect(within(screen.getByRole("table")).getByText("Ca chờ trang hai")).toBeTruthy());
    expect(screen.getByText("Trang 2 / 2")).toBeTruthy();
  });

  it("một trang duy nhất ⇒ không hiện phân trang", async () => {
    vi.spyOn(api, "listRuns").mockResolvedValue({ items: PAGE2, page: 1, page_size: 20, total: 1 });
    renderPage();
    await screen.findAllByText("Ca chờ trang hai");
    expect(screen.queryByRole("button", { name: "Sau" })).toBeNull();
  });
});
