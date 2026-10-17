import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { WorkforcePage } from "@/pages/Workforce";
import { workforceApi, type Worker, type WorkerPage } from "@/lib/workforceApi";
import { api } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: { me: vi.fn(), isAuthed: () => true, currentUser: () => ({ username: "finance.lead" }) },
}));

vi.mock("@/lib/workforceApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/workforceApi")>();
  return { ...actual, workforceApi: { listWorkers: vi.fn() } };
});

function worker(id: string, name: string, over: Partial<Worker> = {}): Worker {
  return {
    worker_id: id, display_name: name,
    job_role: { id: "jr_led", name: "Kế toán tổng hợp" },
    org_unit: { id: "ou_acc", slug: "accounting", name: "Phòng Kế toán", path: ["finance", "accounting"] },
    owner_sub: "finance.lead", manager_sub: null,
    visibility: "tenant", workplace: "cluster", delegation_level: 2, status: "active",
    workflows: [{ id: "wf_1", name: "Đối soát ví", version: "1.2.0", status: "active" }],
    usage: { runs_30d: 12, ok_rate: 0.75, last_run_at: "2026-10-16T02:00:00Z" },
    open_issues: 2, created_at: "2026-01-02T03:04:05Z", updated_at: null,
    ...over,
  };
}

const page = (items: Worker[], over: Partial<WorkerPage> = {}): WorkerPage =>
  ({ items, next_cursor: null, has_more: false, ...over });

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter><WorkforcePage /></MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("trang Nhân viên số", () => {
  beforeEach(() => {
    vi.mocked(api.me).mockResolvedValue({ username: "finance.lead", capabilities: ["workers.read"] });
    vi.mocked(workforceApi.listWorkers).mockReset();
  });

  it("hiện thẻ kèm chức danh, bộ phận, số đo và việc cần xử lý", async () => {
    vi.mocked(workforceApi.listWorkers).mockResolvedValue(page([worker("wk_01", "An Kế")]));
    renderPage();

    expect(await screen.findByText("An Kế")).toBeTruthy();
    expect(screen.getByText("Kế toán tổng hợp")).toBeTruthy();
    expect(screen.getByText("finance › accounting")).toBeTruthy();
    expect(screen.getByText("1 quy trình phụ trách")).toBeTruthy();
    expect(screen.getByText("30 ngày: 12 ca · 75% đạt")).toBeTruthy();
    expect(screen.getByText("2 việc cần xử lý")).toBeTruthy();
    // Nhãn tiếng Việt trên THẺ (scope vào thẻ: ô lọc cũng có chữ này), không lộ
    // mã enum của backend.
    const card = screen.getByRole("link", { name: /An Kế/ });
    expect(within(card).getByText("Toàn chuỗi")).toBeTruthy();
    expect(within(card).queryByText("tenant")).toBeNull();
  });

  it("thẻ trỏ sang hồ sơ nhân viên số", async () => {
    vi.mocked(workforceApi.listWorkers).mockResolvedValue(page([worker("wk_01", "An Kế")]));
    renderPage();
    const link = await screen.findByRole("link", { name: /Xem hồ sơ nhân viên số An Kế/ });
    expect(link.getAttribute("href")).toBe("/workforce/wk_01");
  });

  it("lọc ở SERVER: trạng thái và từ khoá đi vào query của GET /workers", async () => {
    vi.mocked(workforceApi.listWorkers).mockResolvedValue(page([worker("wk_01", "An Kế")]));
    renderPage();
    await screen.findByText("An Kế");

    await userEvent.selectOptions(screen.getByLabelText("Trạng thái"), "archived");
    await waitFor(() =>
      expect(vi.mocked(workforceApi.listWorkers)).toHaveBeenCalledWith(
        expect.objectContaining({ status: "archived" }),
      ));

    await userEvent.type(screen.getByLabelText("Tìm nhân viên số"), "Thuế");
    await userEvent.click(screen.getByRole("button", { name: "Tìm" }));
    await waitFor(() =>
      expect(vi.mocked(workforceApi.listWorkers)).toHaveBeenCalledWith(
        expect.objectContaining({ q: "Thuế", status: "archived" }),
      ));
  });

  it("phân trang keyset: 'Xem thêm' gửi next_cursor và cộng dồn kết quả", async () => {
    vi.mocked(workforceApi.listWorkers)
      .mockResolvedValueOnce(page([worker("wk_01", "An Kế")], { next_cursor: "cur_2", has_more: true }))
      .mockResolvedValueOnce(page([worker("wk_02", "An Thuế")]));
    renderPage();
    await screen.findByText("An Kế");

    await userEvent.click(screen.getByRole("button", { name: "Xem thêm" }));

    await waitFor(() =>
      expect(vi.mocked(workforceApi.listWorkers)).toHaveBeenLastCalledWith(
        expect.objectContaining({ cursor: "cur_2" }),
      ));
    expect(await screen.findByText("An Thuế")).toBeTruthy();
    expect(screen.getByText("An Kế")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Xem thêm" })).toBeNull();
  });

  it("danh sách rỗng thì nói rõ, không để màn trắng", async () => {
    vi.mocked(workforceApi.listWorkers).mockResolvedValue(page([]));
    renderPage();
    expect(await screen.findByText("Chưa có nhân viên số nào")).toBeTruthy();
  });

  it("lỗi tải thì hiện thông điệp, không im lặng", async () => {
    vi.mocked(workforceApi.listWorkers).mockRejectedValue(new Error("down"));
    renderPage();
    expect(await screen.findByRole("alert")).toHaveProperty(
      "textContent", "Không tải được danh sách nhân viên số.",
    );
  });

  it("thiếu quyền workers.read thì cảnh báo trước", async () => {
    vi.mocked(api.me).mockResolvedValue({ username: "u", capabilities: ["kb.admin"] });
    vi.mocked(workforceApi.listWorkers).mockResolvedValue(page([]));
    renderPage();
    expect(await screen.findByText(/workers\.read/)).toBeTruthy();
  });
});
