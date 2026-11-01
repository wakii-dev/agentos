import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { WorkforceWorkerPage } from "@/pages/WorkforceWorker";
import { ApiError } from "@/lib/http";
import { setLocale } from "@/lib/i18n";
import { workforceApi, type OrgUnitNode, type SkillType, type Worker } from "@/lib/workforceApi";

vi.mock("@/lib/workforceApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/workforceApi")>();
  return {
    ...actual,
    workforceApi: {
      getWorker: vi.fn(), getOrgChart: vi.fn(), listSkillTypes: vi.fn(),
      transferWorker: vi.fn(), archiveWorker: vi.fn(),
    },
  };
});

const WORKER: Worker = {
  worker_id: "wk_01", display_name: "An Kế",
  job_role: { id: "jr_led", name: "Kế toán tổng hợp" },
  org_unit: { id: "ou_acc", slug: "accounting", name: "Phòng Kế toán", path: ["finance", "accounting"] },
  owner_sub: "finance.lead", manager_sub: "finance.head",
  visibility: "department", workplace: "workstation", delegation_level: 3, status: "active",
  workflows: [{ id: "wf_1", name: "Đối soát ví điện tử", version: "1.2.0", status: "active" }],
  usage: { runs_30d: 9, ok_rate: 1, last_run_at: "2026-10-16T02:00:00Z" },
  open_issues: 0, created_at: "2026-01-02T03:04:05Z", updated_at: "2026-10-01T00:00:00Z",
};

const ORG: OrgUnitNode[] = [{
  org_unit_id: "ou_acc", tenant_id: "ho", slug: "accounting", name: "Phòng Kế toán", kind: "department",
  head_sub: null, workers: [], children: [], worker_count: 1,
  job_roles: [{
    job_role_id: "jr_led", name: "Kế toán tổng hợp",
    default_skill_types: ["reconcile", "mystery_skill"], delegation_level: 3, workers: [],
  }],
}];

const CATALOG: SkillType[] = [{
  type_id: "reconcile", display_name: "Đối soát", description: "So khớp hai nguồn dữ liệu.",
  config_schema: {}, delegation_level: 1, default_tools: [], execution_mode: "deterministic",
  category: "verify", category_label: "Kiểm chứng", category_label_en: "Verify",
}];

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createMemoryRouter(
    [{ path: "/workforce/:workerId", element: <WorkforceWorkerPage /> }],
    { initialEntries: ["/workforce/wk_01"] },
  );
  return render(<QueryClientProvider client={client}><RouterProvider router={router} /></QueryClientProvider>);
}

