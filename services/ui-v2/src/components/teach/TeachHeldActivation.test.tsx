/**
 * Kích hoạt bị giữ ở "đã kiểm" vì thiếu kết nối của chủ sở hữu (GitLab #1585).
 *
 * Chuỗi được khoá (đỏ khi gỡ bản sửa): 409 của `POST /teach/{id}/activate` mang `workflow_id`
 * + `missing[]` ⇒ `heldActivationOf` ⇒ reducer `ACTIVATE_HELD` ⇒ bảng Kích hoạt hiện khung
 * `WorkflowConnectionsPanel` của CHÍNH quy trình đó + nút "Phát hành" (không còn nút kích hoạt
 * — bấm lại sẽ tạo quy trình thứ hai). Mở lại phiên (`activation_pending`) hiện lại đúng khung đó.
 * Phát hành = cửa publish duy nhất; lịch tự chạy ⇒ bật lại lịch.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { TeachActivatePanel } from "@/components/teach/TeachActivatePanel";
import { initialTeachState, teachReducer } from "@/components/teach/teachReducer";
import { ApiError, call } from "@/lib/http";
import { mcpCredentialsApi, type WorkflowReadiness } from "@/lib/mcpCredentialsApi";
import { heldActivationFromDraft, heldActivationOf, teachActivationApi } from "@/lib/teachActivationApi";
import type { TeachDraft } from "@/lib/teachApi";

vi.mock("@/lib/mcpCredentialsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/mcpCredentialsApi")>();
  return { ...actual, mcpCredentialsApi: { workflow: vi.fn(), bind: vi.fn(), unbind: vi.fn() } };
});
vi.mock("@/lib/http", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/http")>();
  return { ...actual, call: vi.fn() };
});

const MISSING = [{
  usage_id: "s_fetch", server_key: "inside", skill_id: "fetch-orders", reason: "missing",
  message: "Kỹ năng 'fetch-orders' chưa có kết nối Inside — chủ sở hữu cần đăng ký.",
}];
const PROBLEM = {
  type: "about:blank", status: 409, code: "RESOURCE_CONFLICT",
  detail: "Đã lưu quy trình nhưng chưa phát hành: Kỹ năng 'fetch-orders' chưa có kết nối Inside.",
  reason: "mcp_credential", missing: MISSING, workflow_id: "wf_held1",
};
const READINESS: WorkflowReadiness = {
  workflow_id: "wf_held1", workflow_name: "Lấy đơn", worker_id: "wk_1", owner_sub: "finance.lead",
  ready: false, candidates: [],
  usages: [{ usage_id: "s_fetch", server_key: "inside", server_name: "Inside", skill_id: "fetch-orders",
    status: "missing", message: MISSING[0].message, credential_id: null, bound_at: null }],
} as unknown as WorkflowReadiness;

function conflict(body: unknown): ApiError {
  return new ApiError(409, "Conflict", JSON.stringify(body));
}

function renderPanel(state = initialTeachState, onPublishHeld = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <TeachActivatePanel
          form={{ ...state.form, name: "Lấy đơn", workerId: "wk_1" }} onFormChange={vi.fn()}
          owners={{ candidates: [], viewerGroups: [], loading: false, error: null, truncated: false,
            query: "", setQuery: () => {} } as never}
          blockedReason="" activating={false} activateError={null} onActivate={vi.fn()}
          held={state.held} onPublishHeld={onPublishHeld}
        />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return onPublishHeld;
}

beforeEach(() => {
  vi.mocked(mcpCredentialsApi.workflow).mockResolvedValue(READINESS);
  vi.mocked(call).mockReset();
});

describe("heldActivationOf", () => {
  it("reads workflow_id + missing from the 409 problem", () => {
    const held = heldActivationOf(conflict(PROBLEM), "auto");
    expect(held).toMatchObject({ workflowId: "wf_held1", reason: "mcp_credential", scheduleMode: "auto" });
    expect(held?.missing).toEqual(MISSING);
    expect(held?.message).toContain("fetch-orders");
  });

  it("is null for a 409 that kept nothing (no workflow_id) and for other errors", () => {
    const noRow: Record<string, unknown> = { ...PROBLEM };
    delete noRow.workflow_id;
    expect(heldActivationOf(conflict(noRow), "manual")).toBeNull();
    expect(heldActivationOf(new ApiError(422, "Unprocessable", JSON.stringify(PROBLEM)), "manual")).toBeNull();
    expect(heldActivationOf(new Error("x"), "manual")).toBeNull();
  });
});

describe("activation step on the held 409", () => {
  it("shows the existing connections panel for that workflow and a publish button", async () => {
    const held = heldActivationOf(conflict(PROBLEM), "manual");
    const state = teachReducer({ ...initialTeachState, activating: true }, { type: "ACTIVATE_HELD", held: held! });
    expect(state.activating).toBe(false);
    const onPublish = renderPanel(state);

    expect(await screen.findByText("Kết nối hệ thống của từng bước")).toBeTruthy();
    expect(mcpCredentialsApi.workflow).toHaveBeenCalledWith("wf_held1", undefined);
    expect(screen.queryByRole("button", { name: /Kích hoạt quy trình/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Phát hành quy trình/ }));
    expect(onPublish).toHaveBeenCalledTimes(1);
  });

  it("comes back on resume from the draft's activation_pending, and clears once activated", async () => {
    const draft = { session_id: "tsess_1", activation: null,
      activation_pending: { workflow_id: "wf_held1", reason: "mcp_credential", schedule_mode: "auto", missing: MISSING },
    } as unknown as TeachDraft;
    expect(heldActivationFromDraft(draft)?.scheduleMode).toBe("auto");
    const state = teachReducer(initialTeachState, { type: "HYDRATE", draft });
    expect(state.held?.workflowId).toBe("wf_held1");
    renderPanel(state);
    await waitFor(() => expect(screen.getByTestId("teach-activation-held")).toBeTruthy());

    const done = teachReducer(state, { type: "ACTIVATED", activation: { workflow_id: "wf_held1" } });
    expect(done.held).toBeNull();
  });
});

describe("teachActivationApi.publishHeld", () => {
  it("publishes through the one publish door, then re-enables an automatic schedule", async () => {
    vi.mocked(call).mockResolvedValue({});
    await teachActivationApi.publishHeld({ workflowId: "wf_held1", reason: "mcp_credential", message: "",
      missing: [], scheduleMode: "auto" });
    expect(vi.mocked(call).mock.calls).toEqual([
      ["/workflows/wf_held1/publish", { method: "POST" }],
      ["/workflows/wf_held1/schedule", { method: "PUT", body: { schedule_mode: "auto" } }],
    ]);
  });

  it("leaves a manual workflow's schedule alone", async () => {
    vi.mocked(call).mockResolvedValue({});
    await teachActivationApi.publishHeld({ workflowId: "wf_m", reason: "", message: "", missing: [],
      scheduleMode: "manual" });
    expect(vi.mocked(call)).toHaveBeenCalledTimes(1);
  });
});
