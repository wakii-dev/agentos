/**
 * TD-0530: trạng thái rỗng trỏ sang tab theo NHÃN NAV hiện hành ("Dạy việc").
 * #1642: danh sách đi theo {page,total} của API — không cắt cứng ở trang đầu.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { WorkflowsPage } from "@/pages/Workflows";
import { api } from "@/lib/api";
import type { WorkflowListItem } from "@/lib/types";

vi.mock("@/lib/api", () => ({ api: { listWorkflows: vi.fn() } }));
vi.mock("@/lib/departmentsApi", () => ({ departmentsApi: { list: vi.fn().mockResolvedValue([]) } }));

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter><WorkflowsPage /></MemoryRouter>
    </QueryClientProvider>,
  );
}

function wf(from: number, count: number): WorkflowListItem[] {
  return Array.from({ length: count }, (_, i) => ({
    id: `wf-${from + i}`, name: `Quy trình ${from + i}`, status: "active",
  })) as unknown as WorkflowListItem[];
}

describe("trang Chạy quy trình — trạng thái rỗng", () => {
  beforeEach(() => vi.mocked(api.listWorkflows).mockReset());

  it("nói sang tab “Dạy việc”, không còn chữ cũ “Tạo quy trình”", async () => {
    vi.mocked(api.listWorkflows).mockResolvedValue({ items: [], page: 1, page_size: 100, total: 0 });
    renderPage();
    expect(await screen.findByText(/Sang tab “Dạy việc”/)).toBeTruthy();
    expect(screen.queryByText(/Tạo quy trình/)).toBeNull();
  });
});

describe("trang Chạy quy trình — phân trang (#1642)", () => {
  beforeEach(() => vi.mocked(api.listWorkflows).mockReset());

  // #2977: 150-card render exceeds 5s on the shared runner
  it("total=150: hiện 100/150 + nút Xem thêm, bấm thì lấy page=2 và hiện đủ 150", async () => {
    vi.mocked(api.listWorkflows).mockImplementation(async (params) =>
      params?.page === 2
        ? { items: wf(101, 50), page: 2, page_size: 100, total: 150 }
        : { items: wf(1, 100), page: 1, page_size: 100, total: 150 });
    renderPage();
    expect(await screen.findByText("Đang hiện 100 / 150 quy trình")).toBeTruthy();
    expect(screen.getAllByRole("heading", { level: 2 })).toHaveLength(100);

    fireEvent.click(screen.getByRole("button", { name: "Xem thêm" }));
    expect(await screen.findByText("Đang hiện 150 / 150 quy trình")).toBeTruthy();
    expect(screen.getAllByRole("heading", { level: 2 })).toHaveLength(150);
    expect(screen.queryByRole("button", { name: "Xem thêm" })).toBeNull();
    expect(vi.mocked(api.listWorkflows)).toHaveBeenLastCalledWith({ page: 2, page_size: 100 });
  }, 20_000);

  it("đủ trong một trang: không có nút Xem thêm", async () => {
    vi.mocked(api.listWorkflows).mockResolvedValue({ items: wf(1, 3), page: 1, page_size: 100, total: 3 });
    renderPage();
    expect(await screen.findByText("Đang hiện 3 / 3 quy trình")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Xem thêm" })).toBeNull();
  });

  it("lỗi khi tải trang kế: giữ các mục đã tải, báo lỗi và cho thử lại", async () => {
    vi.mocked(api.listWorkflows).mockImplementation(async (params) => {
      if (params?.page === 2) throw new Error("boom");
      return { items: wf(1, 100), page: 1, page_size: 100, total: 150 };
    });
    renderPage();
    await screen.findByText("Đang hiện 100 / 150 quy trình");
    fireEvent.click(screen.getByRole("button", { name: "Xem thêm" }));
    await waitFor(() => expect(screen.getByText(/Không tải thêm được quy trình/)).toBeTruthy());
    expect(screen.queryByText("Không tải được danh sách quy trình.")).toBeNull();
    expect(screen.getAllByRole("heading", { level: 2 })).toHaveLength(100);
    expect(screen.getByRole("button", { name: "Xem thêm" })).toBeTruthy();
  });
});

describe("trang Chạy quy trình — quy trình không tên (#1778)", () => {
  beforeEach(() => vi.mocked(api.listWorkflows).mockReset());

  it("name rỗng/khoảng trắng ⇒ thẻ có tiêu đề dự phòng kèm mã; tên thật giữ nguyên", async () => {
    vi.mocked(api.listWorkflows).mockResolvedValue({
      items: [
        { id: "cross_domain.fptshop_overview.v1", name: "", status: "published" },
        { id: "wf_short", name: "   ", status: "active" },
        { id: "wf-3", name: "Quy trình thật", status: "active" },
      ] as unknown as WorkflowListItem[],
      page: 1, page_size: 100, total: 3,
    });
    renderPage();
    expect(await screen.findByRole("heading", { level: 2, name: "Quy trình chưa đặt tên (…_overview.v1)" })).toBeTruthy();
    expect(screen.getByRole("heading", { level: 2, name: "Quy trình chưa đặt tên (wf_short)" })).toBeTruthy();
    expect(screen.getByRole("heading", { level: 2, name: "Quy trình thật" })).toBeTruthy();
    expect(screen.getAllByRole("heading", { level: 2 }).every((h) => (h.textContent ?? "").length > 0)).toBe(true);
  });
});

