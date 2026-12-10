/**
 * Tím Portal theo dõi lượt chạy mà chat khởi chạy (spec access-request-chat-self-service
 * R-8/R-12/R-17): "Đồng ý" gửi `follow: true` và vẽ stream ngay trong hội thoại; tin kết
 * quả được ghi vào hội thoại (có thể là hội thoại MỚI); mở lại hội thoại vẫn thấy thẻ
 * (`next_step.cards`) + chip "kiểm lại" (`POST /kb/chat/recheck`).
 * Frame giả theo đúng shape server ghim ở `services/tests/test_kb_chat_run_followup.py`.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { KbChatPage } from "@/pages/KbChat";
import { ApiError } from "@/lib/http";
import { kbApi, type KbChatRequest } from "@/lib/kbApi";
import type {
  KbChatCard, KbConfirmCard, KbConversationDetail, KbDone, KbMessage, KbRunStatusCard,
} from "@/lib/kbTypes";
import type { SseEvent } from "@/lib/sse";
import { confirmIdempotencyKey } from "@/components/kb/IntentCards";
import { CONNECTION_GUIDE } from "@/components/kb/IntentConnectionGuide";

vi.mock("@/lib/kbApi", () => ({
  kbApi: {
    chat: vi.fn(), listConversations: vi.fn(), getConversation: vi.fn(),
    myScopes: vi.fn(), sendFeedback: vi.fn(), documentSource: vi.fn(),
    confirmFollow: vi.fn(), recheck: vi.fn(),
  },
}));

const QUESTION = "cấp quyền xem dự án TADS cho DatNM11";
const CONFIRM: KbConfirmCard = {
  card: "confirm", turn_id: "kbt_c1", plan_hash: "sha256:" + "c".repeat(64),
  title: "Phân quyền Jira/Confluence", effects: "write", delegation_level: "L3",
  rows: [{ label: "Tên đăng nhập", value: "DatNM11" }], confirm_label: "Đồng ý", cancel_label: "Thôi",
};
const RECHECK_LABEL = "Em đăng nhập rồi, kiểm lại";

function done(partial: Partial<KbDone>): KbDone {
  return {
    reply: "", verdict: "answered", tier: "intent", intent: "workflow:wf_sr", scope: null,
    scope_options: [], citations: [], contact: "", turn_id: "kbt_c1", conversation_id: null,
    message_id: null, standalone_question: null, clarify_options: [], cards: [], ...partial,
  };
}

function runCard(phase: KbRunStatusCard["phase"], extra: Partial<KbRunStatusCard> = {}): KbRunStatusCard {
  return {
    card: "run_status", run_id: "run_1", workflow_id: "wf_sr", phase, step_index: 1,
    steps_total: 5, step_id: "s01_check", status_text: `pha ${phase}`, degraded_reason: null,
    artifacts: [], ...extra,
  };
}

function assistant(id: string, content: string, cards: KbChatCard[]): KbMessage {
  return {
    id, role: "assistant", content, citations: null, verdict: "answered", tier: "intent",
    intent: "run_result", scope_id: null, scope_label: null, standalone_question: null,
    clarify_options: null, feedback: null, feedback_note: null, created_at: null,
    next_step: { run_id: "run_1", kind: "run_result", phase: "degraded", cards },
  };
}

function conversation(id: string, messages: KbMessage[]): KbConversationDetail {
  return { id, title: "Phân quyền", status: "active", scope: null, created_at: null,
    updated_at: null, messages, older_cursor: null, has_older: false };
}

function renderChat(initial = "/kb-chat") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[initial]}>
        <Routes>
          <Route path="/kb-chat" element={<KbChatPage />} />
          <Route path="/kb-chat/:conversationId" element={<KbChatPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

/** Lượt chat trả thẻ xác nhận (lượt của Cổng ý định — không ghi transcript). */
async function askForConfirm() {
  vi.mocked(kbApi.chat).mockImplementation(async (_b: KbChatRequest, onEvent: (e: SseEvent) => void) => {
    onEvent({ event: "done", data: done({ reply: "Anh chị xem lại rồi bấm Đồng ý.", cards: [CONFIRM] }) });
  });
  const box = screen.getByLabelText("Câu hỏi của anh chị");
  fireEvent.change(box, { target: { value: QUESTION } });
  fireEvent.keyDown(box, { key: "Enter" });
  return screen.findByRole("button", { name: /Đồng ý/ });
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbApi.listConversations).mockResolvedValue(
    { conversations: [], next_cursor: null, has_more: false });
  vi.mocked(kbApi.myScopes).mockResolvedValue({ scopes: [], departments: [], account_scope: null });
});

