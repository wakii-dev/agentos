/**
 * Form chạy gọn (spec run-form-inputs-image-preview R-1, R-2, R-3): ô `handoff_only` ẩn + không
 * gửi, ô `advanced` không bắt buộc vào mục thu gọn, ô tự suy được không bắt buộc + lỗi
 * `derive_failed` của server hiện đúng ô. Danh sách ô theo dạng của wf_ams_inc_15_1.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { WorkflowRunPage } from "@/pages/WorkflowRun";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/http";
import type { WorkflowDetail, WorkflowInput } from "@/lib/types";
import { runFormSections } from "@/pages/workflowRunInputs";

vi.mock("@/lib/api", () => ({
  api: { getWorkflow: vi.fn(), uploadRunFile: vi.fn(), runWorkflow: vi.fn(), workflowInputOptions: vi.fn() },
}));

function workflow(inputs: WorkflowInput[]): WorkflowDetail {
  return { id: "wf_1", name: "Quy trình", description: "", domain: "", status: "active",
    scheduled: false, schedule: null, steps: [], inputs, required_sessions: [], pending_recordings: [], updated_at: null };
}

function renderRun() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createMemoryRouter([
    { path: "/workflows/:id/run", element: <WorkflowRunPage /> },
    { path: "/runs/:id", element: <div>Run started</div> },
  ], { initialEntries: ["/workflows/wf_1/run"] });
  render(<QueryClientProvider client={client}><RouterProvider router={router} /></QueryClientProvider>);
}

const HANDOFF: WorkflowInput[] = Array.from({ length: 39 }, (_, i) => (
  { name: `handoff_${i}`, label: `Chuyển giao ${i}`, type: "string", required: false, advanced: true, handoff_only: true }));

const INPUTS: WorkflowInput[] = [
  { name: "issue_key", label: "Mã ticket Jira", type: "string", required: true,
    "x-agentos-derive": { from_url: { hosts_config: "jira", path: ["/browse/{value}"] } } },
  { name: "project_key", label: "Project Jira", type: "string", required: true,
    "x-agentos-derive": { from_slot: { slot: "issue_key", pattern: "^(?P<value>[A-Z][A-Z0-9_]*)-" } } },
  { name: "issue_type", label: "Loại ticket", type: "string", required: true,
    "x-agentos-derive": { from_tool: [{ server: "jira-requester-read", tool: "jira_get_issue",
      args: { issue_key: "{slot.issue_key}" }, take: "/issuetype" }] } },
  { name: "order_code", label: "Mã đơn hàng", type: "string", required: true },
  { name: "customer_phone", label: "SĐT khách hàng", type: "string", required: false },
  { name: "pl", label: "PL do AMS kết luận", type: "string", required: false, advanced: true },
  { name: "adv_required", label: "Bắt buộc nâng cao", type: "string", required: true, advanced: true },
  ...HANDOFF,
];

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.runWorkflow).mockResolvedValue({ run_id: "run_1" });
});

describe("runFormSections — một chỗ quyết định ô nào hiện, ở đâu", () => {
  it("bỏ handoff_only; ô tự suy (from_slot/from_tool) hết bắt buộc; from_url-only giữ bắt buộc; advanced+required ở phần chính", () => {
    const { main, advanced } = runFormSections(INPUTS);
    expect(main.map((i) => i.name)).toEqual(
      ["issue_key", "project_key", "issue_type", "order_code", "customer_phone", "adv_required"]);
    expect(advanced.map((i) => i.name)).toEqual(["pl"]);
    const req = Object.fromEntries(main.map((i) => [i.name, !!i.required]));
    expect(req).toMatchObject({ issue_key: true, project_key: false, issue_type: false, order_code: true });
  });
});

describe("form chạy gọn (R-1, R-2, R-3)", () => {
  it("ô handoff_only không hiện; mục nâng cao đóng sẵn; ô tự suy có gợi ý nguồn", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow(INPUTS));
    renderRun();
    await screen.findByLabelText("Mã ticket Jira");
    expect(screen.queryByText("Chuyển giao 0")).toBeNull();
    const details = screen.getByText("Tuỳ chọn nâng cao").closest("details") as HTMLDetailsElement;
    expect(details.open).toBe(false);
    expect(details.contains(screen.getByLabelText("PL do AMS kết luận"))).toBe(true);
    expect(details.contains(screen.getByLabelText("Bắt buộc nâng cao"))).toBe(false);
    expect(screen.getByText("Để trống để tự lấy từ Mã ticket Jira.")).toBeTruthy();
    expect(screen.getByText("Để trống để tự tra theo Mã ticket Jira trên hệ thống nguồn.")).toBeTruthy();
  });

  it("chạy chỉ với mã ticket + mã đơn: ô tự suy để trống được, ô handoff_only không bao giờ gửi", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow(INPUTS));
    renderRun();
    fireEvent.change(await screen.findByLabelText("Mã ticket Jira"), { target: { value: "FADS-1234" } });
    fireEvent.change(screen.getByLabelText("Mã đơn hàng"), { target: { value: "ORD123456" } });
    fireEvent.change(screen.getByLabelText("Bắt buộc nâng cao"), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: "Chạy" }));
    await waitFor(() => expect(api.runWorkflow).toHaveBeenCalled());
    const payload = vi.mocked(api.runWorkflow).mock.calls[0][1] as Record<string, unknown>;
    expect(payload).toMatchObject({ issue_key: "FADS-1234", order_code: "ORD123456" });
    expect(Object.keys(payload).some((k) => k.startsWith("handoff_"))).toBe(false);
    expect(payload.project_key ?? "").toBe("");
  });

  it("422 derive_failed của server ⇒ câu của server hiện dưới đúng ô", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow(INPUTS));
    vi.mocked(api.runWorkflow).mockRejectedValue(new ApiError(422, "Unprocessable", JSON.stringify({ detail: [
      { type: "param_invalid", loc: ["body", "issue_type"], key: "issue_type", reason: "derive_failed",
        msg: "Không tự lấy được Loại ticket từ Jira: không tìm thấy ticket" },
    ] })));
    renderRun();
    fireEvent.change(await screen.findByLabelText("Mã ticket Jira"), { target: { value: "FADS-1" } });
    fireEvent.change(screen.getByLabelText("Mã đơn hàng"), { target: { value: "ORD123456" } });
    fireEvent.change(screen.getByLabelText("Bắt buộc nâng cao"), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: "Chạy" }));
    const err = await screen.findByText("Không tự lấy được Loại ticket từ Jira: không tìm thấy ticket");
    expect(screen.getByLabelText("Loại ticket").getAttribute("aria-describedby")).toBe(err.id);
  });
});