describe("hồ sơ nhân viên số", () => {
  beforeEach(() => {
    vi.mocked(workforceApi.getWorker).mockReset().mockResolvedValue(WORKER);
    vi.mocked(workforceApi.getOrgChart).mockReset().mockResolvedValue(ORG);
    vi.mocked(workforceApi.listSkillTypes).mockReset().mockResolvedValue(CATALOG);
  });

  it("hiện thông tin hành chính bằng nhãn tiếng Việt", async () => {
    renderPage();
    expect(await screen.findByRole("heading", { name: "An Kế" })).toBeTruthy();
    expect(screen.getByText("Trong bộ phận")).toBeTruthy();
    expect(screen.getByText("Máy người dùng")).toBeTruthy();
    expect(screen.getByText("finance › accounting")).toBeTruthy();
    // L3+ phải nói rõ là cần người duyệt (BMAD) — không chỉ hiện "L3".
    expect(screen.getAllByText("L3 · cần người duyệt").length).toBeGreaterThan(0);
    expect(screen.getByText("finance.head")).toBeTruthy();
  });

  it("liệt kê quy trình phụ trách và trỏ sang trang quy trình", async () => {
    renderPage();
    const link = await screen.findByRole("link", { name: /Đối soát ví điện tử/ });
    expect(link.getAttribute("href")).toBe("/workflows/wf_1");
    // `workflows.version` là semver CHUỖI (`TEXT DEFAULT '1.0.0'`), không phải số —
    // chốt ở đây để không ai đổi kiểu về number rồi hiện sai.
    expect(screen.getByText("bản 1.2.0")).toBeTruthy();
  });

  it("kỹ năng lấy theo CHỨC DANH, kèm nhãn từ danh mục", async () => {
    renderPage();
    expect(await screen.findByText("Đối soát")).toBeTruthy();
    expect(screen.getByText("So khớp hai nguồn dữ liệu.")).toBeTruthy();
    expect(screen.getByText("Kiểm chứng")).toBeTruthy();
    expect(vi.mocked(workforceApi.getOrgChart)).toHaveBeenCalled();
  });

  it("#1701: EN ⇒ badge nhóm dùng category_label_en, không lộ nhãn VI cố định", async () => {
    await setLocale("en");
    try {
      renderPage();
      expect(await screen.findByText("Verify")).toBeTruthy();
      expect(screen.queryByText("Kiểm chứng")).toBeNull();
    } finally {
      await setLocale("vi");
    }
  });

  it("mã kỹ năng không có trong danh mục thì nói rõ, không ẩn đi", async () => {
    renderPage();
    expect(await screen.findByText(/chưa có trong danh mục loại kỹ năng/)).toBeTruthy();
    // Hiện 2 lần là đúng: tên thay thế (không có nhãn thì dùng mã) + mã trong lời
    // giải thích. Điều quan trọng là KHÔNG bị bỏ im lặng.
    expect(screen.getAllByText("mystery_skill").length).toBeGreaterThan(0);
  });

  it("chưa gán chức danh thì nói rõ và KHÔNG gọi org-chart", async () => {
    vi.mocked(workforceApi.getWorker).mockResolvedValue({ ...WORKER, job_role: null });
    renderPage();
    expect(await screen.findByText("Chưa gán chức danh")).toBeTruthy();
    expect(screen.getByText("Chưa gán chức danh nên chưa xác định được kỹ năng.")).toBeTruthy();
    expect(vi.mocked(workforceApi.getOrgChart)).not.toHaveBeenCalled();
  });

  it("chức danh không còn trong sơ đồ thì báo thiếu, không hiện 'không có kỹ năng'", async () => {
    vi.mocked(workforceApi.getOrgChart).mockResolvedValue([]);
    renderPage();
    expect(await screen.findByText(/Không tra được chức danh/)).toBeTruthy();
  });

  it("org-chart lỗi KHÔNG che hồ sơ", async () => {
    vi.mocked(workforceApi.getOrgChart).mockRejectedValue(new Error("down"));
    renderPage();
    expect(await screen.findByRole("heading", { name: "An Kế" })).toBeTruthy();
    expect(await screen.findByText(/Không tra được kỹ năng theo chức danh/)).toBeTruthy();
  });

  it("hồ sơ lỗi thì hiện thông điệp + đường về danh sách", async () => {
    vi.mocked(workforceApi.getWorker).mockRejectedValue(new Error("down"));
    renderPage();
    expect(await screen.findByRole("alert")).toHaveProperty(
      "textContent", "Không tải được hồ sơ nhân viên số.",
    );
    expect(screen.getByRole("link", { name: /Danh sách nhân viên số/ }).getAttribute("href")).toBe("/workforce");
  });
});

/**
 * Vòng đời trên hồ sơ — `POST /workers/{id}/transfer` và `…/archive` (R-3).
 *
 * Hai thao tác này đổi quyền sở hữu và trạng thái, nên test chốt ĐÚNG endpoint
 * nào được gọi với đúng tham số, và chốt rằng lưu trữ phải đi qua một bước xác
 * nhận (không có đường bấm một nhát là lưu trữ).
 */