describe("Đồng ý ⇒ theo dõi lượt chạy trong hội thoại (R-8/R-12)", () => {
  it("gửi follow=true + khoá của thẻ; thẻ run_status cập nhật trực tiếp; done mở hội thoại MỚI và transcript hiện tin kết quả", async () => {
    let release: () => void = () => undefined;
    const gate = new Promise<void>((resolve) => { release = resolve; });
    const final = [runCard("awaiting_approval"), {
      card: "approval", approval_id: "apr_1", run_id: "run_1", state: "pending",
      approver_role: "line_manager", approver_display: "Nguyễn Văn Duyệt", manager_source: "hrm",
      requested_at: "2026-10-28T09:00:00+07:00", decided_by: null, decided_at: null, comment: null,
    }] as KbChatCard[];
    const reply = "«Phân quyền»: Em đã gửi yêu cầu đi duyệt.";
    vi.mocked(kbApi.confirmFollow).mockImplementation(async (_b, _k, onEvent) => {
      onEvent({ event: "card", data: runCard("running") });
      await gate;
      onEvent({ event: "done", data: done({ reply, intent: "run_follow",
        conversation_id: "kbc_new", message_id: "kbm_run", cards: final }) });
    });
    vi.mocked(kbApi.getConversation).mockResolvedValue(conversation("kbc_new", [{
      ...assistant("kbm_run", reply, final), intent: "run_follow",
    }]));
    renderChat();
    fireEvent.click(await askForConfirm());

    expect(await screen.findByText("pha running")).toBeTruthy();
    expect(screen.getByText(/Đang theo dõi lượt chạy/)).toBeTruthy();
    expect(kbApi.confirmFollow).toHaveBeenCalledWith(
      { turn_id: CONFIRM.turn_id, plan_hash: CONFIRM.plan_hash, decision: "approve",
        follow: true, conversation_id: null },
      confirmIdempotencyKey(CONFIRM), expect.any(Function), expect.any(AbortSignal),
    );

    release();
    await waitFor(() => expect(kbApi.getConversation).toHaveBeenCalledWith("kbc_new", expect.anything()));
    expect(await screen.findByText(reply)).toBeTruthy();
    expect(await screen.findByText("pha awaiting_approval")).toBeTruthy();
    expect(screen.getByText("Nguyễn Văn Duyệt")).toBeTruthy();
    expect(screen.queryByText("pha running")).toBeNull();
  });

  it("Thôi ⇒ một done không có lượt chạy: hiện câu của server, không điều hướng", async () => {
    vi.mocked(kbApi.confirmFollow).mockImplementation(async (body, _k, onEvent) => {
      expect(body.decision).toBe("cancel");
      onEvent({ event: "done", data: done({ reply: "Dạ, em bỏ qua việc này.", intent: null }) });
    });
    renderChat();
    await askForConfirm();
    fireEvent.click(screen.getByRole("button", { name: "Thôi" }));
    expect(await screen.findByText("Dạ, em bỏ qua việc này.")).toBeTruthy();
    expect(kbApi.getConversation).not.toHaveBeenCalled();
  });

  it("thiếu vai khởi chạy (R-15) ⇒ done [held]: chỉ câu hướng dẫn, không có lượt chạy", async () => {
    const hint = "Anh chị chưa có quyền khởi chạy việc này — cần nhờ quản trị gán vai.";
    vi.mocked(kbApi.confirmFollow).mockImplementation(async (_b, _k, onEvent) => {
      onEvent({ event: "done", data: done({ reply: hint, verdict: "abstained",
        cards: [{ card: "held", reason: "policy_denied", text: hint }] }) });
    });
    renderChat();
    fireEvent.click(await askForConfirm());
    expect(await screen.findByText(hint)).toBeTruthy();
    expect(screen.queryByRole("link", { name: /Xem lượt chạy/ })).toBeNull();
  });

  it("bị từ chối TRƯỚC stream (409) ⇒ câu tiếng Việt của server + thẻ xác nhận quay lại để bấm lại", async () => {
    vi.mocked(kbApi.confirmFollow).mockRejectedValue(new ApiError(409, "Conflict",
      JSON.stringify({ detail: "Thẻ xác nhận này đã được dùng." })));
    renderChat();
    fireEvent.click(await askForConfirm());
    expect(await screen.findByText("Thẻ xác nhận này đã được dùng.")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Đồng ý/ })).toBeTruthy();
  });

  it("frame error sau khi lượt chạy đã bắt đầu ⇒ giữ thẻ lượt chạy + câu báo của server", async () => {
    vi.mocked(kbApi.confirmFollow).mockImplementation(async (_b, _k, onEvent) => {
      onEvent({ event: "card", data: runCard("running") });
      onEvent({ event: "error", data: { error: "STREAM_FAILED", message_vi: "Em mất dấu lượt chạy này." } });
    });
    renderChat();
    fireEvent.click(await askForConfirm());
    expect(await screen.findByText("Em mất dấu lượt chạy này.")).toBeTruthy();
    expect(screen.getByRole("link", { name: /Xem lượt chạy/ }).getAttribute("href")).toBe("/runs/run_1");
  });

  it("lượt chạy chờ đăng ký kết nối (awaiting_login) ⇒ thẻ hướng dẫn ngay khi theo dõi (R-17)", async () => {
    vi.mocked(kbApi.confirmFollow).mockImplementation(async (_b, _k, onEvent) => {
      onEvent({ event: "card", data: runCard("awaiting_login") });
      await new Promise(() => undefined); // relay còn mở
    });
    renderChat();
    fireEvent.click(await askForConfirm());
    expect(await screen.findByText(CONNECTION_GUIDE.title)).toBeTruthy();
  });
});

