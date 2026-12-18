/**
 * work-intake T-19 — chi tiết `/work-intake/:id`: người dạy (username === teacher_sub, không có manage) thấy nút
 * "Bắt đầu dạy việc" (RV3-1); PIC không; người gửi trả lời khi need_info và rút phiếu khi bảng chuyển của server cho
 * phép; 404 ⇒ "không tìm thấy", 403 ⇒ khung thiếu quyền; phần chỉ đọc hiện lời kể, tệp, 6 RÕ, dòng thời gian.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { ApiError } from "@/lib/http";
import type { WorkIntake, WorkIntakeDetail, WorkIntakeSettings } from "@/lib/workIntakeTypes";

const h = vi.hoisted(() => ({ caps: ["work_intake.submit", "uploads.create"] as string[], username: "teacher1" }));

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
  return { ...actual, workIntakeApi: { ...actual.workIntakeApi, get: vi.fn(), settings: vi.fn(), reply: vi.fn(), withdraw: vi.fn() } };
});

const { workIntakeApi } = await import("@/lib/workIntakeApi");
const { IntakeDetail } = await import("@/components/workIntake/IntakeDetail");

function detail(over: Partial<WorkIntake> = {}): WorkIntakeDetail {
  const intake: WorkIntake = {
    intake_id: "wi-1", code: "OS-0001", tenant_id: "t1", submitter_sub: "sub1", workplace_mode: "office", workplace_chain: "t1", workplace_chain_name: null,
    title: "Đối soát ngân hàng", status: "approved", lane: "teach", assignee_sub: null, teacher_sub: "teacher1",
    pic_sub: "pic1", duplicate_of: null, teach_session_id: null, workflow_id: null, revision: 4,
    submitted_at: "2026-12-01T00:00:00Z", created_at: "2026-12-01T00:00:00Z", updated_at: "2026-12-02T00:00:00Z", ...over,
  };
  return {
    intake,
    story: {
      steps: [{ key: "step-1", where: "email", system_name: "Outlook", actions: ["Mở hộp thư", "Tải sao kê"], have_after: "Sao kê" }],
      recipient: "Kế toán trưởng", teacher_name: "Chị Lan", volume: { n: 2, per: "week", minutes: 30 },
      go_live: { date: "2027-01-05", why: "Quyết toán" },
    },
    askback: { questions: [], answers: [], missing_file_notes: null, questions_stale: false, llm_outcome: null, llm_reason: null },
    six_ro: { fields: [{ field_id: "problem.current", value: "Đang làm tay", state: "story", required: true, stale: false }] },
    checklist: [], hours_per_month: 4, duplicate_check: null, duplicate_ack: null,
    events: [{
      event_id: "e1", intake_id: "wi-1", actor_kind: "team", kind: "reply", from_status: null, to_status: null,
      body: "Cần thêm file mẫu", payload: {}, created_at: "2026-12-02T00:00:00Z",
    }],
    attachments: [{
      attachment_id: "a1", intake_id: "wi-1", event_id: null, step_key: "step-1", role: "input", file_name: "sao-ke.xlsx",
      content_type: "application/vnd.ms-excel", size_bytes: 2048, sha256: "x", source_link: null, created_at: "2026-12-01T00:00:00Z",
    }],
    expired_attachments: 0,
  };
}

const SETTINGS = { teach_bridge_enabled: true, lanes: ["teach"], transitions: { need_info: ["triaging", "withdrawn"], approved: ["in_build"] } } as unknown as WorkIntakeSettings;

function renderDetail() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter><IntakeDetail intakeId="wi-1" /></MemoryRouter>
    </QueryClientProvider>,
  );
}

const BRIDGE = { name: "Bắt đầu dạy việc" };

beforeEach(() => {
  vi.clearAllMocks();
  h.caps = ["work_intake.submit", "uploads.create"];
  h.username = "teacher1";
  vi.mocked(workIntakeApi.get).mockResolvedValue(detail());
  vi.mocked(workIntakeApi.settings).mockResolvedValue(SETTINGS);
});

describe("IntakeDetail", () => {
  it("người dạy (không có manage) thấy nút Bắt đầu dạy việc + phần chỉ đọc", async () => {
    renderDetail();
    expect(await screen.findByRole("button", BRIDGE)).toBeTruthy();
    expect(screen.getByText("OS-0001")).toBeTruthy();
    expect(screen.getByText("Mở hộp thư")).toBeTruthy();
    expect(screen.getByText("Kế toán trưởng")).toBeTruthy();
    expect(screen.getByText("Đang làm tay")).toBeTruthy();
    expect(screen.getByText("Cần thêm file mẫu")).toBeTruthy();
    // Ngày chạy hiện theo định dạng ngày của Portal (fmtDate), không in chuỗi ISO (F-11).
    expect(screen.getByText(/05\/01\/2027 · Quyết toán/)).toBeTruthy();
    expect(screen.queryByText(/2027-01-05/)).toBeNull();
    expect(screen.getByTestId("flow")).toBeTruthy();
    const file = screen.getByRole("link", { name: /sao-ke\.xlsx/ });
    expect(file.getAttribute("href")).toContain("/work-intake/wi-1/attachments/a1");
    // Người dạy không phải người gửi ⇒ không có nút rút phiếu.
    expect(screen.queryByRole("button", { name: "Rút phiếu" })).toBeNull();
  });

  it("sự kiện 'updated' (D22/D26) có nhãn riêng trên dòng thời gian, không in mã thô", async () => {
    const d = detail();
    d.events = [{ ...d.events[0], event_id: "e2", kind: "updated", body: null }];
    vi.mocked(workIntakeApi.get).mockResolvedValue(d);
    renderDetail();
    expect(await screen.findByText("Cập nhật thông tin phiếu")).toBeTruthy();
    expect(screen.queryByText(/^Updated$/)).toBeNull();
  });

  it("PIC không thấy nút cầu nối", async () => {
    h.username = "pic1";
    renderDetail();
    await screen.findByText("OS-0001");
    expect(screen.queryByRole("button", BRIDGE)).toBeNull();
  });

  it("người gửi: need_info ⇒ trả lời; bảng chuyển cho phép ⇒ rút phiếu", async () => {
    h.username = "sub1";
    vi.mocked(workIntakeApi.get).mockResolvedValue(detail({ status: "need_info", lane: null }));
    vi.mocked(workIntakeApi.reply).mockResolvedValue({ event: detail().events[0], revision: 5 });
    vi.mocked(workIntakeApi.withdraw).mockResolvedValue(detail({ status: "withdrawn" }).intake);
    renderDetail();
    fireEvent.change(await screen.findByLabelText("Trả lời team AI"), { target: { value: " Đã gửi file " } });
    fireEvent.click(screen.getByRole("button", { name: "Gửi trả lời" }));
    await waitFor(() => expect(workIntakeApi.reply).toHaveBeenCalledWith("wi-1", "Đã gửi file"));
    fireEvent.click(screen.getByRole("button", { name: "Rút phiếu" }));
    fireEvent.click(screen.getByRole("button", { name: "Xác nhận rút phiếu" }));
    await waitFor(() => expect(workIntakeApi.withdraw).toHaveBeenCalledWith("wi-1", undefined));
  });

  it("người gửi: need_info ⇒ có đường mở lại form kể việc (OQ-15, F-5); submitted ⇒ không", async () => {
    h.username = "sub1";
    vi.mocked(workIntakeApi.get).mockResolvedValue(detail({ status: "need_info", lane: null }));
    const first = renderDetail();
    const link = await screen.findByRole("link", { name: "Tiếp tục kể việc" });
    expect(link.getAttribute("href")).toBe("/work-intake/wi-1/story");
    first.unmount();
    vi.mocked(workIntakeApi.get).mockResolvedValue(detail({ status: "submitted", lane: null }));
    renderDetail();
    await screen.findByText("OS-0001");
    expect(screen.queryByRole("link", { name: "Tiếp tục kể việc" })).toBeNull();
  });

  it("D36 (N-7): need_info ⇒ dưới ô trả lời có dòng 'trả lời chỉ là lời nhắn' + link sang Phiếu 6 RÕ để gửi lại", async () => {
    h.username = "sub1";
    vi.mocked(workIntakeApi.get).mockResolvedValue(detail({ status: "need_info", lane: null }));
    const first = renderDetail();
    expect(await screen.findByText(/Trả lời chỉ gửi lời nhắn cho team AI/)).toBeTruthy();
    expect(screen.getByText(/bấm "Tôi xác nhận phiếu 6 RÕ" ở bước Phiếu 6 RÕ/)).toBeTruthy();
    const link = screen.getByRole("link", { name: "Mở Phiếu 6 RÕ để gửi lại" });
    expect(link.getAttribute("href")).toBe("/work-intake/wi-1/six-clear");
    first.unmount();
    vi.mocked(workIntakeApi.get).mockResolvedValue(detail({ status: "triaging", lane: null }));
    renderDetail();
    await screen.findByText("OS-0001");
    expect(screen.queryByText(/Trả lời chỉ gửi lời nhắn/)).toBeNull();
    expect(screen.queryByRole("link", { name: "Mở Phiếu 6 RÕ để gửi lại" })).toBeNull();
  });

  it("D38: người gửi có link 'Phiếu của tôi' ở đầu phiếu trỏ /work-intake/mine; người dạy thì không", async () => {
    h.username = "sub1";
    const first = renderDetail();
    const link = await screen.findByRole("link", { name: "Phiếu của tôi" });
    expect(link.getAttribute("href")).toBe("/work-intake/mine");
    first.unmount();
    h.username = "teacher1";
    renderDetail();
    await screen.findByText("OS-0001");
    expect(screen.queryByRole("link", { name: "Phiếu của tôi" })).toBeNull();
  });

  it("bảng chuyển không có withdrawn ⇒ không có nút rút", async () => {
    h.username = "sub1";
    renderDetail();
    await screen.findByText("OS-0001");
    expect(screen.queryByRole("button", { name: "Rút phiếu" })).toBeNull();
  });

  it("404 ⇒ không tìm thấy; 403 ⇒ khung thiếu quyền", async () => {
    vi.mocked(workIntakeApi.get).mockRejectedValue(new ApiError(404, "Not Found", "{}"));
    const first = renderDetail();
    expect(await screen.findByText("Không tìm thấy phiếu")).toBeTruthy();
    first.unmount();
    vi.mocked(workIntakeApi.get).mockRejectedValue(new ApiError(403, "Forbidden", "{}"));
    renderDetail();
    expect(await screen.findByTestId("no-permission")).toBeTruthy();
  });
});
