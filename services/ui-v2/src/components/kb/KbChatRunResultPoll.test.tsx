/**
 * Tin kết quả tới SAU cửa sổ chuyển tiếp (access-request-chat-self-service R-12, T-6c):
 * hội thoại đang mở mà còn lượt chạy chưa kết thúc ⇒ transcript tự nạp lại theo nhịp,
 * tin `run_result` hiện ra không cần tải lại trang; có tin đó ⇒ thôi nạp; trang ẩn ⇒ không nạp.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider, focusManager } from "@tanstack/react-query";
import { KbChatPage } from "@/pages/KbChat";
import { kbApi } from "@/lib/kbApi";
import { approvalsApi, type Approval } from "@/lib/approvalsApi";
import { ApiError } from "@/lib/http";
import type { KbApprovalCard, KbConversationDetail, KbMessage, KbRunNextStep } from "@/lib/kbTypes";
import { RUN_POLL } from "@/components/kb/runResultPoll";

vi.mock("@/lib/kbApi", () => ({
  kbApi: {
    chat: vi.fn(), listConversations: vi.fn(), getConversation: vi.fn(),
    myScopes: vi.fn(), sendFeedback: vi.fn(), documentSource: vi.fn(),
    confirmFollow: vi.fn(), recheck: vi.fn(),
  },
}));

vi.mock("@/lib/approvalsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/approvalsApi")>();
  return { ...actual, approvalsApi: { list: vi.fn(), decide: vi.fn() } };
});

const FOLLOW_TEXT = "«Phân quyền»: Em đã gửi yêu cầu đi duyệt.";
const RESULT_TEXT = "«Phân quyền»: Đã cấp quyền cho DatNM11.";

function runMessage(id: string, content: string, step: Pick<KbRunNextStep, "kind" | "phase">,
  verdict: KbMessage["verdict"] = "answered"): KbMessage {
  return {
    id, role: "assistant", content, citations: null, verdict, tier: "intent", intent: step.kind,
    scope_id: null, scope_label: null, standalone_question: null, clarify_options: null,
    feedback: null, feedback_note: null, created_at: null,
    next_step: { run_id: "run_1", cards: [], ...step },
  };
}

function conversation(messages: KbMessage[]): KbConversationDetail {
  return { id: "kbc_1", title: "Phân quyền", status: "active", scope: null, created_at: null,
    updated_at: null, messages, older_cursor: null, has_older: false };
}

const following = conversation([
  runMessage("kbm_1", FOLLOW_TEXT, { kind: "run_follow", phase: "awaiting_approval" })]);
const finished = conversation([
  runMessage("kbm_1", FOLLOW_TEXT, { kind: "run_follow", phase: "awaiting_approval" }),
  runMessage("kbm_2", RESULT_TEXT, { kind: "run_result", phase: "succeeded" })]);

function renderChat() {
  // Như `lib/queryClient.ts`: KHÔNG nạp lại khi quay lại tab — mọi lần nạp ở đây là của nhịp.
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/kb-chat/kbc_1"]}>
        <Routes>
          <Route path="/kb-chat/:conversationId" element={<KbChatPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const calls = () => vi.mocked(kbApi.getConversation).mock.calls.length;
const tick = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

beforeEach(() => {
  vi.clearAllMocks();
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.mocked(kbApi.listConversations).mockResolvedValue(
    { conversations: [], next_cursor: null, has_more: false });
  vi.mocked(kbApi.myScopes).mockResolvedValue({ scopes: [], departments: [], account_scope: null });
});

afterEach(() => {
  focusManager.setFocused(undefined);
  vi.useRealTimers();
});

describe("còn lượt chạy chưa kết thúc ⇒ nạp lại transcript theo nhịp (R-12)", () => {
  it("tin kết quả về sau cửa sổ chuyển tiếp ⇒ tự hiện, rồi thôi nạp", async () => {
    vi.mocked(kbApi.getConversation).mockResolvedValueOnce(following).mockResolvedValue(finished);
    renderChat();
    expect(await screen.findByText(FOLLOW_TEXT)).toBeTruthy();
    expect(calls()).toBe(1);

    await tick(RUN_POLL.fastMs);
    expect(await screen.findByText(RESULT_TEXT)).toBeTruthy();
    expect(calls()).toBe(2);

    await tick(RUN_POLL.slowMs * 3);
    expect(calls()).toBe(2);
  });

  it("trang bị ẩn ⇒ không nạp; hiện lại ⇒ nạp tiếp theo nhịp", async () => {
    vi.mocked(kbApi.getConversation).mockResolvedValue(following);
    renderChat();
    expect(await screen.findByText(FOLLOW_TEXT)).toBeTruthy();
    act(() => focusManager.setFocused(false));
    await tick(RUN_POLL.fastMs * 3);
    expect(calls()).toBe(1);

    act(() => focusManager.setFocused(true));
    await tick(RUN_POLL.fastMs);
    expect(calls()).toBeGreaterThan(1);
  });

  it("quá trần 30 phút ⇒ thôi nạp", async () => {
    vi.mocked(kbApi.getConversation).mockResolvedValue(following);
    renderChat();
    expect(await screen.findByText(FOLLOW_TEXT)).toBeTruthy();
    await tick(RUN_POLL.maxMs + RUN_POLL.slowMs);
    const atCap = calls();
    expect(atCap).toBeGreaterThan(1);
    await tick(RUN_POLL.slowMs * 4);
    expect(calls()).toBe(atCap);
  });

  it("lượt chạy đã có kết quả ngay khi mở ⇒ không nạp lại", async () => {
    vi.mocked(kbApi.getConversation).mockResolvedValue(finished);
    renderChat();
    expect(await screen.findByText(RESULT_TEXT)).toBeTruthy();
    await tick(RUN_POLL.fastMs * 3);
    expect(calls()).toBe(1);
  });

  it("tin kết quả mang thẻ `run_result` có bảng ⇒ 'Kết luận' + bảng ngay trong tin (chat-run-result-tables)", async () => {
    const message = runMessage("kbm_4", RESULT_TEXT, { kind: "run_result", phase: "degraded" });
    message.next_step = { ...message.next_step!, cards: [{ card: "run_result", run_id: "run_1", results: [
      { step_id: "s1", title: "Kết luận", status: "succeeded", columns: ["reason", "paid"],
        rows: [["Đơn còn 1 mã chưa thu.", 1]], row_count: 1, truncated: false,
        headline_column: "reason", key_columns: ["paid"], column_labels: [null, "Đã thu"] },
      { step_id: "s2", title: "Tổng thanh toán", status: "succeeded", columns: ["Tổng đã thu"],
        rows: [[1500000]], row_count: 1, truncated: false },
    ] }] };
    vi.mocked(kbApi.getConversation).mockResolvedValue(conversation([message]));
    renderChat();
    expect(await screen.findByText("Kết luận: Đơn còn 1 mã chưa thu.")).toBeTruthy();
    expect(screen.getByText("Đã thu")).toBeTruthy();
    expect(screen.getByRole("columnheader", { name: "Tổng đã thu" })).toBeTruthy();
    expect(screen.getByText("1.500.000")).toBeTruthy();
  });

  it("tin lượt chạy bị giữ (tier intent, verdict abstained) ⇒ KHÔNG gắn nhãn 'Không đủ căn cứ'", async () => {
    vi.mocked(kbApi.getConversation).mockResolvedValue(conversation([runMessage(
      "kbm_3", "Em giữ lại kết quả này.", { kind: "run_result", phase: "succeeded" }, "abstained")]));
    renderChat();
    expect(await screen.findByText("Em giữ lại kết quả này.")).toBeTruthy();
    expect(screen.queryByText("Không đủ căn cứ")).toBeNull();
  });
});

describe("quyết định phiếu ngay trong chat (spec chat-inline-approval R-2/R-4)", () => {
  const CARD: KbApprovalCard = {
    card: "approval", approval_id: "apr_1", run_id: "run_1", state: "pending",
    approver_role: "line_manager", approver_display: "Nguyễn Văn Duyệt", manager_source: "hrm",
    requested_at: "2026-10-28T09:00:00+07:00", decided_by: null, decided_at: null, comment: null,
    can_decide: true, blocked_reason: null,
  };
  const APPROVAL: Approval = {
    approval_id: "apr_1", run_id: "run_1", step_id: "s03_approval", approver_role: "line_manager",
    status: "pending", created_at: "2026-10-28T02:00:00Z", payload: { title: "Chuyển ticket" },
  };
  const BUTTON = { name: "Xem và duyệt" };

  function withCard(card: KbApprovalCard): KbConversationDetail {
    const message = runMessage("kbm_1", FOLLOW_TEXT, { kind: "run_follow", phase: "awaiting_approval" });
    message.next_step = { ...message.next_step!, cards: [card] };
    return conversation([message]);
  }

  async function decide() {
    fireEvent.click(await screen.findByRole("button", BUTTON));
    const approve = await screen.findByRole("button", { name: "Đồng ý duyệt" });
    await tick(0); // hiệu ứng dọn form của hộp chạy xong rồi mới điền
    fireEvent.change(screen.getByLabelText("Nhóm lý do"), { target: { value: "compliance" } });
    fireEvent.change(screen.getByLabelText("Ghi chú lý do"), { target: { value: "Đã đối chiếu đủ" } });
    fireEvent.click(approve);
  }

  beforeEach(() => {
    vi.mocked(approvalsApi.list).mockResolvedValue([APPROVAL]);
    vi.mocked(approvalsApi.decide).mockResolvedValue({ status: "approved", terminal: true });
  });

  it("đã quyết ⇒ nạp lại hội thoại: thẻ thành trạng thái cuối, hết nút; tin kết quả về theo nhịp", async () => {
    const settled = withCard({ ...CARD, state: "approved", can_decide: false, decided_by: "duyet" });
    vi.mocked(kbApi.getConversation).mockResolvedValue(withCard(CARD));
    renderChat();
    await screen.findByRole("button", BUTTON);
    vi.mocked(kbApi.getConversation).mockResolvedValue(settled);
    await decide();

    expect(await screen.findByText("Đã duyệt")).toBeTruthy();
    expect(screen.queryByRole("button", BUTTON)).toBeNull();
    expect(approvalsApi.decide).toHaveBeenCalledWith("apr_1", expect.objectContaining({ status: "approved" }));

    const message = runMessage("kbm_2", RESULT_TEXT, { kind: "run_result", phase: "succeeded" });
    vi.mocked(kbApi.getConversation).mockResolvedValue(
      conversation([...settled.messages, message]));
    await tick(RUN_POLL.fastMs);
    expect(await screen.findByText(RESULT_TEXT)).toBeTruthy();
  });

  it("nhịp nạp đã hết trần ⇒ quyết định xong đếm lại, tin kết quả vẫn tự về", async () => {
    vi.mocked(kbApi.getConversation).mockResolvedValue(withCard(CARD));
    renderChat();
    await screen.findByRole("button", BUTTON);
    await tick(RUN_POLL.maxMs + RUN_POLL.slowMs);
    const atCap = calls();
    await tick(RUN_POLL.slowMs * 4);
    expect(calls()).toBe(atCap);

    await decide();
    await waitFor(() => expect(calls()).toBeGreaterThan(atCap));
    const afterDecision = calls();
    await tick(RUN_POLL.fastMs + 1);
    expect(calls()).toBeGreaterThan(afterDecision);
  });

  it("quyết định không ghi được (409) ⇒ cũng nạp lại hội thoại để thẻ nói đúng", async () => {
    vi.mocked(approvalsApi.decide).mockRejectedValue(new ApiError(409, "Conflict", JSON.stringify(
      { code: "APPROVAL_CONFLICT", detail: "Phiếu này đã được người khác quyết định." })));
    vi.mocked(kbApi.getConversation).mockResolvedValue(withCard(CARD));
    renderChat();
    await screen.findByRole("button", BUTTON);
    const before = calls();
    await decide();
    expect(await screen.findByText("Phiếu này đã được người khác quyết định.")).toBeTruthy();
    await waitFor(() => expect(calls()).toBeGreaterThan(before));
  });
});