describe("Mở lại hội thoại ⇒ tin kết quả + chip kiểm lại (R-8/R-12)", () => {
  const degraded = [
    runCard("degraded", { degraded_reason: "Chưa đọc được nhóm Jira của người xin." }),
    { card: "next_steps", turn_id: null,
      options: [{ id: "recheck:run_1", label: RECHECK_LABEL, kind: "chip" }] },
  ] as KbChatCard[];
  const transcript = () => conversation("kbc_1", [
    { ...assistant("kbm_1", "«Phân quyền»: Đã dừng giữa chừng.", degraded) },
  ]);

  it("vẽ `next_step.cards`; bấm chip ⇒ POST recheck {chip_id, conversation_id} + khoá theo chip, rồi nạp lại transcript", async () => {
    vi.mocked(kbApi.getConversation).mockResolvedValue(transcript());
    vi.mocked(kbApi.recheck).mockImplementation(async (_b, _k, onEvent) => {
      onEvent({ event: "done", data: done({ reply: "«Phân quyền»: Em đã gửi yêu cầu đi duyệt.",
        intent: "run_follow", conversation_id: "kbc_1", message_id: "kbm_2",
        cards: [runCard("awaiting_approval", { run_id: "run_2" })] }) });
    });
    renderChat("/kb-chat/kbc_1");
    expect(await screen.findByText("Chưa đọc được nhóm Jira của người xin.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: new RegExp(RECHECK_LABEL) }));
    await waitFor(() => expect(kbApi.recheck).toHaveBeenCalledWith(
      { chip_id: "recheck:run_1", conversation_id: "kbc_1" }, "kb-recheck:run_1",
      expect.any(Function), expect.any(AbortSignal)));
    await waitFor(() => expect(vi.mocked(kbApi.getConversation).mock.calls.length).toBeGreaterThan(1));
  });

  it("recheck bị từ chối (409 — lượt trước còn chạy/chờ duyệt) ⇒ câu tiếng Việt của server, chip vẫn còn", async () => {
    vi.mocked(kbApi.getConversation).mockResolvedValue(transcript());
    vi.mocked(kbApi.recheck).mockRejectedValue(new ApiError(409, "Conflict", JSON.stringify(
      { detail: "Yêu cầu trước vẫn đang chạy hoặc chờ duyệt." })));
    renderChat("/kb-chat/kbc_1");
    fireEvent.click(await screen.findByRole("button", { name: new RegExp(RECHECK_LABEL) }));
    expect(await screen.findByText("Yêu cầu trước vẫn đang chạy hoặc chờ duyệt.")).toBeTruthy();
    expect(screen.getByRole("button", { name: new RegExp(RECHECK_LABEL) })).toBeTruthy();
  });
});

describe("#2521 dán ticket ⇒ MỘT phiếu: thẻ xác nhận của quy trình tiếp nhận tự gửi", () => {
  it("thẻ auto_confirm không vẽ nút Đồng ý và gửi /confirm đúng một lần với khoá của thẻ", async () => {
    const auto: KbConfirmCard = { ...CONFIRM, turn_id: "kbt_auto", title: "Xác nhận wf-w1-01", auto_confirm: true };
    vi.mocked(kbApi.confirmFollow).mockImplementation(async (_b, _k, onEvent) => {
      onEvent({ event: "card", data: runCard("running") });
    });
    vi.mocked(kbApi.chat).mockImplementation(async (_b: KbChatRequest, onEvent: (e: SseEvent) => void) => {
      onEvent({ event: "done", data: done({ reply: "Em tiếp nhận ticket và chạy tiếp ngay.", turn_id: "kbt_auto",
        conversation_id: "kbc_first", cards: [auto] }) });
    });
    renderChat();
    const box = screen.getByLabelText("Câu hỏi của anh chị");
    fireEvent.change(box, { target: { value: "TADS-67679 lệch quỹ" } });
    fireEvent.keyDown(box, { key: "Enter" });
    await waitFor(() => expect(kbApi.confirmFollow).toHaveBeenCalledTimes(1));
    expect(kbApi.confirmFollow).toHaveBeenCalledWith(
      { turn_id: "kbt_auto", plan_hash: auto.plan_hash, decision: "approve", follow: true,
        conversation_id: "kbc_first" },  // review P1: the turn's own (new) conversation, never a 2nd one
      confirmIdempotencyKey(auto), expect.any(Function), expect.any(AbortSignal),
    );
    expect(screen.queryByRole("button", { name: /Đồng ý/ })).toBeNull();
  });

  it("tự gửi bị từ chối ⇒ còn nút «Chạy tiếp» gửi lại ĐÚNG thẻ (review P2)", async () => {
    const auto: KbConfirmCard = { ...CONFIRM, turn_id: "kbt_auto2", auto_confirm: true };
    vi.mocked(kbApi.confirmFollow).mockRejectedValueOnce(new Error("mạng đứt"));
    vi.mocked(kbApi.chat).mockImplementation(async (_b: KbChatRequest, onEvent: (e: SseEvent) => void) => {
      onEvent({ event: "done", data: done({ reply: "Em tiếp nhận ticket.", turn_id: "kbt_auto2", cards: [auto] }) });
    });
    renderChat();
    const box = screen.getByLabelText("Câu hỏi của anh chị");
    fireEvent.change(box, { target: { value: "TADS-67681 lệch quỹ" } });
    fireEvent.keyDown(box, { key: "Enter" });
    const retry = await screen.findByRole("button", { name: /Chạy tiếp/ });
    expect(screen.queryByRole("button", { name: /^Đồng ý/ })).toBeNull();
    vi.mocked(kbApi.confirmFollow).mockImplementation(async (_b, _k, onEvent) => {
      onEvent({ event: "card", data: runCard("running") });
    });
    fireEvent.click(retry);
    await waitFor(() => expect(kbApi.confirmFollow).toHaveBeenCalledTimes(2));
    expect(vi.mocked(kbApi.confirmFollow).mock.calls[1][1]).toBe(confirmIdempotencyKey(auto));
  });
});

describe("Chat MỚI + thẻ tự xác nhận ⇒ theo dõi xong mới đổi URL (#2997)", () => {
  const AUTO: KbConfirmCard = { ...CONFIRM, auto_confirm: true };
  const reply = "«Phân quyền»: Em đã gửi yêu cầu đi duyệt.";

  function askNewChat() {
    vi.mocked(kbApi.chat).mockImplementation(async (_b, onEvent) => {
      onEvent({ event: "done", data: done({ reply: "Em chạy ngay đây.", cards: [AUTO],
        conversation_id: "kbc_new" }) });
    });
    renderChat();
    const box = screen.getByLabelText("Câu hỏi của anh chị");
    fireEvent.change(box, { target: { value: QUESTION } });
    fireEvent.keyDown(box, { key: "Enter" });
  }

  it("stream /confirm không bị huỷ; thẻ cập nhật trực tiếp; xong mới mở hội thoại", async () => {
    let release: () => void = () => undefined;
    const gate = new Promise<void>((resolve) => { release = resolve; });
    let signal: AbortSignal | undefined;
    vi.mocked(kbApi.confirmFollow).mockImplementation(async (_b, _k, onEvent, abort) => {
      signal = abort;
      onEvent({ event: "card", data: runCard("running") });
      await gate;
      onEvent({ event: "done", data: done({ reply, intent: "run_follow", conversation_id: "kbc_new",
        message_id: "kbm_run", cards: [runCard("awaiting_approval")] }) });
    });
    vi.mocked(kbApi.getConversation).mockResolvedValue(conversation("kbc_new", [{
      ...assistant("kbm_run", reply, [runCard("awaiting_approval")]), intent: "run_follow",
    }]));
    askNewChat();

    expect(await screen.findByText("pha running")).toBeTruthy();
    await new Promise((resolve) => setTimeout(resolve, 50)); // một lần đổi URL sẽ kịp huỷ ở đây
    expect(signal?.aborted).toBe(false);
    expect(screen.getByText("pha running")).toBeTruthy();
    expect(vi.mocked(kbApi.confirmFollow).mock.calls[0][0].conversation_id).toBe("kbc_new");
    expect(kbApi.getConversation).not.toHaveBeenCalled();

    release();
    expect(await screen.findByText("pha awaiting_approval")).toBeTruthy();
    expect(await screen.findByText(reply)).toBeTruthy();
    expect(kbApi.getConversation).toHaveBeenCalledWith("kbc_new", expect.anything());
  });

  it("theo dõi lỗi ⇒ vẫn mở hội thoại, câu lỗi và thẻ lượt chạy ở lại", async () => {
    vi.mocked(kbApi.confirmFollow).mockImplementation(async (_b, _k, onEvent) => {
      onEvent({ event: "card", data: runCard("running") });
      onEvent({ event: "error", data: { error: "STREAM_FAILED", message_vi: "Em mất dấu lượt chạy này." } });
    });
    vi.mocked(kbApi.getConversation).mockResolvedValue(conversation("kbc_new", []));
    askNewChat();

    await waitFor(() => expect(kbApi.getConversation).toHaveBeenCalledWith("kbc_new", expect.anything()));
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(screen.getByText("Em mất dấu lượt chạy này.")).toBeTruthy();
    expect(screen.getByRole("link", { name: /Xem lượt chạy/ })).toBeTruthy();
  });

  /** Theo dõi còn mở: stream chỉ kết thúc khi test huỷ nó. */
  function followForever() {
    const seen: { signal?: AbortSignal } = {};
    vi.mocked(kbApi.confirmFollow).mockImplementation(async (_b, _k, onEvent, abort) => {
      seen.signal = abort;
      onEvent({ event: "card", data: runCard("running") });
      await new Promise(() => undefined);
    });
    vi.mocked(kbApi.getConversation).mockImplementation(async (id) => conversation(id, []));
    return seen;
  }

  it("«Dừng» khi đang theo dõi ⇒ huỷ stream, mở đúng hội thoại đã tạo", async () => {
    const seen = followForever();
    askNewChat();
    expect(await screen.findByText("pha running")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Dừng" }));
    expect(seen.signal?.aborted).toBe(true);
    await waitFor(() => expect(kbApi.getConversation).toHaveBeenCalledWith("kbc_new", expect.anything()));
    expect(screen.queryByText("pha running")).toBeNull();
  });

  it("mở hội thoại khác khi đang theo dõi ⇒ huỷ stream, không kéo về hội thoại mới", async () => {
    const seen = followForever();
    vi.mocked(kbApi.listConversations).mockResolvedValue({ conversations: [{
      id: "kbc_other", title: "Việc khác", scope_id: null, scope_label: null, status: "active",
      created_at: null, updated_at: null, message_count: 1,
    }], next_cursor: null, has_more: false });
    askNewChat();
    expect(await screen.findByText("pha running")).toBeTruthy();
    fireEvent.click(await screen.findByText("Việc khác"));
    await waitFor(() => expect(kbApi.getConversation).toHaveBeenCalledWith("kbc_other", expect.anything()));
    expect(seen.signal?.aborted).toBe(true);
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(kbApi.getConversation).not.toHaveBeenCalledWith("kbc_new", expect.anything());

    vi.mocked(kbApi.chat).mockClear();
    const box = screen.getByLabelText("Câu hỏi của anh chị");
    fireEvent.change(box, { target: { value: "câu tiếp theo" } });
    fireEvent.keyDown(box, { key: "Enter" });
    await waitFor(() => expect(kbApi.chat).toHaveBeenCalled());
    expect(vi.mocked(kbApi.chat).mock.calls[0][0].conversation_id).toBe("kbc_other");
  });
});