describe("vòng đời nhân viên số (R-3)", () => {
  beforeEach(() => {
    vi.mocked(workforceApi.getWorker).mockReset().mockResolvedValue(WORKER);
    vi.mocked(workforceApi.getOrgChart).mockReset().mockResolvedValue(ORG);
    vi.mocked(workforceApi.listSkillTypes).mockReset().mockResolvedValue(CATALOG);
    vi.mocked(workforceApi.transferWorker).mockReset();
    vi.mocked(workforceApi.archiveWorker).mockReset();
  });

  async function openAction(name: string) {
    const user = userEvent.setup();
    renderPage();
    await screen.findByRole("heading", { name: "An Kế" });
    await user.click(screen.getByRole("button", { name }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    return { user, dialog };
  }

  it("chuyển người sở hữu gọi POST transfer với to_sub đã trim", async () => {
    vi.mocked(workforceApi.transferWorker).mockResolvedValue({ ...WORKER, owner_sub: "tax.lead" });
    const { user, dialog } = await openAction("Chuyển người sở hữu");

    await user.type(within(dialog).getByLabelText("Người sở hữu mới"), "  tax.lead  ");
    await user.click(within(dialog).getByRole("button", { name: "Chuyển" }));

    await waitFor(() =>
      expect(vi.mocked(workforceApi.transferWorker)).toHaveBeenCalledWith("wk_01", "tax.lead"));
    expect(await screen.findByText(/Đã chuyển An Kế cho tax\.lead/)).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("chuyển nhân viên số 'Riêng tôi' đi ⇒ đọc lại hồ sơ là 404, nhưng màn vẫn báo ĐÃ CHUYỂN (review P1)", async () => {
    // Backend: người chuyển mất quyền XEM ngay khi ghi xong (`roster_store._scope_sql`),
    // nên `GET /workers/{id}` sau đó là 404 — vì thế route trả `_written()` thay vì đọc
    // lại có khoanh phạm vi. FE phải dùng chính bản đó, không refetch hồ sơ rồi biến một
    // lần chuyển THÀNH CÔNG thành màn lỗi "không tìm thấy".
    const personal = { ...WORKER, visibility: "personal" };
    vi.mocked(workforceApi.getWorker).mockResolvedValueOnce(personal)
      .mockRejectedValue(new ApiError(404, "Not Found", ""));
    vi.mocked(workforceApi.transferWorker).mockResolvedValue({ ...personal, owner_sub: "tax.lead" });
    const { user, dialog } = await openAction("Chuyển người sở hữu");

    await user.type(within(dialog).getByLabelText("Người sở hữu mới"), "tax.lead");
    await user.click(within(dialog).getByRole("button", { name: "Chuyển" }));

    expect(await screen.findByText(/Đã chuyển An Kế cho tax\.lead/)).toBeTruthy();
    expect(screen.getByRole("heading", { name: "An Kế" })).toBeTruthy();
    expect(screen.getByText("tax.lead")).toBeTruthy();
    expect(vi.mocked(workforceApi.getWorker)).toHaveBeenCalledTimes(1);
  });

  it("chưa nhập người nhận thì không gửi được", async () => {
    const { user, dialog } = await openAction("Chuyển người sở hữu");
    const submit = within(dialog).getByRole("button", { name: "Chuyển" });
    expect(submit).toHaveProperty("disabled", true);
    await user.click(submit);
    expect(vi.mocked(workforceApi.transferWorker)).not.toHaveBeenCalled();
  });

  it("chuyển bị từ chối (403) thì nói rõ là thiếu quyền, hộp vẫn mở", async () => {
    vi.mocked(workforceApi.transferWorker).mockRejectedValue(new ApiError(403, "Forbidden", ""));
    const { user, dialog } = await openAction("Chuyển người sở hữu");

    await user.type(within(dialog).getByLabelText("Người sở hữu mới"), "tax.lead");
    await user.click(within(dialog).getByRole("button", { name: "Chuyển" }));

    // Khoanh trong hộp: ngoài hộp còn một ErrorNote khác (danh sách người được
    // giao gọi API thật trong môi trường test) — `screen` sẽ bắt được cả hai.
    await waitFor(() =>
      expect(within(dialog).getByRole("alert")).toHaveProperty(
        "textContent",
        "Bạn chưa được cấp quyền cho thao tác này — liên hệ quản trị nền tảng.",
      ));
    expect(screen.getByRole("dialog")).toBeTruthy();
  });

  it("lưu trữ phải xác nhận; lý do đi kèm vào vết kiểm toán", async () => {
    vi.mocked(workforceApi.archiveWorker).mockResolvedValue({ status: "archived", worker_id: "wk_01" });
    const { user, dialog } = await openAction("Lưu trữ nhân viên số");

    // Bước xác nhận phải nói rõ KHÔNG xoá dữ liệu (soft-delete) và cảnh báo quy
    // trình đang phụ trách — người dùng không được bấm trong vô thức.
    expect(within(dialog).getByText(/KHÔNG bị xoá/)).toBeTruthy();
    expect(within(dialog).getByText(/Đang phụ trách 1 quy trình/)).toBeTruthy();
    expect(vi.mocked(workforceApi.archiveWorker)).not.toHaveBeenCalled();

    await user.type(within(dialog).getByLabelText(/Lý do/), "Đã giao lại cho An Thuế.");
    await user.click(within(dialog).getByRole("button", { name: "Lưu trữ" }));

    await waitFor(() =>
      expect(vi.mocked(workforceApi.archiveWorker))
        .toHaveBeenCalledWith("wk_01", "Đã giao lại cho An Thuế."));
    expect(await screen.findByText(/Đã lưu trữ An Kế/)).toBeTruthy();
  });

  it("đã lưu trữ rồi thì không còn nút lưu trữ", async () => {
    vi.mocked(workforceApi.getWorker).mockResolvedValue({ ...WORKER, status: "archived" });
    renderPage();
    await screen.findByRole("heading", { name: "An Kế" });
    expect(screen.queryByRole("button", { name: "Lưu trữ nhân viên số" })).toBeNull();
    expect(screen.getByText("Nhân viên số này đã được lưu trữ.")).toBeTruthy();
    // Chuyển người sở hữu vẫn còn: bàn giao một nhân viên số đã lưu trữ là hợp lệ.
    expect(screen.getByRole("button", { name: "Chuyển người sở hữu" })).toBeTruthy();
  });
});

describe("hồ sơ — chưa phụ trách quy trình nào (TD-0530)", () => {
  beforeEach(() => {
    vi.mocked(workforceApi.getWorker).mockReset().mockResolvedValue({ ...WORKER, workflows: [], job_role: null });
  });

  it("trỏ sang tab theo nhãn nav “Dạy việc”, không phải “Tạo quy trình”", async () => {
    renderPage();
    expect(await screen.findByText(/Sang tab “Dạy việc” để giao việc/)).toBeTruthy();
    expect(screen.queryByText(/Tạo quy trình/)).toBeNull();
  });
});
