import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { WorkforcePage } from "@/pages/Workforce";
import { ApiError } from "@/lib/http";
import { workforceApi, type OrgUnitNode, type Worker, type WorkerPage } from "@/lib/workforceApi";
import { api } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: { me: vi.fn(), isAuthed: () => true, currentUser: () => ({ username: "finance.lead" }) },
}));

vi.mock("@/lib/workforceApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/workforceApi")>();
  return {
    ...actual,
    workforceApi: { listWorkers: vi.fn(), createWorker: vi.fn(), getOrgChart: vi.fn() },
  };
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

/**
 * Cây bộ phận cho biểu mẫu tạo: một khối có con, cộng rổ "chưa thuộc bộ phận"
 * (`org_unit_id: null`) mà backend dựng — rổ này KHÔNG được thành lựa chọn.
 */
const ORG: OrgUnitNode[] = [
  {
    org_unit_id: "ou_fin", tenant_id: "ho", slug: "finance", name: "Khối Tài chính",
    kind: "division", head_sub: null, job_roles: [], workers: [], worker_count: 1,
    children: [{
      org_unit_id: "ou_acc", tenant_id: "ho", slug: "accounting", name: "Phòng Kế toán",
      kind: "department", head_sub: null, workers: [], children: [], worker_count: 1,
      job_roles: [{
        job_role_id: "jr_led", name: "Kế toán tổng hợp",
        default_skill_types: ["reconcile"], delegation_level: 3, workers: [],
      }],
    }],
  },
  {
    org_unit_id: null, tenant_id: null, slug: "_orphans", name: "Chưa thuộc bộ phận",
    kind: "unit", head_sub: null, job_roles: [], workers: [], children: [], worker_count: 0,
  },
];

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
    vi.mocked(workforceApi.createWorker).mockReset();
    vi.mocked(workforceApi.getOrgChart).mockReset().mockResolvedValue(ORG);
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
    // TD-0530: copy trỏ sang tab theo NHÃN NAV hiện hành, không phải chữ cũ gõ tay.
    expect(screen.getByText(/Sang tab “Dạy việc”/)).toBeTruthy();
    expect(screen.queryByText(/Tạo quy trình/)).toBeNull();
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

  it("TD-0593: server nói KHÔNG có workers.write ⇒ ẩn nút tạo", async () => {
    vi.mocked(workforceApi.listWorkers).mockResolvedValue(page([]));
    renderPage();
    await screen.findByText("Chưa có nhân viên số nào");
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: "Tạo nhân viên số" })).toBeNull());
    expect(screen.getByRole("button", { name: /Sơ đồ tổ chức/ })).toBeTruthy();
  });
});

/**
 * Tạo nhân viên số — `POST /workers` (spec v3-overnight-fe-device R-3).
 *
 * Chốt BODY gửi lên theo đúng `routes_workers.py::WorkerCreateBody` (`extra="forbid"`):
 * thừa một khoá là 422, nên test khẳng định body ĐÚNG BẰNG chứ không `objectContaining`.
 */
