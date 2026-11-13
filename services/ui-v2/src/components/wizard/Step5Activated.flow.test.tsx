import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, Route, RouterProvider, createRoutesFromElements, useParams } from "react-router-dom";
import { WizardFlow } from "@/components/wizard/WizardFlow";
import { useTeachSession } from "@/components/teach/useTeachSession";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/http";
import { workforceApi } from "@/lib/workforceApi";

vi.mock("@/lib/api", () => ({
  api: { getDraft: vi.fn(), getWorkflow: vi.fn(), patchDraft: vi.fn(), activate: vi.fn(), me: vi.fn() },
}));
vi.mock("@/lib/workforceApi", () => ({ workforceApi: { listWorkers: vi.fn() } }));

/**
 * Biểu mẫu KHÔNG còn tự giữ state: nó nhận phiên dạy việc (state + writer duy nhất)
 * từ chỗ gọi, đúng như trang Dạy việc truyền vào (R-5 · INV-1 §3.4). Harness này vì
 * thế dựng CHÍNH `useTeachSession` thật — nếu ai đó mang `useState` trở lại
 * `WizardFlow`, test vẫn xanh nhưng `teach.state` sẽ không còn là nguồn duy nhất,
 * nên các assertion dưới đây (bước nào đang mở, tên nào đi vào activate) mới là thứ
 * khoá hành vi.
 */
function WizardHarness({ sessionId }: { sessionId: string }) {
  const teach = useTeachSession({
    sessionId,
    onSessionCreated: () => {},
    onActivated: () => {},
  });
  return <WizardFlow teach={teach} sessionId={sessionId} onExit={() => {}} />;
}

/** Một nhân viên số thật để chọn làm chủ — kích hoạt bắt buộc có (ADR-0058 · O-7). */
const AN_DOI_SOAT = {
  worker_id: "wk_1", display_name: "An Đối Soát", job_role: null, org_unit: null,
  owner_sub: null, manager_sub: null, visibility: "tenant", workplace: "cluster",
  delegation_level: 2, status: "active", workflows: [], usage: null, open_issues: 0,
  created_at: null, updated_at: null,
};

function WorkflowTarget() {
  const { id } = useParams();
  return <div>workflow-detail:{id}</div>;
}

