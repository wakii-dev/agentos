/**
 * work-intake T-19 — chi tiết ở màn Quản lý: người chỉ có `view_all` thấy chỉ đọc (không nút thao tác, không ô tài
 * khoản); Duyệt gửi `{status: "approved", lane}`; bước hiện theo `settings.transitions`; cần thêm thông tin / từ chối
 * đòi lời nhắn; ô tài khoản chỉ gửi khoá đã đổi (rỗng ⇒ null); 409 hiện câu server; nút cầu nối khi approved + teach.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { ApiError } from "@/lib/http";
import type { WorkIntake, WorkIntakeDetail, WorkIntakeSettings } from "@/lib/workIntakeTypes";

const h = vi.hoisted(() => ({ caps: ["work_intake.manage", "uploads.create"] as string[], username: "lead1" }));

vi.mock("@/lib/useCapability", () => ({
  useCapabilitySet: () => {
    const known = h.caps.length > 0;
    return { can: (p: string) => (known ? h.caps.includes(p) : true), resolved: known, loading: false, username: h.username };
  },
}));
vi.mock("@/lib/teachApi", () => ({ teachApi: { createSession: vi.fn(), uploadSample: vi.fn() } }));
vi.mock("@/components/workIntake/IntakeFlowDiagram", () => ({ IntakeFlowDiagram: () => <div data-testid="flow" /> }));
vi.mock("@/lib/workIntakeApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/workIntakeApi")>();
  return { ...actual, workIntakeApi: { ...actual.workIntakeApi, get: vi.fn(), settings: vi.fn(), patch: vi.fn(), reply: vi.fn() } };
});

const { workIntakeApi } = await import("@/lib/workIntakeApi");
const { ManageDetail, buildPeoplePatch } = await import("@/components/workIntake/ManageDetail");

function intake(over: Partial<WorkIntake> = {}): WorkIntake {
  return {
    intake_id: "wi-1", code: "OS-0001", tenant_id: "t1", submitter_sub: "sub1", workplace_mode: "office", workplace_chain: "t1", workplace_chain_name: null,
    title: "Đối soát", status: "triaging", lane: null, assignee_sub: null, teacher_sub: "teacher1", pic_sub: null,
    duplicate_of: null, teach_session_id: null, workflow_id: null, revision: 2, submitted_at: "2026-12-01T00:00:00Z",
    created_at: "2026-12-01T00:00:00Z", updated_at: "2026-12-01T00:00:00Z", ...over,
  };
}

function detail(over: Partial<WorkIntake> = {}): WorkIntakeDetail {
  return {
    intake: intake(over), story: {},
    askback: { questions: [], answers: [], missing_file_notes: null, questions_stale: false, llm_outcome: null, llm_reason: null },
    six_ro: { fields: [] }, checklist: [], hours_per_month: null, duplicate_check: null, duplicate_ack: null,
    events: [], attachments: [], expired_attachments: 0,
  };
}

const SETTINGS = {
  teach_bridge_enabled: true,
  lanes: ["teach", "factory", "kb", "not_fit"],
  approve_lanes: ["teach", "factory", "kb"],
  transitions: { triaging: ["need_info", "approved", "rejected", "duplicate"], approved: ["in_build"] },
} as unknown as WorkIntakeSettings;

function renderDetail() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter><ManageDetail intakeId="wi-1" /></MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  h.caps = ["work_intake.manage", "uploads.create"];
  h.username = "lead1";
  vi.mocked(workIntakeApi.get).mockResolvedValue(detail());
  vi.mocked(workIntakeApi.settings).mockResolvedValue(SETTINGS);
  vi.mocked(workIntakeApi.patch).mockResolvedValue(intake({ status: "approved", lane: "teach" }));
});

describe("ManageDetail", () => {
  it("chỉ view_all ⇒ chỉ đọc, không nút thao tác", async () => {
    h.caps = ["work_intake.view_all", "uploads.create"];
    renderDetail();
    await screen.findByText("OS-0001");
    for (const name of ["Duyệt", "Từ chối", "Cần thêm thông tin", "Đánh dấu trùng", "Lưu người liên quan"]) {
      expect(screen.queryByRole("button", { name })).toBeNull();
    }
    expect(screen.queryByLabelText("Người dạy")).toBeNull();
    // D39: không có ô nhắn chỉ-trả-lời, không có điều khiển ghi nào.
    expect(screen.queryByRole("button", { name: "Gửi lời nhắn" })).toBeNull();
    expect(screen.queryByLabelText("Lời nhắn")).toBeNull();
    expect(screen.queryAllByRole("textbox")).toEqual([]);
  });

  it("D37: ô làn khi duyệt chỉ liệt kê settings.approve_lanes — không có not_fit", async () => {
    renderDetail();
    const select = (await screen.findByLabelText("Làn xử lý")) as HTMLSelectElement;
    expect([...select.options].map((o) => o.value)).toEqual(["", "teach", "factory", "kb"]);
  });

  it("D39: team nhắn người gửi qua POST /replies, KHÔNG PATCH, không đổi trạng thái", async () => {
    vi.mocked(workIntakeApi.reply).mockResolvedValue({ event: {
      event_id: "e9", intake_id: "wi-1", actor_kind: "team", kind: "reply", from_status: null, to_status: null,
      body: "Chị gửi thêm file nhé", payload: {}, created_at: "2026-12-02T00:00:00Z",
    }, revision: 3 });
    renderDetail();
    const send = (await screen.findByRole("button", { name: "Gửi lời nhắn" })) as HTMLButtonElement;
    expect(send.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Lời nhắn"), { target: { value: "  Chị gửi thêm file nhé " } });
    fireEvent.click(send);
    await waitFor(() => expect(workIntakeApi.reply).toHaveBeenCalledWith("wi-1", "Chị gửi thêm file nhé"));
    expect(await screen.findByText("Đã gửi lời nhắn.")).toBeTruthy();
    expect(workIntakeApi.patch).not.toHaveBeenCalled();
  });

  it("Duyệt gửi {status: approved, lane}", async () => {
    renderDetail();
    const approve = (await screen.findByRole("button", { name: "Duyệt" })) as HTMLButtonElement;
    expect(approve.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Làn xử lý"), { target: { value: "teach" } });
    fireEvent.click(approve);
    await waitFor(() => expect(workIntakeApi.patch).toHaveBeenCalledWith("wi-1", { status: "approved", lane: "teach" }));
  });

  it("cần thêm thông tin đòi lời nhắn rồi gửi {status: need_info, reply}", async () => {
    renderDetail();
    const btn = (await screen.findByRole("button", { name: "Cần thêm thông tin" })) as HTMLButtonElement;
    expect(btn.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Lời nhắn / lý do cho người gửi"), { target: { value: "Gửi thêm file" } });
    fireEvent.click(btn);
    await waitFor(() => expect(workIntakeApi.patch).toHaveBeenCalledWith("wi-1", { status: "need_info", reply: "Gửi thêm file" }));
  });

  it("bước chỉ hiện theo settings.transitions; 409 hiện câu server", async () => {
    vi.mocked(workIntakeApi.get).mockResolvedValue(detail({ status: "approved", lane: "factory" }));
    renderDetail();
    expect(await screen.findByText("Trạng thái này không còn bước xử lý nào.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Duyệt" })).toBeNull();
    vi.mocked(workIntakeApi.patch).mockRejectedValue(new ApiError(409, "Conflict", JSON.stringify({
      detail: { error: "WORK_INTAKE_ILLEGAL_TRANSITION", detail: "Không chuyển được trạng thái này." },
    })));
    fireEvent.change(screen.getByLabelText("Người dạy"), { target: { value: "teacher2" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu người liên quan" }));
    await waitFor(() => expect(workIntakeApi.patch).toHaveBeenCalledWith("wi-1", { teacher_sub: "teacher2" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Không chuyển được trạng thái này.");
  });

  it("settings tải lỗi ⇒ câu lỗi đúng lý do, KHÔNG nói 'không còn bước xử lý' (F-10)", async () => {
    vi.mocked(workIntakeApi.settings).mockRejectedValue(new ApiError(500, "Server Error", "{}"));
    renderDetail();
    expect(await screen.findByText(/Chưa tải được các bước xử lý của phiếu/)).toBeTruthy();
    expect(screen.queryByText("Trạng thái này không còn bước xử lý nào.")).toBeNull();
  });

  it("nút cầu nối hiện khi approved + teach cho người có manage", async () => {
    vi.mocked(workIntakeApi.get).mockResolvedValue(detail({ status: "approved", lane: "teach" }));
    renderDetail();
    expect(await screen.findByRole("button", { name: "Bắt đầu dạy việc" })).toBeTruthy();
  });

  it("buildPeoplePatch chỉ gửi khoá đã đổi, rỗng ⇒ null", () => {
    const i = intake({ assignee_sub: "a1", teacher_sub: "t1" });
    expect(buildPeoplePatch(i, { assignee_sub: "a1", teacher_sub: "t1", pic_sub: "" })).toEqual({});
    expect(buildPeoplePatch(i, { assignee_sub: " ", teacher_sub: "t2", pic_sub: "p1" })).toEqual({ assignee_sub: null, teacher_sub: "t2", pic_sub: "p1" });
  });
});