describe("tạo nhân viên số (R-3)", () => {
  beforeEach(() => {
    vi.mocked(api.me).mockResolvedValue({ username: "finance.lead", capabilities: ["workers.read", "workers.write"] });
    vi.mocked(workforceApi.listWorkers).mockReset().mockResolvedValue(page([]));
    vi.mocked(workforceApi.createWorker).mockReset();
    vi.mocked(workforceApi.getOrgChart).mockReset().mockResolvedValue(ORG);
  });

  /** Mở hộp tạo, trả về chính phần tử dialog để mọi truy vấn khoanh trong hộp. */
  async function openDialog() {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("Chưa có nhân viên số nào");
    await user.click(screen.getByRole("button", { name: "Tạo nhân viên số" }));
    const dialog = await screen.findByRole("dialog");
    return { user, dialog };
  }

  it("gửi đúng body của POST /workers rồi báo đã tạo", async () => {
    vi.mocked(workforceApi.createWorker).mockResolvedValue(worker("wk_new", "An Mới"));
    const { user, dialog } = await openDialog();

    // a11y: overlay phải là dialog modal (focus-trap của components/sessions/Modal).
    expect(dialog.getAttribute("aria-modal")).toBe("true");

    await user.type(within(dialog).getByLabelText("Tên nhân viên số"), "An Mới");
    await within(dialog).findByRole("option", { name: "Khối Tài chính › Phòng Kế toán" });
    await user.selectOptions(within(dialog).getByLabelText("Bộ phận"), "ou_acc");
    await user.selectOptions(within(dialog).getByLabelText("Chức danh"), "jr_led");
    await user.click(within(dialog).getByRole("button", { name: "Tạo" }));

    await waitFor(() =>
      expect(vi.mocked(workforceApi.createWorker)).toHaveBeenCalledWith({
        display_name: "An Mới",
        visibility: "personal",
        workplace: "cluster",
        org_unit_id: "ou_acc",
        job_role_id: "jr_led",
      }));
    expect(await screen.findByText(/Đã tạo nhân viên số “An Mới”/)).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
    // TD-0594: sơ đồ tổ chức gom nhân viên số theo bộ phận ⇒ tạo xong phải nạp lại nó.
    expect(vi.mocked(workforceApi.getOrgChart)).toHaveBeenCalledTimes(2);
  });

  it("không chọn bộ phận/chức danh thì KHÔNG gửi khoá rỗng", async () => {
    vi.mocked(workforceApi.createWorker).mockResolvedValue(worker("wk_new", "An Trống"));
    const { user, dialog } = await openDialog();

    await user.type(within(dialog).getByLabelText("Tên nhân viên số"), "  An Trống  ");
    await user.click(within(dialog).getByRole("button", { name: "Tạo" }));

    // "" không phải là "không chọn": gửi org_unit_id="" là 422 unknown org_unit.
    await waitFor(() =>
      expect(vi.mocked(workforceApi.createWorker)).toHaveBeenCalledWith({
        display_name: "An Trống", visibility: "personal", workplace: "cluster",
      }));
  });

  it("chưa nhập tên thì không gửi được", async () => {
    const { user, dialog } = await openDialog();
    const submit = within(dialog).getByRole("button", { name: "Tạo" });
    expect(submit).toHaveProperty("disabled", true);
    await user.click(submit);
    expect(vi.mocked(workforceApi.createWorker)).not.toHaveBeenCalled();
  });

  it("trùng tên: hiện NGUYÊN chữ của backend ngay trong hộp", async () => {
    vi.mocked(workforceApi.createWorker).mockRejectedValue(
      new ApiError(409, "Conflict", JSON.stringify({
        detail: {
          code: "WORKER_DUPLICATE",
          detail: "Tên 'An Kế' đã được dùng cho một nhân viên số khác.",
        },
      })));
    const { user, dialog } = await openDialog();

    await user.type(within(dialog).getByLabelText("Tên nhân viên số"), "An Kế");
    await user.click(within(dialog).getByRole("button", { name: "Tạo" }));

    expect(await screen.findByRole("alert")).toHaveProperty(
      "textContent", "Tên 'An Kế' đã được dùng cho một nhân viên số khác.",
    );
    // Lỗi thì hộp VẪN mở để sửa tên, không đóng mất dữ liệu vừa nhập.
    expect(screen.getByRole("dialog")).toBeTruthy();
  });

  it("trường kỹ thuật nằm trong phần nâng cao, không chắn biểu mẫu", async () => {
    const { dialog } = await openDialog();
    expect(within(dialog).getByText("Thiết lập nâng cao")).toBeTruthy();
    for (const label of ["Phạm vi chia sẻ", "Nơi làm việc", "Người quản lý"]) {
      expect(within(dialog).getByLabelText(label).closest("details")).not.toBeNull();
    }
    // Ba trường thân thiện thì KHÔNG bị gói trong phần nâng cao.
    for (const label of ["Tên nhân viên số", "Bộ phận", "Chức danh"]) {
      expect(within(dialog).getByLabelText(label).closest("details")).toBeNull();
    }
  });

  it("rổ “chưa thuộc bộ phận” của backend không thành lựa chọn gán được", async () => {
    const { dialog } = await openDialog();
    await within(dialog).findByRole("option", { name: "Khối Tài chính" });
    const select = within(dialog).getByLabelText("Bộ phận") as HTMLSelectElement;
    // Chỉ 2 bộ phận THẬT + ô "chưa gán" của chính FE; node org_unit_id=null bị loại.
    expect(Array.from(select.options).map((o) => o.value)).toEqual(["", "ou_fin", "ou_acc"]);
  });

  it("đổi bộ phận thì bỏ chức danh đã chọn của bộ phận cũ", async () => {
    vi.mocked(workforceApi.createWorker).mockResolvedValue(worker("wk_new", "An Mới"));
    const { user, dialog } = await openDialog();

    await user.type(within(dialog).getByLabelText("Tên nhân viên số"), "An Mới");
    await within(dialog).findByRole("option", { name: "Khối Tài chính › Phòng Kế toán" });
    await user.selectOptions(within(dialog).getByLabelText("Bộ phận"), "ou_acc");
    await user.selectOptions(within(dialog).getByLabelText("Chức danh"), "jr_led");
    // Khối Tài chính không có chức danh nào ⇒ chức danh cũ phải bị bỏ.
    await user.selectOptions(within(dialog).getByLabelText("Bộ phận"), "ou_fin");
    await user.click(within(dialog).getByRole("button", { name: "Tạo" }));

    await waitFor(() =>
      expect(vi.mocked(workforceApi.createWorker)).toHaveBeenCalledWith({
        display_name: "An Mới", visibility: "personal", workplace: "cluster",
        org_unit_id: "ou_fin",
      }));
  });
});
