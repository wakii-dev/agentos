import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { WorkforceWorkerPage } from "@/pages/WorkforceWorker";
import { workforceApi, type OrgUnitNode, type SkillType, type Worker } from "@/lib/workforceApi";

vi.mock("@/lib/workforceApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/workforceApi")>();
  return {
    ...actual,
    workforceApi: { getWorker: vi.fn(), getOrgChart: vi.fn(), listSkillTypes: vi.fn() },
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
  category: "verify", category_label: "Kiểm chứng",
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
