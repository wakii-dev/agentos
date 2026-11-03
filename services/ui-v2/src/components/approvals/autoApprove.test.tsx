/**
 * "Tự duyệt" (spec auto-approve-and-access-confirmation R-A1..R-A7): nút trên phiếu duyệt
 * chỉ khi server nói bước bật được; khối ở trang quy trình hiện người bật, lúc bật, cảnh báo
 * và nút tắt (chỉ bật cho người bật / quản trị — server trả `can_disable`).
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { AutoApproveToggle } from "@/components/approvals/AutoApproveControls";
import { WorkflowAutoApprovePanel } from "@/components/workflows/WorkflowAutoApprovePanel";
import { approvalAutoApi, type AutoApproveList } from "@/lib/approvalAutoApi";
import { api } from "@/lib/api";
import type { Approval } from "@/lib/approvalsApi";
import type { RunDetail } from "@/lib/types";

vi.mock("@/lib/approvalAutoApi", async (orig) => {
  const actual = await orig<typeof import("@/lib/approvalAutoApi")>();
  return { ...actual, approvalAutoApi: { list: vi.fn(), set: vi.fn() } };
});
vi.mock("@/lib/api", () => ({ api: { getRun: vi.fn() } }));

function wrap(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
}

const APPROVAL = { approval_id: "appr_1", run_id: "run_1", step_id: "s04_approval", status: "pending" } as Approval;

function list(over: Partial<AutoApproveList["steps"][number]> = {}): AutoApproveList {
  return { workflow_id: "wf_1", steps: [{
    step_id: "s04_approval", title: "AMS xác nhận", eligible: true, refusal: null, rule: null, ...over,
  }] };
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.getRun).mockResolvedValue({ run_id: "run_1", workflow_id: "wf_1" } as RunDetail);
});

describe("AutoApproveToggle", () => {
  it("bật tự duyệt cho đúng bước của phiếu", async () => {
    vi.mocked(approvalAutoApi.list).mockResolvedValue(list());
    vi.mocked(approvalAutoApi.set).mockResolvedValue(list({ rule: {
      enabled_by: "ams.lead", enabled_at: "2026-11-03T08:00:00Z", status: "active",
      attention_reason: null, can_disable: true } }));
    wrap(<AutoApproveToggle approval={APPROVAL} />);
    fireEvent.click(await screen.findByRole("button", { name: "Tự duyệt bước này từ lần sau" }));
    await waitFor(() => expect(approvalAutoApi.set).toHaveBeenCalledWith("wf_1", "s04_approval", true));
    expect(await screen.findByText(/bật bởi ams\.lead/)).toBeTruthy();
  });

  it("ẩn nút khi bước không bật được (R-A7: chưa được phép / editable_inputs)", async () => {
    vi.mocked(approvalAutoApi.list).mockResolvedValue(list({ eligible: false, refusal: "editable_inputs" }));
    wrap(<AutoApproveToggle approval={APPROVAL} />);
    await waitFor(() => expect(approvalAutoApi.list).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: "Tự duyệt bước này từ lần sau" })).toBeNull();
  });
});

describe("WorkflowAutoApprovePanel", () => {
  it("hiện người bật + cảnh báo cần đổi PAT; nút tắt khoá khi không phải người bật/quản trị", async () => {
    vi.mocked(approvalAutoApi.list).mockResolvedValue(list({ rule: {
      enabled_by: "ams.lead", enabled_at: "2026-11-03T08:00:00Z", status: "needs_attention",
      attention_reason: "pat_missing", can_disable: false } }));
    wrap(<WorkflowAutoApprovePanel workflowId="wf_1" />);
    expect(await screen.findByText(/bật bởi ams\.lead/)).toBeTruthy();
    expect(screen.getByRole("status").textContent).toContain("Cần bật lại / cần đổi PAT");
    expect((screen.getByRole("button", { name: "Tắt tự duyệt" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("người bật tắt được", async () => {
    vi.mocked(approvalAutoApi.list).mockResolvedValue(list({ rule: {
      enabled_by: "ams.lead", enabled_at: null, status: "active", attention_reason: null, can_disable: true } }));
    vi.mocked(approvalAutoApi.set).mockResolvedValue(list());
    wrap(<WorkflowAutoApprovePanel workflowId="wf_1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Tắt tự duyệt" }));
    await waitFor(() => expect(approvalAutoApi.set).toHaveBeenCalledWith("wf_1", "s04_approval", false));
    expect(await screen.findByText("Chưa bước duyệt nào được bật tự duyệt.")).toBeTruthy();
  });
});
