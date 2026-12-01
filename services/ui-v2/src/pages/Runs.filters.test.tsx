/**
 * Ca làm — lọc do máy chủ (spec ui-ux-polish-wave-1 R-B4/B5/B6): tham số gửi đi theo tab/ô lọc, về trang 1,
 * trạng thái rỗng, ô quy trình lấy từ danh mục, bố cục thanh công cụ.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RunsPage } from "@/pages/Runs";
import { api } from "@/lib/api";
import { WAITING_RUN_STATUSES } from "@/lib/labels";
import type { RunBrief } from "@/lib/types";

const NOW = new Date().toISOString();
const RUN: RunBrief = {
  run_id: "r1", workflow_id: "wf_a", workflow_name: "Quy trình A", status: "succeeded", started_at: NOW,
  finished_at: null, initiator: "u", duration_ms: null, workflow_created_by: "u", created_at: NOW,
};
const resp = (total: number, items: RunBrief[] = [RUN]) => ({ items, page: 1, page_size: 20, total });
const lastArgs = (spy: { mock: { calls: unknown[][] } }) => spy.mock.calls.at(-1)![0] as NonNullable<Parameters<typeof api.listRuns>[0]>;

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><RunsPage /></MemoryRouter></QueryClientProvider>);
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, "currentUser").mockReturnValue(null);
  vi.spyOn(api, "listWorkflows").mockResolvedValue({ items: [], page: 1, page_size: 100, total: 0 });
});

describe("RunsPage — tham số gửi máy chủ", () => {
  it("mở trang: mine=true + since≈7 ngày trước (ISO có múi giờ) + page=1", async () => {
    const spy = vi.spyOn(api, "listRuns").mockResolvedValue(resp(1));
    renderPage();
    await screen.findAllByText("Quy trình A");
    const a = lastArgs(spy);
    expect(a.mine).toBe(true);
    expect(a.page).toBe(1);
    expect(a.status).toBeUndefined();
    expect(a.since).toMatch(/Z$/);
    const days = (Date.now() - new Date(a.since!).getTime()) / 86_400_000;
    expect(days).toBeGreaterThan(6.99);
    expect(days).toBeLessThan(7.01);
  });

  it("tab Lỗi ⇒ status=failed, page=1; Đang chờ ⇒ đủ WAITING_RUN_STATUSES; Cả nhóm ⇒ không mine/status", async () => {
    const spy = vi.spyOn(api, "listRuns").mockResolvedValue(resp(1));
    renderPage();
    await screen.findAllByText("Quy trình A");

    fireEvent.click(screen.getByRole("button", { name: "Lỗi" }));
    await waitFor(() => expect(lastArgs(spy).status).toEqual(["failed"]));
    expect(lastArgs(spy).page).toBe(1);

    fireEvent.click(screen.getByRole("button", { name: "Đang chờ" }));
    await waitFor(() => expect(lastArgs(spy).status).toEqual([...WAITING_RUN_STATUSES]));

    fireEvent.click(screen.getByRole("button", { name: "Cả nhóm" }));
    await waitFor(() => expect(lastArgs(spy).status).toBeUndefined());
    expect(lastArgs(spy).mine).toBeUndefined();
  });

  it("gõ ô tìm ⇒ sau debounce gửi q và page=1; khoảng 30 ngày đổi since", async () => {
    const spy = vi.spyOn(api, "listRuns").mockResolvedValue(resp(1));
    renderPage();
    await screen.findAllByText("Quy trình A");
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "abc" } });
    expect(spy.mock.calls.some((c) => (c[0] as { q?: string }).q)).toBe(false); // chưa hết debounce
    await waitFor(() => expect(lastArgs(spy).q).toBe("abc"));
    expect(lastArgs(spy).page).toBe(1);

    fireEvent.change(screen.getByLabelText("Khoảng thời gian"), { target: { value: "30d" } });
    await waitFor(() => {
      const days = (Date.now() - new Date(lastArgs(spy).since!).getTime()) / 86_400_000;
      expect(days).toBeGreaterThan(29.99);
    });
  });
});

describe("RunsPage — rỗng, ô quy trình, thanh công cụ", () => {
  it("items rỗng ⇒ 'Không có ca làm nào khớp', không phân trang", async () => {
    vi.spyOn(api, "listRuns").mockResolvedValue(resp(0, []));
    renderPage();
    await screen.findByText("Không có ca làm nào khớp");
    expect(screen.queryByRole("button", { name: "Sau" })).toBeNull();
  });

  it("dropdown quy trình có quy trình từ danh mục dù không có trong items", async () => {
    vi.spyOn(api, "listRuns").mockResolvedValue(resp(1));
    vi.spyOn(api, "listWorkflows").mockResolvedValue({
      items: [{ id: "wf_catalog_only", name: "Chỉ có trong danh mục" }], page: 1, page_size: 100, total: 1,
    } as never);
    renderPage();
    const select = (await screen.findByLabelText("Lọc theo quy trình")) as HTMLSelectElement;
    await waitFor(() => expect(Array.from(select.options).map((o) => o.textContent)).toContain("Chỉ có trong danh mục"));
    fireEvent.change(select, { target: { value: "wf_catalog_only" } });
    await waitFor(() => expect(select.value).toBe("wf_catalog_only"));
  });

  it("chọn quy trình ⇒ gửi workflow_id", async () => {
    const spy = vi.spyOn(api, "listRuns").mockResolvedValue(resp(1));
    renderPage();
    const select = (await screen.findByLabelText("Lọc theo quy trình")) as HTMLSelectElement;
    await waitFor(() => expect(select.options.length).toBeGreaterThan(1));
    fireEvent.change(select, { target: { value: "wf_a" } });
    await waitFor(() => expect(lastArgs(spy).workflow_id).toBe("wf_a"));
  });

  it("nút Xuất CSV nằm ở mép phải (ml-auto shrink-0), bộ lọc trong nhóm flex-wrap co được", async () => {
    vi.spyOn(api, "listRuns").mockResolvedValue(resp(1));
    renderPage();
    await screen.findAllByText("Quy trình A");
    const csv = screen.getByRole("button", { name: "Xuất CSV" });
    expect(csv.className).toContain("ml-auto");
    expect(csv.className).toContain("shrink-0");
    const group = screen.getByLabelText("Lọc theo quy trình").parentElement!;
    expect(group.className).toContain("flex-wrap");
    expect(group.className).toContain("min-w-0");
    expect(group.parentElement!.lastElementChild).toBe(csv);
  });
});