describe("step 5 activated workflow", () => {
  beforeEach(() => {
    vi.mocked(workforceApi.listWorkers).mockResolvedValue({
      items: [AN_DOI_SOAT], next_cursor: null, has_more: false,
    });
    vi.mocked(api.me).mockResolvedValue({
      username: "finance.lead", roles: [], groups: ["finance.tax_lead"],
    } as never);
  });

  it("shows persisted workflow details and opens that workflow without starting a run", async () => {
    vi.mocked(api.getDraft).mockResolvedValue({ data: {
      name: "Tên bản nháp cũ", phase: "activate",
      activation: { workflow_id: "wf-created-42", status: "active", schedule_mode: "auto" },
    } });
    vi.mocked(api.patchDraft).mockResolvedValue({});
    vi.mocked(api.getWorkflow).mockResolvedValue({
      id: "wf-created-42", name: "Tên đã kích hoạt", description: "", domain: "", status: "active",
      scheduled: true, schedule: { enabled: true, mode: "auto", cron_expression: "0 7 1 * *", timezone: "Asia/Ho_Chi_Minh", default_inputs: {} },
      steps: [], inputs: [], required_sessions: [], pending_recordings: [], updated_at: null,
    });
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const router = createMemoryRouter(createRoutesFromElements(<>
      <Route path="/workflows/new/:sessionId" element={<WizardHarness sessionId="session-1" />} />
      <Route path="/workflows/:id" element={<WorkflowTarget />} />
    </>), { initialEntries: ["/workflows/new/session-1"] });
    render(<QueryClientProvider client={queryClient}><RouterProvider router={router} /></QueryClientProvider>);

    expect(await screen.findByText("Tên đã kích hoạt")).toBeTruthy();
    expect(screen.getByText("Ngày 1 hằng tháng lúc 07:00, múi giờ Asia/Ho_Chi_Minh.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Xem quy trình vừa tạo/ }));
    expect(await screen.findByText("workflow-detail:wf-created-42")).toBeTruthy();
    expect(router.state.location.pathname).toBe("/workflows/wf-created-42");
  });

  it("uses the workflow id returned by a new activation", async () => {
    vi.mocked(api.getDraft).mockResolvedValue({ data: {
      name: "Tên bản nháp", phase: "trial",
      presentation: { schema_version: 1, overview: "Quy trình tạo 1 cột kết quả.", steps: ["Tính các cột kết quả"] },
      v2_setup: { step: 4, built: {
        intake: { transforms: [{ op: "derive", description: "Tính cột kết quả" }] },
        columns: [{ output_col: "result", sources: [], description: "Kết quả", verified: "match" }],
        mapped: {}, readiness: { ok: true, issues: [] },
        verify: { match_pct: 1, checked_columns: 1, mismatch_columns: 0 },
      } },
    } });
    vi.mocked(api.patchDraft).mockResolvedValue({});
    vi.mocked(api.activate).mockResolvedValue({ data: {
      workflow_id: "wf-new-77", status: "active", schedule_mode: "manual",
    } });
    vi.mocked(api.getWorkflow).mockResolvedValue({
      id: "wf-new-77", name: "Tên đã kích hoạt", description: "", domain: "", status: "active",
      scheduled: false, schedule: null, steps: [], inputs: [], required_sessions: [],
      pending_recordings: [], updated_at: null,
    });
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const router = createMemoryRouter(createRoutesFromElements(<>
      <Route path="/workflows/new/:sessionId" element={<WizardHarness sessionId="session-2" />} />
      <Route path="/workflows/:id" element={<WorkflowTarget />} />
    </>), { initialEntries: ["/workflows/new/session-2"] });
    render(<QueryClientProvider client={queryClient}><RouterProvider router={router} /></QueryClientProvider>);

    expect(await screen.findByText("Quy trình tạo 1 cột kết quả.")).toBeTruthy();
    // Chủ sở hữu là BẮT BUỘC: nút khoá tới khi chọn, và nói rõ lý do (giống Dạy việc).
    expect(screen.getByRole("button", { name: /Kích hoạt nhân viên số/ })).toHaveProperty("disabled", true);
    expect(screen.getByTestId("wizard-activate-blocked").textContent).toContain(
      "Hãy chọn nhân viên số phụ trách",
    );
    fireEvent.click(await screen.findByRole("radio", { name: /An Đối Soát/ }));
    fireEvent.click(screen.getByRole("button", { name: /Kích hoạt nhân viên số/ }));
    expect(await screen.findByText("Tên đã kích hoạt")).toBeTruthy();
    // Hợp đồng biên (§8.5): `worker_id` người dùng chọn ĐI THẬT trên thân request —
    // facade `/v2/setup/teach/{id}/activate` 422 nếu thiếu.
    expect(vi.mocked(api.activate)).toHaveBeenCalledWith("session-2", {
      worker_id: "wk_1",
      workflow_name: "Tên bản nháp",
      schedule: "",
      schedule_mode: "manual",
    });
    expect(screen.getByText("Chạy thủ công — bạn tự bấm chạy khi cần.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Xem quy trình vừa tạo/ }));
    expect(await screen.findByText("workflow-detail:wf-new-77")).toBeTruthy();
  });

  /**
   * TD-0595 — bề mặt "dạy lại" chết đã xoá khỏi `WizardFlow` (chỗ gọi duy nhất truyền
   * `initialFiles={null}`). Hành vi bước 2 không đổi: không có nguồn portal ⇒ câu
   * "không lấy dữ liệu từ portal", không có nút "Dạy lại thao tác". Chỉ thị
   * `@ts-expect-error` dưới là chốt kiểu: thêm lại prop ⇒ chỉ thị thừa ⇒ `tsc` đỏ.
   */
  it("bước 2 không có bề mặt dạy lại; WizardFlow không còn nhận initialFiles", async () => {
    const props: Parameters<typeof WizardFlow>[0] = {
      teach: {} as never, sessionId: "s", onExit: () => {},
      // @ts-expect-error — prop đã xoá (TD-0595).
      initialFiles: null,
    };
    expect(props.sessionId).toBe("s");

    vi.mocked(api.getDraft).mockResolvedValue({ data: { name: "Bản nháp", phase: "intake" } });
    vi.mocked(api.patchDraft).mockResolvedValue({});
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const router = createMemoryRouter(createRoutesFromElements(
      <Route path="/workflows/new/:sessionId" element={<WizardHarness sessionId="session-1" />} />,
    ), { initialEntries: ["/workflows/new/session-1"] });
    render(<QueryClientProvider client={queryClient}><RouterProvider router={router} /></QueryClientProvider>);

    expect(await screen.findByText("Quy trình này không lấy dữ liệu từ portal.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Dạy lại thao tác" })).toBeNull();
  });

  /**
   * D-13 (S2-I1 REQUEST R4): biểu mẫu ghi QUA `teach.patchDraft` — kèm `draft_version` đang
   * giữ; cửa kia ghi trước (409 `draft_version_stale`) ⇒ nạp lại bản nháp thay vì đè. Đỏ khi
   * `WizardFlow` quay lại `api.patchDraft(sessionId, body)` (không version, không nạp lại).
   */
  it("ghi của biểu mẫu kèm draft_version; 409 ⇒ nạp lại bản nháp", async () => {
    vi.mocked(api.getDraft).mockResolvedValue({ data: { name: "Bản nháp", phase: "intake", draft_version: 5 } });
    vi.mocked(api.patchDraft).mockRejectedValue(new ApiError(409, "Conflict", JSON.stringify({ detail: "draft_version_stale" })));
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const router = createMemoryRouter(createRoutesFromElements(
      <Route path="/workflows/new/:sessionId" element={<WizardHarness sessionId="session-3" />} />,
    ), { initialEntries: ["/workflows/new/session-3"] });
    render(<QueryClientProvider client={queryClient}><RouterProvider router={router} /></QueryClientProvider>);

    await waitFor(() => expect(api.patchDraft).toHaveBeenCalledWith("session-3", { phase: "propose", draft_version: 5 }));
    await waitFor(() => expect(vi.mocked(api.getDraft).mock.calls.length).toBeGreaterThanOrEqual(2));
  });
});
