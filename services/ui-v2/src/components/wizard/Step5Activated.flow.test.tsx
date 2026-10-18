import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, Route, RouterProvider, createRoutesFromElements, useParams } from "react-router-dom";
import { WizardFlow } from "@/components/wizard/WizardFlow";
import { api } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: { getDraft: vi.fn(), getWorkflow: vi.fn(), patchDraft: vi.fn(), activate: vi.fn() },
}));

function WorkflowTarget() {
  const { id } = useParams();
  return <div>workflow-detail:{id}</div>;
}

describe("step 5 activated workflow", () => {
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
      <Route path="/workflows/new/:sessionId" element={<WizardFlow sessionId="session-1" initialFiles={null} onExit={() => {}} />} />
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
      <Route path="/workflows/new/:sessionId" element={<WizardFlow sessionId="session-2" initialFiles={null} onExit={() => {}} />} />
      <Route path="/workflows/:id" element={<WorkflowTarget />} />
    </>), { initialEntries: ["/workflows/new/session-2"] });
    render(<QueryClientProvider client={queryClient}><RouterProvider router={router} /></QueryClientProvider>);

    expect(await screen.findByText("Quy trình tạo 1 cột kết quả.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Kích hoạt nhân viên số/ }));
    expect(await screen.findByText("Tên đã kích hoạt")).toBeTruthy();
    expect(screen.getByText("Chạy thủ công — bạn tự bấm chạy khi cần.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Xem quy trình vừa tạo/ }));
    expect(await screen.findByText("workflow-detail:wf-new-77")).toBeTruthy();
  });
});
